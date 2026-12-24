"""How the server is reached: Tailscale (default) or also a Cloudflare tunnel.

Port 8093 and the tunnel exist only if you chose Cloudflare and set up your Google account.
"""

import json
import os
import re
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import accounts
import providers

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "coding-state"
STORE = Path(os.environ.get("PRIVATE_AGENT_REMOTE") or STATE / "remote.bin")
INSTRUCTIONS = ROOT / "ios-client" / "src" / "instructions.json"
PUBLIC_PORT = 8093
_lock = threading.RLock()
_listener = None
_tunnel = None
_handler = None


class RemoteError(Exception):
    pass


def _load():
    if not STORE.exists():
        return {"mode": "tailscale", "hostname": "", "tunnel_token": ""}
    return json.loads(providers._protect(STORE.read_bytes(), reveal=True).decode("utf-8"))


def _save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STORE.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(providers._protect(json.dumps(data).encode("utf-8")))
    os.replace(temporary, STORE)


def cloudflared():
    return shutil.which("cloudflared") or next(
        (
            p
            for p in (r"C:\Program Files (x86)\cloudflared\cloudflared.exe", r"C:\Program Files\cloudflared\cloudflared.exe")
            if os.path.exists(p)
        ),
        None,
    )


def status():
    data, account = _load(), accounts._load()
    return {
        "mode": data["mode"],
        "hostname": data["hostname"],
        "has_token": bool(data["tunnel_token"]),
        "email": account["email"],
        "client_ids": account["client_ids"],
        "remote_coding": account["remote_coding"],
        "devices": accounts.devices(),
        "cloudflared": bool(cloudflared()),
        "running": _tunnel is not None and _tunnel.poll() is None,
        "instructions": json.loads(INSTRUCTIONS.read_text(encoding="utf-8")),
    }


def apply(handler=None):
    """Turns the public port and the tunnel on or off according to what is saved."""
    global _listener, _tunnel, _handler
    with _lock:
        _handler = handler or _handler
        data = _load()
        if _tunnel is not None:
            _tunnel.terminate()
            _tunnel = None
        wanted = data["mode"] == "cloudflare" and accounts.configured() and _handler is not None
        if wanted and _listener is None:
            _listener = ThreadingHTTPServer(("127.0.0.1", PUBLIC_PORT), _handler)
            _listener.tailnet, _listener.public, _listener.settings, _listener.desktop = True, True, False, False
            threading.Thread(target=_listener.serve_forever, daemon=True).start()
        elif not wanted and _listener is not None:
            _listener.shutdown()
            _listener.server_close()
            _listener = None
        program = cloudflared()
        if wanted and program and data["tunnel_token"]:
            # The token goes through the environment, not the command line visible to other processes.
            _tunnel = subprocess.Popen(
                [program, "tunnel", "--no-autoupdate", "run"],
                env={**os.environ, "TUNNEL_TOKEN": data["tunnel_token"]},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )


def handle(body):
    """Changes arrive here only after the caller has given the Coding key."""
    action = body.get("action")
    if action == "save":
        with _lock:
            data = _load()
            mode = body.get("mode", data["mode"])
            if mode not in ("tailscale", "cloudflare"):
                raise RemoteError("Invalid choice.")
            hostname = str(body.get("hostname", data["hostname"])).strip().lower().removeprefix("https://").strip("/")
            if hostname and not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", hostname):
                raise RemoteError("Invalid public name (example: agent.yourdomain.com).")
            token = str(body.get("tunnel_token") or "").strip()
            if token and not re.fullmatch(r"[A-Za-z0-9_=+/-]{20,2000}", token):
                raise RemoteError("Invalid tunnel token.")
            email = str(body.get("email") or "").strip().lower()
            ids = [str(i).strip() for i in body.get("client_ids") or [] if str(i).strip()]
            if any(not i.endswith(".apps.googleusercontent.com") for i in ids):
                raise RemoteError("A client ID ends with .apps.googleusercontent.com.")
            current = accounts._load()
            if email or ids:
                if not ((email or current["email"]) and (ids or current["client_ids"])):
                    raise RemoteError("Both the Google address and at least one client ID are required.")
                accounts.setup(email or current["email"], ids or current["client_ids"])
            if mode == "cloudflare" and not accounts.configured():
                raise RemoteError("Set the Google account and the client IDs before Cloudflare.")
            data.update(mode=mode, hostname=hostname, tunnel_token=token or data["tunnel_token"])
            _save(data)
        apply()
    elif action in ("approve", "revoke"):
        getattr(accounts, action)(str(body.get("code") or ""))
    elif action == "coding":
        accounts.remote_coding(bool(body.get("on")))
    elif action is not None:
        raise RemoteError("Unrecognized action.")
    return status()
