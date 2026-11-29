## Design

Use the existing task ledger SQLite database, not a second dispatch authority.
Queued payloads contain only validated server-issued review configuration and a
hashed account identity. The queued receipt and payload are committed together.
The existing controller mutex serializes enqueue, cancellation and dispatch.
Only the scheduler can atomically advance a queued receipt to dispatching,
removing its queued payload in the same transaction. A crash after that
transition remains unresolved, not automatically replayable. Maintain FIFO
within a conflict lane and let unrelated lanes/accounts continue independently.
Use existing worker preflight, account lease, fixed transfer journals and
operation prepare/execute paths. Never renew a preview ticket or recalculate an
approved allocation. A preview's short TTL governs acceptance, not execution.
The persistent queue does not create logins. Recovery and authenticated-worker
availability remain prerequisites; a failed fresh game check must not be
reported as successful dispatch.

The first supported lanes are the known warehouse/transport and production
exclusions. Vacation, generic/unreviewed requests and operations without
audited deferred validation are not silently converted to scheduled mutations.
Cancellation and reordering are possible only before dispatch; priority changes atomically swap adjacent requests within the same account and lane. Existing recovery has priority
over newly queued work where unfinished checkpointed warehouse cargo exists.
