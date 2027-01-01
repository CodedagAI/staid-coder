# Planning Guide

This reference guides the main agent when analyzing targets, recommending presets and dimensions, selecting initial review grouping, and evaluating workspace concurrency.

## 1. Built-In Presets

The five built-in presets are convenient starting bundles, not a closed menu. With or without a preset, **every parameter can be customized and combined freely** in the JSON draft (see [Configuration Reference](configuration.md) for field syntax and examples).

Presets layer one capability at a time. All default to `remediation.timing: "consensus"` and `blocking: "P1"` (blocking `P0`–`P1`, meta-review `P0`–`P2`, exempt `P3`):

| Preset | Best For | Rounds | Initial Review | Default Dimensions | Depth | Single-Target Tasks |
|---|---|---:|---|---|---:|---:|
| `quick-demo` | Lowest-cost first tryout loop | 1 | Single node (`default`) | `[]` (general holistic review) | 3 | 4 |
| `lightweight` | Everyday lightweight changes without dimension splitting | 1 | Single node (`default`) | `[]` (general holistic review) | 7 | 8 |
| `multi-dimension` | Routine features and PRs using multi-dimension specialist skills | 1 | Single node (`default`) | Standard (6 dims; drop alignment dims without basis) | 7 | 8 |
| `dual-model-review` | High-risk core modules with parallel dual-model blind initial review | 1 | Parallel `claude` \|\| `codex` + synthesis | Comprehensive (9 dims; drop alignment dims without basis) | 9 | 12 |
| `multi-round` | Pre-release deep verification across 3 fresh-session rounds | 3 | Parallel `claude` \|\| `codex` + synthesis per round | Comprehensive (9 dims; drop alignment dims without basis) | 9 | 36 |

The first three presets leave agents at `default` so single-agent environments work out of the box. Whenever both `claude` and `codex` are installed locally, recommend enabling alternating cross-model remediation in the draft (zero extra tasks or worktrees required).

## 2. Customizable Parameters and Trade-Offs

Every planning axis below can be tailored independently in the draft (consult [Configuration Reference](configuration.md) for exact JSON fields and validation rules):

| Planning Axis | Config Keys | Meaning and Impact | Guidance |
|---|---|---|---|
| Scope, targets, and basis | `scope`, `targets`, `basis` | Defines review boundaries, whether to shard independent modules, and which design/test docs anchor alignment | See Section 4 |
| Review mode and dimensions | `dimensions` (overridable per target) | Chooses general holistic review, custom dimensions, built-in specialist skills, or joint dimension groups, affecting skill requirements and review granularity | See Section 3 |
| Review rounds | `rounds` | 1 round checks current changes; multiple rounds launch fresh-session rescans after prior fixes to catch regressions and missed issues, scaling total tasks linearly | Use 2–3 rounds for high-risk modules or pre-release verification |
| Remediation timing | `remediation.timing` | `consensus` (default) requires independent meta-review before editing and independent verification after fixing, preventing mis-fixes; `immediate` fixes directly in 1 pass per round to save tasks at the cost of skipping same-round verification | Default to `consensus`; use `immediate` only for low-risk edits or when a later round rescans |
| Remediation depth | `remediation.depth` | Applies to `consensus` only (`>= 3`), capping review/fix/rework exchanges per round; too shallow truncates disputes for manual follow-up, while generous depth auto-noops cheaply once converged | 3 for quick tryouts, 7 for routine work, 9 for complex or high-risk changes |
| Blocking threshold | `blocking` | Scalar `P0`–`P3` (default `P1`) setting the must-fix cutoff while automatically meta-reviewing one level below; stricter thresholds fix more issues with larger diffs and runtime, looser thresholds stop only critical defects | `P1` for routine PRs; `P2` for stricter release hardening |
| Initial grouping and chaining | `initial.node_by`, `remediation.chain_by` | Controls parallel initial splitting and shared vs. isolated remediation chains, trading isolation and parallelism against task count | See Sections 4 and 5 |
| Agent assignments and modes | `initial.runs`, `synthesis_agent`, `remediation.agents` | Controls parallel blind initial review, alternating cross-model remediation, and per-agent model, effort, and permission modes | See Section 6 |
| Execution mode, concurrency, and records | `workflow`, `subagent_concurrency`, `record_file_prefix` | Sets isolated branches vs. shared workspace, `baseRef`, node and subagent concurrency limits, excluded workspaces, auto-accept policy, and review record location | See Section 6 |
| Per-node overrides, gates, and instructions | `overrides` | Matches by role, `agent`, round, target, or pass (including `"last"`) to override agent/model/mode, set `autoAccepted: "none"` for manual gates, or append top-level node instructions via `append_node_instructions` (takes precedence over default rules without breaking the script protocol; not automatically passed to subagents) | Use whenever localized exceptions, manual gates, or custom top-level node dispatch instructions are needed |

## 3. Review Perspectives and Dimensions

