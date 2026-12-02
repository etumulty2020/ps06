"""Shared approved ingredient names; never stores IC ratings or diary entries."""
from contextlib import closing
from pathlib import Path
import sqlite3

from build_ic_database import ROOT, normalize

DICTIONARY_PATH = ROOT / 'database/ingredient_dictionary.sqlite3'


def load_dictionary(database=None):
    path = Path(database) if database is not None else DICTIONARY_PATH
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        ingredients = {r['id']: dict(r) for r in db.execute('SELECT * FROM ingredients')}
        aliases = dict(db.execute('SELECT term, ingredient_id FROM aliases'))
        reference_terms = dict(db.execute('SELECT term, reference_id FROM reference_terms'))
    return {'ingredients': ingredients, 'aliases': aliases,
            'reference_terms': reference_terms}


def ingredient_key(term, dictionary):
    normalized = normalize(term)
    return dictionary['aliases'].get(normalized, 'unlisted:' + normalized)


def reference_for(term, dictionary):
    """Only approved equivalent names may share an explicit reference binding."""
    normalized = normalize(term)
    direct = dictionary['reference_terms'].get(normalized)
    if direct:
        return direct
    identity = dictionary['aliases'].get(normalized)
    if identity is None:
        return None
    matches = {reference for alias, reference in dictionary['reference_terms'].items()
               if dictionary['aliases'].get(alias) == identity}
    # Conflicting bindings require review instead of picking an arbitrary rating.
    return next(iter(matches)) if len(matches) == 1 else None
