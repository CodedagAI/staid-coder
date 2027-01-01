# Review Methodology & Result Interpretation

This reference guides the main agent in interpreting `summary --json` output, reporting verdicts accurately to the user, and pointing to authoritative specialist standards when detailed judgment rules are needed.

## 1. Interpreting `summary` Output and Verdicts

**Reporting scope:** `summary` adds a required structured baseline on top of a normal wrap-up—it is never the sole content of the final report. While covering every notable item surfaced by `summary`, also report everything else worth the user's attention from running and supervising the workflow (such as node retries, merge conflicts, etc.), key code changes made, and any other notable risks or limitations.

When reading `summary --json`, check the exit code first, then `converged` and each top-level field:

- **Exit code `0`:** All expected master records parsed reliably; judge the outcome from `converged` and the categories below.
- **Exit code `1`:** Indicates record parsing errors, state conflicts, or environment failures—avoid treating this as a pass. Report the exact file and line error to the user first before deciding whether to repair records or continue via [Resumption Reference](resumption.md).

The conditions below are not mutually exclusive (different issues may trigger multiple rows); present every applicable item clearly:

| `summary` Condition | Verdict & How to Report to the User |
|---|---|
| `incomplete_execution` non-empty | Execution is incomplete; list missing master records or unfinished remediation passes and suggest recovering via CodeDAG or [Resumption Reference](resumption.md) |
| `unresolved_blocking` non-empty | Blocking review findings are not all resolved yet—this is the primary focus for the user. Group first by severity (`P0` down) and then by progress stage (see below) with record locations, and suggest extra remediation passes, manual fixes, or manual review to judge whether to ignore, defer, or fix each item |
| `uncertain` non-empty | Independent reviews agreed that the issue or fix cannot be determined from repository context and allowed verification (`Consensus: Uncertain`); list each item's location and missing context for user confirmation, and avoid reporting an automatic pass |
| `unresolved_non_blocking` non-empty | Unresolved non-blocking issues remain (they do not block `converged`). By default, report only counts per severity (such as `P2`, `P3`, etc.) per round together with the master record paths—omit individual item details unless the user asks to expand them |
| `earlier_round_carryover` non-empty | Earlier rounds left unresolved blocking items (this does not automatically set `converged` to `false`). Inspect each item's location, evidence, current code, and later round records: omit items already resolved in current code or re-discovered and covered in a later round (already reflected in the final round's status), and report separately only items that still exist in current code and were missed by every later round |
| `converged` is `true` | All expected records are complete, `uncertain` is empty, and every chain's final round has no unresolved blocking issues (under `immediate` timing, directly fixed items appear under `fixed`, distinct from independently verified `resolved` items); present this together with any applicable items above and independent test results |

**Grouping `unresolved_blocking` by severity and progress:** Within each severity level from highest to lowest, order remaining blocking items by how far they progressed (omit empty groups; if only 1–2 items exist in total, state severity and stage inline):

1. **Consensus confirmed, not yet fixed (`consensus_confirmed`):** Highest priority—independent reviewers already agreed this is a blocking issue (or rejected a previous fix for rework), and it only ran out of passes before editing code.
2. **Code edited, fix verification unfinished (`fixed_pending_review`, `fixed_pending_meta_review`):** Code changes already exist in the workspace, but independent review of the fix has not finished or remains disputed; verify whether the edit is accurate and complete.
3. **Skipped by fixer, skip verification unfinished (`pending_skip_verification`, `intentionally_skipped`):** The fixer left code unchanged believing the issue no longer exists or is non-blocking, without completed independent verification; check whether the skip rationale holds.
4. **No consensus yet (`pending_review`):** Still disputed during initial meta-review; lower priority until existence and blocking impact are confirmed.

**Per-round categories:** Each round's `counts` and `details` group outcomes into `resolved` (independently verified fixes), `fixed` (direct fixes under `immediate` timing), `dismissed` (confirmed false positives), `unresolved_blocking` (remaining blocking issues), `unresolved_non_blocking` (all remaining non-blocking issues, covering exempt findings, confirmed non-blocking items, unfinished non-blocking items when depth ran out, and minor non-blocking gaps recorded during review of a fix), and `uncertain` (consensus uncertain items). When a resolved item carries a minor non-blocking gap from fix review, the original issue counts under `resolved` and the remaining gap appears under `unresolved_non_blocking`.

**Multi-round numbering and merge decisions:** Each round numbers issues independently from `ISSUE-001`; report initial discovery distributions per round and avoid summing counts across rounds as a deduplicated total. Avoid equating workflow completion with review pass or readiness to merge—present execution/supervision facts, review verdicts, and build/test results clearly, and leave the decision to merge or continue remediation to the user.

**Retaining or cleaning up review records:** Review record files (both per-round master records and any multi-node initial shard records) are tracked on workflow branches during execution so state passes cleanly across isolated workspaces and stays in sync on rollbacks, but they do not have to stay on the main branch. When presenting the final report and merge options, ask the user whether to keep or remove these process records: keep them if the repository archives review records, or—after `summary` is complete and no `--resume` continuation is needed—copy them to `.codedag/local/auto-review/records/` in the primary repository (ignored via `.codedag/.gitignore`) for local reference and remove them from the branch or workspace before merging (use a squash merge if commit history should also contain no trace of process records). If a temporary branch or checkpoint commit was created for uncommitted changes beforehand, after summarizing, approving the edits, and optionally archiving records, either merge directly into the original branch to preserve the original-vs-fix commit boundary (safest) or squash into one clean commit if preferred; if the user asks to soft-reset back to an uncommitted diff, state the higher risk of losing commit protection and confirm explicitly first.

## 2. Authoritative Specialist Standards (On Demand)

When the user asks for exact severity definitions, verification rules, consensus thresholds, or fix-review code baselines, consult the single-source files under `prompts/shared/`:

- **General severity definitions (`P0`–`P3`):** [severity.md](../prompts/shared/severity.md)
- **Dynamic verification & side-effect boundaries:** [verification.md](../prompts/shared/verification.md)
- **Adversarial review principles:** [consensus.md](../prompts/shared/consensus.md)
- **Five progressive fix-review checks:** [fix-checks.md](../prompts/shared/fix-checks.md)
- **Code baseline principles for reviewing fixes:** [fix-baseline.md](../prompts/shared/fix-baseline.md)
