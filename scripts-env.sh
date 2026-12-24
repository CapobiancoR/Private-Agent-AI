# shellcheck shell=bash
# Loads `.env.local` (untracked) without running it as code. Every script includes it with: . "$(dirname "$0")/scripts-env.sh"
PA_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$PA_ROOT/.env.local" ]; then
  while IFS='=' read -r key value; do
    key="${key//[$'\r ']/}"
    case "$key" in ''|\#*) continue ;; esac
    value="${value%$'\r'}"; value="${value#\"}"; value="${value%\"}"; value="${value#\'}"; value="${value%\'}"
    [ -z "${!key:-}" ] && export "$key=$value"
  done < "$PA_ROOT/.env.local"
fi
