# Implementation tasks

## 1. Contract and review
- [ ] 1.1 Inventory all existing upstream-dependent entry points, lifecycle state and retry policy; reconcile active OpenSpec changes.
- [ ] 1.2 Review provider authorization requirements and stop conditions; remove contradictory automatic-resume semantics for suspended scopes.
- [x] 1.3 Define sanitized availability and suspension status, scope and freshness; document compatibility.

## 2. Backend safety
- [ ] 2.1 Establish owner-authoritative fail-closed suspension state using existing persistence and authorization.
- [ ] 2.2 Stop affected batch dispatch after a shared unavailable/unknown result; prevent additional login attempts and redundant probes.
- [ ] 2.3 Ensure provider restriction or challenge cannot be bypassed by recovery policy, retry controls or restart.
- [ ] 2.4 Require supported resolution and explicit authorization before new activity; never replay interrupted batches or ambiguous effects.

## 3. Clients
- [ ] 3.1 Display availability and authentication independently in native desktop and web clients.
- [ ] 3.2 Show suspended batch and skipped-account coverage without implying credential failure.
- [ ] 3.3 Keep local status and prior snapshots readable without generating external requests.

## 4. Verification and release
- [x] 4.1 Add synthetic 11-account shared-outage, concurrency, restart, restriction and no-replay tests.
- [ ] 4.2 Validate legacy API compatibility, safe diagnostics, account isolation and permission boundaries.
- [ ] 4.3 Run full offline Python, engine, web, desktop, package, lint and OpenSpec gates.
- [ ] 4.4 Review and obtain separate approval for production changes; preserve existing state and rollback plan.
- [ ] 4.5 Record actual evidence, update canonical specifications and archive only completed work.
