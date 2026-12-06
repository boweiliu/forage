"""The thing people actually share: a few lines of text and a strip of squares.

Wordle's insight was that the artifact should be readable in a group chat without a
legend: no link needed to understand it, and no explanation of what to do next. Here
the strip carries it -- one square per frame, each square the emoji of the lane that
frame was read as, so a monoculture looks like ten of the same square and a real mix
looks like ten different ones.

The app's own page builds the same text in its own script; this is the copy the share
page renders, and the layout is the one thing that must not drift between them.
"""

from __future__ import annotations

STRIP_LIMIT = 10


def strip_of(record: dict) -> str:
    """One square per frame, in scroll order."""
    reads = record.get("reads") or []
    return "".join(str(read.get("emoji") or "") for read in reads[:STRIP_LIMIT])


def lane_summary(record: dict, limit: int = 3) -> str:
    """The lanes as a one-line mix: `88% fitness & sport · 12% hustle & money`."""
    lanes = record.get("lanes") or []
    parts = [f"{round(float(lane.get('share') or 0) * 100)}% {str(lane.get('label') or '').lower()}" for lane in lanes[:limit]]
    return " · ".join(part for part in parts if part.strip())


def share_text(record: dict, url: str) -> str:
    """The post: score, strip, the mix, the line that did the work, and the invitation."""
    lines = [f"monothinker {record.get('diversity', 0)}/100", strip_of(record), lane_summary(record)]
    headline = str(record.get("headline") or "").strip()
    if headline:
        lines.append(f"\u201c{headline}\u201d")
    lines.append(f"how monothinker is your feed? {url}")
    return "\n".join(line for line in lines if line.strip())
