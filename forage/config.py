"""Where Forage keeps its data and how it reaches the outside world.

Everything is read from the environment at call time so a throwaway instance
(tests, a preview) can point at its own copy of the data.
"""

import os
from pathlib import Path


def data_dir() -> Path:
    path = Path(os.environ.get("FORAGE_DATA_DIR", "data/.apps/forage-feature"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "forage.db"


def timezone_name() -> str:
    return os.environ.get("FORAGE_TIMEZONE", "America/Los_Angeles")
