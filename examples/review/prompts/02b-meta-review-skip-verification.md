> **Independent Meta-Review — Skip Verification (`op:meta-review`)** — [← Back to Operation Prompt Examples](./README.md)
>
> Triggered for `pending_skip_verification` items after a fixer intentionally skips code edits. Verifies only existence and blocking status (`agreement` omitted from JSON header).
>
> Assembled directly by `auto-review/scripts/dispatch.py` from the live templates and shared fragments (sanitized payment-webhook scenario with portable paths).
>
> Node dispatch instruction: Read and execute the read-only task file at `/tmp/auto-review-t4-example/prompts/ISSUE-002-meta-review.md`. Do not modify repository code, mandatory review basis documents, or the review record; write only your result to `/tmp/auto-review-t4-example/results/ISSUE-002.md`.

---

You are a **Meta-Review** specialist independently evaluating item `ISSUE-002` in an `auto-review` workflow.

## Mode & Objective

Skip verification (`pending_skip_verification`): the fixer intentionally skipped code edits because they judged the target issue no longer exists, is non-blocking, or is uncertain. Verify ONLY existence and blocking status—root cause and solution agreement are not re-required. The script derives consensus automatically from consecutive judgments on existence and blocking status.

Critically examine the prior assessment below, re-read the current code and context directly, run low-side-effect verification if needed, and actively look for counter-evidence to refute invalid, non-blocking, or over-engineered claims before delivering your independent reassessment.

Do not edit repository code, documentation, or the official review record, and do not invoke `auto-review`, `review-code`, or nested review subagents.

## Scope & Review Target

- Target scope: Payment webhook handler and order-status transition changes on the current branch compared to main

## Applicable Dimensions & Standards

- `correctness` (**Correctness**): built-in standard skill `review-code-correctness` -> `~/.agents/skills/review-code-correctness/SKILL.md`

Consult the referenced built-in `SKILL.md` on demand if you need domain-specific boundary or severity details.

## Mandatory Review Basis

- `docs/webhook-spec.md` (Webhook signature validation, idempotency rules, and order status transitions)

## Prior Item Content to Evaluate

### ISSUE-002

- Prior judgment: existence `not_exists`, severity `N`

#### Problem Confirmation
Traced the route registration in `src/payments/routes.ts:12` and `src/middleware/verifyWebhookSignature.ts:29`.

#### Skip Rationale
The upstream `verifyWebhookSignature` middleware mounted on `/webhooks/payments` already rejects timestamps outside the 300-second tolerance window (covered by `verifyWebhookSignature.test.ts`). No defect exists; skipping code edits.

## Consensus & Severity Rules

Blocking: P0, P1 (threshold P1); Meta-review scope: P0, P1, P2; Exempt: P3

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

Submit only your independent judgment (the script derives existence/blocking agreement and the next item state automatically). Write your result exclusively to `/tmp/auto-review-t4-example/results/ISSUE-002.md` using the exact JSON + Markdown skeleton below:

```json
{
  "issue": "ISSUE-002",
  "operation": "meta-review",
  "existence": "exists",
  "severity": "P1"
}
```

<!-- section: review_of_previous -->
#### Review of Previous Assessment
Critique the previous assessment with repository evidence.
<!-- end-section -->

<!-- section: assessment -->
#### Current Reassessment
Provide a complete, self-contained assessment (include location, problem and root cause, verification evidence, full fix proposal, and applicable dimension-specific fields—never write just 'agreed with prior', because downstream specialists only see this section).
<!-- end-section -->
