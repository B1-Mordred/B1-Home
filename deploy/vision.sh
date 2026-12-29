#!/bin/sh
# One local inference per lease. No network, URLs, credentials or user-controlled arguments.
set -eu
umask 077
cd /run/vision
export HOME=/tmp
unset LLAMA_ARG_HOST LLAMA_ARG_PORT
flags=--log-disable
if test "${B1_SYNTHETIC_PROBE:-0}" = 1; then
  flags=
  exec >/tmp/startup.log 2>&1
fi
test -x /app/llama-server && test -r /models/model.gguf && test -r /models/projector.gguf || exit 1
case "$1" in
  gpu) command -v flock >/dev/null || exit 1
       exec 9<>/run/lock/b1-vram
       layers=99
       set -- --device CUDA0 ;;
  cpu) layers=0; set -- ;;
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
    # A local coordinator may be checkpointing an eligible compute job. Hold
    # B1's GPU lock and keep checking actual VRAM, never a promised capacity.
    limit=$(( $(date +%s) + 6 ))
    while :; do
      free=$(nvidia-smi --id=0 --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null || echo 0)
      case "$free" in ''|*[!0-9]*) free=0 ;; esac
      if test "$(lease 2>/dev/null || :)" != "$ticket"; then release; continue 2; fi
      if test "$free" -ge "$((3200 + B1_VRAM_RESERVE))"; then break; fi
      now=$(date +%s)
      stamp=0
      if test -f priority.ready && test ! -L priority.ready && test ! -s priority.ready &&
         test "$(stat -c %h priority.ready 2>/dev/null || echo 0)" = 1; then
        stamp=$(stat -c %Y priority.ready 2>/dev/null || echo 0)
      fi
      if test "$now" -ge "$limit" || test "$stamp" -gt "$now" || test "$((now - stamp))" -ge 5; then
        last=$ticket; echo "$ticket" > failed; release; continue 2
      fi
      touch /tmp/vision-alive
      sleep 0.4
    done
  fi
  last=$ticket
  (cd /app && exec /app/llama-server -m /models/model.gguf --mmproj /models/projector.gguf --alias local-vision \
    --host /run/vision/model.sock --no-webui --no-warmup --no-cache-prompt --threads-http 3 $flags \
    --parallel 1 --threads 4 --ctx-size 6144 --gpu-layers "$layers" "$@" --image-max-tokens 1024 --jinja) &
  child=$!
  echo "$ticket" > ready
  while test "$(lease 2>/dev/null || :)" = "$ticket"; do
    touch /tmp/vision-alive
    if ! kill -0 "$child" 2>/dev/null; then echo "$ticket" > failed; break; fi
    sleep 0.4
  done
  release
done
