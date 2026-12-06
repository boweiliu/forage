"""Provider keys held by the instance's Secrets app, read at run time.

The app declares which keys it wants in its manifest; the instance owner approves them
and stores the values in the Secrets app. Nothing here ever writes a value anywhere.
"""

import json
import os
import time
import urllib.error
import urllib.request

KEYS = (
    "RESEND_API_KEY", "FORAGE_EMAIL_FROM",
    "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "TWILIO_MESSAGING_SERVICE_SID",
)
CACHE_SECONDS = 60

_cache: dict[str, str] = {}
_fetched_at = 0.0


def available() -> bool:
    return bool(os.environ.get("BOTTLE_ROUTER_URL") and os.environ.get("BOTTLE_APP_TOKEN"))


def get(name: str) -> str:
    """One stored key, or '' when there is no Secrets app, no approval, or no such key."""
    global _cache, _fetched_at
    if not available() or name not in KEYS:
        return ""
    if time.monotonic() - _fetched_at > CACHE_SECONDS:
        _cache, _fetched_at = _fetch(), time.monotonic()
    return _cache.get(name, "")


def _fetch() -> dict[str, str]:
    request = urllib.request.Request(
        f"{os.environ['BOTTLE_ROUTER_URL'].rstrip('/')}/api/services/v2/call/secrets/get",
        data=json.dumps({"keys": list(KEYS)}).encode(),
        headers={
            "Content-Type": "application/json",
            "X-OpenHost-Authorization": f"Bearer {os.environ['BOTTLE_APP_TOKEN']}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return {k: str(v) for k, v in json.load(response).get("secrets", {}).items()}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {}
