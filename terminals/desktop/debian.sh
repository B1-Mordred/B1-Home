#!/bin/sh
# Install in the current desktop account. No system or trust store changes.
set -eu
umask 077
cfg=${XDG_CONFIG_HOME:-"$HOME/.config"}
data=${XDG_DATA_HOME:-"$HOME/.local/share"}/jarvis-terminal
entry="$cfg/autostart/jarvis-terminal.desktop"
case ${1:-} in
  --remove)
    rm -f "$entry"
    echo "Autostart entfernt. Kopplung am B1 bei Bedarf widerrufen."
    exit ;;
  --run)
    host=$(cat "$data/address") ;;
  *) host=${1:-} ;;
esac
python3 - "$host" <<'PY'
import ipaddress,sys
ip=ipaddress.IPv4Address(sys.argv[1])
if not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
    raise SystemExit("Private IPv4-Adresse von B1 erforderlich")
PY
browser=$(command -v chromium || command -v chromium-browser || command -v google-chrome) ||
    { echo "Chromium fehlt" >&2; exit 1; }
if [ "$1" != --run ]; then
    mkdir -p "$cfg/autostart" "$data"
    install -m 700 "$0" "$data/start.sh"
    printf '%s\n' "$host" >"$data/address"
    python3 - "$data/start.sh" "$entry" <<'PY'
from pathlib import Path
import sys
path=sys.argv[1]
if any(c in path for c in '\n\r"\\$`%'):
    raise SystemExit("Ungeeigneter Autostartpfad")
Path(sys.argv[2]).write_text('[Desktop Entry]\nType=Application\nName=JARVIS Terminal\n'
                           f'Exec="{path}" --run\nTerminal=false\n')
PY
    echo "Autostart eingerichtet. Sofort starten mit $data/start.sh --run"
    exit
fi
# Wait for the LAN on a cold boot. TLS and certificate validation stay with Chromium.
until python3 -c 'import socket,sys; socket.create_connection((sys.argv[1],8843),3).close()' "$host" 2>/dev/null; do sleep 5; done
exec "$browser" --user-data-dir="$data/profile" --no-first-run --no-default-browser-check \
    --disable-background-networking --disable-sync --kiosk "https://$host:8843/"
