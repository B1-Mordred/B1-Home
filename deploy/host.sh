# Invoked by ./b1 host ID from the local terminal. No socket or daemon on the host.
host_action() {
  test "$#" -eq 1 && test -z "$overlay" && test "$B1_WORKBENCH_ENABLED" = true || return 1
  case "$1" in *[!0-9a-f]*|'') return 1;; esac
  test "$(printf '%s' "$1" | wc -c)" -eq 32 || return 1
  desc=$(compose exec -T web python -m app.bridge show "$1") || return 1
  case "$desc" in
    "codex editor"*) echo "Optionaler Codex-CLI-Aufruf. Der Auftrag kann an den externen Codex-Anbieter übertragen werden. Die lokale CLI läuft lesend in einem temporären Verzeichnis." ;;
    "code editor"*) echo "Der Auftrag wird lokal mit VS Code ohne Erweiterungen geöffnet." ;;
    *) echo "Nur bestehende Container des Projekts b1-home." ;;
  esac
  printf '%s\n' "$desc"
  echo "Einmalig ausführen? FREIGEBEN eingeben."
  read -r consent
  test "$consent" = FREIGEBEN || return 1
  record=$(compose exec -T web python -m app.bridge claim "$1") || return 1
  IFS=' ' read -r verb service payload <<EOF
$record
EOF
  success=failed
  case "$service" in
    studio|voice|encoder|skill-lab)
      case "$verb" in
        status) compose --profile '*' ps -a "$service" && success=ok ;;
        start|stop|restart)
          cid=$(compose --profile '*' ps --all -q "$service") || return 1
          case "$cid" in *[!0-9a-f]*|'') return 1;; esac
          test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$cid")" = "$(pwd -P)" || return 1
          test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$cid")" = "$service" || return 1
          docker "$verb" "$cid" && success=ok ;;
      esac ;;
    editor)
      scratch=$(mktemp -d)
      trap 'rm -rf -- "$scratch"' EXIT
      printf '%s' "$payload" | base64 -d > "$scratch/Auftrag.md" || return 1
      case "$verb" in
        code)
          mkdir -p "$scratch/profile/User"
          printf '%s\n' '{"telemetry.telemetryLevel":"off","update.mode":"none","extensions.autoCheckUpdates":false}' > "$scratch/profile/User/settings.json"
          reply="$scratch/Auftrag.md"
          code --disable-extensions --user-data-dir "$scratch/profile" --new-window --wait "$reply" && success=ok ;;
        codex)
          test "$B1_CODEX_ENABLED" = true || return 1
          reply="$scratch/Antwort.txt"
          (cd "$scratch" && codex exec --ignore-user-config --ignore-rules --ephemeral --sandbox read-only \
              --skip-git-repo-check -o Antwort.txt - < Auftrag.md) && success=ok ;;
      esac ;;
    *) return 1 ;;
  esac
  if test "$service" = editor && test "$success" = ok && test -f "$reply" && ! test -L "$reply"; then
    compose exec -T web python -m app.bridge ok "$1" result < "$reply" || return 1
  else
    compose exec -T web python -m app.bridge "$success" "$1" || return 1
  fi
  test "$success" = ok
}
