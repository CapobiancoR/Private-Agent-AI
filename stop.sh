#!/usr/bin/env bash
# Stops the model and voice started by start.sh. The server stops with Ctrl+C in the terminal where it runs.
cd "$(dirname "$0")" || exit
for name in model voice; do
  if [ -f ".run/$name.pid" ]; then kill "$(cat ".run/$name.pid")" 2>/dev/null && echo "$name fermato." || true; rm -f ".run/$name.pid"; fi
done
