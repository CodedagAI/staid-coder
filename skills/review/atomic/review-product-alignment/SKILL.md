---
name: review-product-alignment
description: "Review whether actual product behavior aligns with product intent. Use when verifying whether an implementation deviates from a product design doc, PRD, feature spec, issue/PR requirements, or public product contract; not applicable when no corresponding product basis exists."
---

# Product Alignment Review

## Review Boundaries

- **Review Target**: All product behavior discrepancies perceivable by users or external systems between the product basis and the actual implementation within the current scope.
- **Basis Artifacts**: Referred to below as the "product design doc", encompassing any authoritative material carrying target product intent and external behavior requirements—such as a product design doc, PRD, feature spec, issue/PR requirement description, user manual, or public product contract. Identify basis artifacts by content semantics rather than filename; relevant sections in comprehensive design docs also apply. When no such basis exists, the caller should skip this skill as appropriate; when invoked directly, review only against explicit user statements or verifiable public product contracts, and note that the basis is insufficient.
- **Exclusions**: Do not review Architecture Alignment, Test Alignment, Consistency and duplication, Necessity, Maintainability, Performance, Security, or implementation style; report these as Product Alignment issues only when they directly cause a deviation in product behavior.
- **Dynamic Review**: By default, includes both static analysis after reading docs and code and review after actually using the product and verifying product behavior within the Dynamic Verification & Side-Effect Boundaries. Skip dynamic verification only when the user explicitly requests static verification only.
- **Report Only, Do Not Modify**: Provide the issue, evidence, judgment basis, resolution baseline, and detailed proposed changes without modifying files directly.

## Division of Responsibilities with Logical Correctness Review (review-code-correctness)

- When the product goal, behavioral semantics, or user-facing outcome embodied by the code disagrees with the product design, requiring a judgment on whether to modify the code or revise the product design doc, it belongs to this skill.
- When the product goal is already clear and correct, and only local implementation logic is written incorrectly, it belongs to `review-code-correctness`.
- When it is impossible to distinguish between a product intent deviation and a logical error, note the uncertainty, missing evidence, and default judgment in the finding; downstream consumers should deduplicate and merge them as the same issue.

## Alignment Criteria

- **General Principle**: The product design doc is the default source of truth. This skill identifies discrepancies between product design and code behavior in both directions, but does not adjudicate them symmetrically: when code behavior disagrees with the product design, default to recommending code changes; recommend updating the product design doc only when evidence clearly shows the implementation approach better serves user goals, usability, or system constraints and the product design doc therefore requires revision; when it is unclear which side is more reasonable, defer to the product design doc.
- **Honor overall context; focus on substantive impact**: Interpret product intent in light of the full document context, upstream/downstream constraints, and common sense—do not nitpick literal wording in isolation or demand that general statements spell out every qualifier sentence by sentence. Report a discrepancy only when it substantively affects user-visible behavior or document trustworthiness, and the benefit of fixing it is proportionate to the complexity.
- **Map correspondence by specific product behavior first**: Evaluate the relationship between the doc and the code per independently assessable product behavior; report each issue only once under the most precise discrepancy type.
- **Unimplemented design requirement**: Applies when the product design doc explicitly requires a product behavior, but the code has no corresponding implementation at all.
  - **Within current scope**: Report as the implementation failing to fulfill the product design, and recommend adding the missing code.
  - **Outside current scope**: If that part of the doc clearly belongs to future scope, unselected scope, or outside the current feature, do not report it as a finding.
- **Unspecified behavior added by implementation**: Applies when the code provides a standalone product behavior with no basis in the product design doc, explicit user statements, or verifiable public product contracts.
  - **Lacking design basis**: Default to reporting that the implementation lacks a product design basis, and recommend removing, disabling, or rewriting the implementation.
  - **Clearly should be kept**: Recommend supplementing or revising the product design doc only when user goals, real usage scenarios, usability, or system constraints prove the behavior clearly should be kept.
  - **Complete absence of a product design doc**: Use only explicit user statements or verifiable public product contracts as a provisional source of truth; do not emit confirmed findings if no basis still exists.
- **Design goal missing required details**: Applies when the product design doc sets the high-level direction and goals, but lacks product details that must be implemented in the current scope, and the code also fails to cover those details.
  - **Must be implemented**: If the omission causes an obvious product gap, report that both product detail definition and implementation are missing, and recommend supplementing both the product design doc and the implementation code.
  - **Covered by default behavior**: Do not report such omissions.
- **Semantic conflict on the same behavior**: Applies when both the product design doc and the code cover the same product behavior, but their semantics disagree.
  - **Implementation weakens the design**: Default to recommending code changes to bring the implementation back to the behavior required by the product design doc.
  - **Implementation extends the design**: Default to recommending removing, disabling, or rewriting the part that goes beyond the design; recommend updating the product design doc only when those semantics clearly better serve user goals, usability, or system constraints.
  - **Implementation alters the design**: Actual code behavior changes the behavioral semantics of the original product design; default to recommending code changes back to the product design doc requirements, and recommend updating the product design doc only when the new behavior clearly better serves user goals, usability, or system constraints.
  - **Both sides need adjustment**: Explain the issues on each side and what each needs to change; recommend updating the product design doc based on the code approach only when the code approach as a whole is clearly superior to the original design.
  - **Insufficient evidence, competing trade-offs, or unable to judge superiority**: Defer to the product design doc and flag the points requiring a user decision.

## Dynamic Verification & Side-Effect Boundaries

