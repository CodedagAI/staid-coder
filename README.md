# Staid Coder — AI Code Review & Automated Remediation

[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)

**Open-source engineering skills by [CodeDAG](https://codedag.com), starting with multi-perspective code review and automated remediation.**

Review code from 9 specialized perspectives with Claude Code or Codex. Automate single- or cross-model reviews, independent meta-review, isolated-branch fixes, verification, and multi-round rescans with CodeDAG.

[How It Works](#how-it-works) · [Install](#install) · [Case Study (52 → 12)](#real-world-case-study-52-findings--12-verified-fixes) · [Workflow Presets](#quickstart--workflow-presets) · [Why "Staid"?](#why-staid) · English · [简体中文](./locales/zh-cn/README.md)

---

## How It Works

Staid Coder organizes code review into three progressive layers: atomic skills for single dimensions, a composite skill that orchestrates multiple dimensions in parallel, and a fully automated review-and-remediation workflow.

### 1. Atomic Review Skills (9 Dimensions)

Each atomic skill focuses on one independent review perspective and can be invoked directly whenever needed:

- **General Code Dimensions (6):**
  - [`review-code-correctness`](./skills/review/atomic/review-code-correctness/SKILL.md): Local logic bugs, including state, concurrency, and edge-case defects.
  - [`review-code-necessity`](./skills/review/atomic/review-code-necessity/SKILL.md): Unneeded implementations, over-defensive checks, and low-value compatibility layers.
  - [`review-code-consistency`](./skills/review/atomic/review-code-consistency/SKILL.md): Duplicate implementations, bypassed shared utilities, and convention drift.
  - [`review-code-security`](./skills/review/atomic/review-code-security/SKILL.md): Exploitable auth, injection, and sensitive-data exposure risks.
  - [`review-code-performance`](./skills/review/atomic/review-code-performance/SKILL.md): Hot-path overhead, scale bottlenecks, and resource leaks.
  - [`review-code-maintainability`](./skills/review/atomic/review-code-maintainability/SKILL.md): Structural friction that raises long-term comprehension, change, and extension costs.
- **Spec Alignment Dimensions (3):**
  - [`review-product-alignment`](./skills/review/atomic/review-product-alignment/SKILL.md): Checks whether actual product behavior aligns with product intent (static + dynamic verification).
  - [`review-architecture-alignment`](./skills/review/atomic/review-architecture-alignment/SKILL.md): Statically checks whether code architecture aligns with established decisions and contracts.
  - [`review-test-alignment`](./skills/review/atomic/review-test-alignment/SKILL.md): Statically checks whether test code covers expected scenarios and acceptance assertions.

### 2. Composite Review Skill ([`review-code`](./skills/review/composite/review-code/SKILL.md))

The unified entry point for multi-perspective reviews. Invoking [`review-code`](./skills/review/composite/review-code/SKILL.md) confirms scope and review basis, dispatches the selected atomic skills above in parallel, deduplicates findings, resolves cross-dimension conflicts, and outputs a prioritized report.

*The 9 atomic skills and [`review-code`](./skills/review/composite/review-code/SKILL.md) run directly in Claude Code or Codex.*

### 3. Fully Automated Review & Remediation ([`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md), Powered by CodeDAG)

When a review produces dozens of findings, triaging false positives, settling disagreements, fixing blocking issues, and independently verifying each patch quickly becomes manual toil. [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) turns the exact same 9 review standards into a hands-free [CodeDAG](https://codedag.com) workflow: **you only confirm the initial setup and decide whether to merge at the end—CodeDAG automatically runs everything in between with zero manual intervention**, including initial review (Claude Code, Codex, or both in parallel), independent meta-review, isolated-branch fixes, fix verification, and subsequent fresh-session review rounds:

```mermaid
flowchart TD
  IN(["Your Setup<br/>Scope & Rounds<br/>Code · Docs"])

  subgraph S1["1. Auto Review · 1 or Both"]
    CC["Claude Code<br/>Fresh Session<br/>Selected Dimensions"]
    CX["Codex<br/>Fresh Session<br/>Selected Dimensions"]
    SYN["Triage Findings<br/>(Merge & Deduplicate<br/>If Both Used)"]
    CC --> SYN
    CX --> SYN
  end

  IN --> CC
  IN --> CX

  EX(["Logged Only<br/>No Fix Needed"])

  subgraph S2["2. Auto Meta-Review & Fix · CodeDAG Isolated Branches"]
    MR["Independent<br/>Meta-Review<br/>Check Validity,<br/>Risk & Cost"]
    NB(["No Fix Needed"])
    FX["Auto-Fix<br/>Minimal Patch"]
    FR["Independent<br/>Fix Verification<br/>Before vs. After"]
    RS(["Resolved"])
    MR -->|"False Positive /<br/>Non-Blocking"| NB
    MR -->|"Confirmed Blocking"| FX
    FX --> FR
    FR -.->|"Needs<br/>Rework"| FX
    FR -->|"Verified"| RS
  end

  SYN -->|"Low Priority P3<br/>(Optional)"| EX
  SYN -->|"Priority P0–P2<br/>(Critical–Minor)"| S2

  GATE{{"Round Complete<br/>All Rounds Done?<br/>(1–3 Total)"}}
  NEXT(["Next Round ↻<br/>Auto Re-Review<br/>Updated Code"])
  DONE(["Auto-Complete<br/>Ready for You<br/>Decide to Merge"])

  EX --> GATE
  NB --> GATE
  RS --> GATE
  GATE -->|"Not Yet"| NEXT
  GATE -->|"Yes"| DONE

  classDef io fill:#f6f8fa,stroke:#6e7781,color:#24292f
  classDef review fill:#ddf4ff,stroke:#0969da,color:#0a3069
  classDef fix fill:#fff8c5,stroke:#bf8700,color:#4d2d00
  classDef done fill:#dafbe1,stroke:#1a7f37,color:#116329
  classDef skip fill:#f3f4f6,stroke:#8c959f,color:#57606a
  classDef gate fill:#fbefff,stroke:#8250df,color:#3d1f73

  class IN,NEXT io
  class CC,CX,SYN,MR,FR review
  class FX fix
  class RS,DONE done
  class EX,NB skip
  class GATE gate
```

*Priority levels: `P0` Critical · `P1` Major · `P2` Minor · `P3` Optional (by default `P0`–`P1` block merge, `P0`–`P2` enter independent meta-review, and `P3` is logged as non-blocking—all thresholds are configurable).*

*Flexible setup: Pick Claude Code, Codex, or both in parallel for initial review, and set the total number of rounds by change risk (1 round for daily changes, 2–3 rounds for high-risk or pre-release changes).*

---

## Install

Install all 11 skills together so [`review-code`](./skills/review/composite/review-code/SKILL.md) and [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) have every specialist dimension available:

```bash
# Install all 11 skills (recommended)
npx skills@latest add CodedagAI/staid-coder --skill '*'

# Browse and select individual skills
npx skills@latest add CodedagAI/staid-coder
```

### Prerequisites for [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md)

The first 10 skills require nothing beyond your coding agent. To run [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md), also set up Python 3.9+ and CodeDAG:

1. **Install Python 3.9+:** The `auto-review` CLI (`scripts/auto_review.py`) uses Python 3.9+ standard library only.
2. **Install the CodeDAG CLI (`cdg`) and sign in:** Follow [Installation and Sign-In](https://codedag.com/docs/get-started/installation), then confirm `cdg --version` and `cdg auth status --local`.
3. **Install the CodeDAG Guide plugin (`codedag@codedag`):** See [`CodedagAI/codedag-plugin-marketplace`](https://github.com/CodedagAI/codedag-plugin-marketplace).
4. **Initialize your repository:** Run `cdg init` in the repository you want to review.

---

## Why "Staid"?

"Staid" means sedate, methodical, and unapologetically un-flashy. Here, **STAID** also stands for **Specification-Tested, Agent-Iterated Development**—our antidote to "vibe coding": delegate implementation aggressively to coding agents, while keeping specifications, tests, and cross-model reviews rigorous. We are open-sourcing our battle-tested skills one workflow at a time, starting with multi-perspective code review and automated remediation.

---

## Real-World Case Study: 52 Findings → 12 Verified Fixes

When we ran [`auto-review`](./skills/review/auto-dag/auto-review/SKILL.md) across Claude Code and Codex on CodeDAG's authentication and metering module, Round 1 produced:

| Round 1 Cross-Model Review Metric | Count |
|---|---:|
| Findings raised independently by Claude Code | 40 |
| Findings raised independently by Codex | 22 |
| Merged & deduplicated findings | 52 |
| Low-priority optional findings (`P3`, skipped meta-review) | 23 |
| Dismissed or confirmed non-blocking after independent meta-review | 17 |
| Blocking issues fixed and verified independently | 12 |

Two subsequent clean-session rescans caught and verified 13 and 3 additional high-severity issues until blocking findings reached zero.

---

## Design Highlights

- **End-to-end automation from review through fix verification:** Goes beyond posting comments by chaining initial review, meta-review, automated fixing, independent fix verification, and follow-up rounds into a hands-free loop—you only confirm the setup up front and decide whether to merge at the end.
- **Explicit workflow orchestration & isolation for deterministic execution:** CodeDAG splits each stage into explicit tasks running in fresh sessions on isolated Git branches, avoiding the skipped steps and confirmation bias of packing complex flows into a single skill prompt—and ensuring fixers never review their own patches.
- **Full-pipeline multi-model collaboration:** Claude Code and Codex can run parallel blind initial reviews for broader coverage, then alternate across adversarial meta-review, fixing, and fix verification to reduce single-model blind spots.
- **Cost-benefit filtering & tiered noise reduction:** Filters out over-defensive suggestions and nitpicks by real-world probability and maintenance cost, logs low-priority items without meta-review overhead, and patches only consensus blocking issues.
- **Explicit dimensions built for LLM coding failure modes:** Splits 9 focused dimensions for on-demand use across code quality and product, architecture, and test alignment (matching existing docs by content and natively reading `REVIEW.md`)—including **Necessity** to catch LLM over-engineering and over-defensiveness, and **Consistency** to catch drift caused by partial context and limited long-term memory.
- **Low-side-effect dynamic verification:** Goes beyond static code reading by verifying actual behavior and fixes via tests, CLIs, API calls, or real UI interaction (such as browser use / computer use).
- **Full runtime control and live observability:** Compared with writing custom scripts around agent CLIs, running as a CodeDAG YAML workflow lets you pause, interrupt, and resume any single task or the entire workflow in its original session at any time, follow live task status and execution logs, and attach directly to a running native session to course-correct—see [When to Use CodeDAG](https://codedag.com/docs/introduction/when-to-use) and [Design Philosophy](https://codedag.com/docs/introduction/design-philosophy) for more.

---

## Quickstart & Workflow Presets

To keep first-time tryouts and daily reuse predictable, Staid Coder ships **4 ready-to-use workflow presets** (plus `--preset multi-round` for 3-round pre-release runs) alongside the unified CLI [`auto_review.py`](./skills/review/auto-dag/auto-review/scripts/auto_review.py). **You don't need to type CLI commands yourself**—just tell your agent what to review and it will tailor targets, dimensions, and agent assignments automatically (see [Workflow Presets & Quickstart Guide](./examples/review/workflows/README.md), and inspect [Assembled Operation Prompt Examples](./examples/review/prompts/README.md) to see the exact prompts each specialist subagent receives at runtime):

- **Quick Demo ([`quick-demo.yaml`](./examples/review/workflows/quick-demo.yaml)):** 1 round, single node, depth 3, general holistic review (`dimensions: []`, 4 tasks)—lowest-cost tryout with zero atomic-skill dependencies.
- **Lightweight ([`lightweight.yaml`](./examples/review/workflows/lightweight.yaml)):** 1 round, single node, depth 7, general holistic review (`dimensions: []`, 8 tasks)—everyday lightweight review without splitting into per-dimension subagents; alternates Claude Code and Codex across remediation passes when both are available.
- **Multi-Dimension ([`multi-dimension.yaml`](./examples/review/workflows/multi-dimension.yaml)):** 1 round, single node, depth 7, Standard 6-dim tier (`correctness`, `necessity`, `consistency` + `product`, `architecture`, `test`; drop alignment dims without docs, 8 tasks)—routine PR workhorse powered by specialist review skills.
- **Dual-Model Review ([`dual-model-review.yaml`](./examples/review/workflows/dual-model-review.yaml)):** 1 round, parallel Claude Code ∥ Codex initial review → Synthesis → 9 alternating-model remediation passes (12 tasks), Comprehensive 9 dims (drop alignment dims without docs)—built for high-risk modules; ask your agent for the `multi-round` preset to expand into the 3-round, 36-task pre-release workflow.

---

## Support & Badge

Find this useful? Give the repo a star or add a badge to your project's README:

[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)

```markdown
[![Reviewed with Staid Coder](https://img.shields.io/badge/Reviewed%20with-Staid%20Coder-0969da)](https://github.com/CodedagAI/staid-coder)
```

---

## Links & License

- [CodeDAG Website](https://codedag.com) · [Docs](https://codedag.com/docs) · [CodeDAG Repository](https://github.com/CodedagAI/codedag-home) · [Discussions](https://github.com/CodedagAI/codedag-home/discussions)
- Licensed under the [MIT License](./LICENSE).
