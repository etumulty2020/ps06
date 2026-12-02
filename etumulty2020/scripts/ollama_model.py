"""Request a structured response from the installed local Ollama model."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import math
from pathlib import Path
import sqlite3


EMBEDDING_MODEL = 'snowflake-arctic-embed:22m'
EMBEDDING_QUERY_PREFIX = 'Represent this sentence for searching relevant passages: '
RELATED_CANDIDATE_LIMIT = 12
EMBEDDING_BATCH_SIZE = 64
RELATED_COSINE_CUTOFF = 0.565
ROOT = Path(__file__).resolve().parents[1]
IC_EMBEDDINGS_PATH = ROOT / 'database/ic_embeddings.sqlite3'
THRESHOLD_PATH = ROOT / 'database/semantic_match_threshold.json'
_STATIC_EMBEDDINGS = None

try:
    _threshold_settings = json.loads(THRESHOLD_PATH.read_text())
    if _threshold_settings.get('embedding_model') == EMBEDDING_MODEL:
        RELATED_COSINE_CUTOFF = float(_threshold_settings['threshold'])
except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
    pass


class ModelError(RuntimeError):
    """Ollama did not provide a usable response."""


def find_related_foods(ingredients, candidates):
    """Use embeddings to retrieve candidates, then classify each food pair."""
    if not ingredients or not candidates:
        return []
    ranked = _semantic_shortlists(ingredients, candidates, limit=RELATED_CANDIDATE_LIMIT)
    pairs = [(ingredient, row.get('name', ''))
             for ingredient, rows in ranked.items() for row in rows]
    if not pairs:
        return []
    from relationship_classifier import classify_pairs
    decisions = classify_pairs(pairs)
    results = []
    pair_index = 0
    for ingredient, rows in ranked.items():
        for cosine_rank, row in enumerate(rows, start=1):
            decision = decisions[pair_index]
            pair_index += 1
            if not decision['related']:
                continue
            if decision['decision_source'] == 'labeled_pair':
                reason = 'Matched a labeled food relationship example.'
            else:
                reason = (f"Local example classifier's related vote share was "
                          f"{decision['related_vote_share']:.0%} among the nearest labeled pairs.")
            results.append({
                'ingredient': ingredient,
                'candidate_id': row['candidate_id'],
                'relationship': 'classifier_confirmed_food_relation',
                'confidence': decision['decision_source'],
                'cosine_rank': cosine_rank,
                'similarity_score': row['retrieval_score'],
                'related_vote_share': decision['related_vote_share'],
                'classifier_neighbor_similarity': decision['neighbor_similarity'],
                'reason': reason,
            })
    ingredient_order = {ingredient: index for index, ingredient in enumerate(ranked)}
    return sorted(results, key=lambda row: (ingredient_order[row['ingredient']], -row['similarity_score']))


def shortlist_related_candidates(ingredient, candidates, *, limit=RELATED_CANDIDATE_LIMIT):
    """Find likely candidates by embedding similarity, without stored food links."""
    return _semantic_shortlists([ingredient], candidates, limit=limit).get(ingredient, [])


def _semantic_shortlists(ingredients, candidates, *, limit=RELATED_CANDIDATE_LIMIT):
    usable = [ingredient for ingredient in ingredients if str(ingredient).strip()]
    if not usable or not candidates or limit < 1:
        return {}
    phrases_by_candidate = []
    query_texts = {ingredient: EMBEDDING_QUERY_PREFIX + str(ingredient) for ingredient in usable}
    all_texts = list(query_texts.values())
    for candidate in candidates:
        phrases = [str(candidate.get('name', '')).strip()]
        phrases.extend(str(term).strip() for term in (candidate.get('terms') or []))
        phrases = list(dict.fromkeys(phrase for phrase in phrases if phrase))
        phrases_by_candidate.append(phrases)
        all_texts.extend(phrases)

    unique_texts = list(dict.fromkeys(all_texts))
    vectors = _load_static_candidate_vectors()
    needed_query_texts = list(query_texts.values())
    missing_candidates = [text for text in unique_texts if text not in vectors]
    missing_texts = list(dict.fromkeys([*needed_query_texts, *missing_candidates]))
    vectors.update(zip(missing_texts, _embed_texts(missing_texts)))
    ranked_by_ingredient = {ingredient: [] for ingredient in usable}
    for ingredient in usable:
        query_vector = vectors[query_texts[ingredient]]
        for candidate, phrases in zip(candidates, phrases_by_candidate):
            if not phrases:
                continue
            phrase, score = max(
                ((phrase, _cosine_similarity(query_vector, vectors[phrase])) for phrase in phrases),
                key=lambda pair: pair[1],
            )
            shortlisted = {key: value for key, value in candidate.items() if key != 'terms'}
            if phrase.casefold() != str(candidate.get('name', '')).casefold():
                shortlisted['matched_term'] = phrase
            shortlisted['retrieval_score'] = round(score, 4)
            if score >= RELATED_COSINE_CUTOFF:
                ranked_by_ingredient[ingredient].append((score, str(candidate.get('candidate_id', '')), shortlisted))
        ranked_by_ingredient[ingredient].sort(key=lambda row: (-row[0], row[1]))
    return {ingredient: [row[2] for row in ranked[:limit]]
            for ingredient, ranked in ranked_by_ingredient.items()}


def _load_static_candidate_vectors():
    """Read precomputed IC vectors once per process; diary text stays on demand."""
    global _STATIC_EMBEDDINGS
    if _STATIC_EMBEDDINGS is not None:
        return _STATIC_EMBEDDINGS
    _STATIC_EMBEDDINGS = {}
    if not IC_EMBEDDINGS_PATH.is_file():
        return _STATIC_EMBEDDINGS
    try:
        with closing(sqlite3.connect(IC_EMBEDDINGS_PATH)) as db:
            model = db.execute("SELECT value FROM metadata WHERE key='embedding_model'").fetchone()[0]
            if model == EMBEDDING_MODEL:
                _STATIC_EMBEDDINGS = {
                    text: json.loads(vector)
                    for text, vector in db.execute(
                        'SELECT text, vector FROM text_embeddings WHERE model=?', (EMBEDDING_MODEL,))
                }
    except (sqlite3.Error, KeyError, TypeError, ValueError, json.JSONDecodeError):
        _STATIC_EMBEDDINGS = {}
    return _STATIC_EMBEDDINGS


def _cosine_similarity(left, right):
    denominator = math.sqrt(sum(value * value for value in left) * sum(value * value for value in right))
    return sum(a * b for a, b in zip(left, right)) / denominator if denominator else 0.0


def _embed_texts(texts):
    """Embed a batch locally and unload it after the final batch."""
    embeddings = []
    try:
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[start:start + EMBEDDING_BATCH_SIZE]
            keep_alive = '0' if start + len(batch) == len(texts) else '30s'
            body = json.dumps({'model': EMBEDDING_MODEL, 'input': batch, 'keep_alive': keep_alive})
            with closing(HTTPConnection('127.0.0.1', 11434, timeout=90)) as connection:
                connection.request('POST', '/api/embed', body, {'Content-Type': 'application/json'})
                with connection.getresponse() as response:
                    payload = response.read()
                    if response.status != 200:
                        detail = json.loads(payload).get('error', '')
                        raise ModelError(f'Ollama embedding request failed (HTTP {response.status}): {detail}')
            result = json.loads(payload)
            embeddings.extend(result['embeddings'])
        if len(embeddings) != len(texts) or any(not vector for vector in embeddings):
            raise ValueError('Embedding count did not match input count.')
        return embeddings
    except (OSError, HTTPException) as exc:
        raise ModelError('Could not reach the local Ollama embedding model. Check that Ollama is running.') from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelError('Ollama returned unreadable embeddings.') from exc


