"""Monothinker demo: the real Monothinker flow, replayed from one captured reading.

Everything the page shows (the copy, the sample feed, the reading screen, the score card,
the share page) is Monothinker's own, and the reading it ends on is a real one, captured by
``capture/capture_screens.py`` from a running Monothinker. The only change in behaviour is
that ``POST /api/analyze`` does not call a model: it holds for a few seconds, so the
"Reading your feed" screen is seen, and answers with the captured reading.

Run: ``uv run --no-sync python app.py`` (port 8132, or FORAGE_PORT).
"""

import json
import os
import time
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from share import lane_summary, share_text, strip_of

ROOT = Path(__file__).resolve().parent
CAPTURED = ROOT / "captured"

RECORD = json.loads((CAPTURED / "record.json").read_text())
CONFIG = json.loads((CAPTURED / "config.json").read_text())
CAPTURE_INFO = json.loads((CAPTURED / "capture.json").read_text())
# The record as the real app's API serves it, which carries fields its file on disk omits.
RECORD.setdefault("unit", "frames")

# How long the "Reading your feed" screen shows. ?read=<seconds> on the page overrides it.
READ_SECONDS = float(os.environ.get("MONOTHINKER_DEMO_READ_SECONDS", "3"))
MAX_READ_SECONDS = 30.0

app = Flask(__name__, static_folder="static", static_url_path="/assets")
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})


def page_config() -> str:
    return json.dumps({**CONFIG, "demo": True})


def reading_seconds() -> float:
    try:
        wanted = float(request.args.get("read", READ_SECONDS))
    except ValueError:
        wanted = READ_SECONDS
    return min(max(wanted, 0.0), MAX_READ_SECONDS)


@app.get("/")
def index():
    return render_template("index.html", config_json=page_config(), install_url=CONFIG["install_url"])


@app.get("/s/<record_id>")
def share_page(record_id):
    if record_id != RECORD["id"]:
        abort(404)
    url = request.host_url.rstrip("/") + f"/s/{RECORD['id']}"
    return render_template(
        "share.html",
        record=RECORD,
        post=share_text(RECORD, url),
        strip=strip_of(RECORD),
        mix=lane_summary(RECORD, 4),
    )


@app.get("/api/config")
def config():
    return jsonify({**CONFIG, "demo": True})


@app.get("/api/sample")
def sample():
    names = sorted(path.name for path in (ROOT / "static" / "samples").glob("*.jpg"))
    return jsonify({"frames": [f"/assets/samples/{name}" for name in names]})


@app.post("/api/analyze")
def analyze():
    """Stand-in for the real reading: wait a moment, then answer with the captured one."""
    if not request.files.getlist("frames"):
        return jsonify({"detail": "Send at least one frame."}), 400
    time.sleep(reading_seconds())
    return jsonify(RECORD)


@app.get("/api/records/<record_id>")
def record_json(record_id):
    if record_id != RECORD["id"]:
        return jsonify({"detail": "No monothinker with that id."}), 404
    return jsonify(RECORD)


@app.get("/api/records/<record_id>/frames/<name>")
def record_frame(record_id, name):
    if record_id != RECORD["id"] or name not in RECORD["frames"]:
        abort(404)
    return send_from_directory(CAPTURED / "frames", name)


@app.get("/screens")
def screens():
    """The screenshots taken of the real flow, and where they came from."""
    by_device = {"desktop": [], "mobile": []}
    for path in CAPTURE_INFO["screens"]:
        device, name = path.split("/")
        by_device[device].append({"name": name, "label": name.removesuffix(".png").split("-", 1)[1].replace("-", " ")})
    return render_template("screens.html", info=CAPTURE_INFO, record=RECORD, by_device=by_device)


@app.get("/captured/<path:name>")
def captured_file(name):
    """The raw capture: screenshots, the record, the config."""
    return send_from_directory(CAPTURED, name)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/_static/<name>")
def shell_module(name):
    directory = os.environ.get("FORAGE_SHELL_STATIC_DIR")
    if not directory or name not in SHELL_MODULES:
        abort(404)
    return send_from_directory(Path(directory), name)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("FORAGE_PORT", "8132")))