`auto-review` does not require using the 9 built-in atomic dimensions. Three equal modes are supported:

- **General holistic review (`dimensions: []` or omitted):** Expands to 1 holistic review unit per target against all applicable basis docs and standard engineering practices; requires none of the 9 atomic review skills and fits quick tryouts, lightweight runs, or plain "review it normally" requests.
- **Custom dimensions:** Any user-defined dimensions (`{"id": "...", "name": "...", "criteria": "..."}`, where `criteria` is optional and may briefly note focus areas or point to basis docs / external skill paths); also independent of the 9 atomic review skills.
- **Built-in specialized dimensions (9 canonical English IDs):**
  - **General Code Dimensions (no prerequisite docs):** `correctness`, `necessity`, `consistency`, `security`, `performance`, `maintainability`.
  - **Spec Alignment Dimensions (enable only when matching basis exists):** `product`, `architecture`, `test`.

Recommended tiers when using built-in dimensions:

- **Minimal:** `product` if product docs exist, otherwise `correctness`, plus 1–2 focused dimensions matching change risk (such as `security` for auth changes).
- **Standard:** `correctness`, `necessity`, `consistency`, plus whichever alignment dimensions have matching docs in the repository.
- **Comprehensive:** Standard plus `security`, `performance`, and `maintainability`.

Discover **mandatory review basis** documents by semantic content rather than filename—include only core specification documents without which the main review cannot be judged accurately (such as the relevant product spec, architecture doc, test checklist, or UI spec). One document can back multiple alignment dimensions. Avoid placing routine repository guidelines (such as `AGENTS.md`, `CLAUDE.md`, `REVIEW.md`, etc.) or general background docs into `basis`, because execution nodes read repository conventions and related context on demand anyway. Omit alignment dimensions lacking mandatory basis in built-in recommendations; if the user explicitly names a built-in alignment dimension without matching basis, explain the gap and confirm whether to supply docs, pick another dimension, or switch to general holistic review.

## 4. Review Scope and Target Sharding

Inspect the actual diff and repository structure, summarize the review scope concisely by commit and functional semantics (avoid enumerating individual file paths in the draft or user summary), and decide whether multiple `targets` are genuinely needed:

- **Single target (default):** Combine files implementing one cohesive feature or behavior into one target; `target.id` may be omitted (runs on a single remediation chain with master record `<prefix>-r{round}.md`). When recommending a single target, avoid introducing "single-target", "multi-target", "sharding", or "remediation chaining" concepts to the user.
- **Multiple targets (optional):** Only when objects have independent implementations, test suites, or delivery boundaries (such as multiple language SDKs or independent modules), split them into separate targets with unique `id`s and explain the grouping rationale; target sharding takes priority over dimension-only splitting. Decide remediation chaining (`remediation.chain_by`) only when multiple targets are used:
  - **Shared chain (`"shared"`, default):** All targets share one round master record and remediation chain; prefer this when targets share underlying code or fixes may interact.
  - **Independent chains (`"target"`):** Each target gets its own master record and remediation chain for isolated branches and progress.

## 5. Initial Review Grouping (`initial.node_by`)

Initial review expands **inside each remediation chain** in two steps:

1. **Expand review units:** One review unit is the smallest independent review job, formed by `targets x dimension/joint-dimension groups x initial.runs` (under general holistic review `dimensions: []`, each target counts as 1 holistic review unit). For example, 1 target across 6 dimensions in 1 run yields 6 units; 2 targets across 3 dimensions reviewed independently by Claude and Codex yield 12 units.
2. **Assign units to initial nodes via `initial.node_by`:**
   - **Single initial node (1 node generated):** Writes the round master record directly without adding a synthesis node. When assigned 1 unit, the node performs the review inline; when assigned multiple units, it dispatches isolated subagents in parallel and deduplicates their findings inside the node.
   - **Multiple initial nodes (2+ nodes generated):** Each initial node handles its assigned units and writes a separate shard record, and the script automatically appends 1 synthesis node (run by `synthesis_agent`) to merge and deduplicate all shards into the master record once every initial node completes.

| Desired Shape | `node_by` | Node Behavior |
|---|---|---|
| Single self-synthesizing node | `[]` | Covers all units in the chain under one execution config and writes the master record directly |
| Node per target | `["target"]` | One node per target, followed by synthesis (recommended for multi-target shared chains) |
| Node per independent run | `["run"]` | One node per entry in `initial.runs` (allows distinct agents/models), followed by synthesis |
| Multi-target x multi-run | `["target", "run"]` | One node per target per run, followed by synthesis (recommended for multi-target + dual-model) |
| Node per dimension group | `["dimension"]` | One node per dimension or joint group, followed by synthesis (only for very large scopes needing per-dimension context isolation) |

**When to keep a single node vs. split into multiple nodes:**

