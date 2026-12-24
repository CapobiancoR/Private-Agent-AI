#!/usr/bin/env bash
# Starts llama.cpp (llama-server) on Linux or macOS, in the foreground. On Windows use start-server.ps1.
# Needs: PA_MODEL (.gguf file) and, if llama-server is not on the PATH, PA_LLAMA_SERVER. See .env.example.
set -euo pipefail
# shellcheck source=/dev/null
. "$(dirname "$0")/scripts-env.sh"
LLAMA="${PA_LLAMA_SERVER:-$(command -v llama-server || true)}"
[ -x "$LLAMA" ] || { echo "llama-server not found: install llama.cpp or set PA_LLAMA_SERVER." >&2; exit 1; }
[ -f "${PA_MODEL:-}" ] || { echo "Model not found: set PA_MODEL to the path of the .gguf file." >&2; exit 1; }
PORT="${PA_MODEL_PORT:-8080}"
PROFILE="${PA_PROFILE:-small}"   # moe = Qwen4-35B-A3B (Mixture of Experts), small = Qwen3.5-9B
if [ "$PROFILE" = "moe" ]; then
  # Qwen4-35B-A3B: experts stay in RAM, a GPU cache serves the hot ones. Needs a llama.cpp build with --moe-cache-mib.
  ARGS=(-m "$PA_MODEL" -ngl all --cpu-moe --moe-cache-mib "${PA_MOE_CACHE_MIB:-8192}" --moe-cache-cpu-share 0 --load-mode none --lazy-mode off
    --ctx-size "${PA_CONTEXT:-131072}" --flash-attn on --cache-type-k q8_0 --cache-type-v q8_0 --fit on --fit-target 1024 --no-webui --parallel 1)
  if [ -f "${PA_DRAFT_MODEL:-}" ]; then ARGS+=(--spec-type draft-mtp --spec-draft-model "$PA_DRAFT_MODEL" --spec-draft-ngl all --spec-draft-n-max 4); fi
else
  ARGS=(-m "$PA_MODEL" -ngl "${PA_GPU_LAYERS:-99}" --ctx-size "${PA_CONTEXT:-65536}" --flash-attn on --cache-type-k q8_0 --cache-type-v q8_0 --no-webui --parallel 1)
fi
# PA_LLAMA_ARGS: extra options, for example --threads 8.
# shellcheck disable=SC2086
exec "$LLAMA" "${ARGS[@]}" --host 127.0.0.1 --port "$PORT" ${PA_LLAMA_ARGS:-}
