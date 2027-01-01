"""State machine, severity scopes, and judgment rules for auto-review."""

from __future__ import annotations

from typing import Any

SEVERITIES: tuple[str, ...] = ("P0", "P1", "P2", "P3")
ALL_SEVERITIES: tuple[str, ...] = ("P0", "P1", "P2", "P3", "N")
SEVERITY_RANK: dict[str, int] = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "N": 4}
EXISTENCE_VALUES: tuple[str, ...] = ("exists", "not_exists", "uncertain")

CONSENSUS_TERMINAL_STATES: frozenset[str] = frozenset(
    {
        "resolved",
        "consensus_rejected",
        "consensus_non_blocking",
        "exempt_non_blocking",
        "consensus_uncertain",
    }
)

IMMEDIATE_TERMINAL_STATES: frozenset[str] = frozenset(
    {
        "non_blocking",
        "fixed",
        "intentionally_skipped",
    }
)

ALL_STATES: frozenset[str] = frozenset(
    {
        "pending_review",
        "consensus_confirmed",
        "consensus_rejected",
        "consensus_non_blocking",
        "exempt_non_blocking",
        "consensus_uncertain",
        "pending_skip_verification",
        "fixed_pending_review",
        "fixed_pending_meta_review",
        "resolved",
        "pending_fix",
        "non_blocking",
        "fixed",
        "intentionally_skipped",
    }
)

ALL_OPERATIONS: frozenset[str] = frozenset(
    {
        "initial",
        "synthesis",
        "meta-review",
        "fix",
        "fix-review",
        "fix-meta-review",
    }
)

CONSENSUS_TRANSITIONS: dict[tuple[str, str], frozenset[str]] = {
    ("pending_review", "meta-review"): frozenset(
        {
            "pending_review",
            "consensus_confirmed",
            "consensus_rejected",
            "consensus_non_blocking",
            "consensus_uncertain",
        }
    ),
    ("consensus_confirmed", "fix"): frozenset(
        {
            "fixed_pending_review",
            "pending_skip_verification",
        }
    ),
    ("pending_skip_verification", "meta-review"): frozenset(
        {
            "pending_skip_verification",
            "consensus_confirmed",
            "consensus_rejected",
            "consensus_non_blocking",
            "consensus_uncertain",
        }
    ),
    ("fixed_pending_review", "fix-review"): frozenset(
        {
            "resolved",
            "fixed_pending_meta_review",
        }
    ),
    ("fixed_pending_meta_review", "fix-meta-review"): frozenset(
        {
            "resolved",
            "fixed_pending_meta_review",
            "consensus_confirmed",
            "consensus_uncertain",
        }
    ),
}

IMMEDIATE_TRANSITIONS: dict[tuple[str, str], frozenset[str]] = {
    ("pending_fix", "fix"): frozenset({"fixed", "intentionally_skipped"}),
}

FIX_REVIEW_CHECK_ORDER: tuple[str, ...] = (
    "applied",
    "direction",
    "accuracy",
    "completeness",
    "side_effects",
)


def validate_blocking_threshold(blocking: Any) -> str:
    """Validate that blocking is a single scalar threshold in P0..P3."""
    if not isinstance(blocking, str):
        raise ValueError(
            "blocking must be a single scalar threshold string ('P0', 'P1', 'P2', or 'P3')."
        )
    normalized = blocking.strip()
    if normalized not in SEVERITIES:
        raise ValueError(
            f"Invalid blocking threshold {blocking!r}; expected one of {', '.join(SEVERITIES)}."
        )
    return normalized


def compute_severity_scopes(blocking_threshold: str) -> dict[str, list[str]]:
    """Derive blocking, meta-review, and exempt severity lists from the threshold."""
    threshold = validate_blocking_threshold(blocking_threshold)
    threshold_rank = SEVERITY_RANK[threshold]
    blocking = [sev for sev in SEVERITIES if SEVERITY_RANK[sev] <= threshold_rank]
    meta_max_rank = min(threshold_rank + 1, SEVERITY_RANK["P3"])
    meta_review = [sev for sev in SEVERITIES if SEVERITY_RANK[sev] <= meta_max_rank]
    exempt = [sev for sev in SEVERITIES if SEVERITY_RANK[sev] > meta_max_rank]
    return {
        "threshold": threshold,
        "blocking": blocking,
        "meta_review": meta_review,
        "exempt": exempt,
    }


