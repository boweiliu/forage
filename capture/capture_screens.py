"""Capture the Monothinker flow from a running Monothinker, once, for the demo to replay.

What it records, into ``captured/``:

- ``record.json`` and ``frames/``: one real, stored reading (the app's own API answer for it,
  and the frames it was read from, copied from its data folder). This is the raw data the demo replays.
- ``config.json``: the page config the real app serves (install link, frame limit, lanes).
- ``screens/<desktop|mobile>/NN-name.png``: a full-page screenshot of every step of the flow.
- ``capture.json``: where all of it came from and when.

It only ever sends GET requests to the source app. The one step that would start a real
reading (``POST /api/analyze``, which is what takes minutes) is answered in the browser with
the stored record instead, so nothing is written to the source app and no model is called.

Run from the workspace root (Playwright lives in its venv):

    uv run --no-sync python .external_worktrees/forage-monothinker-demo/capture/capture_screens.py \
        --record d265ef1b5b
"""

import argparse
import json
import shutil
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

FORTRESS = "/opt/fortress/tilion-fortress/tilion"
VIEWPORTS = {
    "desktop": {"viewport": {"width": 1280, "height": 860}, "device_scale_factor": 1},
    "mobile": {
        "viewport": {"width": 390, "height": 844},
        "device_scale_factor": 2,
        "is_mobile": True,
        "has_touch": True,
    },
}
READING_SECONDS_ON_SCREEN = 2.0  # long enough for the reading line to rotate once


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=20) as response:
        return response.read()


def save_source(source: str, record_id: str, data_dir: Path, out: Path) -> dict:
    """Pull the stored record and the page config from the source app, and its frames from its data folder, unchanged.

    The frames come off disk because the source app's own frame route answers 500 for them
    (it hands a relative path to Flask's send_file, which looks under the package folder).
    """
    record = json.loads(fetch(f"{source}/api/records/{record_id}"))
    config = json.loads(fetch(f"{source}/api/config"))
    (out / "frames").mkdir(parents=True, exist_ok=True)
    for name in record["frames"]:
        (out / "frames" / name).write_bytes((data_dir / "records" / record_id / "frames" / name).read_bytes())
    (out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (out / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    return record


def capture_flow(browser, source: str, record: dict, out: Path, device: str) -> list[str]:
    context = browser.new_context(**VIEWPORTS[device])
    page = context.new_page()
    shots = out / "screens" / device
    shutil.rmtree(shots, ignore_errors=True)  # a rerun replaces the set, never mixes two
    shots.mkdir(parents=True, exist_ok=True)
    taken: list[str] = []
    held_routes: list = []

    # The real reading is a slow model call. Hold the browser's request open (so the
    # "Reading your feed" screen is real), photograph it, then answer with the stored record.
    page.route("**/api/analyze", lambda route: held_routes.append(route))

    def shoot(name: str) -> None:
        page.wait_for_timeout(400)  # let fonts and transitions settle
        page.screenshot(path=str(shots / f"{name}.png"), full_page=True)
        taken.append(f"{device}/{name}.png")

    page.goto(source + "/", wait_until="networkidle")
    shoot("01-intro")

    page.click("#start-sample")
    # Locator waits, not wait_for_function: the page's Content-Security-Policy forbids string eval.
    page.locator("#filmstrip img").nth(7).wait_for()
    shoot("02-capture-sample-frames")

    page.click("#read-feed")
    page.locator("#view-thinking").wait_for(state="visible")
    while not held_routes:
        page.wait_for_timeout(50)
    page.wait_for_timeout(int(READING_SECONDS_ON_SCREEN * 1000))
    shoot("03-reading")

    held_routes[0].fulfill(status=200, content_type="application/json", body=json.dumps(record))
    page.wait_for_selector("#result-body .post-card")
    shoot("04-result")

    page.goto(f"{source}/s/{record['id']}", wait_until="networkidle")
    shoot("05-share-page")

    context.close()
    return taken


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default="http://localhost:8084", help="a running Monothinker")
    parser.add_argument("--record", required=True, help="id of a stored reading to replay")
    parser.add_argument("--data-dir", default="data/.apps/monothinker", help="the source app's data folder")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "captured"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    record = save_source(args.source, args.record, Path(args.data_dir), out)
    screens: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=FORTRESS, headless=True)
        for device in VIEWPORTS:
            screens += capture_flow(browser, args.source, record, out, device)
        browser.close()

    (out / "capture.json").write_text(
        json.dumps(
            {
                "source_app": "monothinker",
                "source_url": args.source,
                "record_id": record["id"],
                "record_created_at": record["created_at"],
                "reading_model": record.get("model"),
                "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "screens": screens,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"captured {len(screens)} screens and record {record['id']} into {out}")


if __name__ == "__main__":
    main()
