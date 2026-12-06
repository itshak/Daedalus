# Implementation checklist — active successor

Historical checked tasks remain in the archived sources; the 13 transferred tasks below preserve their original wording and track newly verified implementation. No prior evidence establishes final-candidate acceptance.

## T01 — persistent-task-scheduling
- [x] Show queued receipts and cancel in web Activity.

## T02 — persistent-task-scheduling
- [x] Accept queued receipts in native clients and verify regression coverage.

## T03 — persistent-task-scheduling
- [x] Implement queue reordering with atomic priority updates and native queue management.

## T04 — persistent-task-scheduling
- [x] Run full offline suite, strict OpenSpec validation and GitHub CI.

## T05 — persistent-task-scheduling
- [ ] Verify safe live queue acceptance and execution without interrupting existing jobs.

## T06 — redesign-task-monitor-and-activity-telemetry
- [ ] Full offline Python/engine/web/native CI, security, packaging and strict OpenSpec; exact-revision tests and source provenance. Document migration, retention, degradation, recovery, compatibility and rollback.

## T07 — redesign-task-monitor-and-activity-telemetry
- [ ] Stage with feature flag disabled, test against synthetic state and approved read-only deployment checks; defer real game effects to owner acceptance and explicitly record results.

## T08 — redesign-task-monitor-and-activity-telemetry
- [ ] Obtain v0.2.0 approval, align versions, publish/redeploy under existing release policy, archive only verified implementation work; keep manual acceptance separate.

## T09 — simplify-desktop-automation-experience
- [ ] Exercise each action individually using Qt controls and synthetic backend, including preview/read, valid and invalid inputs and simulated mutation/receipt; record evidence for every audit row.

## T10 — simplify-desktop-automation-experience
- [ ] Implement each operation-specific UX improvement in audit.md; no command deemed complete from generic form rendering alone.

## T11 — simplify-desktop-automation-experience
- [ ] Implement independently reviewed common policy plus account/city overrides for each applicable command; test nonmatching cities and prerequisites.

## T12 — simplify-desktop-automation-experience
- [ ] Full synthetic GUI/API acceptance matrix with zero unexplained gaps; run pytest, ruff and strict OpenSpec validation.

## T13 — simplify-desktop-automation-experience
- [ ] Review with owner before merge/release; archive only after verified implementation and canonical spec reconciliation.

## Cross-cutting final verification
- [ ] Verify all 49 entries against the unified acceptance matrix: owned targets, invalid/stale/unavailable inventory, scope, review, cancel, simulated execution and receipt.
- [ ] Verify queue priority, cancellation races, restarts, duplicate requests, stale identity and uncertainty fences; retain the sole scheduler.
- [ ] Verify telemetry evidence semantics, retention/migration, partial and stale refresh, security and compatibility across both clients.
- [ ] Run complete native Cocoa, Python, engine, web unit/typecheck/build/browser, security, package, strict OpenSpec, screenshot/accessibility and exact-revision hosted CI.
- [ ] Record read-only live health, account/worker reconnection, warehouse and production preview, existing tasks, queue and telemetry; record owner-only checks as unperformed in a durable issue.
- [ ] Follow release policy, version alignment, archive verified work, merge approved revision and deploy matching backend/web/DMG; verify checksum and startup.
