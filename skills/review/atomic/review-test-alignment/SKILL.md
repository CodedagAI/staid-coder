---
name: review-test-alignment
description: "Statically review whether actual test code aligns with expected test intent. Use when verifying whether a test implementation deviates from a test list, test plan, acceptance criteria, or test case doc; not applicable when no corresponding test basis exists."
---

# Test Alignment Review

## Review Boundaries

- **Review Target**: Discrepancies within the current scope between the test intent expressed by the test basis and the test signals embodied by the actual test code.
- **Basis Artifacts**: Referred to below as the "test list", encompassing any authoritative material carrying expected test intent, test scenarios, and acceptance assertions—such as a test list, test plan, acceptance criteria, or test case doc. Identify basis artifacts by content semantics rather than filename; acceptance sections in requirement or design docs also apply. When no such basis exists, the caller should skip this skill as appropriate; when invoked directly, review only against explicit user requirements or verifiable test intent, and note that the basis is insufficient.
- **Exclusions**: Do not review Product Alignment, Architecture Alignment, implementation Correctness, Consistency and duplication, Necessity, general test quality, Performance, Security, or test style; report these as Test Alignment issues only when they directly manifest as a divergence between the actual test code and the test list.
- **Static Review**: Read only static materials such as the test list, test code, implementation code, and diffs; do not run tests or rewrite tests.
- **Report Only, Do Not Modify**: Provide the issue, evidence, judgment basis, resolution baseline, and detailed proposed changes without modifying files directly.

## Division of Responsibilities with Other Review Skills

- Actual product behavior diverging from product design intent belongs to Product Alignment (`review-product-alignment`).
- Actual code architecture diverging from the technical architecture doc belongs to Architecture Alignment (`review-architecture-alignment`).
- A correct test list paired with localized test-code bugs, unrunnable tests, or misused assertion utilities belongs to Correctness (`review-code-correctness`).
- Coverage gaps not required by the test list, test maintainability, naming style, duplication, and flaky tests are not reported as Test Alignment issues unless they directly cause the test code to diverge from test list intent.

## Alignment Criteria

- **General Principle**: The test list is the default evaluation baseline, not an immutable source of truth. Test alignment review compares whether the test signals actually provided by the test code match the test signals required by the test list for the same test goal; default to recommending test code changes, and recommend updating the test list only when the test code clearly better aligns with product goals, public contracts, or more reasonable acceptance boundaries.
- **Honor overall context; focus on substantive impact**: Interpret test intent in light of overall context, upstream/downstream constraints, and common sense—do not nitpick literal wording in isolation or demand that general statements spell out every qualifier sentence by sentence. Report a discrepancy only when it substantively affects test acceptance signals or test list trustworthiness, and the benefit of fixing it is proportionate to the complexity.
- **Map correspondence by test item first**: Map one-to-one for a single item in the test list, and still map item by item when multiple tests are involved. If all test items within an entire section or chapter share the same class of issue, they may be grouped under the section or chapter name. If `given` / `when` conditions or `then` assertions within a single test can diverge independently, split by the corresponding condition or assertion. Report each issue only once under the most precise discrepancy type.
- **Unimplemented test list item**: The test list explicitly requires a scenario, boundary, error path, or assertion semantics, but the test code has no corresponding coverage.
  - **Within current scope**: Report as the test implementation failing to fulfill the test list, and recommend adding or rewriting test code.
  - **Outside current scope**: If that test list item clearly belongs to future scope, unselected scope, or outside the current feature, do not report it as a finding.
- **Unspecified test added in test code**: The test code introduces a standalone test intent with no basis in the test list, explicit user statements, or verifiable product contracts.
  - **Lacking test list basis**: Default to reporting that the test code lacks a test list basis, and recommend removing or narrowing the test code.
  - **Clearly should be kept**: Recommend updating the test list only when the test clearly covers behavior that must be accepted within the current scope.
- **Semantic conflict on the same test intent**: Both the test list and the test code cover the same test item, but their actual verification semantics disagree. Default to recommending test code changes to restore test list requirements; recommend updating the test list only when the code approach is more reasonable overall; when both sides have independent issues, specify what each side needs to adjust.
  - **Altering test list design**: The test code replaces, omits, or adds `given` / `when` conditions or `then` assertions from the test list such that the actually verified scenario or pass criteria no longer match the test list requirement.
  - **Other semantic conflicts**: The test code's target under test, invocation entry point, test level, mock boundary, or scenario boundary disagrees with the test list.
