"""Monothinker: record your feed, find out how monothinker you are, share the post.

Three beats:

1. **Record.** The page grabs frames from a screen recording (or from screenshots or a
   screen recording the person drops in). Everything is downscaled in the browser
   before it is sent, so what reaches this app is a handful of small JPEGs.
2. **Read.** `reading.read_frames` hands those frames to a vision model with a fixed
   lane taxonomy, and `reading.score_reading` turns the answer into a 0-100 score. The
   record, and the frames themselves, are kept under `data/monothinker/`.
3. **Share.** `/s/<id>` is the public side of one monothinker, and it hands out the
   post: the score, a strip of one emoji per frame, the mix, and the line that did the
   work. The post invites the next person to the test and nothing else -- Forage's way
   in lives on the result page, inside the app.

There is a second way in: `skill/` is a copy-pastable skill that indexes a person's own
chat history, has the model judge each conversation, and posts the reading to
`POST /api/record`. The app does the arithmetic for both, so a score made from
conversations means exactly what a score made from a feed means.

Run it with `uv sync --locked` then `uv run --no-sync python app.py`, and open
http://127.0.0.1:8127/. Set FORAGE_MONOTHINKER_PORT to use another port and
FORAGE_MONOTHINKER_DATA_DIR to store records somewhere else. The "Install Forage"
button points at FORAGE_INSTALL_URL (the main site by default).
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request, send_file

from reading import (
    ALLOWED_FRAME_TYPES,
    ANALYSIS_MODEL,
    MAX_FRAME_BYTES,
    MAX_FRAMES,
    LANES,
    ReadingFailed,
    posted_reading,
    read_frames,
    score_reading,
)
from share import lane_summary, share_text, strip_of
from store import UNIT_LABELS, frame_file, load_record, save_record

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("FORAGE_MONOTHINKER_PORT", "8127"))
DATA_DIR = Path(os.environ.get("FORAGE_MONOTHINKER_DATA_DIR", HERE / "data"))

# Where the Install Forage buttons go: the main Forage site in local development, a
# store listing once there is one.
INSTALL_URL = os.environ.get("FORAGE_INSTALL_URL", "http://127.0.0.1:8123/")

# The reading runs in one thread and cannot outlive this: whoever is watching the
# spinner needs an answer either way.
ANALYSIS_TIMEOUT_SECONDS = 320

# What one request may carry. The page downscales every frame to about 100 KB, so this
# only ever refuses something that did not come from the page.
MAX_REQUEST_BYTES = 30 * 1024 * 1024

app = Flask(__name__, static_folder=str(HERE / "static"), template_folder=str(HERE / "templates"))
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
_ANALYSIS_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="monothinker-read")


@app.get("/")
def index() -> str:
    """The app's page: record, read, share."""
    return render_template("index.html", config=json_config(), install_url=INSTALL_URL)


@app.get("/s/<record_id>")
def share_page(record_id: str) -> str:
    """One monothinker, as a page somebody else can open from a link."""
    record = load_record(DATA_DIR, record_id)
    if record is None:
        abort(404)
    url = request.host_url.rstrip("/") + f"/s/{record['id']}"
    return render_template(
        "share.html",
        record=record,
        post=share_text(record, url),
        strip=strip_of(record),
        mix=lane_summary(record, 4),
        install_url=INSTALL_URL,
    )


@app.get("/api/config")
def config() -> Response:
    """What the page needs before it can record anything."""
    return jsonify(json_config())


@app.get("/api/sample")
def sample() -> Response:
    """The bundled sample feed: eight frames of one very narrow scroll."""
    names = sorted(path.name for path in (HERE / "static" / "samples").glob("*.jpg"))
    return jsonify({"frames": [f"/static/samples/{name}" for name in names]})


@app.get("/api/records/<record_id>")
def record_json(record_id: str) -> Response:
    """One monothinker's reading, as data."""
    record = load_record(DATA_DIR, record_id)
    if record is None:
        return jsonify({"detail": "No monothinker with that id."}), 404
    return jsonify(record)


