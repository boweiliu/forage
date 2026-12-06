"""Sources: the doorways the feed is made of.

A source is an event, a channel, a newsletter, a book or a review. The derived
fields (idea, what you could learn, the glimpse into their world) sit beside the
raw record they were derived from, which is kept as it arrived.
"""

import json
import random
import re
import sqlite3
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from forage import luma

# kind -> (what the user picks on /start, how a card labels it)
KINDS: dict[str, tuple[str, str]] = {
    "event": ("events", "Event"),
    "video": ("sources", "Watch"),
    "audio": ("sources", "Listen"),
    "newsletter": ("sources", "Read"),
    "book": ("sources", "Book"),
    "review": ("sources", "Review"),
    "sample": ("sources", "Example"),
}

JSON_FIELDS = ("ponder", "learn")

UPDATABLE = (
    "kind", "title", "field", "medium", "idea", "why", "adventure", "ponder", "learn", "insider",
    "audience", "url", "starts_at", "ends_at", "venue", "raw", "score", "extractor", "extracted_at", "active",
)


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def when(iso: str | None, tz_name: str) -> str:
    """'Sat Dec 6, 10:00 AM' for a stored UTC time, in the given timezone."""
    if not iso:
        return ""
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo(tz_name))
    return f"{moment:%a %b} {moment.day}, {moment.hour % 12 or 12}:{moment:%M %p}"


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].strip("-") or "source"


def group_of(kind: str) -> str:
    return KINDS.get(kind, ("sources", ""))[0]


def decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    out = dict(row)
    for name in JSON_FIELDS:
        out[name] = json.loads(out[name] or "[]")
    out["raw"] = json.loads(out["raw"] or "{}")
    out["original_html"] = _original_html(out)
    out["group"] = group_of(out["kind"])
    out["kind_label"] = KINDS.get(out["kind"], ("", out["kind"].title()))[1]
    return out


def _original_html(source: dict[str, Any]) -> str:
    """The source's own description, rendered as it was written (events only; catalog entries link out)."""
    if source["origin"] != "luma":
        return ""
    return luma.description_html((source["raw"].get("detail") or {}).get("description_mirror"))


def _unique_slug(conn: sqlite3.Connection, base: str) -> str:
    slug, n = base, 2
    while conn.execute("SELECT 1 FROM sources WHERE slug=?", (slug,)).fetchone():
        slug, n = f"{base}-{n}", n + 1
    return slug


def upsert(conn: sqlite3.Connection, origin: str, origin_id: str, *, slug: str | None = None, **fields: Any) -> str:
    """Insert or update the source identified by (origin, origin_id); return its slug.

    Fields left out keep their stored values, so a refresh of the raw record never
    wipes what was derived from it. `slug` only matters for a new row: it fixes the
    address the row gets (a snapshot keeps the addresses it was exported with).
    """
    for name in JSON_FIELDS:
        if name in fields and not isinstance(fields[name], str):
            fields[name] = json.dumps(fields[name])
    if "raw" in fields and not isinstance(fields["raw"], str):
        fields["raw"] = json.dumps(fields["raw"], sort_keys=True)
    unknown = set(fields) - set(UPDATABLE)
    if unknown:
        raise ValueError(f"unknown source fields: {sorted(unknown)}")

    now = now_iso()
    existing = conn.execute("SELECT slug FROM sources WHERE origin=? AND origin_id=?", (origin, origin_id)).fetchone()
    if existing:
        if fields:
            assigns = ", ".join(f"{k}=?" for k in fields)
            conn.execute(
                f"UPDATE sources SET {assigns}, updated_at=? WHERE origin=? AND origin_id=?",
                (*fields.values(), now, origin, origin_id),
            )
        conn.commit()
        return existing["slug"]

    title = fields.get("title") or origin_id
    slug = _unique_slug(conn, slug or slugify(title))
    columns = ["slug", "origin", "origin_id", "created_at", "updated_at", *fields]
    values = [slug, origin, origin_id, now, now, *fields.values()]
    conn.execute(
        f"INSERT INTO sources ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", values
    )
    conn.commit()
    return slug


def get(conn: sqlite3.Connection, slug: str) -> dict[str, Any] | None:
    return decode(conn.execute("SELECT * FROM sources WHERE slug=?", (slug,)).fetchone())


def _visible_clause(group: str | None, kind: str | None, query: str | None) -> tuple[str, list[Any]]:
    """WHERE clause for what the feed may show: active, and an event not yet over."""
    where = ["active=1", "(kind!='event' OR COALESCE(ends_at, starts_at) >= ?)"]
    args: list[Any] = [now_iso()]
    if kind:
        where.append("kind=?")
        args.append(kind)
    elif group:
        kinds = [k for k, (g, _) in KINDS.items() if g == group]
        where.append(f"kind IN ({', '.join('?' * len(kinds))})")
        args.extend(kinds)
    if query:
        like = f"%{query.lower()}%"
        where.append("(lower(title) LIKE ? OR lower(field) LIKE ? OR lower(idea) LIKE ? OR lower(learn) LIKE ?)")
        args.extend([like] * 4)
    return " AND ".join(where), args


def browse(
    conn: sqlite3.Connection, *, group: str | None = None, kind: str | None = None,
    query: str | None = None, limit: int = 24, offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Visible sources, soonest events first then catalog by score; plus the total count."""
    where, args = _visible_clause(group, kind, query)
    total = conn.execute(f"SELECT COUNT(*) FROM sources WHERE {where}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM sources WHERE {where} "
        "ORDER BY (kind!='event'), starts_at, COALESCE(score, 0) DESC, id LIMIT ? OFFSET ?",
        [*args, limit, offset],
    ).fetchall()
    return [s for s in (decode(r) for r in rows) if s], total


def daily_set(
    conn: sqlite3.Connection, day: str, *, groups: set[str] | None = None, n: int = 6, salt: str = "",
    exclude: set[str] | None = None,
) -> list[dict[str, Any]]:
    """The doorways for one day: a stable mix of what is coming up and what can be read or watched now.

    The same day and salt give the same set, so a reload does not reshuffle the feed.
    """
    wanted = groups or {"events", "sources"}
    skip = exclude or set()
    rng = random.Random(f"{day}|{salt}")
    picked: list[dict[str, Any]] = []

    if "events" in wanted:
        soon = [s for s in browse(conn, group="events", limit=120)[0] if s["slug"] not in skip]
        # prefer the near term and the ones with the most to learn
        soon = [s for s in soon if (s.get("score") or 0) >= 0.5] or soon
        rng.shuffle(soon)
        take = n if wanted == {"events"} else max(1, n // 2)
        picked.extend(soon[:take])

    if "sources" in wanted:
        pool = [s for s in browse(conn, group="sources", limit=500)[0] if s["slug"] not in skip]
        rng.shuffle(pool)
        seen_fields = {s["field"] for s in picked}
        for s in pool:
            if len(picked) >= n:
                break
            if s["field"] in seen_fields:
                continue
            seen_fields.add(s["field"])
            picked.append(s)
    return picked[:n]


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    out: dict[str, int] = {}
    for kind in KINDS:
        where, args = _visible_clause(None, kind, None)
        out[kind] = conn.execute(f"SELECT COUNT(*) FROM sources WHERE {where}", args).fetchone()[0]
    return out
