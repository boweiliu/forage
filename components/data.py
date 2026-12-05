"""The sample records, and the four slices the views are built from.

One artifact = one person, one experience, what they understood, and the ideas it touched.
Everything else is a different way of cutting that same table:

    by person   who is this person becoming
    by site     what does this experience reliably do to people
    by concept  what does this idea mean to different people in different fields
    by flow     which experiences feed which ideas, and where nothing does

The bundled seed file is the sample data; the only things written here are notes you add, and the
records of what the topic deck dealt you.
"""

import collections
import json
import os
import random
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("FORAGE_COMPONENTS_DATA", Path(__file__).resolve().parent / "data"))
TOPICS_FILE = "topics.json"
DECK_FILE = "deck.json"
NOTES_FILE = "notes.json"
# How many topics one shape shows before it points at the rest: enough to read as a shelf, few enough
# that six shelves still fit on a page.
SHELF_SIZE = 4
TOPICS_FILE = "topics.json"
DECK_FILE = "deck.json"
# How many topics one shape shows before it points at the rest: enough to read as a shelf, few enough
# that six shelves still fit on a page.
SHELF_SIZE = 4

DEPTH_WORDS = {1: "went once", 2: "went back", 3: "still at it"}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def seed() -> dict[str, list[dict[str, Any]]]:
    return _read_json(ASSETS_DIR / "seed.json", {"places": [], "people": [], "concepts": [], "reports": []})


def places() -> list[dict[str, Any]]:
    return seed()["places"]


def place(place_id: str) -> dict[str, Any] | None:
    return next((p for p in places() if p["id"] == place_id), None)


def people() -> list[dict[str, Any]]:
    return seed()["people"]


def person(person_id: str) -> dict[str, Any] | None:
    return next((p for p in people() if p["id"] == person_id), None)


def concepts() -> list[dict[str, Any]]:
    return seed()["concepts"]


def concept(concept_id: str) -> dict[str, Any] | None:
    return next((c for c in concepts() if c["id"] == concept_id), None)


def _people_by_id() -> dict[str, dict[str, Any]]:
    roster = {p["id"]: p for p in people()}
    roster["you"] = {"id": "you", "name": "You", "field": "your own note", "relation": "you", "throughline": ""}
    return roster


def my_notes() -> list[dict[str, Any]]:
    return _read_json(DATA_DIR / NOTES_FILE, [])


def add_note(place_id: str, text: str) -> None:
    """Record one note of your own against a place."""
    notes = my_notes()
    notes.append(
        {
            "person_id": "you",
            "place_id": place_id,
            "note": text.strip(),
            "when": "just now",
            "mine": True,
            "depth": 1,
            "took": True,
        }
    )
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / NOTES_FILE).write_text(json.dumps(notes, indent=2))


def artifacts(
    person_id: str | None = None, place_id: str | None = None, concept_id: str | None = None
) -> list[dict[str, Any]]:
    """Every artifact, optionally cut by one axis, with the person, place and concepts attached."""
    roster = _people_by_id()
    by_concept = {c["id"]: c for c in concepts()}
    out: list[dict[str, Any]] = []
    for row in list(seed()["reports"]) + my_notes():
        if person_id and row.get("person_id") != person_id:
            continue
        if place_id and row["place_id"] != place_id:
            continue
        tags = list(row.get("concepts") or [])
        if concept_id and concept_id not in tags:
            continue
        entry = dict(row)
        entry.setdefault("idea", None)
        entry.setdefault("connection", None)
        entry.setdefault("question", None)
        entry.setdefault("depth", 1)
        entry["person"] = roster.get(row.get("person_id", "you"), {"name": "Someone", "field": "", "relation": "similar"})
        entry["place"] = place(row["place_id"]) or {"id": row["place_id"], "name": row["place_id"]}
        entry["tags"] = [by_concept[c] for c in tags if c in by_concept]
        entry["depth_word"] = DEPTH_WORDS.get(int(entry["depth"]), "went once")
        out.append(entry)
    return out


