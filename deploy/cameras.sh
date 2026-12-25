# Sourced by b1. Never interpret camera data as command-line fragments or shell code.
camera_file() {
  test -f "$1" && ! test -L "$1" && test -s "$1" &&
    test "$(stat -c %u "$1")" = "$B1_UID" && test "$(stat -c %a "$1")" = 600
}
camera_digest() {
  sha256sum "$1" | cut -d' ' -f1
}
camera_grant() {
  camera_file .local/cameras.json && camera_file .local/camera-targets.json &&
    camera_file .local/cameras.enabled || return 1
  B1_CAMERA_HASH=$(camera_digest .local/cameras.json)
  B1_CAMERA_LINK_HASH=$(camera_digest .local/camera-targets.json)
  test "$(cat .local/cameras.enabled)" = "$B1_CAMERA_HASH/$B1_CAMERA_LINK_HASH"
}
camera_start() {
  if test "$B1_CAMERAS_ENABLED" != true; then
    compose --profile rooms stop cameras cam-link
    return
  fi
  if ! launch 40 cam-link || ! launch 75 cameras; then
    compose --profile rooms stop cameras cam-link
    export B1_CAMERAS_ENABLED=false
    echo "Kameradienst gesperrt. Freigabe und lokale Images prüfen." >&2
    failed=1
  fi
}
camera_approve() {
  test "$B1_WORKBENCH_ENABLED" = true && test -z "$overlay" && test -f .local/web.ready || {
    echo "Lokalen Arbeitsbereich installieren und externe Analyse ausschalten." >&2; exit 1; }
  test -f .local/cameras.json && ! test -L .local/cameras.json || {
    echo "Zuerst .local/cameras.json gemäß docs/PHASE-14.md einrichten." >&2; exit 1; }
  chmod 600 .local/cameras.json
  camera_file .local/cameras.json || exit 1
  export B1_CAMERA_HASH=$(camera_digest .local/cameras.json)
  tmp=$(mktemp .local/cameras.XXXXXX)
  trap 'rm -f "$tmp"' EXIT
  runjob cameras app.cameras.config > "$tmp"
  test -s "$tmp" && test "$(camera_digest .local/cameras.json)" = "$B1_CAMERA_HASH" || exit 1
  echo "Nur diese lokalen Kameraziele gemäß .local/cameras.json freigeben?"
  cat "$tmp"
  echo "Zum Bestätigen FREIGEBEN eingeben."
  read -r consent
  test "$consent" = FREIGEBEN || exit 1
  compose --profile rooms stop cameras cam-link
  mv "$tmp" .local/camera-targets.json
  tmp=$(mktemp .local/cameras.XXXXXX)
  printf '%s/%s\n' "$B1_CAMERA_HASH" "$(camera_digest .local/camera-targets.json)" > "$tmp"
  mv "$tmp" .local/cameras.enabled
  trap - EXIT
  exec ./b1 offline-cameras
}
