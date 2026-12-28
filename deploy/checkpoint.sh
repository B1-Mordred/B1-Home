#!/bin/sh
# Called before the normal installer can create or rotate anything.
set -eu
umask 077
fail() { echo "$1" >&2; exit 1; }
action=$1
value=${2:-}
case "$action" in
  backup-recover)
    test "$#" -eq 2 || fail "Numerische Sicherungs-ID erforderlich."
    case "$value" in ''|*[!0-9]*) fail "Numerische Sicherungs-ID erforderlich." ;; esac ;;
  update-list) test "$#" -eq 1 || fail "Keine weiteren Argumente." ;;
  update-backup)
    test "$#" -eq 2 && printf '%s\n' "$value" | grep -Eq '^[0-9a-f]{40}$' &&
      test "${#value}" -eq 40 || fail "Geprüfte Ziel-ID mit 40 Hex-Zeichen erforderlich." ;;
  update-check|update-compare|update-config|update-recover)
    test "$#" -eq 2 && printf '%s\n' "$value" | grep -Eq '^u[0-9]{19}$' &&
      test "${#value}" -eq 20 || fail "Updatesicherungs-ID erforderlich." ;;
  *) fail "Unbekannter Sicherungsbefehl." ;;
esac
here=$(pwd -P)
case "$here" in *','*|*'"'*) fail "Ungeeigneter Installationspfad." ;; esac
script=$(dirname "$0")/checkpoint.py
if test "$action" = backup-recover; then script=$(dirname "$0")/backup.py; fi
test -f "$script" && test ! -L "$script" || fail "Sicherungsprogramm fehlt."
docker_local() { docker --host unix:///var/run/docker.sock "$@"; }
image=$(docker_local image inspect --format '{{.Id}}' b1-home-web:3)
printf '%s\n' "$image" | grep -Eq '^sha256:[0-9a-f]{64}$' || fail "Lokales Web-Image fehlt."
dir() { test -d "$1" && test ! -L "$1" || fail "Sicheres Verzeichnis fehlt."; }
file() { test -f "$1" && test ! -L "$1" || fail "Sichere Datei fehlt."; }
source_metadata() {
  for path in .env .local .local/vault .local/vault/master .local/keys .local/state \
              .local/workspace .local/cameras.json .local/camera-targets.json .local/connections.json; do
    case "$action/$path" in update-config/.local/state|update-config/.local/workspace) continue ;; esac
    if test -e "$path" || test -L "$path"; then
      test ! -L "$path" || fail "Quelle ist ein Link."
      stat -c '%d %i %f %u %h %s %y %z' "$path" || exit 1
    else
      echo absent
    fi
  done
}
stopped() {
  active=$(docker_local ps -a --filter label=com.docker.compose.project=b1-home --format '{{.State}}')
  case "$(printf '%s\n' "$active" | sed '/^exited$/d; /^created$/d')" in
    '') ;; *) fail "Vor der Sicherung Schreibzugriffe und B1-Dienste geordnet beenden." ;;
  esac
}
dir .local
dir .local/backups
store=$here/.local/backups/updates
mount=/store
if test "$action" = backup-recover; then store=$here/.local/backups; mount=/local/backups; fi
if test "$action" = update-backup; then
  stopped
  base=$(git --no-optional-locks rev-parse --verify HEAD)
  test -d "$store" || mkdir -m 700 "$store"
fi
if test "$action" = update-list; then
  # Keep the sibling transition folders outside the container.
  guard=$(dirname "$0")/update_guard.py
  file "$guard"
  if command -v python3 >/dev/null 2>&1; then
    python3 -IBS "$guard" inventory
  else
    echo "Image-Übersicht und Platzvorschau nicht verfügbar. Python 3 auf dem Host fehlt." >&2
  fi
  if test ! -e "$store" && test ! -L "$store"; then
    echo "Noch kein Ordner für verschlüsselte Updatesicherungen."
    exit 0
  fi
fi
dir "$store"
set -- run --rm -i --pull=never --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --pids-limit 32 --log-driver none \
  --memory=768m --memory-swap=768m --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$store,dst=$mount" --entrypoint python
if test "$action" != update-list; then
  dir .local/vault
  file .local/vault/master
  set -- "$@" --mount "type=bind,src=$here/.local/vault/master,dst=/run/b1/master,readonly"
fi
case "$action" in
  update-backup|update-compare|update-config)
    before=$(source_metadata)
    file .env
    set -- "$@" --mount "type=bind,src=$here/.env,dst=/input/settings,readonly"
    inputs=keys
    if test "$action" != update-config; then inputs="keys state workspace"; fi
    for path in $inputs; do
      dir ".local/$path"
      set -- "$@" --mount "type=bind,src=$here/.local/$path,dst=/input/$path,readonly"
    done
    for path in cameras.json camera-targets.json connections.json; do
      if test -e ".local/$path" || test -L ".local/$path"; then
        file ".local/$path"
        set -- "$@" --mount "type=bind,src=$here/.local/$path,dst=/input/$path,readonly"
      fi
    done
    if test "$action" != update-config; then stopped; fi ;;
esac
set -- "$@" "$image" -B - "$action"
case "$action" in
  update-backup) set -- "$@" "$base" "$value" ;;
  update-list) ;;
  *) set -- "$@" "$value" ;;
esac
# Use the reviewed helper with the existing image, even before its first upgrade.
case "$action" in
  update-backup|update-compare|update-config)
    result=$(docker_local "$@" < "$script")
    if test "$action" != update-config; then stopped; fi
    after=$(source_metadata)
    test "$before" = "$after" || fail "Quelle während der Sicherung geändert."
    printf '%s\n' "$result" ;;
  *) docker_local "$@" < "$script" ;;
esac
