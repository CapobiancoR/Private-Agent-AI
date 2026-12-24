# Installation

Private Agent has three parts: a **server** on a computer that stays on, a **model** (local or from a provider) and **clients** (phone, desktop app, browser). Windows is the most tested platform; macOS and Linux run the same Python server.

## 1. Server

Common to every OS:

```bash
git clone https://github.com/CapobiancoR/Private-Agent-AI.git
cd Private-Agent-AI
pip install -r requirements-web.txt      # Python 3.10 or later
cp .env.example .env.local               # optional, never committed
python server.py                         # bridge + Coding + desktop interface
```

The server keeps its state (memory, logins, documents) in folders next to the repository (`coding-state`, `memory-state`, `rag-data`). They are ignored by git.

### Windows

PowerShell scripts: `start-server.ps1` (model), `start-web.ps1` (bridge + voice + Tailscale), `start-coding.ps1`, `stop-*.ps1`. Paths are relative to the repository, or set in `.env.local` (`PA_PYTHON`, `PA_VOICE_PYTHON`, `PA_LLAMA_SERVER`).

### macOS

```bash
brew install python node tailscale
./start.sh
```

### Linux

```bash
sudo apt install python3 python3-pip nodejs npm      # or your distribution's equivalent
./start.sh
```

`start.sh` also starts `llama-server` when `PA_MODEL` is set in `.env.local`, and the voice service when `PA_VOICE_PYTHON` is set. Stop them with `./stop.sh`.

## 2. Guided setup (recommended)

```bash
python setup.py              # interactive
python setup.py --check      # only check prerequisites
python setup.py --dry-run    # show the plan, change nothing
python setup.py --yes        # accept the recommended answers
```

Options: `--profile moe|small`, `--runtime llama|ollama|none`, `--voice yes|no`, `--voice-languages en,it,es,fr,de,pt`, `--rag yes|no`, `--llama-tag <tag>`. Downloads resume if interrupted and are verified with sha256. The result is merged into `.env.local`; running the setup again skips what is already installed.

What it does, in order:

1. **Prerequisites**: Python, disk space, RAM, GPU/VRAM, and the optional tools (Node.js, OpenCode, Tailscale, a browser). It reports what is missing; it never installs those without asking.
2. **Runtime**: downloads the llama.cpp release matching your OS and GPU into `../runtime` (it scans the latest releases, because the newest one sometimes has no binaries yet), or checks for Ollama (offering to install it with winget, brew or the official script, after confirmation).
3. **Language model**:
   - **`moe` (default)**: Qwen4-35B-A3B, Q4_K_M (3 shards, about 32 GiB with the MTP draft model) from `ggml-org/Qwen4-35B-A3B-GGUF`. Recommended with about 16 GB of VRAM and 48 GB or more of RAM. Cold experts are kept in RAM (`PA_MOE_CACHE_MIB` sets the GPU expert cache).
   - **`small`**: Qwen3.5-9B, Q6_K, from `unsloth/Qwen3.5-9B-GGUF`; with `--runtime ollama` it pulls `qwen3.5:9b-q4_K_M` instead. This is what the maintainer runs locally.
   - The MoE profile is not offered through Ollama.
4. **Voice** (optional): a virtualenv in `../voicevenv` with `onnx-asr`, `pocket-tts`, `soundfile`, `num2words`, and the speech-to-text (`nemo-parakeet-tdt-0.6b-v3`, int8) and text-to-speech models for the languages you choose, pre-downloaded.
5. **Knowledge bases** (optional): a virtualenv in `../ragenv` with PyTorch (CPU), Docling, txtai and the embedding models in `../rag-models` (about 2 GB).

Honest limits: on Windows `--check` and `--dry-run` were run; the real downloads, the Linux and macOS paths and the Ollama installation have not been tested yet. If something fails, the manual steps below always work.

### Manual model setup

Pick one:

- **llama.cpp**: install it, download a GGUF, set `PA_MODEL=/path/model.gguf` in `.env.local` (and `PA_LLAMA_SERVER` if `llama-server` is not on your PATH). Choose `PA_PROFILE=moe` or `small`. `./start-model.sh` (Linux, macOS) or `start-server.ps1` (Windows) runs it on port 8080. Extra flags go in `PA_LLAMA_ARGS`.
- **Ollama or LM Studio**: start it, set `PA_MODEL_URL` (for Ollama `http://127.0.0.1:11434/v1`) and `PA_MODEL_NAME` (for example `qwen3.5:9b-q4_K_M`) in `.env.local`, or choose it in the app under **Model**.
- **A provider**: paste a key under **Model**. Keys are encrypted on the server and never sent back to the clients.

## 3. Optional features

| Feature | What you need |
|---|---|
| Knowledge bases | `python setup.py --rag yes`, or `pip install -r requirements-rag.txt` and `download-rag-models.ps1`. See [RAG.md](RAG.md) |
| Coding agent | Node.js and [OpenCode](https://opencode.ai) on the PATH; `server.py` starts it |
| Remote browser | Node.js (Playwright MCP is installed on first start) and Edge or Chrome |
| Voice | `python setup.py --voice yes`, or a Python environment with `pocket-tts`, `onnx-asr[cpu,hub]`, `soundfile`, `num2words` and `PA_VOICE_PYTHON` set. Prepared on Windows, not yet tested on Linux or macOS |
| Admin from the phone | Windows only, `install-elevate.ps1` as administrator |
| Phone access | [Tailscale](https://tailscale.com) on the server and the phone |

## 4. Clients

- **Desktop app**: `cd ios-client && npm ci && cd ../desktop && npm ci && npm run ui`, then `npm run dist:win`, `dist:mac` or `dist:linux`. See [../desktop/README.md](../desktop/README.md).
- **iOS**: `cd ios-client && cp .env.example .env.local` (your server address, bundle id and Apple team), `npm ci`, then `npx expo run:ios` on a Mac or `scripts/testflight.sh`.
- **Android** (beta): `cd ios-client && npm ci && npx expo run:android` with the Android SDK installed. Voice and push notifications are not available yet.
- **Web**: open the server address in any browser on your tailnet.

## Troubleshooting

- *The app says the server is unreachable*: is Tailscale connected on both sides, and is the server running (`python server.py`)?
- *Coding is off*: OpenCode is not installed or not on the PATH.
- *No answer from the model*: check the model under **Model** and that its server answers on the address you set.
