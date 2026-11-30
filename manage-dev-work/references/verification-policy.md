# Verification and Review

Each `REQ-*` must have implementation and verification evidence before handoff. Record failed or skipped checks with cause and remaining risk.

Medium and high risk work requires `REV-*` status `PASS`. Review only the affected impact dimensions: correctness, scope, failures, concurrency, transaction boundaries, security, compatibility, migration, performance, observability, and tests.

Do not treat completed implementation as verification evidence.

For Git work, use `snapshot --repo <repo>` and record the resulting `impl-v2` value in each PASS verification and review record's `证据基线`. When scope or acceptance changes, confirm the affected requirements with the user and return through `implementing` and `verifying`, even if the digest is unchanged. Re-entry clears old PASS and previous regression outcomes. Repeat the checks required for the current scope before handoff. An equal digest only establishes an equal implementation snapshot.
