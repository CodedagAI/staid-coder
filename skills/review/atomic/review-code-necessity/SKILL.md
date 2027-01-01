---
name: review-code-necessity
description: "Review code for unnecessary implementations. Use for code reviews where changes may include unneeded code, over-defensive logic, or low-value compatibility layers."
---

# Code Necessity Review

## Review Boundaries

- **Review Target**: Code within the current scope that lacks backing from the product design, public contracts, real call paths, real failure scenarios, or explicit technical constraints—such as speculative features built for hypothetical future needs, over-generalized abstractions, unreachable branches, defensive checks for impossible preconditions, stacked redundant fallbacks, compatibility/forwarding layers with no real compatibility target, and defaults or recovery paths that mask internal bugs.
- **Exclusions**: Do not review product scope cuts, product behavioral deviations unrelated to necessity, Correctness, Architecture Alignment, Consistency or Maintainability issues unrelated to necessity, Performance, Security, or coding style. Report an issue under this skill only when its root cause is that the code lacks a genuine reason to exist.
- **Judge by Present Facts**: Base necessity on the product design, technical architecture, public contracts, test list, and real call paths. Do not keep code speculatively for capabilities that might be needed later; conversely, do not remove a capability required by current facts just because it is "currently rare."
- **Place Defenses at Failure-Prone Boundaries**: External inputs, public APIs, cross-process/network/filesystem/database/concurrency boundaries, user-controlled configs, and security boundaries generally require defensive handling. Internal paths that have already been fully normalized upstream with no alternate entry points generally do not need redundant silent defenses.
- **Expose Impossible States Rather Than Masking Them**: For states guaranteed impossible by types, state machines, contracts, or call paths, prefer assertions, explicit failures, or removal over default values, fallback paths, or swallowed errors that hide internal bugs.
- **Substantiveness & Cost-Benefit Threshold**: If removing or refactoring the code introduces change risk and maintenance cost clearly higher than keeping it, omit the finding rather than emitting it as a low-priority suggestion.
- **Report Only, Do Not Modify**: Provide the issue, evidence, judgment basis, and direction for removal, consolidation, or simplification without modifying code directly.

## Division of Responsibilities with Other Review Skills

### Report in Both

- **Necessity and Consistency**: If inconsistency leads to redundant implementations or other unnecessary code, both this skill and Consistency review (`review-code-consistency`) must report it. This skill explains why the code should not exist or should be removed/merged; Consistency review reports the standard divergence or duplicate representation.
- **Necessity and Maintainability**: If unnecessary code increases the cost of understanding, modifying, verifying, or extending the codebase, both this skill and Maintainability review (`review-code-maintainability`) must report it. This skill explains why the code should not exist or should be removed/merged; Maintainability review reports structural maintenance risks, impact scope, and structural refactoring suggestions.
- **Necessity and Product Alignment**: If a capability lacking current requirements manifests as product behavior observable by users or external systems, both this skill and Product Alignment review (`review-product-alignment`) must report it. This skill reports that the capability lacks backing from current product requirements, contracts, or call paths and should be removed or merged; Product Alignment review evaluates it as "Unspecified behavior added by implementation" to determine whether to remove the implementation or—only when it clearly better serves user goals, usability, or system constraints—document it in the product design doc. Unbacked capabilities that are purely internal with no observable product behavior (such as internal over-generalized abstractions or extension points with no product entry point) are reported only in this skill.

### Report Separately

- **Code Necessity vs. Execution Necessity**: When an entire piece of code has no reason to exist, is never used, or should never be used under any supported scenario, it belongs to this skill. When code is needed in some scenarios but executes unnecessarily on most calls, common states, or hot paths, it belongs to Performance review (`review-code-performance`).
- Include only Necessity findings within this skill's mandate; do not mention that excluded issues should be handled by other skills.

## Typical Unnecessary Code

When evaluating the unnecessary code patterns below, first confirm the behaviors, input boundaries, failure domains, and call layers genuinely required by the current feature using the product design doc, technical architecture doc, public interface contracts, test list, real call paths, and current change scope; then determine whether the target code lacks real backing. Judge by present facts: do not retain code for hypothetical future needs, and do not delete code already required by current product rules, contracts, call paths, or failure domains just because it is "currently rare." Split findings into units of unnecessary code that can be removed, merged, and verified independently; merge multiple symptoms caused by the same root cause into a single finding. Categorize according to the distinct criteria below; manifestations sharing the same criterion (e.g., "impossible preconditions" and "already handled upstream" both mean the defensive layer has no independent failure domain) belong in the same category.

