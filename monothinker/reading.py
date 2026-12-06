"""Reading a feed or a chat history, and scoring how narrow it is.

Two halves, kept apart on purpose:

- the **reading** (which lane each item belongs to, and the words that go on the
  card) is a judgement: a vision model's, when the frames are recorded; the model
  running the monothinker skill's, when the items are conversations;
- the **score** is arithmetic over the lanes the reading returned, so it is the same
  number every time for the same reading, and what it means is stated in one place
  (`diversity` below) rather than drifting with the model's mood.

Two ways to reach the model for a feed, picked by the environment: an
`ANTHROPIC_API_KEY` posts the frames to the Messages API directly; without one, a
`claude -p` subprocess reads them off disk. The keyless path needs Claude Code
installed and signed in.
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

# The lanes an item can be sorted into. A fixed list is what makes one monothinker
# comparable with the next: the score is an entropy over these lanes, so a model that
# invented its own topics each run would make two runs impossible to compare.
LANES = (
    ("news_politics", "News & politics", "📰"),
    ("business_markets", "Business & markets", "📈"),
    ("tech_ai", "Tech & AI", "🤖"),
    ("fitness_sport", "Fitness & sport", "🏋️"),
    ("comedy_memes", "Comedy & memes", "😂"),
    ("food_cooking", "Food & cooking", "🍜"),
    ("fashion_beauty", "Fashion & beauty", "👗"),
    ("music", "Music", "🎵"),
    ("art_design", "Art & design", "🎨"),
    ("gaming", "Gaming", "🎮"),
    ("science_nature", "Science & nature", "🔬"),
    ("home_diy", "Home & DIY", "🔨"),
    ("relationships_family", "Relationships & family", "👥"),
    ("celebrity_entertainment", "Celebrity & entertainment", "🎬"),
    ("travel_outdoors", "Travel & outdoors", "🏔️"),
    ("hustle_money", "Hustle & money", "💼"),
    ("study_academia", "Study & academia", "📚"),
)
UNREADABLE = "unreadable"
UNREADABLE_LABEL = "Unreadable"
UNREADABLE_EMOJI = "⬜"
LANE_LABELS = {key: label for key, label, _ in LANES}
LANE_EMOJI = {key: emoji for key, _, emoji in LANES}

# Ten frames is about one screen per second of scrolling: enough for the lanes to
# emerge, few enough that one reading stays quick. A posted reading may hold more,
# because a history has more in it.
MAX_FRAMES = 10
MAX_POSTED_ITEMS = 200
MAX_FRAME_BYTES = 6 * 1024 * 1024
ALLOWED_FRAME_TYPES = ("image/jpeg", "image/png", "image/webp")

# A reading that takes longer than this is a reading the person waiting has given up on.
TIMEOUT_SECONDS = 300

# One line to change (or MONOTHINKER_MODEL) to read frames with a different model.
ANALYSIS_MODEL = os.environ.get("MONOTHINKER_MODEL", "claude-sonnet-4-6")

# Tiers, by score, with the line that explains each. A lopsided reading can outrank
# its own arithmetic: see `tier_for`.
TIERS = (
    (15, "Monoculture", "One lane, over and over. The feed has your number."),
    (30, "Narrow", "A lane and a half. The same few things keep coming back around."),
    (50, "Settling in", "Some range here, but it keeps drifting back to the same lanes."),
    (70, "Mixed diet", "A real mix: several lanes, and none of them hogging the feed."),
    (101, "Forager", "Wide range across many lanes. This one is rare."),
)
MONOCULTURE_DOMINANCE = 0.65

SYSTEM = (
    "You read screenshots of one person's social media feed and sort what you see into a "
    "fixed list of content lanes. You are looking at a photograph of a screen: expect phone "
    "chrome, status bars, partially scrolled posts, and images with no text. Judge the post, "
    "not the app it is in."
)


class ReadingFailed(RuntimeError):
    """A reading came back unusable, or the model could not be reached."""


def lane_label(key: str) -> str:
    """The label of a lane key, including the unreadable pseudo-lane."""
    if key == UNREADABLE:
        return UNREADABLE_LABEL
    return LANE_LABELS.get(key, key.replace("_", " ").title())


def lane_emoji(key: str) -> str:
    """The square of a lane key, including the unreadable pseudo-lane."""
    return UNREADABLE_EMOJI if key == UNREADABLE else LANE_EMOJI.get(key, UNREADABLE_EMOJI)


def build_prompt(frame_names: list[str], platform_hint: str = "") -> str:
    """The reading prompt: the frames, the taxonomy, and the exact shape to answer in."""
    listing = "\n".join(f"{index + 1}. {name}" for index, name in enumerate(frame_names))
    lane_lines = "\n".join(f"- {key}: {label}" for key, label, _ in LANES)
    prompt = f"""Read these {len(frame_names)} frames, in order. Each is one moment of a scroll through one person's feed.