def person_view(person_id: str) -> dict[str, Any] | None:
    """One person's trail: what they have engaged with, and how far each one went.

    Ordered by depth rather than date, because the interesting thing about a trail is not what
    they did last, it is what stuck.
    """
    who = person(person_id)
    if who is None:
        return None
    rows = sorted(artifacts(person_id=person_id), key=lambda r: (-int(r["depth"]), r["place"]["name"]))
    tag_counts: dict[str, int] = {}
    for row in rows:
        for tag in row["tags"]:
            tag_counts[tag["id"]] = tag_counts.get(tag["id"], 0) + 1
    return {
        "person": who,
        "entries": rows,
        "still_at_it": [r for r in rows if int(r["depth"]) == 3],
        "concepts": [c for c in concepts() if tag_counts.get(c["id"])],
        "places": len(rows),
    }


def site_view(place_id: str) -> dict[str, Any] | None:
    """One experience through many eyes: what it reliably does, and where people come off it."""
    where = place(place_id)
    if where is None:
        return None
    rows = artifacts(place_id=place_id)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        # A person counts toward the idea their note led with, so the same reading is not
        # repeated under two headings on the same page.
        if row.get("took") and row["tags"]:
            grouped.setdefault(str(row["tags"][0]["id"]), []).append(row)
    converging = [
        {"concept": c, "entries": grouped[c["id"]]}
        for c in concepts()
        if len(grouped.get(c["id"], [])) >= 2
    ]
    converging.sort(key=lambda g: -len(g["entries"]))
    return {
        "place": where,
        "entries": rows,
        "took": [r for r in rows if r.get("took")],
        "shrugged": [r for r in rows if not r.get("took")],
        "converging": converging,
        "single": [
            {"concept": c, "entries": grouped[c["id"]]}
            for c in concepts()
            if len(grouped.get(c["id"], [])) == 1
        ],
    }


def concept_view(concept_id: str) -> dict[str, Any] | None:
    """One idea, its interpreters, and the fields they bring to it."""
    idea = concept(concept_id)
    if idea is None:
        return None
    rows = artifacts(concept_id=concept_id)
    by_place: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_place.setdefault(str(row["place"]["id"]), []).append(row)
    return {
        "concept": idea,
        "entries": rows,
        "by_place": [{"place": place(pid), "entries": items} for pid, items in by_place.items()],
        "people": len({str(r["person"]["id"]) for r in rows}),
        "fields": sorted({str(r["person"].get("field", "")) for r in rows if r["person"].get("field")}),
        "against": [r for r in rows if not r.get("took")],
        "deep": [r for r in rows if int(r["depth"]) == 3],
    }


GRAPH_WIDTH = 860
GRAPH_LEFT_X = 170
GRAPH_RIGHT_X = 700


def _flow_layout(places_in: list[dict[str, Any]], concepts_in: list[dict[str, Any]]) -> dict[str, Any]:
    """Where each node sits in the diagram: experiences down the left, ideas down the right."""
    place_y = {str(p["id"]): 46 + i * 84 for i, p in enumerate(places_in)}
    concept_y = {str(c["id"]): 62 + i * 80 for i, c in enumerate(concepts_in)}
    return {
        "width": GRAPH_WIDTH,
        "height": max(len(places_in) * 84, len(concepts_in) * 80) + 40,
        "left_x": GRAPH_LEFT_X,
        "right_x": GRAPH_RIGHT_X,
        "place_y": place_y,
        "concept_y": concept_y,
    }


