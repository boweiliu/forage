"""SQLite storage: one file under the app's data folder.

Raw records from outside (a Luma event, a catalog entry) are kept next to what
Forage derived from them, so a change in how they are read never needs a refetch.
"""

import sqlite3

from forage.config import db_path

# Each entry is one migration, applied once and in order; never edit a shipped one.
MIGRATIONS = ["""
CREATE TABLE IF NOT EXISTS sources (
  id            INTEGER PRIMARY KEY,
  slug          TEXT NOT NULL UNIQUE,
  kind          TEXT NOT NULL,            -- event | video | newsletter | book | review | sample
  title         TEXT NOT NULL,            -- the thing itself, as its maker named it
  field         TEXT NOT NULL DEFAULT '', -- the field of ideas it opens onto
  medium        TEXT NOT NULL DEFAULT '', -- how you enter it: "Talk + discussion", "YouTube channel"
  idea          TEXT NOT NULL DEFAULT '', -- the idea at stake, one line
  why           TEXT NOT NULL DEFAULT '',
  adventure     TEXT NOT NULL DEFAULT '', -- the way in
  ponder        TEXT NOT NULL DEFAULT '[]', -- JSON list: what you might leave thinking about
  learn         TEXT NOT NULL DEFAULT '[]', -- JSON list: concrete things you could learn
  insider       TEXT NOT NULL DEFAULT '', -- the glimpse into somebody's world
  audience      TEXT NOT NULL DEFAULT '', -- who is in the room / who it is made by
  url           TEXT NOT NULL DEFAULT '', -- where the thing itself lives
  starts_at     TEXT,                     -- events only, UTC ISO-8601
  ends_at       TEXT,
  venue         TEXT NOT NULL DEFAULT '',
  origin        TEXT NOT NULL,            -- luma | catalog | sample
  origin_id     TEXT NOT NULL,            -- id in that origin (Luma event id, catalog key)
  raw           TEXT NOT NULL DEFAULT '{}', -- the unprocessed record, as JSON
  score         REAL,                     -- 0..1, how much there is to learn here
  extractor     TEXT NOT NULL DEFAULT '', -- who wrote the derived fields (model name or "hand")
  extracted_at  TEXT,
  active        INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  UNIQUE (origin, origin_id)
);
CREATE INDEX IF NOT EXISTS sources_kind ON sources (kind, active);
CREATE INDEX IF NOT EXISTS sources_starts ON sources (starts_at);

CREATE TABLE IF NOT EXISTS kv (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
""", """
CREATE TABLE users (
  id           INTEGER PRIMARY KEY,
  email        TEXT UNIQUE,
  phone        TEXT UNIQUE,                 -- digits with a leading +, e.g. +14155550123
  name         TEXT NOT NULL DEFAULT '',
  mediums      TEXT NOT NULL DEFAULT '[]',  -- JSON list: events | places | people | sources | other
  other_text   TEXT NOT NULL DEFAULT '',
  reach        TEXT NOT NULL DEFAULT 'my-areas', -- nudge | my-areas | somewhere-new
  email_ok     INTEGER NOT NULL DEFAULT 1,
  sms_ok       INTEGER NOT NULL DEFAULT 1,
  confirmed    INTEGER NOT NULL DEFAULT 0,  -- 1 once they have followed a link sent to their address
  epoch        INTEGER NOT NULL DEFAULT 0,  -- raised to sign every other device out
  created_at   TEXT NOT NULL,
  last_seen_at TEXT
);

CREATE TABLE login_tokens (
  token_hash TEXT PRIMARY KEY,              -- sha256 of the token; the token itself is never stored
  user_id    INTEGER NOT NULL REFERENCES users(id),
  expires_at TEXT NOT NULL,
  used_at    TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE marks (
  user_id     INTEGER NOT NULL REFERENCES users(id),
  source_slug TEXT NOT NULL,
  mark        TEXT NOT NULL,                -- saved | skipped
  created_at  TEXT NOT NULL,
  PRIMARY KEY (user_id, source_slug)
);

CREATE TABLE entries (
  id          INTEGER PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id),
  source_slug TEXT,                         -- the doorway it came from, if any
  level       TEXT NOT NULL,                -- thought | thread | writeup
  body        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);

CREATE TABLE messages (
  id           INTEGER PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users(id),
  channel      TEXT NOT NULL,               -- email | sms
  kind         TEXT NOT NULL,               -- welcome | first-try | this-week | stretch | weekly-N | signin-XXXXXX
  scheduled_for TEXT NOT NULL,
  status       TEXT NOT NULL,               -- queued | sent | outbox | failed | skipped
  to_addr      TEXT NOT NULL DEFAULT '',
  subject      TEXT NOT NULL DEFAULT '',
  body         TEXT NOT NULL DEFAULT '',
  provider     TEXT NOT NULL DEFAULT '',
  provider_id  TEXT NOT NULL DEFAULT '',
  error        TEXT NOT NULL DEFAULT '',
  sent_at      TEXT,
  created_at   TEXT NOT NULL,
  UNIQUE (user_id, channel, kind)
);
CREATE INDEX messages_due ON messages (status, scheduled_for);
"""]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, script in enumerate(MIGRATIONS, start=1):
        if number <= version:
            continue
        conn.executescript(script)
        conn.execute(f"PRAGMA user_version = {number}")
        conn.commit()
