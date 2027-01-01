---
name: review-code-consistency
description: "Review whether code deviates from existing shared capabilities, unified standards, or established conventions, causing duplicate implementations, standard fragmentation, or maintenance divergence. Use for code reviews where changes may reimplement existing logic, bypass shared entry points, or handle equivalent scenarios inconsistently."
---

# Code Consistency & Duplication Review

## Review Boundaries

- **Review Target**: Code within the current scope that deviates from established baselines—such as existing shared capabilities, unified standards, or stable conventions—creating consistency risks like duplicate implementations, standard fragmentation, or maintenance divergence.
- **Exclusions**: Do not review product behavior deviating from design, Correctness issues unrelated to consistency, Architecture Alignment, Necessity issues unrelated to consistency, general Maintainability issues unrelated to consistency, Performance, Security, or coding style. Report an issue under this skill only when its root cause is duplicate implementation, standard fragmentation, convention drift, or failing to reuse an existing unified standard.
- **Evidence-Based Baseline**: Any existing standard must be provable from the product design, technical architecture, public interface contracts, test list, repository `REVIEW.md`, real call paths, shared modules, adjacent stable implementations, or the current change scope. Do not demand unification based on personal preference, superficial similarity, or historical habit.
- **Higher-Level Constraints Take Precedence**: Product design, public interface contracts, and explicit technical constraints override legacy code habits. When an existing standard violates higher-level constraints, do not demand reusing the broken standard for the sake of consistency.
- **Do Not Report Justified Differences**: Similar code serving different domain semantics, different platform/version constraints, different axes of change, or different abstraction boundaries—or where forcing reuse would create the wrong abstraction—is not a consistency issue.
- **Substantiveness & Cost-Benefit Threshold**: Evaluate issues against the project's actual runtime environment and usage scale. Omit theoretical edge cases with near-zero real-world probability, as well as unification changes that would introduce significant complexity and maintenance cost for limited gain; do not emit them even as low-priority suggestions.
- **Report Only, Do Not Modify**: Provide the issue, evidence, judgment basis, and proposed fix without modifying code directly.

## Division of Responsibilities with Other Review Skills

### Report in Both

- If inconsistency causes a logical error that makes business or software behavior diverge from expectations, both this skill and Correctness review (`review-code-correctness`) must report it. This skill reports the root cause of the inconsistency, supporting evidence, and unification plan; Correctness review reports the behavioral error, trigger path, and verification requirements.
- If inconsistency leads to redundant implementations or other unnecessary code, both this skill and Necessity review (`review-code-necessity`) must report it. This skill reports the standard fragmentation or duplicate representation; Necessity review reports why the code should not exist or should be removed/merged.
- If inconsistency raises the cost of understanding, modifying, verifying, or extending necessary code, both this skill and Maintainability review (`review-code-maintainability`) must report it. This skill reports the standard fragmentation, duplicate representation, and unification plan; Maintainability review reports the structural maintenance risks, impact scope, and structural refactoring suggestions.

### Report Separately

- If the core issue is that the technical architecture doc and the codebase make different structural decisions, it belongs to Architecture Alignment review (`review-architecture-alignment`). This skill addresses only duplication and standard fragmentation caused by bypassing existing shared capabilities, public contracts, or stable code patterns.
- Include only Consistency and duplication findings within this skill's mandate; do not mention that excluded issues should be handled by other skills.

## Typical Consistency Risks

When assessing inconsistency, first confirm whether the differing pieces belong to the same standard domain. Report a finding only when an authoritative baseline exists, the divergence lacks an independent justification, and it will cause maintenance divergence, conflicting rules, duplicated edits, or propagation of a wrong standard. Split findings into consistency risks that can be judged, fixed, and verified independently; merge multiple symptoms sharing the same root cause into a single finding.