- **Capabilities Without Current Requirements**: Code implementing functionality not required by the product design, public contracts, or current call paths—such as speculative code for future features, platforms, formats, or callers, or over-generalized strategies, plugins, configs, adapters, and parameterization built only for hypothetical variation. Criterion: whether a real current product requirement, contract requirement, or call path needs the capability. Example: only one export format is currently supported, yet a plugin-style format registry and multiple stub implementations are added upfront.
- **Over-Defensiveness & Masking Fallbacks**: Redundantly validating, falling back, or recovering from inputs that cannot reach this layer or have already been handled upstream, or hiding states guaranteed impossible by types, state machines, or contracts behind default values, fallback paths, or swallowed errors instead of exposing them. Criterion: along real call paths, whether this defensive layer faces an independent failure source that can still occur; if the precondition is impossible or already covered upstream, the defense is redundant and may mask internal bugs. Example: the entry point already guarantees a non-null parameter via the type system, yet an internal function still does `if (!x) return` to silently skip execution, masking a real null bug.
- **Unreachable or Zero-Value Code**: Branches made unreachable by types, enums, state machines, config ranges, routing, or call order; functions, parameters, fields, events, and fallbacks with no real callers, product entry points, or tests; and wrappers or derived state that always return the same result or merely forward/rewrap without adding semantics. Criterion: along real call paths and product entry points, whether the code can ever execute and alter any observable behavior. Example: a `switch` already handles every enum value exhaustively, yet retains an unreachable `default` branch for "fallback parsing."
- **Low-Value Compatibility & Forwarding Layers**: Old variables, old functions, forwarding wrappers, or multi-hop old-to-new call chains kept while modifying legacy code merely to reduce diff size, with no real compatibility target—doing only renaming, pass-through forwarding, default-argument forwarding, or error rewrapping without adding product semantics, boundary validation, failure handling, caching, authorization, or resource management. Criterion: whether the layer serves a real compatibility target—public API, CLI, config, storage format, plugin, cross-repo caller, or a genuine migration window, rollback need, or added responsibility; if not, merge directly. Example: rewriting the core implementation while keeping `oldFn` forwarding verbatim to `newFn` even though `oldFn` has no external callers.
- **Other Unnecessary Code**: The categories above are illustrative, not exhaustive. Report any other code lacking backing from product requirements, contracts, real call paths, real failure scenarios, or explicit technical constraints, provided it is not out of scope.

## Error Handling & Defensive Layer Criteria

Error-catching and defensive constructs—such as `try/catch`, default values, and fallback paths—are necessary only when handling failure sources that this system cannot control and cannot eliminate by fixing its own code. Base the judgment on the source of the error, not on the assumption that "this line might throw."

### Judge by Error Source

- **External Failure Sources Beyond System Control**: Must be caught and handled. These include user input, network, filesystem, database, IPC, child processes, third-party APIs and libraries, OS resources (memory, file descriptors/handles, timeouts), concurrency timing, and deserializing external data. Because these failures cannot be eliminated by fixing internal code, they must be caught at the boundary and turned into controlled outcomes or explicit failures.
- **Internal Errors Originating Within the System**: Do not defend against these with `try/catch`; fix them inside the system so the invalid state cannot occur. For internal states ruled out by types, state machines, contracts, or call flows, eliminate them through assertions, explicit failures, or corrected logic instead of assuming they will still happen and adding fallbacks elsewhere. If an internal condition is legitimate and expected to occur (not a bug), express it via normal control flow (return values, `Result / Option`, conditional branches) rather than catching and swallowing exceptions.

### Boundary Catch-All vs. Masking Fallback

Not every handler that catches internal errors is over-defensive; the key distinction is whether the error is surfaced or hidden after being caught:

- **Legitimate Boundary Catch-All**: At top-level boundaries such as request handlers, event loops, or job workers, a unified catch-all converts unexpected errors into controlled failures and logs/reports them to prevent process crashes or cascading impact on other requests. It covers the independent failure domain of "any unexpected error" and makes failures visible, making it necessary defense in depth.
- **Masking Fallback**: Whether inside internal code or at a top-level boundary, catching an internal error that should be fixed and then returning a default value, taking a fallback path, or silently continuing hides real bugs and prevents them from surfacing.

### When to Report as Unnecessary