def flow_view() -> dict[str, Any]:
    """Which experiences feed which ideas -- and which ideas nothing here feeds.

    The fourth slice: not what anything contains, but what leads where.
    """
    edges: list[dict[str, Any]] = []
    for where in places():
        counts: dict[str, list[dict[str, Any]]] = {}
        for row in artifacts(place_id=str(where["id"])):
            if not row.get("took"):
                continue
            for tag in row["tags"]:
                counts.setdefault(tag["id"], []).append(row)
        for cid, items in counts.items():
            target = concept(cid)
            if target is None:
                continue
            edges.append({"place": where, "concept": target, "entries": items, "count": len(items)})
    fed = {str(e["concept"]["id"]) for e in edges}
    strong = sorted([e for e in edges if e["count"] >= 2], key=lambda e: (-e["count"], str(e["concept"]["name"])))
    thin = [e for e in edges if e["count"] == 1]
    layout = _flow_layout(places(), concepts())
    for edge in edges:
        y1 = layout["place_y"][str(edge["place"]["id"])]
        y2 = layout["concept_y"][str(edge["concept"]["id"])]
        edge["path"] = f"M {GRAPH_LEFT_X + 10},{y1} C 360,{y1} 500,{y2} {GRAPH_RIGHT_X - 10},{y2}"
        edge["width"] = round(1.0 + (int(edge["count"]) - 1) * 1.6, 2)
        edge["y1"] = y1
        edge["y2"] = y2
    return {
        "edges": edges,
        "layout": layout,
        "strong": strong,
        "thin": thin,
        "unfed": [c for c in concepts() if str(c["id"]) not in fed],
        "places": places(),
        "concepts": concepts(),
    }


# ---- topics: browsing somewhere you have not been -------------------------------------------------


def _topic_file() -> dict[str, list[dict[str, Any]]]:
    return _read_json(ASSETS_DIR / TOPICS_FILE, {"kinds": [], "topics": []})


def friction_kinds() -> list[dict[str, Any]]:
    """The shapes an experience can take -- hands, waiting, weather, strangers -- not its subject."""
    return _topic_file()["kinds"]


def friction_kind(kind_id: str) -> dict[str, Any] | None:
    return next((k for k in friction_kinds() if k["id"] == kind_id), None)


def deck_state() -> dict[str, Any]:
    """What you have been dealt, kept and turned down. The only other thing this app writes."""
    state = _read_json(DATA_DIR / DECK_FILE, {"dealt": 0, "kept": [], "passed": []})
    state.setdefault("dealt", 0)
    state.setdefault("kept", [])
    state.setdefault("passed", [])
    return state


def _save_deck_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / DECK_FILE).write_text(json.dumps(state, indent=2))


def topics() -> list[dict[str, Any]]:
    """Every topic, with its friction kinds resolved to the kind records."""
    kinds = {k["id"]: k for k in friction_kinds()}
    out: list[dict[str, Any]] = []
    for row in _topic_file()["topics"]:
        entry = dict(row)
        entry["kinds"] = [kinds[k] for k in row.get("friction") or [] if k in kinds]
        entry["doors"] = [
            {**door, "place_record": place(str(door["place"]))} if door.get("place") else dict(door)
            for door in row.get("doors") or []
        ]
        out.append(entry)
    return out


def topic(topic_id: str) -> dict[str, Any] | None:
    return next((t for t in topics() if t["id"] == topic_id), None)


def _kept() -> list[dict[str, Any]]:
    """Topics you kept from the deck, presented as ones you hold now -- that is the whole point of keeping one."""
    state = deck_state()
    out: list[dict[str, Any]] = []
    for topic_id in state["kept"]:
        found = topic(str(topic_id))
        if found is not None:
            out.append({**found, "held": {"from": "kept from the deck", "depth": "yours now"}})
    return out


def held_topics() -> list[dict[str, Any]]:
    """The topics you already hold: the ones your own records put there, plus anything you kept."""
    return [t for t in topics() if t.get("held")] + _kept()


def _adjacency() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = collections.defaultdict(set)
    for row in topics():
        for hop in row.get("hops") or []:
            graph[row["id"]].add(str(hop["to"]))
            graph[str(hop["to"])].add(row["id"])
    return graph


