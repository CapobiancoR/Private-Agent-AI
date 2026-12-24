"""Elevation broker: runs ONE command as administrator only after the yes from the phone.

It runs elevated (you install it, once, with install-elevate.ps1: you accept the UAC prompt) and listens only on 127.0.0.1.
No shortcuts: every request shows the exact command, is valid for 2 minutes, runs once, and ends up in the log.
Approval requires the phone's secret (in the iOS keychain, behind Face ID). Only its hash stays on the PC
in a folder readable only by administrators: whoever runs as your user (Qwen included) cannot approve on their own.
"""

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA = Path(os.environ.get("PA_ELEVATE_DIR") or Path(os.environ.get("ProgramData", "C:/ProgramData")) / "PrivateAgent")
LOG = DATA / "elevation.log"
HASH = DATA / "approver.hash"
PORT = int(os.environ.get("PA_ELEVATE_PORT", "8096"))
TTL = 120
TIMEOUT = 300
MAX_COMMAND = 4000
MAX_OUTPUT = 20000

requests = {}
lock = threading.Lock()
failures = []  # times of wrong secrets


def log(event, **fields):
    DATA.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **fields}, ensure_ascii=False) + "\n")


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def pair():
    """Creates the phone's secret: shows it once, keeps only the hash."""
    secret = secrets.token_urlsafe(24)
    DATA.mkdir(parents=True, exist_ok=True)
    HASH.write_text(digest(secret), encoding="ascii")
    log("paired")
    return secret


def authorized(secret):
    now = time.time()
    failures[:] = [moment for moment in failures if now - moment < 300]
    if len(failures) >= 5:
        return False  # 5-minute lockout after 5 errors
    try:
        good = hmac.compare_digest(HASH.read_text(encoding="ascii").strip(), digest(str(secret or "")))
    except OSError:
        good = False
    if not good:
        failures.append(now)
    return good


def expire():
    now = time.time()
    for item in requests.values():
        if item["status"] == "pending" and now - item["created"] > TTL:
            item["status"] = "expired"
            log("expired", id=item["id"])


def public(item):
    return {key: item[key] for key in ("id", "command", "cwd", "status", "created", "who")}


def run(item):
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", item["command"]],
            cwd=item["cwd"] or None,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT,
        )
        item.update(code=done.returncode, output=(done.stdout + done.stderr)[-MAX_OUTPUT:])
    except subprocess.TimeoutExpired:
        item.update(code=-1, output="Tempo scaduto (5 minuti).")
    except OSError as problem:
        item.update(code=-1, output=str(problem))
    item["status"] = "done"
    log("finished", id=item["id"], code=item["code"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(min(size, 20000)) or b"{}")

    def do_POST(self):
        try:
            body = self.body()
            with lock:
                expire()
                if self.path == "/request":  # from padmin: anyone on the PC can ask, nobody can approve
                    command = str(body.get("command") or "").strip()
                    if not 0 < len(command) <= MAX_COMMAND:
                        return self.reply(400, {"error": "Empty or too long command."})
                    if sum(item["status"] == "pending" for item in requests.values()) >= 5:
                        return self.reply(429, {"error": "Too many pending requests."})
                    item = {
                        "id": secrets.token_hex(8),
                        "ticket": secrets.token_urlsafe(16),
                        "command": command,
                        "cwd": str(body.get("cwd") or "")[:300],
                        "who": str(body.get("who") or "")[:60],
                        "status": "pending",
                        "created": time.time(),
                    }
                    requests[item["id"]] = item
                    log("requested", id=item["id"], command=command, cwd=item["cwd"], who=item["who"])
                    return self.reply(200, {"id": item["id"], "ticket": item["ticket"]})
                if self.path == "/result":  # only whoever made the request (has the ticket)
                    item = requests.get(str(body.get("id")))
                    if not item or not hmac.compare_digest(item["ticket"], str(body.get("ticket") or "")):
                        return self.reply(404, {"error": "Richiesta sconosciuta."})
                    return self.reply(200, {key: item.get(key) for key in ("status", "code", "output")})
                if self.path == "/waiting":  # only how many, never which: the phone needs it to notify you
                    return self.reply(200, {"count": sum(item["status"] == "pending" for item in requests.values())})
                if not authorized(body.get("secret")):
                    log("denied-auth")
                    return self.reply(403, {"error": "Invalid phone secret."})
                if self.path == "/pending":
                    return self.reply(200, {"items": [public(item) for item in requests.values() if item["status"] == "pending"]})
                if self.path == "/decide":
                    item = requests.get(str(body.get("id")))
                    if not item or item["status"] != "pending":
                        return self.reply(409, {"error": "Request no longer valid."})
                    # The phone sends back the command it saw: if it does not match, it is not executed.
                    if body.get("allow") is True and body.get("command") == item["command"]:
                        item["status"] = "running"
                        log("approved", id=item["id"], command=item["command"])
                        threading.Thread(target=run, args=(item,), daemon=True).start()
                    else:
                        item["status"] = "rejected"
                        log("rejected", id=item["id"], mismatch=bool(body.get("allow") is True))
                    return self.reply(200, {"status": item["status"]})
            self.reply(404, {"error": "Operazione sconosciuta."})
        except (ValueError, OSError) as problem:
            self.reply(400, {"error": str(problem)[:200]})


def main():
    import sys

    if sys.argv[1:] == ["pair"]:
        print(pair())
        return
    DATA.mkdir(parents=True, exist_ok=True)
    log("started", port=PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
