"""Work that runs on a schedule rather than inside a web request.

    python -m forage.jobs luma-refresh [--days 60] [--limit N] [--no-read]

Run from a routine so it works whether or not the app's window is open.
"""

import argparse
import fcntl
import hashlib
import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from typing import Any

from forage import catalog, config, db, drip, extract, luma, snapshot, sources

WORTH_IT_MIN = 0.35  # below this an event is stored but kept out of the feed


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def refresh_luma(conn: sqlite3.Connection, days: int, limit: int | None, model: str) -> list[str]:
    """Store the current listing of San Francisco events; return the slugs that need reading."""
    entries = luma.fetch_listing(days_ahead=days)
    if limit:
        entries = entries[:limit]
    print(f"listing: {len(entries)} events in the next {days} days")
    stale: list[str] = []
    for entry in entries:
        api_id = entry["event"]["api_id"]
        row = conn.execute("SELECT slug, raw FROM sources WHERE origin='luma' AND origin_id=?", (api_id,)).fetchone()
        previous = json.loads(row["raw"]) if row else {}
        detail = previous.get("detail")
        if not detail:
            detail = luma.fetch_detail(api_id)
        text = luma.description_text(detail.get("description_mirror"))
        raw = {
            "source_url": f"https://lu.ma/{entry['event']['url']}",
            "fetched_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "description_sha": _sha(text),
            "listing": entry,
            "detail": detail,
        }
        # a new event stays out of the feed until it has been read
        hidden_until_read = {} if row else {"active": 0}
        slug = sources.upsert(conn, "luma", api_id, raw=raw, **luma.listing_fields(entry), **hidden_until_read)
        current = conn.execute("SELECT extractor FROM sources WHERE slug=?", (slug,)).fetchone()["extractor"]
        if current != extract.reading_tag(model, raw["description_sha"]):
            stale.append(slug)
    return stale


def _block(source: dict[str, Any]) -> tuple[str, str]:
    raw = source["raw"]
    entry, detail = raw["listing"], raw.get("detail")
    api_id = source["origin_id"]
    about = ((entry.get("calendar") or {}).get("description_short")) or ""
    text = luma.description_text((detail or {}).get("description_mirror"))
    return api_id, extract.listing_block(
        api_id, source["title"], source["starts_at"] or "", source["venue"],
        luma.host_names(entry, detail), luma.price_text(entry), about, text, entry.get("listed_in"),
    )


def read_events(conn: sqlite3.Connection, slugs: list[str], model: str, workers: int = 6) -> float:
    """Have the model read the listings behind `slugs` and store what it found. Returns the total cost in USD."""
    items = [s for s in (sources.get(conn, slug) for slug in slugs) if s]
    blocks = dict(_block(s) for s in items)
    by_id = {s["origin_id"]: s for s in items}
    ids = list(blocks)
    batches = [ids[i : i + extract.BATCH_SIZE] for i in range(0, len(ids), extract.BATCH_SIZE)]
    total = 0.0
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(extract.read_batch, {i: blocks[i] for i in batch}, model): batch for batch in batches}
        for future in as_completed(futures):
            batch = futures[future]
            try:
                readings, cost = future.result()
            except (extract.ExtractionError, RuntimeError) as exc:
                print(f"  batch of {len(batch)} failed: {exc}", file=sys.stderr)
                continue
            total += cost
            for api_id, reading in readings.items():
                source = by_id[api_id]
                sha = source["raw"]["description_sha"]
                sources.upsert(
                    conn, "luma", api_id,
                    field=reading.field, medium=reading.medium, idea=reading.idea, learn=reading.learn,
                    insider=reading.insider, audience=reading.audience, adventure=reading.adventure,
                    ponder=reading.ponder, score=reading.worth_it,
                    active=1 if reading.worth_it >= WORTH_IT_MIN else 0,
                    extractor=extract.reading_tag(model, sha), extracted_at=sources.now_iso(),
                )
                done += 1
            print(f"  read {done}/{len(ids)} (${total:.3f} so far)")
    return total


def cmd_luma_refresh(args: argparse.Namespace) -> int:
    # one refresh at a time: a second run would read the same events again and pay for them twice
    lock = open(config.data_dir() / "luma-refresh.lock", "w")  # noqa: SIM115 - held until the process exits
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another refresh is already running; skipping")
        return 0
    conn = db.connect()
    stale = refresh_luma(conn, args.days, args.limit, args.model)
    if args.no_read:
        print(f"{len(stale)} events still to read")
        return 0
    if not stale:
        print("nothing new to read")
        return 0
    print(f"reading {len(stale)} events with {args.model}")
    cost = read_events(conn, stale, args.model, args.workers)
    print(f"done, ${cost:.3f}")
    return 0


def cmd_catalog_load(args: argparse.Namespace) -> int:
    if args.check_urls:
        results = catalog.check_urls()
        problems = [r for r in results if r[2] != "ok"]
        for key, url, verdict in problems:
            print(f"{verdict:8} {key}  {url}")
        print(f"{len(results) - len(problems)} of {len(results)} links answered")
        if any(r[2] == "broken" for r in results):
            return 1
        return 0
    conn = db.connect()
    print(f"loaded {catalog.load(conn)} catalog entries")
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    conn = db.connect()
    if args.action == "export":
        print(f"exported {snapshot.export(conn)} sources to {snapshot.DEFAULT_PATH}")
    else:
        print(f"loaded {snapshot.load(conn)} sources from the snapshot")
    return 0


def cmd_drip_run(args: argparse.Namespace) -> int:
    conn = db.connect()
    tally = drip.send_due(conn, config.session_key())
    print(", ".join(f"{count} {outcome}" for outcome, count in tally.items()))
    return 1 if tally["failed"] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forage.jobs")
    sub = parser.add_subparsers(dest="command", required=True)
    luma_cmd = sub.add_parser("luma-refresh", help="fetch San Francisco events from Luma and read what each could teach")
    luma_cmd.add_argument("--days", type=int, default=60)
    luma_cmd.add_argument("--limit", type=int, default=None, help="only the first N events (for trying it out)")
    luma_cmd.add_argument("--no-read", action="store_true", help="fetch and store only; skip the model")
    luma_cmd.add_argument("--model", default=extract.EXTRACT_MODEL)
    luma_cmd.add_argument("--workers", type=int, default=6)
    luma_cmd.set_defaults(func=cmd_luma_refresh)
    catalog_cmd = sub.add_parser("catalog-load", help="load the hand-written catalog of books, channels and newsletters")
    catalog_cmd.add_argument("--check-urls", action="store_true", help="only check that every link still answers")
    catalog_cmd.set_defaults(func=cmd_catalog_load)
    snap_cmd = sub.add_parser("snapshot", help="export the read events and catalog to seeds/snapshot.json.gz, or load them from it")
    snap_cmd.add_argument("action", choices=["export", "load"])
    snap_cmd.set_defaults(func=cmd_snapshot)
    drip_cmd = sub.add_parser("drip-run", help="send the welcome emails and texts that have come due")
    drip_cmd.set_defaults(func=cmd_drip_run)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
