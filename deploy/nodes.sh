# Sourced only by b1 with a validated local Docker endpoint.
node_compose() {
  docker compose -p b1-nodes -f devices.yaml "$@"
}
node_address() {
  B1_IOT_ADDRESS=$(read_value B1_IOT_ADDRESS)
  printf '%s\n' "$B1_IOT_ADDRESS" | awk -F. '
    NF != 4 { exit 1 }
    {for(i=1;i<=4;i++) if($i !~ /^[0-9]+$/ || $i>255 || (length($i)>1 && substr($i,1,1)=="0")) exit 1}
    $1==10 || ($1==192 && $2==168) || ($1==172 && $2>=16 && $2<=31) {ok=1}
    END {if(!ok) exit 1}' || { echo "Private IPv4-Adresse von B1 in .env als B1_IOT_ADDRESS setzen." >&2; exit 1; }
  export B1_IOT_ADDRESS
}
node_dirs() {
  for path in .local/device-keys .local/nodes .local/nodes/broker .local/nodes/registry .local/nodes/releases .local/nodes/signer .local/nodes/transfer .local/nodes/trust .local/nodes/wireless; do
    test ! -L "$path"
    mkdir -p "$path"
    chmod 700 "$path"
  done
}
node_key_check() {
  if test -f .local/nodes/wireless/wifi.json || test -f .local/nodes/broker/ca.crt || test -f .local/nodes/signer/device.ed25519; then
    for name in registry wifi archive signer; do
      test -s ".local/device-keys/$name" || { echo "Geräteschlüssel aus separater Sicherung wiederherstellen." >&2; exit 1; }
    done
  fi
}
node_detach() {
  node_compose --profile program rm -sf usb
  rm -f .local/usb65/usb.sock
}
node_down() {
  if test -f .local/nodes.active; then
    node_compose --profile '*' down
    rm -f .local/nodes.active .local/iot/bus.sock .local/forge65/build.sock .local/usb65/usb.sock
  fi
}
node_start() {
  test "$B1_WORKBENCH_ENABLED" = true && test -f .local/web.ready || {
    echo "Lokalen Arbeitsbereich zuerst installieren und aktivieren." >&2; exit 1; }
  node_address
  node_dirs
  for path in .local/device-keys/registry .local/device-keys/wifi .local/device-keys/archive .local/device-keys/signer .local/nodes/wireless/wifi.json; do
    test -s "$path" && test -f "$path" && test ! -L "$path" || { echo "WLAN-Profil und Schlüssel prüfen. Ersteinrichtung mit ./b1 nodes-wifi." >&2; exit 1; }
  done
  node_down
  touch .local/nodes.active
  node_compose up --no-build --pull never --wait --wait-timeout 90 -d bus build || { node_down; exit 1; }
  export B1_NODES_ENABLED=true
}
node_attach() {
  test -f .local/nodes.active || { echo "Zuerst ./b1 offline-devices ausführen." >&2; exit 1; }
  node_address
  test -n "$1" || { echo "Genau einen seriellen USB-Anschluss angeben." >&2; exit 1; }
  B1_ESP_PORT=$(readlink -f -- "$1")
  echo "$B1_ESP_PORT" | grep -Eq '^/dev/tty(USB|ACM)[0-9]+$' && test -c "$B1_ESP_PORT" || {
    echo "Nur ttyUSB oder ttyACM ist zulässig." >&2; exit 1; }
  B1_ESP_GID=$(stat -c '%g' "$B1_ESP_PORT")
  export B1_ESP_PORT B1_ESP_GID
  node_compose --profile program up --no-build --pull never --force-recreate -d usb
  echo "Ein USB-Anschluss aktiv. Nach Abschluss ./b1 nodes-detach ausführen."
}

node_scan() {
  count=0
  for port in /dev/ttyUSB* /dev/ttyACM*; do
    test -c "$port" || continue
    base=${port##*/}
    sys=$(readlink -f "/sys/class/tty/$base/device" || true)
    while test -n "$sys" && test "$sys" != "/" && ! test -r "$sys/idVendor"; do
      sys=$(dirname "$sys")
    done
    vidpid=unbekannt
    if test -r "$sys/idVendor" && test -r "$sys/idProduct"; then
      vidpid="$(cat "$sys/idVendor"):$(cat "$sys/idProduct")"
    fi
    printf '%s · USB %s\n' "$port" "$vidpid"
    count=$((count+1))
  done
  printf '%s serielle USB-Anschlüsse gefunden. Kein Gerät wurde geöffnet.\n' "$count"
}

terminal_compose() {
  docker compose -p b1-terminals -f terminals.yaml "$@"
}
terminal_down() {
  if test -f .local/terminals.active; then
    terminal_compose down
    rm -f .local/terminals.active .local/stations70/view.sock
  fi
}
terminal_start() {
  test "$B1_WORKBENCH_ENABLED" = true && test -f .local/web.ready &&
    test "${B1_WORLD_ENABLED:-$(read_value B1_WORLD_ENABLED)}" != false || {
      echo "Zuerst den lokalen Arbeitsplatz aktivieren." >&2; exit 1; }
  node_address
  test ! -L .local/terminal-tls
  mkdir -p .local/terminal-tls
  chmod 700 .local/terminal-tls
  # Always close the old owner sessions before binding a fresh display socket.
  compose stop web
  touch .local/terminals.active
  terminal_compose up --no-build --pull never --wait --wait-timeout 90 -d gateway || { terminal_down; exit 1; }
  export B1_TERMINALS_ENABLED=true B1_TERMINAL_ADDRESS="$B1_IOT_ADDRESS"
  if test -f .local/terminal-tls/ca.crt; then
    B1_TERMINAL_CA=$(sha256sum .local/terminal-tls/ca.crt | cut -d ' ' -f1)
    export B1_TERMINAL_CA
  fi
  echo "Terminal unter https://$B1_IOT_ADDRESS:8843 · CA in .local/terminal-tls/ca.crt"
}
