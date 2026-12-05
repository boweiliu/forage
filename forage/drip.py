"""The messages Forage sends: a sign-in link, then a short run of nudges to get a person using it.

Each nudge is queued when someone joins, and written at the moment it is sent so the
picks are current. A routine runs `python -m forage.jobs drip-run` to send what is due.
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from itsdangerous import BadSignature, URLSafeSerializer

from forage import accounts, config, messaging, sources
from forage.sources import now_iso

SMS_WINDOW = (9, 20)  # local hours in which a text may go out
MIN_GAP_HOURS = 12  # at least this long between two nudges on the same channel
WEEKLY_COUNT = 6
RETRY_FOR = timedelta(hours=2)  # how long a failed send is retried (every 10 minutes) before it is given up on

# kind -> days after joining
STEPS = (("welcome", 0), ("first-try", 1), ("this-week", 3), ("stretch", 7))


def public_url() -> str:
    """Where people reach the app, for links in messages.

    Only ever the configured address: a Host header from a request is attacker-controlled
    and must not decide where a sign-in link points.
    """
    return (config.setting("FORAGE_PUBLIC_URL") or "http://localhost:8127").rstrip("/")


def _serializer(secret_key: str) -> URLSafeSerializer:
    return URLSafeSerializer(secret_key, salt="forage-unsubscribe")


def unsubscribe_token(secret_key: str, user_id: int, channel: str) -> str:
    return _serializer(secret_key).dumps([user_id, channel])


def read_unsubscribe_token(secret_key: str, token: str) -> tuple[int, str] | None:
    try:
        user_id, channel = _serializer(secret_key).loads(token)
    except (BadSignature, ValueError, TypeError):
        return None
    return int(user_id), str(channel)


# --- queueing ---------------------------------------------------------------------------


def schedule(conn: sqlite3.Connection, user: dict[str, Any], channels: list[str] | None = None) -> int:
    """Queue the run of nudges for a person on the given channels (default: all they can receive).

    Steps already in the past are not queued, except the welcome, which goes at once.
    """
    now = datetime.now(UTC)
    joined = datetime.fromisoformat(user["created_at"].replace("Z", "+00:00"))
    queued = 0
    for channel in channels or list(accounts.reachable(user)):
        plan = [(kind, joined + timedelta(days=days)) for kind, days in STEPS]
        plan += [(f"weekly-{n}", joined + timedelta(days=7 * (n + 1))) for n in range(1, WEEKLY_COUNT + 1)]
        for kind, due in plan:
            if kind != "welcome" and due <= now:
                continue
            at = now if kind == "welcome" else due
            cursor = conn.execute(
                "INSERT OR IGNORE INTO messages (user_id, channel, kind, scheduled_for, status, created_at) "
                "VALUES (?, ?, ?, ?, 'queued', ?)",
                (user["id"], channel, kind, at.strftime("%Y-%m-%dT%H:%M:%SZ"), now_iso()),
            )
            queued += cursor.rowcount
    conn.commit()
    return queued


# --- writing ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Draft:
    subject: str
    body: str


def _tz() -> ZoneInfo:
    return ZoneInfo(config.timezone_name())


def _line(item: dict[str, Any], base: str) -> str:
    when = sources.when(item["starts_at"], config.timezone_name()) if item["kind"] == "event" else item["medium"]
    out = f"- {item['title']} ({item['kind_label']}, {when})\n"
    if item["idea"]:
        out += f'  "{item["idea"]}"\n'
    return out + f"  {base}/source/{item['slug']}\n"


def _picks(conn: sqlite3.Connection, user: dict[str, Any], n: int, salt: str, only: set[str] | None = None) -> list[dict[str, Any]]:
    mine = accounts.marks(conn, user["id"])
    skipped = {slug for slug, mark in mine.items() if mark == "skipped"}
    groups = only or {m for m in user["mediums"] if m in {"events", "sources"}} or None
    day = datetime.now(_tz()).strftime("%Y-%m-%d")
    return sources.daily_set(conn, day, groups=groups, n=n, salt=f"{user['id']}|{salt}", exclude=skipped)


def _soon(conn: sqlite3.Connection, user: dict[str, Any], days: int, n: int) -> list[dict[str, Any]]:
    mine = accounts.marks(conn, user["id"])
    horizon = (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    events, _ = sources.browse(conn, group="events", limit=200)
    soon = [e for e in events if e["starts_at"] <= horizon and mine.get(e["slug"]) != "skipped"]
    soon.sort(key=lambda e: -(e["score"] or 0))
    return soon[:n]


def write(conn: sqlite3.Connection, user: dict[str, Any], kind: str, channel: str, secret_key: str) -> Draft:
    """The words of one message, with today's picks."""
    base = public_url()
    hello = f"Hi {user['first_name']}," if user["first_name"] else "Hi,"
    unsub = f"{base}/unsubscribe/{unsubscribe_token(secret_key, user['id'], channel)}"
    feed = f"{base}/feed"

    if channel == "sms":
        texts = {
            "welcome": f"Forage: you're in. Three doorways to start, picked for you: {feed}",
            "first-try": f"Forage: tried one yet? Even ten minutes counts. Then leave a line about what you noticed: {base}/record",
            "this-week": f"Forage: what's on near you this week: {base}/browse?kind=event",
            "stretch": f"Forage: something outside your usual this week: {feed}",
        }
        text = texts.get(kind, f"Forage: this week's picks: {feed}")
        return Draft("", f"{text}\nReply STOP to opt out.")

    footer = f"\n--\nYou get this because you joined Forage. Stop these emails: {unsub}\n"
    if kind == "welcome":
        items = _picks(conn, user, 3, "welcome")
        body = (
            f"{hello}\n\nYou're in. Forage hands you one new thing at a time: an event, a book, a channel, "
            "a craft, a place, drawn from the whole range of what people do.\n\nThree to start with:\n\n"
            + "\n".join(_line(i, base) for i in items)
            + f"\nPick one and try it this week. Afterward, leave a line about what you noticed: {base}/record\n"
            f"\nSee everything: {feed}\n"
        )
        return Draft("You're in. Three places to start", body + footer)
    if kind == "first-try":
        items = _picks(conn, user, 1, "first-try")
        body = (
            f"{hello}\n\nDid you try one yet? Even ten minutes counts.\n\n"
            + (f"If you haven't, here is a small one:\n\n{_line(items[0], base)}\n" if items else "")
            + f"Whatever you did, leave one line about what you noticed. It is the part that makes it stick: {base}/record\n"
        )
        return Draft("Did you try one yet?", body + footer)
    if kind == "this-week":
        events = _soon(conn, user, 7, 4)
        listing = "\n".join(_line(e, base) for e in events) or f"Nothing new this week; see the full list: {base}/browse\n"
        body = f"{hello}\n\nHere is what is on near you in the next week, chosen for what you would come away with:\n\n{listing}\n"
        return Draft("What's on this week", body + footer)
    if kind == "stretch":
        items = _picks(conn, user, 2, "stretch")
        body = (
            f"{hello}\n\nA week in. Here are two from outside your usual. You do not have to like them; "
            f"the point is to find out.\n\n" + "\n".join(_line(i, base) for i in items) + f"\n{feed}\n"
        )
        return Draft("Something outside your usual", body + footer)
    # weekly digest
    events = _soon(conn, user, 7, 2)
    extra = _picks(conn, user, 2, kind, only={"sources"})
    body = (
        f"{hello}\n\nThis week.\n\nComing up:\n\n" + ("\n".join(_line(e, base) for e in events) or "(nothing new)\n")
        + "\nTo read, watch or listen to:\n\n" + "\n".join(_line(i, base) for i in extra) + f"\n{feed}\n"
    )
    return Draft(f"This week: {events[0]['title'] if events else 'new doorways'}"[:90], body + footer)


