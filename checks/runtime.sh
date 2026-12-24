#!/bin/sh
# Only for disposable GitHub runners. Refuse development machines.
set -eu
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
export B1_UID="$(id -u)" B1_GID="$(id -g)" B1_WEB_ENABLED=false
dc() {
  docker compose -p b1-home -f compose.yaml -f stack.yaml -f checks/runtime.yaml --profile '*' "$@"
}
./b1 configure >/dev/null
echo '{"stage":"cpu","gpu":0}' > .local/progress/status.json
chmod 644 .local/progress/status.json
failed=0
./b1 setup || failed=1
dc up -d --no-build --wait --wait-timeout 90 engine-test router web entry
curl --fail --max-time 10 -s http://127.0.0.1:8787/ | grep -q JARVIS
dc run -T --rm --no-deps fetch voice && dc up -d --no-build --wait --wait-timeout 180 voice || failed=1
dc up -d --wait --wait-timeout 200 hermes || failed=1
dc run -T --rm --no-deps check app.checks || failed=1
dc logs --tail 8 engine-test
dc ps -a
exit "$failed"
