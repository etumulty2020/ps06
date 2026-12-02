"""Fixed local profiles, each with an independent personal diary database."""
from contextlib import closing
from pathlib import Path
import sqlite3

from food_diary import SCHEMA_PATH

PROFILES = {'erin': 'Erin', 'olivia': 'Olivia', 'megan': 'Megan'}
PROFILE_DIRECTORY = Path(__file__).resolve().parents[1] / 'database/private/profiles'


def profile_database(profile, *, directory=None):
    # Only these fixed identifiers can select a file; client paths are never used.
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError('Choose Erin, Olivia, or Megan.')
    return (Path(directory) if directory is not None else PROFILE_DIRECTORY) / f'{profile}.sqlite3'


def initialize_profiles(*, directory=None):
    """Create empty diaries without changing any existing diary entries."""
    for profile in PROFILES:
        path = profile_database(profile, directory=directory)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(SCHEMA_PATH.read_text())
