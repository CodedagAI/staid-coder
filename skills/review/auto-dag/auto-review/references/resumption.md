# Resumption Reference

Consult this reference only when a prior review workflow stopped mid-run, exhausted its remediation depth with unresolved items, or needs to continue from retained outputs. Prefer CodeDAG's native retry/recovery per `codedag-guide` whenever the original workflow can be recovered in place; skip this file for new reviews or topology reuse on a new scope—see [Configuration Reference](configuration.md) instead.

## 1. Pre-Resumption Checks

Before generating a continuation workflow, verify three facts:

- **Retained outputs and baseline:** Confirm which tasks were accepted, which branch or commit holds those outputs (to pass as `base_ref`), and that every retained master or shard record is readable in that baseline.
- **Unrecorded edits:** If code edits were made without committing a complete record group, inspect the working tree against the affected issues first so fixes are not duplicated.
- **Source workflow snapshot:** Resumption reads the config snapshot and record bindings embedded in the original workflow, preserving round numbering, issue IDs, record prefixes, and round/pass agent rotation.

## 2. Three Resumption Modes (`--resume`)

Provide a separate resume JSON file. Single-chain workflows may place fields at the top level; multi-chain workflows use an `entries` array keyed by `chain`, with optional top-level `base_ref` and `source_workflow`:

- **Partial initial review completed (`initial_partial`):** Re-schedules only missing initial review groups; synthesis reads all retained plus newly generated shard records while depending only on the newly scheduled initial nodes. Every entry in `completed_groups` (group ID or shard path) must be readable in the resume baseline.
  ```json
  {
    "mode": "initial_partial",
    "round": 1,
    "completed_groups": ["python-run1", "go-run1"],
    "base_ref": "integration-branch"
  }
  ```
- **Remediation passes remaining (`remediation`):** Skips initial review and synthesis for that round, continuing on the existing master record with original issue IDs and pass-based agent rotation. Omit `next_pass` to infer the next pass from the last complete group, and optionally pass `extra_passes` or `total_passes` to extend remediation depth.
  ```json
  {
    "mode": "remediation",
    "round": 1,
    "extra_passes": 2,
    "base_ref": "integration-branch"
  }
  ```
- **Next review round (`next_round`):** Preserves round numbering and review scope, starting from `from_round` on top of `base_ref`.
  ```json
  {
    "mode": "next_round",
    "from_round": 2,
    "base_ref": "integration-branch"
  }
  ```

## 3. Preview and Render Commands

Preview retained artifacts and remaining tasks first, then render and validate the continuation workflow:

```bash
python3 -B <skill-dir>/scripts/auto_review.py plan \
  --from .codedag/dags/orig.yaml \
  --resume /tmp/auto-review-<topic>-resume.json --json

python3 -B <skill-dir>/scripts/auto_review.py render \
  --from .codedag/dags/orig.yaml \
  --resume /tmp/auto-review-<topic>-resume.json \
  --output .codedag/dags/resumed.yaml --validate --summary
```
