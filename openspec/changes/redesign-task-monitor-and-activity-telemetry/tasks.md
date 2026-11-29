# Implementation checklist — v0.2.0 (in progress)

## 1. Audit and contract
- [x] Inventory every actual registry operation, upstream execution/wait/response boundary, existing receipts and supported observations; map metric definitions and explicit unavailable reasons in a machine-readable coverage manifest.
- [x] Review identity, evidence semantics, status model, time accounting, proposed retention and security threat model; add ADR for telemetry-only separation and compatibility.
- [x] Design web/native responsive layouts and localization keys; document examples as synthetic, not actual activity.

## 2. Backend foundation
- [x] Initial isolated receipt-telemetry journal prototype: identity-bound private SQLite schema, atomic receipt observations, duplicate suppression, terminal transition checks, bounded event pages, fail-closed quota/schema checks and exact operation coverage inventory. Five focused synthetic tests and Ruff passed. Initially isolated; subsequent slice connects manual and queued receipts to the controller and read-only API. Schema v2 now includes domain events, recovery bindings, retention checkpoints and durable loss reporting.
- [x] Observe manual and queued dispatch receipt transitions, explicit cancellation and the original queued-to-dispatch identity with a bounded nonblocking handoff, explicit in-process degradation, and opt-in GET collection/detail. Verify synthetic queue, failure and API isolation tests.
- [x] Finish persistent queue integration: live ordering/position projection and reconciliation of scheduler rejection/acknowledgment, gap persistence, recovery job binding and cross-client controls. Reuse existing scheduler authority.
- [x] Implement private versioned logical task/run/event/projection schema, additive migrations, backups, quota/retention checkpoints and rollback; test disk full, corruption, interrupted migrations and pruned histories.
- [x] Integrate reviewed launch/registration/stop and recovery bindings without changing authorization or replay policy; preserve logical identity across safe runs; fence stale epochs and conflicting identities.
- [x] Implement bounded typed observation ingestion, sequence deduplication and gap handling; test concurrent duplicate events, crash at every commit boundary, lost IPC and invalid payloads.
- [x] Implement evidence-aware metric and duration projection, deterministic rebuild, partial/unknown states, monotonic time and restart accounting; ensure failure cannot block or repeat engine dispatch.
- [x] Implement scoped GET endpoints, bounded aggregate summaries, BFF allowlists, capability negotiation, pagination/filter validation, export safety, role/revocation/isolation and no-secret tests.

## 3. Domain instrumentation
- [x] Warehouse fill and transport: route/resource/ship correlation, wait transitions, verified dispatch counts and quantity, explicit delivery unknown; use existing IkaBot helpers and receipts; reproduce multi-shipment test with synthetic game responses.
- [x] Construction and recruitment: accepted vs completed, targets, per-building/per-unit batches, queue wait, observed resource costs; synthetic multi-round/recovery tests.
- [x] Remaining supported operations: implement audited metrics per registry coverage, lifecycle-only or explicit unavailable where evidence missing; prove exact registry coverage.
- [x] Verify upstream parity, no new gameplay requests or loops, no telemetry-driven retries, no broadened remote operation capability.

## 4. Clients
- [x] Web Tasks navigation, scoped filters, summaries, cards/table, detail and expandable timeline, stats/config/runs/receipts, refresh/cursor/export, partial/unavailable states, responsive EN/RU dark/light and keyboard tests.
- [x] Native Qt/Fluent Tasks monitor and detail parity with shared API, compact and normal desktop sizes, theme/accessibility, native localization policy.
- [x] Preserve existing task-control/reconciliation actions and old backend compatibility; relocate existing world reports and technical receipt views without loss.
- [x] Synthetic end-to-end UI/BFF/controller/IPC/journal tests; screenshots and accessibility QA; verify no sensitive persistent browser storage.

## 5. Release
- [ ] Full offline Python/engine/web/native CI, security, packaging and strict OpenSpec; exact-revision tests and source provenance. Document migration, retention, degradation, recovery, compatibility and rollback.
- [ ] Stage with feature flag disabled, test against synthetic state and approved read-only deployment checks; defer real game effects to owner acceptance and explicitly record results.
- [ ] Obtain v0.2.0 approval, align versions, publish/redeploy under existing release policy, archive only verified implementation work; keep manual acceptance separate.


## Development evidence (not release approval)

Sections 1–4 are implemented and verified by focused offline regressions. The
49-operation generated coverage manifest distinguishes 8 partially observed
domains, 25 lifecycle-only and 16 unavailable operations. Unsupported evidence
is explicitly unknown, never inferred; actual delivery, actual costs, trained
completion and disconnection intervals are not claimed from requests or previews.

The synthetic tests include loss and reconciliation of queued receipts, exact
recovery epoch/request bindings, real loopback IPC/API/native DTO round trips,
multi-load shipment and reviewed construction/recruitment boundaries, schema
v1/v2 migration, concurrent duplicates, SQLite full/corrupt state, process exits
before receipt/event insert, before projection update, before and after commit,
bounded cursor/quota/retention and deterministic rebuild. Native theme and
compact/normal layout tests and 142 synthetic Fluent captures completed.
The web suite passed 110 unit tests, six authenticated browser scenarios,
type-check and production build; viewer revocation, cross-account BFF rejection,
EN/RU, dark/light/mobile, keyboard and secret-storage constraints are covered.
Pinned OpenSpec 1.13.0 passed all 12 items. Local Ruff passed. Complete local
Python and vendored-engine runs exceeded the isolated host execution limits;
full GitHub CI on the candidate is required before release approval.

The feature remains disabled by default; the authority/recovery databases
are unchanged by journal rollback. Staging, owner review of production
capacity and live acceptance, version alignment, publication and deployment
are separate outstanding release gates.
