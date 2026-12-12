# Change: Centralize upstream connectivity and request safety

## Why
The owner-reported incident showed 11 consecutive native login-start failures, each taking approximately three seconds. Independent host diagnostics established DNS resolution, outbound TCP SYN packets and no TCP handshake response from the game-world endpoint. The lobby remained reachable. Neither provider throttling nor an IP restriction was established. Existing per-attempt preflight checks did not prevent redundant requests during the shared outage.

## What changes
- Establish one authoritative upstream availability and suspension decision in the owner runtime, shared by desktop, web and recovery policy.
- Suspend affected batch work on an unavailable or inconclusive upstream route. Do not continue cycling accounts or opening browsers.
- Treat provider access denial, rate limiting and challenges as stop conditions, not opportunities to optimize retry timing. Require resolution through supported provider channels before any further authorized activity.
- Expose honest availability, suspension and account authentication states independently.
- Preserve previously verified state, durable receipts, account leases and exact identity checks. Never replay interrupted external effects.

## Impact
Account sessions, controller API, desktop, web, security boundaries and lifecycle reconciliation. Reconcile the existing lifecycle reliability change and saved-worker retry requirements; suspension takes precedence over prior retry settings and operator resume controls.

## Non-goals
No anti-spam evasion, source-IP changes, proxy routing, rotating identities, request timing optimization for detection avoidance, automatic authentication resumption after a restriction, new game networking, credential access or expansion of automated operations. No live game tests in CI. No claim that the incident was a provider ban.
