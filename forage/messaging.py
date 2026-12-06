"""Sending an email or a text, through whichever provider is connected.

With no provider connected nothing leaves the machine: the message is recorded with
status "outbox" so everything upstream (sign-in links, the drip) can be exercised and
inspected without sending anyone anything.

Provider keys come from the environment (in the workspace, the service and the routine are
started under the secrets wrapper) or, on a Cloud in a Bottle instance, from its Secrets app.
"""

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from forage import secrets_service

USER_AGENT = "forage/0.1"


class SendError(RuntimeError):
    """The provider refused or could not be reached."""


@dataclass(frozen=True)
class Delivery:
    status: str  # "sent" or "outbox"
    provider: str
    provider_id: str = ""


def setting(name: str) -> str:
    """A provider setting: the environment first, then the instance's Secrets app."""
    return os.environ.get(name, "").strip() or secrets_service.get(name).strip()


def provider_for(channel: str) -> str | None:
    if channel == "email" and setting("RESEND_API_KEY") and setting("FORAGE_EMAIL_FROM"):
        return "resend"
    if channel == "sms" and setting("TWILIO_ACCOUNT_SID") and setting("TWILIO_AUTH_TOKEN") and (
        setting("TWILIO_FROM") or setting("TWILIO_MESSAGING_SERVICE_SID")
    ):
        return "twilio"
    return None


def _post(url: str, data: bytes, headers: dict[str, str]) -> dict[str, object]:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **headers}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise SendError(f"{exc.code}: {exc.read().decode('utf8', 'ignore')[:300]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SendError(str(exc)) from exc


def deliver(channel: str, to: str, subject: str, body: str) -> Delivery:
    provider = provider_for(channel)
    if provider == "resend":
        payload = {"from": setting("FORAGE_EMAIL_FROM"), "to": [to], "subject": subject, "text": body}
        result = _post(
            "https://api.resend.com/emails", json.dumps(payload).encode(),
            {"Authorization": f"Bearer {setting('RESEND_API_KEY')}", "Content-Type": "application/json"},
        )
        return Delivery("sent", "resend", str(result.get("id", "")))
    if provider == "twilio":
        sid = setting("TWILIO_ACCOUNT_SID")
        form = {"To": to, "Body": body}
        if setting("TWILIO_MESSAGING_SERVICE_SID"):
            form["MessagingServiceSid"] = setting("TWILIO_MESSAGING_SERVICE_SID")
        else:
            form["From"] = setting("TWILIO_FROM")
        token = base64.b64encode(f"{sid}:{setting('TWILIO_AUTH_TOKEN')}".encode()).decode()
        result = _post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", urllib.parse.urlencode(form).encode(),
            {"Authorization": f"Basic {token}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        return Delivery("sent", "twilio", str(result.get("sid", "")))
    return Delivery("outbox", "none")
