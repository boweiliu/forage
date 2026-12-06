import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from places import PLACES
from recommend import BUDGET_CAPS, CATEGORY_KEYS, TRAVEL, TRAVEL_RADIUS, rank
from store import Store, load_events

app = Flask(__name__, static_folder="static", static_url_path="/assets")
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})
store = Store()


def _clamp(value):
    return min(10, max(1, int(value)))


def _payload(state):
    events = load_events()
    ranked, categories = rank(events, state["profile"])
    return {
        "profile": state["profile"],
        "events": ranked,
        "categories": categories,
        "signups": state["signups"],
        "skips": state["skips"],
        "places": [{"key": key, "name": name} for key, (name, _, _) in PLACES.items()],
        "budget_caps": BUDGET_CAPS,
        "travel": [{"key": key, "label": label, "hint": hint} for key, label, hint, _ in TRAVEL],
    }


def _event_or_404(event_id):
    for event in load_events():
        if event["id"] == event_id:
            return event
    abort(404)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def get_state():
    return jsonify(_payload(store.get()))


@app.put("/api/profile")
def put_profile():
    body = request.get_json(force=True)

    def change(state):
        profile = state["profile"]
        prefs = profile["preferences"]
        incoming = body.get("preferences", {})
        for key, value in incoming.get("categories", {}).items():
            if key in CATEGORY_KEYS:
                prefs["categories"][key] = _clamp(value)
        if incoming.get("travel") in TRAVEL_RADIUS:
            prefs["travel"] = incoming["travel"]
        for key in ("new_experiences", "budget"):
            if key in incoming:
                prefs[key] = _clamp(incoming[key])
        if body.get("home_area") in PLACES:
            profile["home_area"] = body["home_area"]
        if isinstance(body.get("name"), str):
            profile["name"] = body["name"].strip()[:60]
        if "onboarded" in body:
            profile["onboarded"] = bool(body["onboarded"])

    return jsonify(_payload(store.update(change)))


@app.get("/sample-events.json")
def sample_events():
    """Every sample event exactly as stored."""
    return jsonify({"source": "sample", "events": load_events()})


@app.get("/api/events/<event_id>")
def get_event(event_id):
    """The event exactly as it is stored."""
    return jsonify(_event_or_404(event_id))


@app.post("/api/events/<event_id>/<choice>")
def choose(event_id, choice):
    if choice not in ("signup", "skip"):
        abort(404)
    _event_or_404(event_id)

    def change(state):
        state[choice + "s"][event_id] = Store.now()
        other = "skips" if choice == "signup" else "signups"
        state[other].pop(event_id, None)

    return jsonify(_payload(store.update(change)))


@app.delete("/api/events/<event_id>/<choice>")
def unchoose(event_id, choice):
    if choice not in ("signup", "skip"):
        abort(404)
    return jsonify(_payload(store.update(lambda state: state[choice + "s"].pop(event_id, None))))


@app.post("/api/reset")
def reset():
    blank = request.get_json(force=True, silent=True) or {}
    profile = Store.blank_profile(CATEGORY_KEYS) if blank.get("mode") == "blank" else Store.sample_profile()

    def change(state):
        state.clear()
        state.update({"profile": profile, "signups": {}, "skips": {}})

    return jsonify(_payload(store.update(change)))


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
    app.run(host="127.0.0.1", port=int(os.environ.get("FORAGE_PORT", "8123")))
