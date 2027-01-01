---
name: auto-review
description: >-
  Orchestrate multi-round automated code review and remediation pipelines via CodeDAG. Use when users need independent
  meta-review consensus, automated fixing, independent fix verification, multi-round rescans, or workflow reuse and
  resumption. Do not use for one-off read-only reviews—use review-code or a single atomic review skill instead.
---

# Automated Review (Powered by CodeDAG)

This skill orchestrates multi-round review and remediation with CodeDAG across distinct execution layers:

- **Main agent (current session):** Inspects the repository, confirms the plan with the user, runs `scripts/auto_review.py` to generate and validate the workflow, submits and supervises it via CodeDAG, and summarizes and interprets final results.
- **CodeDAG:** Advances the submitted workflow in dependency order, giving each node an isolated session, workspace/branch, and approval flow.
- **Node agents and scripts:** Each node runs in its own agent session, calling `scripts/auto_review.py` to read records and prepare its task manifest, executing single-unit reviews or dispatching isolated subagents for reviews and code fixes, and calling the script again to advance states and write official records (deterministic logic—task expansion, state calculation, record validation, and summarization—is handled by the script).

In the commands below, `<skill-dir>` refers to the installed `auto-review` directory path, and the working directory is the repository under review (or pass `--repo-root`).

## How It Works & Core Concepts

Each round and remediation chain expands statically into a fixed workflow graph, with every node running in an isolated session and workspace:

```text
[1 or N Initial Node(s)] ──(separate records if N>1)──▶ [Synthesis (merges shards if N>1)] ──▶ Master Record (ISSUE-001...)
                                                                                                         │
                                           ┌─────────────────────────────────────────────────────────────┘
                                           ▼
  [Remediation 1] ──▶ [Remediation 2] ──▶ ... ──▶ [Remediation N] ──(if multi-round)──▶ Next Round Fresh Initial
     └─ Each pass advances all unfinished issues together; remaining passes auto-noop once every issue finishes
```

- **Static DAG vs. dynamic dispatch:** Rounds (`rounds`), initial grouping (`initial.node_by`), remediation chains (`remediation.chain_by`), and max passes per round (`depth`) are fixed at render time; exact issues and whether each runs problem meta-review, code fixing, review of the fix, or meta-review of a fix review are dispatched dynamically from the master record state.
- **Serial per issue, batched across issues:** Rather than finishing one issue before starting the next, each remediation pass advances every unfinished issue together by one step.
  - **Serial per issue:** Each issue moves across consecutive passes (such as independent meta-review -> code fix -> review of the fix), at most one step per pass, so fixing code and reviewing that fix never share a session.
  - **Batched across issues:** Within one pass, each active issue runs in an isolated subagent in parallel or batches, and all results are appended together as one record group.
  - **Meaning of `depth`:** Caps how many synchronized passes the batch may take rather than how many issues can be handled; dozens of undisputed issues typically finish in 3 passes while remaining passes auto-noop.
- **Severity routing & timing:** Under default `consensus` timing, blocking issues (default `P0`–`P1`) require meta-review agreement before editing code, one level below (`P2`) enters meta-review to catch under-classification, and lower levels (`P3`) are logged as exempt. Under `immediate` timing, each round runs one remediation pass to batch-fix blocking issues directly.

## 1. Environment Preflight

- Read the `codedag-guide` skill; follow it for all subsequent CodeDAG operations.
- Run `python3 -B <skill-dir>/scripts/auto_review.py preflight --json`.

**Done when:** `codedag-guide` is available and `ready` is `true`; otherwise stop and guide the user through `missing_prerequisites`.

## 2. Inspect Targets and Draft a Single Config File

Use a dedicated JSON draft path in the system temporary directory scoped to the current review topic (with a short random suffix if needed, such as `/tmp/auto-review-<topic>-draft.json`) so concurrent sessions or past reviews never overwrite one another and temporary files stay outside the repository working tree; edit that same draft in place across adjustments within the same review, and always initialize fresh drafts via `plan --preset/--blank/--from --save`. When authoring or editing the draft (especially custom fields), consult [Configuration Reference](references/configuration.md) for schema rules and examples:

