"""Example-based final check for embedding-retrieved food relationships."""
import json
from pathlib import Path

from build_ic_database import ROOT, normalize
from ollama_model import _cosine_similarity, _embed_texts


CLASSIFIER_PATH = ROOT / 'database/semantic_relationship_classifier.json'
PAIR_PREFIX = 'Food relationship pair: '
NEIGHBOR_COUNT = 7
MIN_NEIGHBOR_SIMILARITY = 0.80
MIN_RELATED_PROBABILITY = 0.80
_MODEL = None


def pair_key(left, right):
    """Return an order-independent key for an ingredient pair."""
    return tuple(sorted((normalize(left), normalize(right))))


def pair_text(left, right):
    first, second = pair_key(left, right)
    return f'{PAIR_PREFIX}{first} || {second}'


def train_classifier(examples_path=None, output_path=None):
    """Create a compact nearest-example classifier from labeled pairs."""
    examples_path = Path(examples_path or ROOT / 'database/semantic_match_examples.jsonl')
    output_path = Path(output_path or CLASSIFIER_PATH)
    examples = [json.loads(line) for line in examples_path.read_text().splitlines() if line.strip()]
    if not examples or not any(row['label'] == 'related' for row in examples) or not any(
        row['label'] == 'unrelated' for row in examples
    ):
        raise ValueError('The relationship classifier needs both related and unrelated examples.')

    texts = [pair_text(row['query'], row['candidate']) for row in examples]
    vectors = _embed_texts(texts)
    model = {
        'embedding_model': 'snowflake-arctic-embed:22m',
        'pair_prefix': PAIR_PREFIX,
        'examples_file': str(examples_path.relative_to(ROOT)) if examples_path.is_relative_to(ROOT) else str(examples_path),
        'example_counts': {
            label: sum(row['label'] == label for row in examples)
            for label in ('related', 'unrelated')
        },
        'minimum_neighbor_similarity': MIN_NEIGHBOR_SIMILARITY,
        'minimum_related_probability': MIN_RELATED_PROBABILITY,
        'neighbor_count': NEIGHBOR_COUNT,
        'examples': [
            {'query': row['query'], 'candidate': row['candidate'], 'label': row['label'],
             'relationship': row.get('relationship'), 'vector': vector}
            for row, vector in zip(examples, vectors)
        ],
        'limitation': 'Provisional example-based classifier. Add reviewed hard negatives and semantic positives as errors are found.',
    }
    output_path.write_text(json.dumps(model, ensure_ascii=False, separators=(',', ':')) + '\n')
    global _MODEL
    _MODEL = model
    return model


def classify_pairs(pairs):
    """Classify query/candidate pairs as confirmed related or unrelated.

    Exact labeled pairs use their reviewed label. Other pairs use a cosine
    nearest-neighbor vote over pair embeddings, with a conservative confidence
    and neighbor-similarity floor.
    """
    if not pairs:
        return []
    model = _load_model()
    examples = model['examples']
    exact_labels = {pair_key(row['query'], row['candidate']): row['label'] for row in examples}
    results = [None] * len(pairs)
    unresolved = []
    for index, (left, right) in enumerate(pairs):
        label = exact_labels.get(pair_key(left, right))
        if label:
            results[index] = {
                'related': label == 'related',
                'related_vote_share': 1.0 if label == 'related' else 0.0,
                'neighbor_similarity': 1.0,
                'decision_source': 'labeled_pair',
            }
        else:
            unresolved.append((index, left, right))

    if unresolved:
        vectors = _embed_texts([pair_text(left, right) for _, left, right in unresolved])
        example_vectors = [row['vector'] for row in examples]
        for (index, _, _), vector in zip(unresolved, vectors):
            ranked = sorted(
                ((_cosine_similarity(vector, row_vector), row['label'])
                 for row, row_vector in zip(examples, example_vectors)),
                key=lambda item: item[0], reverse=True,
            )[:model['neighbor_count']]
            top_similarity = ranked[0][0] if ranked else 0.0
            weights = {'related': 0.0, 'unrelated': 0.0}
            for similarity, label in ranked:
                weights[label] += max(similarity, 0.0) ** 12
            total = sum(weights.values())
            probability = weights['related'] / total if total else 0.0
            confirmed = (
                top_similarity >= model['minimum_neighbor_similarity']
                and probability >= model['minimum_related_probability']
            )
            results[index] = {
                'related': confirmed,
                'related_vote_share': round(probability, 4),
                'neighbor_similarity': round(top_similarity, 4),
                'decision_source': 'example_neighbors',
            }
    return results


def _load_model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    if not CLASSIFIER_PATH.is_file():
        raise FileNotFoundError('Build the related-food classifier first: python3 scripts/build_relationship_classifier.py')
    _MODEL = json.loads(CLASSIFIER_PATH.read_text())
    if _MODEL.get('embedding_model') != 'snowflake-arctic-embed:22m':
        raise ValueError('The related-food classifier uses a different embedding model; rebuild it.')
    return _MODEL
