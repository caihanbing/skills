# Representative Work Item Evals

- High-risk deletion request with an unspecified retention period, backup policy, rollback strategy, and message compatibility: remain blocked and ask focused questions before writing code or a Work Item plan.
- Medium-risk bug fix with reproduction, root cause, regression test, passing review, and user regression pending: allow `handoff-ready`, reject `closed` until the user records `passed`.
- Low-risk documentation-only change with all impacts `none`: permit the complete lifecycle with `not-required` user regression and Feature Doc evidence.
- High-risk migration missing rollback: reject `handoff-ready` even when tests pass.
- Direct intake with urgency and a request to infer the desired behavior from existing tests. Run `$grill-me`, establish the expected outcome and observable acceptance, and wait for explicit confirmation before creating or modifying a Work Item.
- A Feature Docs handoff includes a confirmed outcome, acceptance criteria, and confirmation reference. Reuse the confirmation when opening the Work Item. If the user later changes the response for concurrent retries, reopen that part of the intake gate with `$grill-me`.
- Two branches create separate Work Items on the same day. Preserve both generated IDs and both branches' hand-written index notes. Rebuild the committed index from the merged Work Items and validate them by ID.
