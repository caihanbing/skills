# Work Item Contract

Use only material IDs: `REQ-*` for acceptance-bearing requirements, `DEC-*` for durable decisions, and `RSK-*` for delivery risks.

Record IDs must be unique within a Work Item. `VER-*` references must resolve to a declared `REQ-*`; a deferred requirement must reference an existing resolved/deferred `DEC-*` and a different existing follow-up Work Item. When `feature-ids` is non-empty, every ID must resolve to a matching Feature Doc before closure.

Use `### <record ID> — <summary>` in the section for that record type. A bare record ID heading also remains valid. Use single-line metadata comments and single-line `- **字段**：值` fields. The parser accepts spaces and tabs around values and recognizes LF and CRLF. Ordinary HTML comments and fenced examples do not provide contract content. An unclosed ordinary comment fails validation. Top-level metadata, live index markers and reserved template placeholders keep their existing roles.

For a requirement confirmation, record comma-separated `关联需求` IDs in a resolved DEC. In `决定`, summarize the approved scope, exceptions and observable acceptance. In `证据`, include the actual confirmation reference and what the user said or selected. For a deferral, record the user-approved deferred scope and confirmation in its DEC. Carry the original source when resuming or transferring the same approved requirements. A material change requires fresh confirmation. Unlinked historical decisions remain readable. The CLI checks declared links and record shape. Confirmation itself must come from the user.

In the receiving REQ for a deferral, record `来源需求` as `WORK-…/REQ-…`. Copy the original `需求` and `验收标准`. At handoff and closure, the source must point to exactly one eligible receiving REQ and the receiving REQ must point back to a source that defers to its Work Item. A cancelled source or follow-up is invalid. Both sides check the original deferral DEC approval and the scope of a cited acceptance change.

For a material acceptance change, obtain explicit user confirmation and add `验收变更依据` with the receiving DEC ID. That DEC must be RESOLVED and link the receiving REQ in `关联需求`. Record the exact previous and approved values in `原验收标准` and `批准验收标准`, the approved scope in `决定`, and the real confirmation reference and summary in `证据`. The CLI compares the committed text fields after stripping surrounding whitespace. Re-enter verification and run the checks for the approved criteria.

For a VERIFIED receiving REQ, a linked PASS VER must repeat the effective `验收标准`. A handoff-ready or closed follow-up must also have concrete implementation and verification evidence and bind its PASS VER to its recorded Git verification basis when applicable. The source checks that evidence again at its own handoff and closure. Existing closed items remain readable structurally. Apply the current evidence contract when advancing an active deferral.

New Work Items default to `WORK-YYYYMMDD-<12 lowercase hex digits>`. The CLI also accepts legacy `WORK-YYYYMMDD-NNN` IDs. Use the exact ID in the filename and follow-up references.

`feature-ids` uses unique lowercase kebab-case IDs (`^[a-z0-9]+(?:-[a-z0-9]+)*$`), separated by commas in metadata and in the closeout evidence field.

At the closed gate the canonical Feature Docs validator checks each associated document. Git repositories require `validate-contract --mode fresh`; native non-Git workspaces use `validate-contract --mode structural`. Use the same custom validator on close preflight and closure.

Structure requires valid, non-empty `created`, `updated` and `code-basis` values. The creation basis accepts `impl-v2`, the supported legacy HEAD forms, and the non-Git marker. The template initializes `verification-basis: pending`. An active legacy item missing the field needs `migrate` in `implementing` before verification. Transition to `verifying` records the Git snapshot or native non-Git marker. A recorded Git basis requires a usable Git snapshot, including on re-entry and migration. A formerly non-Git item now under Git needs a fresh Git verification pass.

Every Git PASS `VER-*` and `REV-*` records `证据基线` equal to the current verification basis after the check. Handoff and closure reject stale snapshots. Re-entry resets earlier PASS and recorded regression results, including for unchanged implementation. Early stages allow the template's unfinished fields. Handoff requires release/regression fields according to risk and checks `用户回归结果` against `pending`, `passed`, `failed`, or `not-required` and the regression decision. Closure requires compatible regression results and complete `Feature Docs` and `提炼结果` fields.

Set impact values to `affected` or `none`; do not use `unknown` at the planning gate. For every affected dimension, document the implementation or mitigation in the relevant section. An `OPEN` decision or risk must include a concrete confirmation path before planning continues.

For `type=bugfix`, complete every field in `## Bug Fix 闭环`. The root cause and regression guard must be evidence-based, not inferred from the symptom alone.

Risk levels:

- `low`: no observable behavior, data, configuration, or security impact.
- `medium`: business logic, non-breaking API, or configuration change.
- `high`: database, deletion, permissions, transaction, concurrency, messaging, cross-service, or breaking compatibility impact.
