"""Impedisce la sospensione del computer finche' il server e' acceso (Windows e Mac).

Su Linux ci pensano systemd-inhibit (desktop e servizio). Si disattiva con
{"keepAwake": false} in ~/.private-agent/desktop.json.
"""

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def wanted():
    try:
        return json.loads((Path.home() / ".private-agent" / "desktop.json").read_text(encoding="utf-8")).get("keepAwake") is not False
    except (OSError, ValueError):
        return True


def _windows():
    import ctypes

    # Il flag vale per il thread che lo imposta: questo resta vivo quanto il server.
    while True:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        time.sleep(60)


def start():
    if not wanted():
        return
    if os.name == "nt":
        threading.Thread(target=_windows, daemon=True).start()
    elif shutil.which("caffeinate"):  # macOS: resta attivo finche' vive questo processo
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
