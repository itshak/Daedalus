# ADR 008 — Observational task telemetry

Status: accepted for opt-in development; release acceptance remains separate.

- Scheduler, controller receipts and recovery checkpoints remain authoritative. Telemetry neither schedules, restarts, retries, nor authorizes any game operation.
- Scope is the configured account plus identity digest. Logical ID is the original UUID request; recovery runs require an existing desired-job binding and distinct epoch/request. No guessing identity from operation names.
- Receipt accepted, engine observed running, transport accepted, incoming verified, construction observed, and recruitment queue observed are separate evidence levels. Delivery and actual cost are unknown unless observed. A gap or old registration is not proof of completion.
- Engine hooks wrap existing requests and waits; bounded shared-memory observations are best effort. A nonblocking controller observer journals typed events; sequence loss is durable and visible. Monotonic paired intervals measure waits; wall time does not measure game-active work.
- The journal is private, separate from authority tables, versioned, transactional and scope-bound. Reject unreviewed payloads and private strings. Never persist credentials, raw responses or browser data. Read-only account-scoped endpoints reuse authentication and bounded request validation.
- Default terminal detail retention is 90 days, with checkpointed cumulative projections. Default 365-day rollup expiry applies to conclusively terminal unbound tasks; desired-job bindings are conservatively retained. The combined quota is 100,000 events per account. Capacity measurement and owner review precede enabling the flag. Quota failure must expose degradation, never stop game execution.
- Opt-in only. Older clients and backends retain technical receipts; disabling the flag is rollback without changing authority or replaying requests. Back up the telemetry database before schema migration, never overwrite authority data.
