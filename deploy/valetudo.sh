# Sourced by b1. No flag in .env or COMPOSE_PROFILES can activate this broker.
vacuum_compose() {
  docker compose -p b1-valetudo -f valetudo.yaml "$@"
}
vacuum_dirs() {
  for path in .local/valetudo .local/valetudo/broker .local/valetudo/keys .local/valetudo/accounts; do
    test ! -L "$path"
    mkdir -p "$path"
    chmod 700 "$path"
  done
}
vacuum_down() {
  if test -f .local/valetudo.active; then
    vacuum_compose --profile '*' down
    rm -f .local/valetudo.active .local/vacuum/gateway.sock
  fi
}
vacuum_start() {
  test "$B1_WORKBENCH_ENABLED" = true && test -f .local/web.ready || {
    echo "Lokalen Arbeitsbereich zuerst installieren und aktivieren." >&2; exit 1; }
  node_address
  vacuum_dirs
  test -s .local/valetudo/keys/valetudo || { echo "Zuerst ./b1 valetudo-add KENNUNG oder Sicherung wiederherstellen." >&2; exit 1; }
  # The old process must not retain old grants when a fresh broker takes over.
  compose stop web
  touch .local/valetudo.active
  vacuum_compose up --no-build --pull never --wait --wait-timeout 60 -d vacuum || { vacuum_down; exit 1; }
  export B1_VALETUDO_ENABLED=true
  echo "Valetudo · MQTT mit TLS auf $B1_IOT_ADDRESS:8884 · CA in .local/valetudo/broker/ca.crt"
}