- **New review:** Inspect actual changes, module boundaries, tests, and docs, and draft with these principles:
  - **Review scope (`targets[].scope`):** Describe the commits and change semantics concisely—avoid enumerating individual file paths (node agents discover affected files directly).
  - **Mandatory review basis (`basis`):** Include only core spec documents without which the main review cannot be judged accurately (such as the relevant product spec, architecture doc, test checklist, or UI spec). Avoid putting routine repository guidelines (such as `AGENTS.md`, `CLAUDE.md`, `REVIEW.md`, etc.) or general background docs into `basis`—execution nodes read other repository files and conventions on demand anyway.
  - **Drafting and preview:** Export an editable draft template populated with all fields and defaults via `plan --preset <name> --save /tmp/auto-review-<topic>-draft.json` or `plan --blank --save /tmp/auto-review-<topic>-draft.json`. Presets are starting points only—every parameter is customizable; see [Planning Guide](references/planning.md) for trade-offs and dimension selection. When repository state supports a sensible recommendation, fill the proposal draft and run `plan` first to obtain exact task counts and warnings; if even the review scope cannot be inferred, ask the user for the target before drafting.
- **Reuse an existing workflow:** Export a draft with `plan --from <old-workflow.yaml> --save /tmp/auto-review-<topic>-draft.json`, then edit it per [Configuration Reference](references/configuration.md) to update targets, mandatory basis docs, `record_file_prefix`, and any requested adjustments.
- **Resume prior progress:** Only when continuing an interrupted or depth-exhausted workflow from retained outputs, see [Resumption Reference](references/resumption.md).

Three review modes are supported equally: general holistic review (`dimensions: []` or omitted, requiring none of the 9 atomic skills), custom dimensions, and built-in specialist dimensions (canonical English IDs only). If the user explicitly names a built-in alignment dimension without supporting mandatory basis docs, explain the gap and confirm how to proceed.

Preview and validate the draft:

```bash
python3 -B <skill-dir>/scripts/auto_review.py plan --config /tmp/auto-review-<topic>-draft.json --json
```

**Done when:** `plan` returns a valid expanded plan with no schema or semantic conflicts.

## 3. Confirm the Plan and Save Config

This skill supports three confirmation modes, defaulting to **single confirmation**:

- **Single confirmation (default):** Present a concise proposed plan here and, once the user approves, save the config, render/validate the workflow, and submit directly without asking for a second YAML review (unless rendering or validation surfaces new risk warnings or errors not covered during plan confirmation).
- **Automatic mode (use only when explicitly requested by the user in this prompt or in long-term rules):** Skip plan confirmation and pre-submit YAML review, proceeding straight from the best recommended plan through config save, render/validate, submission, supervision, and final reporting. Hard safety boundaries still apply: pause and ask if review scope cannot be inferred, prerequisites are missing, or uncommitted changes exist without explicit commit authorization.
- **Two-step confirmation (use when the user asks for extra caution):** Confirm the plan here, then present the rendered workflow summary in Section 4 for a second approval before submitting.

In **single confirmation** or **two-step confirmation** mode, communicate the proposed plan as follows:

- **Speak to a regular software engineer:** Assume the user understands standard code review concepts but is unfamiliar with `auto-review` internal terminology or schema keys. Use plain engineering language and match detail to the user's prompt—when the user gives a one-line request, present a compact proposal readable within one screen; expand lower-level parameters only when the user asks to customize them.
- **One unified proposal:** The recommended plan is the proposal awaiting approval; user agreement to the overall plan covers routine defaults. Avoid mixing separate "Recommended" and "To Confirm" labels or exposing internal field names (`node_by`, `chain_by`, `depth`, `overrides`, derived meta-review ranges, etc.). Call out separately only genuine conflicts, risks, or clear trade-offs needing a decision (such as a dirty working tree, missing mandatory basis docs, or workspace concurrency limits).
- **Hide sharding concepts for single-target reviews:** When recommending a single target, avoid mentioning "single-target", "multi-target", "sharding", or "remediation chaining" to the user. Introduce splitting only when changes span independent delivery boundaries and splitting is genuinely recommended.
- **Cover three essentials concisely:**
  - **What to review:** Concise semantic summary of scope (no file path list); essential mandatory basis docs only (omit if none); dynamic verification boundaries and safety limits. When uncommitted changes exist, present three options based on the current branch and reluctance to commit early (see [Planning Guide](references/planning.md)): (1) commit locally on the current branch first and run in isolated branches (best default on feature branches and simplest—local-only without pushing, keeping a clear diff/rollback boundary between original edits and fixes); (2) create a temporary local branch with a checkpoint commit (recommended when on `main` or other mainlines—keeps the original branch clean during execution at the cost of extra branch management steps; merge directly afterward to keep the commit boundary or squash if preferred, while soft-resetting to an uncommitted diff drops commit protection with the highest risk); or (3) skip committing and abandon the `auto-review` pipeline in favor of a one-off read-only `review-code` pass. Avoid using `shared-workspace` for code fixes merely to bypass uncommitted changes.
  - **How strict:** Review perspective (holistic or key dimensions), single-model vs. dual-model blind review, workflow style (e.g., independent meta-review before editing and independent fix verification vs. immediate fix), severity cutoff for code edits, and number of rounds.
  - **How it lands:** Plain-language execution summary (e.g., edits happen on isolated branches, process review records travel with the branch during execution and can be archived locally and cleaned up before merging, final merge review stays with the user, plus approximate scale, parallel node count, and the subagent concurrency limit recommended from static machine specs—automatically split across concurrent nodes in each phase so the user can adjust for machine load or API rate limits). Echo already-specified choices and remembered user preferences briefly; for reused workflows, confirm changed project facts and ask once whether unchanged reusable settings can stay as-is.
