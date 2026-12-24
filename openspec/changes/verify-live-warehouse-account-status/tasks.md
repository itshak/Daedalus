## 1. Implementation and verification
- [x] Add fail-closed game-session and warehouse report validation.
- [x] Reject empty reports and distinguish desktop partial success.
- [ ] Verify complete offline suite and web/desktop regression tests.
- [ ] Verify production account state and deploy tested builds.

## 2. Web account inventory timeout
- [x] Bound the exact read-only account-list route below 120 seconds and retain unrelated request budgets.
- [ ] Verify exact web candidate and authorized live dashboard retrieval before production acceptance.

## 3. Observed refresh and bounded reports
- [x] Add observed-only inventory without game probes; retain live and authorization semantics.
- [x] Poll fresh observations, bound warehouse fetch concurrency, prevent automatic failed-batch retries.
- [ ] Complete offline and hosted tests, owner-approved rollout and live verification.