Report a `try/catch` or default value as unnecessary if it guards against internal errors that can be eliminated by fixing the system itself, or if it hides internal errors instead of surfacing them. Recommend fixing the root cause, enforcing invariants, using assertions, or failing explicitly, and specify which internal bugs are currently being masked. A `try/finally` block used solely for resource cleanup without swallowing errors, as well as catching typed exceptions thrown by a third-party library as part of its normal API contract, do not fall into this category.

## Compatibility & Forwarding Layer Criteria

Compatibility variables, wrapper functions, and forwarding layers retained while modifying legacy code are necessary only when a real compatibility target exists. Evaluate in the following order.

### Confirm Launch Status First

Whether backward compatibility is necessary depends on whether the project has already launched to real users:

- **Confirmed Pre-Launch**: Prefer decisive refactoring, renaming, and consolidation; retain no compatibility layers for earlier versions.
- **Launch Status Unknown**: Ask the user first; if asking is impractical or the caller asks to proceed, default to treating the project as launched.
- **Already Launched**: Necessary backward compatibility is justified, but it must still have a concrete compatibility target, trigger entry point, migration window, rollback value, or external caller; do not add compatibility layers indiscriminately without checking conditions or reachability.

### Do Not Treat Large Diff Size as a Reason to Keep Compatibility Layers

Do not use "broad renaming or straightforward refactoring touches many call sites" by itself as a justification for keeping a compatibility/forwarding layer:

- Mechanical renames of variables, fields, functions, or call sites can usually be completed safely via search-and-replace, language servers, type checking, and targeted tests.
- Even when changes are not purely mechanical, as long as the transformation rules are clear and the semantic scope is well-defined, the AI agent should perform the broad replacement or straightforward refactoring directly instead of bypassing necessary consolidation with a low-value compatibility layer.
- A compatibility layer may be justified only when replacement involves a real public contract, external callers, a migration window, or semantic uncertainty.

### Compatibility Layers Usually Worth Keeping

Compatibility layers in the following cases usually serve a real compatibility target and should not be reported as unnecessary:

- The legacy entry point remains a public API, CLI, configuration field, storage format, plugin interface, or cross-repository contract.
- It supports a defined migration window, deprecation period, rollback path, data upgrade path, or third-party callers.
- The wrapper carries real responsibilities such as input boundary validation, permission checks, transaction control, resource management, caching, telemetry, error semantic translation, or cross-version adaptation.

### When to Report as Unnecessary

If evidence shows the scenario calls for clean refactoring and consolidation, yet the implementation merely forwards calls and accumulates low-value, low-effort indirection layers, report it as unnecessary. Specify which layers can be merged, what complexity keeping them creates, and why the compatibility rationale does not hold.

## Severity Levels

Determine severity by the actual consequences of the unnecessary code across three concrete dimensions: whether it is actively masking or causing erroneous behavior on a core path (i.e., whether replacing it with an assertion or deleting it would expose a real hidden defect), whether it blocks the current or immediate follow-up changes (i.e., whether the next change must remove or work around it first), and whether it imposes recurring testing, debugging, and maintenance overhead on every related change versus being harmless redundancy whose deletion causes no observable difference. No category of unnecessary code maps rigidly to a single level; evaluate all three dimensions together. Inherit P0–P3 or blocking labels if specified by the caller, while keeping the rationale strictly focused on these consequences. Do not downgrade findings that pass the Substantiveness & Cost-Benefit Threshold merely because a normal fix takes substantial effort, and never assign severity based on coding style or personal preference.

