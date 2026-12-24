"""Avvia il modello locale (llama.cpp) su Windows, Linux e Mac, come start-server.ps1.

Cerca llama-server nel PATH o in ~/.private-agent/llama/ e un file .gguf in ~/.private-agent/models/
(o nella cartella model/ del progetto). Se manca qualcosa non fa nulla: il modello si puo' sempre
scegliere dall'app (Ollama, LM Studio o un fornitore esterno). Configurazione facoltativa in
~/.private-agent/model.json: {"server": "...", "model": "...", "port": 8080, "context": 32768, "args": []}
"""

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

HOME = Path(os.environ.get("PRIVATE_AGENT_HOME") or Path.home() / ".private-agent")
PORT = 8080
WIN_SERVER = r"D:\LLM-on-premise\runtime\llama-server.exe"
WIN_MODEL = r"D:\models\Qwen3.5-9B-GGUF\Qwen3.5-9B-Q6_K.gguf"


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def find():
    config = {}
    try:
        config = json.loads((HOME / "model.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    binary = config.get("server") or shutil.which("llama-server")
    if not binary:
        candidates = sorted((HOME / "llama").rglob(exe)) if (HOME / "llama").exists() else []
        binary = str(candidates[0]) if candidates else None
    if not binary and os.name == "nt" and Path(WIN_SERVER).exists():
        binary = WIN_SERVER  # l'installazione di questo PC (start-server.ps1)
    model = config.get("model")
    if not model and os.name == "nt" and Path(WIN_MODEL).exists():
        model = WIN_MODEL
        config = {"context": 262144, "args": ["--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0"], **config}
    if not model:
        folders = [HOME / "models", Path(__file__).resolve().parent / "model"]
        files = sorted(f for folder in folders if folder.exists() for f in folder.glob("*.gguf") if "mtp" not in f.name.lower())
        model = str(files[0]) if files else None
    return binary, model, config


def start(log_dir):
    """Ritorna il processo avviato, o None se non c'e' nulla da avviare."""
    binary, model, config = find()
    port = int(config.get("port", PORT))
    if listening(port) or not binary or not model or not Path(model).exists():
        return None
    args = [
        binary,
        "-m",
        model,
        "--ctx-size",
        str(config.get("context", 32768)),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-webui",
        "--parallel",
        "1",
        "-ngl",
        str(config.get("gpu_layers", 99)),
        *config.get("args", []),
    ]
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    out = open(Path(log_dir) / "llama-server.log", "ab")
    process = subprocess.Popen(
        args, stdout=out, stderr=out, **({"creationflags": 0x08000200 | 0x08000000} if os.name == "nt" else {"start_new_session": True})
    )  # Windows: nessuna finestra, resta vivo
    for _ in range(60):  # il caricamento puo' durare, ma l'app non deve aspettarlo oltre
        if process.poll() is not None or listening(port):
            break
        time.sleep(1)
    return process