- **When adjustments need re-confirmation:** When the user requests changes, proceed directly after updating the draft and running `plan` if every change has an exact value or the user explicitly asks to start immediately. Whenever any adjustment is open-ended (requiring the agent to choose concrete values) and the user has not explicitly asked to start immediately, update the draft, re-run `plan`, and show only the affected items for confirmation first—do not submit the workflow or apply repository state changes before approval.

Once approved (or directly in automatic mode), persist the normalized config:

```bash
python3 -B <skill-dir>/scripts/auto_review.py plan --config /tmp/auto-review-<topic>-draft.json --save /tmp/auto-review-<topic>-confirmed.json --json
```

If additional Git worktrees are needed for concurrency, save the config first, prepare them per `codedag-guide`, and re-check workspace concurrency.

**Done when:** `missing_required_facts` is empty, the active confirmation mode's requirements are satisfied, and the normalized config is saved in the system temporary directory.

## 4. Render and Validate the Workflow

Generate the workflow under `.codedag/dags/<name>.yaml` in the primary repository and run CodeDAG Schema validation:

```bash
python3 -B <skill-dir>/scripts/auto_review.py render \
  --config /tmp/auto-review-<topic>-confirmed.json \
  --output .codedag/dags/<name>.yaml \
  --validate --summary
```

- **Single confirmation (default) and automatic mode:** If `render --validate` exits `0` with no newly surfaced risk warnings beyond what was already confirmed, proceed directly to Section 5 submission; pause and inform the user if validation fails or new risk warnings appear.
- **Two-step confirmation mode:** Report the workflow path, summary overview, actionable warnings, permission modes, and manual-review nodes, and wait for user approval before proceeding to Section 5.

**Done when:** `render --validate` exits with code `0` and the active confirmation mode allows submission.

## 5. Submit and Supervise Execution

- **Safety check:** Before submission, verify the target repository is clean and its baseline matches the confirmed scope; if uncommitted changes exist, ask the user to commit or request explicit local-commit authorization—never commit, stash, or discard unprompted.
- **Submit and monitor:** Follow `codedag-guide` to submit and supervise execution, advancing any nodes configured with `autoAccepted: none`.

**Done when:** All expected tasks finish and are ready to summarize (or anomalies are handled per the guide).

## 6. Summarize and Interpret Results

Run `summary` from the workspace holding the workflow outputs:

```bash
python3 -B <skill-dir>/scripts/auto_review.py summary --workflow .codedag/dags/<name>.yaml --json
```

Report to the user per [Review Methodology & Interpretation](references/review-methodology.md). Treat `summary` as structured items added on top of a normal engineering wrap-up—not the entirety of the report: while covering every notable `summary` item (such as execution gaps, per-round findings and outcomes, unresolved blocking issues, non-blocking severity counts, consensus-uncertain items, and any earlier-round blocking items missed by later rounds, etc.), also surface everything else worth attention—such as workflow supervision events, key code changes, build/test results, and any other caveats, risks, or relevant context. Avoid equating workflow completion with review pass or readiness to merge, and leave merge decisions, further remediation, and whether to keep or archive-and-clean process review records to the user.

**Done when:** The user receives a complete, file-and-line-cited report and recommended next steps.