def is_blocking_severity(severity: str, blocking_threshold: str) -> bool:
    """Return True if severity meets or exceeds the blocking threshold."""
    threshold = validate_blocking_threshold(blocking_threshold)
    if severity not in ALL_SEVERITIES:
        raise ValueError(f"Invalid severity {severity!r}.")
    if severity == "N":
        return False
    return SEVERITY_RANK[severity] <= SEVERITY_RANK[threshold]


def validate_existence_and_severity(
    existence: Any,
    severity: Any,
    *,
    allow_not_exists: bool = True,
) -> tuple[str, str]:
    """Validate existence and severity compatibility for a single judgment."""
    if not isinstance(existence, str) or existence not in EXISTENCE_VALUES:
        raise ValueError(
            f"Invalid existence {existence!r}; expected one of {', '.join(EXISTENCE_VALUES)}."
        )
    if existence == "not_exists" and not allow_not_exists:
        raise ValueError("Initial review findings cannot have existence='not_exists'.")
    if not isinstance(severity, str) or severity not in ALL_SEVERITIES:
        raise ValueError(
            f"Invalid severity {severity!r}; expected one of {', '.join(ALL_SEVERITIES)}."
        )
    if existence == "exists" and severity == "N":
        raise ValueError("When existence='exists', severity must be P0, P1, P2, or P3 (not 'N').")
    if existence == "not_exists" and severity != "N":
        raise ValueError("When existence='not_exists', severity must be 'N'.")
    if existence == "uncertain" and severity == "N":
        raise ValueError(
            "When existence='uncertain', severity must record the hypothetical severity (P0-P3)."
        )
    return existence, severity


def initial_state_for_finding(
    severity: str,
    blocking_threshold: str,
    timing: str,
) -> str:
    """Compute the initial state of a newly created finding on a master record."""
    if severity not in SEVERITIES:
        raise ValueError(f"Initial finding severity must be one of {SEVERITIES}, got {severity!r}.")
    scopes = compute_severity_scopes(blocking_threshold)
    if timing == "consensus":
        if severity in scopes["meta_review"]:
            return "pending_review"
        return "exempt_non_blocking"
    if timing == "immediate":
        if severity in scopes["blocking"]:
            return "pending_fix"
        return "non_blocking"
    raise ValueError(f"Unsupported remediation timing {timing!r}.")


def is_terminal_state(state: str, timing: str) -> bool:
    """Return True if state requires no further automated dispatch under timing."""
    if state not in ALL_STATES:
        raise ValueError(f"Unknown item state {state!r}.")
    if timing == "consensus":
        return state in CONSENSUS_TERMINAL_STATES
    if timing == "immediate":
        return state in IMMEDIATE_TERMINAL_STATES
    raise ValueError(f"Unsupported remediation timing {timing!r}.")


def next_operation_for_state(state: str, timing: str) -> str | None:
    """Return the next automated operation for state, or None if terminal."""
    if state not in ALL_STATES:
        raise ValueError(f"Unknown item state {state!r}.")
    if timing == "consensus":
        mapping = {
            "pending_review": "meta-review",
            "pending_skip_verification": "meta-review",
            "consensus_confirmed": "fix",
            "fixed_pending_review": "fix-review",
            "fixed_pending_meta_review": "fix-meta-review",
        }
        if state in mapping:
            return mapping[state]
        if state in CONSENSUS_TERMINAL_STATES:
            return None
        raise ValueError(f"State {state!r} is not valid in consensus mode.")
    if timing == "immediate":
        if state == "pending_fix":
            return "fix"
        if state in IMMEDIATE_TERMINAL_STATES:
            return None
        raise ValueError(f"State {state!r} is not valid in immediate mode.")
    raise ValueError(f"Unsupported remediation timing {timing!r}.")


