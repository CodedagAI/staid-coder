---
name: review-code-performance
description: "Review code for performance or resource-efficiency risks across realistic execution paths, data scales, or resource lifecycles. Use when changes may affect response time, throughput, resource usage, or long-running stability."
---

# Code Performance Review

## Review Boundaries

- **Review Target**: Code within the current scope that enters real execution paths and may increase performance or resource-efficiency risks—affecting response time, throughput, resource usage, or long-running stability—under realistic runtime conditions such as data scale, call frequency, or resource lifecycles.
- **Exclusions**: Do not review non-performance issues such as unnecessary code, duplicate implementations, standard divergence, product behavior deviating from design, logic correctness, architecture alignment, security, general maintainability, or implementation style. Every performance finding must explain its real execution cost or resource risk.
- **Real-World Scenarios & Cost-Benefit Threshold**: Evaluate against the project's actual execution paths and data scale. Omit outright—without outputting as low-priority suggestions—theoretical edge assumptions with negligible real-world probability, or optimizations that introduce noticeable complexity and maintenance cost for limited benefit.
- **Report Only, Do Not Modify**: Provide the issue, evidence, trigger scenario, impact, severity rationale, and optimization direction without directly modifying code.

## Division of Responsibilities with Other Review Skills

### Report Separately

- **Code Necessity vs. Execution Necessity**: When an entire piece of code has no reason to exist, is never used, or should not be used in any supported scenario, it is a Necessity issue. When code needs to exist for some scenarios, but executes during most calls, common states, or hot paths where it should not run, it is a Performance issue.

## Typical Performance Risks

When evaluating the performance risks below, first verify whether the risk holds against the product design, technical architecture, public interface contracts, test list, actual call paths, data scale, performance budgets, and current review scope; then confirm whether it concretely affects startup, response time, rendering, throughput, batch duration, resource usage, or long-running stability. Consolidate multiple manifestations of the same root cause into a single finding rather than stacking separate findings per surface code snippet.

- **Redundant Work on Hot Paths**: Repeated computation, parsing, existence checks, file reads, database queries, or network requests on every request, render, event callback, queue job, loop iteration, or poll.
- **Overly Broad Execution Conditions**: Computations, reads, requests, initialization, or refreshes needed only in specific scenarios run unconditionally across most calls, common states, or hot paths, repeatedly performing skippable work.
- **Mismatched Data-Scale Handling**: Reading, expanding, sorting, or serializing entire datasets when only a subset is needed; querying, writing, or awaiting items one by one, causing N+1 patterns, overly wide scans, or batch jobs that blow up disproportionately with data scale.
- **Improper Blocking & Concurrency Control**: Independent operations run sequentially when unnecessary; synchronous I/O or heavy CPU work blocks the event loop, UI, or request hot path; or concurrent tasks lack rate limiting, backpressure, cancellation, and timeout bounds.
- **Idle Spinning in Refreshes, Polling, & State Updates**: Timers, subscription callbacks, render refreshes, cache refreshes, or state writes lack change detection, stop conditions, throttling strategies, or deduplication, causing wasted spinning.
- **Uncontrolled Resource Lifecycles**: Caches, queues, connections, file handles, event listeners, timers, background tasks, or large objects retained by closures lack cleanup, eviction, release, or clear lifecycle ownership.
- **Front-Loaded Startup & Initialization Cost**: Scanning, loading, connecting, precomputing, or constructing large objects eagerly during module load, app startup, request entry, or first-screen paths when that work could be deferred until actually needed.
- **Other Performance Risks**: The categories above are representative examples rather than an exhaustive list of performance or resource-efficiency issues. Any other issue that increases real execution cost or resource risk—and falls outside the exclusions—should be reported as a finding of this skill.

## Severity Levels

Determine severity by the performance risk's impact on real execution scenarios: whether current or immediate downstream scenarios can still complete within expected data scales, call frequencies, and resource constraints; whether startup, requests, rendering, batch processing, or queue consumption will degrade noticeably; and whether memory, CPU, I/O, network, handles, or background tasks grow unbounded over time. A given risk category does not map to a fixed level; rate by actual runtime impact and trigger frequency. If the caller specifies P0–P3 or blocking levels, inherit those labels while keeping the rationale strictly grounded in these performance impacts. Findings that pass the Real-World Scenarios & Cost-Benefit Threshold must not be downgraded merely due to normal remediation effort, nor rated based on code style or personal preference.