- **Hard constraints:** One CodeDAG node can use only one execution config, so `node_by` **must** include `"run"` whenever `initial.runs` contains distinct agents, models, or permission modes (repeating the same model twice may either run two batches of subagents in one node or split by `"run"`). Targets using general holistic review (`dimensions: []`) have no dimension groups and cannot include `"dimension"` in `node_by`.
- **Single-node vs. multi-node trade-off:** For a single target with one initial model (such as `lightweight` or `multi-dimension`), default to `[]`—it avoids an extra synthesis node, and with only 1 worktree, parallel subagents inside one node run faster than multiple nodes queueing serially. Split via `["target"]`, `["run"]`, or `["target", "run"]` when reviewing multiple independent targets, running cross-model blind initial reviews, or when too many units would bloat a single node's context or warrant finer-grained retries (true multi-node parallelism requires multiple Git worktrees; see Section 6).

## 6. Execution Mode and Concurrency

- **`isolated-branches` (recommended):** Gives each node its own branch and workspace for clean diffs, rollbacks, and parallel execution. When parallelizable tasks exist, verify the available workspace count from `plan` (after `excludeWorkspaces`). If requested concurrency exceeds available workspaces—or only one workspace is available—present the choice between lowering concurrency or adding worktrees and re-running `cdg init`.
- **`shared-workspace`:** Reuses the current checkout directory without branch switching; suited for lightweight doc tasks or single-chain edits. When `baseRef` is set explicitly, the current checkout `HEAD` must match `baseRef`. When multiple independent remediation chains exist under `shared-workspace`, effective `maxConcurrency` is clamped to `1` to prevent fixes on one chain from racing with read-only checks on another.
- **Scope of `workflow.maxConcurrency`:** Caps how many CodeDAG nodes run simultaneously—that is, concurrent top-level agent sessions (and concurrent workspaces/worktrees under `isolated-branches`). Because each running node may still dispatch multiple parallel subagents internally, total concurrent agent activity including subagents can exceed `maxConcurrency`.
- **Subagent concurrency limit (`subagent_concurrency`):** Optional positive integer (defaults to `4` when omitted) setting the total concurrent subagent limit across active nodes at any time. During rendering, the script divides this limit automatically across the actual parallel nodes in each phase (for example, with a limit of `6`, two parallel initial review nodes each get `3`, while single-chain serial remediation nodes keep the full `6`) and embeds the per-node cap into multi-unit initial review and remediation prompts to prevent large batches from hitting API rate limits or exhausting local resources. `preflight` and `plan` recommend a value from static local CPU core count and total physical RAM (not transient load) and pre-fill it when exporting draft templates; the main agent echoes the limit and per-phase split under "How it lands" so the user can adjust it for machine load or API limits.
- **Multi-agent collaboration:** Separate two levels (all defaults below are recommendations that the user may adjust at will)—when `preflight` shows both `claude` and `codex` are available, **alternating agents across remediation passes** is recommended by default for every preset (no extra tasks or worktrees; multi-round workflows automatically swap the starting remediation model between odd and even rounds). When single-model initial review pairs with dual-model remediation, default the first remediation pass (meta-review) to the model different from initial review (for example, `initial.runs: ["codex"]` with `remediation.agents: ["claude", "codex"]`, or `["codex", "claude"]` when the user chooses `claude` for round-1 initial review); across multiple rounds, the single-model initial review also alternates per round in lockstep so every round's first remediation pass stays distinct from that round's initial reviewer. **Parallel dual-model initial review** (`dual-model-review` / `multi-round`, defaulting remediation to `["claude", "codex"]`) is chosen with the user according to risk, token budget, and worktree availability.
- **Handling uncommitted changes:** Automated code remediation requires a clean baseline for `isolated-branches`; avoid switching code fixes to `shared-workspace` to bypass uncommitted changes, because user edits and automated fixes would mix in one dirty workspace, breaking isolated rollback and fix-review baselines. When uncommitted changes exist, present three options tailored to the current branch and reluctance to commit early:
  1. **Commit locally on the current branch first (best default on feature branches; simplest):** Local-only without pushing and zero extra branch management; preserves a clear Git boundary between original edits and automated fixes for exact diffing and selective rollback (commits can still be combined before pushing if desired).
  2. **Create a temporary local branch with a checkpoint commit (recommended when on `main` or other mainlines, or when keeping the current branch untouched):** Leaves the original branch clean throughout execution while preserving isolated-branch safety, at the cost of extra branch creation, merge, and cleanup steps. After approval, merge directly to preserve the original-vs-fix commit boundary (safest) or squash into one clean commit if preferred (which erases that commit boundary); restoring an uncommitted diff via `git reset --soft` carries the highest risk—dropping commit protection makes edits easy to lose accidentally and removes the explicit checkpoint from branch history—and must run only after review approval and local record archiving.
  3. **Skip committing and abandon the `auto-review` pipeline for a one-off read-only `review-code` pass:** Leaves Git state untouched, but exits the entire automated workflow (no CodeDAG run, no multi-pass consensus, no automated edits or independent fix verification), returning only findings for the user to fix manually before committing.