- **P0 / Critical**: The unnecessary code is actively masking or causing erroneous behavior on a core path—such as a silent fallback swallowing a core failure, an overly broad default letting bad data through, or a masking recovery path bypassing a security or data boundary—hiding a real defect that is already producing or will directly produce wrong results or data corruption. Replacing it with an assertion, explicit failure, or removal would immediately expose the defect. Must be addressed before further implementation or release. Example: a top-level `catch` swallows all exceptions and returns a default success, hiding core database write failures so users see success while data is never persisted.
- **P1 / Major**: The unnecessary code does not currently cause wrong behavior directly, but blocks or constrains the current feature, public contract, or immediate follow-up changes—such as an over-generalized abstraction or premature extension point forcing current changes to build around it, or a compatibility/forwarding layer deferring necessary refactoring so follow-up code must keep working around obsolete structure. Should be removed or merged before delivering the current feature. Example: the core export implementation was rewritten, yet the entire legacy format-plugin abstraction and forwarding layer was kept, forcing upcoming feature extensions to work around that obsolete layer.
- **P2 / Minor**: The unnecessary code neither blocks work nor causes wrong behavior today, but adds recurring overhead on every related change—such as redundant branches, layers, or configs inflating the test matrix, adding debugging hops, forcing readers to reason about dead code, or redundant fallbacks that could mask future bugs. Delivery can proceed, but removal/consolidation guidance should be provided. Example: reserving a strategy interface and config options for a hypothetical second payment provider when only one exists, requiring every payment logic change to keep that unused abstraction in sync.
- **P3 / Optional**: Low-impact redundancy such as an unreachable dead branch or a zero-value wrapper whose deletion changes no observable behavior and only slightly improves readability. Emit only when the caller asks to record low-impact items, or when the area is expected to change frequently. Example: an unreachable `default` branch already excluded by type narrowing whose deletion changes no behavior.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the in-scope implementation code along with relevant product design, technical architecture, public contracts, tests, and supporting materials, and confirm whether the project is already launched and whether migration windows or rollback requirements exist. If `REVIEW.md` exists at the repository root or along the directory hierarchy of the changed files, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.
4. Use existing legacy code only as evidence of current code necessity, real call paths, defensive boundaries, or impossible states; do not expand the review into unrelated historical code issues.

## Review Steps

1. Confirm the behaviors, input boundaries, failure domains, and call layers genuinely required by the current feature from the product design, technical architecture, public contracts, test list, and real call paths, and confirm the project's launch status and compatibility requirements.
2. Identify candidate unnecessary code lacking real backing: capabilities without current requirements, over-defensiveness and masking fallbacks, unreachable or zero-value code, and low-value compatibility/forwarding layers.
3. For candidates involving capabilities without current requirements, determine whether they manifest as product behavior observable by users or external systems. If so, follow the division of responsibilities so Product Alignment review also evaluates them while this skill still reports the Necessity perspective; if purely internal, report only in this skill.
4. For defensive-code candidates, apply the Error Handling & Defensive Layer Criteria along real call paths to determine whether the failure source is outside the system's control, whether this layer has an independent entry point or failure domain, and whether removing it allows internal bugs to surface earlier and more clearly.
5. For compatibility/forwarding candidates, apply the Compatibility & Forwarding Layer Criteria to check for a real compatibility target and decide whether to retain the layer or refactor and consolidate directly.
6. Validate candidate findings against the Typical Unnecessary Code criteria, merge duplicates sharing a root cause, and confirm that current behavior, necessary defenses, security boundaries, and testability remain intact after removal, consolidation, or simplification.
7. Run targeted searches, type checks, or selective tests only when needed to verify real entry points, callers, configs, or error paths. Do not run unrelated full test suites for a Necessity review, and do not modify code directly to test a recommendation.
8. Assign severity based on the Severity Levels criteria, and record both the rationale and verification status.
9. Emit the review results following the Output Requirements.

## Output Requirements

- Every finding must be backed by locatable evidence. Verify callers, upstream validations, and type constraints readable within the repository directly; do not emit unverified assumptions such as "this is redundant if upstream already validates it."
- If the caller specifies an output format, inherit it and add only the information needed to support the Necessity judgment.
- Do not report out-of-scope non-necessity issues, and do not mention that such issues belong to other skills.
- Each finding must include:
  - **Title**: A one-sentence summary of the unnecessary-code issue.
  - **Evidence Location**: The location of the unnecessary code and supporting evidence such as product contracts, call paths, type constraints, state machines, tests, or code search results.
  - **Necessity Issue**: Why the code, branch, abstraction, defense, or fallback lacks a real reason to exist.
  - **Judgment Basis**: Whether invalid inputs can still reach this layer, whether upstream/downstream already provide independent defense, or whether a compatibility/forwarding layer has a real compatibility target.
  - **Impact**: The error risks, blocking effects, recurring testing/debugging/maintenance overhead, or risk of masking internal bugs caused by keeping the code.
  - **Recommended Fix**: Direction for removing, merging, simplifying, or replacing the code with an assertion/explicit failure, confirming that current behavior, necessary defenses, and security boundaries remain intact.
  - **Severity**: P0–P3 or the caller's required blocking level, along with the rationale.
  - **Certainty & Verification**: Label the finding as Confirmed, Suspected, or Uncertain; describe the verification performed, or why verification was skipped and what residual risk remains.
- If no issues are found, explicitly state that no actionable code necessity issues were found within the current scope.