- By default, go beyond statically reading docs and code to analyze whether the code conforms to the product design doc—also dynamically verify actual product behavior. Skip dynamic verification only when the user explicitly requests static verification only.
- Use dynamic verification strictly to confirm product behavior; do not expand into logical correctness, architecture, code quality, performance, security, or test alignment review.
- Choose low-side-effect verification methods suited to the project type:
  - Frontend or mobile apps: verify real interactions using UI automation capabilities such as browser use, computer use, or phone use.
  - CLI apps: exercise them directly in the terminal; if the CLI is a TUI app, use tools such as `tmux` for interactive verification.
  - Backend APIs: verify product behavior via in-repo test scripts, programmatic HTTP clients, or command-line requests.
  - Pure-code projects such as frameworks, libraries, or SDKs: load the target module and invoke its public APIs via a minimal test script or executable program to verify product behavior.
- Never modify source code, product docs, or real business data; databases, accounts, and external services must use test databases, test accounts, sandboxes, mocks, or cleanable data.
- Prohibit irreversible actions such as production writes, real payments, or sending real emails, SMS messages, or push notifications.
- Place temporary files, scripts, screenshots, and response logs in the system temp directory or a user-specified verification directory; clean up service processes, temporary data, and test records after verification.
- When a safe environment or credentials are unavailable, the cost is prohibitive, or verification risks perturbing real data, do not force verification—record the reason it was not performed.
- State the dynamic verification evidence in the review conclusions; when dynamic verification was not executed, state whether it was because the user requested static verification only or due to environment, permission, or risk constraints.

## Severity Levels

- If the caller specifies P0–P3 or blocking levels, inherit that classification scheme and supplement only the basis needed for Product Alignment judgments.
- When the caller does not specify levels, use the following Product Alignment priority levels:
  - **P0**: A feature required by the product design is clearly missing, the implementation contradicts core product goals, or the product behavior discrepancy causes unrecoverable outcomes, erroneous data writes/external outputs, wrong user-visible results on critical flows, or misleading state.
  - **P1**: The core feature exists, but the current feature or core scenario still cannot be completed as designed—including key product semantics being altered or simplified, or required product details being omitted.
  - **P2**: Non-core yet actionable discrepancies between the implementation and product design, including missing secondary paths, unspecified behavior added by the implementation, or doc-code discrepancies that could mislead tests or downstream implementation.
  - **P3**: Low-impact boundary or documentation-level deviations; product behavior remains acceptable, but docs and implementation should stay aligned to reduce ambiguity.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Read the specified product design doc in full (if too long, read in chunks without skipping), together with the in-scope implementation code and necessary related materials such as architecture docs and tests; if `REVIEW.md` exists at the repository root or along the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Extract the required product behaviors and acceptance boundaries for the scope from the product design doc.
2. Statically identify the product behaviors actually provided by the implementation and test code, compare them against the product design, and form interim static verification conclusions; write the interim conclusions to a temporary file.
3. Verify product behavior in accordance with the Dynamic Verification & Side-Effect Boundaries; skip and record the reason if the user explicitly requested static verification only.
4. Cover the corresponding features in the product design doc item by item during dynamic verification; skip parts only when conditions are not met, and document any skipped parts in the conclusions.
5. If dynamic verification reveals behavioral discrepancies not caught during static verification, return to the implementation code for static confirmation.
6. Merge the static and dynamic verification conclusions, retaining only discrepancies that affect product behavior or product doc trustworthiness.
7. Classify each discrepancy as: Unimplemented design requirement, Unspecified behavior added by implementation, Design goal missing required details, Semantic conflict on the same behavior, or User decision required.
8. Determine the resolution baseline and analyze detailed proposed changes per the Alignment Criteria: state whether to modify code, update the product design doc, adjust both sides, or require a user decision; spell out the product behaviors, acceptance boundaries, and doc content to add, remove, disable, narrow, or rewrite.
9. Analyze priority according to Severity Levels and record the severity rationale.
10. Output the review results according to Output Requirements.

## Output Requirements

- Every finding must be grounded in locatable evidence; verify related readable code, docs, or configs in the repository firsthand, avoiding unverified assumptions like "will fail if upstream/backend doesn't handle it."
- If the caller specifies an output format, inherit it and supplement only the information needed for Product Alignment judgment.
- Each finding must include:
  - **Title**: One-sentence summary of the Product Alignment issue.
  - **Discrepancy Summary**: Explain the inconsistency or omission between the product design basis and the actual product behavior.
  - **Evidence Location**: List locatable evidence in the product design doc, code, tests, or verification results.
  - **Product Design Basis**: State the product intent expressed by the product design doc; if the issue is a design goal missing required details, note the missing product definition basis.
  - **Actual Product Behavior**: State the product behavior actually provided by the code; if the issue is an unimplemented design requirement, note the missing implementation basis.
  - **Impact**: Explain how the discrepancy affects product behavior, product doc trustworthiness, test expectations, or downstream implementation.
  - **Verification Status**: State the verification performed, reasons for anything unverified, and residual risks.
  - **Discrepancy Type**: Label per Alignment Criteria as Unimplemented design requirement, Unspecified behavior added by implementation, Design goal missing required details, Semantic conflict on the same behavior, or User decision required.
  - **Resolution Baseline & Proposed Changes**: State whether to follow the product design doc, follow the code approach, adjust both sides, or require a user decision, and detail the proposed changes.
  - **Severity**: Assign P0–P3 or the caller-specified blocking level, with the severity rationale.
  - **Certainty**: Mark the finding as `Confirmed` or `Suspected`; if `Suspected`, state what evidence is missing.
- When no findings are identified, explicitly state that no actionable Product Alignment issues were found within the current scope.
