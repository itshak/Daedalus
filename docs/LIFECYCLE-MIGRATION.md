# Staged owner/API migration and rollback

**Do not execute against production until release gates and owner approval.**
The current monolithic service remains the supported default until that point.

## Compatibility matrix

| Configuration | Facade restart | Worker/runtime update | Lifecycle display |
|---|---|---|---|
| Existing monolithic owner | Restarts runtime | Maintenance | Legacy |
| New owner, shadow off | Separate transport possible | Maintenance | Legacy |
| New owner, shadow on | Separate transport possible | Maintenance | v1, unknown until verified |
| New clients, old server | Existing behavior | Existing behavior | Legacy fallback |
| Old clients, new server | Existing behavior | Existing behavior | Legacy fields retained |
| Windows local | Monolithic fallback | Maintenance | Shadow where supported; Unix facade unavailable |

## Prepare and validate offline

1. Record exact Git revisions and artifact hashes for both components; required
   CI, packaging, source scan and strict OpenSpec must pass. Preserve existing
   policy, receipt, state and protected-provider paths. Do not export any
   credentials or private account metadata.
2. Stage distinct immutable owner and API installations. Start a synthetic
   owner on a temporary private Unix socket and an independent facade.
   Exercise authenticated read-only and approved synthetic writes, stop/start
   only the facade, simulate worker crash, delayed or lost response, and
   interrupted rollout. Verify owner/worker continuity and no replay.
3. Back up state using a consistent SQLite backup mechanism under the authorized
   service owner, with private permissions and owner-controlled retention;
   validate schema migrations against synthetic fixtures. The additive tables
   are compatible with prior schema-v2 code, but old code does not record the
   new observations/history; never present an old observation as current.
4. Review actual unit user/group and protected provider configuration. Templates
   default to user daedalus: replace both User/Group with the designated service
   identity (currently installed service metadata reports debian). Retain the
   existing approved authentication flags and protected provider, and configure
   the existing API token only in the owner, never in the facade. Use an
   owner-only environment file outside the repository; no passwords or tokens
   in command lines, docs, or logs. No port exposure changes. Validate unit
   syntax with systemd-analyze verify in staging.

## Cutover (requires explicit maintenance approval)

- Capture authorized read-only operational status before any restart. Record
  unknown or unavailable accounts without logging identities or private data.
- Stop the old owner exactly once during the maintenance window; confirm its
  worker process group has stopped before starting a new owner. Never start
  overlapping owners. Retain current deployment artifacts and journal backups.
- Start the staged owner with the preserved opt-ins and private socket; only
  enable --lifecycle-shadow after verified offline checks. Start the facade
  independently on the old loopback API port. Do not alter ingress auth.
- Compare legacy and versioned status read-only; distinguish responsive facade,
  owner reachability, process state and independent authentication. Unknown,
  identity mismatch or unavailable accounts block operational acceptance.
  Human-assisted authentication remains the existing supported path.
- Stop/start or switch only the API facade release root; compare owner and
  worker continuity through authorized read-only observations. Do not run
  real gameplay tasks to prove deployment health.

## Rollback

For a facade failure, restore the prior facade artifact or stop the facade;
do not restart the owner. No write may be automatically repeated after a lost
reply. For an owner/runtime failure, block new dispatch, obtain maintenance
approval, stop and verify the new owner/cgroup stopped, and restore the prior
installation and configuration. Preserve the latest durable receipt and policy
journal; do not replace it with a stale snapshot to make recovery look healthy.
Use backups only under a reviewed data-reconciliation plan. Restart the old
monolithic service only after the new owner is stopped. Recheck readiness and
record all unavailable accounts; owner acceptance remains a separate gate.
