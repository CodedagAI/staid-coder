Evaluate the actual code fix through five progressive checks in order:

1. **`applied` (`yes` / `no` / `uncertain`):** Whether the latest code actually contains edits targeting this issue (mark `no` if target code was untouched or only unrelated code changed); stop immediately if not `yes`.
2. **`direction` (`correct` / `incorrect` / `uncertain`):** Whether the overall approach addresses the root cause within spec and architectural constraints (mark `incorrect` if off-track, such as patching symptoms, masking bugs with fallbacks, or weakening tests); stop immediately if not `correct`.
3. **`accuracy`:** Whether the implemented edits themselves contain errors (such as wrong logic, boundary handling, or contract mismatches).
4. **`completeness`:** Whether related changes were missed outside the edited spot (such as sibling branches, affected callers, or necessary tests).
5. **`side_effects`:** Whether the edits introduce new regressions or negative impacts (such as breaking existing behavior or weakening security/performance boundaries).

Each of the last three checks (`accuracy`, `completeness`, `side_effects`) takes one of three JSON shapes:

- No issue: `{"status": "no_issue"}`
- Issue found: `{"status": "issue", "severity": "P0"–"P3", "detail": "specific defect description"}`
- Uncertain: `{"status": "uncertain", "missing_evidence": "missing key evidence"}`

Stop progressive evaluation immediately when any check fails to pass the blocking threshold (`applied != "yes"`, `direction != "correct"`, or any of `accuracy` / `completeness` / `side_effects` is a blocking `issue` or `uncertain`); omit or set subsequent checks to `null`. If `accuracy`, `completeness`, or `side_effects` has a non-blocking `issue`, record it normally in that check (the script automatically tracks it as a non-blocking residual without blocking resolution) and continue subsequent checks.
