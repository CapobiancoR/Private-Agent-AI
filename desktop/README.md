# Desktop app (Windows, Linux, macOS)

The same interface as the iPhone app, with the server included. Open it and everything starts: the server,
chat, Coding (if OpenCode is installed) and, when `llama-server` and a `.gguf` model are present, the local model.
The server keeps running after you close the window, so the phone can still reach it.

## Requirements
- Python 3.10 or later.
- A model: a local OpenAI-compatible server (llama.cpp, Ollama, LM Studio) or an API key from a provider of your choice.
- Optional: Tailscale (for the phone), OpenCode and Node (for Coding), Edge or Chrome (for the browser).

## Linux
    scripts/build-desktop.sh linux --install              # build and install the AppImage with a menu entry
    scripts/build-desktop.sh linux --install --autostart  # also start it at every login

The computer is kept awake while the app is open. To turn that off, put `{"keepAwake": false}` in
`~/.private-agent/desktop.json`.

## Installed by itself
On first launch (in the background, needs internet) the server installs: Node 22 if missing, OpenCode, the
browser control (plus Chromium if there is no Chrome) and the local voice with its models (a few GB).

## Windows
    powershell -ExecutionPolicy Bypass -File scripts\build-desktop.ps1

## macOS
    scripts/build-desktop.sh mac

## Headless server (Ubuntu/Debian)
    scripts/install-server-linux.sh [--system] [--model-url LINK.gguf]

Creates a systemd service that starts at boot, restarts on failure and prevents sleep.
Commands: `private-agent status | logs | restart | stop | url | model --url LINK.gguf`.

## Known limits
- Builds are not signed: Windows and macOS ask for confirmation the first time you open them.
