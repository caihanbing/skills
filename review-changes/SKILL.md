---
name: review-changes
description: Project-specialized code review of git changes — general bugs + this-repo high-risk (tenant breach / SQL injection / gray-release fail-closed / async ThreadLocal / Spring AOP etc.) + Alibaba guidelines + jacoco coverage. Multi-angle parallel finders + adversarial verify, ranked output + coverage, no auto-edit. MUST use when doing code review, reviewing changes, or before commit/PR — especially watch tenant breach / gray-release fail-closed / async ThreadLocal / SQL injection (highest cost when missed).
argument-hint: "[low|medium|high|xhigh|max] [c=N] [cov]"
---

# Code Review (project-specialized)

Same architecture as the built-in `/code-review` (effort level + finder fan-out + 1-vote verify + sweep + ranked), plus project-specific F/G/H + jacoco + Alibaba guidelines. high+ is **recall-biased**: prefer over-reporting to missing a real bug.

## effort level (same as code-review, 5 levels)

| level | mode | finders (correctness + project + cleanup) | perAngle | cap | sweep |
|------|------|------|------|------|------|
| low | inline | hunk-visible bugs | — | ≥min(files,4) | no |
| medium | inline | A/B/C + F/G/H + cleanup | ≤6 | ≤8 | no |
| **high (default)** | workflow fan-out | A/B/C + F/G/H + cleanup | ≤6 | ≤10 | no |
| xhigh | workflow fan-out | A-E + F1/F2 + G/H + cleanup | ≤8 | ≤15 | yes |
| max | workflow (deeper reasoning) | same as xhigh | ≤8 | ≤15 | yes |

Default high; small changes → low/medium (inline fast), large → high+. **F/G/H run at medium+** (this-repo high-risk); F splits into F1 (injection/access-control/RCE) + F2 (crypto/data-exposure/config) at xhigh/max to avoid 6 categories crowding the candidate budget, single F at low/medium/high. inline (low/medium) is main-agent single-pass, no fan-out/sweep. low: no verify; medium: inline self-verify (main agent re-checks each candidate against verify criteria, no sub-agent fan-out).

**No auto-editing**. Read-only / local quality commands OK (jacoco/compile/grep); never run business-state-changing commands (deploy/DDL/data-mutate/request). Quality gates are CI's job.

> finder/verifier are both `general-purpose` (has Write/Edit), so **prompt MUST include READ-ONLY constraint** "do NOT create/modify/delete files". Before fan-out, read `references/angles.md` (A-H angle full text + verify criteria + sweep focus) + `references/review-pitfalls.md` (F/G/H anti-false-positive notes, inlined by F/G/H finders). Each finder inlines its full angle text (not just the title).

## Runtime config (concurrency, coverage)

fan-out concurrency cap (covers Phase 1 finders **and** Phase 2 verifiers — verify fan-out is larger per-candidate, must be capped too) defaults to **3** (team-shared agents are mostly domestic models, 7 concurrent deadlocks/429 in practice); `/review-changes c=N` overrides. On 429/timeout → lower concurrency and retry; if still failing, main agent re-reads the angle text and re-scans that angle.

**jacoco**: default runs only at ≥300 changed lines; `/review-changes cov` forces it for smaller changes (costs a `mvn test` run, ~minutes).

## Phase 0 — Gather + jacoco

`git diff @{upstream}...HEAD` (no upstream: `main`/`HEAD~1`) for the diff; add `git diff HEAD` if uncommitted changes. **jacoco** (≥300 changed lines, or `/review-changes cov`): `mvn -pl <module> test` then `mvn -pl <module> jacoco:report` (report is a separate run — root pom only configures prepare-agent), read `target/site/jacoco/jacoco.csv` for line coverage (LINE_COVERED/(MISSED+LINE_COVERED)). Most tests are pure unit tests, no Docker needed — only `dms-sqlparser/PostgreSQLVisitorTest` uses Testcontainers (needs Docker); skip that one if no Docker.

## Phase 1 — Find (workflow levels high/xhigh/max)

One finder per angle (`general-purpose`, READ-ONLY), inlining its full angle text, launching correctness + project + cleanup finders per effort level. Surfaces candidates (`file`/`line`/`summary`/`failure_scenario` = user-visible consequence).

## Phase 2 — Verify (1-vote, 3-state, recall-biased)

workflow levels (high/xhigh/max): one verifier per candidate (READ-ONLY), returns CONFIRMED / PLAUSIBLE / REFUTED. medium (inline): main agent self-checks each candidate against the criteria — no sub-agent fan-out, same 3-state keep rule. Keep CONFIRMED + PLAUSIBLE (recall: **a single non-REFUTED vote carries the finding**). Full criteria in `references/angles.md`.

## Phase 3 — Sweep (xhigh/max only)

1 fresh finder (READ-ONLY) with the verified list, looking only for unlisted gaps (see `references/angles.md` Sweep focus).

## Phase 4 — Synthesize (ranked, main agent)

finder/sweep findings + **Alibaba guidelines** (main agent checks against `config/coding-guidelines/`) → merge/dedup → ranked by severity → cap (high≤10 / xhigh-max≤15) → flat output, each finding tagged with its severity (high/medium/low) + jacoco coverage.

## Output format (ranked flat)

```
# Code Review Report

**Scope**: N commits, M files, +X/-Y | **effort**: level | **Flow**: finder fan-out + verify (xhigh/max incl. sweep) | **Verified**: R REFUTED
**Top finding**: [1-2 sentences on the most significant finding]

---

## Findings (ranked, most severe first)

1. **`file:line`** — [one-line problem] · **high** · CONFIRMED/PLAUSIBLE
   - **Scenario**: what input/state/timing triggers → what consequence
   - **Fix**: recommendation

---

## 🔵 Cleanup / guidelines
- **`file:line`** — [guideline/reuse/simplify] one-liner

---

**Unit coverage** (mark "N/A" if jacoco fails/not applicable; omit for pure config/SQL):

| Class | Line coverage | 50% gate | Gap |
|------|---------|---------|------|
| FooService | 45% | ⚠️ below | missing exception/boundary branches |

N findings total (correctness X / cleanup Y).
```
