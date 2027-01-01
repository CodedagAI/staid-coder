# Assembled `auto-review` Operation Prompt Examples

In the workflow YAML presets under [`../workflows/`](../workflows/README.md), multi-unit initial review and remediation nodes invoke `dispatch` at runtime to assemble isolated per-unit or per-item task files for specialist subagents. The files in this directory show the **exact assembled prompts** that those subagents actually receive (generated directly from the live templates and shared fragments using a sanitized payment-webhook scenario).

> These examples live under `examples/` for human evaluation before installing and are never copied into your agent's skills directory.

## Lifecycle Index

| Stage | Operation | Example File | What to Look For |
|---|---|---|---|
| **1. Initial Review (Built-in)** | `op:review` | [`01-initial-review-builtin.md`](./01-initial-review-builtin.md) | References the built-in `SKILL.md` verbatim, defers `P0`–`P3` criteria to that skill, and omits `N` |
| **1b. Initial Review (General)** | `op:review` | [`01b-initial-review-general.md`](./01b-initial-review-general.md) | Holistic review with `dimensions: []` (no built-in atomic skill dependency) and general `P0`–`P3` criteria |
| **2. Independent Meta-Review** | `op:meta-review` | [`02-meta-review.md`](./02-meta-review.md) | Adversarial re-evaluation of existence, blocking impact, root cause, and fix proposal (`agreement` required) |
| **2b. Skip Verification** | `op:meta-review` | [`02b-meta-review-skip-verification.md`](./02b-meta-review-skip-verification.md) | Verifies an intentional skip using the fixer's `skip_reason` without requiring root-cause or solution agreement |
| **3. Independent Fix** | `op:fix` | [`03-fix.md`](./03-fix.md) | Minimal root-cause edit within the editable boundary, intentional-skip guardrails, and separate serial vs. parallel node dispatch instructions |
| **4. Review of a Fix** | `op:fix-review` | [`04-fix-review.md`](./04-fix-review.md) | Intentionally omits the fixer's `fix_summary` so the reviewer inspects pre-fix `git show` / `git diff` baselines through five progressive checks |
| **5. Meta-Review of a Fix Review** | `op:fix-meta-review` | [`05-fix-meta-review.md`](./05-fix-meta-review.md) | Independent check on a rejected fix review to catch false rejections, missed blocking defects, or over-defensive demands |

## Other Runtime Variations (Not Listed Separately)

- **Custom or mixed dimensions:** When a unit combines built-in and custom dimensions, `op:review` keeps each built-in skill's own severity criteria for built-in dimensions and expands the general `P0`–`P3` definitions for custom dimensions.
- **Shared-workspace code baselines:** Under `executionMode: "shared-workspace"`, the `Code Baselines for Verification` section in `op:fix-review` and `op:fix-meta-review` replaces the `fix_start_commit` `git show`/`git diff` lines with `baseRef` and current working-tree comparison guidance.
- **Single-unit initial review:** When an initial review node owns only 1 unit, `render` places the full review prompt directly inside the workflow YAML (see Task 1 in [`../workflows/lightweight.yaml`](../workflows/lightweight.yaml)) and commits directly via `record --input`.
