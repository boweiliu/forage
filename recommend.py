"""Score each event for one person: what they like, what would be new, how close, what it costs."""

import math

from places import distance_km, place_name

CATEGORIES = [
    ("art", "Art", "#a8345f"),
    ("music", "Music", "#5b3fb0"),
    ("sports", "Sports", "#b2431b"),
    ("tech", "Tech", "#1f56a3"),
    ("food", "Food", "#8c5208"),
    ("outdoors", "Outdoors", "#2a7040"),
    ("wellness", "Wellness", "#16706d"),
    ("learning", "Learning", "#6a5a12"),
    ("community", "Community", "#8a3a9e"),
    ("stage", "Stage", "#a53333"),
]
CATEGORY_KEYS = [key for key, _, _ in CATEGORIES]
# Budget slider 1-10 maps to the most a person is happy to pay for one event.
BUDGET_CAPS = [0, 5, 10, 15, 20, 30, 40, 60, 90, 200]


def _unit(value):
    """A 1-10 slider as 0..1."""
    return (min(10, max(1, value)) - 1) / 9


def score_event(event, profile):
    prefs = profile["preferences"]
    interest = _unit(prefs["categories"].get(event["category"], 5))
    adventurous = _unit(prefs["new_experiences"])
    stay_close = _unit(prefs["stay_close"])

    familiar = sum(1 for tag in event["tags"] if tag in profile.get("familiar", []))
    newness = 1 - 0.35 * familiar + (0.15 if event.get("first_timer_friendly") else 0)
    newness = min(1.0, max(0.0, newness))

    taste = interest ** 1.3
    core = taste * (1 - 0.45 * adventurous + 0.45 * adventurous * newness)
    explore = 0.35 * adventurous * newness * (1 - interest)

    km = distance_km(profile["home_area"], event["area"])
    reach_km = 30 * (0.08 ** stay_close)
    weight = 0.15 + 0.6 * stay_close
    nearby = 1 - weight + weight * math.exp(-km / reach_km)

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
        weight = sum(top) / len(top) / best if top else 0
        categories.append({"key": key, "label": label, "color": color, "weight": round(weight, 3), "count": sum(1 for e in scored if e["category"] == key)})
    return scored, categories
