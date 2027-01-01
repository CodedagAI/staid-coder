"""Strict template rendering, role-fragment validation, YAML serialization, and snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import tempfile
from pathlib import Path
from typing import Any

import config

TEMPLATE_VAR_PATTERN = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
SNAPSHOT_BEGIN = "# @auto-review-config-begin"
SNAPSHOT_END = "# @auto-review-config-end"
CONTEXT_BUNDLE_FORMAT = "workflow_context_bundle"

# Authoritative declaration of node/operation roles, required shared fragments, and template variables.
ROLE_SPECS: dict[str, dict[str, Any]] = {
    "node:initial-review-single": {
        "template": "prompts/nodes/initial-review-single.md",
        "shared": ["review-method", "verification"],
        "required_vars": {
            "task_id",
            "round",
            "chain_label",
            "record_path",
            "record_role",
            "target_scope",
            "dimensions_block",
            "basis_block",
            "blocking_summary",
            "severity_guidance",
            "verification_boundary",
            "shared_review_method",
            "shared_verification",
            "result_skeleton",
            "record_command",
        },
    },
    "node:initial-review-multi": {
        "template": "prompts/nodes/initial-review-multi.md",
        "shared": [],
        "required_vars": {
            "task_id",
            "round",
            "chain_label",
            "record_path",
            "record_role",
            "unit_count",
            "units_overview",
            "subagent_concurrency_note",
            "blocking_summary",
            "dispatch_command",
            "record_command",
        },
    },
    "node:synthesis": {
        "template": "prompts/nodes/synthesis.md",
        "shared": ["severity"],
        "required_vars": {
            "task_id",
            "round",
            "chain_label",
            "input_records",
            "master_record",
            "blocking_summary",
            "shared_severity",
            "dispatch_command",
            "record_command",
        },
    },
    "node:remediation-consensus": {
        "template": "prompts/nodes/remediation-consensus.md",
        "shared": [],
        "required_vars": {
            "task_id",
            "round",
            "chain_label",
            "pass_label",
            "record_path",
            "subagent_concurrency",
            "dispatch_command",
            "record_command",
        },
    },
    "node:remediation-immediate": {
        "template": "prompts/nodes/remediation-immediate.md",
        "shared": [],
        "required_vars": {
            "task_id",
            "round",
            "chain_label",
            "record_path",
            "subagent_concurrency",
            "dispatch_command",
            "record_command",
        },
    },
    "op:review": {
        "template": "prompts/operations/review.md",
        "shared": ["review-method", "verification"],
        "required_vars": {
            "unit_id",
            "round",
            "target_scope",
            "dimensions_block",
            "basis_block",
            "blocking_summary",
            "severity_guidance",
            "verification_boundary",
            "shared_review_method",
            "shared_verification",
            "result_path",
            "result_skeleton",
        },
    },
    "op:meta-review": {
        "template": "prompts/operations/meta-review.md",
        "shared": ["severity", "verification", "consensus"],
        "required_vars": {
            "issue_id",
            "meta_mode_note",
            "target_scope",
            "dimensions_block",
            "basis_block",
            "previous_content",
            "blocking_summary",
            "severity_n_rule",
            "verification_boundary",
            "shared_severity",
            "shared_verification",
            "shared_consensus",
            "result_path",
            "result_skeleton",
        },
    },
    "op:fix": {
        "template": "prompts/operations/fix.md",
        "shared": ["severity", "verification"],
        "required_vars": {
            "issue_id",
            "target_scope",
            "editable_boundary",
            "dimensions_block",
            "basis_block",
            "issue_content",
            "blocking_summary",
            "severity_n_rule",
            "verification_boundary",
            "shared_severity",
            "shared_verification",
            "result_path",
            "result_skeleton",
        },
    },
    "op:fix-review": {
        "template": "prompts/operations/fix-review.md",
        "shared": ["severity", "verification", "consensus", "fix-checks", "fix-baseline"],
        "required_vars": {
            "issue_id",
            "target_scope",
            "dimensions_block",
            "basis_block",
            "issue_content",
            "baseline_context",
            "blocking_summary",
            "severity_n_rule",
            "verification_boundary",
            "shared_severity",
            "shared_verification",
            "shared_consensus",
            "shared_fix_checks",
            "shared_fix_baseline",
            "result_path",
            "result_skeleton",
        },
    },
    "op:fix-meta-review": {
        "template": "prompts/operations/fix-meta-review.md",
        "shared": ["severity", "verification", "consensus", "fix-checks", "fix-baseline"],
        "required_vars": {
            "issue_id",
            "target_scope",
            "dimensions_block",
            "basis_block",
            "previous_content",
            "baseline_context",
            "blocking_summary",
            "severity_n_rule",
            "verification_boundary",
            "shared_severity",
            "shared_verification",
            "shared_consensus",
            "shared_fix_checks",
            "shared_fix_baseline",
            "result_path",
            "result_skeleton",
        },
    },
}


def _shared_var_name(fragment_name: str) -> str:
    return "shared_" + fragment_name.replace("-", "_")


def load_shared_fragments(skill_dir: Path, required: list[str]) -> dict[str, str]:
    loaded: dict[str, str] = {}
    for frag in required:
        fpath = skill_dir / "prompts" / "shared" / f"{frag}.md"
        if not fpath.is_file():
            raise config.AutoReviewError(
                f"Required shared prompt fragment not found: {fpath}",
                code="template_missing",
                details={"file": str(fpath), "fragment": frag},
            )
        text = fpath.read_text(encoding="utf-8").strip()
        if not text:
            raise config.AutoReviewError(
                f"Required shared prompt fragment is empty: {fpath}",
                code="template_empty",
                details={"file": str(fpath), "fragment": frag},
            )
        loaded[_shared_var_name(frag)] = text
    return loaded


def render_role_template(
    role_key: str,
    variables: dict[str, str],
    *,
    skill_dir: Path = config.SKILL_DIR,
) -> str:
    """Strictly substitute {{var}} placeholders in a single pass against template source only."""
    spec = ROLE_SPECS.get(role_key)
    if spec is None:
        raise config.AutoReviewError(
            f"Unknown prompt role {role_key!r}.", code="unknown_role"
        )
    template_path = skill_dir / spec["template"]
    if not template_path.is_file():
        raise config.AutoReviewError(
            f"Prompt template for role '{role_key}' not found: {template_path}",
            code="template_missing",
            details={"role": role_key, "file": str(template_path)},
        )
    source = template_path.read_text(encoding="utf-8")
    if not source.strip():
        raise config.AutoReviewError(
            f"Prompt template for role '{role_key}' is empty: {template_path}",
            code="template_empty",
            details={"role": role_key, "file": str(template_path)},
        )

    shared_vars = load_shared_fragments(skill_dir, spec["shared"])
    full_vars = {**shared_vars, **variables}

    used_vars = set(TEMPLATE_VAR_PATTERN.findall(source))
    undeclared = sorted(used_vars - spec["required_vars"])
    if undeclared:
        raise config.AutoReviewError(
            f"Template {template_path} for role '{role_key}' references undeclared variable(s): {undeclared}.",
            code="template_undeclared_var",
            details={"role": role_key, "file": str(template_path), "variables": undeclared},
        )
    missing_bindings = sorted(used_vars - set(full_vars.keys()))
    if missing_bindings:
        raise config.AutoReviewError(
            f"Role '{role_key}' ({template_path}) is missing variable binding(s): {missing_bindings}.",
            code="template_unbound_var",
            details={"role": role_key, "file": str(template_path), "variables": missing_bindings},
        )

    # Single-pass replacement guarantees user text and review records are never re-interpolated.
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        val = full_vars[key]
        if not isinstance(val, str):
            raise config.AutoReviewError(
                f"Template variable '{key}' for role '{role_key}' must be a string.",
                code="template_invalid_value",
            )
        return val

    return TEMPLATE_VAR_PATTERN.sub(_replace, source).strip()


def validate_skill_templates(skill_dir: Path) -> list[str]:
    """Validate every declared role template, shared fragment, and variable binding."""
    errors: list[str] = []
    for role_key, spec in ROLE_SPECS.items():
        template_path = skill_dir / spec["template"]
        if not template_path.is_file():
            errors.append(f"[{role_key}] Missing template file: {spec['template']}")
            continue
        source = template_path.read_text(encoding="utf-8")
        if not source.strip():
            errors.append(f"[{role_key}] Empty template file: {spec['template']}")
            continue

        for frag in spec["shared"]:
            fpath = skill_dir / "prompts" / "shared" / f"{frag}.md"
            if not fpath.is_file():
                errors.append(f"[{role_key}] Missing shared fragment: prompts/shared/{frag}.md")
            elif not fpath.read_text(encoding="utf-8").strip():
                errors.append(f"[{role_key}] Empty shared fragment: prompts/shared/{frag}.md")

        used_vars = set(TEMPLATE_VAR_PATTERN.findall(source))
        undeclared = sorted(used_vars - spec["required_vars"])
        missing_in_tpl = sorted(spec["required_vars"] - used_vars)
        if undeclared:
            errors.append(f"[{role_key}] Undeclared template var(s) in {spec['template']}: {undeclared}")
        if missing_in_tpl:
            errors.append(
                f"[{role_key}] Required var(s) never used in {spec['template']}: {missing_in_tpl}"
            )

        if not undeclared:
            dummy = {k: f"DUMMY_{k.upper()}" for k in spec["required_vars"] if not k.startswith("shared_")}
            try:
                rendered = render_role_template(role_key, dummy, skill_dir=skill_dir)
                leftovers = TEMPLATE_VAR_PATTERN.findall(rendered)
                if leftovers:
                    errors.append(f"[{role_key}] Unresolved template var(s) after render: {leftovers}")
            except Exception as exc:
                errors.append(f"[{role_key}] Render validation failed: {exc}")

    return errors


def _quote_shell_arg(value: str) -> str:
    """Quote a shell argument while keeping a leading '~/' expandable."""
    if value.startswith("~/"):
        return "~/" + shlex.quote(value[2:])
    return shlex.quote(value)


def build_heredoc_command(
    python_cmd: str,
    script_path: str,
    subcommand_args: list[str],
    context_obj: dict[str, Any],
    *,
    comment: str | None = None,
) -> str:
    """Build a single-quoted heredoc command carrying compact self-contained JSON context."""
    compact_json = json.dumps(context_obj, ensure_ascii=False, separators=(",", ":"))
    if "\n" in compact_json or "\r" in compact_json:
        raise config.AutoReviewError("Serialized JSON context unexpectedly contains newlines.")
    marker = "AUTO_REVIEW_CTX"
    idx = 1
    while marker in compact_json:
        marker = f"AUTO_REVIEW_CTX_{idx}"
        idx += 1
    args_str = " ".join(subcommand_args)
    prefix = f"{comment}\n" if comment else ""
    return (
        f"{prefix}"
        f"{_quote_shell_arg(python_cmd)} -B {_quote_shell_arg(script_path)} {args_str} --context-stdin <<'{marker}'\n"
        f"{compact_json}\n"
        f"{marker}"
    )


def build_context_file_command(
    python_cmd: str,
    script_path: str,
    subcommand_args: list[str],
    context_file: Path,
    task_id: int,
) -> str:
    """Build a concise dispatch command referencing an immutable workflow context bundle."""
    args_str = " ".join(subcommand_args)
    return (
        f"{_quote_shell_arg(python_cmd)} -B {_quote_shell_arg(script_path)} {args_str} "
        f"--context-file {_quote_shell_arg(str(context_file))} --task-id {task_id}"
    )


def build_single_record_command(
    python_cmd: str,
    script_path: str,
    *,
    context_file: Path | None,
    task_id: int,
    context_obj: dict[str, Any] | None,
    inline_comment: str | None = None,
) -> str:
    """Build the direct record commit command for a single-unit initial review node."""
    if context_file is not None:
        return (
            f"{_quote_shell_arg(python_cmd)} -B {_quote_shell_arg(script_path)} record "
            f"--context-file {_quote_shell_arg(str(context_file))} --task-id {task_id} "
            f"--input <result-path> --cleanup-input"
        )
    if context_obj is None:
        raise config.AutoReviewError(
            "Single-unit record command requires either context_file or context_obj.",
            code="invalid_context",
        )
    return build_heredoc_command(
        python_cmd,
        script_path,
        ["record", "--input", "<result-path>", "--cleanup-input"],
        context_obj,
        comment=inline_comment,
    )


def format_target_scope(
    global_scope: str | None,
    target_ids: list[str],
    target_map: dict[str, dict[str, Any]],
    messages: dict[str, Any],
) -> str:
    dm = messages["dispatch"]
    lines: list[str] = []
    if global_scope:
        lines.append(dm["scope_overall_line"].format(scope=global_scope))
    for tid in target_ids:
        t = target_map[tid]
        if t.get("implicit_id"):
            lines.append(dm["scope_target_implicit_line"].format(scope=t["scope"]))
        else:
            lines.append(dm["scope_target_explicit_line"].format(target_id=tid, scope=t["scope"]))
    return "\n".join(lines) if lines else dm["scope_default_line"]


def format_dimensions_standards(
    dim_ids: list[str],
    dim_standards: dict[str, dict[str, Any]],
    messages: dict[str, Any],
    *,
    include_guidance: bool = False,
    reference_guidance: bool = False,
) -> str:
    dm = messages["dispatch"]
    if not dim_ids:
        return f"- {dm['general_review_standard']}"
    lines: list[str] = []
    seen: set[str] = set()
    has_builtin = False
    has_custom = False
    for did in dim_ids:
        if did in seen or did not in dim_standards:
            continue
        seen.add(did)
        std = dim_standards[did]
        if std["kind"] == "builtin":
            has_builtin = True
            lines.append(
                dm["builtin_dimension_item"].format(
                    dim_id=did,
                    name=std["name"],
                    skill=std["skill"],
                    skill_path=std["skill_path"],
                )
            )
        else:
            has_custom = True
            criteria_text = std.get("criteria") or dm["custom_dimension_no_criteria"]
            lines.append(
                dm["custom_dimension_item"].format(
                    dim_id=did,
                    name=std["name"],
                    criteria=criteria_text,
                )
            )
    if not lines:
        return f"- {dm['general_review_standard']}"
    if include_guidance:
        guidance: list[str] = []
        if has_builtin:
            guidance.append(dm["builtin_dimension_guidance"])
        if has_custom:
            guidance.append(dm["custom_dimension_guidance"])
        if guidance:
            return "\n".join(lines) + "\n\n" + "\n".join(guidance)
    elif reference_guidance and has_builtin:
        return "\n".join(lines) + "\n\n" + dm["builtin_dimension_reference_guidance"]
    return "\n".join(lines)


def format_initial_severity_guidance(
    dim_ids: list[str],
    dim_standards: dict[str, dict[str, Any]],
    messages: dict[str, Any],
    *,
    skill_dir: Path = config.SKILL_DIR,
) -> str:
    """Return initial-review severity guidance tailored to built-in, custom, or general dimensions."""
    dm = messages["dispatch"]
    has_builtin = False
    has_custom = False
    seen: set[str] = set()
    for did in dim_ids:
        if did in seen or did not in dim_standards:
            continue
        seen.add(did)
        if dim_standards[did]["kind"] == "builtin":
            has_builtin = True
        else:
            has_custom = True

    if has_builtin and not has_custom:
        return dm["severity_builtin_only"]

    general_severity = load_shared_fragments(skill_dir, ["severity"])["shared_severity"]
    if has_builtin and has_custom:
        return f"{dm['severity_mixed_lead']}\n\n{general_severity}"
    return general_severity


def format_filtered_basis(
    targets_dims: dict[str, list[str]],
    target_map: dict[str, dict[str, Any]],
    messages: dict[str, Any],
) -> str:
    lines: list[str] = []
    seen: set[tuple[str, str | None]] = set()
    for tid, active_dims in targets_dims.items():
        t = target_map.get(tid)
        if not t:
            continue
        is_general_target = not (t.get("dimensions") or [])
        active_set = set(active_dims)
        for entry in t.get("basis") or []:
            for_dims = entry.get("for")
            if not is_general_target and for_dims is not None and not (active_set & set(for_dims)):
                continue
            key = (entry["path"], entry.get("note"))
            if key in seen:
                continue
            seen.add(key)
            suffix = f" ({entry['note']})" if entry.get("note") else ""
            lines.append(f"- `{entry['path']}`{suffix}")
    return "\n".join(lines) if lines else messages["dispatch"]["no_basis_declared"]


def build_result_skeleton(
    operation: str,
    *,
    issue_id: str | None = None,
    unit_id: str | None = None,
    target_ids: list[str] | None = None,
    dim_ids: list[str] | None = None,
    skip_verification: bool = False,
    skill_dir: Path = config.SKILL_DIR,
) -> str:
    """Generate a concise localized JSON + Markdown section skeleton tailored to each operation."""
    messages = config.load_messages(skill_dir)
    sh = messages["record"]["section_headings"]
    sk = messages["skeleton"]

    if operation == "single-initial":
        example = {
            "findings": [
                {
                    "existence": "exists",
                    "severity": "P1",
                    "location": "path/to/file:line",
                    "problem": sk["unit_problem"],
                    "evidence": sk["unit_evidence"],
                    "fix_proposal": sk["unit_fix_proposal"],
                    "dimension_fields": {},
                }
            ]
        }
        return (
            "```json\n"
            + json.dumps(example, ensure_ascii=False, indent=2)
            + "\n```"
        )

    if operation == "unit-review":
        tid = (target_ids or ["default"])[0]
        dlist = list(dim_ids) if dim_ids is not None else ["correctness"]
        example = {
            "unit": unit_id or "unit-1",
            "findings": [
                {
                    "existence": "exists",
                    "severity": "P1",
                    "targets": {tid: dlist},
                    "sources": [unit_id or "unit-1"],
                    "location": "path/to/file:line",
                    "problem": sk["unit_problem"],
                    "evidence": sk["unit_evidence"],
                    "fix_proposal": sk["unit_fix_proposal"],
                    "dimension_fields": {},
                }
            ],
        }
        return (
            "```json\n"
            + json.dumps(example, ensure_ascii=False, indent=2)
            + "\n```"
        )

    if operation == "consolidated":
        tid = (target_ids or ["default"])[0]
        dlist = list(dim_ids) if dim_ids is not None else ["correctness"]
        example = {
            "findings": [
                {
                    "existence": "exists",
                    "severity": "P1",
                    "targets": {tid: dlist},
                    "sources": ["unit-or-shard-id"],
                    "location": "path/to/file:line",
                    "problem": sk["consolidated_problem"],
                    "evidence": sk["consolidated_evidence"],
                    "fix_proposal": sk["consolidated_fix_proposal"],
                    "dimension_fields": {},
                }
            ]
        }
        return (
            "```json\n"
            + json.dumps(example, ensure_ascii=False, indent=2)
            + "\n```"
        )

    if operation == "meta-review":
        header: dict[str, Any] = {
            "issue": issue_id,
            "operation": "meta-review",
            "existence": "exists",
            "severity": "P1",
        }
        if not skip_verification:
            header["agreement"] = {"root_cause": True, "solution": True}
        return (
            "```json\n"
            + json.dumps(header, ensure_ascii=False, indent=2)
            + "\n```\n\n"
            f"<!-- section: review_of_previous -->\n"
            f"#### {sh['review_of_previous']}\n"
            f"{sk['meta_review_of_previous']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: assessment -->\n"
            f"#### {sh['assessment']}\n"
            f"{sk['meta_assessment']}\n"
            "<!-- end-section -->"
        )

    if operation == "fix":
        header = {
            "issue": issue_id,
            "operation": "fix",
            "existence": "exists",
            "severity": "P1",
            "applied": True,
            "intentionally_skipped": False,
        }
        return (
            "```json\n"
            + json.dumps(header, ensure_ascii=False, indent=2)
            + "\n```\n\n"
            f"<!-- section: problem_confirmation -->\n"
            f"#### {sh['problem_confirmation']}\n"
            f"{sk['fix_problem_confirmation']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: fix_summary -->\n"
            f"#### {sh['fix_summary']}\n"
            f"{sk['fix_summary']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: skip_reason -->\n"
            f"#### {sh['skip_reason']}\n"
            f"{sk['fix_skip_reason']}\n"
            "<!-- end-section -->"
        )

    if operation == "fix-review":
        header = {
            "issue": issue_id,
            "operation": "fix-review",
            "existence": "exists",
            "severity": "P1",
            "checks": {
                "applied": "yes",
                "direction": "correct",
                "accuracy": {"status": "no_issue"},
                "completeness": {"status": "no_issue"},
                "side_effects": {"status": "no_issue"},
            },
        }
        return (
            "```json\n"
            + json.dumps(header, ensure_ascii=False, indent=2)
            + "\n```\n\n"
            f"<!-- section: problem_confirmation -->\n"
            f"#### {sh['problem_confirmation']}\n"
            f"{sk['fix_review_problem_confirmation']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: fix_review -->\n"
            f"#### {sh['fix_review']}\n"
            f"{sk['fix_review_body']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: rejection_reason -->\n"
            f"#### {sh['rejection_reason']}\n"
            f"{sk['fix_review_rejection']}\n"
            "<!-- end-section -->"
        )

    if operation == "fix-meta-review":
        header = {
            "issue": issue_id,
            "operation": "fix-meta-review",
            "existence": "exists",
            "severity": "P1",
            "checks": {
                "applied": "yes",
                "direction": "correct",
                "accuracy": {"status": "no_issue"},
                "completeness": {"status": "no_issue"},
                "side_effects": {"status": "no_issue"},
            },
        }
        return (
            "```json\n"
            + json.dumps(header, ensure_ascii=False, indent=2)
            + "\n```\n\n"
            f"<!-- section: problem_confirmation -->\n"
            f"#### {sh['problem_confirmation']}\n"
            f"{sk['fix_meta_problem_confirmation']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: review_of_previous -->\n"
            f"#### {sh['review_of_previous']}\n"
            f"{sk['fix_meta_review_of_previous']}\n"
            "<!-- end-section -->\n\n"
            f"<!-- section: assessment -->\n"
            f"#### {sh['assessment']}\n"
            f"{sk['fix_meta_assessment']}\n"
            "<!-- end-section -->"
        )

    raise config.AutoReviewError(f"Unsupported skeleton operation {operation!r}.")


def build_workflow_context_bundle(plan: dict[str, Any]) -> dict[str, Any]:
    """Build a deduplicated, immutable runtime context bundle for all tasks in a workflow."""
    norm = plan["normalized_config"]
    wf = plan["effective_workflow"]
    shared: dict[str, Any] = {
        "protocol_version": config.PROTOCOL_VERSION,
        "language": norm["language"],
        "blocking": norm["blocking"],
        "timing": norm["remediation"]["timing"],
        "execution_mode": wf.get("executionMode", "isolated-branches"),
        "scope": norm.get("scope"),
        "verification": norm["verification"],
    }
    if wf.get("baseRef"):
        shared["base_ref"] = wf["baseRef"]

    chains: dict[str, dict[str, Any]] = {}
    tasks_map: dict[str, dict[str, Any]] = {}
    for task in plan["tasks"]:
        cid = task["chain"]
        if cid not in chains:
            chains[cid] = {
                "target_map": task["target_map"],
                "dim_standards": task["dim_standards"],
            }
        t_entry: dict[str, Any] = {
            "task_id": task["id"],
            "role": task["role"],
            "round": task["round"],
            "chain": cid,
            "record_path": task["record_path"],
        }
        if task["role"] == "initial":
            t_entry["is_master_record"] = task["is_master_record"]
            t_entry["group_id"] = task["group_id"]
            t_entry["units"] = [
                {
                    "unit_id": u["unit_id"],
                    "target_id": u["target_id"],
                    "dimension_group_id": u["dimension_group_id"],
                    "dimension_ids": u["dimension_ids"],
                    "run_index": u["run_index"],
                }
                for u in task["units"]
            ]
        elif task["role"] == "synthesis":
            t_entry["input_records"] = task["input_records"]
        elif task["role"] == "remediation":
            t_entry["pass"] = task["pass_num"]
            t_entry["total_passes"] = task["total_passes"]
        tasks_map[str(task["id"])] = t_entry

    return {
        "protocol_version": config.PROTOCOL_VERSION,
        "format": CONTEXT_BUNDLE_FORMAT,
        "shared": shared,
        "chains": chains,
        "tasks": tasks_map,
    }


def resolve_task_context_from_bundle(bundle: dict[str, Any], task_id: int) -> dict[str, Any]:
    """Extract and merge a single-node dispatch context from a workflow context bundle."""
    if not isinstance(bundle, dict) or bundle.get("format") != CONTEXT_BUNDLE_FORMAT:
        raise config.AutoReviewError(
            "Context file is not a valid workflow context bundle.",
            code="invalid_context",
        )
    if bundle.get("protocol_version") != config.PROTOCOL_VERSION:
        raise config.AutoReviewError(
            f"Unsupported bundle protocol_version {bundle.get('protocol_version')!r}; "
            f"expected {config.PROTOCOL_VERSION}.",
            code="unsupported_protocol_version",
        )
    shared = bundle.get("shared")
    chains = bundle.get("chains")
    tasks_map = bundle.get("tasks")
    if not isinstance(shared, dict) or not isinstance(chains, dict) or not isinstance(tasks_map, dict):
        raise config.AutoReviewError(
            "Malformed workflow context bundle: 'shared', 'chains', and 'tasks' must be JSON objects.",
            code="invalid_context",
        )
    task_entry = tasks_map.get(str(task_id))
    if not isinstance(task_entry, dict):
        raise config.AutoReviewError(
            f"Task ID {task_id} not found in workflow context bundle.",
            code="task_not_found",
            details={
                "task_id": task_id,
                "available_task_ids": sorted(
                    tasks_map.keys(), key=lambda x: int(x) if x.isdigit() else 0
                ),
            },
        )
    cid = task_entry.get("chain")
    chain_entry = chains.get(cid) if isinstance(cid, str) else None
    if not isinstance(chain_entry, dict):
        raise config.AutoReviewError(
            f"Chain {cid!r} for task {task_id} not found in workflow context bundle.",
            code="invalid_context",
            details={"task_id": task_id, "chain": cid},
        )
    return {**shared, **chain_entry, **task_entry}


def _resolve_fallback_context_dir() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "state")
    return base / "auto-review" / "contexts"


def write_workflow_context_bundle(
    plan: dict[str, Any],
    *,
    primary_repo_root: Path | None = None,
) -> Path:
    """Write a content-addressed context bundle, preferring <repo>/.codedag/local/auto-review/contexts."""
    bundle = build_workflow_context_bundle(plan)
    canonical_bytes = json.dumps(
        bundle, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()[:12]
    serialized = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"

    candidates: list[Path] = []
    if primary_repo_root is not None and (primary_repo_root / ".codedag").is_dir():
        candidates.append(primary_repo_root / ".codedag" / "local" / "auto-review" / "contexts")
    fallback = _resolve_fallback_context_dir()
    if fallback not in candidates:
        candidates.append(fallback)

    errors: list[str] = []
    for cand_dir in candidates:
        tmp_path: Path | None = None
        try:
            cand_dir.mkdir(parents=True, exist_ok=True)
            target = (cand_dir / f"{digest}.json").resolve()
            if target.is_file():
                try:
                    if target.read_text(encoding="utf-8") == serialized:
                        return target
                except OSError:
                    pass
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(cand_dir),
                prefix=f".{digest}-",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = Path(fh.name)
                fh.write(serialized)
            os.replace(tmp_path, target)
            return target
        except OSError as exc:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            errors.append(f"{cand_dir}: {exc}")

    raise config.AutoReviewError(
        f"Failed to write workflow context bundle: {'; '.join(errors)}",
        code="context_write_failed",
        details={"attempts": errors},
    )


def format_blocking_summary(
    norm: dict[str, Any],
    severity_scopes: dict[str, Any],
    messages: dict[str, Any],
) -> str:
    labels = messages["labels"]
    blocking_list = ", ".join(severity_scopes["blocking"])
    meta_list = ", ".join(severity_scopes["meta_review"])
    exempt_list = ", ".join(severity_scopes["exempt"]) or labels["none"]
    if norm["remediation"]["timing"] == "immediate":
        return labels["blocking_summary_immediate"].format(
            blocking_list=blocking_list,
            threshold=norm["blocking"],
        )
    return labels["blocking_summary_consensus"].format(
        blocking_list=blocking_list,
        threshold=norm["blocking"],
        meta_list=meta_list,
        exempt_list=exempt_list,
    )


def _build_node_context(
    task: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    norm = plan["normalized_config"]
    wf = plan["effective_workflow"]
    base_ctx: dict[str, Any] = {
        "protocol_version": config.PROTOCOL_VERSION,
        "language": norm["language"],
        "task_id": task["id"],
        "role": task["role"],
        "round": task["round"],
        "chain": task["chain"],
        "record_path": task["record_path"],
        "blocking": norm["blocking"],
        "timing": norm["remediation"]["timing"],
        "execution_mode": wf.get("executionMode", "isolated-branches"),
        "scope": norm.get("scope"),
        "verification": norm["verification"],
        "target_map": task["target_map"],
        "dim_standards": task["dim_standards"],
    }
    if wf.get("baseRef"):
        base_ctx["base_ref"] = wf["baseRef"]

    if task["role"] == "initial":
        base_ctx["is_master_record"] = task["is_master_record"]
        base_ctx["group_id"] = task["group_id"]
        base_ctx["units"] = [
            {
                "unit_id": u["unit_id"],
                "target_id": u["target_id"],
                "dimension_group_id": u["dimension_group_id"],
                "dimension_ids": u["dimension_ids"],
                "run_index": u["run_index"],
            }
            for u in task["units"]
        ]
    elif task["role"] == "synthesis":
        base_ctx["input_records"] = task["input_records"]
    elif task["role"] == "remediation":
        base_ctx["pass"] = task["pass_num"]
        base_ctx["total_passes"] = task["total_passes"]

    return base_ctx


def _select_python_command(*, portable: bool, python_override: str | None) -> str:
    if portable:
        return "python3"
    if python_override:
        return python_override
    py_info = config.probe_python_environment()
    if py_info["default_python3_ok"]:
        return "python3"
    if py_info["ok"]:
        return py_info["executable"]
    return "python3"


def yaml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def build_workflow_snapshot(plan: dict[str, Any]) -> dict[str, Any]:
    """Build the sanitized JSON snapshot embedded in the workflow YAML header."""
    norm = plan["normalized_config"]
    reusable_cfg = config.serialize_reusable_config(norm)
    # Apply effective workflow overrides (e.g. shared-workspace maxConcurrency=1 or resume baseRef).
    reusable_cfg["workflow"] = dict(plan["effective_workflow"])
    snapshot: dict[str, Any] = {
        "schema_version": config.SCHEMA_VERSION,
        "protocol_version": config.PROTOCOL_VERSION,
        "language": norm["language"],
        "config": reusable_cfg,
        "artifacts": plan["artifacts"],
    }
    if plan.get("resume") is not None:
        snapshot["resume"] = plan["resume"]
    return snapshot


def read_workflow_snapshot(workflow_path: Path) -> dict[str, Any]:
    """Read and validate the header JSON snapshot block from a workflow YAML."""
    if not workflow_path.is_file():
        raise config.AutoReviewError(
            f"Workflow file not found: {workflow_path}",
            code="workflow_not_found",
            details={"file": str(workflow_path)},
        )
    lines = workflow_path.read_text(encoding="utf-8").splitlines()
    start_idx: int | None = None
    end_idx: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped == SNAPSHOT_BEGIN and start_idx is None:
            start_idx = idx + 1
        elif stripped == SNAPSHOT_END and start_idx is not None:
            end_idx = idx
            break

    if start_idx is None or end_idx is None:
        raise config.AutoReviewError(
            f"Workflow file {workflow_path} does not contain a valid auto-review config snapshot block "
            f"({SNAPSHOT_BEGIN} ... {SNAPSHOT_END}). Recreate the configuration from scratch.",
            code="snapshot_missing",
            details={"file": str(workflow_path)},
        )

    json_lines: list[str] = []
    for raw in lines[start_idx:end_idx]:
        if raw.startswith("# "):
            json_lines.append(raw[2:])
        elif raw == "#":
            json_lines.append("")
        else:
            raise config.AutoReviewError(
                f"Malformed snapshot comment line in {workflow_path}: expected '# ' prefix.",
                code="snapshot_corrupted",
                details={"file": str(workflow_path)},
            )
    try:
        snapshot = json.loads("\n".join(json_lines))
    except json.JSONDecodeError as exc:
        raise config.AutoReviewError(
            f"Invalid JSON in workflow snapshot {workflow_path}: {exc}",
            code="snapshot_corrupted",
            details={"file": str(workflow_path), "line": start_idx + exc.lineno},
        ) from exc

    if not isinstance(snapshot, dict):
        raise config.AutoReviewError(
            f"Workflow snapshot in {workflow_path} must be a JSON object.",
            code="snapshot_corrupted",
            details={"file": str(workflow_path)},
        )
    if snapshot.get("schema_version") != config.SCHEMA_VERSION:
        raise config.AutoReviewError(
            f"Unsupported workflow schema_version {snapshot.get('schema_version')!r} in {workflow_path}; "
            f"expected {config.SCHEMA_VERSION}.",
            code="unsupported_schema_version",
            details={"file": str(workflow_path)},
        )
    if snapshot.get("protocol_version") != config.PROTOCOL_VERSION:
        raise config.AutoReviewError(
            f"Unsupported workflow protocol_version {snapshot.get('protocol_version')!r} in {workflow_path}; "
            f"expected {config.PROTOCOL_VERSION}.",
            code="unsupported_protocol_version",
            details={"file": str(workflow_path)},
        )
    if not isinstance(snapshot.get("config"), dict) or not isinstance(snapshot.get("artifacts"), list):
        raise config.AutoReviewError(
            f"Workflow snapshot in {workflow_path} is missing required 'config' or 'artifacts'.",
            code="snapshot_corrupted",
            details={"file": str(workflow_path)},
        )
    return snapshot


def format_units_overview(
    task: dict[str, Any],
    norm: dict[str, Any],
    messages: dict[str, Any],
) -> str:
    """Format assigned initial review units into human-readable localized Markdown."""
    labels = messages["labels"]
    units = task["units"]
    target_map = task["target_map"]
    dim_standards = task["dim_standards"]

    unique_tids = list(dict.fromkeys(u["target_id"] for u in units))
    unique_runs = {u["run_index"] for u in units}
    show_run = len(unique_runs) > 1
    single_target = len(unique_tids) == 1

    header_lines: list[str] = []
    global_scope = (norm.get("scope") or "").strip()
    if single_target:
        tid = unique_tids[0]
        t_info = target_map[tid]
        t_scope = t_info["scope"]
        if t_info.get("implicit_id"):
            if global_scope and global_scope != t_scope and global_scope not in t_scope:
                header_lines.append(labels["units_overall_scope_line"].format(scope=global_scope))
            header_lines.append(labels["units_scope_line"].format(scope=t_scope))
        else:
            if global_scope:
                header_lines.append(labels["units_overall_scope_line"].format(scope=global_scope))
            header_lines.append(labels["units_target_line"].format(target_id=tid, scope=t_scope))
    elif global_scope:
        header_lines.append(labels["units_overall_scope_line"].format(scope=global_scope))

    bullet_lines: list[str] = []
    for u in units:
        dids = u["dimension_ids"]
        meta_parts: list[str] = []
        if dids:
            dim_names = [dim_standards[d]["name"] if d in dim_standards else d for d in dids]
            dim_label = " + ".join(dim_names)
        else:
            dim_label = labels["units_general_label"]
            meta_parts.append(labels["units_general_note"])
        if show_run:
            meta_parts.append(labels["units_run_note"].format(run=u["run_index"]))
        meta_parts.append(labels["units_unit_id"].format(unit_id=u["unit_id"]))
        meta = labels["units_meta_sep"].join(meta_parts)

        if single_target:
            bullet_lines.append(
                labels["units_item_single_target"].format(dim_label=dim_label, meta=meta)
            )
        else:
            tid = u["target_id"]
            t_scope = target_map[tid]["scope"]
            bullet_lines.append(
                labels["units_item_multi_target"].format(
                    target_id=tid,
                    scope=t_scope,
                    dim_label=dim_label,
                    meta=meta,
                )
            )

    if header_lines:
        return "\n".join(header_lines) + "\n\n" + "\n".join(bullet_lines)
    return "\n".join(bullet_lines)


def serialize_workflow_yaml(
    plan: dict[str, Any],
    *,
    skill_dir: Path = config.SKILL_DIR,
    portable: bool = False,
    python_override: str | None = None,
    header_note: str | None = None,
    context_file: Path | None = None,
) -> str:
    """Render every task prompt with strict binding and serialize an anchor-free CodeDAG YAML."""
    norm = plan["normalized_config"]
    messages = config.load_messages(skill_dir)
    labels = messages["labels"]
    skill_path_str = plan["skills"]["auto_review_dir"]
    script_path = f"{skill_path_str}/scripts/auto_review.py"
    python_cmd = _select_python_command(portable=portable, python_override=python_override)
    blocking_summary = format_blocking_summary(norm, plan["severity_scopes"], messages)
    default_subagent_conc = plan.get("effective_subagent_concurrency") or config.DEFAULT_SUBAGENT_CONCURRENCY
    init_subagent_conc = plan.get("initial_node_subagent_concurrency") or default_subagent_conc
    rem_subagent_conc = plan.get("remediation_node_subagent_concurrency") or default_subagent_conc
    portable_inline_comment = labels["portable_inline_context_comment"] if portable else None

    rendered_tasks: list[dict[str, Any]] = []
    for task in plan["tasks"]:
        record_cmd = (
            f"{_quote_shell_arg(python_cmd)} -B {_quote_shell_arg(script_path)} "
            f"record --batch <manifest-path>"
        )
        chain_label = (
            labels["chain_label"].format(chain=task["chain"])
            if plan["is_multi_chain"]
            else ""
        )
        sub_args = ["dispatch", "--write-noop"] if task["role"] == "remediation" else ["dispatch"]
        if context_file is not None:
            dispatch_cmd = build_context_file_command(
                python_cmd, script_path, sub_args, context_file, task["id"]
            )
        else:
            ctx = _build_node_context(task, plan)
            dispatch_cmd = build_heredoc_command(
                python_cmd, script_path, sub_args, ctx, comment=portable_inline_comment
            )

        if task["role"] == "initial":
            record_role = (
                labels["master_record"] if task["is_master_record"] else labels["shard_record"]
            )
            if len(task["units"]) == 1:
                u = task["units"][0]
                tid = u["target_id"]
                dids = u["dimension_ids"]
                single_ctx = None if context_file is not None else _build_node_context(task, plan)
                single_record_cmd = build_single_record_command(
                    python_cmd,
                    script_path,
                    context_file=context_file,
                    task_id=task["id"],
                    context_obj=single_ctx,
                    inline_comment=portable_inline_comment,
                )
                prompt = render_role_template(
                    "node:initial-review-single",
                    {
                        "task_id": str(task["id"]),
                        "round": str(task["round"]),
                        "chain_label": chain_label,
                        "record_path": task["record_path"],
                        "record_role": record_role,
                        "target_scope": format_target_scope(
                            norm.get("scope"), [tid], task["target_map"], messages
                        ),
                        "dimensions_block": format_dimensions_standards(
                            dids, task["dim_standards"], messages, include_guidance=True
                        ),
                        "basis_block": format_filtered_basis(
                            {tid: dids}, task["target_map"], messages
                        ),
                        "blocking_summary": blocking_summary,
                        "severity_guidance": format_initial_severity_guidance(
                            dids, task["dim_standards"], messages, skill_dir=skill_dir
                        ),
                        "verification_boundary": norm["verification"],
                        "result_skeleton": build_result_skeleton(
                            "single-initial", skill_dir=skill_dir
                        ),
                        "record_command": single_record_cmd,
                    },
                    skill_dir=skill_dir,
                )
            else:
                units_overview = format_units_overview(task, norm, messages)
                u_count = len(task["units"])
                subagent_note = (
                    labels["initial_subagent_parallel_all"]
                    if u_count <= init_subagent_conc
                    else labels["initial_subagent_batched"]
                ).format(unit_count=u_count, limit=init_subagent_conc)
                prompt = render_role_template(
                    "node:initial-review-multi",
                    {
                        "task_id": str(task["id"]),
                        "round": str(task["round"]),
                        "chain_label": chain_label,
                        "record_path": task["record_path"],
                        "record_role": record_role,
                        "unit_count": str(u_count),
                        "units_overview": units_overview,
                        "subagent_concurrency_note": subagent_note,
                        "blocking_summary": blocking_summary,
                        "dispatch_command": dispatch_cmd,
                        "record_command": record_cmd,
                    },
                    skill_dir=skill_dir,
                )
        elif task["role"] == "synthesis":
            in_lines = "\n".join(f"- `{p}`" for p in task["input_records"])
            prompt = render_role_template(
                "node:synthesis",
                {
                    "task_id": str(task["id"]),
                    "round": str(task["round"]),
                    "chain_label": chain_label,
                    "input_records": in_lines,
                    "master_record": task["record_path"],
                    "blocking_summary": blocking_summary,
                    "dispatch_command": dispatch_cmd,
                    "record_command": record_cmd,
                },
                skill_dir=skill_dir,
            )
        elif task["role"] == "remediation":
            common_rem_vars = {
                "task_id": str(task["id"]),
                "round": str(task["round"]),
                "chain_label": chain_label,
                "record_path": task["record_path"],
                "subagent_concurrency": str(rem_subagent_conc),
                "dispatch_command": dispatch_cmd,
                "record_command": record_cmd,
            }
            if task["timing"] == "immediate":
                prompt = render_role_template(
                    "node:remediation-immediate",
                    common_rem_vars,
                    skill_dir=skill_dir,
                )
            else:
                prompt = render_role_template(
                    "node:remediation-consensus",
                    {
                        **common_rem_vars,
                        "pass_label": f"{task['pass_num']}/{task['total_passes']}",
                    },
                    skill_dir=skill_dir,
                )
        else:
            raise config.AutoReviewError(f"Unsupported task role {task['role']!r}.")

        appended_notes = task.get("appended_node_instructions") or []
        if appended_notes:
            extra_block = "\n\n".join(appended_notes)
            prompt = (
                f"{prompt}\n\n"
                f"{labels['additional_node_instructions_heading']}\n\n"
                f"{labels['additional_node_instructions_note']}\n\n"
                f"{extra_block}"
            )

        # Verify no unresolved {{...}} template tokens from source remain.
        rendered_task: dict[str, Any] = {
            "id": task["id"],
            "title": task["title"],
            "dependencies": list(task["dependencies"]),
            "prompt": prompt,
        }
        exec_spec = task["exec_spec"]
        if exec_spec.get("agent") and exec_spec["agent"] != "default":
            rendered_task["agent"] = exec_spec["agent"]
        for opt in ("mode", "model", "effort"):
            if exec_spec.get(opt):
                rendered_task[opt] = exec_spec[opt]
        if task.get("autoAccepted"):
            rendered_task["autoAccepted"] = task["autoAccepted"]
        rendered_tasks.append(rendered_task)

    # Header summary comments + snapshot block.
    scopes = plan["severity_scopes"]
    label = norm.get("preset") or f"{len(plan['chains'])}-chain"
    blocking_header_line = (
        messages["yaml_header"]["blocking_immediate"].format(blocking=norm["blocking"])
        if norm["remediation"]["timing"] == "immediate"
        else messages["yaml_header"]["blocking"].format(
            blocking=norm["blocking"],
            meta_scope=",".join(scopes["meta_review"]),
            exempt_scope=",".join(scopes["exempt"]) or "-",
        )
    )
    header_lines: list[str] = [
        messages["yaml_header"]["title"].format(label=label),
        messages["yaml_header"]["topology"].format(
            rounds=norm["rounds"],
            chain_count=len(plan["chains"]),
            timing=norm["remediation"]["timing"],
            task_count=len(rendered_tasks),
        ),
        blocking_header_line,
        messages["yaml_header"]["generated_by"],
    ]
    if header_note:
        header_lines.append(header_note)

    lines: list[str] = [f"# {h}" for h in header_lines]
    lines.append("#")
    lines.append(SNAPSHOT_BEGIN)
    snapshot = build_workflow_snapshot(plan)
    snapshot_json = json.dumps(snapshot, ensure_ascii=False, indent=2)
    for sline in snapshot_json.splitlines():
        lines.append(f"# {sline}" if sline else "#")
    lines.append(SNAPSHOT_END)
    lines.append("")

    # Top-level CodeDAG workflow fields (strict camelCase per CodeDAG schema).
    wf = plan["effective_workflow"]
    top_fields_emitted = False
    for key in ("executionMode", "baseRef", "maxConcurrency", "taskAutoAccepted", "dagAutoAccepted"):
        val = wf.get(key)
        if val is None:
            continue
        top_fields_emitted = True
        if isinstance(val, int):
            lines.append(f"{key}: {val}")
        elif key == "baseRef":
            lines.append(f"{key}: {yaml_quote(str(val))}")
        else:
            lines.append(f"{key}: {val}")

    if wf.get("excludeWorkspaces"):
        top_fields_emitted = True
        rendered_ew = ", ".join(yaml_quote(x) for x in wf["excludeWorkspaces"])
        lines.append(f"excludeWorkspaces: [{rendered_ew}]")

    if wf.get("mergeConflictAgent"):
        top_fields_emitted = True
        mca = wf["mergeConflictAgent"]
        lines.append("mergeConflictAgent:")
        lines.append(f"  agent: {mca['agent']}")
        for opt in ("mode", "model", "effort"):
            if mca.get(opt):
                lines.append(f"  {opt}: {yaml_quote(mca[opt])}")

    if top_fields_emitted:
        lines.append("")

    lines.append("tasks:")
    for idx, task in enumerate(rendered_tasks):
        if idx > 0:
            lines.append("")
        lines.append(f"  - id: {task['id']}")
        lines.append(f"    title: {yaml_quote(task['title'])}")
        if task["dependencies"]:
            deps_str = ", ".join(str(d) for d in task["dependencies"])
            lines.append(f"    dependencies: [{deps_str}]")
        for opt in ("agent", "mode", "model", "effort", "autoAccepted"):
            if task.get(opt):
                val = task[opt]
                formatted = yaml_quote(val) if opt in ("mode", "model", "effort") else val
                lines.append(f"    {opt}: {formatted}")
        lines.append("    prompt: |")
        for pline in task["prompt"].splitlines():
            lines.append(f"      {pline}" if pline else "")

    return "\n".join(lines) + "\n"
