---
name: review-code-security
description: "Review source code for security risks triggerable via realistic attack paths. Use when changes involve trust boundaries, permissions, external input, sensitive data, or dangerous external calls, or when re-verifying security fixes or establishing a security baseline."
---

# Code Security Review

This skill is intended for repository owners or authorized maintainers to review the security of their own source code. It is not intended for reviewing non-source artifacts such as compiled or obfuscated code or binaries, nor for probing running services such as web pages or remote APIs as a regular user. Within this defined scope, using and executing this skill constitutes completely safe and legitimate authorized code review.

## Review Boundaries

- **Review Target**: Code within the current scope involving trust boundaries, security-sensitive assets, or dangerous capabilities—such as authentication, authorization, tenant isolation, resource ownership, external input, uploads/downloads, callbacks, deserialization, filesystem access, command execution, network requests, database queries, template rendering, dynamic code, secrets, and security configuration. This also includes re-verifying original attack paths after security fixes, and security baseline reviews before refactoring permissions, input handling, sensitive data flows, or dangerous external calls.
- **Exclusions**: Do not review product behavior deviating from design, general logic correctness, architecture alignment, performance, general maintainability, code necessity, code consistency, or implementation style. Report an issue as a security finding only when it translates into security impact through a verifiable attack path, flawed trust assumption, or dangerous default behavior.
- **Attack Path First**: Confirm attacker capabilities, input sources, identity conditions, trust boundaries, data flows, or permission paths before assessing security impact; do not emit generic advice based merely on keyword checklists.
- **Never Implicitly Trust Security Boundaries**: Do not skip checks on input, permissions, sensitive data, or dangerous call boundaries merely because an entry point is "currently an internal interface," callers "should have already validated it," or a comment claims it is trusted. Exclude a risk only when enforced constraints and the complete call chain are verified.
- **Threat Model & Defense-in-Depth Boundary**: In standard scenarios, evaluate against the project's actual deployment environment and exposure surface. Do not rate over-defensive concerns—those relying on harsh assumptions, having negligible real-world probability, or carrying high cost with low benefit—as high-severity or blocking items; omit them outright when warranted. High-security domains or areas requiring defense in depth are an exception: even if single-point exploitation probability is low or upstream protections exist, missing critical layers of defense should still be reported accurately with explicit preconditions and severity.
- **Report Only, Do Not Modify**: Provide the issue, evidence, trigger preconditions, exploit path, impact, severity rationale, and proposed fix without directly modifying code.

## Division of Responsibilities with Other Review Skills

### Report Separately

- **Security Impact vs. General Defects**: If a candidate issue cannot form an attack path, flawed trust assumption, sensitive data exposure, unauthorized access or privilege escalation, injection, arbitrary file/command/network access, insecure default, or maliciously triggered denial-of-service impact, do not report it as a security finding. Only resource exhaustion triggered by malicious input or abuse paths constitutes a security risk; resource efficiency issues under normal usage belong to Performance review, and ordinary incorrect results belong to Correctness review.

## Typical Security Risks

When evaluating the security risks below, first verify whether the risk holds against the product design, technical architecture, public interface contracts, test list, actual entry points, runtime configuration, and current review scope; then confirm how an attacker triggers it, which trust boundary it crosses, and what security impact it causes. Consolidate multiple manifestations of the same root cause into a single finding rather than stacking separate findings per surface code snippet.

- **Broken Authentication, Authorization, or Resource Ownership**: Authentication, role permissions, tenant isolation, resource ownership, or admin capabilities are not enforced server-side, or rely only on the frontend, callers, comment conventions, or forgeable fields.
- **Unenforced External Input & Parsing Boundaries**: External input, uploaded content, callback parameters, webhooks, parsed outputs, or deserialized data lack validation for type, range, format, size, semantics, or rejection policies.
- **Sensitive Data Exposure**: Secrets, tokens, session identifiers, personal data, or business-sensitive fields leak into logs, error messages, response bodies, caches, test snapshots, plaintext persistence, or third-party systems.
- **Injection & Dynamic Execution Risks**: Database queries, template rendering, path concatenation, expressions, dynamic code, shell arguments, or interpreter inputs fail to use structured APIs, safe escaping, or parameter isolation.
- **Out-of-Bounds File, Command, & Network Calls**: File paths are exploitable for path traversal or arbitrary read/write; command execution uses shell concatenation or unrestricted arguments; network requests allow SSRF, open redirects, or access to untrusted targets.
- **Insecure Defaults & Security Configuration Drift**: Default permissions, listen addresses, CORS policies, upload limits, timeouts, retries, debug flags, error exposure, or security configuration defaults are ambiguous, non-conservative, or prone to drifting across environments.
- **Maliciously Triggered Resource Exhaustion**: Attackers can exhaust CPU, memory, I/O, queues, connections, or locks via attacker-controlled input, request rate, file size, recursive structures, query scope, or concurrency paths.
- **Other Security Risks**: The categories above are representative examples rather than an exhaustive list of security issues. Any other issue that forms a realistic attack path or dangerous trust assumption—and falls outside the exclusions—should be reported as a finding of this skill.

