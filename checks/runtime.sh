#!/bin/sh
# Only for disposable GitHub runners. Refuse development machines.
set -eu
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
export B1_UID="$(id -u)" B1_GID="$(id -g)" B1_WEB_ENABLED=false B1_IDLE_SECONDS=2
dc() {
  docker compose -p b1-home -f compose.yaml -f stack.yaml -f checks/runtime.yaml --profile '*' "$@"
}
./b1 configure >/dev/null
# Build the optional camera image and test real RTP in a networkless container.
dc build cameras
./b1 cameras-test
echo '{"stage":"cpu","gpu":0}' > .local/progress/status.json
chmod 644 .local/progress/status.json
# Only this disposable hosted checkout needs the pinned CPU model for the live test.
# Never replace a pre-existing consent or keep the grant after setup fails.
test ! -e .local/model-sources
test ! -L .local/model-sources
trap './b1 model-sources off' EXIT
./b1 model-sources allow
./b1 setup
./b1 model-sources off
trap - EXIT
failed=0
dc up -d --no-build --wait --wait-timeout 90 engine-test router web entry
curl --fail --max-time 10 -s http://127.0.0.1:8787/ | grep -q JARVIS
dc run -T --rm --no-deps fetch embeddings
dc up -d --no-build --wait --wait-timeout 120 encoder skill-lab
./b1 memory-check
dc build studio
dc up -d --no-build --wait --wait-timeout 100 studio
./b1 work-check
dc run -T --rm --no-deps fetch vision
dc up -d --no-build --wait --wait-timeout 35 vision
if ! dc exec -T -e B1_SYNTHETIC_PROBE=1 web python -B -m app.visioncheck; then
  dc exec -T vision sh -c 'tail -100 /tmp/startup.log | cut -c1-240' || true
  exit 1
fi
dc stop vision
dc run -T --rm --no-deps fetch voice && dc up -d --no-build --wait --wait-timeout 180 voice || failed=1
python3 -c 'import json; assert json.load(open(".local/progress/status.json"))["stage"] == "voice"' || failed=1
dc up -d --wait --wait-timeout 200 hermes || failed=1
dc run -T --rm --no-deps check app.checks || failed=1
if test "$failed" = 0; then
  # Exercise the actual authenticated voice service with no biometric or speech data.
  dc exec -T web python - <<'PYTHON'
import asyncio
import aiohttp
from app.common import auth, key
from app.speakers.model import MODEL

async def probe():
    async with aiohttp.ClientSession(headers=auth(key("voice")),trust_env=False) as http:
        async with http.post("http://voice:8090/speaker-ready",data=b"",timeout=60) as res:
            assert res.status==200 and (await res.json())["model"]==MODEL
        async with http.post("http://voice:8090/speaker",data=bytes(96000),timeout=10) as res:
            assert res.status==400
        print("JARVIS 4.2 · speaker models loaded and silence rejected")
asyncio.run(probe())
PYTHON
  dc exec -T web python - create < checks/owner_flow.py
  dc up -d --force-recreate --no-deps --no-build --wait --wait-timeout 90 web
  dc exec -T web python - restart < checks/owner_flow.py
fi
# Exercise the actual networkless backup service with synthetic CI data only.
./b1 backup
python3 - <<'PY'
from pathlib import Path
latest=max(Path(".local/backups").glob("[0-9]*"))
for name in ("notes.sqlite","memory.sqlite","secrets.sqlite"):
    with (latest/name).open("rb") as f:
        assert f.read(16)!=b"SQLite format 3\0"
assert not (latest/"speakers.sqlite").exists()
assert not (latest/"keys").exists() and not (latest/"settings").exists()
print("Encrypted Docker backup OK")
PY
dc logs --tail 8 engine-test
if test "$failed" != 0; then
  dc exec -T -w /opt/hermes hermes /opt/hermes/.venv/bin/python - < checks/hermes_probe.py || true
fi
# Start the actual isolated reader. Only the standalone web-check command
# sends a fixed, non-personal public test term. Providers can rate-limit CI.
export B1_WEB_ENABLED=true
dc up -d --no-build --wait --wait-timeout 90 research web
./b1 web-check || echo '::warning::Public search probe unavailable from this runner'
dc ps -a
exit "$failed"
