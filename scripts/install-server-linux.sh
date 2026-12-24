#!/usr/bin/env bash
# Installa Private Agent come servizio senza interfaccia grafica (server Linux, Ubuntu/Debian e simili).
# Uso:  scripts/install-server-linux.sh [--system] [--model-url LINK.gguf]
#   predefinito  servizio utente (systemd --user) con linger: parte all'avvio anche senza login
#   --system     servizio di sistema in /etc/systemd/system (serve sudo), utente 'privateagent'
# Dopo: comando `private-agent` (status | logs | restart | stop | url | model).
# Il servizio impedisce sospensione e idle del computer finche' e' acceso.
set -euo pipefail
MODE=user; MODEL_URL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --system) MODE=system ;;
    --model-url) MODEL_URL="${2:?manca il link}"; shift ;;
    *) echo "Argomento sconosciuto: $1" >&2; exit 2 ;;
  esac
  shift
done
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v python3 >/dev/null || { echo "Serve Python 3.10+: sudo apt install python3 python3-pip python3-venv" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3,10))' || { echo "Serve Python 3.10 o successivo." >&2; exit 1; }
command -v systemctl >/dev/null || { echo "Serve systemd. Senza, avvia a mano: python3 $SRC/server.py" >&2; exit 1; }

if [ "$MODE" = system ]; then
  SUDO=sudo; DEST=/opt/private-agent; RUNUSER=privateagent
  id "$RUNUSER" >/dev/null 2>&1 || sudo useradd --system --create-home --home-dir /var/lib/private-agent "$RUNUSER"
else
  SUDO=""; DEST="$HOME/.local/share/private-agent"; RUNUSER="$USER"
fi
# Il server scrive in ../coding-state: la cartella del codice sta dentro $DEST/app.
$SUDO mkdir -p "$DEST/app"
$SUDO rsync -a --delete --exclude node_modules --exclude desktop/release --exclude desktop/ui --exclude .git --exclude web-deps "$SRC/" "$DEST/app/" 2>/dev/null \
  || { $SUDO cp -a "$SRC/." "$DEST/app/"; }
$SUDO chown -R "$RUNUSER" "$DEST"
if [ -d "$SRC/desktop/ui" ]; then $SUDO mkdir -p "$DEST/app/desktop" && $SUDO cp -a "$SRC/desktop/ui" "$DEST/app/desktop/" && $SUDO chown -R "$RUNUSER" "$DEST"; fi

PYTHON="$(command -v python3)"
UNIT="[Unit]
Description=Private Agent (server senza interfaccia)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$DEST/app
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/systemd-inhibit --what=sleep:idle --who=PrivateAgent --why=\"Server sempre attivo\" --mode=block $PYTHON $DEST/app/server.py
Restart=always
RestartSec=5

[Install]
WantedBy=%WANTED%"

if [ "$MODE" = system ]; then
  printf '%s\n' "${UNIT//%WANTED%/multi-user.target}" | sed "/^WorkingDirectory/a User=$RUNUSER" | sudo tee /etc/systemd/system/private-agent.service >/dev/null
  CTL="sudo systemctl"; JCTL="sudo journalctl"
else
  mkdir -p "$HOME/.config/systemd/user"
  printf '%s\n' "${UNIT//%WANTED%/default.target}" > "$HOME/.config/systemd/user/private-agent.service"
  CTL="systemctl --user"; JCTL="journalctl --user"
  sudo loginctl enable-linger "$USER" 2>/dev/null || loginctl enable-linger "$USER" || echo "Nota: senza 'loginctl enable-linger $USER' il servizio parte solo dopo il login."
fi

# Comando di gestione
CLI="$DEST/private-agent"
$SUDO tee "$CLI" >/dev/null <<CLIEOF
#!/usr/bin/env bash
CTL="$CTL"; JCTL="$JCTL"; DEST="$DEST"
case "\${1:-status}" in
  status)  \$CTL status private-agent --no-pager; curl -s -o /dev/null -w "porta 8095: HTTP %{http_code}\n" http://127.0.0.1:8095/health || true ;;
  logs)    \$JCTL -u private-agent -f ;;
  start|stop|restart) \$CTL "\$1" private-agent ;;
  url)     python3 - <<'PY'
import subprocess, shutil
ip = None
if shutil.which("tailscale"):
    ip = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True).stdout.split()[:1]
print("http://%s:8090" % (ip[0] if ip else "127.0.0.1"))
PY
  ;;
  model)   shift; python3 "\$DEST/app/scripts/setup_model.py" "\$@" && \$CTL restart private-agent ;;
  *) echo "Uso: private-agent [status|logs|start|stop|restart|url|model --url LINK.gguf]" ;;
esac
CLIEOF
$SUDO chmod 755 "$CLI"
if [ "$MODE" = system ]; then BIN=/usr/local/bin; else BIN="$HOME/.local/bin"; mkdir -p "$BIN"; fi
$SUDO ln -sf "$CLI" "$BIN/private-agent"

if [ -n "$MODEL_URL" ]; then
  if [ "$MODE" = system ]; then
    sudo -u "$RUNUSER" env PRIVATE_AGENT_HOME=/var/lib/private-agent/.private-agent python3 "$DEST/app/scripts/setup_model.py" --url "$MODEL_URL"
  else
    python3 "$DEST/app/scripts/setup_model.py" --url "$MODEL_URL"
  fi
fi
if [ "$MODE" = system ]; then $CTL daemon-reload; else systemctl --user daemon-reload; fi
$CTL enable --now private-agent
echo "Fatto. Comando: private-agent status | logs | restart | url | model --url LINK.gguf"
echo "Primo avvio: installa le dipendenze Python, puo' richiedere qualche minuto (private-agent logs)."
