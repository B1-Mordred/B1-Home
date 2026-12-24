# Fixed host operations. Never evaluate data as a command or mount a host control socket.
listed_host_value() {
  case ",$(read_value "$1")," in *,"$2",*) return 0;; *) return 1;; esac
}
linux_report() {
  uname -srmo
  uptime
  awk '/^(MemTotal|MemAvailable|SwapTotal|SwapFree):/ {print $1,$2,$3}' /proc/meminfo
  df -Pk .local
  printf '%s\n' "CPU / RAM in Prozent · Prozessnamen ohne Argumente"
  ps -eo pcpu,pmem,comm --sort=-pcpu | head -n 9 | LC_ALL=C tr -cd '\11\12\40-\176'
  if command -v nvidia-smi >/dev/null; then
    timeout 6 nvidia-smi --query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total --format=csv || :
  fi
  if command -v systemctl >/dev/null; then
    systemctl --user --failed --no-pager --plain --no-legend 2>/dev/null | awk '{print $1,$3}' | head -n 18 || :
  fi
  awk '/MemTotal:/{t=$2} /MemAvailable:/{a=$2} END{if(t && a/t<0.1)print "Wenig RAM frei. Laufende Anwendungen prüfen."}' /proc/meminfo
  df -Pk .local | awk 'NR==2 && $5+0>=90 {print "Wenig Speicherplatz im Projekt. Arbeitsdateien und Backups prüfen."}'
}
docker_target() {
  case "$1" in
    studio|voice|encoder|skill-lab) ;;
    fast|hermes|router|strata|entry|container.*) listed_host_value B1_DOCKER_EXTRA "$1" || return 1 ;;
    *) return 1 ;;
  esac
  case "$1" in
    container.*)
      target_name=${1#container.}
      case "$target_name" in ''|-*|*[!0-9a-zA-Z_.-]*) return 1;; esac
      cid=$(docker inspect --type container --format '{{.Id}}' "$target_name") || return 1
      test "$(docker inspect --format '{{.Name}}' "$cid")" = "/$target_name" || return 1
      test "$(docker inspect --format '{{index .Config.Labels "io.b1-home.managed"}}' "$cid")" = true || return 1 ;;
    *)
      cid=$(compose --profile '*' ps --all -q "$1") || return 1
      case "$cid" in *[!0-9a-f]*|'') return 1;; esac
      test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$cid")" = "$(pwd -P)" || return 1
      test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$cid")" = "$1" || return 1 ;;
  esac
  case "$cid" in *[!0-9a-f]*|'') return 1;; esac
}
docker_action() {
  docker_target "$2" || return 1
  case "$1" in
    status) docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} · Restarts {{.RestartCount}}' "$cid" > "$reply";;
    stats) docker stats --no-stream --format '{{.Name}} CPU {{.CPUPerc}} RAM {{.MemUsage}} PIDs {{.PIDs}}' "$cid" > "$reply";;
    start|stop|restart) docker "$1" "$cid" ;;
    recover)
      state=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$cid") || return 1
      case "$state" in
        "running unhealthy") docker restart "$cid" || return 1 ;;
        "exited "*) docker start "$cid" || return 1 ;;
        *) echo "Kein behebbarer Containerzustand."; return 1 ;;
      esac
      attempts=0
      while test "$attempts" -lt 30; do
        state=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$cid") || return 1
        case "$state" in "running healthy"|"running ") return 0;; esac
        sleep 2
        attempts=$((attempts+1))
      done
      return 1 ;;
    *) return 1 ;;
  esac
}
window_class() {
  xprop -id "$1" WM_CLASS | sed -n 's/^WM_CLASS(STRING) = "[^"]*", "\([^"]*\)"$/\1/p'
}
window_action() {
  listed_host_value B1_X11_EDITORS "$service" || return 1
  test "$(window_class "$wid")" = "$service" || return 1
  xdotool windowactivate --sync "$wid" || return 1
  test "$(xdotool getactivewindow)" = "$wid" || return 1
  arg=$(printf '%s' "$payload" | base64 -d) || return 1
  case "$verb" in
    xfocus) return 0 ;;
    xkey) xdotool key --window "$wid" --clearmodifiers "$arg" ;;
    xtype) xdotool type --window "$wid" --clearmodifiers -- "$arg" ;;
    xmove|xresize|xclick)
      a=${arg% *}; b=${arg#* }
      case "$a$b" in *[!0-9]*|'') return 1;; esac
      case "$verb" in
        xmove) xdotool windowmove "$wid" "$a" "$b" ;;
        xresize) xdotool windowsize "$wid" "$a" "$b" ;;
        xclick)
          dims=$(xdotool getwindowgeometry --shell "$wid") || return 1
          test "$a" -lt "$(printf '%s\n' "$dims" | sed -n 's/^WIDTH=//p')" || return 1
          test "$b" -lt "$(printf '%s\n' "$dims" | sed -n 's/^HEIGHT=//p')" || return 1
          xdotool mousemove --window "$wid" "$a" "$b" click --window "$wid" 1 ;;
      esac ;;
    *) return 1 ;;
  esac
}

