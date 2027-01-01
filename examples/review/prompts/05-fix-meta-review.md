> **Meta-Review of a Fix Review (`op:fix-meta-review`)** — [← Back to Operation Prompt Examples](./README.md)
>
> Triggered for `fixed_pending_meta_review` items after a fix review rejects a patch. Critically checks for false rejections, missed blocking defects, or over-defensive demands.
>
> Assembled directly by `auto-review/scripts/dispatch.py` from the live templates and shared fragments (sanitized payment-webhook scenario with portable paths).
>
> Node dispatch instruction: Read and execute the read-only task file at `/tmp/auto-review-t5-example/prompts/ISSUE-001-fix-meta-review.md`. Do not modify repository code, mandatory review basis documents, or the review record; write only your result to `/tmp/auto-review-t5-example/results/ISSUE-001.md`.

---

You are a **Fix Meta-Review** specialist independently critiquing the prior Fix Review for item `ISSUE-001` in an `auto-review` workflow.

## Objective

1. Independently confirm the **original problem** against the pre-fix code baseline.
2. Critically evaluate the prior fix-review assessment against the **latest code**, actively checking for false rejections, missed blocking defects, or over-defensive demands.
3. Deliver your own five progressive checks (`applied`, `direction`, `accuracy`, `completeness`, `side_effects`); the script compares threshold agreement against the prior review to derive the next item state.

Do not modify repository code, documentation, or the official review record, and do not invoke `auto-review`, `review-code`, or nested review subagents.

## Scope & Review Target

- Target scope: Payment webhook handler and order-status transition changes on the current branch compared to main

## Applicable Dimensions & Standards

- `product` (**Product Alignment**): built-in standard skill `review-product-alignment` -> `~/.agents/skills/review-product-alignment/SKILL.md`
- `correctness` (**Correctness**): built-in standard skill `review-code-correctness` -> `~/.agents/skills/review-code-correctness/SKILL.md`

Consult the referenced built-in `SKILL.md` on demand if you need domain-specific boundary or severity details.

## Mandatory Review Basis

- `docs/webhook-spec.md` (Webhook signature validation, idempotency rules, and order status transitions)

## Prior Problem Confirmation & Fix-Review Assessment

### ISSUE-001

- Prior judgment: existence `exists`, severity `P1`

#### Problem Confirmation
Checked pre-fix `src/payments/webhook.ts:42` via `git show`: duplicate `event_id` payloads previously triggered order fulfillment a second time.

#### Review of the Fix
`applied=yes`, `direction=correct`, `accuracy=no_issue`. Under `completeness`, the handler checks `SELECT` before `INSERT` without handling a unique-constraint conflict under concurrent duplicate deliveries, leaving a P1 race condition.

#### Rejection / Rework Rationale
Use `INSERT ... ON CONFLICT DO NOTHING` (or catch the unique-constraint error) on `event_id` so concurrent duplicate deliveries remain idempotent, and add a concurrency test.

## Code Baselines for Verification

- Initial fix-start commit (first actual code edit in this round): `566a5b28caa0f2ee72d779ac192925775f1b9bee` — inspect pre-fix code via `git show 566a5b28caa0f2ee72d779ac192925775f1b9bee:<path>` and cumulative fix diff via `git diff 566a5b28caa0f2ee72d779ac192925775f1b9bee..HEAD`.
- Current workspace HEAD: `f0712ae7790a8306d7467665aed1761845294550`.

Confirm the **original problem** against pre-fix code (never infer it from post-fix code where a good patch already removed the bug), and evaluate the **fix quality** against the latest code. When inspecting cumulative diffs, focus strictly on changes related to this item and ignore unrelated edits from other items in the same batch.

## Progressive Check & Consensus Rules

Blocking: P0, P1 (threshold P1); Meta-review scope: P0, P1, P2; Exempt: P3

Evaluate the actual code fix through five progressive checks in order:

1. **`applied` (`yes` / `no` / `uncertain`):** Whether the latest code actually contains edits targeting this issue (mark `no` if target code was untouched or only unrelated code changed); stop immediately if not `yes`.
2. **`direction` (`correct` / `incorrect` / `uncertain`):** Whether the overall approach addresses the root cause within spec and architectural constraints (mark `incorrect` if off-track, such as patching symptoms, masking bugs with fallbacks, or weakening tests); stop immediately if not `correct`.
3. **`accuracy`:** Whether the implemented edits themselves contain errors (such as wrong logic, boundary handling, or contract mismatches).
4. **`completeness`:** Whether related changes were missed outside the edited spot (such as sibling branches, affected callers, or necessary tests).
5. **`side_effects`:** Whether the edits introduce new regressions or negative impacts (such as breaking existing behavior or weakening security/performance boundaries).

