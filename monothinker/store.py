"""Where a finished monothinker lives on disk.

A record keeps the two things that matter weeks later: the reading (what the number
means, and what the words on the card said) and the raw material it was read from --
the recorded frames, when there were frames. They are kept beside each other because
the reading is a judgement, and the person is entitled to see exactly what it was a
judgement of.
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from pathlib import Path

RECORD_FILE_NAME = "record.json"
FRAMES_DIR_NAME = "frames"

# Where a reading came from. A feed is recorded; a chat history is indexed by the
# bundled skill and judged by the model the person is already talking to.
UNIT_FEED = "feed"
UNIT_CHATS = "chats"
UNIT_LABELS = {UNIT_FEED: "frames", UNIT_CHATS: "conversations"}


def new_record_id() -> str:
    """A short, unguessable id: safe to put in a link someone shares."""
    return secrets.token_hex(5)


def record_dir(data_dir: Path, record_id: str) -> Path:
    """The directory holding one record and its frames."""
    return data_dir / "records" / record_id


def is_record_id(value: str) -> bool:
    """Whether a string could be an id this app generated (and so is safe as a path part)."""
    return len(value) == 10 and all(character in "0123456789abcdef" for character in value)


def save_record(data_dir: Path, score: dict, frame_bytes: list[bytes], source: str = UNIT_FEED) -> dict:
    """Write the frames (if any) and the reading, and answer with the saved record."""
    record_id = new_record_id()
    directory = record_dir(data_dir, record_id)
    directory.mkdir(parents=True, exist_ok=True)
    frames_directory = directory / FRAMES_DIR_NAME
    names = []
    if frame_bytes:
        frames_directory.mkdir(parents=True, exist_ok=True)
        for index, payload in enumerate(frame_bytes):
            name = f"frame-{index + 1:02d}.jpg"
            (frames_directory / name).write_bytes(payload)
            names.append(name)
    record = {
        "version": 1,
        "id": record_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": source,
        "unit": UNIT_LABELS.get(source, "frames"),
        "frames": names,
        **score,
    }
    path = directory / RECORD_FILE_NAME
    partial = path.with_suffix(".json.partial")
    partial.write_text(json.dumps(record, indent=2))
    partial.replace(path)
    return record


def load_record(data_dir: Path, record_id: str) -> dict | None:
    """The record with this id, or None when there is no such record."""
    if not is_record_id(record_id):
        return None
    path = record_dir(data_dir, record_id) / RECORD_FILE_NAME
    try:
        record = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    record.setdefault("unit", UNIT_LABELS.get(str(record.get("source")), "frames"))
    record.setdefault("frames", [])
    return record


def frame_file(data_dir: Path, record_id: str, name: str) -> Path | None:
    """The file for one frame of one record, or None when the record does not hold it.

    ``name`` is checked against the record's own list of frames rather than being
    sanitised, so a crafted name cannot reach a file the record does not hold.
    """
    record = load_record(data_dir, record_id)
    if record is None or name not in (record.get("frames") or []):
        return None
    path = record_dir(data_dir, record_id) / FRAMES_DIR_NAME / name
    return path if path.is_file() else None
