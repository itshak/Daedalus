## Why

An approved warehouse fill was rejected while an independent wine distribution was running on the same account. Execution exclusion is required for safe transport accounting, but submission should persist the reviewed intent instead of failing.

## What Changes

- Durable, account-identity-bound scheduling for reviewed transport and production conflict lanes.
- Automatic dispatch when the lane is free and the existing worker and reconciliation prerequisites permit it; preserve the approved configuration and idempotency key.
- Queue receipts and cancellation in the versioned API and web Activity. No gameplay engine changes.
- Preserve uncertainty fences, never automatically replay a dispatch, and do not automatically interrupt existing tasks.
