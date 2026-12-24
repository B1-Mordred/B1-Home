#!/bin/sh
# One local inference per lease. No network, URLs, credentials or user-controlled arguments.
set -eu
umask 077
cd /run/vision
test -x /app/llama-server && test -r /models/model.gguf && test -r /models/projector.gguf || exit 1
case "$1" in
  gpu) command -v flock >/dev/null || exit 1
       exec 9<>/run/lock/b1-vram
       layers=99 ;;
  cpu) layers=0 ;;
  *) exit 1 ;;
esac
child=""
release() {
  if test -n "$child"; then
    kill "$child" 2>/dev/null || :
    wait "$child" 2>/dev/null || :
    child=""
  fi
  rm -f model.sock ready
  if test "$layers" = 99; then flock -u 9; fi
}
trap 'release; exit 0' TERM INT
lease() {
  test -s request && test "$(( $(date +%s) - $(stat -c %Y request) ))" -lt 12 && cat request
}
rm -f model.sock failed ready
last=""
while :; do
  touch /tmp/vision-alive
  if test "$layers" = 99; then touch available; fi
  ticket=$(lease 2>/dev/null || :)
  if test -z "$ticket" || test "$last" = "$ticket"; then sleep 0.4; continue; fi
  if test "$layers" = 99; then
    if ! flock -n 9; then sleep 0.4; continue; fi
    free=$(nvidia-smi --id=0 --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null || echo 0)
    case "$free" in ''|*[!0-9]*) free=0 ;; esac
    if test "$free" -lt "$((3200 + B1_VRAM_RESERVE))"; then
      last=$ticket; echo "$ticket" > failed; release; continue
    fi
  fi
  last=$ticket
  /app/llama-server -m /models/model.gguf --mmproj /models/projector.gguf --alias local-vision \
    --host /run/vision/model.sock --no-webui --no-warmup --no-cache-prompt --log-disable \
    --parallel 1 --threads 4 --ctx-size 6144 --gpu-layers "$layers" --image-max-tokens 1024 --jinja &
  child=$!
  echo "$ticket" > ready
  while test "$(lease 2>/dev/null || :)" = "$ticket"; do
    touch /tmp/vision-alive
    if ! kill -0 "$child" 2>/dev/null; then echo "$ticket" > failed; break; fi
    sleep 0.4
  done
  release
done
