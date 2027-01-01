---
name: review-code-correctness
description: "Review code for logical errors when implementing an established product design. Use for code reviews where the implementation generally follows the intended product design, but local logic may be wrong and cause actual behavior to deviate from design requirements."
---

# Code Correctness Review

## Review Boundaries

- **Review Target**: Code within the current scope whose implementation goal aligns with the product design, but whose flawed implementation logic causes actual behavior to deviate from design requirements—such as logical errors in conditionals, state transitions, data computation, call ordering, boundary handling, and error handling.
- **Exclusions**: Do not review whether the product design intent is sound, whether product behavior should change, Architecture Alignment, Necessity, Consistency or Maintainability issues unrelated to correctness, Performance, Security, or coding style. Report an issue under this skill only when it manifests as a demonstrable logical error within the current scope.
- **Product Design as the Source of Truth for Expected Outcomes**: Base expected outcomes on the requirements, rules, boundaries, and user-visible results defined in the product design doc. Use the technical architecture doc to understand public interfaces, state sources, data flow, and call ordering; if it conflicts with the product design, defer to the product design and note the conflict.
- **Substantiveness & Cost-Benefit Threshold**: Evaluate issues against the project's actual runtime environment and usage scale. Omit purely theoretical edge cases with near-zero real-world probability, as well as issues whose fix would introduce significant complexity and maintenance cost for limited gain; do not emit them even as low-priority suggestions.
- **Report Only, Do Not Modify**: Provide the issue, evidence, trigger scenario, expected vs. actual outcomes, severity rationale, and recommended fix without modifying code directly.

## Division of Responsibilities with Other Review Skills

### Report in Both

- **Correctness and Consistency**: If a logical error stems from inconsistency and causes business or software behavior to diverge from expectations, both this skill and Consistency review (`review-code-consistency`) must report it. This skill reports the behavioral error, trigger path, and verification requirements; Consistency review reports the root cause of the inconsistency, supporting evidence, and unification plan.

### Report Separately

- **Correctness and Product Alignment**: Product Alignment review (`review-product-alignment`) determines which side—the product design intent or the implemented intent—should take precedence, such as when the implementation adopts a different product rule, omits a required behavior, or defines a different user-visible product behavior. This skill reviews whether the implementation logic is flawed only when the implementation goal itself matches the product design—such as inverted conditions, unupdated state, wrong call order, missed edge-case branches, or mishandled error propagation.
- If a candidate issue stems from mismatched intent, or requires deciding whether the doc or the code is more reasonable, it belongs to Product Alignment review. If it stems from a logical mistake while implementing the right goal, it belongs to this skill. When genuinely unable to distinguish between the two, keep the finding in this skill and mark the uncertainty; downstream consumers should deduplicate by root cause rather than inflating severity because both skills reported it.
- Include only Correctness findings within this skill's mandate; do not mention that excluded issues should be handled by other skills.

## Typical Logical Errors

When evaluating the logical errors below, first confirm the code's intended goal and expected outcome from the product design doc, then verify against the technical architecture doc, public interface contracts, real call paths, and the current change scope whether the actual implementation deviates from that goal. Report a finding under this skill only when the intended goal matches the product design, yet flawed logic produces the wrong outcome. Split findings into logical errors that can be judged, fixed, and verified independently; merge multiple symptoms caused by the same root cause into a single finding. Each category below has a distinct criterion: which branch is taken, what value is computed, whether state remains consistent, whether side-effect timing and multiplicity are right, whether the input space is fully covered, and whether failures are properly surfaced.

- **Conditional & Branch Selection Errors**: Inverted conditions, wrong operators or boundary comparisons, incorrect short-circuit ordering, or mishandled mutual-exclusion/inclusion logic that routes inputs into the wrong branch or drops scenarios required by the product design. Criterion: whether path selection matches the design rules. Example: "only unpaid orders can be canceled" is coded to allow canceling only paid orders, letting paid orders be canceled on the normal path.
- **Data Computation & Transformation Errors**: Incorrect data sourcing, filtering, mapping, merging, sorting, deduplication, serialization/deserialization, or unit/type conversion, or mixing stale, new, default, cached, and derived values so that the resulting value disagrees with the design. Criterion: whether the produced value equals the value required by the design. Example: forgetting to divide by 100 when converting an amount from cents to dollars, inflating both the displayed and persisted values by 100x.
- **State Transition & Consistency Errors**: Creating, updating, persisting, rolling back, restoring, terminating, or cleaning up state at the wrong time, or leaving state inconsistent across error paths, repeated calls, or partial failures. Criterion: whether state is accurate and self-consistent after every reachable path completes. Example: after payment fails, the order state is not rolled back and stays stuck in "processing", blocking the user from retrying.
- **Call Ordering, Side-Effect & Concurrency Errors**: Call sequences that violate dependencies; side effects occurring too early, too late, not at all, or more than once; or async execution, concurrency, retries, and transaction boundaries causing race conditions, duplicate execution, or lost updates. Criterion: whether the timing and occurrence count of side effects match the dependencies. Example: returning success to the user before writing to the database, so the user sees a success result even when the database write fails.
- **Boundary & Edge-Case Handling Errors**: Across the full input and state space required by the product design, the implementation handles only common paths and produces wrong outcomes for null/empty inputs, single elements, extreme scale, repeated operations, missing config, legacy state, permission differences, or partial failures. Criterion: whether the required input space is completely covered, focusing on which scenario was missed. Example: failing to take the empty-state branch on an empty list and throwing when indexing the first element.
- **Error Handling & Recovery Errors**: Failures that are undetected, swallowed, misclassified, or wrongly translated, or recovery/rollback/cleanup logic that does not match the actual failure point, leaving the post-failure outcome or state out of spec. Criterion: whether failures are properly exposed and recovered to a design-compliant outcome. Example: catching all exceptions and unconditionally returning success, masking real failures as normal results.
- **Other Logical Correctness Risks**: The categories above are illustrative, not exhaustive. Report any other implementation mistake that causes actual behavior to deviate from the product design goal, provided it is not out of scope.

