import os
from pathlib import Path

from flask import Flask, abort, render_template, send_from_directory

app = Flask(__name__, static_folder=None)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})

# A site is a doorway into a field of ideas: an idea at stake, a way in, and
# something you leave thinking about. The medium (talk, class, studio visit) is
# how you enter; the field is what you enter. This is deliberately not a list of
# things to consume or experiences to tick off.
SOURCES = {
    "complex-systems": {
        "field": "Complex systems",
        "medium": "Talk + discussion",
        "idea": "A traffic jam has no cause. The jam is the cause.",
        "why": "You asked for new fields of ideas, not new restaurants. This is a room of people circling one puzzle from different angles.",
        "adventure": "Ninety minutes, one puzzle, no background needed. You leave with a question, not a summary.",
        "ponder": ["feedback loops", "emergence", "why fixing the cause often fails"],
        "others": "3 people entered this field; one left thinking about the queue at the DMV.",
    },
    "ethnomusicology": {
        "field": "Ethnomusicology",
        "medium": "Listening session",
        "idea": "Music is a map of what a community values.",
        "why": "You wanted new fields. This is a small room where people bring one song that matters to them.",
        "adventure": "Bring one song. Leave with three from places you have never been.",
        "ponder": ["how rhythm encodes belonging", "who gets to call something folk"],
        "others": "2 people entered; one is now reading about laments.",
    },
    "behavioral-economics": {
        "field": "Behavioral economics",
        "medium": "Reading group",
        "idea": "Smart people make the same predictable mistakes.",
        "why": "You picked new sources and new ideas. This is one short paper, read together, no jargon.",
        "adventure": "One short paper, one hour. Nobody has to have read it first.",
        "ponder": ["choice architecture", "defaults as arguments"],
        "others": "5 people entered; one started noticing the forms at the DMV.",
    },
    "marine-biology": {
        "field": "Marine biology",
        "medium": "Guided walk",
        "idea": "A tide pool is a tiny civilization with rules.",
        "why": "You asked for new fields and new places. This is an hour of looking, with someone who knows what to look for.",
        "adventure": "Low tide, rubber boots, one hour. The point is to look, not to identify.",
        "ponder": ["symbiosis", "resilience under stress"],
        "others": "2 people entered; one came back at dawn to see it differently.",
    },
    "improv": {
        "field": "Improv",
        "medium": "Drop-in class",
        "idea": "Saying yes is a discipline for thinking under uncertainty.",
        "why": "You wanted a new field of ideas. Improv is less performance than a way to think on your feet.",
        "adventure": "No experience, no partner. You will be bad, on purpose.",
        "ponder": ["cooperation without a script", "what yes-and does to a conversation"],
        "others": "4 people entered; one started a weekly jam.",
    },
    "typography": {
        "field": "Typography",
        "medium": "Studio visit",
        "idea": "Every letterform is an argument about legibility.",
        "why": "You asked for new fields. This is a letterpress studio, and you set one word in metal.",
        "adventure": "Set one word. See what the press changes that the screen cannot.",
        "ponder": ["craft as argument", "why bad type feels wrong before you know why"],
        "others": "2 people entered; one now spots kerning everywhere.",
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
