---
name: review-code-maintainability
description: "Review whether code structure increases the long-term cost of understanding, modifying, verifying, or extending the codebase. Use when changes may introduce structural maintainability risks."
---

# Code Maintainability Review

## Review Boundaries

- **Review Target**: Code structures within the current scope that increase the long-term cost of understanding, modifying, verifying, or extending the codebase.
- **Exclusions**: Do not review Necessity issues unrelated to maintainability, Consistency issues unrelated to maintainability, product behavior deviating from design, logic correctness, architecture alignment, performance, security, or implementation style. Report an issue as a maintainability finding only when it increases structural maintenance cost.
- **Substantiveness & Cost-Benefit Threshold**: Evaluate against the project's actual scale and evolution needs. Omit outright—without outputting as low-priority suggestions—theoretical edge cases with negligible real-world probability, style preferences, or suggestions whose changes would introduce noticeable extra complexity and maintenance cost for limited benefit.
- **Report Only, Do Not Modify**: Provide the issue, evidence, rationale, and structural adjustment suggestions without directly modifying code.

## Division of Responsibilities with Adjacent Code Reviews

### Report in Both

If the same issue also falls under Necessity review (`review-code-necessity`) or Consistency review (`review-code-consistency`) and simultaneously creates a structural maintenance risk, both this skill and the corresponding skill may report it. This skill describes only the structural risk, impact scope, and structural adjustment recommendations from a Maintainability perspective.

Output only Maintainability findings within this skill's remit; do not mention that excluded issues should be handled by other skills.

## Typical Structural Risks

When evaluating the structural risks below, first verify whether the risk holds against the product design, technical architecture, public interface contracts, test list, actual call paths, and current review scope rather than judging by personal preference or historical habit; then confirm whether it concretely hinders handoff, localized modification, code review, verification, or future extension, splitting findings into maintenance-risk units that can be independently judged, modified, and verified. Consolidate multiple manifestations of the same root cause into a single finding rather than stacking separate findings per surface code snippet.

- **Hard-to-Trace Control Flow, Data Flow, & Call Chains**: Main paths and exception paths are tangled; actual entry points, exits, or call chains can only be confirmed via global search or runtime inference; data passes implicitly through intermediate objects, closures, global state, or side effects; call ordering relies solely on implicit conventions.
- **Implicit State Ownership & Parameter Rules**: Ownership of necessary state is unclear, with creation, update, cleanup, or synchronization rules scattered across multiple places; parameter lists, boolean flags, or configuration objects force callers to manage excessive combinatorial rules.
- **Leaky Encapsulation Boundaries**: Callers must understand internal paths, cache keys, state-machine phases, protocol fields, storage structures, or resource lifecycles to use the code correctly.
- **Unclear Responsibility Ownership & Change Boundaries**: A single function or module mixes multiple reasons to change, forcing localized edits to load excessive context; a single invariant is scattered across multiple modules or ownership boundaries, forcing future changes to manually synchronize multiple implicit rules.
- **Missing Verification Seams & Failure Diagnostics**: Core logic tightly couples to time, randomness, filesystem, network, global variables, or process state without clear dependency boundaries; tests must set up overly broad environments to cover localized behavior; errors lose diagnostic context as they propagate across layers.
- **Misleading Names, Comments, & Structural Signals**: Names, comments, directory layouts, or interface shapes obscure invariants, call ordering, boundary conditions, or design rationale, causing maintainers taking over the code to form the wrong mental model of its structure; do not report ordinary naming-style differences.
- **Other Structural Maintenance Risks**: The categories above are representative examples rather than an exhaustive list of structural maintainability issues. Any other issue that increases the long-term cost of understanding, modifying, verifying, or extending the code should be reported as a finding of this skill.

## Severity Levels

Determine severity by the structural degradation's impact on actual development operations: whether a maintainer taking over can still understand, modify, review, verify, and ship a localized requirement using current code, contracts, and tests, or must instead rely on tribal history, cross-ownership confirmation, global call-chain tracing, manual synchronization of implicit rules, or broad regression testing. A given structural risk category does not map to a fixed level; rate by how severely it impedes actual maintenance operations. If the caller specifies P0–P3 or blocking levels, inherit those labels while keeping the rationale strictly grounded in these maintenance impacts. Findings that pass the Substantiveness & Cost-Benefit Threshold must not be downgraded merely due to normal remediation effort, nor rated based on non-structural maintenance impacts or style preference.

- **P0**: Behavior, state sources, call chains, or responsibility boundaries within the current scope can no longer be reliably confirmed from the code, contracts, and tests. A maintainer taking over cannot propose a verifiable localized change, and continuing implementation depends on guesswork, oral history, or exhaustive manual inspection; structural boundaries, ownership, and verification seams must be rebuilt first.
- **P1**: Current or immediate follow-up changes cannot be completed locally and require repeatedly tracing across modules, ownership boundaries, state machines, or multi-layer side effects to assess impact. A localized requirement ripples across multiple implicit rules, handoff notes, review decisions, and regression checks; leaving it unaddressed will cause maintenance risk to spread in subsequent iterations.
- **P2**: The issue is confined to a single module, function family, call chain, state combination, or test seam. Someone familiar with the context can still modify and verify it, but must read extra implementation details, manually deduce implicit conventions, add ad-hoc verification, or carry elevated risk of unintended edits.
- **P3**: Structural clarity shows early low-impact degradation—such as slightly fuzzy responsibility boundaries, indirect dependencies, or names/comments that require reading the implementation to confirm meaning. It does not noticeably slow down handoff, review, modification, or verification today; output only when the area is about to change frequently or the caller requests low-impact items.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the implementation code within scope along with necessary supporting materials such as product design docs, technical architecture docs, public contracts, and tests. If `REVIEW.md` exists in the repository root or the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Confirm the relevant code behaviors, state, parameters, boundaries, and failure scenarios from the product design, technical architecture, public contracts, and current scope.
2. Identify candidate structural risks in the implementation code that may increase the long-term cost of understanding, modifying, verifying, or extending it.
3. Evaluate candidate issues against the typical structural risks to determine whether each holds, whether findings should be split, and how the code structure should be adjusted.
4. Prioritize findings by severity level, recording both the severity rationale and verification status.
5. Output the review results per Output Requirements.

## Output Requirements

- Every finding must rest on locatable evidence. You must personally verify readable call chains, state ownership, or type definitions inside the repository; avoid outputting unverified assumptions like "hard to maintain if modified elsewhere."
- If the caller specifies an output format, inherit that format and append only the information needed for maintainability judgment.
- Do not output issues that do not create structural maintenance risk, and do not mention that those issues should be handled by other skills.
- Each finding must include:
  - **Title**: Summarize the structural maintenance risk in one sentence.
  - **Evidence Location**: List the code or doc locations within scope that support the finding.
  - **Structural Issue**: Explain how the code is currently organized and why that organization increases maintenance risk.
  - **Impact**: Explain how the risk affects understanding, modification, verification, failure diagnosis, or extension.
  - **Recommended Changes**: Explain how to adjust the code structure.
  - **Severity**: Assign P0–P3 (or the caller's required blocking level) and state the rationale.
  - **Certainty & Verification**: Mark the finding as confirmed or suspected; when suspected, specify the missing evidence.
- When no findings exist, explicitly state that no actionable code maintainability issues were found within the current scope.
