"""Moving the catalog and the read events between installs as one file.

The machine that reads events (it has the model account) exports a snapshot; an install
that cannot read events loads it. Raw records travel with the derived fields, and each
source keeps the address (slug) it was exported with.
"""

import gzip
import json
import sqlite3
from pathlib import Path
from typing import Any

from forage import sources

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "seeds" / "snapshot.json.gz"
ORIGINS = ("luma", "catalog")
CARRIED = (
    "kind", "title", "field", "medium", "idea", "why", "adventure", "ponder", "learn", "insider", "audience",
    "url", "starts_at", "ends_at", "venue", "raw", "score", "extractor", "extracted_at", "active",
)


def export(conn: sqlite3.Connection, path: Path = DEFAULT_PATH) -> int:
    """Write every luma and catalog source to `path`; return how many."""
    rows = conn.execute(
        f"SELECT slug, origin, origin_id, {', '.join(CARRIED)} FROM sources WHERE origin IN ({', '.join('?' * len(ORIGINS))}) "
        "ORDER BY origin, id",
        ORIGINS,
    ).fetchall()
    payload = [dict(r) for r in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf8", compresslevel=9) as f:
        json.dump(payload, f, separators=(",", ":"))
    return len(payload)


def load(conn: sqlite3.Connection, path: Path = DEFAULT_PATH) -> int:
    """Store every source in the snapshot, replacing what is stored for it; return how many."""
    if not path.exists():
        return 0
    with gzip.open(path, "rt", encoding="utf8") as f:
        payload: list[dict[str, Any]] = json.load(f)
    for row in payload:
        fields = {name: row[name] for name in CARRIED}
        sources.upsert(conn, row["origin"], row["origin_id"], slug=row["slug"], **fields)
    return len(payload)
