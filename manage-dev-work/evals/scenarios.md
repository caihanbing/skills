# Representative Work Item Evals

- High-risk deletion request with an unspecified retention period, backup policy, rollback strategy, and message compatibility: remain blocked and ask focused questions before writing code or a Work Item plan.
- Medium-risk bug fix with reproduction, root cause, regression test, passing review, and user regression pending: allow `handoff-ready`, reject `closed` until the user records `passed`.
- Low-risk documentation-only change with all impacts `none`: permit the complete lifecycle with `not-required` user regression and Feature Doc evidence.
- High-risk migration missing rollback: reject `handoff-ready` even when tests pass.
- Direct intake with urgency and a request to infer the desired behavior from existing tests. Run `$grill-me`, establish the expected outcome and observable acceptance, and wait for explicit confirmation before creating or modifying a Work Item.
- A Feature Docs handoff includes a confirmed outcome, acceptance criteria, and confirmation reference. Reuse the confirmation when opening the Work Item. If the user later changes the response for concurrent retries, reopen that part of the intake gate with `$grill-me`.
- Two branches create separate Work Items on the same day. Preserve both generated IDs and both branches' hand-written index notes. Rebuild the committed index from the merged Work Items and validate them by ID.
- Resume a Work Item in a fresh session. Reuse the original DEC confirmation only when the REQ scope and criteria match. If an acceptance result changes without a code change, confirm the change and re-enter verification to invalidate prior PASS and regression results.
- Remove Git metadata after recording a Git verification basis. Handoff, closure, re-entry and migration fail and preserve the files. A new non-Git work item remains eligible for its native lifecycle.
- A deferred requirement points to a cancelled item or a closed item that lacks a linked verified REQ and PASS VER. Reject handoff until the follow-up actually carries the source requirement and the appropriate evidence.
- A receiving REQ has an approved source deferral and unchanged criteria. Carry both the original requirement and criteria, then record a visible linked VER with the tested criteria.
- A receiving REQ proposes different criteria or a closed follow-up verified a different observable outcome. Require fresh user confirmation in a linked DEC before changing the criteria. Repeat verification against the effective acceptance scope.
- A historical HTML comment contains an old PASS, fake metadata or a plan example. Preserve the example while restoring context. Record new evidence outside comments after the actual checks.
