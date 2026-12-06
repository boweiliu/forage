# Monothinker

Record twenty seconds of your feed and get a number for how monothinker you are: a
0-100 score across seventeen content lanes, an emoji strip that reads at a glance, and a
post you can paste anywhere. It is the feed test, and it hands out a link instead of a
report.

The flow:

1. **Record** — the page takes frames from a screen recording (the browser shares a
   window and samples it), or from screenshots or a screen recording the person drops in.
   Frames are downscaled in the browser, so the app only ever receives a handful of small
   JPEGs.
2. **Read** — a vision model sorts each frame into one lane of a fixed taxonomy and
   writes the headline, the summary and the nudge. `reading.score_reading` scores the
   reading: Shannon entropy over the lane mix, measured against the whole taxonomy, so two
   lanes in balance is not full marks. The tier escalates to "Monoculture" when one lane
   takes two-thirds of the scroll, whatever the number.
3. **Share** — the artifact is `monothinker 20/100` and one emoji per frame:

   ```
   monothinker 20/100
   🏋️🏋️🏋️🏋️💼🏋️🏋️💼
   75% fitness & sport · 25% hustle & money
   “Day 47 of the cut, 60g protein, 5am is a personality”
   how monothinker is your feed? <link>
   ```

   The page copies that text, posts it to X, shares it through the phone's own share
   sheet, and draws a 1080x1350 card for a feed post. `/s/<id>` is the link the post
   carries, and it is the same artifact again for whoever opens it.

Forage's way in appears once, on the result page inside the app — never on the post.

## The same test, from your chat history

`skill/` is a copy-pastable skill for Claude Code (and the same instructions work as a
Codex prompt). It indexes your own transcripts, has the model you are already talking to
judge each conversation's subject, and posts the reading to `POST /api/record`. The app
does the arithmetic for both paths, so a score made from conversations means exactly what
a score made from a feed means.

```sh
python3 skill/scripts/monothinker.py index      # digest ~/.claude/projects and ~/.codex/sessions
python3 skill/scripts/monothinker.py lanes      # the taxonomy, for the judging
python3 skill/scripts/monothinker.py publish reading.json   # score it, get the link
```

One square per conversation: `🤖🤖⬜🤖⬜⬜⬜🤖` is a history that is mostly one thing with a
few unreadable bits in it.

## Running it

```bash
uv sync --locked
uv run --no-sync python app.py
```

Then open <http://127.0.0.1:8127/>. Set `FORAGE_MONOTHINKER_PORT` for another port and
`FORAGE_MONOTHINKER_DATA_DIR` to keep records somewhere other than `data/monothinker/`.
Tests: `uv run --no-sync pytest`.

## Reading the frames

`reading.py` reaches a vision model one of two ways:

- **`ANTHROPIC_API_KEY` set** — it posts the frames to the Messages API directly.
- **No key** — it shells out to `claude -p`, which needs Claude Code installed and signed
  in, and reads the frames from a throwaway directory with the Read tool only.

`MONOTHINKER_MODEL` picks the model (default `claude-sonnet-4-6`). One reading of ten
frames costs roughly ten to fifteen cents.

## What is real and what is not

Everything except the sample feed. `static/samples/` is eight screenshots of an invented
gym feed, so the app can be tried without recording anything; the reading of it is real.
Every frame, every reading and the digests a skill published are kept under
`data/monothinker/records/`, so a score can always be checked against what it was scored
from.

The "Install Forage" button points at `FORAGE_INSTALL_URL`, which defaults to the main
site on `http://127.0.0.1:8123/`. Swap it for a store listing when there is one.