{listing}

For each frame, name the single dominant content lane from this fixed list (use the key on the left):

{lane_lines}
- unreadable: nothing legible (a blank screen, a wall of blur, a system dialog)

Then write the words that go on this person's shared card.

Answer with JSON only, no prose before or after, exactly this shape:

{{
  "frames": [{{"n": 1, "lane": "fitness_sport", "what": "gym mirror selfie, caption about 5am"}}],
  "headline": "one line, at most 60 characters",
  "summary": "two sentences at most, at most 220 characters, second person, about what this feed keeps showing",
  "unseen": ["three to five lane labels out of the feed's range, one to three words each, from the list above"],
  "nudge": "one concrete thing outside this feed worth a look this week, at most 90 characters"
}}

Rules:
- Every frame gets exactly one lane from the list. Never invent a lane. Never leave a frame out.
- The headline is dry, specific and a little funny, built from what is actually repeated here. No emoji, no hashtags, no exclamation marks, no praise, no scolding. Do not address the person as "you" in the headline.
- The summary describes the pattern, not the person: what keeps coming back, and how same it looks.
- The nudge is a thing worth doing, not a lecture.
- If the frames are mostly unreadable, say so plainly in the summary instead of guessing at content.
"""
    if platform_hint:
        prompt += f"\nContext given by the person: {platform_hint}\n"
    return prompt


def read_frames(image_paths: list[Path], platform_hint: str = "") -> dict:
    """Ask the model to read the frames, and answer with its raw reading.

    The keyless path copies the frames into a throwaway directory and reads them by
    relative name, so the run picks up none of the repo's own agent instructions from
    its working directory.
    """
    if not image_paths:
        raise ReadingFailed("no frames to read")
    if os.environ.get("ANTHROPIC_API_KEY"):
        text = _ask_api(build_prompt([path.name for path in image_paths], platform_hint), image_paths)
    else:
        names = [f"./{index + 1:02d}.jpg" for index in range(len(image_paths))]
        text = _ask_claude_cli(build_prompt(names, platform_hint), image_paths)
    return _parse_reading(text)


def _ask_api(prompt: str, image_paths: list[Path]) -> str:
    """One Messages API call, with every frame attached as an image block."""
    content: list[dict] = []
    for path in image_paths:
        media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.b64encode(path.read_bytes()).decode(),
                },
            }
        )
    content.append({"type": "text", "text": prompt})
    body = json.dumps(
        {
            "model": ANALYSIS_MODEL,
            "max_tokens": 2000,
            "system": SYSTEM,
            "messages": [{"role": "user", "content": content}],
        }
    ).encode()
    request = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "content-type": "application/json",
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:500]
        raise ReadingFailed(f"the Messages API refused the reading ({error.code}): {detail}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise ReadingFailed(f"the Messages API could not be reached: {error}") from error
    blocks = payload.get("content") or []
    return "\n".join(block.get("text", "") for block in blocks if block.get("type") == "text")


def _ask_claude_cli(prompt: str, image_paths: list[Path]) -> str:
    """One `claude -p` run that may read files in its own throwaway directory.

    `--tools Read` is deliberate: the run must not write, run anything or reach the web
    on the way to answering, so a prompt that goes wrong cannot change anything.
    """
    with tempfile.TemporaryDirectory(prefix="monothinker_") as workspace:
        scratch = Path(workspace)
        for index, path in enumerate(image_paths):
            (scratch / f"{index + 1:02d}.jpg").write_bytes(path.read_bytes())
        argv = [
            "claude",
            "-p",
            "--output-format",
            "json",
            "--model",
            ANALYSIS_MODEL,
            "--system-prompt",
            SYSTEM,
            "--tools",
            "Read",
            "--permission-mode",
            "bypassPermissions",
            "--no-session-persistence",
            "--",
            prompt,
        ]
        try:
            finished = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                cwd=str(scratch),
                timeout=TIMEOUT_SECONDS,
                check=False,
            )
        except FileNotFoundError as error:
            raise ReadingFailed(
                "no ANTHROPIC_API_KEY and no `claude` command to fall back on; set ANTHROPIC_API_KEY or install Claude Code"
            ) from error
        except subprocess.TimeoutExpired as error:
            raise ReadingFailed(f"the reading did not finish within {TIMEOUT_SECONDS}s") from error
    return _answer_from_cli(finished)


def _answer_from_cli(finished: subprocess.CompletedProcess) -> str:
    """The answer text of a `claude -p --output-format json` run, or why there is none.

    A failed run often explains itself only on stdout (`{"is_error": true, "result":
    "Not logged in · Please run /login"}`), with an empty stderr, so the payload is read
    before the exit code is judged.
    """
    payload: dict = {}
    try:
        decoded = json.loads(finished.stdout)
        if isinstance(decoded, dict):
            payload = decoded
    except ValueError:
        payload = {}
    if finished.returncode != 0 or payload.get("is_error") or payload.get("subtype") != "success":
        detail = (
            payload.get("result")
            or "; ".join(str(item) for item in payload.get("errors") or [])
            or finished.stderr.strip()[:300]
            or "no detail reported"
        )
        raise ReadingFailed(f"`claude -p` could not read the frames: {detail}")
    return str(payload.get("result") or "")


def _parse_reading(text: str) -> dict:
    """The JSON object inside the answer, with any code fence or prose around it removed."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    candidate = fenced.group(1) if fenced else text
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ReadingFailed("the reading contained no JSON object")
    try:
        parsed = json.loads(candidate[start : end + 1])
    except ValueError as error:
        raise ReadingFailed(f"the reading was not valid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise ReadingFailed("the reading was not a JSON object")
    return parsed


def diversity_of(counts: dict[str, int]) -> int:
    """Variety as 0-100: the entropy of the lane mix, against the whole taxonomy.

    Zero means every item came from one lane. A hundred means the items spread evenly
    across every lane in the taxonomy, which in practice never happens. Measuring
    against every lane rather than the ones seen is what stops a two-lane history
    scoring full marks for being "balanced".
    """
    total = sum(counts.values())
    if total <= 0:
        return 0
    entropy = -sum((n / total) * math.log(n / total) for n in counts.values() if n > 0)
    return max(0, min(100, round(100 * entropy / math.log(len(LANES)))))


def tier_for(diversity: int, dominant_share: float = 0.0) -> tuple[str, str]:
    """The tier name and its one-line note for a score, and how lopsided the reading was."""
    if dominant_share >= MONOCULTURE_DOMINANCE:
        return TIERS[0][1], TIERS[0][2]
    for ceiling, name, note in TIERS:
        if diversity < ceiling:
            return name, note
    return TIERS[-1][1], TIERS[-1][2]


def score_reading(reading: dict, items_sent: int) -> dict:
    """Turn one reading into the number, the tier and the words for the card.

    Items the reading did not answer for are counted as unreadable rather than dropped:
    an item that reached the reading and came back with nothing is still part of what
    was scrolled past, or of the history that was actually there.
    """
    raw_items = reading.get("frames") or reading.get("items") or []
    keyed: dict[int, dict] = {}
    if isinstance(raw_items, list):
        for item in raw_items:
            if isinstance(item, dict) and isinstance(item.get("n"), int):
                keyed[item["n"]] = item
    counts: dict[str, int] = {}
    reads: list[dict] = []
    for index in range(1, items_sent + 1):
        item = keyed.get(index) or {}
        key = str(item.get("lane") or UNREADABLE)
        if key != UNREADABLE and key not in LANE_LABELS:
            key = UNREADABLE
        counts[key] = counts.get(key, 0) + 1
        reads.append(
            {
                "n": index,
                "lane": key,
                "emoji": lane_emoji(key),
                "what": str(item.get("what") or "") or lane_label(key),
            }
        )

    total = sum(counts.values())
    ordered = sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))
    lanes = [
        {
            "key": key,
            "label": lane_label(key),
            "frames": n,
            "share": round(n / total, 3),
            "emoji": lane_emoji(key),
        }
        for key, n in ordered
    ]
    dominant_key, dominant_items = ordered[0]
    share = round(dominant_items / total, 3) if total else 0.0
    diversity = diversity_of(counts)
    tier, tier_note = tier_for(diversity, share)

    unseen = [
        _lane_text(value) for value in (reading.get("unseen") or []) if isinstance(value, str) and value.strip()
    ][:5]
    headline = str(reading.get("headline") or "").strip() or (
        f"{dominant_items} of {total} were {lane_label(dominant_key).lower()}"
    )
    summary = str(reading.get("summary") or "").strip() or (
        f"{dominant_items} of the {total} came from {lane_label(dominant_key)}."
    )

    return {
        "frames_read": total,
        "reads": reads,
        "lanes": lanes,
        "dominant_key": dominant_key,
        "dominant_label": lane_label(dominant_key),
        "dominant_share": share,
        "diversity": diversity,
        "tier": tier,
        "tier_note": tier_note,
        "headline": headline,
        "summary": summary,
        "unseen": unseen,
        "nudge": str(reading.get("nudge") or "").strip(),
        "model": ANALYSIS_MODEL,
    }