# --- sending ----------------------------------------------------------------------------


def _record(conn: sqlite3.Connection, message_id: int, status: str, **fields: str) -> None:
    sets = ", ".join(f"{k}=?" for k in fields)
    conn.execute(
        f"UPDATE messages SET status=?, {sets + ', ' if sets else ''}sent_at=? WHERE id=?",
        (status, *fields.values(), now_iso(), message_id),
    )
    conn.commit()


def send_due(conn: sqlite3.Connection, secret_key: str, user_id: int | None = None, limit: int = 200) -> dict[str, int]:
    """Send every queued message that has come due. Returns counts by outcome."""
    tally: dict[str, int] = {"sent": 0, "outbox": 0, "failed": 0, "skipped": 0, "waiting": 0}
    where, args = "status='queued' AND scheduled_for<=?", [now_iso()]
    if user_id is not None:
        where += " AND user_id=?"
        args.append(str(user_id))
    due = conn.execute(f"SELECT * FROM messages WHERE {where} ORDER BY scheduled_for LIMIT ?", [*args, limit]).fetchall()
    local_hour = datetime.now(_tz()).hour
    for message in due:
        user = accounts.get(conn, message["user_id"])
        address = accounts.reachable(user).get(message["channel"]) if user else None
        if not address:
            _record(conn, message["id"], "skipped", error="no longer opted in or no address")
            tally["skipped"] += 1
            continue
        if message["channel"] == "sms" and not (SMS_WINDOW[0] <= local_hour < SMS_WINDOW[1]):
            tally["waiting"] += 1  # try again on a later run, inside the window
            continue
        recent = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE user_id=? AND channel=? AND status IN ('sent','outbox') "
            "AND kind NOT LIKE 'signin-%' AND sent_at>=?",
            (message["user_id"], message["channel"], (datetime.now(UTC) - timedelta(hours=MIN_GAP_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")),
        ).fetchone()[0]
        if recent and message["kind"] != "welcome":
            tally["waiting"] += 1
            continue
        draft = write(conn, user, message["kind"], message["channel"], secret_key)
        try:
            delivery = messaging.deliver(message["channel"], address, draft.subject, draft.body)
        except messaging.SendError as exc:
            created = datetime.fromisoformat(message["created_at"].replace("Z", "+00:00"))
            if datetime.now(UTC) - created < RETRY_FOR:
                # a hiccup at the provider should not cost someone their welcome: try again shortly
                retry_at = (datetime.now(UTC) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
                conn.execute("UPDATE messages SET scheduled_for=?, error=? WHERE id=?", (retry_at, str(exc)[:300], message["id"]))
                conn.commit()
                tally["waiting"] += 1
                continue
            _record(conn, message["id"], "failed", error=str(exc)[:300], to_addr=address, subject=draft.subject, body=draft.body)
            tally["failed"] += 1
            continue
        _record(
            conn, message["id"], delivery.status, to_addr=address, subject=draft.subject, body=draft.body,
            provider=delivery.provider, provider_id=delivery.provider_id,
        )
        tally[delivery.status] += 1
    return tally


def send_signin(conn: sqlite3.Connection, user: dict[str, Any], channel: str, link: str) -> messaging.Delivery:
    """Send a one-time sign-in link now. It is recorded like any other message, except that the link itself is not kept."""
    address = user["email"] if channel == "email" else user["phone"]
    subject = "Your Forage sign-in link" if channel == "email" else ""
    body = (
        f"Tap to sign in to Forage: {link}\n\nThe link works once and expires in {accounts.TOKEN_MINUTES} minutes."
        if channel == "email" else f"Forage sign-in: {link}"
    )
    message_id = conn.execute(
        "INSERT INTO messages (user_id, channel, kind, scheduled_for, status, to_addr, subject, body, created_at) "
        "VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?)",
        (user["id"], channel, f"signin-{link[-8:]}", now_iso(), address, subject, "(one-time sign-in link, not kept)", now_iso()),
    ).lastrowid
    conn.commit()
    try:
        delivery = messaging.deliver(channel, address, subject, body)
    except messaging.SendError as exc:
        _record(conn, int(message_id or 0), "failed", error=str(exc)[:300])
        raise
    _record(conn, int(message_id or 0), delivery.status, provider=delivery.provider, provider_id=delivery.provider_id)
    return delivery
