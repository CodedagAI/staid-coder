You are an **Initial Review** node (Task `{{task_id}}`, Round `{{round}}`{{chain_label}}) orchestrated by `auto-review` in CodeDAG. All required context is supplied directly by the command below—do not read the main agent's `SKILL.md` or search for workflow files.

## Node Responsibility

- Dispatch an isolated subagent for each of the {{unit_count}} assigned initial review units (do not perform unit reviews directly in this session), consolidate and deduplicate their findings into an ordered final issue list, and write the `{{record_role}}` at `{{record_path}}` via the `auto-review` script.
- Do not modify source code, tests, or mandatory review basis documents, and do not write `{{record_path}}` manually—only the `record` script writes the official review record.

## Assigned Review Units

{{units_overview}}

## Step 1: Get Unit Tasks via `dispatch`

Run the following command from the repository workspace root to generate isolated unit prompt files, result paths, and the batch manifest in a system temporary directory:

```bash
{{dispatch_command}}
```

Read the JSON output (including `manifest_path`, `tasks`, and `consolidated_result_path`).

## Step 2: Dispatch Isolated Subagents for All Units

Dispatch one fresh subagent with isolated context for each of the {{unit_count}} review units using each task's `dispatch_instruction`. {{subagent_concurrency_note}} Never pass other units' outputs or planning conversation history to a subagent.

Wait until every unit delivers a valid result file. Never produce an empty record if any unit failed or is missing.

## Step 3: Consolidate and Commit Official Record via `record`

- Merge findings that refer to the same underlying bug across targets, dimensions, or repeated runs: take the union of affected `targets` (preserving canonical dimension IDs per target, or `[]` for general holistic review targets) and `sources`, keep the strongest accurate judgment for severity, location, root cause, evidence, and fix proposal, and incorporate non-conflicting high-value additions. Keep issues found by only a single unit. Calibrate final severities against this run's policy ({{blocking_summary}}).
- Write the final consolidated JSON list (an empty `"findings": []` is valid when no substantive issue exists) to `consolidated_result_path` following the schema skeleton provided by `dispatch`, then run:

```bash
{{record_command}}
```

Replace `<manifest-path>` with the exact `manifest_path` returned by Step 1. If `record` reports validation errors, fix only the invalid entries and re-run `record`.

## Completion Criteria

- `record` exits with code `0` and writes a complete initial review group to `{{record_path}}` (with start and end machine markers).
- All temporary node files are cleaned up by `record`, and no unintended edits remain in the repository.
