"""Runtime node dispatch: task preparation, context slicing, prompt rendering, and no-op handling."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import config
import records
import render
import states


def _current_git_head(repo_root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return proc.stdout.strip()
    return None


def prepare_node_temp_dir(
    task_id: int,
    repo_root: Path,
    override_dir: Path | None = None,
) -> Path:
    """Create or validate a temporary node directory strictly outside the repository tree."""
    repo_resolved = repo_root.resolve()
    if override_dir is not None:
        target = override_dir.expanduser().resolve()
        if target == repo_resolved or target.is_relative_to(repo_resolved):
            raise config.AutoReviewError(
                f"Node temporary directory must not reside inside the repository working tree: {target}",
                code="temp_dir_inside_repo",
                details={"temp_dir": str(target), "repo_root": str(repo_resolved)},
            )
        target.mkdir(parents=True, exist_ok=True)
        return target

    sys_tmp = Path(tempfile.gettempdir()).resolve()
    if sys_tmp == repo_resolved or sys_tmp.is_relative_to(repo_resolved):
        raise config.AutoReviewError(
            f"System temp directory resolves inside repository root ({sys_tmp}); pass --temp-dir outside the repository.",
            code="temp_dir_inside_repo",
        )
    created = Path(tempfile.mkdtemp(prefix=f"auto-review-t{task_id}-", dir=str(sys_tmp))).resolve()
    if created == repo_resolved or created.is_relative_to(repo_resolved):
        raise config.AutoReviewError(
            f"Created temporary directory resides inside repository root: {created}",
            code="temp_dir_inside_repo",
        )
    return created


# Re-export pure prompt-formatting helpers from render so dispatch and direct single-unit rendering share one source.
format_target_scope = render.format_target_scope
format_dimensions_standards = render.format_dimensions_standards
format_initial_severity_guidance = render.format_initial_severity_guidance
format_filtered_basis = render.format_filtered_basis
build_result_skeleton = render.build_result_skeleton


def _find_latest_rework_reason(history: list[dict[str, Any]]) -> str | None:
    """Find the most recent rejection/rework rationale prior to the latest entry, if any."""
    for entry in reversed(history[:-1]):
        op = entry["meta"].get("op")
        secs = entry["sections"]
        if op == "fix-review" and entry["meta"].get("state") != "resolved":
            parts = []
            if secs.get("fix_review"):
                parts.append(secs["fix_review"])
            if secs.get("rejection_reason"):
                parts.append(secs["rejection_reason"])
            if parts:
                return "\n\n".join(parts)
        if op == "fix-meta-review" and entry["meta"].get("state") == "consensus_confirmed":
            if secs.get("assessment"):
                return secs["assessment"]
    return None


def _find_latest_skip_reason(history: list[dict[str, Any]]) -> str | None:
    for entry in reversed(history):
        if entry["meta"].get("op") == "fix" and entry["meta"].get("intentionally_skipped"):
            return entry["sections"].get("skip_reason")
    return None


def _find_issue_context_before_skip(history: list[dict[str, Any]]) -> str | None:
    """Locate the issue/rework statement that led to the fix attempt before skip verification."""
    # Find the most recent intentionally_skipped fix, then take the entry immediately preceding it.
    for idx in range(len(history) - 1, 0, -1):
        if history[idx]["meta"].get("op") == "fix" and history[idx]["meta"].get("intentionally_skipped"):
            prev = history[idx - 1]
            secs = prev["sections"]
            parts: list[str] = []
            if secs.get("problem_confirmation"):
                parts.append(secs["problem_confirmation"])
            if secs.get("assessment"):
                parts.append(secs["assessment"])
            elif secs.get("body"):
                parts.append(secs["body"])
            if secs.get("rejection_reason"):
                parts.append(secs["rejection_reason"])
            if parts:
                return "\n\n".join(parts)
    return None


def _format_prior_judgment_line(meta: dict[str, Any], messages: dict[str, Any]) -> str | None:
    ex = meta.get("existence")
    sev = meta.get("severity")
    if not ex or not sev:
        return None
    ex_label = messages["record"]["existence_labels"].get(ex, ex)
    return messages["dispatch"]["prior_judgment_line"].format(
        existence=ex,
        existence_label=ex_label,
        severity=sev,
    )


def extract_prior_content_for_operation(
    issue_id: str,
    operation: str,
    history: list[dict[str, Any]],
    *,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Slice strictly allowed prior sections according to the explicit dispatch mapping table."""
    messages = config.load_messages(skill_dir)
    sh = messages["record"]["section_headings"]
    latest = history[-1]
    lmeta = latest["meta"]
    lsecs = latest["sections"]
    lop = lmeta.get("op")
    lstate = lmeta.get("state")

    parts: list[str] = [f"### {issue_id}"]
    if operation in ("meta-review", "fix-meta-review"):
        prior_line = _format_prior_judgment_line(lmeta, messages)
        if prior_line:
            parts.append(prior_line)
    skip_verification = lstate == "pending_skip_verification"

    if operation == "meta-review":
        if not skip_verification:
            if lop in ("initial", "synthesis"):
                parts.append(f"#### {sh['body']}\n{lsecs['body']}")
            elif lop == "meta-review":
                parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
            else:
                raise config.AutoReviewError(
                    f"Unexpected source op {lop!r} for standard meta-review of {issue_id}."
                )
        else:
            if lop == "fix":
                parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")
                parts.append(f"#### {sh['skip_reason']}\n{lsecs['skip_reason']}")
                rework = _find_latest_rework_reason(history)
                if rework:
                    parts.append(f"#### {sh['rejection_reason']}\n{rework}")
            elif lop == "meta-review":
                parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
                skip_r = _find_latest_skip_reason(history)
                if skip_r:
                    parts.append(f"#### {sh['skip_reason']}\n{skip_r}")
                rework = _find_latest_rework_reason(history)
                if rework:
                    parts.append(f"#### {sh['rejection_reason']}\n{rework}")
            else:
                raise config.AutoReviewError(
                    f"Unexpected source op {lop!r} for skip verification of {issue_id}."
                )

    elif operation == "fix":
        if lop in ("initial", "synthesis"):
            parts.append(f"#### {sh['body']}\n{lsecs['body']}")
        elif lop == "meta-review" and not lmeta.get("skip_verification"):
            parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
        elif lop == "meta-review" and lmeta.get("skip_verification"):
            prior_ctx = _find_issue_context_before_skip(history)
            if prior_ctx:
                parts.append(f"#### {sh['problem_confirmation']}\n{prior_ctx}")
            parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
        elif lop == "fix-review":
            parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")
            parts.append(f"#### {sh['fix_review']}\n{lsecs['fix_review']}")
            if lsecs.get("rejection_reason"):
                parts.append(f"#### {sh['rejection_reason']}\n{lsecs['rejection_reason']}")
        elif lop == "fix-meta-review":
            parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")
            parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
        else:
            raise config.AutoReviewError(f"Unexpected source op {lop!r} for fix of {issue_id}.")

    elif operation == "fix-review":
        if lop != "fix" or not lmeta.get("applied"):
            raise config.AutoReviewError(
                f"fix-review only handles actual code fixes; {issue_id} latest entry is op={lop!r}, applied={lmeta.get('applied')!r}."
            )
        # Explicitly exclude fix_summary so the reviewer inspects actual code against baselines.
        parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")

    elif operation == "fix-meta-review":
        if lop == "fix-review":
            parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")
            parts.append(f"#### {sh['fix_review']}\n{lsecs['fix_review']}")
            if lsecs.get("rejection_reason"):
                parts.append(f"#### {sh['rejection_reason']}\n{lsecs['rejection_reason']}")
        elif lop == "fix-meta-review":
            parts.append(f"#### {sh['problem_confirmation']}\n{lsecs['problem_confirmation']}")
            parts.append(f"#### {sh['assessment']}\n{lsecs['assessment']}")
        else:
            raise config.AutoReviewError(
                f"Unexpected source op {lop!r} for fix-meta-review of {issue_id}."
            )
    else:
        raise config.AutoReviewError(f"Unsupported dispatch operation {operation!r}.")

    return {
        "content": "\n\n".join(parts),
        "skip_verification": skip_verification,
        "prev_judgment": {
            "existence": lmeta.get("existence"),
            "severity": lmeta.get("severity"),
        },
        "prev_checks": lmeta.get("checks"),
    }


