"""Score each event for one person: what they like, what would be new, how close, what it costs."""

import math

from places import distance_km, place_name

CATEGORIES = [
    ("art", "Art", "#f5baa2"),
    ("music", "Music", "#d3c2f5"),
    ("sports", "Sports", "#f7c58f"),
    ("tech", "Tech", "#b2c9f3"),
    ("food", "Food", "#f3dc8a"),
    ("outdoors", "Outdoors", "#c6ef6b"),
    ("wellness", "Wellness", "#a8e6cf"),
    ("learning", "Learning", "#e8d5b0"),
    ("community", "Community", "#f4b6d2"),
    ("stage", "Stage", "#9ad9e0"),
    ("dance", "Dance", "#f4a7b0"),
    ("games", "Games", "#e2ec8f"),
    ("film", "Film", "#c0bff5"),
    ("books", "Books", "#e3c0a0"),
    ("making", "Making", "#d9d4c7"),
    ("science", "Science", "#a7d3f2"),
    ("culture", "Culture", "#e0bdf0"),
    ("nightlife", "Nightlife", "#f0b8e6"),
    ("water", "Water", "#9fe0d6"),
    ("animals", "Animals", "#b9e6a6"),
]
CATEGORY_KEYS = [key for key, _, _ in CATEGORIES]
# How far a person will go, as one choice instead of a scale: (key, label, hint, radius in km or None).
TRAVEL = [
    ("walk", "Walkable", "About 2 km, a short walk", 2.5),
    ("city", "Across the city", "About 8 km, a quick ride", 9),
    ("bay", "Around the Bay", "Oakland, Berkeley, Marin, the Peninsula", 45),
    ("anywhere", "Anywhere", "Distance doesn't matter", None),
]
TRAVEL_RADIUS = {key: radius for key, _, _, radius in TRAVEL}
# Budget slider 1-10 maps to the most a person is happy to pay for one event.
BUDGET_CAPS = [0, 5, 10, 15, 20, 30, 40, 60, 90, 200]


def _unit(value):
    """A 1-10 slider as 0..1."""
    return (min(10, max(1, value)) - 1) / 9


def score_event(event, profile):
    prefs = profile["preferences"]
    interest = _unit(prefs["categories"].get(event["category"], 5))
    adventurous = _unit(prefs["new_experiences"])
    radius = TRAVEL_RADIUS.get(prefs.get("travel", "city"), 9)

    familiar = sum(1 for tag in event["tags"] if tag in profile.get("familiar", []))
    newness = 1 - 0.35 * familiar + (0.15 if event.get("first_timer_friendly") else 0)
    newness = min(1.0, max(0.0, newness))

    taste = interest ** 1.3
    core = taste * (1 - 0.6 * adventurous + 0.6 * adventurous * newness)
    explore = 0.6 * adventurous * newness * (1 - interest)

    km = distance_km(profile["home_area"], event["area"])
    if radius is None:
        nearby = 1.0
    elif km <= radius:
        nearby = 1 - 0.2 * km / radius
    else:
        # Past the line it fades fast, but never to nothing: a great fit can still show up.
        nearby = max(0.08, 0.8 * math.exp(-(km - radius) / (radius * 0.5)))

    cap = BUDGET_CAPS[min(10, max(1, prefs["budget"])) - 1]
    price = event["price_usd"]
    affordable = 1.0 if price <= cap else max(0.25, 1 - (price - cap) / 60)

    score = (core + explore) * nearby * affordable
    reasons = []
    label = dict((key, name) for key, name, _ in CATEGORIES)[event["category"]]
    reasons.append(f"{label} {prefs['categories'].get(event['category'], 5)}/10")
    if familiar == 0 and newness >= 0.85:
        reasons.append("New for you")
    if explore > core * 0.6 and explore > 0.05:
        reasons.append("Outside your usual")
    reasons.append("Near home" if km < 1.5 else f"{km:.1f} km away")
    if radius is not None and km > radius:
        reasons.append("Farther than you'd go")
    if price == 0:
        reasons.append("Free")
    elif price > cap:
        reasons.append("Over your budget")
    return {"score": score, "distance_km": round(km, 1), "area_name": place_name(event["area"]), "reasons": reasons}


def rank(events, profile):
    """Events with their scores, best first, plus each category's weight."""
    scored = []
    for event in events:
        scored.append({**event, **score_event(event, profile)})
    best = max((e["score"] for e in scored), default=1) or 1
    for event in scored:
        event["match"] = round(100 * event["score"] / best)
    scored.sort(key=lambda e: e["score"], reverse=True)

    categories = []
    for key, label, color in CATEGORIES:
        top = [e["score"] for e in scored if e["category"] == key][:3]
        if not top:
            continue
        weight = sum(top) / len(top) / best if top else 0
        categories.append({"key": key, "label": label, "color": color, "weight": round(weight, 3), "count": sum(1 for e in scored if e["category"] == key)})
    return scored, categories