@app.get("/api/records/<record_id>/frames/<name>")
def record_frame(record_id: str, name: str) -> Response:
    """One frame of one monothinker: the raw material the reading was made from."""
    path = frame_file(DATA_DIR, record_id, name)
    if path is None:
        abort(404)
    return send_file(path, mimetype="image/jpeg")


@app.post("/api/analyze")
def analyze() -> Response:
    """Read the posted frames, score them, keep the result and answer with it."""
    uploads = request.files.getlist("frames")
    if not uploads:
        return jsonify({"detail": "Send at least one frame."}), 400
    if len(uploads) > MAX_FRAMES:
        return jsonify({"detail": f"Send at most {MAX_FRAMES} frames."}), 400

    payloads: list[bytes] = []
    for upload in uploads:
        if (upload.mimetype or "") not in ALLOWED_FRAME_TYPES:
            return jsonify({"detail": "Frames have to be JPEG, PNG or WebP images."}), 400
        data = upload.read()
        if not data:
            continue
        if len(data) > MAX_FRAME_BYTES:
            return jsonify({"detail": "That frame is too large; the page downscales frames before sending."}), 400
        payloads.append(data)
    if not payloads:
        return jsonify({"detail": "Every frame arrived empty."}), 400

    reading = _read_uploaded_frames(payloads)
    if isinstance(reading, Response):
        return reading
    record = save_record(DATA_DIR, score_reading(reading, len(payloads)), payloads)
    app.logger.info(
        "monothinker %s read: %s frames, %s lanes, diversity %s (%s)",
        record["id"],
        record["frames_read"],
        len(record["lanes"]),
        record["diversity"],
        record["tier"],
    )
    return jsonify(record)


@app.post("/api/record")
def record_from_reading() -> Response:
    """Take a reading that was judged elsewhere (a chat history a skill read) and publish it.

    The app does the arithmetic and owns the record, so a score made from conversations
    means exactly what a score made from a feed means. What arrives is only the judgement.
    """
    try:
        reading, source = posted_reading(request.get_json(force=True, silent=True))
    except ReadingFailed as error:
        return jsonify({"detail": str(error)}), 400
    record = save_record(DATA_DIR, score_reading(reading, len(reading["frames"])), [], source=source)
    app.logger.info(
        "monothinker %s published from %s: %s items, %s lanes, diversity %s (%s)",
        record["id"],
        source,
        len(reading["frames"]),
        len(record["lanes"]),
        record["diversity"],
        record["tier"],
    )
    return jsonify(record)


@app.get("/health")
def health() -> Response:
    """Whether the app is up."""
    return jsonify({"status": "ok"})


def _read_uploaded_frames(payloads: list[bytes]) -> dict | Response:
    """Read frames through the model, or the answer to send when the reading fails."""
    scratch = DATA_DIR / "uploads"
    scratch.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, data in enumerate(payloads):
        path = scratch / f"upload-{os.urandom(6).hex()}-{index + 1:02d}.jpg"
        path.write_bytes(data)
        paths.append(path)
    platform_hint = (request.form.get("platform_hint") or "").strip()[:120]
    try:
        future = _ANALYSIS_POOL.submit(read_frames, paths, platform_hint)
        return future.result(timeout=ANALYSIS_TIMEOUT_SECONDS)
    except FutureTimeoutError:
        return jsonify({"detail": "The reader took too long. Try again with fewer frames."}), 504
    except ReadingFailed as error:
        app.logger.warning("reading %s frames failed: %s", len(paths), error)
        return jsonify({"detail": "The reader could not make sense of those frames. Try again."}), 502
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


def json_config() -> dict:
    """The page's configuration: one object, served and also handed to the template."""
    return {
        "install_url": INSTALL_URL,
        "max_frames": MAX_FRAMES,
        "lanes": [{"key": key, "label": label, "emoji": emoji} for key, label, emoji in LANES],
        "analysis_model": ANALYSIS_MODEL,
        "units": UNIT_LABELS,
    }


def main() -> None:
    app.run(host="127.0.0.1", port=PORT)


if __name__ == "__main__":
    main()
