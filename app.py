import os
import sqlite3
import time
from collections import defaultdict, deque
from functools import wraps
from urllib.parse import urlencode
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from flask import Flask, abort, g, redirect, render_template, request, send_from_directory, session
from werkzeug.wrappers import Response

from forage import accounts, config, db, drip, messaging, samples, sources

app = Flask(__name__, static_folder=None)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SHELL_ENABLED"] = bool(os.environ.get("FORAGE_SHELL_STATIC_DIR"))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = config.setting("FORAGE_SECURE_COOKIES") == "1"
app.config["PERMANENT_SESSION_LIFETIME"] = 180 * 24 * 3600
SHELL_MODULES = frozenset({"app_contract.js", "context_menu.js"})
DAY_FORMAT = "%Y-%m-%d"
BROWSE_PAGE = 24


app.secret_key = config.session_key()


# --- request plumbing --------------------------------------------------------------------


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


def current_user() -> dict[str, Any] | None:
    """The signed-in person, or None. A session from before another device confirmed the address no longer counts."""
    if "user" not in g:
        user = accounts.get(get_db(), session["uid"]) if session.get("uid") else None
        g.user = user if user and user["epoch"] == session.get("epoch") else None
    return g.user


def sign_in_device(user: dict[str, Any]) -> None:
    session.permanent = True
    session["uid"] = user["id"]
    session["epoch"] = user["epoch"]


@app.before_request
def refuse_cross_site_posts() -> Response | None:
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort(403)
    return None


@app.context_processor
def inject_user() -> dict[str, Any]:
    return {"user": current_user(), "dev_pages": dev_pages()}


def dev_pages() -> bool:
    """Prototype screens (site-owner mockups, marketing variants, project downloads) show only where this is switched on."""
    return config.setting("FORAGE_DEV_PAGES") == "1"


