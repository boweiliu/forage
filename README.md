# Forage

Forage finds you one new thing at a time: real San Francisco events (read for what you would come away with) and a hand-written catalog of books, channels, podcasts, newsletters and reviews, across the whole range of human experience and expertise.

## What is in it

- A feed of today's doorways, a browse page with filters and search, and a page for each source that keeps the original listing and a link to where it lives.
- Join with one field (an email or a phone number). No password. Joining signs that device in at once; coming back from another device sends a one-time link.
- Per person: saved sources, "not for me", a thread of lines about what they noticed, interests and settings.
- A welcome run of emails and texts, queued when someone joins and written when sent.

## Run locally

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked
uv run --no-sync python app.py          # http://127.0.0.1:8123 (FORAGE_PORT to change)
```

Data lives in one SQLite file under `FORAGE_DATA_DIR` (default `data/.apps/forage-feature`).

## Jobs

`bin/forage-job <command>` runs from the repo root of any checkout and uses the same data folder.

| Command | What it does |
| --- | --- |
| `luma-refresh [--days 60] [--limit N] [--no-read]` | Lists San Francisco events from Luma (its own SF page plus arts, food, fitness, wellness, games, climate, family, books and running near the city), keeps each raw record, and has a model read the new or changed ones. Only new or edited listings are read again. |
| `catalog-load [--check-urls]` | Loads `seeds/catalog/*.json`; with `--check-urls` only checks every link still answers. |
| `drip-run` | Sends the welcome emails and texts that have come due. Run it every few minutes. |

Event reading costs about two cents per event and runs through the workspace's Claude account (`forage/claude_p.py`, copied from the `use-ai-integration` skill).

## Sending

With no provider connected nothing leaves the machine: messages are recorded with status `outbox` and sign-in links are shown on the page. Connect a provider with environment variables:

- Email (Resend): `RESEND_API_KEY`, `FORAGE_EMAIL_FROM`
- Text (Twilio): `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM` or `TWILIO_MESSAGING_SERVICE_SID`

Non-secret settings (`FORAGE_PUBLIC_URL`, the address links in messages point at) go in the environment or in `config.env` beside the data. Links in messages only ever use that configured address, never a request's Host header.

## Layout

- `app.py` routes; `forage/` storage, accounts, drip, Luma reader, extraction, catalog; `templates/` pages; `seeds/catalog/` the hand-written catalog.

## Credit

Sapiens Hackathon, December 5, 2026. Bowei and LuggageWizard, Thinking track.