def hops_from_held() -> dict[str, int]:
    """How many hops each topic sits from the nearest thing you hold. The measure the deck reports."""
    graph = _adjacency()
    start = [str(t["id"]) for t in held_topics()]
    distance = {topic_id: 0 for topic_id in start}
    queue = collections.deque(start)
    while queue:
        current = queue.popleft()
        for neighbour in graph.get(current, set()):
            if neighbour not in distance:
                distance[neighbour] = distance[current] + 1
                queue.append(neighbour)
    return distance


def _kinds_of(topic_row: dict[str, Any]) -> set[str]:
    return {str(k["id"]) for k in topic_row.get("kinds") or []}


def my_kinds() -> set[str]:
    """The shapes of evening you have already chosen, taken from what you hold."""
    out: set[str] = set()
    for row in held_topics():
        out |= _kinds_of(row)
    return out


def next_view(topic_id: str | None) -> dict[str, Any] | None:
    """One hop out from a topic you hold: each neighbour, and the reason it is one hop and not a random one.

    The reason is the whole design. A list of related topics is a search result; a named hop is a
    claim you can agree or disagree with before you spend an evening on it.
    """
    held = held_topics()
    if not held:
        return None
    chosen = next((t for t in held if t["id"] == topic_id), held[0])
    by_id = {str(t["id"]): t for t in topics()}
    steps: list[dict[str, Any]] = [
        {"topic": by_id[str(hop["to"])], "relation": str(hop["relation"])}
        for hop in chosen.get("hops") or []
        if str(hop["to"]) in by_id
    ]
    # Where a second hop would go, so the walk reads as a direction rather than three doors.
    further: list[dict[str, Any]] = []
    seen = {str(chosen["id"])} | {str(s["topic"]["id"]) for s in steps}
    for step in steps:
        for hop in step["topic"].get("hops") or []:
            target = by_id.get(str(hop["to"]))
            if target is not None and str(target["id"]) not in seen:
                seen.add(str(target["id"]))
                further.append({"topic": target, "via": step["topic"]["name"]})
    return {"chosen": chosen, "held": held, "steps": steps, "further": further, "my_kinds": my_kinds()}


def deck_view(topic_id: str | None) -> dict[str, Any]:
    """One card, dealt at random from everything you do not hold or have not turned down.

    Random is reported as it actually behaves: a third of this deck sits one hop from something you
    already hold, because randomness and distance are not the same thing.
    """
    state = deck_state()
    settled = {str(t) for t in state["kept"]} | {str(t) for t in state["passed"]}
    everyone = topics()
    candidates = [t for t in everyone if not t.get("held") and str(t["id"]) not in settled]
    distance = hops_from_held()
    mine = my_kinds()
    # `topic_id` is honoured when it is still a live candidate, so a deal survives a refresh.
    live = [t for t in candidates if str(t["id"]) == topic_id]
    card = live[0] if live else (random.choice(candidates) if candidates else None)
    near = [t for t in candidates if distance.get(str(t["id"]), 99) <= 1]
    card_distance = distance.get(str(card["id"]), 99) if card else None
    shared = sorted(_kinds_of(card) & mine) if card else []
    kind_labels: list[str] = []
    for kind_id in shared:
        found = friction_kind(kind_id)
        if found is not None:
            kind_labels.append(str(found["label"]).lower())
    return {
        "card": card,
        "distance": card_distance,
        "distance_line": _distance_line(card_distance),
        "shared_kinds": shared,
        "kind_line": (
            "You have chosen this shape before: " + ", ".join(kind_labels) + "."
            if kind_labels
            else "No shared shape either. You have never chosen an evening like this one."
        ),
        "state": state,
        "left": len(candidates),
        "near_count": len(near),
        "deck_size": len(candidates) + len(settled),
        "kinds": friction_kinds(),
    }


