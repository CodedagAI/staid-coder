# Configuration Reference

This reference documents the `auto-review` JSON draft schema, field rules, and workflow reuse/rebuild commands. For parameter trade-offs, see [Planning Guide](planning.md); for mid-run resumption after interruptions, see [Resumption Reference](resumption.md). Run `python3 -B <skill-dir>/scripts/auto_review.py <subcommand> --help` for full CLI flags.

## 1. Exporting Draft Templates and Examples

When starting a new review, export an editable draft template populated with all decision fields and defaults instead of hand-writing JSON from scratch (missing project facts are left as blank placeholders and listed in `missing_required_facts`):

```bash
# Export an editable draft template from a built-in preset (scoped per topic to avoid cross-session overwrites)
python3 -B <skill-dir>/scripts/auto_review.py plan --preset multi-dimension --save /tmp/auto-review-<topic>-draft.json --json

# Export a blank all-fields draft template without a preset
python3 -B <skill-dir>/scripts/auto_review.py plan --blank --save /tmp/auto-review-<topic>-draft.json --json
```

A minimal valid draft requires only three project facts: `targets`, `verification`, and `record_file_prefix` (`basis` is optional; if the user simply says "review the latest commit", the main agent proposes safe repository-appropriate `verification` and `record_file_prefix` values and echoes them during confirmation). Omitted strategy fields fall back to engine defaults (general holistic review `dimensions: []`, 1 round, single `default` node, `consensus` timing with depth 7, blocking `P1`, and `isolated-branches`); to start from a built-in preset instead, simply add `"preset": "<name>"`:

```json
{
  "targets": [{"scope": "Latest commit on the current branch"}],
  "verification": "Allow local builds and unit tests only; forbid external write operations.",
  "record_file_prefix": "docs/reviews/latest-commit-review"
}
```

Multi-target, cross-model, custom dimension, and node override configuration:

```json
{
  "scope": "Refund API changes and tests vs main",
  "targets": [
    {"id": "python", "scope": "sdk/python/"},
    {"id": "javascript", "scope": "sdk/javascript/"},
    {"id": "go", "scope": "sdk/go/"}
  ],
  "basis": [{"path": "docs/refund-api.md", "for": ["product"]}],
  "dimensions": [
    "correctness",
    "security",
    {"id": "api-compat", "name": "API Compatibility", "criteria": "Preserve published signatures and error contracts."},
    {"id": "i18n", "name": "Localization Copy"}
  ],
  "rounds": 2,
  "initial": {
    "runs": [
      {"agent": "claude", "mode": "auto"},
      {"agent": "codex", "mode": "approve-for-me"}
    ],
    "node_by": ["target", "run"]
  },
  "synthesis_agent": {"agent": "claude", "mode": "auto"},
  "remediation": {
    "chain_by": "shared",
    "timing": "consensus",
    "depth": 9,
    "agents": [
      {"agent": "claude", "mode": "auto"},
      {"agent": "codex", "mode": "approve-for-me"}
    ]
  },
  "blocking": "P1",
  "verification": "Local SDK test suites with mocked payment endpoints.",
  "record_file_prefix": "docs/reviews/refund-review",
  "workflow": {
    "executionMode": "isolated-branches",
    "maxConcurrency": 3,
    "taskAutoAccepted": "always",
    "dagAutoAccepted": "none"
  },
  "overrides": [
    {
      "match": {"role": "remediation", "pass": "last"},
      "set": {"autoAccepted": "none"}
    }
  ]
}
```

## 2. Key Schema Rules

