# Tasks monitor — v0.2.0 engineering

This is an observational, read-only monitor of managed work. It is not another scheduler. The opt-in controller flag is `--task-telemetry PATH`; use a separate owner-only directory and database. Do not point it at the authority or recovery database. Older backends expose the existing receipt/diagnostic views. Turning the flag off disables observation, not game automation.

## Identity, evidence and coverage

The exact operation inventory is in [task-telemetry-coverage.json](task-telemetry-coverage.json), generated from the reviewed operation manifest and telemetry metric definitions. Domain events are accepted only at audited upstream execution boundaries. Other managed operations are lifecycle-only, and unsupported operations explicitly unavailable. No new game reads, retry logic or execution capability is added.

Example (synthetic): a warehouse fill may report three accepted shipments and two verified incoming chunks. This is not three deliveries. A reviewed construction start is distinct from a subsequently observed level. A recruitment queue acknowledgement is not an observed trained unit. Unsupported completion and cost metrics stay unknown. Active execution state requires a recent engine observation; receipt status remains independently visible.

The original request ID survives queued dispatch; recovery uses the authoritative desired-job ID and epoch. Conflicting bindings are rejected, not inferred. Sequence gaps, dropped slots, unavailable workers and unclean observer shutdown are visible as partial/degraded observations. Matched monotonic boundaries supply wait and run durations; interrupted waits do not produce invented completion times.

## Storage, migration and rollback

Schema v2 adds execution runs, typed events, health and retention checkpoints to the isolated receipt-only journal. Migration is transactional and a v1 backup is retained. Existing foreign databases are rejected. Retain owner-only permissions on the file and directory. Terminal detail is pruned at 90 days with deterministic replay checkpoints; active runs retain evidence until terminal. The combined receipt/domain event quota is 100,000 per account, including previous identities. Quota exhaustion reports degradation and never changes dispatch. Default rollup expiry is 365 days for conclusively terminal, unbound tasks; desired-job bindings are conservatively retained. Constructor-level retention parameters are bounded and configurable. CLI options `--telemetry-detail-days`, `--telemetry-rollup-days` and `--telemetry-event-limit` allow bounded overrides. Synthetic process-exit tests verify atomic domain event/projection updates immediately before insert, before projection update, before commit and after commit; disk-full and interrupted migration tests verify rollback. Capacity on the production host must be reviewed before enabling.

To roll back, stop observation using the feature flag and keep the private journal for investigation; do not restore it over controller/recovery state. Never use telemetry to retry or reconcile a mutation. Authoritative queue and task controls remain in the existing clients.

## Verification

The focused offline suite exercises receipt identity, queue transitions, migration, recovery binding, upstream warehouse multi-load acceptance, recruitment boundaries, deterministic replay, retention and scoped cursors. Synthetic browser coverage includes authenticated viewer access, revocation, cross-account response rejection, absence of secret storage, keyboard navigation, and Russian mobile rendering in dark mode. Native tests cover detail and export in compact and normal windows in both themes. End-to-end IPC, controller, HTTP and native DTO tests use only loopback synthetic fixtures. Full CI, approved staging and owner acceptance remain separate gates; no live game activity or release is claimed.

Accepted resource throughput uses the sum of completed, gap-free observed run durations (milliseconds), not wall time or delivered cargo. Active time means observed run time less paired observed waits, not independently verified game-active time. Inter-run gaps are not confirmed disconnection; disconnected duration remains unknown without a verified interval. Construction costs and trained units remain unknown where the existing upstream boundary only observes an accepted request. The detailed event timeline retains the building slot, level and recruitment batch/unit IDs.

## Client refresh and failure boundaries

Same-scope manual refresh no longer clears the native table before a response.
A successfully authenticated, validated group response may explicitly mark
an account's telemetry unavailable. Both clients retain only that account's
previous observations, visibly label them stale, exclude them from current
summary counts, and disable partial CSV export and stale detail/pagination
requests. A rejected, malformed or otherwise unverified group response is
not evidence of authorized temporary unavailability; old rows for that group
are discarded. Scope changes invalidate old requests and results. Native
pagination releases the polling guard on both completion and failure; queued
controls continue to use the authoritative scheduler rather than telemetry.

The separate native technical receipt view also offers recent receipts
for all selected accounts (2–32 accounts, up to ten receipts per account).
It is independent of the telemetry flag and uses existing authenticated
receipt reads. A partial response identifies unavailable accounts and
disables CSV export. An authorization rejection clears all group results.
Select an individual account for older pages; the combined snapshot is
not a complete audit or proof of actual execution.
