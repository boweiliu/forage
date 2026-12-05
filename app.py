import os
from pathlib import Path

from flask import Flask, abort, render_template, send_from_directory

app = Flask(__name__, static_folder=None)
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/start")
def start():
    return render_template("start.html", screen="start")


@app.get("/home")
def home():
    return render_template("home.html", screen="home")


@app.get("/owners")
def owners():
    return render_template("owners.html", screen="owners")


@app.get("/marketing")
def marketing():
    return render_template("marketing.html")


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
