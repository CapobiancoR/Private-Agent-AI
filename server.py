"""Starts the Private Agent server on Windows, Linux or Mac.

  python server.py            chat, memory, settings and desktop app (and Coding if OpenCode is present)
                              on Linux/Mac it also starts llama.cpp if it finds llama-server and a .gguf (llm_local.py)

The model is chosen in the app: a local one already running (llama.cpp, Ollama, LM Studio) or an external
provider. On Windows with llama.cpp, start-server.ps1 and start-tailnet.ps1 remain handy.
"""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

import components
import localenv  # noqa: F401  (loads .env.local)

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "coding-state"
DEPS = ROOT / "web-deps"


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def dependencies():
    stamp = DEPS / ".installed"
    wanted = (ROOT / "requirements-web.txt").read_text(encoding="utf-8")
    if stamp.exists() and stamp.read_text(encoding="utf-8") == wanted:
        return
    print("Installo le dipendenze Python...", flush=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "--target", str(DEPS), "-r", str(ROOT / "requirements-web.txt")],
        check=True,
    )
    stamp.write_text(wanted, encoding="utf-8")


def tailscale_ip():
    program = shutil.which("tailscale") or next(
        (
            p
            for p in (r"C:\Program Files\Tailscale\tailscale.exe", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
            if os.path.exists(p)
        ),
        None,
    )
    if not program:
        return None
    try:
        lines = subprocess.run([program, "ip", "-4"], capture_output=True, text=True, timeout=10, check=True).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    return lines[0] if lines else None


def start_coding():
    """OpenCode, only on this computer, with configuration and sessions separate from your own."""
    if listening(4096):
        return
    program = components.ensure_opencode()
    if not program:
        print("Coding is off: OpenCode could not be installed (Node.js 20+ is required).")
        return
    config = STATE / "config" / "opencode"
    for folder in (config, STATE / "data", STATE / "cache", ROOT.parent / "coding-workspace"):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        components.ensure_browser()
    except Exception as exc:
        print("Agent browser not installed:", exc, flush=True)
    token, password = secrets.token_hex(32), secrets.token_hex(32)
    text = (ROOT / "coding" / "opencode.jsonc").read_text(encoding="utf-8")
    # The project's configuration has the paths of one specific computer: here they become yours.
    for old, new in (
        ("D:/LLM-on-premise/Qwen4-35B-A3B", ROOT.as_posix()),
        ("D:/LLM-on-premise/coding-state", STATE.as_posix()),
        ("C:/Python312/python.exe", Path(sys.executable).as_posix()),
        ("__PROXY_TOKEN__", token),
    ):
        text = text.replace(old, new)
    (config / "opencode.jsonc").write_text(text, encoding="utf-8")
    (STATE / "proxy.token").write_text(token, encoding="ascii")
    (STATE / "server.pass").write_text(password, encoding="ascii")
    subprocess.run([sys.executable, str(ROOT / "projects_index.py")], check=False)
    env = {
        **os.environ,
        "XDG_CONFIG_HOME": str(STATE / "config"),
        "XDG_DATA_HOME": str(STATE / "data"),
        "XDG_STATE_HOME": str(STATE / "data"),
        "XDG_CACHE_HOME": str(STATE / "cache"),
        "OPENCODE_PASSWORD": password,
    }
    with open(STATE / "server.out.log", "wb") as out, open(STATE / "server.err.log", "wb") as err:
        subprocess.Popen(
            [program, "serve", "--hostname", "127.0.0.1", "--port", "4096"],
            cwd=ROOT.parent / "coding-workspace",
            env=env,
            stdout=out,
            stderr=err,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def main():
    if sys.version_info < (3, 10):
        print("Python 3.10 or later is required (on Mac: brew install python).")
        return 1
    STATE.mkdir(parents=True, exist_ok=True)
    if listening(8095):
        print("Server already running.")
        return 0
    components.extend_path()
    dependencies()
    try:
        import keepawake

        keepawake.start()
    except Exception as exc:
        print("Anti-sospensione non attivo:", exc)
    try:
        import llm_local

        if llm_local.start(STATE) is None and not llm_local.listening(8080):
            print("Nessun modello locale avviato: scegli un fornitore nell'app o esegui 'private-agent model'.")
    except Exception as exc:
        print("Modello locale non avviato:", exc)

    # OpenCode, browser and voice in the background: the chat opens right away, also during the first install.
    def background(name, start):
        try:
            start()
        except Exception as exc:
            print(f"{name} not started:", exc, flush=True)

    for name, start in (("Coding", start_coding), ("Voice", lambda: components.start_voice(STATE))):
        threading.Thread(target=background, args=(name, start), daemon=True).start()
    address = tailscale_ip()
    if not address:
        print("Tailscale is not connected: for now it only works on this computer.")
    return subprocess.call([os.environ.get("PA_PYTHON") or sys.executable, str(ROOT / "web-bridge.py"), address or "127.0.0.1"], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
