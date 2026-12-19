# HAAI — RAG Lock Management Design (PoC 1)

| Item | Record |
| --- | --- |
| Status | Approved design clarification; implementation and verification pending |
| Decision date | 19 December 2026 |
| Parent architecture | [RAG-DESIGN.md](RAG-DESIGN.md), particularly D2.3, D4.2, D5.2, §9.2 and AC7/AC9/AC10 |
| Implementation context | RAG-03 maintenance and RAG-05 MCP service; follow-up to the RAG-05 project-lead review |
| Authority | Detailed source of truth for RAG lock management; supersedes prior lock-expiry and automatic stale-lock-recovery behaviour |

## 1. Objective and motivation

The RAG service and database maintenance are intentionally separate processes. Researchers use the read-only MCP server; administrators manually start and stop the service and initiate database maintenance. PoC 1 accepts downtime during maintenance rather than supporting simultaneous serving and modification.

The lock mechanism enforces this boundary in software. It is a per-bundle coordination mechanism, not an MCP connection, session timeout, authentication feature, or a general-purpose database security layer.

RAG-05 implemented automatic exclusive lock acquisition and release, but the review identified two weaknesses in automatic recovery:

- The existing one-hour age threshold for maintenance locks can cause a still-running maintenance operation to lose its lock, permitting a server or another maintenance process to start against the same database.
- Multiple contenders recovering the same stale lock can race: one may remove a lock that another process has just acquired, defeating mutual exclusion.

**Approved principle: automated observation, administrator-controlled intervention.** Preserve automatic lock handling during ordinary operation; remove automatic stale-lock removal entirely. Prefer temporary unavailability to unsafe database access.

## 2. Lock model and normal lifecycle

### 2.1 Per-instance exclusive lock

Retain the existing per-bundle lock-file mechanism (`.haai-maintenance.lock` at the bundle root). Every independent RAG instance has its own lock; no shared global lock, database or coordination service is required.

- **Acquire:** reserve access by creating the lock atomically. Concurrent attempts to acquire the same lock must not both succeed.
- **Hold:** keep the lock for the whole protected operation or service lifetime.
- **Release:** remove the lock belonging to the completing process on normal exit, graceful shutdown or handled failure.
- **Stale lock:** a leftover lock whose original owning process is no longer running. Its existence still blocks acquisition until explicit administrator recovery.

The lock is a cooperative HAAI mechanism, not a physical restriction on arbitrary programs accessing ChromaDB. All HAAI serving and mutating operations must participate. No administrator should remove or replace a bundle or its lock while an operation is using it.

### 2.2 Protected operations

| Operation | Acquisition | Release |
| --- | --- | --- |
| MCP `serve` | Before database readiness validation and service startup | On graceful stop or handled startup/runtime failure |
| `build`, `sync`, `rebuild`, `adopt` | Before protected database changes | On completion or handled failure |
| Read-only lock diagnostics and status | No exclusive acquisition or lock modification merely to inspect lock state | Not applicable |

A serving process holds the lock once for its entire lifetime, not once per researcher query. Multiple requests may be handled by the same running service. The lock prevents starting another same-bundle service or mutating operation, and prevents service startup during maintenance. It does not coordinate other independent bundles.

| Existing lock | Start same-bundle server | Start same-bundle maintenance |
| --- | --- | --- |
| Absent | May acquire atomically and proceed after normal validation | May acquire atomically and proceed |
| Present (any owner or diagnosis) | Refuse | Refuse |

The administrator does not need separate manual lock/unlock steps during ordinary operations. Normal automated acquire/release is retained specifically to avoid human error; exceptional recovery alone requires manual intervention.

## 3. Stale-lock policy

### 3.1 How stale locks arise

Graceful service shutdown, a completed maintenance command, and handled errors should release their own lock. A hard process kill, host crash, interrupted Slurm job or PRACE login-pod recreation can leave a lock behind, particularly because the knowledge bundle and lock may be stored on persistent shared storage.

### 3.2 No automatic stale-lock removal

The existence of a lock must block conflicting acquisition regardless of its age, content, owner or diagnostic state.

