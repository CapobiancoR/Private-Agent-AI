"""Entry point for the desktop app: the same interface as the phone, only from this computer.

It needs a token that the app reads from disk: a website open in the browser cannot use it.
"""

import json
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UI = ROOT / "desktop" / "ui"
TOKEN = ROOT.parent / "coding-state" / "desktop.token"
POINTER = Path.home() / ".private-agent" / "location.json"
PORT = 8095
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".ttf": "font/ttf",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".css": "text/css",
}


def token():
    if not TOKEN.exists():
        TOKEN.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(secrets.token_hex(32))
    return TOKEN.read_text(encoding="ascii").strip()


def announce():
    """Tells the desktop app where this server is."""
    token()
    POINTER.parent.mkdir(parents=True, exist_ok=True)
    POINTER.write_text(json.dumps({"server": str(ROOT)}), encoding="utf-8")


def allowed(headers):
    return headers.get("Host") == f"127.0.0.1:{PORT}" and secrets.compare_digest(headers.get("X-Desktop-Token", ""), token())


def asset(path):
    """(content, type) of an interface file, or None."""
    name = path.split("?")[0].lstrip("/") or "index.html"
    target = (UI / name).resolve()
    if not target.is_relative_to(UI.resolve()) or not target.is_file():
        return None
    return target.read_bytes(), TYPES.get(target.suffix, "application/octet-stream")