- **`targets`:** Required non-empty array. Keep each `scope` concise by commit and change semantics rather than listing individual file paths. With 1 target, `id` may be omitted (master record `<prefix>-r{round}.md`); with 2+ targets, every `id` must be unique and match `^[a-z0-9][a-z0-9-]{0,31}$`. Targets may override `dimensions` and append target-specific `basis`.
- **`basis`:** Optional array of mandatory review basis docs (omit when none are strictly required). Include only core product, architecture, UI, or test specs without which the main review cannot be judged accurately; avoid routine repository guidelines (such as `AGENTS.md`, `CLAUDE.md`, `REVIEW.md`, etc.) or general background docs. Accepts path strings or `{"path": "...", "for": ["product"], "note": "..."}` objects; omit `for` for general mandatory basis docs.
- **`dimensions`:** Optional. Setting `[]` (or omitting `dimensions` without a preset) runs general holistic review (1 unit per target, no fixed dimensions, incompatible with `"dimension"` in `initial.node_by`). When specifying dimensions, built-in items accept only the 9 canonical English IDs, custom dimension objects accept `id`, `name`, and optional `criteria`, and nested arrays of 2+ dimensions define joint review units (e.g., `[["correctness", "consistency"], "security"]`). Duplicate dimensions within the same target fail validation—use `initial.runs` for independent repeat reviews.
- **`initial.runs` / `synthesis_agent` / `remediation.agents`:** Accepts `"default"`, `"claude"`, `"codex"`, or an object `{"agent": "...", "mode": "...", "model": "...", "effort": "..."}`. Across multiple rounds, `remediation.agents` rotates by both pass number and round number—shifting the starting slot by one each round so odd and even rounds swap the starting remediation model in dual-model setups; when `initial.runs` has a single entry that belongs to a multi-agent `remediation.agents` list, initial review also rotates across rounds in lockstep so every round's first remediation pass stays distinct from initial review. Any round or node can be pinned or overridden via `overrides`.
- **`remediation.timing` and `depth`:** `"consensus"` requires `depth >= 3`; `"immediate"` schedules 1 remediation pass per round and rejects any `depth` field.
- **`blocking`:** Scalar threshold `"P0"`, `"P1"`, `"P2"`, or `"P3"` (default `"P1"`).
- **`verification`:** Required non-empty string stating allowed verification commands, test environments, and side-effect boundaries; when the user leaves this unstated, the main agent proposes a safe boundary for the repository and echoes it during confirmation.
- **`record_file_prefix`:** Required non-empty string (with or without a preset). Must be a Git-trackable repository-relative path; paths under `.codedag/`, `.git/`, or untracked `.gitignore` matches are rejected so records pass across isolated branches and stay in sync on rollbacks. If process records should not land on the main branch, archive them locally and clean them up after summarizing (see [Review Methodology & Result Interpretation](review-methodology.md)). When the user leaves it unstated, the main agent proposes a path matching the repository's doc conventions and review topic and echoes it during confirmation.
- **`subagent_concurrency`:** Optional positive integer (`>= 1`, defaults to `4` when omitted) setting the total concurrent subagent limit across active nodes at any time; during rendering, the script divides it automatically across the actual parallel nodes in the initial phase and the remediation phase independently and writes the resulting per-node cap into multi-unit initial review and remediation node prompts. Exporting a draft via `plan --preset/--blank --save` automatically pre-fills the value recommended from static local CPU core count and total physical RAM.
- **`workflow`:** Optional object supporting `executionMode` (`"isolated-branches"` or `"shared-workspace"`), `baseRef`, `maxConcurrency` (caps concurrent CodeDAG nodes / top-level agent sessions / workspaces only; subagents dispatched inside a node are additional), `excludeWorkspaces`, `taskAutoAccepted`, `dagAutoAccepted`, and `mergeConflictAgent`.
- **`overrides`:** Optional array evaluated in order after task expansion. `match` supports `role`, `agent` (matching the task's current effective agent), `round`, `chain`, `target`, `dimension_group`, `run`, and `pass` (positive integer or `"last"`). Each rule must provide `set`, `append_node_instructions`, or both: `set` overrides `agent`, `mode`, `model`, `effort`, or `autoAccepted` (conflicting values for the same task field fail validation); `append_node_instructions` appends supplemental instructions to the end of matched top-level node prompts (takes precedence over default rules above when they conflict, provided the script protocol and review record integrity remain intact; applies to top-level nodes only and is not automatically written into dispatched operation prompt files; multiple matched rules concatenate in order). Zero-hit rules emit warnings.

## 3. Workflow Reuse and Rebuild

`--config`, `--preset`, `--from`, and `--blank` are mutually exclusive. Snapshots intentionally omit local `skills_root` so rebuilds resolve skills cleanly in the current environment (pass `--skills-root` for a one-off override):

```bash
# Export an editable draft from a prior workflow snapshot
python3 -B <skill-dir>/scripts/auto_review.py plan --from .codedag/dags/old.yaml --save /tmp/auto-review-<topic>-draft.json

# Rebuild directly against current templates and local installed skills
python3 -B <skill-dir>/scripts/auto_review.py render --from .codedag/dags/old.yaml --output .codedag/dags/rebuilt.yaml --validate
```