- **Duplicate Representation of the Same Entity**: Code intends to represent an entity that already exists in the codebase, yet defines a new representation instead of referencing the existing one. Example: the project already defines `OrderStatus.Paid`, yet new code writes `const PAID = "paid"`; `ROUTES.settings` already exists, yet new code hardcodes `"/settings"`.
- **Fragmentation of the Same Abstract Concept**: Different entities belong to the same domain concept or data model and should share one abstract standard, yet define incompatible types, shapes, naming, or state sets. Example: user APIs uniformly return `{ items, total }` for pagination, while a new endpoint returns `{ list, count }`; multiple classes already share the same lifecycle methods without extracting a common interface or base class.
- **Fragmentation of Data Representation Standards**: Values of the same kind should use uniform units, formats, time zones, precision, or nullability semantics, yet use different representations across locations. Example: monetary amounts are uniformly stored as integer cents, yet new code uses floating-point dollars; timestamps are uniformly stored as UTC ISO strings, yet a new endpoint returns locally formatted strings.
- **Duplicate Implementation of the Same Business Rule or Capability**: Different code locations perform the same rule evaluation, transformation, parsing, validation, adaptation, shared component, or shared module logic and should reuse an existing entry point or extract a shared implementation, yet each reimplements it independently. Example: a shared helper already determines whether an order is cancelable, yet a private file hand-rolls its own check over order, payment, and shipping statuses; multiple private files implement identical currency formatting instead of extracting a shared utility.
- **Contract Fragmentation at the Same Layer**: Capabilities at the same interface layer, module boundary, or call layer should follow one convention for parameter shapes, return structures, error semantics, side effects, or lifecycle responsibilities, yet introduce competing calling protocols. Example: most methods in a service return `{ ok, data, error }`, while a new method throws directly; adjacent API handlers return `camelCase` in one and `snake_case` in another.
- **Implementation Paradigm Drift**: Within the same directory, layer, or technical context where a stable paradigm, file layout, or module structure is established, new code adopts a different approach without cause, forcing maintainers to remember exceptions within the same standard domain. Example: mixing CommonJS `require/module.exports` and ESM `import/export` inside the same package without a migration boundary; building some React forms as controlled components while reading the DOM directly in equivalent forms.
- **Infrastructure Entry-Point Fragmentation**: Configuration, logging, telemetry, storage, caching, or external clients already have a unified entry point, yet new code bypasses it to access the underlying mechanism directly. Example: config reads go through `getConfig()`, yet new code reads `process.env` directly; logging goes through `appLogger`, yet new code calls `console.log`.
- **Technology Selection Fragmentation**: A clear tech stack, framework, or dependency is already standardized for a responsibility, yet new code introduces or uses an interchangeable alternative, fragmenting capabilities, styling, bundling, typing, or maintenance. Example: icons are standardized on `lucide-react`, yet a new component adds `@heroicons/react`; an internal HTTP client wrapper already exists, yet new code introduces `axios`.
- **Verification Method Fragmentation**: Equivalent behaviors or layers already have a stable testing baseline, yet new tests introduce a competing approach for fixtures, mocking, assertions, test data builders, or snapshots, forcing contributors to juggle multiple patterns. Example: API tests uniformly mock requests with MSW, yet a new test monkey-patches `fetch` directly; component tests uniformly query by role, yet a new test switches to class selectors.
- **Inconsistencies at Other Abstraction Levels**: The categories above are not exhaustive. Report any divergence proven to fall within the same standard domain without a valid reason to differ when it causes duplicate implementations, standard fragmentation, maintenance divergence, or propagation of wrong standards.

## Severity Levels

Determine severity by the actual or likely consequences of the inconsistency: when code in the same standard domain follows conflicting standards, whether it has already caused a bug, how likely it is to cause bugs during routine future changes, and how much recurring maintenance effort is needed to prevent those bugs. Inherit P0–P3 or blocking labels if specified by the caller, while keeping the rationale strictly focused on inconsistency consequences. Do not downgrade findings that pass the Substantiveness & Cost-Benefit Threshold merely because a normal fix takes substantial effort, and never assign severity based on coding style or personal preference.

