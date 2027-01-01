---
name: review-code
description: "Orchestrate user code review requests by confirming review scope, input materials, and review dimensions, dispatching subagents per `review-code-*` and `review-*-alignment` specialist skills, and synthesizing multi-dimensional review findings. Use when the user requests a code review, multi-dimensional review, dimension selection, or consolidation of specialist review results."
---

# Code Review Entry Point

This skill serves as the orchestration and synthesis entry point for code reviews and does not directly perform single-dimension review judgments. First confirm the review scope, required reading materials, and review dimensions with the user; then dispatch a subagent for each selected dimension; finally merge, resolve conflicts across, prioritize, and present the unified results.

## Role & Boundaries

- **Handle Code Review Requests**: Use this skill when the user requests a code review, multi-dimensional review, dimension selection, or consolidation of multiple review conclusions, and has not explicitly requested a single specialist skill.
- **Do Not Replace Dimension Reviews**: Built-in dimensions are judged by their corresponding specialist skills, and custom dimensions are judged via dedicated custom-dimension review instructions dispatched to subagents. This skill is responsible only for confirmation, dispatching, and synthesis.
- **Do Not Modify Code Directly**: Output review conclusions, merge explanations, conflict resolution, and follow-up recommendations without modifying code, tests, or documentation.
- **Do Not Expand User Scope**: Review only the scope explicitly given by the user. When scope or dimensions are insufficient, ask first rather than expanding unilaterally from conversation memory.

## Confirm Inputs

Before dispatching subagents, confirm the review scope, required reading materials, and review dimensions. Use whatever the user has already explicitly provided without asking again; when any of these are missing, ask to confirm before starting the review.

- **Review Scope**: Confirm the commit range, diff, file list, PR, feature node, or other explicit scope. When multiple scopes exist, use the latest scope explicitly specified by the user. When no explicit scope is given, list a few most likely candidate scopes to confirm with the user rather than defaulting directly to the entire workspace.
- **Required Reading Materials**: Confirm which items must be read—such as requirements and design materials (product design docs, PRDs, technical architecture docs, ADRs, RFCs, test lists, acceptance criteria, Issue/PR descriptions, etc.), implementation code, test code, configurations, prior PR discussions or review conclusions, bug context, logs, or reproduction clues. Also check for `REVIEW.md` in the repository root and the changed directory hierarchy, and include it if present.
- **Review Dimensions**: Have the user select one or more dimensions. If the user has not specified dimensions, first search the current repository and user inputs by content semantics for product intent, architectural decisions, or test acceptance basis relevant to the review scope, then present the filtered built-in dimensions together with the recommended tiers to the user for confirmation. Determine relevance by actual content rather than filenames—PRDs, ADRs, RFCs, design docs, acceptance criteria, or Issue/PR descriptions all count according to their actual content, and a single comprehensive document can serve as the basis for whichever alignment dimensions its sections cover. When no basis exists for a category, skip the corresponding alignment dimension in recommendations and tiers as appropriate.

If only non-critical materials are missing, constrain the review scope based on available facts and state the material gaps and residual risks in the final summary.

## Review Dimensions

This section is used to confirm and map review dimensions. When the user explicitly specifies dimensions, use the built-in dimensions below to determine whether they match. When the user has not explicitly specified dimensions, filter Product Alignment, Architecture Alignment, and Test Alignment based on the content lookup results from "Confirm Inputs," then send the built-in dimensions and recommended tiers to the user in one pass to confirm one or more dimensions. See "Dispatch Subagents" for concrete dispatching rules.

Built-in dimensions fall into two groups, mapped to specialist skills as follows:

**General Code Dimensions (no prerequisite docs required; ready out of the box):**
- **Correctness**: See `review-code-correctness`; reviews whether local implementation logic is correct under the established product design.
- **Necessity**: See `review-code-necessity`; reviews whether the code contains redundant or unnecessary implementation.
- **Consistency**: See `review-code-consistency`; reviews whether the code stays consistent with existing implementations and conventions.
- **Security**: See `review-code-security`; reviews whether source code introduces security risks triggerable via realistic attack paths.
- **Performance**: See `review-code-performance`; reviews performance and resource-efficiency risks along realistic execution paths.
- **Maintainability**: See `review-code-maintainability`; reviews whether code that is necessary and conforms to established standards introduces structural maintenance risks.

**Spec Alignment Dimensions (enabled on demand; recommend or invoke only when corresponding basis exists):**
- **Product Alignment**: See `review-product-alignment`; reviews whether implementation behavior matches product intent against product design docs, PRDs, requirement specs, or public contracts.
- **Architecture Alignment**: See `review-architecture-alignment`; reviews whether code architecture matches established architectural decisions against technical architecture docs, ADRs, RFCs, technical proposals, or interface contracts.
- **Test Alignment**: See `review-test-alignment`; reviews whether test implementations match expected test intent against test lists, test plans, or acceptance criteria.

