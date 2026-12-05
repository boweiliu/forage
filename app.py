import os
from pathlib import Path

from flask import Flask, abort, render_template, send_from_directory

app = Flask(__name__, static_folder=None)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})

SOURCES = {
    "salsa-night": {
        "type": "Event",
        "title": "Salsa night at La Pe\u00f1a",
        "facts": [("When", "Thursdays, 8pm"), ("Where", "La Pe\u00f1a Cultural Center"), ("Cost", "Free")],
        "why": "You picked new events and said you'd go somewhere you'd never go. It's a ten-minute walk, beginner-friendly, and no partner needed.",
        "others": "6 people in your mediums foraged this.",
    },
    "ethiopian-spot": {
        "type": "Place",
        "title": "A new Ethiopian spot",
        "facts": [("Where", "Telegraph Ave"), ("Best for", "a slow dinner"), ("Cost", "$$")],
        "why": "You asked for new places and food you haven't tried.",
        "others": "3 people foraged this last month.",
    },
    "naturalist-walks": {
        "type": "Person",
        "title": "A local naturalist to follow",
        "facts": [("Where", "weekly walks"), ("Known for", "bird calls")],
        "why": "You picked new people. The walks are small and welcoming to beginners.",
        "others": "4 people follow them.",
    },
    "archive-grid": {
        "type": "Source",
        "title": "@archivegrid",
        "facts": [("Format", "image feed"), ("Length", "5 min a day")],
        "why": "You picked new sources. Old maps, one story each.",
        "others": "9 people read this.",
    },
    "tiny-book-club": {
        "type": "Event",
        "title": "Tiny Book Club",
        "facts": [("When", "Sundays"), ("Where", "A living room in North Berkeley"), ("Size", "6 people")],
        "why": "Small, low-stakes, and a different crowd than your usual.",
        "others": "5 people foraged this.",
    },
    "grain-of-sand": {
        "type": "Source",
        "title": "A short film: 'Grain of Sand'",
        "facts": [("Format", "12-min film"), ("Where", "streaming, free")],
        "why": "You picked new sources. A 12-minute film, no trailer.",
        "others": "2 people watched this.",
    },
}


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/start")
def start():
    return render_template("start.html", screen="start")


@app.get("/home")
def home():
    return render_template("home.html", screen="home")


@app.get("/owner")
def owner():
    return render_template("owner_entry.html", screen="owners")


@app.get("/owners")
def owners():
    return render_template("owners.html", screen="owners")


@app.get("/marketing")
def marketing():
    return render_template("marketing.html")


@app.get("/feed")
def feed():
    return render_template("feed.html", screen="feed", sources=SOURCES)


@app.get("/source/<slug>")
def source(slug):
    src = SOURCES.get(slug)
    if src is None:
        abort(404)
    return render_template("source.html", screen="feed", source=src, slug=slug)


@app.get("/record")
def record():
    return render_template("record.html", screen="feed")


@app.get("/thread")
def thread():
    return render_template("thread.html", screen="thread")


@app.get("/settings")
def settings():
    return render_template("settings.html", screen="thread")


@app.get("/claim")
def claim():
    return render_template("claim.html", screen="owners")


@app.get("/interested")
def interested():
    return render_template("interested.html", screen="owners")


@app.get("/alternatives/<direction>")
def alternative(direction):
    """Compare a variety-first or discovery-first marketing direction."""
    if direction not in {"variety", "threads"}:
        abort(404)
    return render_template(f"{direction}.html", direction=direction)


@app.get("/reference-notes")
def reference_notes():
    """Download the supplied landing page reference."""
    return send_from_directory(Path("/home/user/workspace/data/.apps/forage/source"), "forage-landing-page.zip", as_attachment=True)


@app.get("/project-notes")
def project_notes():
    """Download the original notes behind the Forage concept."""
    return send_from_directory(Path("/home/user/workspace/data/.apps/forage/source"), "forage-hackathon-notes.zip", as_attachment=True)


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
