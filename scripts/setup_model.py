#!/usr/bin/env python3
"""Scarica llama.cpp (llama-server) e, se indicato, un modello .gguf in ~/.private-agent.

python3 scripts/setup_model.py                      solo llama-server
python3 scripts/setup_model.py --url <link .gguf>   anche il modello
python3 scripts/setup_model.py --file /percorso/modello.gguf   usa un modello che hai gia'
"""

import argparse
import json
import os
import platform
import shutil
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HOME = Path(os.environ.get("PRIVATE_AGENT_HOME") or Path.home() / ".private-agent")


def fetch(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": "private-agent-setup"})
    with urllib.request.urlopen(request) as response, open(target, "wb") as out:
        shutil.copyfileobj(response, out)


def install_llama():
    system = "ubuntu" if platform.system() == "Linux" else "macos"
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), "x64")
    request = urllib.request.Request(
        "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest", headers={"User-Agent": "private-agent-setup"}
    )
    release = json.load(urllib.request.urlopen(request))
    wanted = [a for a in release["assets"] if f"bin-{system}-{arch}" in a["name"] and "cuda" not in a["name"] and "rocm" not in a["name"]]
    wanted.sort(key=lambda a: ("vulkan" in a["name"], a["name"]))  # prima la versione CPU, che funziona ovunque
    if not wanted:
        raise SystemExit("Non trovo un pacchetto llama.cpp per questo sistema: installalo a mano e metti llama-server nel PATH.")
    asset = wanted[0]
    target = HOME / "llama"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    archive = target / asset["name"]
    print("Scarico", asset["name"], flush=True)
    fetch(asset["browser_download_url"], archive)
    if archive.suffix == ".zip":
        zipfile.ZipFile(archive).extractall(target)
    else:
        tarfile.open(archive).extractall(target, filter="data")
    archive.unlink()
    for binary in target.rglob("llama-server"):
        binary.chmod(0o755)
        return binary
    raise SystemExit("llama-server non e' nel pacchetto scaricato.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url")
    parser.add_argument("--file")
    args = parser.parse_args()
    (HOME / "models").mkdir(parents=True, exist_ok=True)
    binary = shutil.which("llama-server") or install_llama()
    print("llama-server:", binary)
    config = {"server": str(binary)}
    if args.url:
        name = args.url.split("?")[0].rstrip("/").split("/")[-1]
        if not name.endswith(".gguf"):
            raise SystemExit("Il link deve puntare a un file .gguf.")
        target = HOME / "models" / name
        print("Scarico", name, flush=True)
        fetch(args.url, target)
        config["model"] = str(target)
    elif args.file:
        config["model"] = str(Path(args.file).expanduser().resolve())
    (HOME / "model.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    print("Fatto. Riavvia Private Agent per usare il modello.")


if __name__ == "__main__":
    main()
