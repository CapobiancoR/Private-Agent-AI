<div align="center">

# Private Agent

### A full AI workspace you run from your phone, on a server you own.

Local agents on your own on-premise machine. Your documents, your browser, your computer, your keys. Reachable from anywhere, and still private.

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Local first](https://img.shields.io/badge/local--first-no%20cloud%20required-brightgreen)](#privacy-and-security)
[![Server](https://img.shields.io/badge/server-Windows%20%C2%B7%20Linux%20%C2%B7%20macOS-blue)](#quick-start)
[![Clients](https://img.shields.io/badge/clients-iOS%20%C2%B7%20Android%20%C2%B7%20Desktop%20%C2%B7%20Web-black)](#clients)
[![llama.cpp](https://img.shields.io/badge/runtime-llama.cpp-orange)](https://github.com/ggml-org/llama.cpp)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](#contributing)

<img src="docs/images/demo.gif" alt="Private Agent: a cited answer from private documents, a command approval, the remote browser" width="330">

[Watch the demo as MP4](docs/images/demo.mp4). <sub>Recorded from the web build of the app, with a demo backend and invented data.</sub>

</div>

---

## The idea

Most AI assistants live in someone else's cloud. Private Agent is built the other way around:

> **One always-on machine at home or in the office. Everything runs there. Your phone is the remote control.**

The model, the memory, your documents, the browser, the shell, the saved logins: all of it stays on your server. You open the app from the couch, the train or another country, and you get a working environment built to be used **from your phone**. When you want a bigger or different brain, you can plug in keys and tokens from any OpenAI-compatible provider. Local agents by default, external models when *you* decide.

## Coding from your phone

A coding agent ([OpenCode](https://opencode.ai)) that works on the projects on your computer, driven entirely from the app. By default it uses the same local model as the chat.

<table>
  <tr>
    <td><img src="docs/images/coding-home.png" alt="Choosing a project folder and resuming a coding session" width="250"></td>
    <td><img src="docs/images/coding-session.png" alt="The agent edits files, runs the tests and shows a browser screenshot" width="250"></td>
    <td><img src="docs/images/coding-approval.png" alt="Approving a command from the phone" width="250"></td>
  </tr>
  <tr>
    <td align="center">Pick a project</td>
    <td align="center">Edit, test, check in the browser</td>
    <td align="center">Approve what matters</td>
  </tr>
</table>

- **Real work on real folders.** It reads, searches, edits and creates files, runs commands and tests, and you can start new projects from the phone.
- **See what it does.** Every step is in the timeline: tap one to read the diff or the command output. A live panel shows the current phase while it works.
- **Checks its own result in the browser.** It can open your app with Playwright and put the screenshot in the conversation.
- **Three approval modes.** *Manual* waits for your yes on actions, *Auto* asks only for critical ones (deleting, installing, pushing, leaving the project folder, paying or submitting on a web page), *No confirmations* also approves critical actions. Some things, such as using a saved login or touching the app's own secrets, always ask. Rules in [`modes.py`](modes.py).
- **Leave the project safely.** When it needs another folder you allow that single operation, or the whole folder for the session.
- **Keeps going without you.** The session runs on the computer: close the app and resume it later, or dictate the next instruction by voice.
- **Remembers your projects.** It keeps notes on where things live and how they are built, and delegates code exploration to a read-only sub-agent to keep its context small.

Requires Node.js and OpenCode on the server. Coding is most used on Windows; on Linux and macOS it is less tested.

## What makes it different

### 1. Custom knowledge bases, each one a specialized bot

Upload your own PDFs, Word files, spreadsheets, slides, mails, books and notes, and the assistant answers from them with numbered citations like `[K1]`.

- **Typed knowledge bases.** Pick what a KB contains and it gets the right chunking, retrieval weights and answering style: general documents, laws and contracts (quotes the exact article or clause), scientific papers, technical manuals, long books, Q&A, tables, presentations, e-mail, scans. See [`rag_profiles.py`](rag_profiles.py) and [docs/RAG.md](docs/RAG.md).
- **Every KB is also a bot.** Tap **Ask the bot** to chat with one knowledge base directly. Each bot has its own name, description and instructions that you can edit without rebuilding it.
- **Automatic in normal chat.** The model calls a `kb_search` tool by itself when your question is about your documents, and combines it with live web search when both help (for example a procedure in a product manual plus the latest firmware notes online).
- **Create it from the phone.** In the app, **Documents and bots** → **+** → pick a type, name it, add files from your phone and watch the analysis progress. Also available in the browser at `/rag`. Up to 40 MB per file.
- **Fully local, no Docker, no API keys.** [Docling](https://github.com/docling-project/docling) parses the files, [txtai](https://github.com/neuml/txtai) keeps a hybrid (embeddings + keywords) index per KB on SQLite. Everything stays on the server, so the same KBs follow you from phone to desktop.

### 2. Remote control of the computer and the browser, credentials included

The agent can work on the PC while you are away from it, and the hard part is solved: **what happens when it hits a login, a 2FA prompt or a CAPTCHA?**

- **See and drive the real browser from your phone.** This mirrors the browser only, not the whole desktop. The PC's browser (Playwright) is shown live in the app. Tap, scroll, type, drag.
- **Type credentials remotely.** When a site asks for a username, a password or a one-time code, the agent stops and asks you. You type it in the app's browser view, with proper password and numeric keyboards, and the agent carries on. No walking to the PC.
- **Hand-off for the human steps.** CAPTCHAs, verification codes and "confirm on your device" screens are detected, and the agent calls you instead of trying to defeat them.
- **Local encrypted login vault.** Say yes once, or add a login in the app's **Site logins** screen, and it is saved on the server (encrypted with DPAPI on Windows; on Linux and macOS it is a plain file readable only by its owner, not encrypted). Next time the agent fills it in itself, only on the site it belongs to and only over HTTPS, without ever seeing the password. Passwords you typed are scrubbed from anything returned to the model. Logins never live on the phone and are never part of this repository.
- **Run commands and edit code on the computer.** The Coding agent ([OpenCode](https://opencode.ai)) works in folders you choose. In *Manual*, *Auto* (asks only for critical actions) or *No confirmations* mode. Approvals pop up on your phone.
- **Admin from the phone (Windows server, iPhone app).** An optional elevation broker runs one administrator command only after you approve that exact command on your phone (Face ID, single use, two-minute expiry, logged). Installed by you, once, with `install-elevate.ps1`.

### 3. A workspace, not just a chat

| | |
|---|---|
| **Live web research** | The model decides when to search. It queries several engines, de-duplicates up to 20 candidates, reads the 5 to 6 best pages in parallel and answers with clickable citations. Every step is visible. |
| **Voice** | Dictation and a hands-free conversation mode. Speech recognition and synthesis run locally on CPU. |
| **Shared memory** | Chat, voice and Coding share one memory. Facts are learned only from what *you* write, and you can read and delete each one. |
| **Answers in the background** | Close the app mid-answer. The PC keeps working and your phone gets a push notification when it is done. |
| **Bring your own model** | Per feature (chat, voice, memory, Coding): a local model, or any OpenAI-compatible endpoint (llama.cpp, Ollama, LM Studio, a hosted API with your own key). Keys stay on the PC and are never returned to clients. |
| **Clients** | [iOS app](#clients), [Android](#clients) (beta), a [desktop app](#clients) with the same interface, and a web interface. |

### Compared with Claude Code and Codex

Claude Code (Remote Control) and Codex also let you follow and approve a task from your phone. They are excellent, and backed by frontier models that are stronger than what fits on one GPU. Private Agent makes a different trade:

| | **Private Agent** |
|---|---|
| Source | Open source (MIT), server and apps |
| Model | **On your own hardware by default**; any OpenAI-compatible provider if you choose |
| Documents, memory, saved logins | Kept on your server |
| Sign-ins during a task | Type them in the mirrored browser from the phone, or save them in the server's login vault |
| Administrator commands | Approve the exact command on the iPhone with Face ID (Windows server) |
| Knowledge bases | One specialised bot per topic, with citations |
| Voice | Speech recognition and synthesis on your machine |

With a local model, prompts and documents are not sent to an AI provider. Some things still leave your machine: web searches go to search engines, pages you browse are loaded from their sites, and push notifications go through Apple.

## Architecture

```mermaid
flowchart LR
    subgraph Phone["Phone / desktop app"]
        APP["Private Agent<br/>iOS · Electron · Web"]
    end

    subgraph SERVER["Your always-on server"]
        BRIDGE["Web bridge<br/>chat · search agent · auth"]
        KB["Knowledge bases<br/>Docling + txtai"]
        CODING["Coding API<br/>OpenCode + approvals"]
        PROXY["Browser proxy<br/>Playwright + login vault"]
        VOICE["Voice<br/>STT · TTS on CPU"]
        MEM[("Memory<br/>SQLite")]
        LLM["Local model<br/>llama.cpp · OpenAI API"]
    end

    EXT["Optional: external<br/>OpenAI-compatible provider"]

    APP -- "Tailscale (encrypted)" --> BRIDGE
    BRIDGE --> LLM
    BRIDGE --> KB
    BRIDGE --> MEM
    BRIDGE --> VOICE
    BRIDGE --> CODING
    CODING --> LLM
    CODING --> PROXY
    BRIDGE -. "if you choose" .-> EXT
```

1. **One door to the model.** [`providers.py`](providers.py) is the only module that talks to a model, in OpenAI format. Local or hosted is a setting.
2. **The server decides who gets in.** The raw model API stays on loopback; only the bridge is reachable, and only from your tailnet by default.
3. **Dangerous actions need a human.** Shell, files outside the project, config and web actions are gated by the policy in [`modes.py`](modes.py).

More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Screenshots

<table>
  <tr>
    <td><img src="docs/images/chat.png" alt="Answer with citations from a knowledge base" width="230"></td>
    <td><img src="docs/images/knowledge-bases.png" alt="List of knowledge base bots" width="230"></td>
    <td><img src="docs/images/coding-session.png" alt="A finished coding session with tests and a browser screenshot" width="230"></td>
    <td><img src="docs/images/admin-approval.png" alt="Exact administrator command before approval" width="230"></td>
  </tr>
  <tr>
    <td align="center">Ask your documents</td>
    <td align="center">One bot per topic</td>
    <td align="center">Coding</td>
    <td align="center">Run as admin</td>
  </tr>
  <tr>
    <td><img src="docs/images/remote-browser.png" alt="The server's browser mirrored on the phone" width="230"></td>
    <td><img src="docs/images/site-logins.png" alt="Saved site logins" width="230"></td>
    <td><img src="docs/images/memory.png" alt="Memory screen" width="230"></td>
    <td></td>
  </tr>
  <tr>
    <td align="center">Remote browser</td>
    <td align="center">Saved logins</td>
    <td align="center">Memory</td>
    <td></td>
  </tr>
</table>

<sub>Screens of the app's web build with demo data. Face ID appears only on a real iPhone.</sub>

## Quick start

**Just want the desktop app?** On Linux run `scripts/build-desktop.sh linux --install`, on Windows `scripts\build-desktop.ps1`. Opening the app then starts the server (and the local model when one is installed). See [desktop/README.md](desktop/README.md).

Works on **Windows, macOS and Linux**. Full step-by-step guide: [docs/INSTALL.md](docs/INSTALL.md).

### 1. Clone and run the guided setup

```bash
git clone https://github.com/CapobiancoR/Private-Agent-AI.git
cd Private-Agent-AI
pip install -r requirements-web.txt     # Python 3.10+
python setup.py                          # asks a few questions, installs everything you pick
```

`python setup.py` checks your machine, then walks you through: the **model runtime** (llama.cpp or Ollama), the **language model**, the **voice models**, the **knowledge-base models**. It downloads with resume and checksum verification and writes the result to `.env.local` (never committed). Useful flags: `--check` (only check prerequisites), `--dry-run` (show the plan, change nothing), `--yes` (accept the recommended answers), `--profile moe|small`, `--runtime llama|ollama|none`, `--voice yes|no`, `--rag yes|no`.

### 2. Pick a model

| Profile | Model | Needs | Notes |
|---|---|---|---|
| **`moe` (default)** | [Qwen4-35B-A3B](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF), Q4_K_M, with its MTP draft for speculative decoding | about 16 GB VRAM, 48 GB+ RAM, 32 GB disk | A Mixture-of-Experts model: 35B parameters, about 3B active per token. Best quality here. Only cold experts live in RAM. See [Benchmarks](#benchmarks) |
| `small` | [Qwen3.5-9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF), Q6_K | 8 GB+ VRAM or a decent CPU, 8 GB disk | Lighter and simpler. |

`setup.py` recommends `moe` only when your hardware allows it and otherwise suggests `small`; you can always override with `--profile`. **Ollama** is supported as an alternative runtime for the `small` profile (`--runtime ollama` pulls `qwen3.5:9b-q4_K_M`); the MoE profile needs llama.cpp. You can also skip local models entirely and paste a provider key in the app under **Model**.

Without the guided setup: set `PA_PROFILE=small|moe` and `PA_MODEL=/path/model.gguf` in `.env.local` ([`.env.example`](.env.example) lists every variable), or point `PA_MODEL_URL` / `PA_MODEL_NAME` at any OpenAI-compatible server.

### 3. Start

**Linux / macOS**

```bash
./start.sh            # starts the model, voice (if installed) and the server
./stop.sh
```

**Windows (PowerShell)**

```powershell
powershell -ExecutionPolicy Bypass -File .\start-server.ps1 -Background   # local model
powershell -ExecutionPolicy Bypass -File .\start-web.ps1                  # bridge, voice, Tailscale access
```

**Any OS:** `python server.py` starts the bridge, Coding and the desktop interface; pick the model in the app under **Model**.

### 4. What the setup installs

| Part | Models and tools | Where |
|---|---|---|
| Runtime | llama.cpp release for your OS and GPU (CUDA, Metal, Vulkan or CPU), or Ollama | `../runtime` |
| Language model | See the table above | `model/` |
| Voice (optional) | Speech-to-text `nemo-parakeet-tdt-0.6b-v3` (int8, via onnx-asr) and text-to-speech Pocket TTS (English, Italian, Spanish, French, German, Portuguese) | `../voicevenv` |
| Knowledge bases (optional) | Docling and txtai, embeddings `intfloat/multilingual-e5-small`, about 2 GB, then fully offline. See [docs/RAG.md](docs/RAG.md) | `../ragenv`, `../rag-models` |
| Optional extras | [Tailscale](https://tailscale.com) for phone access, Node.js and [OpenCode](https://opencode.ai) for Coding, Edge or Chrome for the remote browser | installed by you |

Everything in the "Where" column sits next to the repository and is ignored by git. Not covered by the guided setup: Tailscale, Node.js, OpenCode and the browser, which `setup.py --check` reports when missing.

### 5. Connect a client

Install Tailscale on the server and on your devices, then use the server's Tailscale address, for example `http://your-server.your-tailnet.ts.net:8090`.

- **Desktop app:** see [Clients](#clients). It starts the server for you.
- **Phone:** build the app yourself (below), enter the address on first launch.

## Clients

All clients share the same interface. Voice needs the voice service (set up on Windows), and Face ID approval needs the iPhone app.

| Client | Status | How to get it |
|---|---|---|
| **iOS** (Expo / React Native) | Daily use, distributed through TestFlight | `cd ios-client && npm ci`, then `scripts/testflight.sh <build> export` (builds on a Mac), or `npx expo run:ios` |
| **Desktop** (Electron: Windows, macOS, Linux) | Same interface as the phone, bundles the server. Linux build tried in a virtual machine only | `scripts/build-desktop.sh` or `scripts\build-desktop.ps1`. See [desktop/README.md](desktop/README.md) |
| **Android** | Experimental: no voice or push notifications, and not regularly tested | `cd ios-client && npm ci && npx expo run:android` |
| **Web** | Any browser on your tailnet | open the server address |

Your own values (server address, bundle id, Apple team) live in `ios-client/.env.local`, never in the repository. Copy `ios-client/.env.example`.

## Configuration

| What | Where |
|---|---|
| Model, local or external, per feature | App → **Model** |
| Memory | App → **Memory** |
| Saved logins | App → **Site logins** |
| Knowledge bases | App → **Documents and bots**, or `/rag` in the browser |
| Coding folders | `coding-state/folders.txt` |
| Approval mode | App: Manual, Auto, No confirmations |
| Remote access (Tailscale default, Cloudflare optional) | App → **Access**, or `open-settings.ps1` on the server |
| Model path, Python, llama.cpp | `.env.local` (see `.env.example`); GPU offload flags in [`start-server.ps1`](start-server.ps1) or `PA_LLAMA_ARGS` |

## Benchmarks

Reference machine: RTX 4090 Laptop (16 GiB), 64 GiB RAM. One request, 291-token prompt, 512 generated tokens, one warm-up, median of three runs. Cold experts stay in RAM and are streamed to the GPU on demand; no expert is computed on the CPU.

| Configuration | Decode (tok/s) | Expert cache hit |
|---|---:|---:|
| Q4_K_M, 4 GiB cache | 69.5 | 89.9% |
| Q4_K_M, 6 GiB cache | 82.0 | 95.0% |
| Q4_K_M, 8 GiB cache | 86.4 | 97.3% |
| Q4_K_M + MTP, 8 GiB cache | 90.7 | 96.1% |
| **Q4_K_M + MTP, 10 GiB cache** | **94.4** | **97.9%** |

Prefill is about 500 tok/s. Raw data in [`benchmark-summary.json`](benchmark-summary.json); reproduce with [`bench_qwen4.py`](bench_qwen4.py) and [`bench/`](bench/).

## Privacy and security

Private Agent can run commands and drive a browser on your computer. It is built defensively, and you should know the trade-offs.

**Stays local:** inference, memory, documents, saved logins and chat state. The raw model API listens on `127.0.0.1` only. No telemetry.

**Access control**
- Tailscale by default: encrypted, no open ports.
- Optional Cloudflare tunnel (off unless enabled): sign-in with one Google account, per-device approval on the server, revocable device tokens, rate limiting, access log, separate Coding key.
- Approval policy for commands, files outside the project, config files and web actions.
- Login vault (encrypted at rest on Windows, owner-only file on Linux and macOS), filled only on the matching HTTPS site, scrubbed from model-visible output.
- Provider keys stay on the server (DPAPI on Windows, owner-only file elsewhere) and are never returned to clients.

**Known limits**
- An approved shell command runs as your user and could read saved logins.
- With the Cloudflare option, Cloudflare sees traffic in clear text, and a stolen Google account plus an approved device means control of the computer. Tailscale is the tighter option.
- A server bug is reachable by whoever can reach the server. Keep it on the tailnet and updated.

Report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## Project layout

```
web-bridge.py, server.py     chat, search agent, auth, streaming
rag.py, rag_profiles.py      knowledge bases (Docling + txtai) and per-type agents
web_proxy.py, vault.py       browser control, remote login entry, login vault
elevate_service.py, padmin.py  admin-from-phone broker (Windows)
start.sh, start-model.sh     Linux / macOS launchers (Windows: start-*.ps1)
coding_api.py, modes.py      Coding agent and approval policy
providers.py                 the single model gateway
voice_service.py             speech to text and text to speech (CPU)
memory_store.py              shared memory (SQLite)
chat_jobs.py, push.py        background answers and APNs push
ios-client/                  iOS and web client (Expo, React Native)
desktop/                     desktop app (Electron) bundling the server
bench/, bench_qwen4.py       benchmarks and load tests
tests/                       unit tests
```

## Roadmap

- [ ] Full i18n (the UI is English today; the voice pipeline already speaks six languages)
- [ ] English docs and scripts
- [ ] Voice service and admin-from-phone on Linux and macOS (the server, chat, KBs, Coding and browser already run there; the server scripts are less battle-tested than on Windows)
- [ ] Google sign-in in the app for the Cloudflare route
- [ ] Android: voice, push notifications and a store release
- [ ] Mirroring of the whole desktop, not only the browser
- [ ] Encrypted login vault on Linux and macOS
- [ ] Vision input
- [ ] Plugin API for custom tools

## Contributing

Welcome: translations, Linux and macOS support, tests, docs. Fork, branch from `main`, run `python -m unittest discover tests` and `npm run typecheck` in `ios-client/`, open a PR. Details in [CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgements

[llama.cpp](https://github.com/ggml-org/llama.cpp) · [Qwen](https://github.com/QwenLM) · [Docling](https://github.com/docling-project/docling) · [txtai](https://github.com/neuml/txtai) · [OpenCode](https://opencode.ai) · [Playwright](https://playwright.dev) · [Tailscale](https://tailscale.com) · [DDGS](https://github.com/deedy5/ddgs) · [Expo](https://expo.dev)

## License

[MIT](LICENSE). Model weights keep their own licenses.
