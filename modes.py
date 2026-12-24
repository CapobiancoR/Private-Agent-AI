"""Permission modes in Coding: which requests approve themselves.

manual  everything waits for your yes
auto    approves on its own, except what is critical
free    approves on its own even what is critical

In every mode the browser steps (CAPTCHA, codes) and everything that touches
the login vault and the service keys stay with you. The filter recognizes commands from their text: it reduces the
risk, it does not remove it (a script written by Qwen and then run can do anything).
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
CRITICAL_SHELL = re.compile(
    r"""
    \b(rm|del|erase|rmdir|rd|ri|remove-item|clear-content|clear-recyclebin|format|format-volume|diskpart)\b
  | \b(stop-process|taskkill|kill|spps|stop-service|set-service|sc\.exe|restart-computer|stop-computer|shutdown|logoff)\b
  | \b(reg(\.exe)?\s+(add|delete|import)|set-itemproperty|new-itemproperty|netsh|new-netfirewallrule|set-netfirewall\w*|bcdedit|schtasks|register-scheduledtask|set-executionpolicy|set-mppreference|takeown|icacls)\b
  | \bnet\s+(user|localgroup|share)\b | \brunas\b | \bsudo\b | \bgsudo\b | -verb\s+runas
  | \b(winget|choco|scoop|msiexec|install-module|install-package|add-appxpackage)\b | \bnpm\s+(i|install)\s+.*(-g|--global)\b | \bpip\s+install\b
  | \b(invoke-webrequest|invoke-restmethod|iwr|irm|curl|wget|start-bitstransfer|invoke-expression|iex)\b | frombase64string | -enc(odedcommand)?\b
  | \bgit\s+(push|reset|clean|checkout\s+--|restore) | \b(npm|cargo)\s+publish\b | \b(ssh|scp|sftp|ftp)\b
  | \b(python|py|node|ruby|perl)(\.exe)?\s+(-\w\s+)*-(c|e)\b | \b(powershell|pwsh|cmd|bash|wsl)(\.exe)?\b
  | \b(start-process|saps|invoke-item|ii)\b
  | \$env: | \$home\b | ~[\\/] | \.\.[\\/] | \\\\\w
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
    return load().get(session, "manuale")


def put(session, mode):
    if mode not in MODES:
        raise ValueError("Invalid mode.")
    modes = load()
    modes.pop(session, None)
    if mode != "manuale":
        modes[session] = mode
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


def outside_project(command, folders):
    """An absolute path outside the project folder and the authorized ones."""
    paths = re.findall(r"[a-z]:[\\/][^\s\"';|]*", command, re.I)
    return any(not inside(path, folders) for path in paths)


def approve(mode, action, resources, data, folder, extra=()):
    """True if the request is approved without asking. data is the tool's input."""
    if action in ("web_ask_user", "web_login_save"):
        return False
    text = " ".join([*map(str, resources), json.dumps(data, ensure_ascii=False), str(data.get("command", ""))])
    if SECRETS.search(text):
        return False
    # A folder you authorized applies in every mode.
    if action == "external_directory" and resources and all(inside(item, extra) for item in resources):
        return True
    if mode not in ("auto", "libera"):
        return False
    if mode == "libera":
        return True
    if action == "shell":
        command = str(data.get("command") or " | ".join(map(str, resources)))
        return bool(command) and not CRITICAL_SHELL.search(command) and not outside_project(command, [folder, *extra])
    if action in (
        "webfetch",
        "websearch",
        "web_browser_navigate",
        "web_browser_navigate_back",
        "web_browser_hover",
        "web_browser_tabs",
        "web_browser_resize",
        "web_browser_find",
    ):
        return True
    if action in ("web_browser_click", "web_browser_type", "web_browser_fill_form", "web_browser_select_option", "web_browser_press_key"):
        return bool(data) and not data.get("submit") and not CRITICAL_BROWSER.search(json.dumps(data, ensure_ascii=False))
    # Saved logins, file uploads, external folders, restricted files and everything that is not in the list.
    return False
