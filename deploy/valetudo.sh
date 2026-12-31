# Sourced by b1. No flag in .env or COMPOSE_PROFILES can activate this broker.
vacuum_compose() {
  vacuum_restart=no
  if test -f .local/valetudo.autostart && test ! -L .local/valetudo.autostart; then
    vacuum_restart=unless-stopped
  fi
  B1_VALETUDO_RESTART="$vacuum_restart" docker compose -p b1-valetudo -f valetudo.yaml "$@"
}
vacuum_dirs() {
  for path in .local/valetudo .local/valetudo/broker .local/valetudo/keys .local/valetudo/accounts .local/valetudo/setup; do
    test ! -L "$path"
    mkdir -p "$path"
    chmod 700 "$path"
  done
  if ! test -s .local/valetudo/keys/valetudo; then
    existing=$(find .local/valetudo/broker .local/valetudo/keys .local/valetudo/accounts -mindepth 1 -print -quit) || exit 1
    test ! -f .local/valetudo.active && test -z "$existing" || {
      echo "Valetudo-Schlüssel fehlt. Getrennte Sicherung wiederherstellen." >&2; exit 1; }
  fi
}
vacuum_down() {
  if test -f .local/valetudo.active; then
    vacuum_compose --profile '*' down
    rm -f .local/valetudo.active .local/vacuum/gateway.sock .local/valetudo/setup/registry.sock
  fi
}
vacuum_start() {
  test "$B1_WORKBENCH_ENABLED" = true && test -f .local/web.ready || {
    echo "Lokalen Arbeitsbereich zuerst installieren und aktivieren." >&2; exit 1; }
  node_address
  vacuum_dirs
  # vacuum_dirs rejects occupied storage without a key. An interrupted,
  # empty first setup can be retried after preparing the missing image.
  if ! test -e .local/valetudo/keys/valetudo; then
    vacuum_compose --profile setup run --rm --no-deps --pull never provision app.valetudo.registry initialize
  fi
  test -s .local/valetudo/keys/valetudo || { echo "Valetudo-Schlüssel fehlt. Sicherung prüfen." >&2; exit 1; }
  # The old process must not retain old grants when a fresh broker takes over.
  compose stop web
  touch .local/valetudo.active
  vacuum_compose up --no-build --pull never --wait --wait-timeout 60 -d vacuum || { vacuum_down; exit 1; }
  export B1_VALETUDO_ENABLED=true
  echo "Valetudo · MQTT mit TLS auf $B1_IOT_ADDRESS:8884 · CA in .local/valetudo/broker/ca.crt"
}
