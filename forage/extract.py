"""Reading an event listing for what a curious outsider could learn there.

One model call reads a small batch of listings and answers, for each, in a fixed shape.
The model is told to use only what the listing says: a thin listing gets a thin answer.
"""

import json
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from forage import claude_p

EXTRACT_MODEL = "claude-haiku-4-5"
BATCH_SIZE = 5
MAX_DESCRIPTION_CHARS = 3500

PROMPT_VERSION = 2  # bump when SYSTEM changes: events read under an older version are read again

SYSTEM = """You help people find things worth doing, across the whole range of human experience, culture and expertise: \
ideas and science, but equally craft, food, music, movement, art, faith, trades, sport, nature, communities and \
subcultures. You read event listings and describe, for each one, what an outsider could come away with, \
and what the event shows about the world of the people running it.

Rules:
- Use only what the listing says. Never invent speakers, companies, numbers or claims. \
If the listing is thin, write less rather than guess.
- Do not treat intellectual topics as better than the others. A tasting, a dance night, a ceremony or a craft workshop \
is as worthwhile as a lecture when an outsider would understand a world, a practice or a culture better afterward.
- Plain, concrete language. No hype words. No emojis.
- worth_it is a number from 0 to 1: how much a curious outsider would gain by going. \
0 = pure promotion, a sale, a giveaway or a networking mixer with nothing to take in; \
0.5 = a gathering with some real substance; 1 = people who know a world well showing or teaching it first-hand.
- field is the part of human experience, culture or expertise it opens onto, as a short noun phrase \
(e.g. "Applied AI agents", "Korean craft traditions", "Latin social dance", "Natural wine", "Urban ecology").
- medium is how you enter it, two to four words (e.g. "Panel talk", "Hands-on workshop", "Tasting", "Social dance night").
- idea is one sentence, the central idea or question the event turns on, phrased so a person could argue with it. \
Use an empty string when the listing names no idea.
- learn: two to four concrete things you could learn, see, taste, try or understand there, each under 120 characters, \
each traceable to the listing. No repeats.
- insider: one or two sentences on the glimpse into somebody's world: whose practice, trade or community this is and \
what you would see or hear first-hand that is hard to get from the outside. State what the listing shows; \
do not guess at motives. An empty string if the listing supports nothing.
- audience: one sentence on who is hosting and who will be in the room, as the listing describes them.
- adventure: one sentence on the way in: what to expect, whether background is needed, cost or approval if stated.
- ponder: two or three short phrases you might leave thinking about.

Answer with a JSON array and nothing else. One object per listing, in the same order, each with the keys \
"id", "worth_it", "field", "medium", "idea", "learn", "insider", "audience", "adventure", "ponder"."""


def reading_tag(model: str, description_sha: str) -> str:
    """What is stored as `extractor`: who read it, under which prompt, and which text they read."""
    return f"{model}/p{PROMPT_VERSION}:{description_sha}"


class Reading(BaseModel):
    """What the model said about one listing."""

    id: str
    worth_it: float = Field(ge=0, le=1)
    field: str
    medium: str
    idea: str = ""
    learn: list[str] = Field(default_factory=list)
    insider: str = ""
    audience: str = ""
    adventure: str = ""
    ponder: list[str] = Field(default_factory=list)

    @field_validator("learn")
    @classmethod
    def at_most_four_learnings(cls, value: list[str]) -> list[str]:
        return value[:4]

    @field_validator("ponder")
    @classmethod
    def at_most_three_ponderings(cls, value: list[str]) -> list[str]:
        return value[:3]


class ExtractionError(RuntimeError):
    """The model did not answer in the expected shape."""


def listing_block(
    api_id: str, title: str, when: str, venue: str, hosts: list[str], price: str, about: str, text: str,
    listed_in: list[str] | None = None,
) -> str:
    return (
        f"### LISTING {api_id}\n"
        f"Title: {title}\nWhen: {when}\nWhere: {venue}\nHosted by: {', '.join(hosts) or 'not stated'}\n"
        f"Price: {price}\nListed under: {', '.join(listed_in or []) or 'not stated'}\nAbout the host: {about or 'not stated'}\n"
        f"Description:\n{text[:MAX_DESCRIPTION_CHARS] or '(no description)'}\n"
    )


def parse_readings(text: str) -> list[Reading]:
    """Parse the model's JSON array, tolerating a code fence around it."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(cleaned)
    except ValueError as exc:
        raise ExtractionError(f"not valid JSON: {text[:200]!r}") from exc
    if not isinstance(data, list):
        raise ExtractionError("expected a JSON array")
    readings: list[Reading] = []
    for item in data:
        try:
            readings.append(Reading.model_validate(item))
        except ValidationError:
            continue  # one bad item does not spoil the others; the caller retries what is missing
    return readings


def read_batch(blocks: dict[str, str], model: str = EXTRACT_MODEL) -> tuple[dict[str, Reading], float]:
    """Read one batch of listings (id -> block). Returns the readings by id and what the call cost in USD."""
    prompt = "Read these listings.\n\n" + "\n".join(blocks.values())
    result = claude_p.claude_p_completion(prompt, system=SYSTEM, model=model)
    readings = {r.id: r for r in parse_readings(result.text) if r.id in blocks}
    return readings, result.cost_usd
