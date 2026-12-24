#!/usr/bin/env python3
"""Guided setup for Private Agent (Windows, macOS, Linux). Standard library only.

    python setup.py                    interactive: checks, then installs what you choose
    python setup.py --check            only check prerequisites
    python setup.py --dry-run          show what would be downloaded and installed, change nothing
    python setup.py --yes              accept the recommended answers
    python setup.py --profile moe|small --runtime llama|ollama --voice yes|no --rag yes|no

What it can do for you:
  1. Check the machine (Python, RAM, disk, GPU, Node.js, Tailscale, Ollama).
  2. Install the reasoning model, with the runtime of your choice:
       - llama.cpp (downloads the right release) + a GGUF from Hugging Face, or
       - Ollama (guided install, then `ollama pull`).
     Profiles: "moe"   Qwen4-35B-A3B (Mixture of Experts), the default. Needs about 16 GB of VRAM and 48+ GB of RAM.
               "small" Qwen3.5-9B Q6_K, runs on a single consumer GPU or even a CPU. What the maintainer runs day to day.
  3. Install the voice models (speech recognition and speech synthesis, on CPU).
  4. Install the document models (knowledge bases: Docling + txtai).
  5. Write your choices to `.env.local` (never committed).
Nothing is downloaded or installed without asking, unless you pass --yes.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = ROOT.parent  # runtime, venvs and models live next to the repository, like coding-state does
IS_WINDOWS = os.name == "nt"
GIB = 1024**3

PROFILES = {
    "moe": {
        "title": "Qwen4-35B-A3B (Mixture of Experts), Q4_K_M + MTP draft",
        "repo": "ggml-org/Qwen4-35B-A3B-GGUF",
        "files": [
            "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf",
            "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf",
            "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf",
        ],
        "draft": "mtp-Qwen4-35B-A3B-Q4_0.gguf",
        "main": "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf",
        "vram_gb": 16,
        "ram_gb": 48,
        "disk_gb": 40,
        "ollama": None,
    },
    "small": {
        "title": "Qwen3.5-9B, Q6_K",
        "repo": "unsloth/Qwen3.5-9B-GGUF",
        "files": ["Qwen3.5-9B-Q6_K.gguf"],
        "draft": None,
        "main": "Qwen3.5-9B-Q6_K.gguf",
        "vram_gb": 8,
        "ram_gb": 16,
        "disk_gb": 12,
        "ollama": "qwen3.5:9b-q4_K_M",
    },
}
VOICE_PACKAGES = ["pocket-tts", "onnx-asr[cpu,hub]", "soundfile", "num2words"]
VOICE_LANGUAGES = {"en": "english", "it": "italian", "es": "spanish", "fr": "french", "de": "german", "pt": "portuguese"}
ASR_MODEL = "nemo-parakeet-tdt-0.6b-v3"
RAG_EMBEDDING_MODELS = ["intfloat/multilingual-e5-small", "sentence-transformers/all-MiniLM-L6-v2"]


# ---------------------------------------------------------------- small helpers


class Ui:
    def __init__(self, yes, dry_run):
        self.yes, self.dry_run = yes, dry_run

    def say(self, text=""):
        print(text, flush=True)

    def step(self, text):
        print(f"\n== {text}", flush=True)

    def ok(self, text):
        print(f"  [ok]   {text}", flush=True)

    def warn(self, text):
        print(f"  [warn] {text}", flush=True)

    def fail(self, text):
        print(f"  [FAIL] {text}", flush=True)

    def confirm(self, question, default=True):
        if self.yes:
            return default
        hint = "Y/n" if default else "y/N"
        while True:
            answer = input(f"{question} [{hint}] ").strip().lower()
            if not answer:
                return default
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False

    def choose(self, question, options, default):
        """options: list of (key, label). Returns the chosen key."""
        if self.yes:
            return default
        self.say(question)
        for index, (key, label) in enumerate(options, 1):
            self.say(f"  {index}. {label}" + ("  (default)" if key == default else ""))
        while True:
            answer = input("Choose a number: ").strip()
            if not answer:
                return default
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return options[int(answer) - 1][0]


def run(command, check=True, **kwargs):
    return subprocess.run([str(part) for part in command], check=check, **kwargs)


def output(command):
    try:
        return subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def human(size):
    return f"{size / GIB:.1f} GiB"


def total_ram():
    try:
        if IS_WINDOWS:
            import ctypes

            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong)] + [
                    (name, ctypes.c_ulonglong) for name in ("avail", "totalpage", "availpage", "totalvirt", "availvirt", "ext")
                ]

            memory = Memory()
            memory.length = ctypes.sizeof(Memory)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
            return memory.total
        if sys.platform == "darwin":
            return int(output(["sysctl", "-n", "hw.memsize"]) or 0)
        with open("/proc/meminfo", encoding="utf-8") as handle:
            return int(handle.readline().split()[1]) * 1024
    except (OSError, ValueError, AttributeError):
        return 0


def gpu_info():
    """(name, vram_bytes) of the first NVIDIA GPU, ("Apple silicon", ram) on Apple silicon, or None."""
    smi = shutil.which("nvidia-smi")
    if smi:
        line = output([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).splitlines()
        if line:
            name, _, mib = line[0].rpartition(",")
            try:
                return name.strip(), int(mib) * 1024 * 1024
            except ValueError:
                pass
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "Apple silicon (unified memory)", total_ram()
    return None


def port_free(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def venv_python(folder):
    return folder / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def update_env(updates, ui):
    """Merge KEY=value pairs into .env.local, keeping everything else."""
    path = ROOT / ".env.local"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen = set()
    for index, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates and not line.lstrip().startswith("#"):
            lines[index] = f"{key}={updates[key]}"
            seen.add(key)
    lines += [f"{key}={value}" for key, value in updates.items() if key not in seen]
    if ui.dry_run:
        ui.say("  would write to .env.local: " + ", ".join(updates))
        return
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ui.ok(f"saved {', '.join(updates)} in .env.local")


# ---------------------------------------------------------------- downloads


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "private-agent-setup"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def hf_files(repo):
    """{filename: (size, sha256)} for a Hugging Face model repository."""
    info = fetch_json(f"https://huggingface.co/api/models/{repo}?blobs=true")
    return {s["rfilename"]: (s.get("size") or 0, (s.get("lfs") or {}).get("sha256")) for s in info.get("siblings", [])}


def download(url, destination, size=0, sha256=None, ui=None):
    """Resumable download with a progress line and optional SHA-256 check."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and (not size or destination.stat().st_size == size):
        ui and ui.ok(f"{destination.name} already there")
        return
    part = destination.with_name(destination.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"User-Agent": "private-agent-setup", **({"Range": f"bytes={done}-"} if done else {})})
    try:
        response = urllib.request.urlopen(request, timeout=60)
    except urllib.error.HTTPError as error:
        if error.code == 416 and done:  # already complete
            response = None
        else:
            raise
    if response is not None:
        if done and response.status != 206:
            done = 0  # the server ignored the range: start over
        with response, open(part, "ab" if done else "wb") as handle:
            total = done + int(response.headers.get("Content-Length") or 0)
            while chunk := response.read(1024 * 1024):
                handle.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {destination.name}: {done / GIB:.2f} / {total / GIB:.2f} GiB", end="", flush=True)
        print()
    if sha256:
        digest = hashlib.sha256()
        with open(part, "rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        if digest.hexdigest() != sha256:
            part.unlink()
            raise RuntimeError(f"{destination.name}: checksum mismatch, the partial file was removed. Run the setup again.")
    part.replace(destination)


# ---------------------------------------------------------------- checks


def check(ui):
    """Print the prerequisites report. Returns a dict with what was found."""
    ui.step("Checking this computer")
    found = {}
    version = sys.version_info
    (ui.ok if version >= (3, 10) else ui.fail)(
        f"Python {version.major}.{version.minor}.{version.micro}" + ("" if version >= (3, 10) else " (3.10 or later is required)")
    )
    ui.ok(f"{platform.system()} {platform.machine()}")
    ram = total_ram()
    found["ram"] = ram
    ui.ok(f"RAM: {human(ram)}") if ram else ui.warn("RAM: unknown")
    free = shutil.disk_usage(HOME).free
    found["disk"] = free
    ui.ok(f"Free disk next to the repository: {human(free)}")
    gpu = gpu_info()
    found["gpu"] = gpu
    ui.ok(f"GPU: {gpu[0]}, {human(gpu[1])}") if gpu else ui.warn(
        "No NVIDIA GPU or Apple silicon found: models will run on the CPU, slowly. Use the small profile."
    )
    for tool, why in (
        ("node", "Coding agent, remote browser, desktop and mobile apps"),
        ("npm", "installs the browser-control package"),
        ("git", "updates"),
        ("tailscale", "reaching the server from your phone"),
        ("ollama", "alternative model runtime"),
        ("opencode", "Coding agent"),
    ):
        path = shutil.which(tool)
        found[tool] = path
        (ui.ok(f"{tool}: {path}") if path else ui.warn(f"{tool} not found ({why})"))
    for port, what in ((8080, "model server"), (8090, "web bridge"), (8095, "server")):
        (ui.ok if port_free(port) else ui.warn)(f"port {port} ({what}) is {'free' if port_free(port) else 'in use'}")
    return found


def recommend(found):
    gpu, ram = found.get("gpu"), found.get("ram", 0)
    vram = gpu[1] if gpu else 0
    big = PROFILES["moe"]
    return "moe" if vram >= big["vram_gb"] * GIB * 0.9 and ram >= big["ram_gb"] * GIB * 0.9 else "small"


# ---------------------------------------------------------------- llama.cpp


def llama_asset(assets):
    """Pick the release asset for this machine. Returns (main_asset, extra_assets)."""
    names = {a["name"]: a for a in assets}
    gpu = gpu_info()
    nvidia = bool(gpu and "Apple" not in gpu[0])
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")

    def find(*needles):
        for name in names:
            if name.startswith("llama-") and all(n in name for n in needles) and name.endswith((".zip", ".tar.gz")):
                return names[name]
        return None

    if IS_WINDOWS:
        if nvidia and (main := find("win-cuda-12.4-x64")):
            extra = [a for n, a in names.items() if n.startswith("cudart-llama-bin-win-cuda-12.4-x64")]
            return main, extra
        return find("win-vulkan-x64") or find("win-cpu-arm64" if arm else "win-cpu-x64"), []
    if sys.platform == "darwin":
        return find("macos-arm64" if arm else "macos-x64"), []
    if nvidia and not arm and (main := find("ubuntu-cuda-12.8-x64")):
        extra = [a for n, a in names.items() if n.startswith("cudart-llama-") and "ubuntu-cuda-12.8-x64" in n]
        return main, extra
    return find("ubuntu-vulkan-arm64" if arm else "ubuntu-vulkan-x64") or find("ubuntu-arm64" if arm else "ubuntu-x64"), []


def install_llama(ui, tag=None):
    """Download llama.cpp into ../runtime. Returns the llama-server path (or None in a dry run)."""
    runtime = HOME / "runtime"
    existing = shutil.which("llama-server")
    if existing:
        ui.ok(f"llama-server already on the PATH: {existing}")
        if ui.confirm("Use it?", True):
            return Path(existing)
    ui.step("llama.cpp")
    # The newest release can still be uploading its binaries: take the newest one that has a build for this machine.
    main = extra = release = None
    releases = (
        [fetch_json(f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{tag}")]
        if tag
        else fetch_json("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8")
    )
    for candidate in releases:
        main, extra = llama_asset(candidate.get("assets", []))
        if main:
            release = candidate
            break
    if not main:
        ui.fail(
            "No matching llama.cpp release for this machine. Download one from https://github.com/ggml-org/llama.cpp/releases and set PA_LLAMA_SERVER in .env.local."
        )
        return None
    ui.say(f"  release {release['tag_name']}: {main['name']} ({main['size'] / 1024**2:.0f} MiB) -> {runtime}")
    if ui.dry_run or not ui.confirm("Download and unpack it?", True):
        return None
    for asset in [main, *extra]:
        archive = runtime / asset["name"]
        download(asset["browser_download_url"], archive, asset["size"], ui=ui)
        if archive.name.endswith(".zip"):
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(runtime)
        else:
            with tarfile.open(archive) as bundle:
                bundle.extractall(runtime, filter="data") if sys.version_info >= (3, 12) else bundle.extractall(runtime)
    name = "llama-server.exe" if IS_WINDOWS else "llama-server"
    server = next(runtime.rglob(name), None)
    if not server:
        ui.fail("llama-server was not found in the archive.")
        return None
    if not IS_WINDOWS:
        server.chmod(0o755)
    ui.ok(f"llama-server: {server}")
    return server


def install_model_files(profile, ui):
    """Download the GGUF files of a profile into ./model. Returns {'main': path, 'draft': path|None}."""
    spec = PROFILES[profile]
    folder = ROOT / "model"
    ui.step(f"Model: {spec['title']}")
    sizes = hf_files(spec["repo"])
    wanted = spec["files"] + ([spec["draft"]] if spec["draft"] else [])
    missing = [f for f in wanted if f not in sizes]
    if missing:
        ui.fail(f"{spec['repo']} does not list {missing}. The repository may have changed; check https://huggingface.co/{spec['repo']}.")
        return None
    total = sum(sizes[f][0] for f in wanted)
    ui.say(f"  from https://huggingface.co/{spec['repo']}: {len(wanted)} file(s), {human(total)} -> {folder}")
    if shutil.disk_usage(HOME).free < total * 1.05:
        ui.warn("There may not be enough free disk space.")
    if ui.dry_run or not ui.confirm("Download the model now?", True):
        return {"main": folder / spec["main"], "draft": folder / spec["draft"] if spec["draft"] else None}
    for name in wanted:
        size, sha = sizes[name]
        download(f"https://huggingface.co/{spec['repo']}/resolve/main/{name}", folder / name, size, sha, ui)
    return {"main": folder / spec["main"], "draft": folder / spec["draft"] if spec["draft"] else None}


# ---------------------------------------------------------------- Ollama


def install_ollama(profile, ui):
    """Check or install Ollama, then pull the model. Returns the model tag, or None."""
    ui.step("Ollama")
    tag = PROFILES[profile]["ollama"]
    if not tag:
        ui.fail("The MoE profile is not available through Ollama. Use the llama.cpp runtime for it, or choose the small profile.")
        return None
    program = shutil.which("ollama")
    if not program:
        commands = {
            "nt": ["winget", "install", "--id", "Ollama.Ollama", "-e"],
            "darwin": ["brew", "install", "ollama"],
        }
        command = commands["nt"] if IS_WINDOWS else commands["darwin"] if sys.platform == "darwin" else None
        if command and shutil.which(command[0]):
            ui.say("  Ollama is not installed. The install command is: " + " ".join(command))
            if not ui.dry_run and ui.confirm("Run it now?", True):
                run(command)
                program = shutil.which("ollama")
        elif sys.platform.startswith("linux"):
            ui.say("  Ollama is not installed. Official installer (you can read it first): curl -fsSL https://ollama.com/install.sh | sh")
            if not ui.dry_run and shutil.which("curl") and ui.confirm("Run the official installer now? (needs sudo)", False):
                run(["sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"])
                program = shutil.which("ollama")
        else:
            ui.say("  Install Ollama from https://ollama.com/download, then run this setup again.")
        if not program:
            return tag if ui.dry_run else None
    ui.ok(f"ollama: {program}")
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=3).read()
        ui.ok("Ollama is running")
    except OSError:
        ui.warn("Ollama is not running. Start it (the desktop app, or `ollama serve` in another terminal).")
        if not ui.dry_run and not ui.confirm("Continue once it is running?", True):
            return None
    have = output([program, "list"])
    if tag.split(":")[0] in have and tag in have:
        ui.ok(f"{tag} already pulled")
    elif ui.dry_run:
        ui.say(f"  would run: ollama pull {tag}")
    elif ui.confirm(f"Pull {tag} (several GB)?", True):
        run([program, "pull", tag])
    return tag


# ---------------------------------------------------------------- voice and documents


def find_python312(ui):
    """The voice and document packages are tested on Python 3.12."""
    if sys.version_info[:2] == (3, 12):
        return [sys.executable]
    for candidate in (["py", "-3.12"], ["python3.12"]):
        if shutil.which(candidate[0]) and "3.12" in output([*candidate, "--version"]):
            return candidate
    ui.warn(
        f"Python 3.12 not found; using {sys.version_info.major}.{sys.version_info.minor}. Voice and document packages may fail to install."
    )
    return [sys.executable]


def install_voice(languages, ui):
    folder = HOME / "voicevenv"
    ui.step("Voice models (speech recognition: NVIDIA Parakeet; speech synthesis: Pocket TTS; both on CPU)")
    ui.say(f"  environment: {folder}; packages: {', '.join(VOICE_PACKAGES)}; languages: {', '.join(languages)}")
    if ui.dry_run or not ui.confirm("Install the voice environment and download the models?", True):
        return None
    if not venv_python(folder).exists():
        run([*find_python312(ui), "-m", "venv", folder])
    python = venv_python(folder)
    run([python, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    run([python, "-m", "pip", "install", "--quiet", *VOICE_PACKAGES])
    names = [VOICE_LANGUAGES[code] for code in languages]
    code = (
        "import onnx_asr; onnx_asr.load_model(%r, quantization='int8'); print('speech recognition ready')\n"
        "from pocket_tts import TTSModel\n"
        "for name in %r:\n    TTSModel.load_model(language=name); print('voice ready:', name)\n"
    ) % (ASR_MODEL, names)
    run([python, "-X", "utf8", "-c", code])
    ui.ok("voice models downloaded")
    return python


def install_documents(ui):
    folder, models = HOME / "ragenv", HOME / "rag-models"
    ui.step("Document models (knowledge bases: Docling + txtai, fully local afterwards)")
    ui.say(f"  environment: {folder}; models in {models} (about 2 GB)")
    if ui.dry_run or not ui.confirm("Install the document environment and download the models?", True):
        return None
    if not venv_python(folder).exists():
        run([*find_python312(ui), "-m", "venv", folder])
    python = venv_python(folder)
    run([python, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    torch = [python, "-m", "pip", "install", "--quiet", "torch"] + (
        [] if sys.platform == "darwin" else ["--index-url", "https://download.pytorch.org/whl/cpu"]
    )
    run(torch)
    run([python, "-m", "pip", "install", "--quiet", "-r", ROOT / "requirements-rag.txt", "-r", ROOT / "requirements-web.txt"])
    models.mkdir(exist_ok=True)
    env = {**os.environ, "HF_HOME": str(models)}
    code = "from huggingface_hub import snapshot_download as d\n" + "".join(f"d({name!r})\n" for name in RAG_EMBEDDING_MODELS)
    run([python, "-c", code], env=env)
    tool = folder / ("Scripts/docling-tools.exe" if IS_WINDOWS else "bin/docling-tools")
    run([tool, "models", "download", "-o", models / "docling"], env=env)
    ui.ok("document models downloaded")
    return python


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description="Guided setup for Private Agent.")
    parser.add_argument("--check", action="store_true", help="only check prerequisites")
    parser.add_argument("--dry-run", action="store_true", help="show the plan, change nothing")
    parser.add_argument("--yes", "-y", action="store_true", help="accept the recommended answers")
    parser.add_argument("--profile", choices=sorted(PROFILES), help="model profile (default: moe, or small on weak hardware)")
    parser.add_argument("--runtime", choices=["llama", "ollama", "none"], help="model runtime (default: llama)")
    parser.add_argument("--voice", choices=["yes", "no"])
    parser.add_argument("--voice-languages", default="en", help="comma-separated: " + ",".join(VOICE_LANGUAGES))
    parser.add_argument(
        "--llama-tag", help="llama.cpp release tag to install (default: newest with a build for this machine; the maintainer runs b13132)"
    )
    parser.add_argument("--rag", choices=["yes", "no"], help="knowledge-base models")
    args = parser.parse_args()
    ui = Ui(args.yes, args.dry_run)

    if sys.version_info < (3, 10):
        ui.fail("Python 3.10 or later is required.")
        return 1
    found = check(ui)
    if args.check:
        return 0
    if args.dry_run:
        ui.say("\nDry run: nothing will be downloaded or changed.")

    # 1. Model
    suggested = recommend(found)
    profile = args.profile or ui.choose(
        "\nWhich model do you want?",
        [
            (
                "moe",
                f"{PROFILES['moe']['title']}: the default and most capable; needs about {PROFILES['moe']['vram_gb']} GB VRAM and {PROFILES['moe']['ram_gb']}+ GB RAM, {PROFILES['moe']['disk_gb']} GB of disk",
            ),
            ("small", f"{PROFILES['small']['title']}: lighter, runs on one consumer GPU; {PROFILES['small']['disk_gb']} GB of disk"),
        ],
        suggested if args.yes else "moe",
    )
    if profile != suggested:
        ui.warn(
            f"This machine looks better suited to the '{suggested}' profile."
            if profile == "moe"
            else "The 'moe' profile is the default if your hardware allows it."
        )
    runtime = args.runtime or ui.choose(
        "\nWhich runtime?",
        [
            ("llama", "llama.cpp (recommended, full control, required for the MoE profile)"),
            ("ollama", "Ollama (simplest; small profile only)"),
            ("none", "None: I will use a provider key or my own server"),
        ],
        "llama",
    )
    updates = {}
    if runtime == "llama":
        server = install_llama(ui, args.llama_tag)
        files = install_model_files(profile, ui)
        if server:
            updates["PA_LLAMA_SERVER"] = server
        if files:
            updates["PA_MODEL"] = files["main"]
            if files["draft"]:
                updates["PA_DRAFT_MODEL"] = files["draft"]
        updates["PA_PROFILE"] = profile
    elif runtime == "ollama":
        tag = install_ollama(profile, ui)
        if tag:
            updates.update({"PA_MODEL_URL": "http://127.0.0.1:11434/v1", "PA_MODEL_NAME": tag})

    # 2. Voice
    languages = [code for code in args.voice_languages.split(",") if code in VOICE_LANGUAGES] or ["en"]
    if (args.voice or ("yes" if ui.confirm("\nInstall the voice models (dictation and spoken conversation)?", True) else "no")) == "yes":
        python = install_voice(languages, ui)
        if python:
            updates["PA_VOICE_PYTHON"] = python

    # 3. Documents
    if (
        args.rag or ("yes" if ui.confirm("\nInstall the knowledge-base models (chat with your own documents)? About 2 GB.", True) else "no")
    ) == "yes":
        python = install_documents(ui)
        if python:
            updates["PA_PYTHON"] = python

    ui.step("Finishing")
    if updates:
        update_env({key: str(value) for key, value in updates.items()}, ui)
    ui.say("\nNext steps:")
    if runtime == "ollama":
        ui.say("  Make sure Ollama is running, then start the server:")
    if IS_WINDOWS:
        if runtime == "llama":
            ui.say("  powershell -ExecutionPolicy Bypass -File .\\start-server.ps1 -Background   # the model (llama.cpp)")
        ui.say("  powershell -ExecutionPolicy Bypass -File .\\start-web.ps1                  # the server")
    else:
        ui.say("  ./start.sh                                                              # model, voice and server")
    ui.say("  Then install Tailscale on this computer and your phone, and open the app: see docs/INSTALL.md.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted. Run the setup again to resume: downloads continue where they stopped.")
        sys.exit(130)