def _lane_text(value: str) -> str:
    """A lane key or label the model sent, as the label a person reads."""
    cleaned = value.strip()
    candidate = re.sub(r"[^a-z0-9]+", "_", cleaned.lower()).strip("_")
    if candidate in LANE_LABELS:
        return LANE_LABELS[candidate]
    for label in LANE_LABELS.values():
        if label.lower() == cleaned.lower():
            return label
    return cleaned


def posted_reading(body: object) -> tuple[dict, str]:
    """A reading posted by the skill, as the reading shape plus its source.

    Raises ``ReadingFailed`` with the reason when the body is not usable, so the route
    can answer 400 instead of scoring something half-understood.
    """
    if not isinstance(body, dict):
        raise ReadingFailed("the body must be a JSON object")
    items = body.get("items")
    if not isinstance(items, list) or not items:
        raise ReadingFailed("send at least one item")
    if len(items) > MAX_POSTED_ITEMS:
        raise ReadingFailed(f"send at most {MAX_POSTED_ITEMS} items")
    reading = {
        "frames": [
            {
                "n": index,
                "lane": str((item or {}).get("lane") or UNREADABLE) if isinstance(item, dict) else UNREADABLE,
                "what": str((item or {}).get("what") or "") if isinstance(item, dict) else "",
            }
            for index, item in enumerate(items, start=1)
        ],
        "headline": str(body.get("headline") or ""),
        "summary": str(body.get("summary") or ""),
        "unseen": [str(value) for value in (body.get("unseen") or [])][:5],
        "nudge": str(body.get("nudge") or ""),
    }
    source = body.get("source") if body.get("source") in ("feed", "chats") else "chats"
    return reading, source
