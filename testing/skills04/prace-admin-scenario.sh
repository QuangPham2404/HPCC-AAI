#!/usr/bin/env bash
# End-to-end administrator scenario for the Skills Library on the exact-commit
# test tree (SKILLS-04, S04-2/S04-3 loopback/S04-4). Creates two disposable
# synthetic bundles with different content and configuration, exercises the
# real CLI lifecycle (including failure safety and dirty-state detection),
# runs two read-only services on separate loopback ports, verifies them with
# the official SDK smoke client, performs live maintenance while they run,
# proves that publishing in one bundle leaves the other unchanged, and stops
# every process it started. Run from the synced tree root:
#
#   bash testing/skills04/prace-admin-scenario.sh <workdir> <port-a> <port-b>
#
# Every step prints PASS/FAIL; the exit status is non-zero if any step failed.
set -u
WD="${1:?workdir required}"
PORT_A="${2:?port A required}"
PORT_B="${3:?port B required}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
PY="${HAAI_PYTHON:-implementation/.venv/bin/python}"
CLI="${HAAI_CLI:-implementation/.venv/bin/haai-skills}"
[ -x "$PY" ] && [ -x "$CLI" ] || { echo "missing $PY or $CLI; run implementation/setup-env.sh first" >&2; exit 2; }
SMOKE=testing/skills_common/mcp_smoke_client.py
FAILURES=0
PIDS=()

check() { # check <label> <condition-exit-code>
    if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; FAILURES=$((FAILURES + 1)); fi
}