# Invoked by ./b1 host ID from the local terminal. No socket or daemon on the host.
host_action() {
  test "$#" -eq 1 && test -z "$overlay" && test "$B1_WORKBENCH_ENABLED" = true || return 1
  case "$1" in *[!0-9a-f]*|'') return 1;; esac
  test "$(printf '%s' "$1" | wc -c)" -eq 32 || return 1
  desc=$(compose exec -T web python -m app.bridge show "$1") || return 1
  case "$desc" in
    "codex editor"*) echo "Optionaler Codex-CLI-Aufruf. Der Auftrag kann an den externen Codex-Anbieter übertragen werden. Die lokale CLI läuft lesend in einem temporären Verzeichnis." ;;
    "code editor"*) echo "Der Auftrag wird lokal mit VS Code ohne Erweiterungen geöffnet." ;;
    "linux host") echo "Lokale Systemwerte und Prozessnamen erfassen." ;;
    "repair "*) echo "Nur eine freigegebene, fehlgeschlagene Benutzer-Unit neu starten." ;;
    x*)
      test "${XDG_SESSION_TYPE:-}" = x11 && test -n "${DISPLAY:-}" || return 1
      echo "Bitte das gewünschte Editorfenster anklicken und anschließend hier bestätigen."
      wid=$(xdotool selectwindow) || return 1
      case "$wid" in ''|*[!0-9]*) return 1;; esac
      class=$(window_class "$wid")
      test -n "$class" && listed_host_value B1_X11_EDITORS "$class" || return 1
      printf 'Ziel-ID %s · %s\n' "$wid" "$class" ;;
    *) echo "Nur explizit zugelassene vorhandene Container." ;;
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
  scratch=$(mktemp -d)
  trap 'rm -rf -- "$scratch"' EXIT
  reply="$scratch/Antwort.txt"
  case "$verb" in
    x*) window_action && success=ok ;;
    linux) linux_report > "$reply" && success=ok ;;
    repair)
      if listed_host_value B1_USER_UNITS "$service" && systemctl --user is-failed --quiet "$service"; then
        timeout 60 systemctl --user restart "$service" && systemctl --user is-active --quiet "$service" && success=ok
      fi ;;
    status|start|stop|restart|recover|stats) docker_action "$verb" "$service" && success=ok ;;
    code|codex)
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
  if test "$success" = ok && test -f "$reply" && ! test -L "$reply"; then
    case "$verb" in linux|stats|status) cat "$reply";; esac
    compose exec -T web python -m app.bridge ok "$1" result < "$reply" || return 1
  else
    compose exec -T web python -m app.bridge "$success" "$1" || return 1
  fi
  test "$success" = ok
}
