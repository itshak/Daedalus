# Change: Verify live warehouse account status

## Why
Worker presence and empty responses must not be interpreted as live authentication or fresh warehouse data.

## What Changes
- Independently attest the current game session before accepting an account warehouse report.
- Exclude empty or mismatched snapshots and distinguish partial reports.
- Reuse the upstream existing-session validation action; never launch a new login from a status probe.
- Use the existing fresh authoritative lifecycle projection for observed web inventory; poll only that inexpensive view, preserve the legacy live endpoint, and avoid duplicate game validation.
- Bound warehouse concurrency and per-account timeouts; do not automatically retry failed batches.
- Give the web account inventory a bounded request budget that allows sequential attestation across multiple accounts without relaxing the existing authorization boundary.

## Impact
- Affected specs: warehouse-monitoring
- Affected code: controller API, IPC adapter, desktop and web report consumers.
