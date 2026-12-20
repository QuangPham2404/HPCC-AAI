# RAG-06 — Administrator dashboard: tests and procedures

Verification of the read-only administrator dashboard (RAG-DASHBOARD-DESIGN.md):
config integration, seven-alert accuracy, knowledge inventory, read-only
preservation of RAG-01..05 semantics, refresh/caching efficiency, lifecycle
and isolation, plus the repeatable procedures for browser-rendering evidence
and the bounded PRACE login-pod demonstration. Task specification:
[TASK/RAG-06.md](../../TASK/RAG-06.md).

## Layout

| Path | Purpose |
| --- | --- |
| `test_rag06.py` | Acceptance test suite (DB-AC1..DB-AC6) |
| `render_evidence.py` | Headless-Chromium rendering evidence for both tabs (run with any Playwright-equipped interpreter) |
| `run_tests.sh` | RAG-06 suite + RAG-05..02 regression chain + RAG-01 smoke |
| `prace-job.sh` | Bounded Slurm job running the same suites on PRACE |
| `fixtures/cluster_alpha/`, `fixtures/cluster_beta/` | Synthetic bundles (fictional clusters; distinct corpora/ports; beta also exercises a configured `dashboard:` section) |
| `evidence/` | Sanitized local + PRACE verification evidence |

## Local run

```bash
bash implementation/setup-env.sh        # once per host
bash testing/rag06/run_tests.sh
```

The lifecycle/isolation tests start real `haai-rag dashboard` (and one
`haai-rag serve`) subprocesses on free loopback ports; they need the locally
cached MiniLM model (`~/.cache/chroma`, warmed by any prior `build`).

## Launching the dashboard (administrator)

```bash
implementation/.venv/bin/haai-rag dashboard --bundle /path/to/bundle
implementation/.venv/bin/haai-rag dashboard --bundle /path/to/bundle --port 8501
```

- On-demand foreground process; Ctrl-C/SIGTERM stops only the dashboard.
- Defaults 127.0.0.1:8500; optional `dashboard.host` (loopback only) /
  `dashboard.port` in the bundle's `config.yaml`; `--port` overrides for one
  invocation. Port conflicts exit 1 with guidance; invalid ports exit 2.
- Observation only: no controls, no database access, no locks, no retrieval
  queries. All administrative actions remain CLI-only.

## Browser-rendering evidence

```bash
# in any interpreter with Playwright + Chromium installed:
python testing/rag06/render_evidence.py \
    --url http://127.0.0.1:8500 --out testing/rag06/evidence --label local
```

Renders both tabs in headless Chromium, verifies the expected content
(health summary, seven-category panel, checks, timestamps, inventory,
search/filter, chunk identifiers, composition, configuration overview),
captures screenshots and a JSON report, and fails on console errors.

## Bounded PRACE login-pod demonstration (authorized, loopback-only)

Policy: the login pod is for light interactive work; the dashboard below is
a short-lived user process bound to **loopback only**, reached through an
SSH forward from the local workstation — never a public bind, never a
persistent service. Confirm hosting authorization and tunnel permissions
before running; if not authorized, report blocked instead of substituting a
local test.

```bash
# 0. prerequisites (once): synced test tree at ~/haai-rag06-test with the
#    exact pushed commit stamped in ~/haai-rag06-test/.haai-state and the
#    native environment (bash implementation/setup-env.sh), model cache warm.

# 1. on PRACE (ssh prace-login), copy the fixture to a scratch bundle (never
#    build/serve the fixture in place — the synced tree must stay pristine
#    for the regression job), build it and start the dashboard detached on
#    loopback with a bounded lifetime:
cd ~/haai-rag06-test
rm -rf /tmp/haai-rag06-demo-bundle
cp -r testing/rag06/fixtures/cluster_alpha /tmp/haai-rag06-demo-bundle
implementation/.venv/bin/haai-rag build --bundle /tmp/haai-rag06-demo-bundle
setsid nohup implementation/.venv/bin/haai-rag dashboard \
    --bundle /tmp/haai-rag06-demo-bundle --port 8500 \
    > /tmp/haai-rag06-dashboard.log 2>&1 < /dev/null &
echo $!   # note the PID for cleanup

# 2. on the local workstation, forward the loopback port and render:
ssh -N -L 8500:127.0.0.1:8500 prace-login &     # note this PID too
python testing/rag06/render_evidence.py \
    --url http://127.0.0.1:8500 --out testing/rag06/evidence --label prace

# 3. cleanup (always, failure included):
kill <tunnel-pid>
ssh prace-login 'pkill -f "[h]aai-rag dashboard"; rm -rf /tmp/haai-rag06-demo-bundle /tmp/haai-rag06-dashboard.log'
```

The regression job (all suites on a compute node) is submitted from the
synced tree: `cd ~/haai-rag06-test && sbatch -A <project> testing/rag06/prace-job.sh`.