def _distance_line(distance: int | None) -> str:
    """How far the dealt card sits from your trail, in words rather than a score."""
    if distance == 1:
        return "One hop from something you hold. A card this close is a neighbour, not a surprise."
    if distance == 2:
        return "Two hops out. It shares a neighbour with your trail and nothing else."
    if distance == 3:
        return "Three hops out. Nothing you hold is adjacent to it."
    return "Four or more hops out. Nothing you hold touches it at all."


def record_verdict(topic_id: str, verdict: str) -> str | None:
    """Keep a dealt topic or turn it down, and remember it so the deck never repeats itself."""
    if verdict not in ("keep", "pass") or topic(topic_id) is None:
        return None
    state = deck_state()
    listing = state["kept"] if verdict == "keep" else state["passed"]
    if topic_id not in listing and all(str(d["id"]) != topic_id for d in held_topics()):
        listing.append(topic_id)
    _save_deck_state(state)
    return verdict


def count_deal() -> None:
    state = deck_state()
    state["dealt"] = int(state.get("dealt", 0)) + 1
    _save_deck_state(state)


def friction_view(kind_id: str | None) -> dict[str, Any]:
    """Browsing by the shape of the commitment instead of by subject.

    Subject taxonomies all end up looking like Wikipedia. This sorts by what you would be signing up
    for -- hands, waiting, weather, strangers -- because that is the thing that decides whether you go.
    Unfiltered, each shape shows a short shelf rather than its whole contents: a topic belongs to two
    or three shapes, and printing all of them at once turns the page into a list you scroll past.
    """
    everyone = topics()
    distance = hops_from_held()
    for row in everyone:
        row["distance"] = distance.get(str(row["id"]), 99)
    groups: list[dict[str, Any]] = []
    for kind in friction_kinds():
        if kind_id and kind["id"] != kind_id:
            continue
        rows = sorted(
            (t for t in everyone if kind["id"] in _kinds_of(t)),
            key=lambda t: (int(t["distance"]), str(t["name"])),
        )
        if not rows:
            continue
        shelf = rows if kind_id else rows[:SHELF_SIZE]
        groups.append({"kind": kind, "topics": shelf, "more": len(rows) - len(shelf), "total": len(rows)})
    return {
        "groups": groups,
        "kinds": friction_kinds(),
        "chosen": friction_kind(kind_id) if kind_id else None,
        "held_count": len(held_topics()),
        "total": len(everyone),
    }


# ---- topics: browsing somewhere you have not been -------------------------------------------------


def _topic_file() -> dict[str, list[dict[str, Any]]]:
    return _read_json(ASSETS_DIR / TOPICS_FILE, {"kinds": [], "topics": []})


def friction_kinds() -> list[dict[str, Any]]:
    """The shapes an experience can take -- hands, waiting, weather, strangers -- not its subject."""
    return _topic_file()["kinds"]


def friction_kind(kind_id: str) -> dict[str, Any] | None:
    return next((k for k in friction_kinds() if k["id"] == kind_id), None)


def deck_state() -> dict[str, Any]:
    """What you have been dealt, kept and turned down. The only other thing this app writes."""
    state = _read_json(DATA_DIR / DECK_FILE, {"dealt": 0, "kept": [], "passed": []})
    state.setdefault("dealt", 0)
    state.setdefault("kept", [])
    state.setdefault("passed", [])
    return state


def _save_deck_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / DECK_FILE).write_text(json.dumps(state, indent=2))


def topics() -> list[dict[str, Any]]:
    """Every topic, with its friction kinds resolved to the kind records."""
    kinds = {k["id"]: k for k in friction_kinds()}
    out: list[dict[str, Any]] = []
    for row in _topic_file()["topics"]:
        entry = dict(row)
        entry["kinds"] = [kinds[k] for k in row.get("friction") or [] if k in kinds]
        entry["doors"] = [
            {**door, "place_record": place(str(door["place"]))} if door.get("place") else dict(door)
            for door in row.get("doors") or []
        ]
        out.append(entry)
    return out


def topic(topic_id: str) -> dict[str, Any] | None:
    return next((t for t in topics() if t["id"] == topic_id), None)


