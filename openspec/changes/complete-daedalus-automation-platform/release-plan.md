# Release gates

1. Finish the successor engineering checklist and update the per-operation matrix with reproducible synthetic evidence.
2. Run the entire offline suite and hosted CI on the exact candidate. No production credentials in CI.
3. Verify telemetry migration/retention/rollback and legacy compatibility on synthetic state; follow supported staged configuration.
4. Keep real game mutations and any unperformed human-only acceptance separate. Create durable owner-assigned issues and retain approval gates per AGENTS.md.
5. Select the next version under repository policy; follow docs/BETA-RELEASE.md, obtain required approvals, reconcile final canonical deltas, and merge through protected CI.
6. Deploy the approved matching backend and web revision, build and publish a direct DMG, verify checksum/signature/startup and approved read-only health/recovery. Do not publish an old installer or claim unobserved outcomes.
