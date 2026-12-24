"""Installs and starts by itself what is needed besides the server: Node, OpenCode, the browser and the voice.

No sudo: everything lands next to the server (or in ~/.local/opt/node). Apps started from an icon do not
inherit the terminal's PATH, so programs installed by the user have to be looked up by hand.
"""

import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "coding-state"
TOOLS = STATE / "tools"
BROWSER = STATE / "browser"
VOICE_DEPS = ROOT.parent / "voice-deps"
NODE_HOME = Path.home() / ".local" / "opt" / "node"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def extend_path():
    """Adds to PATH the folders where node, npm, opencode and llama-server usually live."""
    if os.name == "nt":
        return
    home = Path.home()
    nvm = sorted(
        (home / ".nvm" / "versions" / "node").glob("v*/bin"),
        key=lambda p: [int(n) for n in p.parent.name[1:].split(".") if n.isdigit()],
        reverse=True,
    )
    extra = [NODE_HOME / "bin", home / ".local" / "bin", home / ".opencode" / "bin", *nvm[:1], Path("/usr/local/bin"), Path("/snap/bin")]
    current = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join([*current, *(str(p) for p in extra if p.is_dir() and str(p) not in current)])


def _node_ok(program):
    try:
        out = subprocess.run(
            [program, "-p", "process.versions.node"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW
        ).stdout
        return int(out.split(".")[0]) >= 20
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def ensure_node():
    program = shutil.which("node")
    if program and _node_ok(program) and shutil.which("npm"):
        return True
    own = NODE_HOME / "bin"
    if (own / "node").exists() and _node_ok(str(own / "node")):
        os.environ["PATH"] = str(own) + os.pathsep + os.environ.get("PATH", "")
        return True
    if platform.system() != "Linux":
        print("Node.js 20 or later is required (https://nodejs.org).", flush=True)
        return False
    arch = {"x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    if not arch:
        return False
    print("Downloading Node.js 22...", flush=True)
    listing = urllib.request.urlopen("https://nodejs.org/dist/index.tab", timeout=60).read().decode()
    version = next(line.split("\t")[0] for line in listing.splitlines() if line.startswith("v22."))
    with tempfile.TemporaryDirectory() as temporary:
        archive = Path(temporary) / "node.tar.xz"
        urllib.request.urlretrieve(f"https://nodejs.org/dist/{version}/node-{version}-linux-{arch}.tar.xz", archive)
        with tarfile.open(archive) as tar:
            tar.extractall(temporary, filter="tar")
        NODE_HOME.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(NODE_HOME, ignore_errors=True)
        shutil.move(str(Path(temporary) / f"node-{version}-linux-{arch}"), NODE_HOME)
    os.environ["PATH"] = str(NODE_HOME / "bin") + os.pathsep + os.environ.get("PATH", "")
    return True


def _npm(prefix, package):
    prefix.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [shutil.which("npm"), "install", "--prefix", str(prefix), "--no-fund", "--no-audit", package], check=True, creationflags=NO_WINDOW
    )


def ensure_opencode():
    """The opencode command: the installed one if it is version 2, otherwise our own copy."""
    own = TOOLS / "node_modules" / ".bin" / ("opencode.cmd" if os.name == "nt" else "opencode")
    if own.exists():
        return str(own)
    found = shutil.which("opencode.cmd" if os.name == "nt" else "opencode")
    if found:
        try:
            out = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout
            if " v2." in f" {out}" or out.strip().startswith("2."):
                return found
        except (OSError, subprocess.SubprocessError):
            pass
    if not ensure_node():
        return None
    print("Installing OpenCode...", flush=True)
    _npm(TOOLS, "@opencode/cli@2")
    return str(own) if own.exists() else None


def ensure_browser():
    """Playwright MCP, plus a Chromium if the computer has no Chrome (or Edge on Windows)."""
    if not ensure_node():
        return
    if not (BROWSER / "node_modules" / "@playwright" / "mcp" / "cli.js").exists():
        print("Installing the browser control...", flush=True)
        _npm(BROWSER, "@playwright/mcp")
    if os.name != "nt" and not system_chrome() and not bundled_chromium():
        print("Downloading Chromium for the agent's browser...", flush=True)
        core = BROWSER / "node_modules" / "playwright-core" / "cli.js"
        subprocess.run(
            [shutil.which("node"), str(core), "install", "chromium"],
            check=True,
            env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(BROWSER / "chromium")},
        )


def system_chrome():
    return (
        shutil.which("google-chrome")
        or shutil.which("google-chrome-stable")
        or ("/opt/google/chrome/chrome" if Path("/opt/google/chrome/chrome").exists() else None)
    )


def bundled_chromium():
    found = sorted((BROWSER / "chromium").glob("chromium-*/chrome-linux*/chrome"))
    return str(found[-1]) if found else None


def browser_arguments():
    """Playwright MCP options that suit this computer."""
    chosen = os.environ.get("PRIVATE_AGENT_BROWSER")
    if os.name == "nt" or sys.platform == "darwin":
        return ["--browser", chosen or ("msedge" if os.name == "nt" else "chrome")]
    if chosen:
        arguments = ["--browser", chosen]
    elif system_chrome():
        arguments = ["--browser", "chrome"]
    else:
        # Ubuntu forbids the sandbox to downloaded Chromium builds (AppArmor): without --no-sandbox it does not start.
        arguments = ["--browser", "chrome", "--executable-path", bundled_chromium() or "", "--no-sandbox"]
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        arguments.append("--headless")  # server without a screen: you see it from the phone
    return arguments


def start_voice(log_dir):
    """Local voice on 127.0.0.1:8091. The first time it installs the libraries and downloads the models."""
    if listening(8091):
        return
    python = sys.executable
    legacy = Path(r"D:\LLM-on-premise\voicevenv\Scripts\python.exe")  # the start-voice.ps1 install
    env = {**os.environ}
    if os.name == "nt" and legacy.exists():
        python = str(legacy)
    else:
        requirements = ROOT / "requirements-voice.txt"
        stamp = VOICE_DEPS / ".installed"
        wanted = requirements.read_text(encoding="utf-8") + f"num2words py{sys.version_info[0]}.{sys.version_info[1]}"
        if not stamp.exists() or stamp.read_text(encoding="utf-8") != wanted:
            print("Installing the local voice (the first time takes a few minutes)...", flush=True)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--quiet",
                    "--upgrade",
                    "--target",
                    str(VOICE_DEPS),
                    "--extra-index-url",
                    "https://download.pytorch.org/whl/cpu",
                    "-r",
                    str(requirements),
                ],
                check=True,
                creationflags=NO_WINDOW,
            )
            # Separately and without dependencies: 'docopt' (only for its command line) does not build on Debian/Ubuntu.
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "--no-deps", "--target", str(VOICE_DEPS), "num2words"],
                check=True,
                creationflags=NO_WINDOW,
            )
            stamp.write_text(wanted, encoding="utf-8")
        env["PYTHONPATH"] = str(VOICE_DEPS)
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    with open(Path(log_dir) / "voice.log", "ab") as log:
        subprocess.Popen(
            [python, "-X", "utf8", str(ROOT / "voice_service.py")], cwd=ROOT, env=env, stdout=log, stderr=log, creationflags=NO_WINDOW
        )
