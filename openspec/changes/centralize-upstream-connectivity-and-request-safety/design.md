# Design

## Authority
The owner runtime, not the clients, owns a bounded, scoped availability record. Extend the existing lifecycle read model rather than create another independent source of truth. Distinguish transport failure, provider denial/restriction, unknown evidence and observed availability. A successful transport check never establishes account authentication or permission. Do not infer an IP ban from a timeout.

## Suspension-first behavior
Treat circuit opening as a protective stop. On shared unavailability or inconclusive evidence, suspend new upstream-dependent dispatch for the affected scope and stop further attempts in the active batch. Local status reads remain available. An ambiguous result must not be reported as an authentication failure or lead to credential replacement. A known provider restriction overrides all automatic reconnect, manual retry and batch controls. For uncertain restriction scope, suspend more broadly rather than try other accounts or endpoints.

No automatic half-open login or recovery trials. Do not probe to discover a provider's enforcement threshold or use periodic retries to determine when a restriction has expired. Resume only after the operator has resolved the issue through supported channels and confirmed authorization; normal exact-identity and reviewed-operation requirements still apply. An old pending batch is not replayed. Existing uncertain effects require reconciliation. A new explicitly authorized request is required.

## Persistence and projection
Reuse the existing private owner state store for suspension records and revision ordering. Preserve suspension across owner and facade restarts, stale observations, UI reconnects and older clients. If storage or state cannot be trusted, fail closed. Avoid raw errors, endpoint responses, credentials and private account metadata in new diagnostics. Use fixed reason categories and observation freshness. API liveness is independent of external availability.

The desktop and web render the same scoped status: unavailable or restricted, suspended batch, unknown authentication where verification is absent, and preserved last-known history labeled as such. Repeated status refreshes must not perform upstream requests. Existing verified warehouse data can remain visible with its freshness and coverage.

## Compatibility
Reconcile canonical automatic saved-worker recovery and grace-period requirements: suspension overrides automatic retries and early resume. Do not change vendored game request behavior. No new dependencies are proposed. Retain current authentication boundaries and existing audit/receipt policies.

## Verification
Use fake transport failures, fake provider denials and synthetic accounts only. Test 11 accounts sharing a failure scope, simultaneous clients, stale events, restarts, permission denial, cancellation, unknown outcomes, and preservation of unrelated observations. Assert zero additional upstream operations after suspension, zero browser launches for skipped work, and no automatic resume or replay. Test backward compatibility and independent API liveness.
