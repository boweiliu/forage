"""Real San Francisco events, read from Luma's public discover page.

This uses the same endpoints Luma's own website calls for the page at lu.ma/sf, with
no account: a listing page of events, then one detail record per event that holds the
full description. Both are kept exactly as they arrive.
"""

import html
import json
import math
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

API = "https://api.lu.ma"
SF_PLACE = "discplace-BDj7GNbGlsF7Cka"
USER_AGENT = "forage-event-reader/0.1 (a student project reading public event listings)"
PAUSE_SECONDS = 0.3


def _get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def iso_z(stamp: str | None) -> str | None:
    """Luma sends '2026-12-05T17:00:00.000Z'; keep the store's plain 'Z' form so strings sort and compare."""
    if not stamp:
        return None
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# Luma's own SF page leans heavily toward tech, so the other categories are read as well,
# near the same point, to cover the rest of what people do: art, food, movement, games, family.
SF_POINT = (37.7749, -122.4194)
NEARBY_KM = 60
CATEGORIES = {
    "cat-AzVAf6VmE9JEre4": "Arts & Culture",
    "cat-books": "Books",
    "cat-fooddrink": "Food & Drink",
    "cat-0Km9ZnuBjFAjwFl": "Fitness",
    "cat-C1VaNLnt25w9t6c": "Wellness",
    "cat-running": "Running",
    "cat-games": "Games",
    "cat-climate": "Climate",
    "cat-family": "Family",
}


def _km_from_sf(event: dict[str, Any]) -> float | None:
    point = event.get("coordinate") or {}
    if point.get("latitude") is None or point.get("longitude") is None:
        return None
    lat1, lon1, lat2, lon2 = map(math.radians, (SF_POINT[0], SF_POINT[1], point["latitude"], point["longitude"]))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _pages(params: dict[str, Any], horizon: datetime, max_pages: int) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(max_pages):
        query = {**params, "pagination_limit": 50}
        if cursor:
            query["pagination_cursor"] = cursor
        page = _get("/discover/get-paginated-events", query)
        for entry in page["entries"]:
            start = iso_z(entry["event"].get("start_at"))
            if start and datetime.fromisoformat(start.replace("Z", "+00:00")) <= horizon:
                entries.append(entry)
        if not page.get("has_more"):
            break
        cursor = page["next_cursor"]
        time.sleep(PAUSE_SECONDS)
    return entries


def fetch_listing(days_ahead: int = 60, max_pages: int = 10, categories: bool = True) -> list[dict[str, Any]]:
    """Events around San Francisco, soonest first, up to `days_ahead` from now.

    Starts with Luma's own San Francisco page, then adds each category's events within
    NEARBY_KM of the city (in person only). Each entry notes which lists it came from.
    """
    horizon = datetime.now(UTC) + timedelta(days=days_ahead)
    merged: dict[str, dict[str, Any]] = {}

    for entry in _pages({"discover_place_api_id": SF_PLACE}, horizon, max_pages):
        entry["listed_in"] = ["San Francisco"]
        merged[entry["event"]["api_id"]] = entry

    if categories:
        for category_id, label in CATEGORIES.items():
            params = {"discover_category_api_id": category_id, "latitude": SF_POINT[0], "longitude": SF_POINT[1]}
            for entry in _pages(params, horizon, max_pages=3):
                event = entry["event"]
                km = _km_from_sf(event)
                if event.get("location_type") == "online" or km is None or km > NEARBY_KM:
                    continue
                known = merged.setdefault(event["api_id"], {**entry, "listed_in": []})
                if label not in known["listed_in"]:
                    known["listed_in"].append(label)
            time.sleep(PAUSE_SECONDS)

    return sorted(merged.values(), key=lambda e: e["event"].get("start_at") or "")


def fetch_detail(api_id: str) -> dict[str, Any]:
    time.sleep(PAUSE_SECONDS)
    return _get("/event/get", {"event_api_id": api_id})


# --- the description, which Luma stores as a ProseMirror document ---------------------


