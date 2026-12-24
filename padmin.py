"""padmin <command>: asks to run a command as administrator and waits for the yes from the phone."""

import json
import os
import sys
import time
from urllib.request import Request, urlopen

BASE = f"http://127.0.0.1:{os.environ.get('PA_ELEVATE_PORT', '8096')}"


def call(path, body):
    with urlopen(Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=15) as response:
        return json.loads(response.read())


def main():
    command = " ".join(sys.argv[1:]).strip()
    if not command:
        print("Uso: padmin <comando>")
        return 2
    try:
        ticket = call("/request", {"command": command, "cwd": os.getcwd(), "who": "padmin"})
    except OSError:
        print("The elevation service is not running on the PC (install-elevate.ps1).")
        return 3
    print("Waiting for approval from the phone (expires in 2 minutes)...", flush=True)
    while True:
        time.sleep(1.5)
        result = call("/result", ticket)
        if result["status"] == "pending" or result["status"] == "running":
            continue
        if result["status"] == "done":
            print(result.get("output") or "")
            return int(result.get("code") or 0)
        print({"rejected": "Rejected from the phone.", "expired": "Richiesta scaduta."}.get(result["status"], result["status"]))
        return 1


if __name__ == "__main__":
    sys.exit(main())
