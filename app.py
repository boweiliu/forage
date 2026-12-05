import os
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, abort, g, render_template, request, send_from_directory

from forage import config, db, samples, sources

app = Flask(__name__, static_folder=None)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})

SESSION_DAY_FORMAT = "%Y-%m-%d"


def get_db() -> sqlite3.Connection:
    """One connection per request, closed when the request ends."""
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def close_db(_exc: BaseException | None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@app.template_filter("when")
def format_when(iso: str | None) -> str:
    """'Sat Dec 6, 10:00 AM' in the app's own timezone."""
    if not iso:
        return ""
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo(config.timezone_name()))
    return f"{moment:%a %b} {moment.day}, {moment.hour % 12 or 12}:{moment:%M %p}"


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
    """Today's doorways: a stable mix of upcoming events and things to read or watch."""
    conn = get_db()
    today = datetime.now(ZoneInfo(config.timezone_name())).strftime(SESSION_DAY_FORMAT)
    picks = sources.daily_set(conn, today)
    return render_template("feed.html", screen="feed", sources=picks, counts=sources.counts(conn))


BROWSE_PAGE = 24


@app.get("/browse")
def browse():
    """Everything Forage knows about, filtered by kind or searched."""
    conn = get_db()
    kind = request.args.get("kind") or None
    if kind not in sources.KINDS:
        kind = None
    query = (request.args.get("q") or "").strip() or None
    page = max(1, request.args.get("page", 1, type=int))
    items, total = sources.browse(conn, kind=kind, query=query, limit=BROWSE_PAGE, offset=(page - 1) * BROWSE_PAGE)
    return render_template(
        "browse.html", screen="feed", sources=items, total=total, kind=kind, query=query or "",
        page=page, pages=max(1, -(-total // BROWSE_PAGE)), counts=sources.counts(conn),
    )


@app.get("/source/<slug>")
def source(slug):
    src = sources.get(get_db(), slug)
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


def init_storage() -> None:
    conn = db.connect()
    samples.seed_samples(conn)
    conn.close()


if __name__ == "__main__":
    init_storage()
    app.run(host="127.0.0.1", port=int(os.environ.get("FORAGE_PORT", "8123")))
