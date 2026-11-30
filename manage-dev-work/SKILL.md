---
name: manage-dev-work
description: Use for substantive requirements analysis, feature development, or bug fixes that need a project-local Work Item, risk-based quality gates, requirement-to-verification traceability, release readiness, or cross-session progress recovery. Do not use for pure questions, reading, formatting-only edits, or explicit low-risk trivial changes.
---

# Manage Development Work

Manage the short-lived delivery lifecycle of one development work item. Keep durable system knowledge in Feature Docs; do not turn a Work Item into a second Feature Doc.

For code, UI, or technical visualization work, read [specialist-routing.md](references/specialist-routing.md) and invoke applicable available skills at the relevant stage. Preserve explicit user scope, read-only boundaries and all gates below.

## Confirm a new development request

For a new feature, behavior change, or bug fix, invoke `$grill-me` before creating or changing a Work Item or implementing the request. If the same scope already has explicit user confirmation, continue from that confirmation without invoking `$grill-me` again. `$grill-me` delegates to `grilling`. When the host has no Skill invocation tool, read and follow the `grill-me` entry and its delegated `grilling` instructions directly. Resolve missing skill instructions before proceeding with the request.

1. Inspect the repository and any related Work Item read-only. Use code, tests, and documents to establish actual behavior and constraints. Ask the user to establish the expected behavior, scope, exceptions, and observable acceptance criteria.
2. Follow `grilling` rounds for outstanding decisions. If the request already supplies all material details, summarize the outcome and criteria for explicit confirmation. Wait for confirmation before changing code, tests, or documentation. Treat urgency or a generic request to skip questions as insufficient confirmation.
3. Reuse explicit confirmation for the same scope when routed by `$manage-feature-docs` or resuming a Work Item. If scope changes or new facts make the confirmed outcome ambiguous, run the gate for the affected decisions.

## Start or restore work

1. Resolve the repository root and inspect `docs/work-items/index.md`.
2. Restore a matching open Work Item when one exists. For a confirmed new request, create one with `dev_work.py init` and let the CLI assign its ID. Keep existing IDs and paths.
3. Associate existing stable Feature IDs when known. Do not create a Feature Doc merely because a Work Item exists.
4. Read [workflow.md](references/workflow.md) before transitioning state or applying a gate.
5. Read only the relevant reference for the active mode:
   - requirements, acceptance, impacts, decisions, and risks: [work-item-contract.md](references/work-item-contract.md);
   - verification and review: [verification-policy.md](references/verification-policy.md);
   - release or user regression: [release-handoff.md](references/release-handoff.md).
6. Record confirmed expectations and observable criteria under `## 范围与验收`. In a resolved DEC, link the relevant REQ IDs and record the scope, criteria, actual confirmation reference, and a short summary. For a user-confirmed deferral, record the approved scope and link the follow-up as described in the Work Item contract.
7. Carry both the original requirement and its acceptance criteria into a receiving REQ. If the criteria change, obtain explicit confirmation and use the linked DEC and PASS VER fields in the Work Item contract. Preserve commented history and record fresh evidence as visible fields after actually running the checks.

## Merge concurrent edits

Merge Work Item files first. Preserve both items and their evidence when branches worked on different requests. For edits to the same Work Item, reconcile the decisions and evidence and validate the result at its current workflow gate. Ask the user to resolve conflicting expectations.

For an index conflict, consult both versions (during a Git merge, `git show :2:docs/work-items/index.md` and `git show :3:docs/work-items/index.md`). Retain manual contributions from both branches outside the managed block and reconcile overlapping edits. Leave one correctly ordered pair of managed markers and clear conflict markers. Discard stale generated rows, run `sync-index` against the merged files, and validate the affected Work Items before staging the resolved index.

## Gate rules

- Investigate repository facts first. A material unresolved decision is a `BLOCKER`; ask the user and do not encode an assumption.
- An `OPEN` decision or risk may remain only when it does not affect the current transition; record its owner or confirmation path.
- Use `low`, `medium`, or `high` risk. Elevate rather than downgrade when data, deletion, permissions, transactions, concurrency, messaging, cross-service behavior, or compatibility may be affected.
- Medium and high risk require a recorded passing code review before `handoff-ready`; high risk also requires a release and rollback strategy.
- `handoff-ready` is not `closed`. If user regression is required, retain `handoff-ready` until its result is recorded as passed.
- Entering `verifying` records an implementation `verification-basis`; `handoff-ready` and `closed` require the implementation worktree to match it.
- In Git repositories, bind every PASS verification and review record's `证据基线` to the current `impl-v2` snapshot after the actual check. Re-entering `verifying` invalidates the earlier PASS records and recorded regression results. Return through implementation and reverify when acceptance criteria change, even if the implementation digest is identical.
- Restore the original Git workspace or fix its Git metadata if a recorded Git basis cannot be checked. A Work Item with a Git basis requires a usable Git snapshot for verification, handoff, closure and migration.
- Legacy active work items must explicitly migrate in `implementing` with `migrate --repo <repo> --id <work-id>` and be reverified; do not migrate closed history.
- When `feature-ids` is non-empty, closure requires each ID to resolve to `docs/features/<feature-id>.md` with matching metadata.
- Closeout invokes the canonical Feature Docs contract for every associated ID; in a Git repository it uses fresh validation against the current implementation snapshot, while a non-Git repository uses structural validation only.
- Pass the same `--feature-validator <path-to-feature_docs.py>` to `validate --gate closed` and `transition --to closed` or `close` when the sibling validator is unavailable. Canonical validation runs at the closed gate and the validator must support `validate-contract`.
- At closure, invoke `$manage-feature-docs` to update each associated Feature Doc with durable behavior, decisions, risks, and verification evidence. Do not copy transient task logs into it.

## Commands

```bash
python3 <skill-directory>/scripts/dev_work.py init --repo <repo> --title <title> --type <feature|bugfix|change> --risk <low|medium|high> --features <feature-id> ...
python3 <skill-directory>/scripts/dev_work.py status --repo <repo> --id <work-id>
python3 <skill-directory>/scripts/dev_work.py validate --repo <repo> --id <work-id> [--gate <state>] [--feature-validator <path>]
python3 <skill-directory>/scripts/dev_work.py transition --repo <repo> --id <work-id> --to <state>
python3 <skill-directory>/scripts/dev_work.py close --repo <repo> --id <work-id>
python3 <skill-directory>/scripts/dev_work.py snapshot --repo <repo>
python3 <skill-directory>/scripts/dev_work.py migrate --repo <repo> --id <work-id>
python3 <skill-directory>/scripts/dev_work.py sync-index --repo <repo>
```

Run `validate` before and after a transition. Report the current state, failed gates, evidence, release handoff, and Feature Docs updated.
