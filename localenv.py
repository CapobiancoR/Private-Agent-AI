"""Loads `.env.local` (untracked) into the environment variables, without overriding those already set."""

import os
from pathlib import Path

_loaded = False


def load():
    global _loaded
    if _loaded:
        return
    _loaded = True
    path = Path(__file__).resolve().parent / ".env.local"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load()