def dev_only(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not dev_pages():
            abort(404)
        return view(*args, **kwargs)
    return wrapper


class Throttle:
    """At most `limit` hits per `window` seconds for each key, counted in this process."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        hits = self.hits[key]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


JOIN_PER_VISITOR = Throttle(limit=10, window=3600)
JOIN_OVERALL = Throttle(limit=400, window=3600)


def visitor_key() -> str:
    """The caller's address as the router reports it, else the connection's."""
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or "unknown"


@app.template_filter("when")
def format_when(iso: str | None) -> str:
    return sources.when(iso, config.timezone_name())


def _local_path(value: str | None) -> str:
    """A same-site path from a form, else the feed: never an address on another site."""
    return value if value and value.startswith("/") and not value.startswith("//") else "/feed"


def _wanted_groups(user: dict[str, Any] | None) -> set[str] | None:
    chosen = {m for m in (user["mediums"] if user else session.get("mediums", [])) if m in {"events", "sources"}}
    return chosen or None


def _todays_picks(n: int = 6) -> list[dict[str, Any]]:
    conn, user = get_db(), current_user()
    today = datetime.now(ZoneInfo(config.timezone_name())).strftime(DAY_FORMAT)
    skipped = {s for s, m in accounts.marks(conn, user["id"]).items() if m == "skipped"} if user else set()
    return sources.daily_set(conn, today, groups=_wanted_groups(user), n=n, salt=str(user["id"]) if user else "", exclude=skipped)


# --- first minute: landing, joining, signing in ------------------------------------------


@app.get("/")
def index() -> str:
    return render_template("index.html", picks=_todays_picks(6), counts=sources.counts(get_db()))


@app.get("/join")
def join() -> str:
    return render_template("join.html", screen="join", next=_local_path(request.args.get("next")), error="")


def _link_base(channel: str) -> str | None:
    """The address a sign-in link should point at, or None when it must not be built.

    With a provider connected the link is sent to someone else, so it uses the configured
    public address only. With none connected there is nowhere to send it, so it is shown to
    the person asking, and only where FORAGE_DEMO_LINKS is on: anywhere public, showing it
    would let anyone sign in as anyone.
    """
    if messaging.provider_for(channel) is None:
        return request.host_url.rstrip("/") if config.setting("FORAGE_DEMO_LINKS") == "1" else None
    return config.setting("FORAGE_PUBLIC_URL").rstrip("/") or None


@app.post("/join")
def join_submit() -> Response | tuple[str, int] | str:
    conn = get_db()
    parsed = accounts.normalize_contact(request.form.get("contact", ""))
    next_url = _local_path(request.form.get("next"))
    if parsed is None:
        return render_template("join.html", screen="join", next=next_url, error="That does not look like an email or a phone number."), 400
    channel, address = parsed
    if not (JOIN_PER_VISITOR.allow(visitor_key()) and JOIN_OVERALL.allow("all")):
        return render_template("join.html", screen="join", next=next_url, error="Lots of people are joining right now. Please try again in a few minutes."), 429
    user = accounts.find(conn, channel, address)

    if user is None:
        user = accounts.create(conn, channel, address, request.form.get("name", ""))
        if session.get("mediums"):
            accounts.update(conn, user["id"], mediums=session.pop("mediums"))
            user = accounts.get(conn, user["id"]) or user
        sign_in_device(user)
        drip.schedule(conn, user)
        drip.send_due(conn, app.secret_key, user_id=user["id"])
        return redirect(f"/start?welcome=1&next={next_url}")

    if current_user() and current_user()["id"] == user["id"]:
        return redirect(next_url)

    base = _link_base(channel)
    if base is None:
        return render_template("join.html", screen="join", next=next_url, error="Coming back from another device is not set up yet. This device stays signed in; please try again later."), 503
    try:
        token = accounts.issue_token(conn, user["id"])
    except accounts.RateLimited:
        return render_template("join.html", screen="join", next=next_url, error="Too many links requested. Try again in an hour."), 429
    link = f"{base}/signin/{token}"
    try:
        delivery = drip.send_signin(conn, user, channel, link)
    except messaging.SendError:
        return render_template("join.html", screen="join", next=next_url, error="We could not send that just now. Please try again."), 502
    session["after_signin"] = next_url
    return render_template(
        "signin_sent.html", screen="join", channel=channel, address=address,
        demo_link=link if delivery.status == "outbox" else "",
    )


@app.get("/signin/<token>")
def signin_confirm(token: str) -> str:
    """A page with one button. The link itself changes nothing, so a link preview cannot use it up."""
    return render_template("signin.html", screen="join", token=token)


@app.post("/signin/<token>")
def signin_redeem(token: str) -> Response | tuple[str, int]:
    user = accounts.redeem_token(get_db(), token)
    if user is None:
        return render_template("join.html", screen="join", next="/feed", error="That link has expired or was already used. Ask for a new one."), 400
    sign_in_device(user)
    return redirect(_local_path(session.pop("after_signin", "/feed")))


@app.post("/signout")
def signout() -> Response:
    session.clear()
    return redirect("/")


@app.get("/unsubscribe/<token>")
def unsubscribe_confirm(token: str) -> str:
    who = drip.read_unsubscribe_token(app.secret_key, token)
    if who is None:
        abort(404)
    return render_template("unsubscribe.html", token=token, channel=who[1])


@app.post("/unsubscribe/<token>")
def unsubscribe(token: str) -> str:
    who = drip.read_unsubscribe_token(app.secret_key, token)
    if who is None:
        abort(404)
    user_id, channel = who
    accounts.update(get_db(), user_id, **{"sms_ok" if channel == "sms" else "email_ok": 0})
    return render_template("unsubscribe.html", token=token, channel=channel, done=True)


# --- choosing what to be shown ------------------------------------------------------------


@app.get("/start")
def start() -> str:
    user = current_user()
    picked = user["mediums"] if user else session.get("mediums", [])
    return render_template("start.html", screen="start", picked=picked, welcome=bool(request.args.get("welcome")), next=_local_path(request.args.get("next")))


@app.post("/start")
def start_submit() -> Response:
    chosen = [m for m in request.form.getlist("medium") if m in accounts.MEDIUMS]
    user = current_user()
    if user:
        accounts.update(get_db(), user["id"], mediums=chosen, other_text=request.form.get("other", "")[:200])
    else:
        session["mediums"] = chosen
    return redirect(_local_path(request.form.get("next")))


@app.get("/home")
def home() -> Response | str:
    user = current_user()
    if not user:
        return redirect("/join?next=/home")
    recent = accounts.entries(get_db(), user["id"])[:3]
    return render_template("home.html", screen="home", recent=recent, picks=_todays_picks(3))


@app.get("/feed")
def feed() -> str:
    conn = get_db()
    return render_template("feed.html", screen="feed", sources=_todays_picks(6), counts=sources.counts(conn))


@app.get("/browse")
def browse() -> str:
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
def source(slug: str) -> str:
    conn, user = get_db(), current_user()
    src = sources.get(conn, slug)
    if src is None:
        abort(404)
    mark = accounts.marks(conn, user["id"]).get(slug) if user else None
    return render_template("source.html", screen="feed", source=src, slug=slug, mark=mark)


@app.post("/source/<slug>/mark")
def source_mark(slug: str) -> Response:
    conn, user = get_db(), current_user()
    if sources.get(conn, slug) is None:
        abort(404)
    if not user:
        return redirect(f"/join?next=/source/{slug}")
    choice = request.form.get("mark")
    accounts.set_mark(conn, user["id"], slug, choice if choice in {"saved", "skipped"} else None)
    return redirect("/feed" if choice == "skipped" else f"/source/{slug}")


# --- what a person keeps ------------------------------------------------------------------


@app.get("/record")
def record() -> Response | str:
    user = current_user()
    slug = request.args.get("source")
    src = sources.get(get_db(), slug) if slug else None
    if not user:
        return redirect("/join?" + urlencode({"next": "/record" + (f"?source={slug}" if src else "")}))
    return render_template("record.html", screen="feed", source=src)


@app.post("/record")
def record_submit() -> Response:
    conn, user = get_db(), current_user()
    if not user:
        return redirect("/join?next=/record")
    body = request.form.get("body", "").strip()
    slug = request.form.get("source") or None
    if body:
        accounts.add_entry(conn, user["id"], body, request.form.get("level", "thought"), slug if slug and sources.get(conn, slug) else None)
    return redirect("/thread")


@app.get("/thread")
def thread() -> Response | str:
    conn, user = get_db(), current_user()
    if not user:
        return redirect("/join?next=/thread")
    marked = accounts.marks(conn, user["id"])
    saved = [s for s in (sources.get(conn, slug) for slug, m in marked.items() if m == "saved") if s]
    return render_template("thread.html", screen="thread", entries=accounts.entries(conn, user["id"]), saved=saved)


@app.get("/settings")
def settings() -> Response | str:
    user = current_user()
    if not user:
        return redirect("/join?next=/settings")
    return render_template("settings.html", screen="thread", error="", saved=False, sms_ready=messaging.provider_for("sms") is not None)


@app.post("/settings")
def settings_submit() -> Response | tuple[str, int] | str:
    conn, user = get_db(), current_user()
    if not user:
        return redirect("/join?next=/settings")
    form = request.form
    fields: dict[str, Any] = {
        "name": form.get("name", "").strip()[:80],
        "mediums": form.getlist("medium"),
        "reach": form.get("reach", user["reach"]),
        "email_ok": 1 if form.get("email_ok") else 0,
        "sms_ok": 1 if form.get("sms_ok") else 0,
    }
    added: list[str] = []
    for channel, column in (("email", "email"), ("sms", "phone")):
        raw = form.get(column, "").strip()
        if not raw:
            continue
        parsed = accounts.normalize_contact(raw)
        if parsed is None or parsed[0] != channel:
            return render_template("settings.html", screen="thread", error=f"That {column} does not look right.", saved=False, sms_ready=False), 400
        other = accounts.find(conn, channel, parsed[1])
        if other and other["id"] != user["id"]:
            return render_template("settings.html", screen="thread", error=f"That {column} already belongs to another account.", saved=False, sms_ready=False), 400
        if parsed[1] != user[column]:
            fields[column] = parsed[1]
            added.append(channel)
    accounts.update(conn, user["id"], **fields)
    if added:
        drip.schedule(conn, accounts.get(conn, user["id"]) or user, channels=added)
        drip.send_due(conn, app.secret_key, user_id=user["id"])
    g.pop("user", None)
    return render_template("settings.html", screen="thread", error="", saved=True, sms_ready=messaging.provider_for("sms") is not None)


# --- prototype screens, shown only where FORAGE_DEV_PAGES is on --------------------------


@app.get("/owner")
@dev_only
def owner() -> str:
    return render_template("owner_entry.html", screen="owners")


@app.get("/owners")
@dev_only
def owners() -> str:
    return render_template("owners.html", screen="owners")


@app.get("/claim")
@dev_only
def claim() -> str:
    return render_template("claim.html", screen="owners")


@app.get("/interested")
@dev_only
def interested() -> str:
    return render_template("interested.html", screen="owners")


@app.get("/marketing")
@dev_only
def marketing() -> str:
    return render_template("marketing.html")


@app.get("/alternatives/<direction>")
@dev_only
def alternative(direction: str) -> str:
    """Compare a variety-first or discovery-first marketing direction."""
    if direction not in {"variety", "threads"}:
        abort(404)
    return render_template(f"{direction}.html", direction=direction)


@app.get("/reference-notes")
@dev_only
def reference_notes() -> Response:
    """Download the supplied landing page reference."""
    return send_from_directory(Path("/home/user/workspace/data/.apps/forage/source"), "forage-landing-page.zip", as_attachment=True)


@app.get("/project-notes")
@dev_only
def project_notes() -> Response:
    """Download the original notes behind the Forage concept."""
    return send_from_directory(Path("/home/user/workspace/data/.apps/forage/source"), "forage-hackathon-notes.zip", as_attachment=True)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/_static/<name>")
def shell_module(name: str) -> Response:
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
