# Work Item Workflow

Use `intake → clarified → planned → implementing → verifying → handoff-ready → closed`.

`blocked`, `cancelled`, and `rolled-back` are exceptional states. A failed verification or review returns the item to `implementing`.

| Transition | Blocking gate |
| --- | --- |
| `clarified` | The user explicitly confirmed the expected behavior and acceptance criteria through the intake gate. No `BLOCKER` decision remains. |
| `planned` | Scope, at least one requirement and acceptance criterion, and all impact dimensions are resolved. |
| `implementing` | A concrete, well-formed plan exists; unchecked items are allowed. |
| `verifying` | All retained plan items are complete. Deferred scope is tracked through the existing requirement, decision and follow-up Work Item records. |
| `handoff-ready` | Verification evidence is current, deferred requirements trace to valid follow-ups, the risk-based review and release gates pass, and the regression handoff has a valid result value. |
| `closed` | User regression is passed or not required, durable Feature knowledge is recorded, and associated Feature Docs pass canonical validation. |

Treat `OPEN` as non-blocking only when it is unrelated to the next transition. Elevate the risk rather than suppress a material uncertainty.

The user confirmation gate is enforced by the Skill. The CLI validates recorded structure and transition requirements. Carry forward the confirmation reference, approved scope and acceptance criteria for the same requirements when restoring or transferring work. Return to `implementing` and re-enter `verifying` after an acceptance change to clear the previous results.