def is_valid_transition(prev_state: str, operation: str, next_state: str, timing: str) -> bool:
    """Check whether (prev_state, operation -> next_state) is allowed."""
    table = CONSENSUS_TRANSITIONS if timing == "consensus" else IMMEDIATE_TRANSITIONS
    allowed = table.get((prev_state, operation))
    return allowed is not None and next_state in allowed


def advance_meta_review(
    prev_judgment: dict[str, Any],
    curr_judgment: dict[str, Any],
    blocking_threshold: str,
    *,
    skip_verification: bool = False,
) -> dict[str, Any]:
    """Advance an item after a meta-review (standard or skip verification)."""
    prev_existence, prev_severity = validate_existence_and_severity(
        prev_judgment.get("existence"),
        prev_judgment.get("severity"),
    )
    curr_existence, curr_severity = validate_existence_and_severity(
        curr_judgment.get("existence"),
        curr_judgment.get("severity"),
    )

    prev_blocking = (
        is_blocking_severity(prev_severity, blocking_threshold)
        if prev_existence == "exists"
        else False
    )
    curr_blocking = (
        is_blocking_severity(curr_severity, blocking_threshold)
        if curr_existence == "exists"
        else False
    )

    existence_agreed = prev_existence == curr_existence
    blocking_agreed = (prev_blocking == curr_blocking) if existence_agreed else False
    stay_state = "pending_skip_verification" if skip_verification else "pending_review"

    agreement_raw = curr_judgment.get("agreement") or {}
    if not isinstance(agreement_raw, dict):
        raise ValueError("meta-review 'agreement' must be an object when provided.")

    if not existence_agreed:
        next_state = stay_state
    elif curr_existence == "not_exists":
        next_state = "consensus_rejected"
    elif curr_existence == "uncertain":
        next_state = "consensus_uncertain"
    else:
        # Both previous and current judgments agree the issue exists.
        if not blocking_agreed:
            next_state = stay_state
        elif not curr_blocking:
            next_state = "consensus_non_blocking"
        elif skip_verification:
            # Skip verification only checks existence and blocking status.
            next_state = "consensus_confirmed"
        else:
            root_cause = agreement_raw.get("root_cause")
            solution = agreement_raw.get("solution")
            if not isinstance(root_cause, bool) or not isinstance(solution, bool):
                raise ValueError(
                    "Standard meta-review on a blocking existing issue must provide boolean "
                    "agreement.root_cause and agreement.solution."
                )
            next_state = "consensus_confirmed" if (root_cause and solution) else "pending_review"

    return {
        "next_state": next_state,
        "existence": curr_existence,
        "severity": curr_severity,
        "blocking": curr_blocking,
        "derived_agreement": {
            "existence": existence_agreed,
            "blocking": blocking_agreed,
            **(
                {
                    "root_cause": agreement_raw["root_cause"],
                    "solution": agreement_raw["solution"],
                }
                if (
                    not skip_verification
                    and existence_agreed
                    and curr_existence == "exists"
                    and blocking_agreed
                    and curr_blocking
                    and isinstance(agreement_raw.get("root_cause"), bool)
                    and isinstance(agreement_raw.get("solution"), bool)
                )
                else {}
            ),
        },
    }


def advance_fix(
    curr_judgment: dict[str, Any],
    blocking_threshold: str,
    timing: str,
) -> dict[str, Any]:
    """Advance an item after a fix operation."""
    existence, severity = validate_existence_and_severity(
        curr_judgment.get("existence"),
        curr_judgment.get("severity"),
    )
    applied = curr_judgment.get("applied")
    intentionally_skipped = curr_judgment.get("intentionally_skipped")
    if not isinstance(applied, bool) or not isinstance(intentionally_skipped, bool):
        raise ValueError("fix judgment must provide boolean 'applied' and 'intentionally_skipped'.")
    if applied == intentionally_skipped:
        raise ValueError(
            "fix judgment must set exactly one of 'applied' or 'intentionally_skipped' to true."
        )

    blocking = is_blocking_severity(severity, blocking_threshold) if existence == "exists" else False

    if applied:
        if existence != "exists" or not blocking:
            raise ValueError(
                "When applied=true, the confirmed issue must have existence='exists' and a blocking severity."
            )
        next_state = "fixed_pending_review" if timing == "consensus" else "fixed"
    else:
        if existence == "exists" and blocking:
            raise ValueError(
                "Cannot intentionally skip a fix when the confirmed issue still exists and is blocking."
            )
        next_state = (
            "pending_skip_verification" if timing == "consensus" else "intentionally_skipped"
        )

    return {
        "next_state": next_state,
        "existence": existence,
        "severity": severity,
        "blocking": blocking,
        "applied": applied,
        "intentionally_skipped": intentionally_skipped,
    }