- Remove the one-hour expiry rule and any other time-based eviction, for both serving and maintenance locks (including legacy payloads).
- Remove automatic lock breaking based on PID, process-start metadata, hostname or any other inferred liveness.
- No lease renewal, automatic cleanup, background recovery daemon or force-acquire path.
- An unreadable, malformed or legacy lock is not permission to proceed. Fail closed and provide administrator guidance.
- Ordinary release must only remove the lock held by the completing operation, never another operation's lock.

A confirmed dead owner does not authorize the software to remove the lock automatically. Inspection is allowed to be intelligent; recovery must be intentional.

## 4. Read-only lock diagnostics

Provide a reusable diagnostic function/module, independent of the CLI presentation and any future dashboard. It must inspect the bundle's lock and return a structured report without mutating the lock, database, manifest or configuration.

Reuse the currently available owner metadata where appropriate: lock kind, command, hostname, PID, process-start identity and acquisition time. Report missing or unreadable metadata explicitly. The exact data representation is an implementation detail.

| Diagnostic state | Meaning | Required behaviour |
| --- | --- | --- |
| Unlocked | Lock absent at inspection time | Report available for normal atomic acquisition; not a reservation or proof of database readiness |
| Active | Recorded original owner can be reliably confirmed to be running | Report owner and refuse conflicting operations |
| Stale | Original owner can be reliably confirmed no longer running | Report recovery required; keep lock in place |
| Unknown | Cannot establish owner identity or liveness reliably | Report uncertainty and require administrator investigation; keep lock in place |

The diagnostic must distinguish the original process from a different process reusing its PID. Hostnames alone are insufficient when PID namespaces differ; a process inspection from the login pod is not automatically valid for a compute node or a previous pod incarnation. A permission failure, inaccessible host, ambiguous metadata, or unreliable process identity must produce Unknown rather than Stale. Acquisition time is useful context only, never evidence of death.

Diagnostics are a snapshot, not an authorization token: the state can change after inspection. An administrator must not treat an old diagnosis as proof that recovery remains safe.

## 5. Administrator CLI and manual recovery

Expose the following capabilities through the existing `haai-rag` CLI. The names are the agreed proposed interface; ordinary CLI syntax and formatting may be finalized during implementation.

```bash
haai-rag check-lock --bundle ./gaas-rag
haai-rag check-lock --bundle ./gaas-rag --json
haai-rag status --bundle ./gaas-rag
haai-rag release-lock --bundle ./gaas-rag
```

### 5.1 check-lock and status

- Show instance, diagnostic state, owner kind/command, recorded host/PID/start time, whether identity/liveness was verified, and recommended next action.
- Integrate the same diagnosis into existing `status`. Do not hide an existing lock merely because it is old.
- Provide human-readable and structured machine-readable output (JSON) so that a future dashboard can reuse the same diagnostic logic.
- Keep inspection read-only and independent of embedding or model initialization.

### 5.2 release-lock

This is an explicit administrator recovery operation, not part of the normal start/stop or maintenance sequence.

1. Inspect current lock diagnostics and owner metadata.
2. Verify that the original operation is no longer running, including inspection on the relevant host or checking Slurm job state where applicable.
3. Ensure no serving or maintenance process is accessing the bundle, and prevent other launches or recovery attempts during manual recovery.
4. Request explicit administrator confirmation for recovery; recheck the lock and refuse if the owner is demonstrably active or the inspected lock has changed.
5. Remove only the intended stale lock, report the outcome, and leave the database, documents, manifest and configuration untouched.
6. Validate the knowledge state. If a crashed maintenance operation may have left inconsistent state, use existing status/maintenance recovery procedures before starting the server. Removing a lock is not database recovery or proof of readiness.

Do not provide a bypass for a verified active owner. For Unknown, the administrator must independently establish that the bundle is idle before confirming recovery; if that cannot be established, leave the lock in place. Recovery must be coordinated so that competing recovery attempts or a newly acquired lock cannot be accidentally removed. Exact synchronization/identity-check mechanics remain implementation decisions; a prior read followed by an unchecked unlink is not sufficient. Do not reintroduce automatic lock recovery while implementing this command.