def extract_fix_baselines(
    history: list[dict[str, Any]],
    *,
    execution_mode: str,
    base_ref: str | None,
    current_head: str | None,
    messages: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract first and latest actual code-fix start commits for verification."""
    dm = (messages or config.load_messages())["dispatch"]
    commits = [
        entry["meta"]["fix_start_commit"]
        for entry in history
        if entry["meta"].get("op") == "fix"
        and entry["meta"].get("applied") is True
        and entry["meta"].get("fix_start_commit")
    ]
    if execution_mode == "isolated-branches":
        first_commit = commits[0] if commits else None
        latest_commit = commits[-1] if commits else None
        lines: list[str] = []
        if first_commit:
            lines.append(dm["baseline_isolated_first"].format(commit=first_commit))
        if latest_commit and latest_commit != first_commit:
            lines.append(dm["baseline_isolated_latest"].format(commit=latest_commit))
        if current_head:
            lines.append(dm["baseline_current_head"].format(commit=current_head))
        if not first_commit:
            lines.append(dm["baseline_isolated_missing"])
        return {
            "first_fix_start_commit": first_commit,
            "latest_fix_start_commit": latest_commit,
            "text": "\n".join(lines),
        }

    lines = []
    if base_ref:
        lines.append(dm["baseline_shared_ref"].format(base_ref=base_ref))
    if current_head:
        lines.append(dm["baseline_current_head"].format(commit=current_head))
    lines.append(dm["baseline_shared_guidance"])
    return {
        "first_fix_start_commit": None,
        "latest_fix_start_commit": None,
        "text": "\n".join(lines),
    }


def _validate_node_context(ctx: Any) -> dict[str, Any]:
    if not isinstance(ctx, dict):
        raise config.AutoReviewError("Node dispatch context must be a JSON object.", code="invalid_context")
    if ctx.get("protocol_version") != config.PROTOCOL_VERSION:
        raise config.AutoReviewError(
            f"Unsupported protocol_version {ctx.get('protocol_version')!r}; expected {config.PROTOCOL_VERSION}.",
            code="unsupported_protocol_version",
        )
    for req in (
        "task_id",
        "role",
        "round",
        "chain",
        "record_path",
        "blocking",
        "timing",
        "verification",
        "target_map",
        "dim_standards",
    ):
        if req not in ctx:
            raise config.AutoReviewError(
                f"Node dispatch context missing required field '{req}'.",
                code="invalid_context",
            )
    if ctx["role"] not in ("initial", "synthesis", "remediation"):
        raise config.AutoReviewError(
            f"Invalid role {ctx['role']!r} in dispatch context.", code="invalid_context"
        )
    return ctx


def run_dispatch(
    ctx: dict[str, Any],
    *,
    repo_root: Path,
    write_noop: bool = False,
    temp_dir_override: Path | None = None,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Execute runtime dispatch for initial, synthesis, or remediation nodes."""
    ctx = _validate_node_context(ctx)
    role = ctx["role"]
    blocking = ctx["blocking"]
    timing = ctx["timing"]
    record_rel = ctx["record_path"]
    record_abs = (repo_root / record_rel).resolve()
    target_map = ctx["target_map"]
    dim_standards = ctx["dim_standards"]
    messages = config.load_messages(skill_dir)
    scopes = states.compute_severity_scopes(blocking)
    blocking_summary = render.format_blocking_summary(
        {"blocking": blocking, "remediation": {"timing": timing}}, scopes, messages
    )
    current_head = _current_git_head(repo_root)

    if role == "initial":
        is_shard = not bool(ctx.get("is_master_record", True))
        if record_abs.is_file():
            existing_txt = record_abs.read_text(encoding="utf-8")
            if existing_txt.strip():
                parsed_ex = records.parse_and_validate_record(
                    existing_txt,
                    blocking_threshold=blocking,
                    timing=timing,
                    record_path=record_rel,
                    is_shard=is_shard,
                    skill_dir=skill_dir,
                )
                if is_shard or parsed_ex["last_complete_pass"] >= 0:
                    return {
                        "ok": True,
                        "role": "initial",
                        "already_completed": True,
                        "record_path": record_rel,
                        "tasks": [],
                    }

        units = ctx.get("units") or []
        if not units:
            raise config.AutoReviewError("Initial review context contains no units.", code="invalid_context")

        temp_dir = prepare_node_temp_dir(ctx["task_id"], repo_root, temp_dir_override)
        prompts_dir = temp_dir / "prompts"
        results_dir = temp_dir / "results"
        prompts_dir.mkdir(parents=True, exist_ok=True)
        results_dir.mkdir(parents=True, exist_ok=True)

        single_unit = len(units) == 1
        consolidated_path = results_dir / "consolidated.json"
        dispatched_tasks: list[dict[str, Any]] = []
        all_tids: list[str] = []
        all_dids: list[str] = []
        for u in units:
            uid = u["unit_id"]
            tid = u["target_id"]
            dids = u["dimension_ids"]
            if tid not in all_tids:
                all_tids.append(tid)
            for d in dids:
                if d not in all_dids:
                    all_dids.append(d)

            p_file = prompts_dir / f"{uid}.md"
            r_file = consolidated_path if single_unit else (results_dir / f"{uid}.md")
            skel = build_result_skeleton(
                "unit-review",
                unit_id=uid,
                target_ids=[tid],
                dim_ids=dids,
                skill_dir=skill_dir,
            )
            prompt_text = render.render_role_template(
                "op:review",
                {
                    "unit_id": uid,
                    "round": str(ctx["round"]),
                    "target_scope": format_target_scope(ctx.get("scope"), [tid], target_map, messages),
                    "dimensions_block": format_dimensions_standards(
                        dids, dim_standards, messages, include_guidance=True
                    ),
                    "basis_block": format_filtered_basis({tid: dids}, target_map, messages),
                    "blocking_summary": blocking_summary,
                    "severity_guidance": format_initial_severity_guidance(
                        dids, dim_standards, messages, skill_dir=skill_dir
                    ),
                    "verification_boundary": ctx["verification"],
                    "result_path": str(r_file),
                    "result_skeleton": skel,
                },
                skill_dir=skill_dir,
            )
            p_file.write_text(prompt_text + "\n", encoding="utf-8")
            dispatched_tasks.append(
                {
                    "unit_id": uid,
                    "target_id": tid,
                    "dimension_ids": dids,
                    "run_index": u["run_index"],
                    "is_code_edit": False,
                    "prompt_path": str(p_file),
                    "result_path": str(r_file),
                    "dispatch_instruction": messages["dispatch"]["readonly_instruction"].format(
                        prompt_path=str(p_file), result_path=str(r_file)
                    ),
                }
            )

        consolidated_skeleton = build_result_skeleton(
            "consolidated",
            target_ids=all_tids,
            dim_ids=all_dids,
            skill_dir=skill_dir,
        )
        manifest = {
            "protocol_version": config.PROTOCOL_VERSION,
            "task_id": ctx["task_id"],
            "role": "initial",
            "round": ctx["round"],
            "chain": ctx["chain"],
            "group_id": ctx.get("group_id"),
            "is_master_record": ctx.get("is_master_record", True),
            "record_path": record_rel,
            "blocking": blocking,
            "timing": timing,
            "target_map": target_map,
            "dim_standards": dim_standards,
            "temp_dir": str(temp_dir),
            "tasks": dispatched_tasks,
            "consolidated_result_path": str(consolidated_path),
            "consolidated_skeleton": consolidated_skeleton,
        }
        manifest_path = temp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        return {
            "ok": True,
            "role": "initial",
            "already_completed": False,
            "mode": "inline" if len(dispatched_tasks) == 1 else "subagents",
            "record_path": record_rel,
            "manifest_path": str(manifest_path),
            "consolidated_result_path": str(consolidated_path),
            "consolidated_skeleton": consolidated_skeleton,
            "tasks": dispatched_tasks,
        }

    if role == "synthesis":
        if record_abs.is_file() and record_abs.read_text(encoding="utf-8").strip():
            parsed_ex = records.parse_and_validate_record(
                record_abs.read_text(encoding="utf-8"),
                blocking_threshold=blocking,
                timing=timing,
                record_path=record_rel,
                is_shard=False,
                skill_dir=skill_dir,
            )
            if parsed_ex["last_complete_pass"] >= 0:
                return {
                    "ok": True,
                    "role": "synthesis",
                    "already_completed": True,
                    "record_path": record_rel,
                }

        input_records = ctx.get("input_records") or []
        if not input_records:
            raise config.AutoReviewError("Synthesis context missing input_records.", code="invalid_context")

        shard_summaries: list[dict[str, Any]] = []
        for srel in input_records:
            sabs = (repo_root / srel).resolve()
            if not sabs.is_file():
                raise config.AutoReviewError(
                    f"Required upstream shard record is missing: {srel}",
                    code="missing_shard_record",
                    details={"file": srel},
                )
            parsed_shard = records.parse_and_validate_record(
                sabs.read_text(encoding="utf-8"),
                blocking_threshold=blocking,
                timing=timing,
                record_path=srel,
                is_shard=True,
                skill_dir=skill_dir,
            )
            shard_summaries.append(
                {
                    "record_path": srel,
                    "finding_count": len(parsed_shard["items"]),
                    "group_id": parsed_shard["groups"][0]["meta"].get("group_id"),
                }
            )

        temp_dir = prepare_node_temp_dir(ctx["task_id"], repo_root, temp_dir_override)
        consolidated_path = temp_dir / "consolidated.json"
        consolidated_skeleton = build_result_skeleton(
            "consolidated",
            target_ids=list(target_map.keys()),
            dim_ids=list(dim_standards.keys()),
            skill_dir=skill_dir,
        )
        manifest = {
            "protocol_version": config.PROTOCOL_VERSION,
            "task_id": ctx["task_id"],
            "role": "synthesis",
            "round": ctx["round"],
            "chain": ctx["chain"],
            "record_path": record_rel,
            "input_records": input_records,
            "blocking": blocking,
            "timing": timing,
            "target_map": target_map,
            "dim_standards": dim_standards,
            "temp_dir": str(temp_dir),
            "consolidated_result_path": str(consolidated_path),
            "consolidated_skeleton": consolidated_skeleton,
        }
        manifest_path = temp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        return {
            "ok": True,
            "role": "synthesis",
            "already_completed": False,
            "record_path": record_rel,
            "shards": shard_summaries,
            "manifest_path": str(manifest_path),
            "consolidated_result_path": str(consolidated_path),
            "consolidated_skeleton": consolidated_skeleton,
        }

    # Remediation node.
    pass_num = ctx.get("pass")
    if not isinstance(pass_num, int) or pass_num < 1:
        raise config.AutoReviewError("Remediation context requires positive integer 'pass'.", code="invalid_context")

    if not record_abs.is_file():
        raise config.AutoReviewError(
            f"Master record not found before remediation pass {pass_num}: {record_rel}",
            code="missing_master_record",
            details={"file": record_rel},
        )
    record_text = record_abs.read_text(encoding="utf-8")
    parsed_rec = records.parse_and_validate_record(
        record_text,
        blocking_threshold=blocking,
        timing=timing,
        record_path=record_rel,
        is_shard=False,
        skill_dir=skill_dir,
    )

    if parsed_rec["last_complete_pass"] >= pass_num:
        return {
            "ok": True,
            "role": "remediation",
            "pass": pass_num,
            "noop": True,
            "already_completed": True,
            "written": False,
            "record_path": record_rel,
            "tasks": [],
        }

    if parsed_rec["last_complete_pass"] != pass_num - 1:
        raise config.AutoReviewError(
            f"Record {record_rel} is at pass {parsed_rec['last_complete_pass']}, cannot dispatch pass {pass_num}.",
            code="pass_sequence_error",
            details={
                "file": record_rel,
                "last_complete_pass": parsed_rec["last_complete_pass"],
                "requested_pass": pass_num,
            },
        )

    active_items: list[tuple[str, str, dict[str, Any]]] = []
    for iid, latest in parsed_rec["latest_items"].items():
        st = latest["meta"]["state"]
        op = states.next_operation_for_state(st, timing)
        if op is not None:
            active_items.append((iid, op, latest))

    if not active_items:
        if not parsed_rec["initial_items"]:
            reason = "no_findings"
        elif timing == "immediate":
            reason = "no_blocking"
        else:
            reason = "all_terminal"

        if write_noop:
            write_res = records.append_group_safely(
                repo_root=repo_root,
                record_rel_path=record_rel,
                group_meta={
                    "version": config.PROTOCOL_VERSION,
                    "kind": "noop",
                    "round": ctx["round"],
                    "chain": ctx["chain"],
                    "pass": pass_num,
                    "timing": timing,
                    "reason": reason,
                },
                items=[],
                dim_standards=dim_standards,
                blocking_threshold=blocking,
                timing=timing,
                is_shard=False,
                baseline_text=record_text,
                baseline_commit=current_head if ctx.get("execution_mode") == "isolated-branches" else None,
                skill_dir=skill_dir,
            )
            return {
                "ok": True,
                "role": "remediation",
                "pass": pass_num,
                "noop": True,
                "written": not write_res["idempotent"],
                "idempotent": write_res["idempotent"],
                "reason": reason,
                "record_path": record_rel,
                "tasks": [],
            }
        return {
            "ok": True,
            "role": "remediation",
            "pass": pass_num,
            "noop": True,
            "written": False,
            "reason": reason,
            "record_path": record_rel,
            "tasks": [],
        }

    # Build per-item isolated operation prompts and manifest.
    temp_dir = prepare_node_temp_dir(ctx["task_id"], repo_root, temp_dir_override)
    prompts_dir = temp_dir / "prompts"
    results_dir = temp_dir / "results"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    dispatched: list[dict[str, Any]] = []
    execution_mode = ctx.get("execution_mode", "isolated-branches")
    base_ref = ctx.get("base_ref")

    for iid, op, latest in active_items:
        history = parsed_rec["items_history"][iid]
        item_targets: dict[str, list[str]] = latest["meta"].get("targets") or {
            next(iter(target_map.keys())): list(dim_standards.keys())
        }
        target_ids = list(item_targets.keys())
        dim_ids: list[str] = []
        for dl in item_targets.values():
            for d in dl:
                if d not in dim_ids:
                    dim_ids.append(d)

        sliced = extract_prior_content_for_operation(iid, op, history, skill_dir=skill_dir)
        p_file = prompts_dir / f"{iid}-{op}.md"
        r_file = results_dir / f"{iid}.md"
        skel = build_result_skeleton(
            op,
            issue_id=iid,
            skip_verification=sliced["skip_verification"],
            skill_dir=skill_dir,
        )

        common_vars = {
            "issue_id": iid,
            "target_scope": format_target_scope(ctx.get("scope"), target_ids, target_map, messages),
            "dimensions_block": format_dimensions_standards(
                dim_ids, dim_standards, messages, reference_guidance=True
            ),
            "basis_block": format_filtered_basis(item_targets, target_map, messages),
            "blocking_summary": blocking_summary,
            "severity_n_rule": messages["dispatch"]["severity_n_rule"],
            "verification_boundary": ctx["verification"],
            "result_path": str(r_file),
            "result_skeleton": skel,
        }

        if op == "meta-review":
            mode_note = (
                messages["dispatch"]["meta_mode_skip"]
                if sliced["skip_verification"]
                else messages["dispatch"]["meta_mode_standard"]
            )
            prompt_text = render.render_role_template(
                "op:meta-review",
                {
                    **common_vars,
                    "meta_mode_note": mode_note,
                    "previous_content": sliced["content"],
                },
                skill_dir=skill_dir,
            )
        elif op == "fix":
            editable_note = messages["dispatch"]["editable_boundary"]
            prompt_text = render.render_role_template(
                "op:fix",
                {
                    **common_vars,
                    "editable_boundary": editable_note,
                    "issue_content": sliced["content"],
                },
                skill_dir=skill_dir,
            )
        elif op == "fix-review":
            baselines = extract_fix_baselines(
                history,
                execution_mode=execution_mode,
                base_ref=base_ref,
                current_head=current_head,
                messages=messages,
            )
            prompt_text = render.render_role_template(
                "op:fix-review",
                {
                    **common_vars,
                    "issue_content": sliced["content"],
                    "baseline_context": baselines["text"],
                },
                skill_dir=skill_dir,
            )
        elif op == "fix-meta-review":
            baselines = extract_fix_baselines(
                history,
                execution_mode=execution_mode,
                base_ref=base_ref,
                current_head=current_head,
                messages=messages,
            )
            prompt_text = render.render_role_template(
                "op:fix-meta-review",
                {
                    **common_vars,
                    "previous_content": sliced["content"],
                    "baseline_context": baselines["text"],
                },
                skill_dir=skill_dir,
            )
        else:
            raise config.AutoReviewError(f"Unsupported remediation op {op!r}.")

        p_file.write_text(prompt_text + "\n", encoding="utf-8")
        is_edit = op == "fix"
        task_entry: dict[str, Any] = {
            "issue_id": iid,
            "current_state": latest["meta"]["state"],
            "operation": op,
            "is_code_edit": is_edit,
            "skip_verification": sliced["skip_verification"],
            "targets": item_targets,
            "prev_judgment": sliced["prev_judgment"],
            "prev_checks": sliced["prev_checks"],
            "prompt_path": str(p_file),
            "result_path": str(r_file),
        }
        if is_edit:
            task_entry["serial_instruction"] = messages["dispatch"]["serial_instruction"].format(
                prompt_path=str(p_file), result_path=str(r_file)
            )
            task_entry["parallel_instruction"] = messages["dispatch"]["parallel_instruction"].format(
                prompt_path=str(p_file), result_path=str(r_file)
            )
        else:
            task_entry["dispatch_instruction"] = messages["dispatch"]["readonly_instruction"].format(
                prompt_path=str(p_file), result_path=str(r_file)
            )
        dispatched.append(task_entry)

    manifest = {
        "protocol_version": config.PROTOCOL_VERSION,
        "task_id": ctx["task_id"],
        "role": "remediation",
        "round": ctx["round"],
        "chain": ctx["chain"],
        "pass": pass_num,
        "record_path": record_rel,
        "blocking": blocking,
        "timing": timing,
        "execution_mode": execution_mode,
        "baseline_text": record_text,
        "baseline_commit": current_head if execution_mode == "isolated-branches" else None,
        "target_map": target_map,
        "dim_standards": dim_standards,
        "temp_dir": str(temp_dir),
        "tasks": dispatched,
    }
    manifest_path = temp_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    readonly_count = sum(1 for t in dispatched if not t["is_code_edit"])
    fix_count = sum(1 for t in dispatched if t["is_code_edit"])
    return {
        "ok": True,
        "role": "remediation",
        "pass": pass_num,
        "noop": False,
        "record_path": record_rel,
        "manifest_path": str(manifest_path),
        "readonly_count": readonly_count,
        "fix_count": fix_count,
        "phase_order": (
            ["readonly", "fix"]
            if (readonly_count and fix_count)
            else (["fix"] if fix_count else ["readonly"])
        ),
        "tasks": dispatched,
    }
