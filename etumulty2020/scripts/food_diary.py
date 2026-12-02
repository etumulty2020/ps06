"""Save self-reported food reactions in a separate local SQLite diary."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from build_ic_database import ROOT, normalize
from ingredient_dictionary import load_dictionary, ingredient_key
from ollama_model import ModelError, find_related_foods


OUTCOMES = ('tolerated', 'symptoms', 'unsure')
DIARY_PATH = ROOT / 'database/private/food_diary.sqlite3'
SCHEMA_PATH = ROOT / 'database/food_diary_schema.sql'


def record_reaction(food, outcome, *, ingredients=(), notes='', portion='',
                    ate_at=None, database=None, barcode=None):
    """Save one food exposure and return its diary entry ID."""
    food = food.strip()
    if not food:
        raise ValueError('Enter the name of the food or meal.')
    if outcome not in OUTCOMES:
        raise ValueError('Choose tolerated, symptoms, or unsure.')
    if isinstance(ingredients, str):
        raise ValueError('Provide ingredient names as a list.')

    terms = {}
    for ingredient in ingredients:
        name = ingredient.strip()
        if not name:
            raise ValueError('Ingredient names cannot be empty.')
        terms.setdefault(normalize(name), name)

    ate_at = ate_at if ate_at is not None else datetime.now(timezone.utc)
    if ate_at.utcoffset() is None:
        raise ValueError('Include a time zone with the date and time eaten.')

    path = Path(database) if database is not None else DIARY_PATH
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA foreign_keys = ON')
        db.executescript(SCHEMA_PATH.read_text())
        entry_id = db.execute(
            'INSERT INTO food_entries (food, outcome, notes, portion, ate_at) VALUES (?, ?, ?, ?, ?)',
            (food, outcome, notes.strip(), portion.strip(), ate_at.astimezone(timezone.utc).isoformat()),
        ).lastrowid
        if barcode:
            db.execute('INSERT INTO food_entry_products (entry_id, barcode) VALUES (?, ?)',
                       (entry_id, barcode))
        db.executemany(
            'INSERT INTO food_entry_ingredients VALUES (?, ?, ?)',
            ((entry_id, name, term) for term, name in terms.items()),
        )
    return entry_id


def summarize_reactions(ingredient, *, database=None, dictionary_database=None):
    """Count each meal once using exact names or approved equivalent aliases."""
    return review_history([ingredient], database=database,
                          dictionary_database=dictionary_database)['ingredients'][ingredient]


def review_history(ingredients, *, barcode=None, food=None, database=None, dictionary_database=None):
    """Keep exact/alias history separate from model-inferred related history."""
    path = Path(database) if database is not None else DIARY_PATH
    dictionary = load_dictionary(dictionary_database)
    result = {'product': dict.fromkeys(OUTCOMES, 0),
              'ingredients': {name: dict.fromkeys(OUTCOMES, 0) for name in ingredients},
              'matches': {name: [] for name in ingredients},
              'related_ingredients': {name: [] for name in ingredients},
              'related_lookup_status': 'not_needed'}
    if not path.exists():
        return result
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if barcode:
            result['product'].update(db.execute(
                """SELECT e.outcome, COUNT(*) FROM food_entries e
                   JOIN food_entry_products p ON p.entry_id = e.id
                   WHERE p.barcode = ? GROUP BY e.outcome""", (barcode,)))
        elif food and food.strip():
            for name, outcome in db.execute('SELECT food, outcome FROM food_entries'):
                if normalize(name) == normalize(food):
                    result['product'][outcome] += 1
        rows = db.execute("""SELECT e.id, e.outcome, i.ingredient
                             FROM food_entries e JOIN food_entry_ingredients i ON i.entry_id=e.id""").fetchall()
    candidate_counts = {}
    candidate_labels = {}
    candidate_meals = {}
    for entry_id, outcome, saved_name in rows:
        key = normalize(saved_name)
        candidate_labels[key] = saved_name
        candidate_counts.setdefault(key, dict.fromkeys(OUTCOMES, 0))
        meals = candidate_meals.setdefault(key, set())
        if entry_id not in meals:
            candidate_counts[key][outcome] += 1
            meals.add(entry_id)
    for name, counts in result['ingredients'].items():
        identity = ingredient_key(name, dictionary)
        seen_meals = set()
        matched = {}
        for entry_id, outcome, saved_name in rows:
            saved_identity = ingredient_key(saved_name, dictionary)
            if saved_identity == identity:
                if entry_id not in seen_meals:
                    counts[outcome] += 1
                    seen_meals.add(entry_id)
                key = normalize(saved_name)
                matched.setdefault(key, {'ingredient': saved_name,
                    'match_type': 'exact' if key == normalize(name) else 'approved_alias'})
        result['matches'][name] = list(matched.values())

    candidates = [{'candidate_id': 'diary:' + key, 'name': candidate_labels[key], 'source': 'personal_history'}
                  for key in candidate_labels]
    if ingredients and candidates:
        try:
            related = find_related_foods(ingredients, candidates)
            result['related_lookup_status'] = 'checked'
            for match in related:
                key = match['candidate_id'].removeprefix('diary:')
                # Exact and approved-alias matches are already shown in the
                # direct history table; don't duplicate them as related foods.
                if any(normalize(item['ingredient']) == key
                       for item in result['matches'].get(match['ingredient'], [])):
                    continue
                result['related_ingredients'][match['ingredient']].append({
                    'ingredient': candidate_labels[key], 'match_type': 'related_food',
                    'reason': match['reason'], 'relationship': match['relationship'],
                    'confidence': match['confidence'], 'cosine_rank': match['cosine_rank'],
                    'similarity_score': match['similarity_score'],
                    'related_vote_share': match['related_vote_share'],
                    'classifier_neighbor_similarity': match['classifier_neighbor_similarity'],
                    'counts': candidate_counts[key],
                })
                result['related_ingredients'][match['ingredient']].sort(
                    key=lambda item: item['similarity_score'], reverse=True)
        except ModelError:
            result['related_lookup_status'] = 'unavailable'
    return result


