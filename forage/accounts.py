"""People: one field to join (an email or a phone number), then links to come back.

There is no password. Joining on a device signs that device in at once, so the first
minute is not a wall. Coming back to an existing address from a new device needs a
link sent to that address; following it confirms the address and signs out every
other device, so someone who typed another person's address first cannot keep the account.
"""

import hashlib
import json
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from forage.sources import now_iso

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_MINUTES = 30
TOKENS_PER_HOUR = 5
MEDIUMS = ("events", "places", "people", "sources", "other")
REACHES = ("nudge", "my-areas", "somewhere-new")


class RateLimited(RuntimeError):
    """Too many sign-in links asked for in the last hour."""


def normalize_contact(text: str) -> tuple[str, str] | None:
    """('email', address) or ('sms', +E164 number) from whatever was typed; None if neither."""
    text = (text or "").strip()
    if "@" in text:
        address = text.lower()
        return ("email", address) if EMAIL.match(address) and len(address) <= 254 else None
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        return ("sms", "+" + digits) if 8 <= len(digits) <= 15 else None
    if len(digits) == 10:
        return "sms", "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "sms", "+" + digits
    return None


def decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    user = dict(row)
    user["mediums"] = json.loads(user["mediums"] or "[]")
    user["first_name"] = (user["name"] or "").split(" ")[0]
    return user


def get(conn: sqlite3.Connection, user_id: int) -> dict[str, Any] | None:
    return decode(conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())


def find(conn: sqlite3.Connection, channel: str, address: str) -> dict[str, Any] | None:
    column = "email" if channel == "email" else "phone"
    return decode(conn.execute(f"SELECT * FROM users WHERE {column}=?", (address,)).fetchone())


def create(conn: sqlite3.Connection, channel: str, address: str, name: str = "") -> dict[str, Any]:
    column = "email" if channel == "email" else "phone"
    now = now_iso()
    cursor = conn.execute(
        f"INSERT INTO users ({column}, name, created_at, last_seen_at) VALUES (?, ?, ?, ?)",
        (address, name.strip()[:80], now, now),
    )
    conn.commit()
    user = get(conn, int(cursor.lastrowid or 0))
    assert user is not None
    return user


def reachable(user: dict[str, Any]) -> dict[str, str]:
    """The channels we may write to and where: {'email': address, 'sms': number}."""
    out: dict[str, str] = {}
    if user["email"] and user["email_ok"]:
        out["email"] = user["email"]
    if user["phone"] and user["sms_ok"]:
        out["sms"] = user["phone"]
    return out


def issue_token(conn: sqlite3.Connection, user_id: int) -> str:
    """A fresh single-use sign-in token, valid for TOKEN_MINUTES. Only its hash is stored."""
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    recent = conn.execute(
        "SELECT COUNT(*) FROM login_tokens WHERE user_id=? AND created_at>=?", (user_id, hour_ago)
    ).fetchone()[0]
    if recent >= TOKENS_PER_HOUR:
        raise RateLimited("too many sign-in links requested; try again in an hour")
    token = secrets.token_urlsafe(24)
    expires = (datetime.now(UTC) + timedelta(minutes=TOKEN_MINUTES)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO login_tokens (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (_hash(token), user_id, expires, now_iso()),
    )
    conn.commit()
    return token


def redeem_token(conn: sqlite3.Connection, token: str) -> dict[str, Any] | None:
    """Spend a token: confirm the address, sign out other devices, return the user (or None)."""
    row = conn.execute(
        "SELECT user_id FROM login_tokens WHERE token_hash=? AND used_at IS NULL AND expires_at>=?",
        (_hash(token), now_iso()),
    ).fetchone()
    if row is None:
        return None
    conn.execute("UPDATE login_tokens SET used_at=? WHERE token_hash=?", (now_iso(), _hash(token)))
    conn.execute("UPDATE users SET confirmed=1, epoch=epoch+1 WHERE id=?", (row["user_id"],))
    conn.commit()
    return get(conn, row["user_id"])


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def touch(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE users SET last_seen_at=? WHERE id=?", (now_iso(), user_id))
    conn.commit()


def update(conn: sqlite3.Connection, user_id: int, **fields: Any) -> None:
    allowed = {"name", "mediums", "other_text", "reach", "email_ok", "sms_ok", "phone", "email"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"unknown user fields: {sorted(unknown)}")
    if "mediums" in fields:
        fields["mediums"] = json.dumps([m for m in fields["mediums"] if m in MEDIUMS])
    if "reach" in fields and fields["reach"] not in REACHES:
        del fields["reach"]
    if not fields:
        return
    assigns = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE users SET {assigns} WHERE id=?", (*fields.values(), user_id))
    conn.commit()


# --- what a person keeps ------------------------------------------------------------


def set_mark(conn: sqlite3.Connection, user_id: int, slug: str, mark: str | None) -> None:
    if mark is None:
        conn.execute("DELETE FROM marks WHERE user_id=? AND source_slug=?", (user_id, slug))
    else:
        conn.execute(
            "INSERT INTO marks (user_id, source_slug, mark, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id, source_slug) DO UPDATE SET mark=excluded.mark, created_at=excluded.created_at",
            (user_id, slug, mark, now_iso()),
        )
    conn.commit()


def marks(conn: sqlite3.Connection, user_id: int) -> dict[str, str]:
    return {r["source_slug"]: r["mark"] for r in conn.execute("SELECT source_slug, mark FROM marks WHERE user_id=?", (user_id,))}


def add_entry(conn: sqlite3.Connection, user_id: int, body: str, level: str = "thought", slug: str | None = None) -> None:
    level = level if level in {"thought", "thread", "writeup"} else "thought"
    conn.execute(
        "INSERT INTO entries (user_id, source_slug, level, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, slug, level, body.strip()[:5000], now_iso()),
    )
    conn.commit()


def entries(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT e.*, s.title AS source_title, s.field AS source_field FROM entries e "
        "LEFT JOIN sources s ON s.slug = e.source_slug WHERE e.user_id=? ORDER BY e.id DESC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]
