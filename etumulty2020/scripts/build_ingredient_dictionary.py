"""Build the shared dictionary separately from sourced ratings and private diaries."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from build_ic_database import ROOT, normalize


def build(destination=None):
    destination = Path(destination) if destination else ROOT / 'database/ingredient_dictionary.sqlite3'
    catalog = json.loads((ROOT / 'database/ingredient_catalog.json').read_text())
    seed = json.loads((ROOT / 'database/ic_seed.json').read_text())
    additions = json.loads((ROOT / 'database/ingredient_dictionary_seed.json').read_text())
    ingredients, aliases, bindings = {}, {}, {}

    def add_group(row, basis):
        identity = row['id']
        ingredients[identity] = tuple(row.get(k) for k in ('id', 'name', 'category', 'description', 'source_url'))
        for term in [row['name'], *row['terms']]:
            term = normalize(term)
            if term in aliases and aliases[term][0] != identity:
                raise ValueError(f'Conflicting approved alias: {term}')
            aliases[term] = (identity, basis)

    for row in catalog:
        add_group(row, 'Existing ingredient catalog: ' + row['source_url'])
    for row in additions['approved_alias_groups']:
        add_group(row, row['approval_basis'])

    def add_term(term):
        normalized = normalize(term)
        if normalized not in aliases:
            identity = 'term:' + normalized
            ingredients[identity] = (identity, term, None, None, None)
            aliases[normalized] = (identity, 'Original label term only; no synonym equivalence inferred.')
        return aliases[normalized][0]

    for row in seed['references']:
        for term in row['match_terms']:
            add_term(term)
            if normalize(term) in bindings:
                raise ValueError('Duplicate reference term: ' + term)
            bindings[normalize(term)] = row['id']
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.sqlite3', delete=False) as f:
        temporary = Path(f.name)
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.executescript((ROOT / 'database/ingredient_dictionary_schema.sql').read_text())
            db.executemany('INSERT INTO ingredients VALUES (?,?,?,?,?)', ingredients.values())
            db.executemany('INSERT INTO aliases VALUES (?,?,?)', [(t, *v) for t, v in aliases.items()])
            db.executemany('INSERT INTO reference_terms VALUES (?,?)', bindings.items())
            if db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Invalid dictionary links')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


if __name__ == '__main__':
    print(build())