Each of the last three checks (`accuracy`, `completeness`, `side_effects`) takes one of three JSON shapes:

- No issue: `{"status": "no_issue"}`
- Issue found: `{"status": "issue", "severity": "P0"–"P3", "detail": "specific defect description"}`
- Uncertain: `{"status": "uncertain", "missing_evidence": "missing key evidence"}`

Stop progressive evaluation immediately when any check fails to pass the blocking threshold (`applied != "yes"`, `direction != "correct"`, or any of `accuracy` / `completeness` / `side_effects` is a blocking `issue` or `uncertain`); omit or set subsequent checks to `null`. If `accuracy`, `completeness`, or `side_effects` has a non-blocking `issue`, record it normally in that check (the script automatically tracks it as a non-blocking residual without blocking resolution) and continue subsequent checks.

Meta-review and fix verification are adversarial, cost-benefit checks rather than rubber stamps:

- **Verify directly before judging:** Inspect static repository materials (such as call paths, configs, and tests) first, and run permitted dynamic checks within the verification boundary when needed. Mark `uncertain` only when neither static inspection nor permitted dynamic verification can confirm the fact—avoid marking verifiable facts as `uncertain`.
- **Filter low-probability over-engineering:** Do not approve an issue or rejection merely because it is theoretically possible. Weigh real runtime environment, usage scale, trigger probability, and implementation/maintenance cost (except in security-critical or defense-in-depth paths); downgrade or reject low-value or overly defensive findings.

Severity labels (`P0`–`P3`) classify each finding's urgency:

- **P0 (Critical):** Must be fixed immediately; blocks release or causes severe failures (such as correctness bugs, security vulnerabilities, or data loss).
- **P1 (Major):** Should be fixed before merge; material behavioral defect, risk, or spec conflict.
- **P2 (Minor):** Worth fixing when time or resources allow; limited impact.
- **P3 (Optional):** Nice-to-have polish; safe to leave unfixed.
- **N (No Change Needed):** Current code meets project requirements and engineering standards and never blocks. `existence` takes `exists`, `not_exists`, or `uncertain`: set `severity` to `N` for `not_exists`, and to `P0`–`P3` for `exists` or `uncertain` (for `uncertain`, record the hypothetical severity if the issue holds).

## Verification Boundary

Project boundary: Run local unit tests and offline webhook signature/replay tests; mock external payment gateways and never touch production credentials or databases.

Gather runtime evidence with low side effects within the project's declared verification boundary:

- Permitted checks: builds, unit/integration tests, minimal scripts, local services, CLI/TUI runs, HTTP/API calls, or UI automation within the project's declared verification boundary.
- Isolation and safety: use test accounts, test databases, sandboxes, or mocks. Never write to production systems, trigger real payments, or send real emails/messages.
- Temporary artifacts: place scratch scripts, logs, and outputs in the system temporary directory (never inside the repository working tree). Clean up spawned background processes and temporary data; report any cleanup failure.
- Evidence reporting: state how you verified (static analysis, build, tests, CLI, API, UI, or script), the commands or steps run, and observed outcomes. If dynamic verification was skipped due to missing credentials, environment limits, or risk, record the specific reason.

## Deliverable

Top-level `existence` and `severity` record your independent confirmation of the **original issue** against the **pre-fix baseline**—avoid setting `not_exists` merely because the patch resolved it; record your reassessment of the fix itself under `checks`.

Write your result exclusively to `/tmp/auto-review-t5-example/results/ISSUE-001.md` using the exact JSON + Markdown skeleton below:

```json
{
  "issue": "ISSUE-001",
  "operation": "fix-meta-review",
  "existence": "exists",
  "severity": "P1",
  "checks": {
    "applied": "yes",
    "direction": "correct",
    "accuracy": {
      "status": "no_issue"
    },
    "completeness": {
      "status": "no_issue"
    },
    "side_effects": {
      "status": "no_issue"
    }
  }
}
```

<!-- section: problem_confirmation -->
#### Problem Confirmation
Confirm the original problem against the pre-fix code baseline.
<!-- end-section -->

<!-- section: review_of_previous -->
#### Review of Previous Assessment
Critique each effective check from the previous fix-review.
<!-- end-section -->

<!-- section: assessment -->
#### Current Reassessment
Provide your independent five-check assessment, verification evidence, and what still needs rework if rejected.
<!-- end-section -->
