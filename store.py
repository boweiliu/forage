"""The one person's profile and choices, kept in a JSON file."""

import copy
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
SAMPLE_PERSON = HERE / "sample_data" / "person.json"
BLANK_PREFERENCES = {
    "categories": {},
    "new_experiences": 5,
    "stay_close": 5,
    "budget": 5,
}


def _data_dir():
    return Path(os.environ.get("FORAGE_DATA_DIR", HERE / "instance"))


def events_file():
    return Path(os.environ.get("FORAGE_EVENTS_FILE", HERE / "sample_data" / "events.json"))


def load_events():
    with open(events_file()) as handle:
        return json.load(handle)["events"]


def _sample_profile():
    with open(SAMPLE_PERSON) as handle:
        profile = json.load(handle)
    profile.pop("source", None)
    profile.pop("note", None)
    return profile


class Store:
    def __init__(self):
        self._lock = threading.Lock()
        self._path = _data_dir() / "state.json"

    def _read(self):
        if self._path.exists():
            with open(self._path) as handle:
                return json.load(handle)
        return {"profile": _sample_profile(), "signups": {}, "skips": {}}

    def _write(self, state):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        with open(temporary, "w") as handle:
            json.dump(state, handle, indent=2)
        os.replace(temporary, self._path)

    def get(self):
        with self._lock:
            return self._read()

    def update(self, change):
        """Apply change(state) under the lock and save."""
        with self._lock:
            state = self._read()
            change(state)
            self._write(state)
            return state

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def sample_profile():
        return _sample_profile()

    @staticmethod
    def blank_profile(categories):
        prefs = copy.deepcopy(BLANK_PREFERENCES)
        prefs["categories"] = {key: 5 for key in categories}
        return {"onboarded": False, "name": "", "about": "", "home_area": "mission", "familiar": [], "preferences": prefs}