cleanup() {
    for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
    sleep 2
    for pid in "${PIDS[@]:-}"; do kill -9 "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT

echo "=== SKILLS-04 admin scenario — $(date -u +%FT%TZ) — host $(hostname) — stamp $(cat .haai-state 2>/dev/null) ==="
rm -rf "$WD"
mkdir -p "$WD"

echo "--- 1. two independent synthetic bundles (different content and configuration) ---"
"$PY" - "$WD" "$PORT_A" "$PORT_B" <<'EOF'
import sys
from pathlib import Path
sys.path.insert(0, "testing")
from skills_common.fixtures import make_bundle, make_skill
wd = Path(sys.argv[1])
a = make_bundle(wd / "site-a", config={"name": "site-a", "server": {"port": int(sys.argv[2])}})
make_skill(a / "skills", "job-debugging", extra="category: Scheduler\n", files={"scripts/inspect.sh": "#!/bin/bash\necho inspect\n"})
make_skill(a / "skills", "site-a-storage", description="Manage storage quotas and project directories on site A. Use when a user asks about site A storage.")
(a / "skills" / "broken-skill").mkdir()
b = make_bundle(wd / "site-b", config={"name": "site-b", "library": {"source": "packages", "published": "state/published", "registry": "state/registry.json", "catalogue": "state/CATALOG.md"}, "server": {"port": int(sys.argv[3]), "endpoint": "/skills"}})
make_skill(b / "packages", "job-debugging", description="Diagnose failed jobs on site B. Use when a job fails on site B.")
make_skill(b / "packages", "site-b-modules", description="Load software environment modules on site B. Use for module questions on site B.")
print("bundles ready")
EOF
check "two bundles created" $?

echo "--- 2. validate surfaces the invalid package; publishing it fails safely ---"
[ "$("$CLI" validate --bundle "$WD/site-a" | grep -c 'FAIL broken-skill')" -ge 1 ]; check "validate reports the invalid package" $?
[ "$("$CLI" publish --bundle "$WD/site-a" broken-skill >/dev/null 2>&1; echo $?)" -eq 1 ]; check "publishing an invalid package exits 1" $?
[ "$("$CLI" status --bundle "$WD/site-a" --json | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print(int(d["integrity_ok"] and d["counts"]["published"] == 0))')" -eq 1 ]; check "failed publication left no partial state" $?

echo "--- 3. refresh generates registry and catalogue; publish the valid skills ---"
"$CLI" refresh --bundle "$WD/site-a" >/dev/null; check "refresh site-a" $?
"$CLI" refresh --bundle "$WD/site-b" >/dev/null; check "refresh site-b (custom layout under state/)" $?
grep -q '^| Packages in `skills/` | 3 |' "$WD/site-a/CATALOG.md"; check "catalogue counts three packages" $?
grep -q 'broken-skill (SKILL.md missing)' "$WD/site-a/CATALOG.md"; check "catalogue surfaces the invalid package without a broken link" $?
"$CLI" publish --bundle "$WD/site-a" job-debugging >/dev/null; check "publish site-a/job-debugging" $?
"$CLI" publish --bundle "$WD/site-a" site-a-storage >/dev/null; check "publish site-a/site-a-storage" $?
"$CLI" publish --bundle "$WD/site-b" job-debugging >/dev/null; check "publish site-b/job-debugging" $?
"$CLI" publish --bundle "$WD/site-b" site-b-modules >/dev/null; check "publish site-b/site-b-modules" $?
grep -q 'Published — revision' "$WD/site-a/CATALOG.md"; check "catalogue shows published revisions" $?
REG_B_BEFORE=$(sha256sum "$WD/site-b/state/registry.json" | cut -d' ' -f1)
CAT_B_BEFORE=$(sha256sum "$WD/site-b/state/CATALOG.md" | cut -d' ' -f1)

echo "--- 4. start two read-only services on separate loopback ports ---"
setsid nohup timeout 600 "$CLI" serve --bundle "$WD/site-a" --port "$PORT_A" > "$WD/serve-a.log" 2>&1 < /dev/null &
PIDS+=($!)
setsid nohup timeout 600 "$CLI" serve --bundle "$WD/site-b" --port "$PORT_B" > "$WD/serve-b.log" 2>&1 < /dev/null &
PIDS+=($!)
sleep 4
grep -q "endpoint  : http://127.0.0.1:$PORT_A/mcp" "$WD/serve-a.log"; check "service A listening banner" $?
grep -q "endpoint  : http://127.0.0.1:$PORT_B/skills" "$WD/serve-b.log"; check "service B listening banner" $?
"$CLI" status --bundle "$WD/site-a" | grep -q "service     : live at http://127.0.0.1:$PORT_A/mcp (verified responder 'haai-skills:site-a'"; check "status verifies service A" $?
"$CLI" status --bundle "$WD/site-b" | grep -q "service     : live at http://127.0.0.1:$PORT_B/skills (verified responder 'haai-skills:site-b'"; check "status verifies service B" $?

echo "--- 5. official SDK smoke client against both services (loopback) ---"
"$PY" "$SMOKE" --url "http://127.0.0.1:$PORT_A/mcp" --name job-debugging --path scripts/inspect.sh --query "failed job" > "$WD/smoke-a.txt" 2>&1; check "smoke client service A" $?
"$PY" "$SMOKE" --url "http://127.0.0.1:$PORT_B/skills" --name site-b-modules --path references/checklist.md --query "modules" > "$WD/smoke-b.txt" 2>&1; check "smoke client service B" $?
grep -c '^\[PASS\]' "$WD/smoke-a.txt" | xargs -I{} echo "      service A: {} PASS checks"; grep -c '^\[PASS\]' "$WD/smoke-b.txt" | xargs -I{} echo "      service B: {} PASS checks"
"$PY" - "$PORT_A" "$PORT_B" <<'EOF'
import anyio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def names(url):
    async with streamablehttp_client(url) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return sorted(x["name"] for x in (await s.call_tool("list_skills", {})).structuredContent["skills"])
a = anyio.run(names, f"http://127.0.0.1:{sys.argv[1]}/mcp")
b = anyio.run(names, f"http://127.0.0.1:{sys.argv[2]}/skills")
print("PASS  service A lists", a) if a == ["job-debugging", "site-a-storage"] else print("FAIL  service A lists", a)
print("PASS  service B lists", b) if b == ["job-debugging", "site-b-modules"] else print("FAIL  service B lists", b)
sys.exit(0 if a == ["job-debugging", "site-a-storage"] and b == ["job-debugging", "site-b-modules"] else 1)
EOF
check "the two services expose different content" $?

echo "--- 6. live maintenance on site A while both services run ---"
printf -- '---\nname: job-debugging\ndescription: Diagnose failed, pending or timeout batch jobs on the cluster scheduler. Use when a job fails, hangs or never starts.\ncategory: Scheduler\n---\n\n# Job debugging (revised on site A)\n\n1. Check the job state.\n2. See [the checklist](references/checklist.md).\n' > "$WD/site-a/skills/job-debugging/SKILL.md"
"$CLI" status --bundle "$WD/site-a" | grep -q "1 published with modified source"; check "status reports the dirty published skill" $?
"$CLI" status --bundle "$WD/site-a" | grep -q "modified source: job-debugging"; check "status names the dirty skill" $?
"$CLI" publish --bundle "$WD/site-a" job-debugging > "$WD/republish.txt"; check "republish site-a/job-debugging (new revision)" $?
grep -q "previous  : " "$WD/republish.txt" && grep -q "(retired)" "$WD/republish.txt"; check "previous revision retired" $?
"$PY" - "$PORT_A" <<'EOF'
import anyio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def main(url):
    async with streamablehttp_client(url) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            doc = (await s.call_tool("get_skill", {"name": "job-debugging"})).structuredContent
            print("PASS  revised content visible without restart" if "revised on site A" in doc["content"] else "FAIL  stale content", doc["revision"][:12])
            return "revised on site A" in doc["content"]
sys.exit(0 if anyio.run(main, f"http://127.0.0.1:{sys.argv[1]}/mcp") else 1)
EOF
check "service A serves the new revision" $?
"$CLI" unpublish --bundle "$WD/site-a" site-a-storage >/dev/null; check "unpublish site-a/site-a-storage while running" $?
"$PY" - "$PORT_A" <<'EOF'
import anyio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def main(url):
    async with streamablehttp_client(url) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = sorted(x["name"] for x in (await s.call_tool("list_skills", {})).structuredContent["skills"])
            res = await s.call_tool("get_skill", {"name": "site-a-storage"})
            print("PASS  withdrawn skill no longer listed or retrievable" if names == ["job-debugging"] and res.isError else f"FAIL  {names} isError={res.isError}")
            return names == ["job-debugging"] and bool(res.isError)
sys.exit(0 if anyio.run(main, f"http://127.0.0.1:{sys.argv[1]}/mcp") else 1)
EOF
check "withdrawal visible on the next calls" $?
"$CLI" publish --bundle "$WD/site-a" site-a-storage >/dev/null; check "republish site-a/site-a-storage" $?
rm -rf "$WD/site-a/skills/broken-skill"
"$CLI" refresh --bundle "$WD/site-a" | grep -q "removed   : broken-skill"; check "refresh drops the removed unpublished entry" $?
"$CLI" status --bundle "$WD/site-a" --json | "$PY" -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["integrity_ok"] and d["counts"]["published"] == 2 and d["counts"]["invalid"] == 0 else 1)'; check "final site-a status: integrity ok, 2 published, 0 invalid" $?

