## 1. Audit and reproduce
- [x] Inventory every manifest entry and every desktop navigation view; reconcile audit.md with actual capability schema (49 manifest, 47 advertised, 2 auxiliary; 158 synthetic captures).
- [x] Run all existing native/editor/controller tests in a clean offline environment; record results and failures.
- [ ] Exercise each action individually using Qt controls and synthetic backend, including preview/read, valid and invalid inputs and simulated mutation/receipt; record evidence for every audit row.
- [x] Identify installed 0.1.1 and running 0.2.0 backend; record typed draft reproduction and actual failure stage (legacy draft valid; priority preview failed with missing observed current counts; deployed fix passed live). Original malformed 0.1.1 draft not reproduced.
- [x] Capture synthetic macOS before/after screenshots at 900x650 and wide; review keyboard and dark/light (source baseline 34b6d62, 18 before/8 latest after plus earlier 158 after; representative visual and native keyboard search/open/back verification; installed 0.1.1 screenshot deferred).
- [x] Reproduce combined Cocoa stylesheet crash; correct native window lifecycle and add theme/shutdown regression tests.
## 2. Shared shell
- [x] Consolidate search, category chooser, command editor and sticky review footer; preserve deep links and task monitor.
- [x] Implement global scope inheritance and local All/Selected/One selection with per-account/city mapping, exclusions and clear count (existing scope selectors and independent account-owned city forms; optional mappings never copy foreign IDs; complete common-policy mapping is tracked separately).
- [x] Add common field validation and structured sanitized errors; preserve draft and invalidate stale previews (inline local validation, allowlisted backend errors, scoped prerequisite and stale confirmation tests; further operation-specific UX tracked separately).
## 3. Resource workforce
- [x] Replace competing generic resource worker UI with shared resource-first editor and dedicated academy/temple forms.
- [x] Implement exactly two automatic maximum presets, extra-worker constraints and available-only option; retain default donor release, reviewed fallback and shortfall.
- [x] Add typed adapter and regression tests for both legacy and priority draft formats, exact API contract and build compatibility (typed HTTP, worker API, native presets and packaged source compatibility; live acceptance remains separate).
- [x] Verify inventory, preview, readback, protected journal, and reconciliation behavior using synthetic data (existing workforce and worker API regression suites).
## 4. Per-command completion
- [ ] Implement each operation-specific UX improvement in audit.md; no command deemed complete from generic form rendering alone.
- [ ] Implement independently reviewed common policy plus account/city overrides for each applicable command; test nonmatching cities and prerequisites.
- [x] Explicitly classify protected/local/admin/read-only boundaries and explain unsupported execution scope in UI.
## 5. Batch execution and feedback
- [x] Reuse existing preview endpoints and reviewed batch dispatch; add bounded orchestration and exact effective scope (all 29 reviewed command routes covered by two-account mock-transport matrix; independent tickets, no implicit scope reduction).
- [x] Preserve expiration, idempotency, account isolation, queue lanes, recovery and uncertainty fences; show individual receipts and parent summary (controller per-account ledger plus durable device-local parent receipt history; no server-synchronized parent history claimed).
- [x] Test blocked account, explicit exclusions, expired tickets, network loss, stale responses, duplicate click, queue and reconnect (reviewed batch, worker presets, desktop batch history, account scopes, task control and reconnect regressions; live reconnect verified).
- [x] Ensure warehouse table survives unrelated refresh, preserve export format, and verify read-only multi-account reports (synthetic native regression plus actual native combined 65-row report preserved through real account refresh; export format covered offline).
- [x] Reject incomplete production account/city review and recheck approval after modal confirmation; report individual account failures.
## 6. Acceptance
- [ ] Full synthetic GUI/API acceptance matrix with zero unexplained gaps; run pytest, ruff and strict OpenSpec validation.
- [x] Test packaged macOS app and version compatibility against isolated backend; document reproducible evidence (0.2.0 package at 8102828; actual executable smoke, strict code-signature and DMG checksum verification).
- [x] Run approved live read-only checks and explicitly authorized controlled mutation tests, or track deferred owner acceptance without claiming pass (read-only native acceptance recorded; actual game mutations and remaining live checks explicitly deferred in audit).
- [ ] Review with owner before merge/release; archive only after verified implementation and canonical spec reconciliation.
