#!/usr/bin/env python3
"""Unified CLI entry point for the auto-review CodeDAG skill.

Subcommands: preflight, plan, render, dispatch, record, summary.
Requires Python 3.9+ standard library only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

# Ensure sibling modules resolve cleanly regardless of caller cwd.
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

if sys.version_info < (3, 9):
    msg = (
        f"auto_review.py requires Python 3.9 or newer; "
        f"current interpreter is {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} ({sys.executable}). "
        f"Invoke auto_review.py with a Python 3.9+ interpreter (e.g., python3.12, Homebrew, or uv)."
    )
    if "--json" in sys.argv:
        print(json.dumps({"ok": False, "code": "python_version_unsupported", "error": msg}))
    else:
        print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(1)

import config
import dispatch
import records
import render
import workflow


def _load_json_file(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise config.AutoReviewError(
            f"{label} file not found: {path}",
            code="file_not_found",
            details={"file": str(path)},
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise config.AutoReviewError(
            f"Invalid JSON in {label} {path}: {exc}",
            code="invalid_json",
            details={"file": str(path), "line": exc.lineno},
        ) from exc
    if not isinstance(data, dict):
        raise config.AutoReviewError(
            f"{label} {path} must contain a JSON object.",
            code="invalid_json",
            details={"file": str(path)},
        )
    return data


def _load_source_config(
    *,
    config_path: Path | None,
    preset: str | None,
    from_workflow: Path | None,
    target_scope: str | None,
    verification: str | None,
    record_file_prefix: str | None,
    portable: bool,
    skill_dir: Path,
    blank: bool = False,
) -> tuple[dict[str, Any], str | None]:
    """Load raw config enforcing mutual exclusion among --config, --preset, --from, and --blank."""
    sources = sum(bool(x) for x in (config_path, preset, from_workflow, blank))
    if sources > 1:
        raise config.AutoReviewError(
            "--config, --preset, --from, and --blank are mutually exclusive; choose one configuration source.",
            code="conflicting_sources",
        )
    if sources == 0:
        raise config.AutoReviewError(
            "Provide one configuration source: --config <draft.json>, --preset <name>, --from <workflow.yaml>, or --blank (for plan).",
            code="missing_source",
        )

    source_workflow_str: str | None = None
    if config_path:
        raw = _load_json_file(config_path, "config")
    elif from_workflow:
        snapshot = render.read_workflow_snapshot(from_workflow)
        raw = dict(snapshot["config"])
        source_workflow_str = str(from_workflow)
    elif blank:
        raw = {}
    else:
        assert preset is not None
        messages = config.load_messages(skill_dir)
        raw = {"preset": preset}
        if portable:
            raw["targets"] = [{"scope": messages["portable_defaults"]["target_scope"]}]
            raw["verification"] = messages["portable_defaults"]["verification"]
            raw["record_file_prefix"] = f"docs/reviews/{preset}"

    if target_scope:
        raw["targets"] = [{"scope": target_scope}]
    if verification:
        raw["verification"] = verification
    if record_file_prefix:
        raw["record_file_prefix"] = record_file_prefix

    return raw, source_workflow_str


def _emit(payload: dict[str, Any], text_lines: list[str], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print("\n".join(text_lines))


def _format_plan_text(result: dict[str, Any]) -> list[str]:
    lines = [
        f"Plan valid: {result['valid']}",
        f"Missing required facts: {', '.join(result['missing_required_facts']) or 'None'}",
    ]
    if result.get("saved_config_path"):
        label = "Saved editable draft template" if result.get("draft_template") else "Saved normalized config"
        lines.append(f"{label}: {result['saved_config_path']}")
    if not result.get("plan"):
        return lines
    p = result["plan"]
    lines.extend(
        [
            f"Tasks: {p['task_count']} (initial units: {p['initial_unit_count']}, max parallel: {p['max_parallel_tasks']}, effective maxConcurrency: {p['effective_max_concurrency']})",
            f"Subagent concurrency: total={p['effective_subagent_concurrency']} (initial/node={p['initial_node_subagent_concurrency']}, remediation/node={p['remediation_node_subagent_concurrency']}; recommended for this machine: {p['recommended_subagent_concurrency']})",
            f"Chains: {', '.join(p['chains'])}",
            f"Blocking threshold: {p['severity_scopes']['threshold']} (meta-review: {', '.join(p['severity_scopes']['meta_review'])}; exempt: {', '.join(p['severity_scopes']['exempt']) or 'None'})",
            f"Record paths ({len(p['record_paths'])}): {', '.join(p['record_paths'])}",
        ]
    )
    if p.get("override_hits"):
        lines.append("Override hits:")
        for hit in p["override_hits"]:
            lines.append(f"  - overrides[{hit['rule_index']}]: matched task IDs {hit['task_ids']}")
    if p.get("concurrency_warnings"):
        lines.append("Concurrency warnings:")
        for cw in p["concurrency_warnings"]:
            lines.append(
                f"  - {cw['code']}: parallelizable={cw['parallelizable_tasks']}, available_workspaces={cw['available_workspaces']}"
            )
    if p.get("warnings"):
        lines.append("Warnings:")
        for w in p["warnings"]:
            lines.append(f"  - {w}")
    return lines


def cmd_preflight(args: argparse.Namespace) -> int:
    dims = [d.strip() for d in args.dimensions.split(",") if d.strip()] if args.dimensions else None
    result = config.run_preflight(
        args.repo_root,
        skill_dir=config.SKILL_DIR,
        skills_root_override=args.skills_root,
        selected_dimensions=dims,
    )
    m_info = result["machine"]
    mem_str = f"{m_info['memory_gb']} GB RAM" if m_info.get("memory_gb") is not None else "RAM unknown"
    cpu_str = f"{m_info['cpu_cores']} CPU cores" if m_info.get("cpu_cores") is not None else "CPU unknown"
    lines = [
        f"Ready: {result['ready']}",
        f"Python: {result['python']['version']} ({result['python']['executable']})",
        f"Machine: {cpu_str}, {mem_str} (recommended subagent concurrency: {m_info['recommended_subagent_concurrency']})",
        f"CodeDAG CLI: {result['codedag']['version'] or 'missing'} | Auth: {result['codedag']['authenticated']} | Initialized: {result['codedag']['initialized']}",
        f"Workspaces: {result['codedag']['workspace_count']} registered",
        f"Git: branch={result['git']['branch']} head={result['git']['head_short']} dirty={result['git']['dirty']} worktree={result['git']['is_worktree']}",
        f"Agents: claude={result['available_agents']['claude']['available']}, codex={result['available_agents']['codex']['available']}",
        f"REVIEW.md: {', '.join(result['detected_review_md']) or 'None'}",
    ]
    if result["missing_prerequisites"]:
        lines.append("Missing prerequisites:")
        for m in result["missing_prerequisites"]:
            lines.append(f"  - {m['item']}: {m['reason']} -> {m['action']}")
    _emit(result, lines, as_json=args.json)
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    raw, source_wf = _load_source_config(
        config_path=args.config,
        preset=args.preset,
        from_workflow=args.from_workflow,
        target_scope=args.target,
        verification=args.verification,
        record_file_prefix=args.record_file_prefix,
        portable=False,
        skill_dir=config.SKILL_DIR,
        blank=args.blank,
    )
    norm, missing_facts = config.normalize_config(
        raw, skill_dir=config.SKILL_DIR, allow_missing_facts=True
    )

    resume_spec: dict[str, Any] | None = None
    if args.resume:
        resume_spec = _load_json_file(args.resume, "resume")
        if source_wf and "source_workflow" not in resume_spec:
            resume_spec["source_workflow"] = source_wf

    git_info = config.detect_git_context(args.repo_root)
    primary_root = Path(git_info["primary_repo_root"]) if git_info["primary_repo_root"] else None
    codedag_info = config.detect_codedag_workspaces(Path(git_info["repo_root"]), primary_root)

    expanded: dict[str, Any] | None = None
    if not missing_facts:
        expanded = workflow.expand_workflow_plan(
            norm,
            skill_dir=config.SKILL_DIR,
            skills_root_override=args.skills_root,
            repo_root=Path(git_info["repo_root"]),
            resume_spec=resume_spec,
            codedag_info=codedag_info,
            strict_existing_conflict=False,
        )

    is_template_init = bool(args.preset or args.blank)
    draft_template = bool(missing_facts)
    serialized_cfg = config.serialize_reusable_config(
        norm, include_draft_fields=draft_template
    )
    if draft_template and norm.get("subagent_concurrency") is None:
        serialized_cfg["subagent_concurrency"] = (
            expanded["recommended_subagent_concurrency"]
            if expanded
            else config.probe_machine_resources()["recommended_subagent_concurrency"]
        )
    if expanded:
        serialized_cfg["workflow"] = dict(expanded["effective_workflow"])

    saved_path: str | None = None
    if args.save:
        if missing_facts and not is_template_init:
            raise config.AutoReviewError(
                f"Cannot save normalized config while required project facts are missing: {', '.join(missing_facts)}.",
                code="missing_required_fact",
                details={"missing_fields": missing_facts},
            )
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(serialized_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        saved_path = str(args.save)

    plan_summary = None
    if expanded:
        plan_summary = {
            "task_count": expanded["task_count"],
            "initial_unit_count": expanded["initial_unit_count"],
            "max_parallel_tasks": expanded["max_parallel_tasks"],
            "effective_max_concurrency": expanded["effective_max_concurrency"],
            "effective_subagent_concurrency": expanded["effective_subagent_concurrency"],
            "initial_node_subagent_concurrency": expanded["initial_node_subagent_concurrency"],
            "remediation_node_subagent_concurrency": expanded["remediation_node_subagent_concurrency"],
            "recommended_subagent_concurrency": expanded["recommended_subagent_concurrency"],
            "machine": expanded["machine"],
            "chains": expanded["chains"],
            "severity_scopes": expanded["severity_scopes"],
            "workspace_availability": expanded["workspace_availability"],
            "concurrency_warnings": expanded["concurrency_warnings"],
            "override_hits": expanded["override_hits"],
            "record_paths": expanded["record_paths"],
            "retained_paths": expanded["retained_paths"],
            "warnings": expanded["warnings"],
            "tasks": [
                {
                    "id": t["id"],
                    "role": t["role"],
                    "title": t["title"],
                    "round": t["round"],
                    "chain": t["chain"],
                    "dependencies": t["dependencies"],
                    "exec_spec": t["exec_spec"],
                    "record_path": t["record_path"],
                    **({"autoAccepted": t["autoAccepted"]} if t.get("autoAccepted") else {}),
                }
                for t in expanded["tasks"]
            ],
        }

    result = {
        "ok": True,
        "valid": not missing_facts,
        "draft_template": draft_template,
        "missing_required_facts": missing_facts,
        "saved_config_path": saved_path,
        "normalized_config": serialized_cfg,
        "plan": plan_summary,
    }
    _emit(result, _format_plan_text(result), as_json=args.json)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    raw, source_wf = _load_source_config(
        config_path=args.config,
        preset=args.preset,
        from_workflow=args.from_workflow,
        target_scope=args.target,
        verification=args.verification,
        record_file_prefix=args.record_file_prefix,
        portable=args.portable,
        skill_dir=config.SKILL_DIR,
    )
    norm, _ = config.normalize_config(
        raw, skill_dir=config.SKILL_DIR, allow_missing_facts=False
    )

    resume_spec: dict[str, Any] | None = None
    if args.resume:
        resume_spec = _load_json_file(args.resume, "resume")
        if source_wf and "source_workflow" not in resume_spec:
            resume_spec["source_workflow"] = source_wf

    # Validate templates before rendering tasks.
    tpl_errors = render.validate_skill_templates(config.SKILL_DIR)
    if tpl_errors:
        raise config.AutoReviewError(
            f"Skill template validation failed: {'; '.join(tpl_errors)}",
            code="template_validation_failed",
            details={"template_errors": tpl_errors},
        )

    git_info = config.detect_git_context(args.repo_root)
    primary_root = Path(git_info["primary_repo_root"]) if git_info["primary_repo_root"] else None
    codedag_info = config.detect_codedag_workspaces(Path(git_info["repo_root"]), primary_root)

    expanded = workflow.expand_workflow_plan(
        norm,
        skill_dir=config.SKILL_DIR,
        skills_root_override=args.skills_root,
        portable=args.portable,
        repo_root=None if args.portable else Path(git_info["repo_root"]),
        resume_spec=resume_spec,
        codedag_info=codedag_info,
        strict_existing_conflict=not args.allow_existing_records,
    )

    use_external_context = bool(args.output) and not args.portable and not args.inline_context
    context_file_path: Path | None = None
    if use_external_context:
        context_file_path = render.write_workflow_context_bundle(
            expanded,
            primary_repo_root=primary_root,
        )

    yaml_text = render.serialize_workflow_yaml(
        expanded,
        skill_dir=config.SKILL_DIR,
        portable=args.portable,
        python_override=args.python,
        header_note=args.header_note,
        context_file=context_file_path,
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(yaml_text, encoding="utf-8")
    elif not args.json and not args.summary and not args.validate:
        sys.stdout.write(yaml_text)
        return 0

    cdg_validation: dict[str, Any] | None = None
    if args.validate:
        if not args.output:
            raise config.AutoReviewError(
                "--validate requires --output <workflow.yaml>.", code="invalid_arguments"
            )
        proc = subprocess.run(
            ["cdg", "dag", "validate", str(args.output.resolve())],
            cwd=str(Path(git_info["repo_root"])),
            capture_output=True,
            text=True,
            check=False,
        )
        cdg_validation = {
            "passed": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
        if proc.returncode != 0:
            raise config.AutoReviewError(
                f"cdg dag validate failed for {args.output}: {(proc.stderr or proc.stdout).strip()}",
                code="cdg_validate_failed",
                details={"file": str(args.output), "validation": cdg_validation},
            )

    payload: dict[str, Any] = {
        "ok": True,
        "output": str(args.output) if args.output else None,
        "context_file": str(context_file_path) if context_file_path else None,
        "task_count": expanded["task_count"],
        "initial_unit_count": expanded["initial_unit_count"],
        "chains": expanded["chains"],
        "record_paths": expanded["record_paths"],
        "override_hits": expanded["override_hits"],
        "warnings": expanded["warnings"],
        "concurrency_warnings": expanded["concurrency_warnings"],
        "validation": cdg_validation,
    }
    if not args.output:
        payload["yaml"] = yaml_text

    lines = [
        f"Rendered workflow: {args.output or '<stdout>'}",
        *( [f"Context bundle: {context_file_path}"] if context_file_path else [] ),
        f"Tasks: {expanded['task_count']} (initial units: {expanded['initial_unit_count']}, chains: {', '.join(expanded['chains'])})",
        f"Record paths: {', '.join(expanded['record_paths'])}",
    ]
    if cdg_validation:
        lines.append(f"cdg dag validate: {'PASS' if cdg_validation['passed'] else 'FAIL'}")
        if cdg_validation["stdout"]:
            lines.append(cdg_validation["stdout"])
    if expanded["warnings"]:
        lines.append("Warnings:")
        for w in expanded["warnings"]:
            lines.append(f"  - {w}")

    _emit(payload, lines, as_json=args.json)
    return 0


def _resolve_cli_context(args: argparse.Namespace, command_name: str) -> dict[str, Any]:
    if args.context_stdin and args.context_file:
        raise config.AutoReviewError(
            "Pass either --context-stdin or --context-file, not both.", code="invalid_arguments"
        )
    if args.context_stdin and args.task_id is not None:
        raise config.AutoReviewError(
            "--task-id is only supported with --context-file.", code="invalid_arguments"
        )
    if args.context_stdin:
        raw_text = sys.stdin.read().strip()
        if not raw_text:
            raise config.AutoReviewError("No JSON context received on stdin.", code="invalid_context")
        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise config.AutoReviewError(
                f"Invalid JSON context on stdin: {exc}", code="invalid_json"
            ) from exc
    if args.context_file:
        raw_ctx = _load_json_file(args.context_file, "context")
        if raw_ctx.get("format") == render.CONTEXT_BUNDLE_FORMAT:
            if args.task_id is None:
                raise config.AutoReviewError(
                    "--task-id is required when --context-file points to a workflow context bundle.",
                    code="missing_task_id",
                )
            return render.resolve_task_context_from_bundle(raw_ctx, args.task_id)
        if args.task_id is not None and raw_ctx.get("task_id") != args.task_id:
            raise config.AutoReviewError(
                f"Single-node context task_id={raw_ctx.get('task_id')!r} does not match --task-id={args.task_id}.",
                code="task_id_mismatch",
            )
        return raw_ctx
    raise config.AutoReviewError(
        f"{command_name} requires --context-stdin or --context-file.", code="missing_context"
    )


def cmd_dispatch(args: argparse.Namespace) -> int:
    ctx = _resolve_cli_context(args, "dispatch")
    result = dispatch.run_dispatch(
        ctx,
        repo_root=args.repo_root,
        write_noop=args.write_noop,
        temp_dir_override=args.temp_dir,
        skill_dir=config.SKILL_DIR,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    has_direct_opts = bool(
        args.input or args.context_stdin or args.context_file or args.task_id is not None or args.cleanup_input
    )
    if args.batch and has_direct_opts:
        raise config.AutoReviewError(
            "--batch cannot be combined with --input, --context-file, --context-stdin, --task-id, or --cleanup-input.",
            code="invalid_arguments",
        )
    if args.batch:
        result = records.commit_batch_record(
            args.batch,
            repo_root=args.repo_root,
            skill_dir=config.SKILL_DIR,
        )
    elif args.input:
        ctx = _resolve_cli_context(args, "record --input")
        result = records.commit_single_initial_record(
            ctx,
            args.input,
            repo_root=args.repo_root,
            cleanup_input=args.cleanup_input,
            skill_dir=config.SKILL_DIR,
        )
    else:
        raise config.AutoReviewError(
            "record requires either --batch <manifest-path> or --input <result-path> with --context-file/--context-stdin.",
            code="invalid_arguments",
        )
    lines = [
        f"Committed record: {result['record_path']} (pass={result['pass']}, items={result['item_count']}, idempotent={result['idempotent']})"
    ]
    _emit(result, lines, as_json=args.json)
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    result = records.summarize_workflow(
        args.workflow,
        repo_root=args.repo_root,
        skill_dir=config.SKILL_DIR,
    )
    lines = [
        f"Workflow: {result['workflow']}",
        f"Converged: {result['converged']}",
    ]
    if result["incomplete_execution"]:
        lines.append(f"Incomplete execution: {len(result['incomplete_execution'])} item(s)")
        for inc in result["incomplete_execution"]:
            lines.append(
                f"  - chain={inc['chain']} round={inc['round']} ({inc['record_path']}): {inc['reason']} "
                f"({inc['completed_passes']}/{inc['expected_passes']} passes)"
            )
    for rnd in result["rounds"]:
        if rnd.get("missing"):
            lines.append(f"Round {rnd['round']} [{rnd['chain']}]: MISSING ({rnd['record_path']})")
            continue
        dist = rnd["initial_severity_distribution"]
        c = rnd["counts"]
        lines.append(
            f"Round {rnd['round']} [{rnd['chain']}] ({rnd['record_path']}): "
            f"initial={rnd['initial_finding_count']} (P0={dist['P0']}, P1={dist['P1']}, P2={dist['P2']}, P3={dist['P3']}) | "
            f"resolved={c['resolved']}, fixed={c['fixed']}, dismissed={c['dismissed']}, "
            f"unresolved_blocking={c['unresolved_blocking']}, "
            f"unresolved_non_blocking={c['unresolved_non_blocking']}, "
            f"uncertain={c['uncertain']} | "
            f"converged={rnd['round_converged']}"
        )
    if result["unresolved_blocking"]:
        lines.append("Unresolved blocking:")
        for item in result["unresolved_blocking"]:
            lines.append(
                f"  - {item['id']} [{item['severity']}, {item['state']}] ({item['record_path']}:{item['line']})"
            )
    if result["uncertain"]:
        lines.append("Uncertain (consensus uncertain):")
        for item in result["uncertain"]:
            lines.append(
                f"  - {item['id']} ({item['record_path']}:{item['line']}, hypothetical={item['severity']})"
            )
    if result["earlier_round_carryover"]:
        lines.append("Earlier round carryover (verify against current code):")
        for carry in result["earlier_round_carryover"]:
            ids = ", ".join(item["id"] for item in carry["items"])
            lines.append(
                f"  - chain={carry['chain']} round={carry['round']} ({carry['record_path']}): {ids}"
            )
    if result["unresolved_non_blocking"]:
        sev_counts: dict[str, int] = {}
        for item in result["unresolved_non_blocking"]:
            sev = item.get("severity", "?")
            sev_counts[sev] = sev_counts.get(sev, 0) + 1
        sev_summary = ", ".join(f"{k}={v}" for k, v in sorted(sev_counts.items()))
        lines.append(f"Unresolved non-blocking ({sev_summary}):")
        for item in result["unresolved_non_blocking"]:
            if "detail" in item:
                lines.append(
                    f"  - {item['id']} [{item['check']} {item['severity']}] ({item['record_path']}:{item['line']}): {item['detail']}"
                )
            else:
                lines.append(
                    f"  - {item['id']} [{item['severity']}, {item['state']}] ({item['record_path']}:{item['line']})"
                )
    _emit(result, lines, as_json=args.json)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="auto_review.py",
        description="Unified CLI for auto-review workflow generation, runtime dispatch, record commits, and summaries.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # preflight
    p_pre = sub.add_parser("preflight", help="Inspect Python, CodeDAG, Git, agents, REVIEW.md, and skills.")
    p_pre.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_pre.add_argument("--skills-root", help="Optional override directory for installed skills.")
    p_pre.add_argument("--dimensions", help="Optional comma-separated built-in dimension IDs to verify.")
    p_pre.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_pre.set_defaults(func=cmd_preflight)

    preset_choices = sorted(config.load_presets()["presets"].keys())

    # plan
    p_plan = sub.add_parser("plan", help="Validate configuration and preview expanded workflow plan.")
    p_plan.add_argument("--config", type=Path, help="Path to JSON configuration draft.")
    p_plan.add_argument("--preset", choices=preset_choices, help="Initialize from a built-in preset (may combine with --save to export an editable draft template).")
    p_plan.add_argument("--blank", action="store_true", help="Initialize a blank editable draft template without a preset (may combine with --save).")
    p_plan.add_argument("--from", dest="from_workflow", type=Path, help="Initialize from an existing workflow snapshot.")
    p_plan.add_argument("--resume", type=Path, help="Optional JSON resume configuration.")
    p_plan.add_argument("--target", help="Convenience single-target scope override when initializing.")
    p_plan.add_argument("--verification", help="Convenience verification boundary override.")
    p_plan.add_argument("--record-file-prefix", help="Convenience record_file_prefix override.")
    p_plan.add_argument("--save", type=Path, help="Save expanded canonical configuration JSON to this path.")
    p_plan.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_plan.add_argument("--skills-root", help="Optional override directory for installed skills.")
    p_plan.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_plan.set_defaults(func=cmd_plan)

    # render
    p_ren = sub.add_parser("render", help="Render a deterministic CodeDAG workflow YAML.")
    p_ren.add_argument("--config", type=Path, help="Path to confirmed JSON configuration.")
    p_ren.add_argument("--preset", choices=preset_choices, help="Render directly from a built-in preset.")
    p_ren.add_argument("--from", dest="from_workflow", type=Path, help="Rebuild from an existing workflow snapshot.")
    p_ren.add_argument("--resume", type=Path, help="Optional JSON resume configuration.")
    p_ren.add_argument("--target", help="Convenience single-target scope override.")
    p_ren.add_argument("--verification", help="Convenience verification boundary override.")
    p_ren.add_argument("--record-file-prefix", help="Convenience record_file_prefix override.")
    p_ren.add_argument("--output", "-o", type=Path, help="Destination YAML file path.")
    p_ren.add_argument("--validate", action="store_true", help="Run `cdg dag validate` after writing output.")
    p_ren.add_argument("--summary", action="store_true", help="Print structured summary after rendering.")
    p_ren.add_argument("--portable", action="store_true", help="Use portable `~/.agents/skills` paths while still validating real source templates and skills.")
    p_ren.add_argument("--inline-context", action="store_true", help="Embed per-node JSON context inline via heredoc instead of writing an external context bundle file.")
    p_ren.add_argument("--allow-existing-records", action="store_true", help="Allow rendering even when derived record paths already exist.")
    p_ren.add_argument("--python", help="Explicit Python 3.9+ command to embed into generated node commands.")
    p_ren.add_argument("--header-note", help="Optional extra header comment line.")
    p_ren.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_ren.add_argument("--skills-root", help="Optional override directory for installed skills.")
    p_ren.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_ren.set_defaults(func=cmd_render)

    # dispatch
    p_disp = sub.add_parser("dispatch", help="Prepare node execution tasks and isolated operation prompts.")
    p_disp.add_argument("--context-stdin", action="store_true", help="Read self-contained JSON context from stdin.")
    p_disp.add_argument("--context-file", type=Path, help="Read single-node JSON context or workflow context bundle from a file.")
    p_disp.add_argument("--task-id", type=int, help="Task ID to select when --context-file points to a workflow context bundle.")
    p_disp.add_argument("--write-noop", action="store_true", help="Write compliant no-op remediation group immediately when no items remain active.")
    p_disp.add_argument("--temp-dir", type=Path, help="Optional temporary directory outside the repository root.")
    p_disp.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_disp.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_disp.set_defaults(func=cmd_dispatch)

    # record
    p_rec = sub.add_parser("record", help="Validate operation results and commit one official record group.")
    p_rec.add_argument("--batch", type=Path, help="Manifest JSON produced by dispatch.")
    p_rec.add_argument("--input", type=Path, help="Single-unit initial review result file to commit directly without dispatch.")
    p_rec.add_argument("--context-stdin", action="store_true", help="Read single-unit JSON context from stdin (with --input).")
    p_rec.add_argument("--context-file", type=Path, help="Read single-node JSON context or workflow context bundle from a file (with --input).")
    p_rec.add_argument("--task-id", type=int, help="Task ID to select when --context-file points to a workflow context bundle.")
    p_rec.add_argument("--cleanup-input", action="store_true", help="Remove --input after commit when it resides strictly in a system temporary directory.")
    p_rec.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_rec.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_rec.set_defaults(func=cmd_record)

    # summary
    p_sum = sub.add_parser("summary", help="Summarize workflow execution records and convergence status.")
    p_sum.add_argument("--workflow", type=Path, required=True, help="Workflow YAML containing the config snapshot.")
    p_sum.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Target repository root.")
    p_sum.add_argument("--json", action="store_true", help="Emit compact UTF-8 JSON.")
    p_sum.set_defaults(func=cmd_summary)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except config.AutoReviewError as exc:
        if getattr(args, "json", False):
            print(json.dumps(exc.to_dict(), ensure_ascii=False))
        else:
            print(f"ERROR [{exc.code}]: {exc.message}", file=sys.stderr)
            if exc.details:
                print(json.dumps(exc.details, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
