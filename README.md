# Monothinker demo

The Monothinker flow (record your feed, read it, score it, share it) replayed from one
**real, captured reading**, so it can be demoed with no wait. This is the `monothinker-demo`
branch of the Forage repo; the app is at the repo root, like the other Forage branches.

Real Monothinker's slow step is "Reading your feed": a vision model reads the frames, which
takes up to minutes. Here that step holds for 3 seconds and answers with the captured reading.
Everything else on screen is Monothinker's own page.

## Run

```sh
uv sync --locked
uv run --no-sync python app.py     # http://127.0.0.1:8132, or set FORAGE_PORT
```

The demo path: **Try a sample feed** (or **Record my feed**, which loads the same sample
instead of asking to share a screen) -> **Read my feed** -> the score card -> **Open share page**.

- `?read=<seconds>` on the page changes how long the reading screen shows (`/?read=0` skips it,
  `/?read=8` lingers). `MONOTHINKER_DEMO_READ_SECONDS` sets the default.
- `/screens` shows the screenshots taken of the real flow, desktop and phone, and where they came from.
- `/s/<record id>` is the share page for the captured reading.

## What is real, what is replayed

| Piece | Where it comes from |
| --- | --- |
| `captured/record.json`, `captured/frames/` | One reading stored by a running Monothinker (id, model and time are in `captured/capture.json`). Unedited: the API's answer, and the frames copied from its data folder. |
| `captured/config.json` | The page config that Monothinker served at capture time (install link, frame limit, lanes). |
| `captured/screens/{desktop,mobile}/` | Full-page screenshots of the real app, at 1280 px and 390 px wide, one per step. |
| `static/`, `templates/index.html`, `templates/share.html`, `share.py` | Monothinker's own page, styles, sample frames and share text, copied from its `assets/` and `share.py` at capture time. |

Copied unchanged, with these edits (marked `demo:` in the script):

- `static/app.js`: when `config.demo` is set, **Record my feed** and **Record my screen** load the
  sample feed instead of asking to share a screen, and `/api/analyze` is called with the page's query
  string so `?read=` reaches the replay.
- `templates/*.html`: Monothinker's strict Content-Security-Policy and its inline shell script are replaced by
  the Forage shell include, a link to `demo.css`, and a small "Demo copy" line under the footer.

Only the server differs: `POST /api/analyze` here waits and returns `captured/record.json`; it never calls a model
and never writes anything.

## Capture again

From the workspace root, with Monothinker running (default `http://localhost:8084`) and one of its stored readings:

```sh
uv run --no-sync python .external_worktrees/forage-monothinker-demo/capture/capture_screens.py --record <id>
```

It only sends GET requests to Monothinker. The one request that would start a real reading is answered inside
the browser with the stored record, so nothing is written to Monothinker and no model runs. It rewrites `captured/`.
The frames are copied from Monothinker's data folder (`--data-dir`, default `data/.apps/monothinker`), because
Monothinker's own frame route answered 500 for them when this was captured.

## Layout

- `app.py`: the replay server (Flask only).
- `templates/`, `static/`: the page, copied from Monothinker plus the edits above.
- `captured/`: the raw capture.
- `capture/capture_screens.py`: how `captured/` was made.
- `app.toml`: describes the app to Imbue Studio. The demo runs without Studio.

## License

MIT, as the rest of Forage (see `LICENSE`).