Recommended tiers (Spec Alignment Dimensions are automatically added or omitted based on what basis actually exists; skip any alignment dimension without a corresponding basis):

- **Minimal**: Review Product Alignment when product basis exists, or Correctness when it does not; alternatively, pick 1–3 core dimensions matching the nature of the change (e.g., including Security or Performance for small auth or hot-path changes). Suitable for small changes or quick checks.
- **Standard**: Within General Code Dimensions, review Correctness, Necessity, and Consistency, plus Product Alignment, Architecture Alignment, and Test Alignment as supported by existing basis. Suitable for routine code reviews of most features or PRs.
- **Comprehensive**: Builds on Standard by adding Security, Performance, and Maintainability. Suitable for pre-release reviews, high-risk changes, long-lived code, or when the user explicitly requests a comprehensive review.

Users may specify additional review dimensions (such as reviews against other specialized decision docs or compliance standards). Treat any dimension that does not match a built-in dimension as a custom dimension; if a custom dimension's meaning is unclear, confirm with the user first.

## Dispatch Subagents

Dispatch one subagent per selected dimension. Each dispatch payload must be complete and self-contained so the subagent does not rely on uncommunicated main-thread context.

Resolve dimension mapping before dispatching: when a user-specified dimension maps one-to-one to a built-in dimension, use the corresponding specialist skill; otherwise treat it as a custom dimension—do not apply an existing skill or force-fit it, and instead dispatch complete review instructions tailored to the new dimension.

Include the following in every subagent dispatch by default:

- **Review Dimension & Skill**: Explicitly state which single dimension to review; specify the mandatory specialist skill for built-in dimensions, or state that no existing skill is used for custom dimensions.
- **Review Scope**: Fully specify the user-designated commit range, diff, file list, PR, feature node, or other scope.
- **Required Reading Materials & Context**: Forward the docs, code, tests, configurations, prior discussions or conclusions, bug context, logs, and reproduction clues explicitly requested by the user, plus the target repository's `REVIEW.md` path.
- **Execution Boundary**: Prohibit the subagent from calling `review-code` / `auto-review` or spawning child review subagents.

Append the following only when the corresponding condition holds:

- **User-Provided Requirements**: Forward in full only when the user has explicitly given extra requirements; do not add extra requirements when none were provided.
- **Custom Dimension Definition**: Include only when a user-specified dimension cannot match a built-in specialist skill, specifying its meaning, review target, exclusions, and evaluation criteria.
- **Custom Dimension Execution Requirements**: Include only when a user-specified dimension cannot match a built-in specialist skill, writing complete review instructions modeled on the structure of built-in specialist skills—covering input usage, review steps, output requirements, finding fields, and how to report when no findings exist.
- **Return Requirements**: Forward as return requirements only when the user explicitly requested specific return constraints; do not add extra ones otherwise.

Do not send evaluation criteria for unselected dimensions to a subagent. If a subagent fails or cannot complete its task, attempt to re-dispatch it first; if it still fails, explicitly mark that dimension as uncovered in the final summary and never pretend a complete review was performed.

## Synthesize & Output

After receiving subagent results, the main thread performs only merging, conflict resolution, prioritization, and unified presentation—never re-performing specialist dimension judgments on their behalf.

- **Preserve Confirmed Findings in Full**: Retain complete finding details for every issue confirmed by subagents; never drop confirmed results merely because the merged list is long.
- **Merge Duplicates Semantically**: Merge findings that share the same root cause, trigger path, impact, or fix into a single entry. Preserve all source dimensions and key evidence after merging, and do not automatically raise severity just because multiple dimensions flagged the same issue.
- **Resolve Conflicts**: When different subagents disagree on validity, severity, or remediation for the same issue, decide based on evidence; when evidence cannot settle the disagreement, preserve the conflict and specify what additional materials are needed.
- **Exclude Non-Final Issues**: Exclude clear false positives, out-of-scope items, unsupported claims, or items the subagent marked as not to be reported. Likewise exclude or downgrade—with a brief rationale—ultra-low-probability theoretical extrapolations divorced from the project's real runtime environment, pedantic literalism, and high-cost, low-benefit over-defensiveness (except in high-security domains or areas requiring defense in depth).
- **Prioritize**: Sort findings by severity, certainty, impact scope, and any user-specified priorities.

If the user requests JSON, inline comments, or another fixed format, output in that requested format; otherwise use the following structure:

- **Inputs & Coverage**: The review scope, selected dimensions, successfully returned vs. uncovered dimensions, and key required reading materials.
- **Overall Assessment**: Whether actionable issues exist within the current review scope and where the primary risks are concentrated.
- **Final Findings List**: Merged findings listed in priority order, adding the source dimension(s) to each item's original report fields.
- **Merge & Conflict Notes**: Which source findings were merged, where judgments conflicted, and the rationale for adopting one side or preserving the conflict.

If no issues are found, explicitly state that no actionable code review issues were found within the current input scope and covered dimensions, and list any uncovered dimensions or material gaps.
