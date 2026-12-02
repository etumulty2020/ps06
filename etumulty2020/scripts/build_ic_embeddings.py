"""Precompute text vectors for the shared IC references and their linked terms."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from build_ic_database import ROOT
from ingredient_dictionary import load_dictionary
from ollama_model import EMBEDDING_MODEL, _embed_texts


OUTPUT = ROOT / 'database/ic_embeddings.sqlite3'


def linked_texts(reference_database=None, dictionary_database=None):
    reference_database = Path(reference_database or ROOT / 'database/ic_reference.sqlite3')
    dictionary_database = Path(dictionary_database or ROOT / 'database/ingredient_dictionary.sqlite3')
    dictionary = load_dictionary(dictionary_database)
    with closing(sqlite3.connect(reference_database)) as db:
        names = [row[0] for row in db.execute('SELECT name FROM ic_references ORDER BY id')]
    return sorted(set(names) | set(dictionary['reference_terms']))


def build(destination=None):
    destination = Path(destination or OUTPUT)
    texts = linked_texts()
    vectors = _embed_texts(texts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.sqlite3', delete=False) as file:
        temporary = Path(file.name)
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute('CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE text_embeddings (text TEXT PRIMARY KEY, model TEXT NOT NULL, vector TEXT NOT NULL)')
            db.executemany('INSERT INTO metadata VALUES (?,?)', [
                ('embedding_model', EMBEDDING_MODEL),
                ('text_count', str(len(texts))),
            ])
            db.executemany('INSERT INTO text_embeddings VALUES (?,?,?)', [
                (text, EMBEDDING_MODEL, json.dumps(vector, separators=(',', ':')))
                for text, vector in zip(texts, vectors)
            ])
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination, len(texts)


if __name__ == '__main__':
    path, count = build()
    print(f'Wrote {count} IC text embeddings to {path}')
