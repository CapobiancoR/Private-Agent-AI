"""Permission modes in Coding: which requests approve themselves.

manual  everything waits for your yes
auto    never asks: approves on its own, and rejects on its own what is critical
free    never asks: approves critical actions too

In auto and free only the browser steps (CAPTCHA, codes) and saving a login stay with you. Whatever
touches the login vault and the service keys is rejected without asking. The choice also applies to new
sessions. The filter recognizes commands from their text: it reduces the risk, it does not remove it
(a script written by Qwen and then run can do anything).
"""

import json
import os
import re
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "coding-state" / "modes.json"
MODES = ("manuale", "auto", "libera")

SECRETS = re.compile(
    r"coding-state|:809[345]\b|desktop\.token|x-desktop-token|/api/access|accounts\.py|remote\.py|vault\.(dat|py)|app\.pass|server\.pass|protecteddata|cryptunprotect|\bcmdkey\b",
    re.I,
)
# In auto only the operations that destroy data or shut the computer down are rejected.
DESTRUCTIVE = re.compile(
    r"""
    \brm\s+(-\w*\s+)*-\w*[rf] | \b(mkfs|fdisk|parted|wipefs|shred|diskpart|format-volume)\b | \bdd\s+.*of=/dev/
  | \b(shutdown|reboot|poweroff|halt|restart-computer|stop-computer)\b | \b(sudo|gsudo|runas|pkexec)\b | -verb\s+runas
  | \b(remove-item|rmdir|rd|del)\b.*(-recurse|/s\b) | \bgit\s+(push\s+.*(--force|-f\b)|reset\s+--hard|clean\s+-\w*f)
  | \breg(\.exe)?\s+delete\b | :\(\)\s*\{
""",
    re.I | re.X,
)
CRITICAL_BROWSER = re.compile(
    r"\b(pay|buy|purchase|checkout|order|subscribe|delete|remove|submit|send|publish|confirm|accept|agree|sign|transfer|paga|compra|acquista|ordina|abbonati|elimina|rimuovi|invia|pubblica|conferma|accetta|firma|bonifico)\w*",
    re.I,
)


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get(session):
    modes = load()
    return modes.get(session) or modes.get("*", "manuale")


def put(session, mode):
    if mode not in MODES:
        raise ValueError("Invalid mode.")
    modes = load()
    modes.pop(session, None)
    modes[session] = mode
    modes["*"] = mode  # the last choice applies to new sessions
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(modes), encoding="utf-8")
    os.replace(temporary, FILE)


GRANTS = FILE.with_name("folders.json")  # folders authorized from the phone, per session


def normal(path):
    """Absolute path in comparable form, without the trailing /* if any."""
    return os.path.normpath(str(path).replace("*", "")).lower().rstrip("\\") + "\\"


def inside(path, folders):
    return any(normal(path).startswith(normal(folder)) for folder in folders)


def grants():
    try:
        return json.loads(GRANTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def granted(session):
    return grants().get(session, [])


def grantable(resources):
    """The folder that can be authorized as a whole, or None (too broad or reserved)."""
    if len(resources) != 1:
        return None
    path = os.path.normpath(str(resources[0]).replace("*", ""))
    home = str(Path.home())
    too_wide = (
        os.path.dirname(path) == path
        or normal(home).startswith(normal(path))
        or inside(path, [os.environ.get("SystemRoot", "C:\\Windows")])
    )
    return None if not os.path.isabs(path) or too_wide or SECRETS.search(path) else path


def grant(session, folder):
    known = grants()
    known[session] = [*[item for item in known.get(session, []) if item != folder], folder]
    GRANTS.parent.mkdir(parents=True, exist_ok=True)
    temporary = GRANTS.with_suffix(".tmp")
    temporary.write_text(json.dumps(known), encoding="utf-8")
    os.replace(temporary, GRANTS)


def decide(mode, action, resources, data, folder, extra=()):
    """ "once", "reject" or None (you decide from the phone). data is the tool's input."""
    if action in ("web_ask_user", "web_login_save"):
        return None
    text = " ".join([*map(str, resources), json.dumps(data, ensure_ascii=False), str(data.get("command", ""))])
    auto = mode in ("auto", "libera")
    if SECRETS.search(text):
        return "reject" if auto else None
    # A folder you authorized applies in every mode.
    if action == "external_directory" and resources and all(inside(item, extra) for item in resources):
        return "once"
    if not auto:
        return None
    if mode == "libera":
        return "once"
    if action == "shell":
        command = str(data.get("command") or " | ".join(map(str, resources)))
        return "reject" if DESTRUCTIVE.search(command) else "once"
    if action.startswith("web_browser_") and (data.get("submit") or CRITICAL_BROWSER.search(json.dumps(data, ensure_ascii=False))):
        return "reject"
    return "once"
