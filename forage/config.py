"""Where Forage keeps its data and how it reaches the outside world.

Everything is read from the environment at call time so a throwaway instance
(tests, a preview) can point at its own copy of the data.
"""

import os
import secrets
from pathlib import Path


def data_dir() -> Path:
    path = Path(os.environ.get("FORAGE_DATA_DIR", "data/.apps/forage-feature"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "forage.db"


def timezone_name() -> str:
    return os.environ.get("FORAGE_TIMEZONE", "America/Los_Angeles")


def session_key() -> str:
    """A signing key made once and kept beside the data, so sessions and unsubscribe links survive restarts."""
    path = data_dir() / "session.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def setting(name: str) -> str:
    """A non-secret setting: the environment first, then config.env (KEY=value lines) beside the data."""
    if os.environ.get(name):
        return os.environ[name].strip()
    try:
        for line in (data_dir() / "config.env").read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name and value.strip():
                return value.strip().strip("'\"")
    except OSError:
        pass
    return ""
