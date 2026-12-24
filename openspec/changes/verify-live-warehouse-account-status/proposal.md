# Change: Verify live warehouse account status

## Why
Worker presence and empty responses must not be interpreted as live authentication or fresh warehouse data.

## What Changes
- Independently attest the current game session before accepting an account warehouse report.
- Exclude empty or mismatched snapshots and distinguish partial reports.
- Reuse the upstream existing-session validation action; never launch a new login from a status probe.
- Give the web account inventory a bounded request budget that allows sequential attestation across multiple accounts without relaxing the existing authorization boundary.

## Impact
- Affected specs: warehouse-monitoring
- Affected code: controller API, IPC adapter, desktop and web report consumers.
