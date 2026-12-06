#!/usr/bin/env python3
"""Monothinker, from a terminal: index your own chat history, publish a reading.

Two steps belong to you (the model running this) and two to this script:

    python3 monothinker.py index          # find and digest conversations
    ...you judge each digest, and write reading.json...
    python3 monothinker.py publish reading.json

The judgement stays where it belongs -- with the model the person is already talking
to -- and the score stays where it belongs -- in the monothinker app, so a reading
made from conversations is scored exactly like one made from a recorded feed.

Standard library only, so this file can be copied anywhere and run with any python3.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

# The lanes, as the app defines them. `lanes` prints them; the app is the authority,
# and a reading that invents a lane is counted as unreadable there.
LANES = (
    ("news_politics", "News & politics"),
    ("business_markets", "Business & markets"),
    ("tech_ai", "Tech & AI"),
    ("fitness_sport", "Fitness & sport"),
    ("comedy_memes", "Comedy & memes"),
    ("food_cooking", "Food & cooking"),
    ("fashion_beauty", "Fashion & beauty"),
    ("music", "Music"),
    ("art_design", "Art & design"),
    ("gaming", "Gaming"),
    ("science_nature", "Science & nature"),
    ("home_diy", "Home & DIY"),
    ("relationships_family", "Relationships & family"),
    ("celebrity_entertainment", "Celebrity & entertainment"),
    ("travel_outdoors", "Travel & outdoors"),
    ("hustle_money", "Hustle & money"),
    ("study_academia", "Study & academia"),
)
UNREADABLE = ("unreadable", "Unreadable (nothing legible, or nothing to judge)")
LANE_KEYS = {key for key, _ in LANES} | {UNREADABLE[0]}
DEFAULT_ROOTS = ("~/.claude/projects", "~/.codex/sessions", "~/.minds/accounts/*/projects")
DEFAULT_URL = os.environ.get("MONOTHINKER_URL", "http://127.0.0.1:8084")
DIGEST_CHARS = 1500
MAX_MESSAGES = 8


def lane_lines() -> str:
    """The taxonomy as the lines a reading should use."""
    return "\n".join(f"- {key}: {label}" for key, label in (*LANES, UNREADABLE))


def messages_in(value: object) -> list[tuple[str, str]]:
    """Every (role, text) pair inside one decoded transcript line, whatever its shape.

    Claude Code writes `{"message": {"role": ..., "content": ...}}`; Codex writes
    `{"payload": {"role": ..., "content": [{"text": ...}]}}`. Both, and anything like
    them, fall out of the same recursive walk.
    """
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        role = value.get("role")
        content = value.get("content")
        if isinstance(role, str) and isinstance(content, str):
            found.append((role, content))
        elif isinstance(role, str) and isinstance(content, list):
            texts = [
                item.get("text")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            ]
            if texts:
                found.append((role, "\n".join(texts)))
        for nested in value.values():
            found.extend(messages_in(nested))
    elif isinstance(value, list):
        for nested in value:
            found.extend(messages_in(nested))
    return found


NOISE_PREFIXES = ("<", "This is an automated notice", "Caveat:", "[Request interrupted")


def is_noise(text: str) -> bool:
    """Whether a message is harness plumbing rather than something a person said.

    Transcripts carry wrapper messages (a local-command caveat, a restart notice, an
    interrupt marker) and a history is mostly those if they are not dropped.
    """
    stripped = text.strip()
    return len(stripped) < 4 or stripped.startswith(NOISE_PREFIXES)


def digest_of(path: Path) -> str:
    """A short, readable trace of one conversation: what was asked, what came back."""
    kept: list[str] = []
    try:
        lines = path.read_text(errors="ignore").splitlines()
    except OSError:
        return ""
    for line in lines[:4000]:
        line = line.strip()
        if not line:
            continue
        try:
            decoded = json.loads(line)
        except ValueError:
            continue
        for role, text in messages_in(decoded):
            if role not in ("user", "assistant"):
                continue
            clean = " ".join(text.split())
            if not clean or is_noise(clean):
                continue
            kept.append(f"{role}: {clean[:500]}")
            if len(kept) >= MAX_MESSAGES:
                break
        if len(kept) >= MAX_MESSAGES:
            break
    return "\n".join(kept)[:DIGEST_CHARS]


def transcript_files(roots: list[Path]) -> list[Path]:
    """Every transcript file under the given roots, newest first."""
    files: list[Path] = []
    for root in roots:
        pattern = os.path.expanduser(str(root))
        matches = glob.glob(pattern) if any(mark in pattern for mark in "*?[") else [pattern]
        for match in matches:
            base = Path(match)
            if not base.is_dir():
                continue
            files.extend(path for path in base.rglob("*.jsonl") if path.is_file())
    return sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)


def spread(items: list, limit: int) -> list:
    """At most `limit` items, evenly spaced through the list, keeping both ends.

    Evenly spaced matters: the newest twelve conversations are usually one project, and
    a person's range is exactly what the newest twelve would hide.
    """
    if limit <= 0 or len(items) <= limit:
        return items
    step = (len(items) - 1) / (limit - 1)
    return [items[round(index * step)] for index in range(limit)]


def command_index(args: argparse.Namespace) -> int:
    """Digest the newest conversations, spread across the whole history, and write them out."""
    roots = [Path(root) for root in (args.root or DEFAULT_ROOTS)]
    files = transcript_files(roots)
    if not files:
        print("No transcripts found under: " + ", ".join(str(root) for root in roots), file=sys.stderr)
        print("Point at your history with --root (for example --root ~/.claude/projects).", file=sys.stderr)
        return 2

    chosen = spread(files, args.limit)
    conversations = []
    for index, path in enumerate(chosen, start=1):
        digest = digest_of(path)
        if not digest:
            continue
        conversations.append(
            {
                "n": len(conversations) + 1,
                "when": datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%d"),
                "project": path.parent.name[:80],
                "path": str(path),
                "digest": digest,
            }
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"conversations": conversations}, indent=2))
    print(f"{len(files)} transcripts found, {len(conversations)} read into {out}\n")
    for conversation in conversations:
        first = conversation["digest"].splitlines()[0] if conversation["digest"] else ""
        print(f"[{conversation['n']:2}] {conversation['when']}  {conversation['project'][:34]:34}  {first[:90]}")
    print("\nNow judge each one and write reading.json (see SKILL.md), then:")
    print(f"  python3 monothinker.py publish reading.json")
    return 0


def command_lanes(_args: argparse.Namespace) -> int:
    """Print the taxonomy."""
    print(lane_lines())
    return 0


def command_publish(args: argparse.Namespace) -> int:
    """Hand the reading to the app, which scores it and answers with the share link."""
    path = Path(args.reading)
    try:
        reading = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        print(f"Could not read {path}: {error}", file=sys.stderr)
        return 2

    items = reading.get("items") or []
    if not items:
        print("reading.json holds no items: one entry per conversation, each with a lane.", file=sys.stderr)
        return 2
    invented = sorted({str(item.get("lane")) for item in items if item.get("lane") not in LANE_KEYS})
    if invented:
        print(
            "These lanes are not in the taxonomy and will be counted as unreadable: "
            + ", ".join(invented)
            + "\nRun `python3 monothinker.py lanes` for the list.",
            file=sys.stderr,
        )

    payload = json.dumps(
        {
            "source": "chats",
            "items": [
                {
                    "n": position,
                    "lane": str(item.get("lane") or "unreadable"),
                    "what": str(item.get("what") or ""),
                }
                for position, item in enumerate(items, start=1)
            ],
            "headline": str(reading.get("headline") or ""),
            "summary": str(reading.get("summary") or ""),
            "unseen": [str(value) for value in (reading.get("unseen") or [])][:5],
            "nudge": str(reading.get("nudge") or ""),
        }
    ).encode()
    request = urllib.request.Request(
        args.url.rstrip("/") + "/api/record",
        data=payload,
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            record = json.loads(response.read())
    except urllib.error.HTTPError as error:
        print(f"The app refused the reading ({error.code}): {error.read().decode(errors='replace')[:400]}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"No monothinker app at {args.url} ({error}).", file=sys.stderr)
        print("Start it (in the monothinker folder: `uv run --no-sync python app.py`) and run this again.", file=sys.stderr)
        return 1

    url = args.url.rstrip("/") + f"/s/{record['id']}"
    strip = "".join(read.get("emoji", "") for read in record.get("reads", [])[:10])
    mix = " · ".join(
        f"{round(lane['share'] * 100)}% {lane['label'].lower()}" for lane in record["lanes"][:3]
    )
    post = "\n".join(
        line
        for line in [
            f"monothinker {record['diversity']}/100",
            strip,
            mix,
            f"\u201c{record['headline']}\u201d" if record.get("headline") else "",
            f"how monothinker are your chats? {url}",
        ]
        if line.strip()
    )
    print(f"\nmonothinker {record['diversity']}/100 — {record['tier']}")
    print(strip)
    print(mix)
    print(f"\nThe post:\n{post}\n")
    print(f"Share page: {url}")
    print(f"Record:     {args.url.rstrip('/')}/api/records/{record['id']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Monothinker from the terminal: index your chats, publish a reading.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    index = subparsers.add_parser("index", help="digest the conversations under a set of roots")
    index.add_argument("--root", action="append", help="a directory to read transcripts from (repeatable)")
    index.add_argument("--limit", type=int, default=12, help="how many conversations to digest (default 12)")
    index.add_argument("--out", default=".monothinker/conversations.json", help="where to write the digests")
    index.set_defaults(handler=command_index)

    lanes = subparsers.add_parser("lanes", help="print the lane taxonomy")
    lanes.set_defaults(handler=command_lanes)

    publish = subparsers.add_parser("publish", help="send a reading to the app and get the share link")
    publish.add_argument("reading", help="the reading.json you wrote")
    publish.add_argument("--url", default=DEFAULT_URL, help=f"where the app is (default {DEFAULT_URL})")
    publish.set_defaults(handler=command_publish)

    args = parser.parse_args()
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
