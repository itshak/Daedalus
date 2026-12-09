# Changelog

## 0.3.0 — lifecycle reliability and independent service lifetime

- Separated local owner runtime (`daedalus serve --owner-socket`) from the independently restartable HTTP API facade (`daedalus gateway`) over a fixed, owner-only POSIX Unix socket, with independent Linux systemd service units (`daedalus-owner.service` and `daedalus-api.service`). Facade-only restarts, upgrades, and rollbacks preserve owner and worker processes; domain handler or owner runtime updates remain explicit maintenance operations (ADR-009).
- Added typed, identity-scoped, generation-fenced lifecycle observations (`lifecycle_observations`, `lifecycle_generations`) and immutable historical recovery-attempt records (`recovery_attempt_history`) as additive SQLite schema-v2 extensions.
- Added distinct read-only `/api/v1/liveness`, `/api/v1/readiness`, `/api/v1/metrics`, and `/api/v1/accounts/{id}/lifecycle` endpoints separating controller responsiveness from independently verified account availability, with bounded sanitized per-component metrics.
- Added client-side freshness decay (`remaining_ttl` + receipt age) in both native desktop and Next.js web clients so stale observations degrade to unknown rather than remaining displayed as current, while preserving previously retrieved warehouse snapshots and legacy API fallback.
- Verified with synthetic subprocess, Hypothesis stateful, fault-injection, real Chromium Playwright browser E2E, and isolated Linux systemd staging restart/stop/upgrade/rollback tests.

## 0.2.0 — coordinated beta candidate

- Durable task monitoring with scoped lifecycle, execution runs, evidence-aware progress and partial/unknown states in web and native clients.
- Isolated opt-in telemetry journal, bounded retention, nonblocking event ingestion and existing recovery/queue authority.
- Reviewed conflicting operations queue durably and preserve original request identities.
- Existing 0.1.2 engineering changes are included:

- One application-wide macOS Keychain master, encrypted scoped local records and isolated helper reuse; legacy migration may require existing ACL approval.
- Exact upstream deployment and empty-market listing forms on protected workers; bounded reads, normal upstream construction waiting and explicit refusal of unsupported legacy mutation paths.
- Reject anonymous provider identities even with operator membership; live invite-only Supabase settings verified.
- Grouped pinned CI dependencies, updated canonical desktop requirements and release documentation.

The proposed release is not published or deployed. Final exact-revision CI, packaging verification and safe rollout gates remain mandatory. Physical Mac, real game and reboot acceptance remain deferred (#60, #124); unsupported protected operations are tracked in #130. Leaked-password protection remains unavailable on the current Supabase Free plan.

## 0.1.1 — coordinated beta

- Unified account scope across web and native clients, including scoped reads and reviewed mutation invalidation.
- Production workforce inventory and resource-priority allocation, with reviewed donor release and verified compensation or uncertainty fencing.
- Restart-safe warehouse fill using bounded original source caps, durable cargo receipts, fresh reconciliation and upstream fleet waiting; legacy/uncertain work remains manual.
- Native saved-cookie workers participate in delayed automatic recovery and authoritative connection/worker indicators refresh in both clients.
- Immutable release tooling supports coordinated later beta versions.

The implementation revision passed 959 offline tests (5 skipped) and all applicable CI checks. Real-game effects, actual browser takeover and physical Mac installation remain deferred to owner acceptance [#124](https://github.com/itshak/Daedalus/issues/124); no stable certification.

## 0.1.0 — first public prerelease

Python, web and macOS application version: `0.1.0`. This is a beta-quality first release, not stable certification. The publication status is authoritative on GitHub Releases.

### Added
- Shared multi-account Python controller, native macOS Fluent application and private Next.js web control center.
- Account-scoped warehouse and military reports, filtering, sorting, exports and printing, with an online-only two-minute warehouse cache.
- Typed reviewed automation editors, independent batch scopes, activity receipts, managed stop, protected administrative views and localization.
- Warehouse account selectors, table, search, and reports display game player names instead of login emails; duplicate names retain world/account disambiguation.
- Compact desktop workspace, six settings sections, improved account/military tables and 142 automated synthetic screenshots covering all 33 operation editors.
- Server-side operator-allowlisted sign-in, bounded gateway bodies and redacted audit metadata.
- Headless-first Mac login, encrypted verified session handoff, default-on delayed recovery and durable safe-job reconciliation including confirmed owned-city fixed cargo.

### Release engineering
- Version-gated Vercel builds: ordinary pushes skip deployment; version increments and explicit manual deployments remain supported.
- Reproducible release staging with exact CI, Mac package provenance and SHA-256 verification; server-only wheel smoke testing.

### Safety and compatibility
- Upstream-first IkaBot request, parser, shipment and fleet-wait reuse.
- Explicit account ownership, reviewed game mutations and no replay of uncertain requests.
- Public synthetic CI; no live credentials or game effects in automated tests.

### Known limitations
- No full upstream option-level or live-game certification; protected local operations remain local. See [beta operation scope](docs/BETA-OPERATION-SCOPE.md) for experimental protected-session paths.
- Hosted Supabase Free does not include leaked-password protection; no plan change is made.
- Preview macOS DMGs are not notarized. Real task effects, game takeover/restoration and physical host reboot await owner acceptance.
- See [engineering status](docs/PROJECT-STATUS.md) and [owner acceptance](docs/V010-OWNER-ACCEPTANCE.md).