- **P0 / Critical**: The inconsistency has already caused business or software behavior to diverge from expectations, resulting in an actual bug. Example: fragmented payment-status constants cause one path to record an order as paid while another checks an outdated value and treats it as unpaid, leading to double charges, broken order states, or financial data needing manual repair; or fragmented API response contracts cause a caller to read the wrong shape and take an erroneous branch. Must unify the standard and address existing or imminent bad data/behavior before further implementation or release.
- **P1 / Major**: The inconsistency has not yet caused an active business-logic bug, but has fragmented a critical standard in a way that makes missed syncs, wrong checks, or misuse very likely to introduce bugs during normal future changes. Example: two separate implementations of the order-cancellation rule currently agree, but updating one without the other will allow cancellation in one entry point and deny it in another for the same order. Should be unified now to prevent future defects.
- **P2 / Minor**: The inconsistency could cause business-logic bugs in the future, and preventing them requires ongoing maintainer effort to find, compare, synchronize, and verify multiple standards on every related change. Example: multiple private files implement the same formatting logic separately, so adding currencies, precision rules, or localization requires updating every copy or risking localized display/calculation errors. Delivery can proceed, but a unification plan and follow-up verification focus should be provided.
- **P3 / Optional**: The inconsistency is unlikely to cause business-logic bugs directly, but increases cognitive load and maintenance cost while reducing rigor, uniformity, and maintainability. Example: equivalent helper functions or tests in adjacent files use inconsistent organization or naming, forcing readers and reviewers to check whether a special semantic difference is intended. Recommended for teams holding a high code-quality bar.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the in-scope code, existing shared implementations, and relevant product design, technical architecture, and public contract materials, along with any consistency focus specified by the user. If `REVIEW.md` exists at the repository root or along the directory hierarchy of the changed files, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.
4. Use existing legacy code only as consistency evidence and reference for the unification direction; do not expand the review into unrelated historical code issues.

## Review Steps

1. Identify the standard domains and existing constraints involved in the current implementation from higher-level design sources (product design, technical architecture, public contracts) and the current scope.
2. Search implementation and test code for existing shared capabilities, unified standards, stable patterns, or duplicate implementations.
3. For each candidate issue, compare semantic equivalence, behavioral contracts, state/lifecycle responsibilities, and axes of change; proceed only for cases that genuinely ought to be consistent.
4. Filter out Necessity, general Maintainability, and Correctness issues unrelated to consistency, as well as Architecture Alignment, product behavior, Performance, Security, and coding-style issues; retain candidates whose root cause is inconsistency.
5. Evaluate remaining candidates against the Typical Consistency Risks criteria to verify validity, merge duplicates sharing a root cause, and decide whether to reuse an existing standard, extract a shared implementation, or establish a new unified standard.
6. Develop a detailed proposed fix grounded in the confirmed unified standard and behavioral boundaries, explaining how to reuse, extract, migrate, merge, or unify the affected standard domains and their owning artifacts. When an existing standard is itself flawed, do not demand reusing a bad standard; report the issue only when a clearer unification direction can be proposed.
7. Run targeted static searches, local checks, or minimal call-chain verification only when doing so significantly increases confidence in the conclusion; do not run unrelated full test suites to prove a consistency issue does not exist.
8. Assign severity based on the Severity Levels criteria, and record both the rationale and verification status.
9. Emit the review results following the Output Requirements.

## Output Requirements

- Every finding must be backed by locatable evidence. Verify shared capabilities, public entry points, and adjacent implementations readable within the repository directly; do not emit unverified assumptions such as "this diverges if another module uses a different convention."
- If the caller specifies an output format, inherit it and add only the information needed to support the Consistency and duplication judgment.
- Do not report out-of-scope non-consistency issues, and do not mention that such issues belong to other skills.
- Each finding must include:
  - **Title**: A one-sentence summary of the duplicate implementation, standard fragmentation, or convention drift.
  - **Evidence Location**: The location of the current issue and the supporting consistency evidence.
  - **Consistency Issue**: How the current code deviates from the existing standard, or why equivalent scenarios ended up with multiple implementations.
  - **Basis for Consistency**: Why the relevant locations should stay consistent in semantics, behavioral contracts, state responsibilities, public contracts, or test intent.
  - **Impact**: How this risk can lead to reading or writing wrong values, taking wrong branches, calling wrong entry points, misinterpreting formats, desynchronized duplicate rules, or spreading bad standards—or simply increasing maintenance divergence, duplicated edits, and fragmented test standards.
  - **Proposed Fix**: How to reuse an existing shared capability, follow the existing standard, extract shared rules, unify the affected standard domains, or establish a clearer unified direction when the existing standard is flawed.
  - **Severity**: P0–P3 or the caller's required blocking level, along with the rationale.
  - **Certainty & Verification**: Label the finding as Confirmed or Suspected; describe the verification performed, or why verification was skipped and what residual risk remains.
- If no issues are found, explicitly state that no actionable code consistency or duplication issues were found within the current scope.