def _kept() -> list[dict[str, Any]]:
    """Topics you kept from the deck, presented as ones you hold now -- that is the whole point of keeping one."""
    state = deck_state()
    out: list[dict[str, Any]] = []
    for topic_id in state["kept"]:
        found = topic(str(topic_id))
        if found is not None:
            out.append({**found, "held": {"from": "kept from the deck", "depth": "yours now"}})
    return out


def held_topics() -> list[dict[str, Any]]:
    """The topics you already hold: the ones your own records put there, plus anything you kept."""
    return [t for t in topics() if t.get("held")] + _kept()


def _adjacency() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = collections.defaultdict(set)
    for row in topics():
        for hop in row.get("hops") or []:
            graph[row["id"]].add(str(hop["to"]))
            graph[str(hop["to"])].add(row["id"])
    return graph


def hops_from_held() -> dict[str, int]:
    """How many hops each topic sits from the nearest thing you hold. The measure the deck reports."""
    graph = _adjacency()
    start = [str(t["id"]) for t in held_topics()]
    distance = {topic_id: 0 for topic_id in start}
    queue = collections.deque(start)
    while queue:
        current = queue.popleft()
        for neighbour in graph.get(current, set()):
            if neighbour not in distance:
                distance[neighbour] = distance[current] + 1
                queue.append(neighbour)
    return distance


def _kinds_of(topic_row: dict[str, Any]) -> set[str]:
    return {str(k["id"]) for k in topic_row.get("kinds") or []}


def my_kinds() -> set[str]:
    """The shapes of evening you have already chosen, taken from what you hold."""
    out: set[str] = set()
    for row in held_topics():
        out |= _kinds_of(row)
    return out


def next_view(topic_id: str | None) -> dict[str, Any] | None:
    """One hop out from a topic you hold: each neighbour, and the reason it is one hop and not a random one.

    The reason is the whole design. A list of related topics is a search result; a named hop is a
    claim you can agree or disagree with before you spend an evening on it.
    """
    held = held_topics()
    if not held:
        return None
    chosen = next((t for t in held if t["id"] == topic_id), held[0])
    by_id = {str(t["id"]): t for t in topics()}
    steps: list[dict[str, Any]] = [
        {"topic": by_id[str(hop["to"])], "relation": str(hop["relation"])}
        for hop in chosen.get("hops") or []
        if str(hop["to"]) in by_id
    ]
    # Where a second hop would go, so the walk reads as a direction rather than three doors.
    further: list[dict[str, Any]] = []
    seen = {str(chosen["id"])} | {str(s["topic"]["id"]) for s in steps}
    for step in steps:
        for hop in step["topic"].get("hops") or []:
            target = by_id.get(str(hop["to"]))
            if target is not None and str(target["id"]) not in seen:
                seen.add(str(target["id"]))
                further.append({"topic": target, "via": step["topic"]["name"]})
    return {"chosen": chosen, "held": held, "steps": steps, "further": further, "my_kinds": my_kinds()}


def deck_view(topic_id: str | None) -> dict[str, Any]:
    """One card, dealt at random from everything you do not hold or have not turned down.

    Random is reported as it actually behaves: a third of this deck sits one hop from something you
    already hold, because randomness and distance are not the same thing.
    """
    state = deck_state()
    settled = {str(t) for t in state["kept"]} | {str(t) for t in state["passed"]}
    everyone = topics()
    candidates = [t for t in everyone if not t.get("held") and str(t["id"]) not in settled]
    distance = hops_from_held()
    mine = my_kinds()
    # `topic_id` is honoured when it is still a live candidate, so a deal survives a refresh.
    live = [t for t in candidates if str(t["id"]) == topic_id]
    card = live[0] if live else (random.choice(candidates) if candidates else None)
    near = [t for t in candidates if distance.get(str(t["id"]), 99) <= 1]
    card_distance = distance.get(str(card["id"]), 99) if card else None
    shared = sorted(_kinds_of(card) & mine) if card else []
    kind_labels: list[str] = []
    for kind_id in shared:
        found = friction_kind(kind_id)
        if found is not None:
            kind_labels.append(str(found["label"]).lower())
    return {
        "card": card,
        "distance": card_distance,
        "distance_line": _distance_line(card_distance),
        "shared_kinds": shared,
        "kind_line": (
            "You have chosen this shape before: " + ", ".join(kind_labels) + "."
            if kind_labels
            else "No shared shape either. You have never chosen an evening like this one."
        ),
        "state": state,
        "left": len(candidates),
        "near_count": len(near),
        "deck_size": len(candidates) + len(settled),
        "kinds": friction_kinds(),
    }


