#!/usr/bin/env bash
# Für einen bereits laufenden, lokalen B1-Home-Stack unter Linux.
set -euo pipefail
umask 077
path=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
args=()
case "${1:-}" in
  selftest)
    [[ $# == 1 && -f "$path/test_vergleich.py" ]] || exit 2
    exec python3 -IB -m unittest discover -v -s "$path" -p 'test_*.py' ;;
  vergleichen)
    shift
    exec python3 -IB "$path/vergleich.py" --berichte "$@" ;;
  qualitaet)
    shift
    exec python3 -IB "$path/qualitaet.py" "$@" ;;
  optimieren-schnell|optimieren-analyse)
    args=(--optimieren)
    set -- "${1#optimieren-}" "${2-3}" "${@:3}" ;;
  info) [[ $# == 1 ]] || exit 2 ;;
  schnell|analyse) ;;
  *) echo 'Aufruf  ./b1 model-compare {selftest|qualitaet|vergleichen|info|schnell|analyse|optimieren-schnell|optimieren-analyse} [Runden von 1 bis 10]' >&2; exit 2 ;;
esac
test "$#" -le 2 && [[ "${2:-1}" =~ ^([1-9]|10)$ ]] || { echo 'Ungültige Rundenzahl.' >&2; exit 2; }
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH
socket=/var/run/docker.sock
if [[ ! -S "$socket" && -S "/run/user/$(id -u)/docker.sock" ]]; then
    socket="/run/user/$(id -u)/docker.sock"
fi
[[ -S "$socket" ]] || { echo 'Es ist kein lokaler Docker-Socket erreichbar.' >&2; exit 2; }
container=$(docker --host "unix://$socket" ps \
    --filter label=com.docker.compose.project=b1-home \
    --filter label=com.docker.compose.service=web \
    --filter status=running --format '{{.ID}}')
[[ "$container" =~ ^[a-f0-9]{12,64}$ ]] || { echo 'Genau ein laufender Webcontainer von b1-home wird benötigt.' >&2; exit 2; }
exec docker --host "unix://$socket" exec -i "$container" python -B - --b1 "$1" --runden "${2:-1}" "${args[@]}" < "$path/vergleich.py"