def description_text(mirror: dict[str, Any] | None) -> str:
    """Plain text of a ProseMirror document, one block per line."""
    lines: list[str] = []

    def walk(node: dict[str, Any]) -> str:
        kind = node.get("type")
        if kind == "text":
            return node.get("text", "")
        if kind == "hard_break":
            return "\n"
        if kind in {"bullet_list", "ordered_list"}:
            for index, item in enumerate(node.get("content", []), start=1):
                bullet = "- " if kind == "bullet_list" else f"{index}. "
                lines.append(bullet + _flatten(item).strip())
            return ""
        inner = "".join(walk(child) for child in node.get("content", []))
        if kind in {"paragraph", "heading", "blockquote", "code_block"}:
            if inner.strip():
                lines.append(inner.strip())
            return ""
        return inner

    def _flatten(node: dict[str, Any]) -> str:
        if node.get("type") == "text":
            return node.get("text", "")
        return "".join(_flatten(child) for child in node.get("content", []))

    if mirror:
        walk(mirror)
    return "\n".join(lines)


def description_html(mirror: dict[str, Any] | None) -> str:
    """The description rendered as safe HTML (everything escaped; only http(s) links kept)."""

    def marks(text: str, node_marks: list[dict[str, Any]]) -> str:
        out = html.escape(text)
        for mark in node_marks:
            kind = mark.get("type")
            if kind == "bold":
                out = f"<strong>{out}</strong>"
            elif kind == "italic":
                out = f"<em>{out}</em>"
            elif kind == "link":
                href = str(mark.get("attrs", {}).get("href", ""))
                if href.startswith(("http://", "https://")):
                    out = f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener" style="color:var(--lime)">{out}</a>'
        return out

    def render(node: dict[str, Any]) -> str:
        kind = node.get("type")
        if kind == "text":
            return marks(node.get("text", ""), node.get("marks", []))
        if kind == "hard_break":
            return "<br>"
        inner = "".join(render(child) for child in node.get("content", []))
        if kind == "paragraph":
            return f"<p>{inner}</p>" if inner else ""
        if kind == "heading":
            return f"<h4>{inner}</h4>"
        if kind == "bullet_list":
            return f"<ul>{inner}</ul>"
        if kind == "ordered_list":
            return f"<ol>{inner}</ol>"
        if kind == "list_item":
            return f"<li>{inner}</li>"
        if kind == "blockquote":
            return f"<blockquote>{inner}</blockquote>"
        return inner

    return render(mirror) if mirror else ""


# --- turning a Luma record into the fields Forage stores ------------------------------


def listing_fields(entry: dict[str, Any]) -> dict[str, Any]:
    """The plain facts of an event, straight from the listing (no interpretation)."""
    event = entry["event"]
    place = event.get("geo_address_info") or {}
    online = event.get("location_type") == "online"
    venue = "Online" if online else ", ".join(p for p in (place.get("address"), place.get("city_state")) if p)
    return {
        "kind": "event",
        "title": event["name"],
        "url": f"https://lu.ma/{event['url']}",
        "starts_at": iso_z(event.get("start_at")),
        "ends_at": iso_z(event.get("end_at")),
        "venue": venue,
    }


def host_names(entry: dict[str, Any], detail: dict[str, Any] | None) -> list[str]:
    hosts = (detail or {}).get("hosts") or entry.get("hosts") or []
    names = [h.get("name") for h in hosts if h.get("name")]
    calendar = (entry.get("calendar") or {}).get("name")
    return names or ([calendar] if calendar else [])


def price_text(entry: dict[str, Any]) -> str:
    info = entry.get("ticket_info") or {}
    if info.get("is_free"):
        free = "Free"
    elif info.get("price") is not None:
        cents = info["price"]
        free = f"${cents / 100:.0f}" if isinstance(cents, int | float) else "Paid"
    else:
        free = "Price not listed"
    return free + (", approval required" if info.get("require_approval") else "") + (", sold out" if info.get("is_sold_out") else "")