## Severity Levels

Determine severity by the actual consequences of the logical error across three concrete dimensions: how severe and recoverable the erroneous outcome is (e.g., a mere display glitch vs. corrupting persistent data, monetary amounts, or permissions), how common and reachable the triggering path is, and how broad the blast radius is. No category of logical error maps rigidly to a single level; evaluate all three dimensions together. Inherit P0–P3 or blocking labels if specified by the caller, while keeping the rationale strictly focused on these correctness consequences. Do not downgrade findings that pass the Substantiveness & Cost-Benefit Threshold merely because a normal fix takes substantial effort, and never assign severity based on coding style or personal preference.

- **P0 / Critical**: On a normal or supported path, the logical error produces wrong outcomes in a core entry point or critical flow and blocks users from proceeding, or writes/corrupts persistent data, loses data, or miscalculates monetary, permission, or security-relevant results in a way that is hard to recover from (requiring manual data repair or having already polluted downstream data). Must be fixed before further implementation or release. Example: a flawed payment conversion condition overcharges users on the normal checkout path and writes bad records to orders and ledgers, requiring manual reconciliation.
- **P1 / Major**: The logical error causes wrong outcomes in the current feature, common core scenarios, or public interface contracts without corrupting core persistent data and while the system remains operational—such as returning the wrong value on a common branch, failing to update state and breaking common follow-up actions, or returning the wrong field from a public API on a normal path. Blocks acceptance of the current feature, core scenario, or public contract; should be fixed before delivery. Example: an inverted coupon eligibility condition marks valid coupons unusable during normal checkout, blocking users in a core flow without corrupting order data.
- **P2 / Minor**: The logical error triggers only on non-core paths, less common inputs, or specific edge cases, with bounded impact that neither blocks the main flow nor corrupts core data. Delivery can proceed, but reproduction steps and fix guidance should be provided. Example: only when a list is empty with a specific filter parameter does the count display a stale cached value, leaving the main flow and data writes unaffected.
- **P3 / Optional**: Low-impact deviation causing negligible consequences on rare edge cases, or minor prompt/copy discrepancies against the design with no functional impact. Emit only when the caller asks to record low-impact items. Example: an error message on a rare branch differs slightly from the designed copy without affecting functionality or data.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the in-scope implementation code along with relevant product design docs, technical architecture docs, tests, and supporting materials. If `REVIEW.md` exists at the repository root or along the directory hierarchy of the changed files, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Confirm the intended goal, rules, boundaries, and user-visible expected outcomes from the product design doc, and confirm state sources, data flow, and call ordering from the technical architecture doc and public contracts.
2. Verify that the implementation goal itself matches the product design. If the implementation adopts a different product rule or omits a required behavior, it falls under Product Alignment review; follow the division of responsibilities to decide whether to retain it and mark uncertainty.
3. Inspect the implementation code against the typical logical error categories—conditionals/branching, data computation, state transitions, call ordering and concurrency, boundary/edge cases, and error handling—to check whether flawed logic causes actual outcomes to deviate from the goal.
4. For each candidate issue, verify the trigger scenario, actual outcome, and expected outcome, and merge multiple symptoms sharing the same root cause.
5. Run targeted tests or a minimal reproduction only when doing so significantly increases confidence in the conclusion. If tests conflict with the product design, defer to the product design and note that test expectations may need separate verification. Do not run unrelated full test suites to prove an issue does not exist.
6. Formulate recommended fixes for retained findings. Each recommendation must be grounded in the confirmed goal and behavioral boundaries, explaining how to correct the logic without modifying code directly.
7. Assign severity based on the Severity Levels criteria, and record both the rationale and verification status.
8. Emit the review results following the Output Requirements.

## Output Requirements

- Every finding must be backed by locatable evidence. Verify related code, call chains, and configs readable within the repository directly; do not emit unverified assumptions such as "this fails if upstream/backend does not handle it."
- If the caller specifies an output format, inherit it and add only the information needed to support the Correctness judgment.
- Do not report out-of-scope non-correctness issues, and do not mention that such issues belong to other skills.
- Each finding must include:
  - **Title**: A one-sentence summary of the logical error.
  - **Evidence Location**: Code, doc, or test locations within the current scope supporting the finding, with the minimal necessary line numbers.
  - **Intended Goal**: What the code is trying to accomplish and why that goal aligns with the product design.
  - **Logical Error**: Specifically what is wrong in the conditionals, data computation, state transitions, call ordering/concurrency, boundary handling, or error handling.
  - **Trigger & Outcome**: The trigger scenario, actual outcome, and expected outcome.
  - **Impact**: The resulting erroneous outcome, corrupted state/data, or user-visible behavioral deviation and its scope.
  - **Recommended Fix**: How to correct the logic, without directly modifying code.
  - **Severity**: P0–P3 or the caller's required blocking level, along with the rationale.
  - **Certainty & Verification**: Label the finding as Confirmed, Suspected, or Uncertain; describe the verification performed, or why verification was skipped and what residual risk remains.
- If no issues are found, explicitly state that no actionable code correctness issues were found within the current scope.