- **P0**: Under normal or supported usage scenarios, core entry points, startup, requests, rendering, batch processing, or queue consumption already fail to complete within acceptable time or resource limits, or confirmed unbounded resource growth makes the process, job, or delivery acceptance unable to proceed. Must be addressed before further implementation.
- **P1**: Critical hot paths, common data scales, or immediate downstream dependent scenarios will suffer noticeable response degradation, throughput drop, blocking waits, or rapid resource accumulation. Current functionality may still complete, but leaving it unaddressed will cause core experience, batch job duration, or long-running stability to worsen across subsequent iterations.
- **P2**: The performance risk holds, but impact is confined to localized paths, lower-frequency operations, bounded data scales, or non-core resources. Current delivery may proceed, though it adds observable wait time, resource consumption, operating cost, or localized scaling risk.
- **P3**: Low-impact optimization suggestions that hold only at small data scales, low-frequency paths, or minor resource waste. Output only when the caller requests low-impact items or when the path is about to become a hot path or high-volume data path.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the implementation code within scope along with necessary supporting materials such as product design docs, technical architecture docs, public contracts, performance budgets, runtime data, tests, and logs. If `REVIEW.md` exists in the repository root or the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Identify entry points, data scales, call frequencies, resource lifecycles, and performance budgets from the product design, technical architecture, public contracts, and current scope.
2. Identify candidate performance risks in the implementation code that may increase runtime, I/O, network, CPU, memory, handle, or scheduling cost.
3. Evaluate candidate issues against the typical performance risks to determine whether each holds, whether findings should be consolidated, and how to optimize execution or resource lifecycles; do not output candidates that fall solely within the exclusions.
4. Run relevant partial tests, localized benchmarks, lightweight scripts, log checks, or complexity analyses only when doing so meaningfully raises confidence in the conclusion; do not run unrelated full test suites to prove a performance issue does not exist.
5. For retained findings, work out detailed recommended changes grounded in the confirmed trigger scenario, performance impact, and behavioral boundaries, specifying how execution or resource lifecycles should be adjusted and what to verify.
6. Prioritize findings by severity level, recording both the severity rationale and verification status.
7. Output the review results per Output Requirements.

## Output Requirements

- Every finding must rest on locatable evidence. You must personally verify readable callers, caches, batching logic, or configurations inside the repository; avoid outputting unverified assumptions like "slow if callers invoke this in a loop."
- If the caller specifies an output format, inherit that format and append only the information needed for performance judgment.
- Do not output non-performance issues within the exclusions, and do not mention that those issues should be handled by other skills.
- Each finding must include:
  - **Title**: Summarize the performance or resource-efficiency risk in one sentence.
  - **Evidence Location**: List the code, doc, log, or test locations within scope that support the finding.
  - **Trigger Scenario**: Describe the actual entry point, call frequency, data scale, resource lifecycle, or runtime preconditions.
  - **Performance Issue**: Explain how the code currently executes and why this increases runtime, I/O, network, CPU, memory, handle, or scheduling cost.
  - **Impact**: Explain how the risk affects startup, response time, rendering, throughput, batch duration, resource usage, operating cost, or long-running stability.
  - **Recommended Changes**: Explain how to optimize execution or resource lifecycles—such as caching, lazy loading, batching, pagination, incremental processing, concurrent execution, rate limiting, deduplication, change detection, narrowing read scope, or adding cleanup logic.
  - **Behavioral Risk**: If the proposed optimization could change user-visible behavior, public contracts, state semantics, call ordering, or error handling, explicitly state the risk and the behavioral boundaries that must be preserved.
  - **Severity**: Assign P0–P3 (or the caller's required blocking level) and state the rationale.
  - **Certainty & Verification**: Mark the finding as confirmed or suspected; state what verification was performed, or why it was not verified along with residual risk.
- When no findings exist, explicitly state that no actionable code performance issues were found within the current scope.