## 6. Operational reporting and dashboard compatibility

Report the lock diagnosis or acquisition outcome at relevant administrator lifecycle events using the reusable diagnostic interface:

| Event | Expected reporting |
| --- | --- |
| Attempt to start MCP service | Lock state, acquisition/conflict outcome and startup readiness |
| Stop MCP service | Shutdown and normal release outcome |
| Attempt to begin maintenance | Lock state and acquisition/conflict outcome |
| End maintenance | Operation result and normal release outcome, or failure/recovery guidance |
| Explicit status/check-lock request | Current diagnostic report |
| Explicit release-lock request | Recovery outcome or refusal |

An administrator should be able to see failures and recovery instructions without parsing internal Python exceptions. Use structured data suitable for future programmatic consumption rather than tying diagnostic logic to terminal output.

The project lead approved a lightweight read-only administrator dashboard for RAG-06 in [RAG-DASHBOARD-DESIGN.md](RAG-DASHBOARD-DESIGN.md). The CLI and dashboard consume the same underlying diagnostics; no duplicated lock-recovery decision logic. The dashboard neither acquires nor releases locks, changes knowledge state, nor performs recovery; all controls remain CLI-only. No change to the RAG-05 lock policy.

The desired future behaviour is to report locks following a cluster restart as well. A stopped user-space package cannot observe such an event independently. Actual cluster startup hooks, persistent monitoring, automatic service restart or deployment integration require separate authorization and hosting decisions with HPCC. Until then, an administrator can use the CLI after login/pod recreation, and every subsequent serve or maintenance attempt reports its lock state. Do not install background services or modify cluster infrastructure for this design.

## 7. Verification expectations

The later implementation task must specify executable tests. At minimum, verification should establish the following design behaviours:

- Ordinary acquisition is atomic; same-bundle serving and maintenance exclude one another, and separate bundles remain independent.
- An active or old lock (including an aged maintenance lock), stale lock, Unknown lock or malformed/legacy payload is never automatically removed by either normal operation or diagnostics.
- Normal completion, graceful shutdown and handled failure release only the owner's lock; a hard crash leaves the lock in place and conflicting operations refuse to proceed.
- Diagnostics identify active, stale, unlocked and uncertain situations without mutations; PID reuse and host/namespace uncertainty are handled conservatively.
- Explicit recovery refuses known active owners and changed locks; safe administrator recovery of a confirmed idle bundle works without deleting or modifying knowledge state. Concurrent recovery/acquisition cannot remove a newly acquired lock.
- The normal stop → maintain → validate → restart workflow and existing rollback, ownership, readiness and MCP protocol regressions continue to pass.
- CLI human-readable and structured reports are consistent; lock inspection and recovery remain administrator-side capabilities, never MCP tools.

Use the established GitHub-first development workflow and bounded, authorized PRACE testing when assigned. This document establishes design requirements only, not a test report or authorization to deploy.

## 8. Scope and decision summary

| Design decision | PoC 1 policy |
| --- | --- |
| Normal lock acquisition/release | Automatic within administrator-triggered operations |
| Lock lifetime | Entire service or maintenance operation; no expiry |
| Stale-lock detection | Read-only, advisory diagnosis |
| Stale-lock recovery | Explicit administrator intervention only |
| Indeterminate lock state | Fail closed |
| CLI | check-lock, release-lock, existing status integration; structured output |
| Lifecycle reporting | Report during service and maintenance operations |
| Dashboard | Reuse structured diagnostics in the RAG-06 read-only dashboard; no dashboard lock acquisition/release or recovery (see RAG-DASHBOARD-DESIGN.md) |
| Restart hooks / persistent hosting | Deferred pending deployment policy and senior approval |
| Intelligent automatic recovery | Deferred to a future PoC if operational evidence justifies it |

This design does not alter the ingestion pipeline, embedding model, storage backend, retrieval contract, unified per-bundle configuration, researcher MCP interface or independent cluster-instance architecture. The implementation agent must preserve those approved decisions.
