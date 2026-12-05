"""The six hand-written starter fields from the first prototype.

They were written to show the shape of a card, not as real listings, so they are
stored inactive: they keep their old links alive but never appear in the feed.
"""

import sqlite3

from forage import sources

SAMPLES = {
    "complex-systems": {
        "field": "Complex systems", "medium": "Talk + discussion",
        "idea": "A traffic jam has no cause. The jam is the cause.",
        "why": "You asked for new fields of ideas, not new restaurants. This is a room of people circling one puzzle from different angles.",
        "adventure": "Ninety minutes, one puzzle, no background needed. You leave with a question, not a summary.",
        "ponder": ["feedback loops", "emergence", "why fixing the cause often fails"],
    },
    "ethnomusicology": {
        "field": "Ethnomusicology", "medium": "Listening session",
        "idea": "Music is a map of what a community values.",
        "why": "You wanted new fields. This is a small room where people bring one song that matters to them.",
        "adventure": "Bring one song. Leave with three from places you have never been.",
        "ponder": ["how rhythm encodes belonging", "who gets to call something folk"],
    },
    "behavioral-economics": {
        "field": "Behavioral economics", "medium": "Reading group",
        "idea": "Smart people make the same predictable mistakes.",
        "why": "You picked new sources and new ideas. This is one short paper, read together, no jargon.",
        "adventure": "One short paper, one hour. Nobody has to have read it first.",
        "ponder": ["choice architecture", "defaults as arguments"],
    },
    "marine-biology": {
        "field": "Marine biology", "medium": "Guided walk",
        "idea": "A tide pool is a tiny civilization with rules.",
        "why": "You asked for new fields and new places. This is an hour of looking, with someone who knows what to look for.",
        "adventure": "Low tide, rubber boots, one hour. The point is to look, not to identify.",
        "ponder": ["symbiosis", "resilience under stress"],
    },
    "improv": {
        "field": "Improv", "medium": "Drop-in class",
        "idea": "Saying yes is a discipline for thinking under uncertainty.",
        "why": "You wanted a new field of ideas. Improv is less performance than a way to think on your feet.",
        "adventure": "No experience, no partner. You will be bad, on purpose.",
        "ponder": ["cooperation without a script", "what yes-and does to a conversation"],
    },
    "typography": {
        "field": "Typography", "medium": "Studio visit",
        "idea": "Every letterform is an argument about legibility.",
        "why": "You asked for new fields. This is a letterpress studio, and you set one word in metal.",
        "adventure": "Set one word. See what the press changes that the screen cannot.",
        "ponder": ["craft as argument", "why bad type feels wrong before you know why"],
    },
}


def seed_samples(conn: sqlite3.Connection) -> None:
    for key, fields in SAMPLES.items():
        if conn.execute("SELECT 1 FROM sources WHERE origin='sample' AND origin_id=?", (key,)).fetchone():
            continue
        slug = sources.upsert(conn, "sample", key, kind="sample", title=fields["field"], extractor="hand", active=0, **fields)
        # keep the original links (/source/improv, ...) pointing at the same place
        if slug != key:
            conn.execute("UPDATE sources SET slug=? WHERE slug=? AND NOT EXISTS (SELECT 1 FROM sources WHERE slug=?)", (key, slug, key))
            conn.commit()
