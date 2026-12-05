"""Forage social components: four views of one set of records, and three ways into new ones.

Everybody in the sample cast tries things, and after each one leaves behind what they
understood. That single table is cut four ways:

    /person   one person's trail, ordered by how far each experience went
    /site     one experience through many eyes: what it reliably does to people
    /concept  one idea, and the fields of everyone who met it somewhere else
    /map      which experiences feed which ideas, and which ideas nothing feeds

and then, one step earlier, where an interest exists and nothing has happened yet:

    /next     one hop out from a topic you hold, with the reason for the hop named
    /deal     one topic at random, reported with its real distance from your trail
    /friction the topics sorted by the shape of the evening rather than its subject

Run it with `uv sync --locked` then `uv run --no-sync python app.py`, and open
http://127.0.0.1:8125/. Set FORAGE_COMPONENTS_PORT to use another port.
"""

import os
from pathlib import Path

from flask import Flask, Response, abort, redirect, render_template, request, send_file, url_for

from data import (
    add_note,
    concept_view,
    concepts,
    count_deal,
    deck_view,
    flow_view,
    friction_view,
    next_view,
    people,
    person_view,
    place,
    places,
    record_verdict,
    site_view,
)

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("FORAGE_COMPONENTS_PORT", "8125"))

app = Flask(__name__, static_folder=None, template_folder=str(HERE / "templates"))


@app.get("/")
def index() -> str:
    """The four views, each with the shape it takes and the question it answers."""
    return render_template("index.html")


@app.get("/person")
def person() -> str:
    """By person: one trail, ordered by how far each experience went."""
    chosen = request.args.get("who") or people()[0]["id"]
    view = person_view(chosen)
    if view is None:
        abort(404)
    return render_template("person.html", section="person", who=view["person"], view=view, everyone=people())


@app.get("/site")
def site() -> str:
    """By experience: what one place reliably does to people, and where they come off it."""
    chosen = place(request.args.get("place") or "") or places()[0]
    view = site_view(str(chosen["id"]))
    if view is None:
        abort(404)
    return render_template(
        "site.html",
        section="site",
        where=view["place"],
        view=view,
        all_places=places(),
        saved=request.args.get("saved") == "1",
    )


@app.get("/concept")
def concept() -> str:
    """By idea: one idea, and the fields of everyone who met it somewhere else."""
    view = concept_view(request.args.get("idea") or concepts()[0]["id"])
    if view is None:
        abort(404)
    return render_template("concept.html", section="concept", idea=view["concept"], view=view, all_concepts=concepts())


@app.get("/map")
def flow() -> str:
    """The flow: which experiences feed which ideas, and which ideas nothing feeds yet."""
    return render_template("map.html", section="map", g=flow_view())


@app.get("/next")
def one_hop() -> str:
    """New topics: one hop out from something you hold, with the reason for the hop named."""
    view = next_view(request.args.get("from"))
    if view is None:
        abort(404)
    return render_template("next.html", section="next", view=view)


@app.get("/deal")
def deal() -> str:
    """New topics: one card at random, reported with how far it actually sits from your trail."""
    already_dealt = request.args.get("card")
    if already_dealt is None:
        count_deal()
    view = deck_view(already_dealt)
    return render_template(
        "deal.html",
        section="deal",
        view=view,
        kept=request.args.get("kept") == "1",
        passed=request.args.get("passed") == "1",
    )


@app.post("/deck/verdict")
def deck_verdict():
    """Keep a dealt topic or turn it down, then deal the next one."""
    verdict = record_verdict(request.form.get("topic_id", ""), request.form.get("verdict", ""))
    if verdict is None:
        abort(400)
    if verdict == "keep":
        return redirect(url_for("deal", kept="1"))
    return redirect(url_for("deal", passed="1"))


@app.get("/friction")
def friction() -> str:
    """New topics: browsed by what you would be signing up for, not by subject."""
    return render_template("friction.html", section="friction", view=friction_view(request.args.get("kind")))


@app.post("/notes")
def notes():
    """Save a note of your own against an experience, then come back to that experience."""
    chosen = request.form.get("place_id", "")
    text = request.form.get("text", "").strip()
    if place(chosen) is None or not text:
        abort(400)
    add_note(chosen, text)
    return redirect(url_for("site", place=chosen, saved="1"))


@app.get("/assets/<basename>")
def asset(basename: str) -> Response:
    """The stylesheet and the icon."""
    mimetypes = {"style.css": "text/css", "icon.svg": "image/svg+xml"}
    if basename not in mimetypes:
        abort(404)
    return send_file(HERE / "static" / basename, mimetype=mimetypes[basename])


@app.get("/health")
def health() -> Response:
    """Whether the app is up."""
    return Response('{"status": "ok"}', mimetype="application/json")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT)