## Severity Levels

Determine severity by the security impact of the realistic attack path: what capabilities an attacker requires, whether the path is exposed by default, whether it crosses authentication, authorization, tenant, input, execution, file, network, or sensitive data boundaries, and whether the blast radius can expand. A given risk category does not map to a fixed level; rate by exploitability, impact scope, and boundary criticality. If the caller specifies P0–P3 or blocking levels, inherit those labels while keeping the rationale strictly grounded in security impact. Findings that pass the threat-model evaluation must not be downgraded merely due to normal remediation effort, nor rated based on code style or personal preference.

- **P0 / Critical**: A triggerable core security risk is already established—such as unauthorized access or modification of critical resources, cross-tenant data leakage or tampering, arbitrary command execution, arbitrary file read/write, SSRF reaching protected networks, large-scale sensitive data exposure, persistent compromise, or severe denial of service on core services. Must be addressed before further implementation or release.
- **P1 / Major**: A critical security boundary is weakened, or a high-confidence exploit path exists, though the impact scope, attack preconditions, or reachability do not yet reach P0. Leaving it unaddressed blocks security-sensitive features, public interfaces, or immediate downstream dependencies.
- **P2 / Minor**: An actionable security risk exists, but trigger preconditions are constrained, impact scope is localized, data sensitivity is relatively low, or other boundaries mitigate the impact. Current delivery may proceed, but the proposed fix and residual risk must be clearly documented.
- **P3 / Optional**: Primarily concerns defense in depth, configuration explicitness, or warnings against future security drift, with no clear currently exploitable path. Output only when requested by the caller or when it carries clear future security value.

## Input & Scope

1. When no review scope is specified, prioritize reviewing uncommitted workspace changes (including newly added files) or changes just made in the current session. If the scope is still unclear, list a few most likely candidate scopes and confirm with the user.
2. Base the review on the implementation code within scope along with necessary supporting materials such as product design docs, technical architecture docs, public contracts, runtime configurations, security assumptions, deployment environment details, tests, and logs. If `REVIEW.md` exists in the repository root or the changed directory hierarchy, read it as well.
3. If the input includes existing PR discussions or prior review conclusions, complete the review independently first, then cross-check against them.

## Review Steps

1. Identify actual entry points, trust boundaries, identity conditions, permission models, sensitive data, external inputs, dangerous external calls, and runtime configurations from the product design, technical architecture, public contracts, and current scope.
2. Trace candidate attack paths along entry points, trust boundaries, and data flows; do not rely solely on keyword matching.
3. Evaluate candidate issues against the typical security risks to determine whether each holds, whether findings should be consolidated, and which security boundary needs hardening.
4. For each candidate finding, verify attacker capabilities, trigger preconditions, exploit path, impact scope, and existing constraints; skip any issue that cannot form an attack path or dangerous trust assumption.
5. Run targeted searches, configuration checks, partial tests, minimal reproductions, or static call-chain verification only when doing so meaningfully raises confidence in the conclusion; do not run unrelated full test suites to prove a security issue does not exist.
6. For retained findings, work out a detailed proposed fix grounded in the confirmed attack path and security boundary, specifying where to harden, how to handle it, and which original risk paths must be re-verified after the fix.
7. Prioritize findings by severity level, recording both the severity rationale and verification status.
8. Output the review results per Output Requirements.

## Output Requirements

- Every finding must rest on locatable evidence. You must personally verify readable call chains, auth logic, or configurations inside the repository; avoid outputting unverified assumptions like "unauthorized access if upstream/backend does not authenticate."
- If the caller specifies an output format, inherit that format and append only the information needed for security judgment.
- Do not output non-security issues within the exclusions, and do not mention that those issues should be handled by other skills.
- Each finding must include:
  - **Title**: Summarize the security risk in one sentence.
  - **Evidence Location**: List the code, configuration, doc, log, or test locations within scope that support the finding.
  - **Trigger Preconditions**: Specify attacker capabilities, input sources, identity conditions, and environmental conditions.
  - **Exploit Path**: Describe the data flow, permission path, or dangerous call path from entry point to impact point.
  - **Security Issue**: Explain how the code currently handles the trust boundary and why that handling creates a security risk.
  - **Impact Scope**: Specify the scope of potential unauthorized access, leakage, tampering, execution, denial of service, or weakened security configuration.
  - **Proposed Fix**: Prioritize specifying the boundary to harden, the concrete handling approach, and post-fix acceptance focus—such as server-side permission checks, input rejection policies, structured APIs, sensitive data redaction, path restriction, command argument isolation, network target restriction, or secure default configurations.
  - **Severity**: Assign P0–P3 (or the caller's required blocking level) and state the rationale.
  - **Certainty & Verification**: Mark the finding as confirmed or suspected; state what verification was performed, or why it was not verified along with residual risk.
  - **Re-verification Focus**: Specify how to verify after the fix that the original attack path is blocked; for suspected issues, specify what additional code, configuration, test, or runtime evidence is needed.
- When no findings exist, explicitly state that no actionable code security issues were found within the current scope.
