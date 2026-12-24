#!/usr/bin/env bash
# Compila l'app desktop Private Agent e, su Linux, la installa con icona nel menu e sul desktop.
# Uso:  scripts/build-desktop.sh [linux|win|mac] [--install]
#   linux (predefinito)  -> AppImage + .deb in desktop/release/
#   win / mac            -> installer .exe / .zip (vanno lanciati sul rispettivo sistema)
#   --autostart          -> con --install: apre l'app (e quindi il server) a ogni accesso
#   --install            -> solo Linux: copia l'AppImage in ~/.local/opt, crea la voce di menu e l'icona sul desktop
set -euo pipefail

TARGET=linux
INSTALL=0
AUTOSTART=0
for arg in "$@"; do
  case "$arg" in
    linux|win|mac) TARGET="$arg" ;;
    --install) INSTALL=1 ;;
    --autostart) AUTOSTART=1 ;;
    *) echo "Argomento sconosciuto: $arg" >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Node.js 20+: se manca o e' troppo vecchio lo scarico in ~/.local/opt/node (senza sudo, senza toccare il sistema).
node_ok() { command -v node >/dev/null && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]; }
if ! node_ok; then
  [ -x "$HOME/.local/opt/node/bin/node" ] && export PATH="$HOME/.local/opt/node/bin:$PATH"
fi
if ! node_ok; then
  case "$(uname -m)" in x86_64) NARCH=x64 ;; aarch64|arm64) NARCH=arm64 ;; *) echo "Architettura non supportata: installa Node 20+ a mano." >&2; exit 1 ;; esac
  [ "$(uname -s)" = Linux ] || { echo "Installa Node.js 20 o successivo (https://nodejs.org)." >&2; exit 1; }
  echo "== Scarico Node.js 22 (LTS) in ~/.local/opt/node =="
  NVER="$(curl -fsSL https://nodejs.org/dist/index.tab | awk -F'\t' '$1 ~ /^v22\./ {print $1; exit}')"
  [ -n "$NVER" ] || { echo "Non riesco a trovare la versione di Node: installala a mano." >&2; exit 1; }
  mkdir -p "$HOME/.local/opt/node"
  curl -fsSL "https://nodejs.org/dist/$NVER/node-$NVER-linux-$NARCH.tar.xz" | tar -xJ -C "$HOME/.local/opt/node" --strip-components=1
  export PATH="$HOME/.local/opt/node/bin:$PATH"
fi
node_ok || { echo "Node.js 20+ non disponibile." >&2; exit 1; }
command -v python3 >/dev/null || { echo "Serve Python 3.10 o successivo (e' il server incluso nell'app)." >&2; exit 1; }

echo "== Interfaccia (stesso codice dell'app mobile) =="
(cd "$ROOT/ios-client" && npm ci)
(cd "$ROOT/desktop" && npm ci && npm run ui)

echo "== Pacchetto $TARGET =="
(cd "$ROOT/desktop" && npm run "dist:$TARGET")
echo "Pronto in $ROOT/desktop/release/"

if [ "$INSTALL" = 1 ] && [ "$TARGET" = linux ]; then
  # The server keeps running after the window is closed: stop it, or the old version would stay up.
  pkill -f 'PrivateAgent.AppImage' 2>/dev/null || true
  pkill -f '([Pp]rivate.[Aa]gent).*/(server|web-bridge|voice_service)\.py' 2>/dev/null || true
  pkill -f 'opencode.*serve --hostname 127.0.0.1 --port 4096' 2>/dev/null || true
  # shellcheck disable=SC2012  # newest file first; the names are our own build outputs
  APPIMAGE="$(ls -t "$ROOT"/desktop/release/*.AppImage | head -1)"
  OPT="$HOME/.local/opt/private-agent"
  mkdir -p "$OPT" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/512x512/apps"
  install -m 755 "$APPIMAGE" "$OPT/PrivateAgent.AppImage"
  install -m 644 "$ROOT/ios-client/assets/icon.png" "$HOME/.local/share/icons/hicolor/512x512/apps/private-agent.png"
  ENTRY="$HOME/.local/share/applications/private-agent.desktop"
  cat > "$ENTRY" <<DESK
[Desktop Entry]
Type=Application
Name=Private Agent
Comment=Il tuo assistente privato
Exec=env APPIMAGE_EXTRACT_AND_RUN=1 $OPT/PrivateAgent.AppImage --no-sandbox %U
Icon=private-agent
Terminal=false
Categories=Utility;
StartupWMClass=Private Agent
DESK
  chmod +x "$ENTRY"
  DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  if [ -d "$DESKTOP_DIR" ]; then
    cp "$ENTRY" "$DESKTOP_DIR/private-agent.desktop"
    chmod +x "$DESKTOP_DIR/private-agent.desktop"
    gio set "$DESKTOP_DIR/private-agent.desktop" metadata::trusted true 2>/dev/null || true
  fi
  if [ "$AUTOSTART" = 1 ]; then mkdir -p "$HOME/.config/autostart"; cp "$ENTRY" "$HOME/.config/autostart/private-agent.desktop"; fi
  update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
  echo "Installato: cerca \"Private Agent\" nel menu o usa l'icona sul desktop."
fi