def _distance_line(distance: int | None) -> str:
    """How far the dealt card sits from your trail, in words rather than a score."""
    if distance == 1:
        return "One hop from something you hold. A card this close is a neighbour, not a surprise."
    if distance == 2:
        return "Two hops out. It shares a neighbour with your trail and nothing else."
    if distance == 3:
        return "Three hops out. Nothing you hold is adjacent to it."
    return "Four or more hops out. Nothing you hold touches it at all."


def record_verdict(topic_id: str, verdict: str) -> str | None:
    """Keep a dealt topic or turn it down, and remember it so the deck never repeats itself."""
    if verdict not in ("keep", "pass") or topic(topic_id) is None:
        return None
    state = deck_state()
    listing = state["kept"] if verdict == "keep" else state["passed"]
    if topic_id not in listing and all(str(d["id"]) != topic_id for d in held_topics()):
        listing.append(topic_id)
    _save_deck_state(state)
    return verdict


def count_deal() -> None:
    state = deck_state()
    state["dealt"] = int(state.get("dealt", 0)) + 1
    _save_deck_state(state)


def friction_view(kind_id: str | None) -> dict[str, Any]:
    """Browsing by the shape of the commitment instead of by subject.

    Subject taxonomies all end up looking like Wikipedia. This sorts by what you would be signing up
    for -- hands, waiting, weather, strangers -- because that is the thing that decides whether you go.
    Unfiltered, each shape shows a short shelf rather than its whole contents: a topic belongs to two
    or three shapes, and printing all of them at once turns the page into a list you scroll past.
    """
    everyone = topics()
    distance = hops_from_held()
    for row in everyone:
        row["distance"] = distance.get(str(row["id"]), 99)
    groups: list[dict[str, Any]] = []
    for kind in friction_kinds():
        if kind_id and kind["id"] != kind_id:
            continue
        rows = sorted(
            (t for t in everyone if kind["id"] in _kinds_of(t)),
            key=lambda t: (int(t["distance"]), str(t["name"])),
        )
        if not rows:
            continue
        shelf = rows if kind_id else rows[:SHELF_SIZE]
        groups.append({"kind": kind, "topics": shelf, "more": len(rows) - len(shelf), "total": len(rows)})
    return {
        "groups": groups,
        "kinds": friction_kinds(),
        "chosen": friction_kind(kind_id) if kind_id else None,
        "held_count": len(held_topics()),
        "total": len(everyone),
    }


def search(query: str) -> list[dict[str, Any]]:
    query = query.strip()
    if not query:
        return []
    words = [w for w in query.lower().split() if w]
    fields = (("idea", "The idea"), ("connection", "What it connected to"), ("question", "The question"), ("note", "In their words"))
    hits: list[dict[str, Any]] = []
    for row in artifacts():
        matched: list[dict[str, str]] = []
        score = 0
        for field, label in fields:
            text = row.get(field) or ""
            count = sum(1 for w in words if w in text.lower())
            if count:
                score += count
                matched.append({"label": label, "text": text})
        if score:
            hits.append({**row, "score": score, "matched": matched})
    return sorted(hits, key=lambda h: (-h["score"], str(h["place"]["name"])))
