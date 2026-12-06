---
name: monothinker
description: Score how monothinker you are, from your own chat history. Indexes your local Claude Code / Codex transcripts, judges each conversation's subject, and publishes a shareable monothinker link with an emoji strip and a post you can paste anywhere. Use when someone asks "how monothinker am I", wants their chat history read back to them as a score, or wants a monothinker result from their conversations instead of their feed.
---

# Monothinker, for chat history

Monothinker is the feed test: a 0-100 score for how monoculture your information diet
is, with an emoji strip as the artifact people pass around. The web app does it for a
recorded feed. This skill does it for **your own conversations** — the same taxonomy,
the same scoring, the same shareable post, judged locally.

You do the judging. A bundled script does the indexing and the publishing.

## What you will produce

A link that looks like `http://127.0.0.1:8084/s/9ce1e99f0f`, plus the post text:

```
monothinker 23/100
🏋️🏋️🏋️💼💼🏋️🏋️💼
63% fitness & sport · 38% hustle & money
“Three accounts, eight posts, one barbell and a link in bio”
how monothinker are your chats? http://127.0.0.1:8084/s/9ce1e99f0f
```

## Step 1 — index

```sh
python3 scripts/monothinker.py index --limit 12
```

That reads `~/.claude/projects` and `~/.codex/sessions` (add `--root <dir>` for anything
else), digests up to twelve conversations spread evenly across the whole history — not
just the newest, which are usually one project — and writes them to
`.monothinker/conversations.json`.

Only what is in that file is what you read. Digests are truncated on purpose: judge the
subject, not the code.

## Step 2 — judge

Read `.monothinker/conversations.json`, then sort each conversation into exactly one lane:

```sh
python3 scripts/monothinker.py lanes
```

Rules:

- **One lane per conversation.** Use the key on the left of the list. Never invent one; an
  invented lane scores as unreadable, which is a real penalty, not a neutral choice.
- **Judge the subject, not the tool.** "Debugging our deploy script" and "debugging a
  Rust parser" are both `tech_ai`; "planning a trip to Lisbon" is `travel_outdoors` even
  though it was forty messages of Python.
- **Empty, trivial, or purely mechanical conversations** (a one-line shell command, a
  chunk of pasted logs you never discussed) are `unreadable`. Do not pad the count with
  them and do not quietly drop them: what was actually in the history is the measurement.
- **The headline** is one dry, specific, funny line about what the history keeps being.
  No emoji, no hashtags, no exclamation marks, no praise, no scolding, and no "you" — the
  strip says it, the headline only sharpens it. At most 60 characters.
- **The summary** is at most two sentences about the pattern: what keeps coming back.
- **Unseen** is three to five lanes from the taxonomy that this history never touched.
- **The nudge** is one concrete thing worth doing outside this lane, at most 90
  characters. A thing to do, not a lecture.

Write `reading.json` beside the digests:

```json
{
  "items": [
    {"n": 1, "lane": "tech_ai", "what": "debugging a python service"},
    {"n": 2, "lane": "food_cooking", "what": "sourdough starter questions"}
  ],
  "headline": "Eleven repositories and one recipe",
  "summary": "Almost everything here is a service that will not start, with a single loaf of bread hiding in the middle.",
  "unseen": ["art_design", "music", "travel_outdoors", "news_politics"],
  "nudge": "Cook something with your hands that has no error message."
}
```

## Step 3 — publish

```sh
python3 scripts/monothinker.py publish reading.json
```

The monothinker app scores the reading (entropy across the whole taxonomy — two lanes in
balance is not full marks), stores the record, and prints the number, the emoji strip, the
post and the share link. It prints everything, so paste the post wherever you like: the
share page is the link people see.

If it answers `No monothinker app at ...`, the app is not running. Start it in the
monothinker folder (`uv sync --locked`, then `uv run --no-sync python app.py`) or pass
`--url` with wherever it is.

## Using this in Codex

Codex has no skill folder, so paste this file's instructions as the message and run the
same two commands; the script is plain `python3` with no dependencies.

## Privacy, plainly

The script reads transcripts that are already yours, on your own machine. Digests go to
your local monothinker app and nowhere else; the app keeps the reading and the digests you
published under its own `data/` folder, and nothing is uploaded by this skill. The share
page is served by your own app.
