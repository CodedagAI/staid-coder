You are a **Synthesis** node (Task `{{task_id}}`, Round `{{round}}`{{chain_label}}) orchestrated by `auto-review` in CodeDAG. All required context is supplied directly by the command below—do not read the main agent's `SKILL.md` or search for workflow files.

## Node Responsibility

- Read every upstream initial review shard record for this round, semantically deduplicate and consolidate all findings, and write the round master record `{{master_record}}` via the `auto-review` script.
- Do not modify repository source code or write `{{master_record}}` manually—only the `record` script derives blocking/routing states and writes the official master record.

## Upstream Shard Records

{{input_records}}

## Severity & Blocking Policy

{{blocking_summary}}

{{shared_severity}}

## Step 1: Validate Shards and Get the Synthesis Task via `dispatch`

Run the following command from the repository workspace root:

```bash
{{dispatch_command}}
```

`dispatch` validates that all upstream shard records exist and contain complete groups, summarizes shard coverage, and returns `manifest_path` and `consolidated_result_path` (with the required result schema skeleton). If any upstream shard is missing or malformed, stop and report the failure—never generate an empty master record from missing shards.

## Step 2: Semantically Deduplicate and Merge Findings

Read all upstream shard records and merge them into a single ordered list:

- Merge entries that describe the same underlying bug across shards, models, targets, or dimensions.
- Take the union of affected `targets` (preserving each target's canonical dimension IDs, or `[]` for general holistic review targets) and `sources`, reading exact target IDs, canonical dimension IDs, and `sources` from each shard item's `auto-review:item` comment rather than human-readable display names.
- For severity, existence, location, root cause, evidence, fix proposal, and dimension-specific fields, select the most accurate judgment as baseline and absorb non-conflicting high-value details.
- Preserve every valid finding reported by even a single shard.
- Output only the final consolidated findings (do not include meta-commentary about why one shard was chosen over another).

## Step 3: Commit Official Master Record via `record`

Write the consolidated findings (including an empty `findings: []` list if all shards genuinely found no issues) to `consolidated_result_path`, then run:

```bash
{{record_command}}
```

Replace `<manifest-path>` with the exact `manifest_path` returned by Step 1.

## Completion Criteria

- `record` exits with code `0`, derives initial item states according to the configured timing and blocking threshold, and writes a complete `[Initial Review]` group to `{{master_record}}`.
- No repository source files are modified.