def _normalize_tiered_check(name: str, raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        if raw == "no_issue":
            return {"status": "no_issue"}
        raise ValueError(
            f"Check '{name}' string shorthand only supports 'no_issue'; "
            "use an object for 'issue' or 'uncertain'."
        )
    if not isinstance(raw, dict):
        raise ValueError(f"Check '{name}' must be 'no_issue' or an object.")
    status = raw.get("status")
    if status == "no_issue":
        return {"status": "no_issue"}
    if status == "issue":
        sev = raw.get("severity")
        detail = raw.get("detail")
        if not isinstance(sev, str) or sev not in SEVERITIES:
            raise ValueError(f"Check '{name}' with status='issue' requires severity in P0-P3.")
        if not isinstance(detail, str) or not detail.strip():
            raise ValueError(f"Check '{name}' with status='issue' requires non-empty detail.")
        return {"status": "issue", "severity": sev, "detail": detail.strip()}
    if status == "uncertain":
        missing = raw.get("missing_evidence")
        if not isinstance(missing, str) or not missing.strip():
            raise ValueError(
                f"Check '{name}' with status='uncertain' requires non-empty missing_evidence."
            )
        return {"status": "uncertain", "missing_evidence": missing.strip()}
    raise ValueError(
        f"Check '{name}' has invalid status {status!r}; expected 'no_issue', 'issue', or 'uncertain'."
    )


def evaluate_fix_review_checks(
    checks: Any,
    blocking_threshold: str,
) -> dict[str, Any]:
    """Validate and evaluate the five progressive fix-review checks."""
    if not isinstance(checks, dict):
        raise ValueError("fix-review / fix-meta-review requires a 'checks' object.")
    unknown_keys = set(checks.keys()) - set(FIX_REVIEW_CHECK_ORDER)
    if unknown_keys:
        raise ValueError(f"Unknown keys in 'checks': {sorted(unknown_keys)}.")

    normalized: dict[str, Any] = {}
    effective_signature: list[tuple[str, str]] = []
    non_blocking_residuals: list[dict[str, str]] = []

    def assert_subsequent_absent(start_idx: int, reason: str) -> None:
        for later_key in FIX_REVIEW_CHECK_ORDER[start_idx:]:
            if checks.get(later_key) is not None:
                raise ValueError(
                    f"Progressive check stopped because {reason}; subsequent check '{later_key}' must be omitted or null."
                )

    applied = checks.get("applied")
    if applied not in ("yes", "no", "uncertain"):
        raise ValueError("checks.applied must be 'yes', 'no', or 'uncertain'.")
    normalized["applied"] = applied
    if applied != "yes":
        assert_subsequent_absent(1, f"checks.applied={applied!r}")
        outcome = "not_applied" if applied == "no" else "uncertain"
        effective_signature.append(("applied", outcome))
        return {
            "outcome": outcome,
            "stop_at": "applied",
            "effective_signature": effective_signature,
            "non_blocking_residuals": non_blocking_residuals,
            "normalized_checks": normalized,
        }
    effective_signature.append(("applied", "pass"))

    direction = checks.get("direction")
    if direction not in ("correct", "incorrect", "uncertain"):
        raise ValueError("checks.direction must be 'correct', 'incorrect', or 'uncertain'.")
    normalized["direction"] = direction
    if direction != "correct":
        assert_subsequent_absent(2, f"checks.direction={direction!r}")
        outcome = "wrong_direction" if direction == "incorrect" else "uncertain"
        effective_signature.append(("direction", outcome))
        return {
            "outcome": outcome,
            "stop_at": "direction",
            "effective_signature": effective_signature,
            "non_blocking_residuals": non_blocking_residuals,
            "normalized_checks": normalized,
        }
    effective_signature.append(("direction", "pass"))

    for idx, key in enumerate(("accuracy", "completeness", "side_effects"), start=2):
        raw_val = checks.get(key)
        if raw_val is None:
            raise ValueError(f"checks.{key} is required when earlier checks passed.")
        entry = _normalize_tiered_check(key, raw_val)
        normalized[key] = entry
        if entry["status"] == "no_issue":
            effective_signature.append((key, "pass_threshold"))
            continue
        if entry["status"] == "uncertain":
            assert_subsequent_absent(idx + 1, f"checks.{key} is uncertain")
            effective_signature.append((key, "uncertain"))
            return {
                "outcome": "uncertain",
                "stop_at": key,
                "effective_signature": effective_signature,
                "non_blocking_residuals": non_blocking_residuals,
                "normalized_checks": normalized,
            }
        # status == "issue"
        if is_blocking_severity(entry["severity"], blocking_threshold):
            assert_subsequent_absent(
                idx + 1, f"checks.{key} found a blocking {entry['severity']} issue"
            )
            effective_signature.append((key, "blocking_issue"))
            return {
                "outcome": "blocking_issue",
                "stop_at": key,
                "effective_signature": effective_signature,
                "non_blocking_residuals": non_blocking_residuals,
                "normalized_checks": normalized,
            }
        non_blocking_residuals.append(
            {
                "check": key,
                "severity": entry["severity"],
                "detail": entry["detail"],
            }
        )
        effective_signature.append((key, "pass_threshold"))

    return {
        "outcome": "pass",
        "stop_at": None,
        "effective_signature": effective_signature,
        "non_blocking_residuals": non_blocking_residuals,
        "normalized_checks": normalized,
    }


def advance_fix_review(
    curr_judgment: dict[str, Any],
    blocking_threshold: str,
) -> dict[str, Any]:
    """Advance an item from fixed_pending_review after fix-review."""
    existence, severity = validate_existence_and_severity(
        curr_judgment.get("existence"),
        curr_judgment.get("severity"),
    )
    blocking = is_blocking_severity(severity, blocking_threshold) if existence == "exists" else False
    evaluation = evaluate_fix_review_checks(curr_judgment.get("checks"), blocking_threshold)
    next_state = "resolved" if evaluation["outcome"] == "pass" else "fixed_pending_meta_review"
    return {
        "next_state": next_state,
        "existence": existence,
        "severity": severity,
        "blocking": blocking,
        "checks": evaluation["normalized_checks"],
        "outcome": evaluation["outcome"],
        "stop_at": evaluation["stop_at"],
        "non_blocking_residuals": evaluation["non_blocking_residuals"],
    }


def advance_fix_meta_review(
    prev_checks: dict[str, Any],
    curr_judgment: dict[str, Any],
    blocking_threshold: str,
) -> dict[str, Any]:
    """Advance an item from fixed_pending_meta_review after fix-meta-review."""
    existence, severity = validate_existence_and_severity(
        curr_judgment.get("existence"),
        curr_judgment.get("severity"),
    )
    blocking = is_blocking_severity(severity, blocking_threshold) if existence == "exists" else False
    prev_eval = evaluate_fix_review_checks(prev_checks, blocking_threshold)
    curr_eval = evaluate_fix_review_checks(curr_judgment.get("checks"), blocking_threshold)

    agreed = prev_eval["effective_signature"] == curr_eval["effective_signature"]
    if not agreed:
        next_state = "fixed_pending_meta_review"
    elif curr_eval["outcome"] == "pass":
        next_state = "resolved"
    elif curr_eval["outcome"] == "uncertain":
        next_state = "consensus_uncertain"
    else:
        # Agreed on not_applied, wrong_direction, or blocking_issue -> send back to fix.
        next_state = "consensus_confirmed"

    return {
        "next_state": next_state,
        "existence": existence,
        "severity": severity,
        "blocking": blocking,
        "checks": curr_eval["normalized_checks"],
        "outcome": curr_eval["outcome"],
        "stop_at": curr_eval["stop_at"],
        "agreed": agreed,
        "non_blocking_residuals": curr_eval["non_blocking_residuals"],
    }