- **Test list missing required details**: The test list gives only a general direction and lacks inputs, boundaries, or assertion semantics that must be defined for the current scope.
  - **Code already forms a reasonable acceptance signal**: Recommend supplementing the test list.
  - **Code also fails to verify reliably**: Report that both the test list and the test code need to be supplemented.
- **User decision required**: Flag as requiring a user decision when no applicable default evaluation baseline exists, or when adjusting in either direction would change the current acceptance scope.
- **Out of scope for this skill**: If a discrepancy is substantively a product behavior bug, architectural deviation, implementation logic bug, test execution failure, or general test quality issue, do not report it as a Test Alignment issue.

## Severity Levels

- If the caller specifies P0–P3 or blocking levels, inherit that standard and supplement only the basis needed for Test Alignment judgments.
- When the caller does not specify levels, assign severity based on the impact of test signal distortion on current delivery and downstream acceptance.
- **P0**: An entire important test item is missing, the test code contradicts the test list on core acceptance semantics, or the test would pass unacceptable product behavior, public contract violations, or wrong data outcomes; the test baseline must be fixed before delivery continues.
- **P1**: An entire non-core test item is missing; the test code alters the original test list design—including changing `given` / `when` conditions, or changing or omitting `then` assertions decisive to acceptance semantics; or a key test list item is covered but its primary acceptance signal is untrustworthy. Leaving it unaddressed will mislead the current delivery or immediate downstream implementation.
- **P2**: No entire test item is missing, nor are the designed scenario, conditions, core assertions, or pass criteria altered, yet an actionable local inconsistency exists. Applies only to the omission of minor auxiliary assertions in non-core test items, or newly added tests that do not serve as primary acceptance criteria.
- **P3**: Low-impact test description, naming, boundary wording, or test list clarification issues; does not alter primary acceptance signals, but should be aligned to reduce ambiguity.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Read the specified test list in full (if too long, read in chunks without skipping), together with the in-scope test code and necessary related materials such as product design docs, architecture docs, and implementation code; if `REVIEW.md` exists at the repository root or along the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Extract the required test intent, targets under test, scenarios, boundaries, error paths, and assertion semantics for the scope from the test list.
2. Statically identify actual test signals from the test code, including test names, structure, fixtures, inputs, mocks, invoked targets, assertions, snapshots, and expected errors.
3. Map correspondence between the test list and test code by test item: map multiple tests item by item; if all test items in an entire section or chapter share the same class of issue, group them by section or chapter name; isolate independently diverging conditions and assertions within a single test. Retain only substantive discrepancies that affect acceptance signals or test list trustworthiness.
4. Classify each discrepancy as: Unimplemented test list item, Unspecified test added in test code, Semantic conflict on the same test intent, Test list missing required details, or User decision required.
5. Determine the resolution baseline and analyze detailed proposed changes per the Alignment Criteria: state whether to modify test code, update the test list, adjust both sides, or require a user decision; spell out the test conditions, assertions, and test list content to add, remove, narrow, or rewrite.
6. Analyze priority according to Severity Levels and record the severity rationale.
7. Output the review results according to Output Requirements.

## Output Requirements

- Every finding must be grounded in locatable evidence; verify readable test code, implementation code, or fixtures in the repository firsthand, avoiding unverified assumptions like "coverage is missing if the shared fixture does not cover it."
- If the caller specifies an output format, inherit it and supplement only the information needed for Test Alignment judgment.
- Each finding must include:
  - **Title**: One-sentence summary of the Test Alignment issue.
  - **Discrepancy Summary**: Explain the inconsistency or omission between the test list basis and the actual test code.
  - **Evidence Location**: List locatable evidence in the test list, test code, or supporting materials.
  - **Test List Basis**: State the test intent expressed by the test list; if the issue is a test list missing required details, note the missing test definition.
  - **Actual Test Code**: State what the test code actually covers and its substantive difference from the test list.
  - **Impact**: Explain how the discrepancy affects acceptance signals, test list trustworthiness, or downstream implementation.
  - **Discrepancy Type**: Label per Alignment Criteria as Unimplemented test list item, Unspecified test added in test code, Semantic conflict on the same test intent, Test list missing required details, or User decision required.
  - **Resolution Baseline & Proposed Changes**: State whether to follow the test list, follow the test code approach, adjust both sides, or require a user decision, and detail the proposed changes.
  - **Severity**: Assign P0–P3 or the caller-specified blocking level, with the severity rationale.
  - **Certainty**: Mark the finding as `Confirmed` or `Suspected`; if `Suspected`, state what evidence is missing.
- When no findings are identified, explicitly state that no actionable Test Alignment issues were found within the current scope.