echo "--- 7. publishing in site A never changed site B ---"
[ -f "$WD/site-b/state/registry.json" ] && [ "$(sha256sum "$WD/site-b/state/registry.json" | cut -d' ' -f1)" = "$REG_B_BEFORE" ]; check "site-b registry byte-identical" $?
[ -f "$WD/site-b/state/CATALOG.md" ] && [ "$(sha256sum "$WD/site-b/state/CATALOG.md" | cut -d' ' -f1)" = "$CAT_B_BEFORE" ]; check "site-b catalogue byte-identical" $?
[ -f "$WD/site-a/.haai-skills.lock" ] && [ -f "$WD/site-b/.haai-skills.lock" ] && [ "$(stat -c %i "$WD/site-a/.haai-skills.lock")" != "$(stat -c %i "$WD/site-b/.haai-skills.lock")" ]; check "separate lock files (distinct inodes)" $?

echo "--- 8. stop both services and verify cleanup ---"
for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
sleep 3
REMAINING=$(ps -u "$(id -u)" -o args | grep -E "haai-skills serve --bundle $WD" | grep -v -E "grep|ps -u" | wc -l)
[ "$REMAINING" -eq 0 ]; check "no task-owned service process remains" $?
"$PY" - "$PORT_A" "$PORT_B" <<'EOF'
import socket, sys
def closed(port):
    s = socket.socket(); s.settimeout(2)
    try:
        s.connect(("127.0.0.1", int(port))); return False
    except OSError:
        return True
ok = closed(sys.argv[1]) and closed(sys.argv[2])
print("PASS  both loopback ports closed" if ok else "FAIL  a port still accepts connections")
sys.exit(0 if ok else 1)
EOF
check "both ports closed" $?
"$CLI" status --bundle "$WD/site-a" | grep -q "service     : not reachable"; check "status reports the stopped service" $?
tail -n 1 "$WD/serve-a.log" | grep -q "service stopped"; check "service A log ends with a clean stop" $?
PIDS=()

echo "--- 9. remove the scenario bundles (disposable synthetic data) ---"
rm -rf "$WD"; check "scenario bundles removed" $?
echo "=== scenario result: $FAILURES failure(s) — $(date -u +%FT%TZ) ==="
[ "$FAILURES" -eq 0 ]
