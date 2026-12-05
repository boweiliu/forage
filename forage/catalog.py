"""The starter catalog: books, channels, podcasts, newsletters and reviews, written by hand.

The files under seeds/catalog/ are the source of truth. Loading is idempotent: an entry
is matched by its key, and re-loading after an edit updates it in place.
"""

import json
import sqlite3
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from forage import sources

CATALOG_DIR = Path(__file__).resolve().parent.parent / "seeds" / "catalog"
WRITTEN_BY = "written-by-claude"
DEFAULT_SCORE = 0.7


def entries(directory: Path = CATALOG_DIR) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        for entry in json.loads(path.read_text()):
            entry["_file"] = path.name
            out.append(entry)
    return out


def load(conn: sqlite3.Connection, directory: Path = CATALOG_DIR) -> int:
    """Store every catalog entry; return how many."""
    items = entries(directory)
    keys = [e["key"] for e in items]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate catalog keys: " + ", ".join(sorted({k for k in keys if keys.count(k) > 1})))
    for entry in items:
        sources.upsert(
            conn, "catalog", entry["key"],
            kind=entry["kind"], title=entry["title"], url=entry["url"], field=entry["field"], medium=entry["medium"],
            idea=entry["idea"], learn=entry["learn"], insider=entry["insider"], audience=entry["audience"],
            adventure=entry["adventure"], ponder=entry["ponder"], raw=entry,
            score=DEFAULT_SCORE, extractor=WRITTEN_BY, extracted_at=sources.now_iso(), active=1,
        )
    return len(items)


def _probe(entry: dict[str, Any]) -> tuple[str, str, str]:
    """(key, url, verdict) where verdict is 'ok', 'blocked' (the site refuses scripts) or 'broken'."""
    request = urllib.request.Request(entry["url"], headers={"User-Agent": "Mozilla/5.0 (forage link check)"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return entry["key"], entry["url"], "ok" if response.status < 400 else "broken"
    except urllib.error.HTTPError as exc:
        return entry["key"], entry["url"], "blocked" if exc.code in {401, 403, 429} else "broken"
    except (urllib.error.URLError, TimeoutError, OSError):
        return entry["key"], entry["url"], "broken"


def check_urls(directory: Path = CATALOG_DIR) -> list[tuple[str, str, str]]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(_probe, entries(directory)))
