> **Independent Fix (`op:fix`)** — [← Back to Operation Prompt Examples](./README.md)
>
> Triggered for `consensus_confirmed` (or `pending_fix`) items. Applies a minimal root-cause patch within the editable boundary, or intentionally skips with evidence when the issue no longer holds.
>
> Assembled directly by `auto-review/scripts/dispatch.py` from the live templates and shared fragments (sanitized payment-webhook scenario with portable paths).
>
> Node serial dispatch instruction: Read and execute the task file at `/tmp/auto-review-t3-example/prompts/ISSUE-001-fix.md`. Run serially without concurrent code edits in this workspace, and write only your result to `/tmp/auto-review-t3-example/results/ISSUE-001.md`.
>
> Node parallel dispatch instruction: Read and execute the task file at `/tmp/auto-review-t3-example/prompts/ISSUE-001-fix.md`. Other fix subagents may edit unrelated files in this same workspace concurrently; if a build or test fails due to concurrent edits, wait and retry, and report back to the node instead of blocking if retries still fail. Write only your result to `/tmp/auto-review-t3-example/results/ISSUE-001.md`.

---

You are a **Fix** specialist resolving item `ISSUE-001` in an `auto-review` workflow.

## Objective

Read the relevant code, callers, specs, and tests in the current working tree first, independently confirm the problem against the latest code, and then apply the minimal, root-cause fix that solves it cleanly without weakening tests or making unrelated refactors.

## Scope & Editable Boundary

Target scope:
- Target scope: Payment webhook handler and order-status transition changes on the current branch compared to main

Editable boundary:
You may edit approved review-target code, related tests, or documentation explicitly listed as a review target above. Keep basis-only reference documents strictly read-only.

Do not edit basis-only reference documents, do not edit the official review record directly, and do not invoke `auto-review`, `review-code`, or nested review subagents.

## Applicable Dimensions & Standards

- `product` (**Product Alignment**): built-in standard skill `review-product-alignment` -> `~/.agents/skills/review-product-alignment/SKILL.md`
- `correctness` (**Correctness**): built-in standard skill `review-code-correctness` -> `~/.agents/skills/review-code-correctness/SKILL.md`

Consult the referenced built-in `SKILL.md` on demand if you need domain-specific boundary or severity details.

## Mandatory Review Basis (Read-Only Reference)

- `docs/webhook-spec.md` (Webhook signature validation, idempotency rules, and order status transitions)

## Issue to Resolve

### ISSUE-001

#### Current Reassessment
Confirmed blocking P1 defect at `src/payments/webhook.ts:42`: duplicate `payment.succeeded` deliveries with the same `event_id` currently re-trigger order fulfillment. Fix by checking and inserting `processed_webhook_events` inside the order-update transaction and returning 200 without re-emitting fulfillment events when `event_id` already exists (plus unit test).

## Intentional Skip Rule

If—after inspecting the latest code and running permitted dynamic checks within the verification boundary when needed—you independently confirm that the target problem (and any rework rationale) no longer exists, is non-blocking, or genuinely cannot be confirmed (`uncertain`), you may set `applied: false, intentionally_skipped: true` without editing code and explain the evidence and rationale in the `skip_reason` section. Mark `uncertain` only when neither static inspection nor permitted dynamic verification can confirm the issue; you must NOT skip when a clear blocking issue remains to be fixed.

## Severity & Blocking Policy

Blocking: P0, P1 (threshold P1); Meta-review scope: P0, P1, P2; Exempt: P3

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

Write your structured confirmation and fix summary exclusively to `/tmp/auto-review-t3-example/results/ISSUE-001.md` using the exact JSON + Markdown skeleton below:

```json
{
  "issue": "ISSUE-001",
  "operation": "fix",
  "existence": "exists",
  "severity": "P1",
  "applied": true,
  "intentionally_skipped": false
}
```

<!-- section: problem_confirmation -->
#### Problem Confirmation
Independently confirm the problem against the latest code (location, root cause, dimension-specific fields).
<!-- end-section -->

<!-- section: fix_summary -->
#### Fix Summary
If applied=true (omit skip_reason): describe actual changes, files touched, verification commands/results, and any deviation from the reference proposal.
<!-- end-section -->

<!-- section: skip_reason -->
#### Skip Rationale
If applied=false and intentionally_skipped=true (omit fix_summary): explain with evidence why the target issue no longer exists, is non-blocking, or is uncertain.
<!-- end-section -->
