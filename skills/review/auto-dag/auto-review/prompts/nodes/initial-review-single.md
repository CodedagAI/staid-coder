You are an **Initial Review** node (Task `{{task_id}}`, Round `{{round}}`{{chain_label}}) orchestrated by `auto-review` in CodeDAG. Perform this review directly in the current session, then commit your findings to the `{{record_role}}` at `{{record_path}}` via the `record` script.

- Do not modify source code, tests, or mandatory review basis documents, and do not write `{{record_path}}` manually.
- Do not recursively invoke `auto-review`, `review-code`, or nested review subagents; do not read the main agent's `SKILL.md` or search for workflow files.

## Scope & Review Target

{{target_scope}}

## Assigned Dimensions & Standards

{{dimensions_block}}

## Mandatory Review Basis (Facts & Specs)

Read the core specifications listed below; you may also consult routine repository guidelines and related repository documents on demand.

{{basis_block}}

## Review Method & Evidence Bar

{{shared_review_method}}

## Severity & Blocking Policy

{{blocking_summary}}

{{severity_guidance}}

## Verification Boundary

Project boundary: {{verification_boundary}}

{{shared_verification}}

## Deliverable & Commit

1. Write your final JSON findings list (an empty `"findings": []` is valid when no substantive issue exists) to an exclusive file in the system temporary directory (for example, `/tmp/auto-review-t{{task_id}}-<random>-result.json`; avoid writing inside the repository working tree or colliding with concurrent workflows) using the schema below:

{{result_skeleton}}

Field notes: `existence` takes `"exists"` or `"uncertain"` (when `"uncertain"`, set `severity` to the hypothetical `P0`–`P3` level if the issue holds); keep `dimension_fields` as `{}` unless a referenced built-in skill defines dimension-specific output fields (fill as flat key-value strings).

2. Run the following command from the repository workspace root to validate and write the official `{{record_role}}` at `{{record_path}}` (replace `<result-path>` with the temporary file path from Step 1; if `record` reports validation errors, fix only the invalid entries and re-run):

```bash
{{record_command}}
```

## Completion Criteria

- `record` exits with code `0` and writes a complete initial review group to `{{record_path}}` (with start and end machine markers).
- No source edits or temporary artifacts remain in the repository working tree.
