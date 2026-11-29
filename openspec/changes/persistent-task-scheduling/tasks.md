## 1. Controller
- [x] Implement durable queue storage and conflict-lane scheduling.
- [x] Bind scheduling and cancellation to account identity and reviewed intent; preserve dispatch uncertainty and recovery fences.
- [x] Verify restart, duplicate request, cancellation and account isolation tests.

## 2. Clients
- [ ] Show queued receipts and cancel in web Activity.
- [ ] Accept queued receipts in native clients and verify regression coverage.
- [ ] Implement queue reordering with atomic priority updates and native queue management.

## 3. Verification
- [ ] Run full offline suite, strict OpenSpec validation and GitHub CI.
- [ ] Verify safe live queue acceptance and execution without interrupting existing jobs.
