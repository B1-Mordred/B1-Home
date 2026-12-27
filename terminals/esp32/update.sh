#!/bin/sh
# Host-side verification of a local application update. Never flash a path
# that could have changed since verification. No OTA listener on the board.
set -eu
umask 077
[ "$#" -ge 4 ] || { echo "update.sh {sign|verify|flash} KEY firmware.bin SIGNATURE [PORT]" >&2; exit 2; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp "$3" "$tmp/firmware.bin"
image="$tmp/firmware.bin"
[ "$(wc -c <"$image")" -le 3342336 ]
[ "$(od -An -tx1 -N1 "$image" | tr -d ' ')" = e9 ]
case "$1" in
  sign) openssl dgst -sha256 -sign "$2" -out "$4" "$image" ;;
  verify|flash)
    openssl dgst -sha256 -verify "$2" -signature "$4" "$image"
    if [ "$1" = flash ]; then
        [ "$#" -eq 5 ]
        case "$5" in /dev/ttyACM[0-9]*|/dev/ttyUSB[0-9]*|/dev/serial/by-id/*) ;; *) exit 2 ;; esac
        [ -c "$5" ]
        python3 -m esptool --chip esp32s3 --port "$5" write_flash 0x10000 "$image"
    fi ;;
  *) exit 2 ;;
esac
