"""Login vault, encrypted with Windows (DPAPI): readable only by your user on this PC."""

import ctypes
import json
import os
import re
from ctypes import wintypes
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent / "coding-state" / "vault.dat"


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(function, data):
    source = ctypes.create_string_buffer(data, len(data))
    incoming = Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_char)))
    outgoing = Blob()
    if not function(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise OSError("Windows cannot open the login vault.")
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.data)


def _cipher(data, reveal=False):
    """DPAPI on Windows; elsewhere the file permission counts (owner only)."""
    if os.name != "nt":
        return data
    crypt = ctypes.windll.crypt32
    return _dpapi(crypt.CryptUnprotectData if reveal else crypt.CryptProtectData, data)


def load():
    if not VAULT.exists():
        return []
    return json.loads(_cipher(VAULT.read_bytes(), reveal=True).decode("utf-8"))


def _store(entries):
    VAULT.parent.mkdir(parents=True, exist_ok=True)
    temporary = VAULT.with_suffix(".tmp")
    temporary.write_bytes(_cipher(json.dumps(entries).encode("utf-8")))
    os.chmod(temporary, 0o600)
    os.replace(temporary, VAULT)


def clean_site(value):
    host = value.strip().lower().split("://")[-1].split("/")[0].split("@")[-1].split(":")[0].removeprefix("www.")
    if host not in ("localhost", "127.0.0.1") and not re.fullmatch(r"(?=.{4,100}$)([a-z0-9-]+\.)+[a-z]{2,}", host):
        raise ValueError("Invalid site: write for example apple.com.")
    return host


def save(name, site, username, password):
    name = name.strip()[:40]
    if not name or not password:
        raise ValueError("At least name, site and password are required.")
    if len(password) > 300 or len(username) > 200:
        raise ValueError("Values too long.")
    entry = {"name": name, "site": clean_site(site), "username": username.strip(), "password": password}
    _store([item for item in load() if item["name"].lower() != name.lower()] + [entry])


def delete(name):
    _store([item for item in load() if item["name"].lower() != name.strip().lower()])


def public():
    """What can be shown: never the passwords."""
    return [{"name": item["name"], "site": item["site"], "username": item["username"]} for item in load()]


def find(name):
    return next((item for item in load() if item["name"].lower() == str(name).strip().lower()), None)


def site_matches(url_host, site):
    return url_host == site or url_host.endswith("." + site)
