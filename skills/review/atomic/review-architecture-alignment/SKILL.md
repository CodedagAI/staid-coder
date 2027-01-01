---
name: review-architecture-alignment
description: "Statically review whether actual code architecture aligns with the established architectural design. Use when verifying whether an implementation deviates from architectural constraints in a technical architecture doc, ADR, RFC, technical proposal, or interface contract; not applicable when no corresponding architectural basis exists."
---

# Architecture Alignment Review

## Review Boundaries

- **Review Target**: All architectural decision discrepancies between the architectural basis and the actual code architecture within the current scope that affect architectural semantics, downstream implementation constraints, or related structural properties.
- **Basis Artifacts**: Referred to below as the "technical architecture doc" or "architecture doc", encompassing any authoritative material carrying system structure, boundary constraints, and key technical decisions—such as a technical architecture doc, ADR, RFC, technical proposal, design doc, or interface and data contract. Identify basis artifacts by content semantics rather than filename; relevant sections in comprehensive docs also apply. Non-architectural specialized decisions or team conventions should be handled via `REVIEW.md` or custom review dimensions instead. When no such basis exists, the caller should skip this skill as appropriate; when invoked directly, review only against explicit user requirements or verifiable upstream constraints, and note that the basis is insufficient.
- **Exclusions**: Do not review Product Alignment, Test Alignment, Correctness, Consistency and duplication, Necessity, general Maintainability, Performance, Security, or implementation style; report these as Architecture Alignment issues only when they directly manifest as a divergence between the actual code architecture and the architecture doc.
- **Static Review**: Read only static materials such as docs, code, and diffs; perform no dynamic verification or runtime execution.
- **Report Only, Do Not Modify**: Provide the issue, evidence, judgment basis, resolution baseline, and detailed proposed changes without modifying files directly.

## Division of Responsibilities with Other Review Skills

- Actual product behavior diverging from product design intent belongs to Product Alignment (`review-product-alignment`).
- Actual test code diverging from the test list belongs to Test Alignment (`review-test-alignment`).
- Correct architectural goals with localized implementation logic bugs belong to Correctness (`review-code-correctness`).
- Code quality, duplication, necessity, performance, and security issues that do not affect architectural boundaries or public contracts belong to the corresponding specialized code review skills.

## Alignment Criteria

- **General Principle**: The technical architecture doc is the default evaluation baseline, not an immutable source of truth. Architecture review compares whether the documented architecture and the actual code architecture adopt different structural decisions for the same product goal; recommend updating the architecture doc only when the code architecture is clearly superior to the documented approach in architectural soundness; when the two represent competing trade-offs or the code cannot be shown clearly superior, defer to the architecture doc.
- **Upstream Constraints**: Architecture Alignment must defer to upstream constraints such as product design goals and published contracts. When the architecture doc, code, and upstream constraints conflict, first determine which architectural approach more reliably supports the upstream constraints before deciding which side should prevail.
- **Reporting Granularity**: Split findings by architectural discrepancies that can be independently judged, modified, and verified. Separate different modification targets or different adjustment directions into distinct findings; do not lump multiple independently actionable issues into one finding.
- **Honor overall context; focus on substantive architectural differences**: Interpret architectural intent in light of overall context, upstream/downstream constraints, and common sense—do not nitpick literal wording in isolation. Do not report findings when surface structure or implementation details differ without changing architectural semantics or downstream implementation constraints, or when the change cost clearly outweighs the benefit.
- **Default to modifying code**: If the architecture doc specifies structural decisions for the current scope and those decisions still support upstream constraints and system evolution needs, recommend modifying the code when it deviates.
- **Update the architecture doc**: If the code is not an accidental deviation, but forms a code architecture that is clearly superior to the documented approach in overall architectural soundness, recommend updating the architecture doc.
- **Both sides need adjustment**: If the architecture doc needs updating toward a sounder code approach while the code still contains independently addressable Architecture Alignment issues, report that both the doc and the code need adjustment; split into separate findings when they involve independent modification targets.
- **User or upstream design decision required**: Flag as requiring a user decision only when no applicable default evaluation baseline exists, or when adjusting in either direction would alter upstream design.
- **Out of scope for this skill**: If a discrepancy is substantively a product behavior mismatch, test list mismatch, localized logic bug, or general code quality, duplication, necessity, performance, or security issue, do not report it as an Architecture Alignment issue.

