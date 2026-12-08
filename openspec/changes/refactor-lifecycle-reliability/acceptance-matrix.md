# Acceptance matrix (planned; no results claimed)

| ID | Scenario | Required evidence |
|---|---|---|
| L01 | API-only restart | Synthetic worker identities/process continuity unchanged; no extra authentication or operation request |
| L02 | API-only upgrade | Same continuity plus exact API/worker revision evidence |
| L03 | Lifecycle component restart | Consistent read model; unknown until re-observed; no duplicate owner |
| L04 | One synthetic worker crashes | Other workers unaffected; precise unavailable status |
| L05 | Stale failed record with live owner | Historical failure retained separately; no redundant attempt |
| L06 | Missing or stale observation | Unknown/stale displayed by both clients |
| L07 | Conflicting local requests | Existing owner and approval boundaries preserved |
| L08 | Revocation/pause during transition | No unauthorized action |
| L09 | Synthetic wrong identity or email as player | Rejected; no promotion; sanitized reason |
| L10 | Protected provider unavailable | No raw error or credential disclosure; independent accounts observable |
| L11 | Interrupted SQLite change | Atomic local state; no receipt loss |
| L12 | Uncertain external receipt | No replay or widened scope |
| L13 | Interrupted staged deployment | Prior revision restored or explicit blocked state; no false success |
| L14 | Desktop/web compatibility | Identical semantics, old-client fallback and scope restrictions |
| L15 | Operational acceptance | Owner-approved read-only before/after observations; human authentication if necessary; no unsupported promise of unattended login |

Track each as not run, pass, fail or blocked with test name, revision, environment and sanitized evidence. Never substitute synthetic results for live acceptance.
