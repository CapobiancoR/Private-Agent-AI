"""APNs push notifications at the end of an answer. OFF until `chat-state/push.json` exists.

To turn them on you need an Apple APNs key (.p8), the Push Notifications capability on the App ID
your bundle id (PA_BUNDLE_ID), the phone registration in the app (POST /api/devices) and the packages
`pyjwt[crypto]` and `httpx[http2]`. push.json: {"key_path":…, "key_id":…, "team_id":…, "sandbox": false}.
The notification contains neither the question nor the answer.
"""

import json
import os
import re
import threading
import time
from pathlib import Path

import localenv  # noqa: F401  (loads .env.local)

DIR = Path(__file__).resolve().parent / "chat-state"
CONFIG, DEVICES = DIR / "push.json", DIR / "devices.json"
TOPIC = os.environ.get("PA_BUNDLE_ID", "com.example.privateagent")
TOKEN = re.compile(r"^[0-9a-fA-F]{64,200}$")
_lock = threading.Lock()


def devices():
    try:
        return json.loads(DEVICES.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def register(token):
    if not TOKEN.match(token or ""):
        raise ValueError("Invalid device token.")
    with _lock:
        DIR.mkdir(exist_ok=True)
        saved = [item for item in devices() if item != token.lower()]
        DEVICES.write_text(json.dumps([*saved, token.lower()][-10:]), encoding="utf-8")


def enabled():
    return CONFIG.exists()


def _send(config, token, payload):
    import httpx
    import jwt

    bearer = jwt.encode(
        {"iss": config["team_id"], "iat": int(time.time())},
        Path(config["key_path"]).read_text(),
        algorithm="ES256",
        headers={"kid": config["key_id"]},
    )
    host = "api.sandbox.push.apple.com" if config.get("sandbox") else "api.push.apple.com"
    with httpx.Client(http2=True, timeout=15) as client:
        client.post(
            f"https://{host}/3/device/{token}",
            json=payload,
            headers={"authorization": f"bearer {bearer}", "apns-topic": TOPIC, "apns-push-type": "alert"},
        ).raise_for_status()


def notify(ok, conversation="", send=_send, body=""):
    if not enabled():
        return 0
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    body = body or "The answer is ready." if ok else "The answer was interrupted."
    payload = {"aps": {"alert": {"title": "Private Agent", "body": body}, "sound": "default"}, "conversation": conversation}
    sent = 0
    for token in devices():
        try:
            send(config, token, payload)
            sent += 1
        except Exception as exc:
            print("push:", str(exc)[:200], flush=True)
    return sent