## Severity Levels

- If the caller specifies P0–P3 or blocking levels, inherit that standard; still base the severity rationale strictly on architectural drift impact—not on ordinary code bugs, implementation quality, or fix effort.
- When the caller does not specify levels, first determine what architecture the code has actually drifted into, then assign severity based on the drift's impact on architectural capability, downstream decisions, blast radius, and rollback cost. The source of drift—such as simplification, an unvetted alternative, a sounder practical approach, or a subtle deviation—does not directly determine severity.
- **P0**: The code has established a core architecture mutually exclusive with the documented architecture and breaks upstream design, public contracts, persistent data semantics, or cross-boundary collaboration; an architectural decision must be made before implementation continues.
- **P1**: A key architectural decision has drifted in a way that would cause the current delivery or immediate downstream nodes to adopt wrong boundaries, dependency directions, state/data ownership, or extension mechanisms; leaving it unaddressed will cause widespread rework or further spread, though it has not reached P0.
- **P2**: Substantive architectural drift exists, but its impact is contained within a local module, a single data flow, a single extension point, or a few internal boundaries; the current delivery can proceed, but alignment is required before reuse, extension, or use as a precedent.
- **P3**: Causes only low-risk architectural wording inconsistency or boundary ambiguity; neither alters downstream implementation constraints nor misleads near-term dependent work.
- If the actual code architecture is clearly superior to the documented approach, do not escalate severity merely for "deviating from the doc"; assign severity based on how much the stale doc would mislead downstream work, and recommend updating the doc. If the implementation merely omits key constraints or substitutes an unvetted architecture, increase severity based on capability degradation, spread risk, and rollback cost.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Read the specified technical architecture doc in full (if too long, read in chunks without skipping), together with the in-scope implementation code and necessary related materials such as product design docs and tests; if `REVIEW.md` exists at the repository root or along the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Extract the architectural decisions, public contracts, and boundary constraints required for the scope from the architecture doc.
2. Statically identify the actual code architecture from the implementation code and related files that reflect the real architecture.
3. Map doc-to-code correspondence per concrete architectural decision, retaining only substantive differences that affect system structure or architecture doc trustworthiness.
4. Determine per Alignment Criteria whether each discrepancy should be reported and whether it should be split.
5. Determine the resolution baseline and analyze detailed proposed changes: state whether to modify code, update the architecture doc, adjust both sides, or require a user or upstream design decision; when both sides have independent issues, split per Reporting Granularity or specify what each side must change, spelling out the architectural decisions, code boundaries, public contracts, and doc content to add, remove, restore, migrate, or rewrite.
6. Analyze priority according to Severity Levels and record the severity rationale.
7. Output the review results according to Output Requirements.

## Output Requirements

- Every finding must be grounded in locatable evidence; verify related readable code, docs, or configs in the repository firsthand, avoiding unverified assumptions like "will break the architecture if upstream modules do not enforce constraints."
- If the caller specifies an output format, inherit it and supplement only the information needed for Architecture Alignment judgment.
- Each finding must include:
  - **Title**: One-sentence summary of the Architecture Alignment issue.
  - **Discrepancy Summary**: Explain the inconsistency or omission between the architecture design basis and the actual code architecture.
  - **Evidence Location**: List locatable evidence supporting the finding.
  - **Architecture Design Basis**: State the design intent expressed by the architecture doc; if the architecture doc itself has issues, note the missing or invalidated architectural definition basis.
  - **Actual Code Architecture**: State the architecture actually adopted by the code and its substantive difference from the architecture doc.
  - **Impact**: Explain why the discrepancy matters and which downstream judgments or work it affects.
  - **Resolution Baseline & Proposed Changes**: State whether to follow the architecture doc, follow the actual code architecture, adjust both sides, or require a user or upstream design decision, and detail the proposed changes.
  - **Severity**: Assign P0–P3 or the caller-specified blocking level, with the severity rationale.
  - **Certainty**: Mark the finding as `Confirmed` or `Suspected`; if `Suspected`, state what evidence is missing.
- When no findings are identified, explicitly state that no actionable Architecture Alignment issues were found within the current scope.
