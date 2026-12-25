#!/usr/bin/env bash
# Cross-host publication check on NFS (login pod publishes, a compute node
# reads). Every read verifies the complete package checksum, so this shows
# that shared-lock reads never observe a stale or mixed snapshot across hosts.
# Run on the login pod from the synced tree root:
#
#   bash testing/skills04_fix/prace-crosshost.sh <project-account>
set -u
ACCOUNT="${1:?project account required}"
PY=implementation/.venv/bin/python
CLI=implementation/.venv/bin/haai-skills
BUNDLE="$PWD/crosshost-fix"
rm -rf "$BUNDLE"; mkdir -p "$BUNDLE/skills/audit-skill"
write() { printf -- '---\nname: audit-skill\ndescription: Audit synthetic records on the cluster. Use when auditing.\n---\nVERSION-MARKER: %s\n' "$1" > "$BUNDLE/skills/audit-skill/SKILL.md"; }
publish() { "$CLI" publish --bundle "$BUNDLE" audit-skill | sed -n 's/^published .* revision //p'; }
echo "=== cross-host publication — writer $(hostname), $(df -T . | awk 'NR==2{print $2}') — stamp $(cat .haai-state) ==="
write 0; echo "$(publish) 0" > crosshost-fix.revisions
srun -A "$ACCOUNT" -p debug -c 1 -t 4 --mem=2G bash -c "cd '$PWD' && hostname && $PY testing/skills_common/lock_helper.py read-loop '$BUNDLE' audit-skill 200 0.1" > crosshost-fix.out 2>&1 &
READER=$!
for _ in $(seq 1 300); do grep -q '^READ' crosshost-fix.out && break; sleep 0.2; done
for version in $(seq 1 15); do write "$version"; echo "$(publish) $version" >> crosshost-fix.revisions; sleep 0.5; done
wait "$READER"; STATUS=$?
"$PY" - "$STATUS" <<'PYEOF'
import collections, sys
known = dict(line.split() for line in open("crosshost-fix.revisions"))
lines = open("crosshost-fix.out").read().splitlines()
reads = [line.split() for line in lines if line.startswith("READ ")]
wrong = [r for r in reads if known.get(r[1]) != r[3]]
errors = [line for line in lines if line.startswith("READ-ERROR")]
print(f"reader host: {lines[0]}; exit status {sys.argv[1]}")
print(f"{len(reads)} reads over {len({r[1] for r in reads})} of {len(known)} revisions, {len(wrong)} mixed/unknown, "
      f"{len(errors)} refused, {lines.count('BUSY')} busy")
print("\n".join(errors[:5]))
ok = len({r[1] for r in reads}) > 3 and not wrong and not errors and sys.argv[1] == "0"
print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
PYEOF
RESULT=$?
"$CLI" status --bundle "$BUNDLE" | tail -1
rm -rf "$BUNDLE"
exit "$RESULT"
