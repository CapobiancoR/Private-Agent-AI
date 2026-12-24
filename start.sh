#!/usr/bin/env bash
# Starts Private Agent on Linux or macOS: model (if PA_MODEL is set), voice (if PA_VOICE_PYTHON is set) and server.
# Arresto: ./stop.sh
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=/dev/null
. ./scripts-env.sh
PY="${PA_PYTHON:-python3}"
STATE=".run"; mkdir -p "$STATE"

start_bg() { # name, command...
  local name="$1"; shift
  if [ -f "$STATE/$name.pid" ] && kill -0 "$(cat "$STATE/$name.pid")" 2>/dev/null; then echo "$name already running."; return; fi
  nohup "$@" >"$STATE/$name.log" 2>&1 &
  echo $! >"$STATE/$name.pid"
  echo "$name avviato (PID $!), log in $STATE/$name.log"
}

if [ -n "${PA_MODEL:-}" ]; then start_bg model ./start-model.sh; else echo "PA_MODEL is not set: using the model chosen in the app (Ollama, LM Studio or an external provider)."; fi
if [ -n "${PA_VOICE_PYTHON:-}" ]; then start_bg voice "$PA_VOICE_PYTHON" -X utf8 voice_service.py; fi
exec "$PY" server.py
