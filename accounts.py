"""Who can come in from the Internet: a single Google account and only devices approved on the computer.

Setup (on the computer that acts as the server):
  python accounts.py setup you@gmail.com CLIENT_ID [CLIENT_ID ...]
  python accounts.py list | approve CODE | revoke CODE | coding on|off
"""

import hashlib
import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.append(str(ROOT / "web-deps"))
import providers  # same on-disk encryption

STORE = Path(os.environ.get("PRIVATE_AGENT_ACCOUNTS") or ROOT.parent / "coding-state" / "accounts.bin")
_lock = threading.RLock()
_attempts = []


class AccessError(Exception):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.status = status


def _load():
    if not STORE.exists():
        return {"email": "", "sub": "", "client_ids": [], "devices": {}, "remote_coding": False}
    return json.loads(providers._protect(STORE.read_bytes(), reveal=True).decode("utf-8"))


def _save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STORE.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(providers._protect(json.dumps(data).encode("utf-8")))
    os.replace(temporary, STORE)


def configured():
    data = _load()
    return bool(data["email"] and data["client_ids"])


def setup(email, client_ids):
    with _lock:
        data = _load()
        email = email.strip().lower()
        if email != data["email"]:  # new owner: the old devices are dropped
            data.update(email=email, sub="", devices={})
        data["client_ids"] = client_ids
        _save(data)


def _google_claims(token, client_ids):
    from google.auth.transport import requests as transport
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, transport.Request(), client_ids)


def login(token, device_name, verify=_google_claims):
    """Exchanges the Google token for a device token, inactive until you approve it."""
    with _lock:
        now = time.time()
        _attempts[:] = [t for t in _attempts if now - t < 600]
        if len(_attempts) >= 10:
            raise AccessError("Too many attempts, try again shortly.", 429)
        _attempts.append(now)
        data = _load()
    if not (data["email"] and data["client_ids"]):
        raise AccessError("Access from the Internet is not configured.", 403)
    try:
        claims = verify(str(token or ""), data["client_ids"])
        fresh = now - float(claims["iat"]) < 600
        valid = claims["iss"] in ("accounts.google.com", "https://accounts.google.com") and claims.get("email_verified") is True
        sub, email = str(claims["sub"]), str(claims["email"]).lower()
    except Exception:
        raise AccessError("Invalid Google sign-in.") from None
    if not (fresh and valid):
        raise AccessError("Invalid Google sign-in.")
    with _lock:
        data = _load()
        # On first sign-in the account's stable identifier is pinned, not just the email address.
        if (data["sub"] and sub != data["sub"]) or (not data["sub"] and email != data["email"]):
            raise AccessError("This account is not the owner of the server.", 403)
        data["sub"] = sub
        device = secrets.token_urlsafe(32)
        code = secrets.token_hex(3).upper()
        pending = [key for key, value in data["devices"].items() if not value["approved"]]
        for key in pending[:-4]:
            del data["devices"][key]
        data["devices"][_hash(device)] = {
            "code": code,
            "name": str(device_name or "dispositivo")[:60],
            "created": int(now),
            "approved": False,
        }
        _save(data)
    return {"token": device, "code": code}


def _hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def check(authorization):
    token = str(authorization or "").removeprefix("Bearer ")
    device = _load()["devices"].get(_hash(token)) if token else None
    if not device:
        raise AccessError("Sign in again.")
    if not device["approved"]:
        raise AccessError(f"Device waiting: approve it on the computer with code {device['code']}.", 403)
    return device


def devices():
    return [{k: v for k, v in device.items()} for device in _load()["devices"].values()]


def approve(code):
    with _lock:
        data = _load()
        found = [d for d in data["devices"].values() if d["code"] == code.upper()]
        for device in found:
            device["approved"] = True
        _save(data)
    return bool(found)


def revoke(code):
    with _lock:
        data = _load()
        kept = {k: d for k, d in data["devices"].items() if d["code"] != code.upper()}
        removed = len(data["devices"]) - len(kept)
        data["devices"] = kept
        _save(data)
    return bool(removed)


def remote_coding(value=None):
    with _lock:
        data = _load()
        if value is not None:
            data["remote_coding"] = bool(value)
            _save(data)
    return data["remote_coding"]


def main(args):
    command, rest = (args[0] if args else "list"), args[1:]
    if command == "setup" and len(rest) >= 2:
        setup(rest[0], rest[1:])
        print("Owner set.")
    elif command in ("approve", "revoke") and rest:
        print("Done." if {"approve": approve, "revoke": revoke}[command](rest[0]) else "Code not found.")
    elif command == "coding" and rest:
        print("Remote Coding:", "on" if remote_coding(rest[0] == "on") else "off")
    elif command == "list":
        for device in devices():
            print(device["code"], "approved" if device["approved"] else "waiting", device["name"])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
