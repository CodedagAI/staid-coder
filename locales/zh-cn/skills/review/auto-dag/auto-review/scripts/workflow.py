"""Review unit expansion, task graph derivation, overrides, and resume planning."""

from __future__ import annotations

import copy
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import config
import states

SLUG_CLEAN_PATTERN = re.compile(r"[^a-z0-9-]+")


def _slugify(value: str) -> str:
    slug = SLUG_CLEAN_PATTERN.sub("-", value.lower().replace("+", "-")).strip("-")
    return slug or "group"


def _exec_spec_key(spec: dict[str, Any]) -> tuple[Any, ...]:
    return (
        spec.get("agent", "default"),
        spec.get("mode"),
        spec.get("model"),
        spec.get("effort"),
    )


def _format_agent_suffix(exec_spec: dict[str, Any], language: str) -> str:
    agent = exec_spec.get("agent")
    if not agent or agent == "default":
        return ""
    model = exec_spec.get("model")
    label = f"{agent}/{model}" if model else agent
    return f" [{label}]"


def _select_initial_exec_spec(
    base_spec: dict[str, Any],
    *,
    round_num: int,
    run_count: int,
    rem_agents: list[dict[str, Any]],
) -> dict[str, Any]:
    """Rotate single-run initial review across rounds in lockstep with multi-agent remediation."""
    if run_count != 1 or len(rem_agents) < 2:
        return copy.deepcopy(base_spec)
    base_key = _exec_spec_key(base_spec)
    idx: int | None = None
    for i, spec in enumerate(rem_agents):
        if _exec_spec_key(spec) == base_key:
            idx = i
            break
    if idx is None and base_spec.get("agent") not in (None, "default"):
        matches = [
            i for i, spec in enumerate(rem_agents) if spec.get("agent") == base_spec["agent"]
        ]
        if len(matches) == 1:
            idx = matches[0]
    if idx is None:
        return copy.deepcopy(base_spec)
    slot = (idx + round_num - 1) % len(rem_agents)
    if slot == idx:
        return copy.deepcopy(base_spec)
    return copy.deepcopy(rem_agents[slot])


def derive_master_record_path(
    prefix: str,
    round_num: int,
    chain_id: str,
    *,
    is_multi_chain: bool,
) -> str:
    if is_multi_chain:
        return f"{prefix}-{chain_id}-r{round_num}.md"
    return f"{prefix}-r{round_num}.md"


def derive_shard_record_path(master_path: str, group_id: str) -> str:
    base = master_path[:-3] if master_path.endswith(".md") else master_path
    return f"{base}-{group_id}.md"


def _merge_target_basis(
    global_basis: list[dict[str, Any]],
    target_basis: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[str, ...] | None, str | None]] = set()
    for item in [*global_basis, *target_basis]:
        key = (
            item["path"],
            tuple(item["for"]) if item.get("for") is not None else None,
            item.get("note"),
        )
        if key not in seen:
            seen.add(key)
            merged.append(copy.deepcopy(item))
    return merged


def _build_chains(norm: dict[str, Any]) -> list[dict[str, Any]]:
    targets = norm["targets"]
    chain_by = norm["remediation"]["chain_by"]
    if chain_by == "shared" or len(targets) == 1:
        chain_id = "shared" if chain_by == "shared" else targets[0]["id"]
        return [{"chain_id": chain_id, "targets": targets}]
    return [{"chain_id": t["id"], "targets": [t]} for t in targets]


def _expand_chain_initial_units(
    norm: dict[str, Any],
    chain: dict[str, Any],
    *,
    is_multi_chain: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Expand orthogonal review units and group them into initial review nodes."""
    runs = norm["initial"]["runs"]
    node_by = norm["initial"]["node_by"]
    chain_targets = chain["targets"]

    units: list[dict[str, Any]] = []
    for target in chain_targets:
        merged_basis = _merge_target_basis(norm["basis"], target["basis"])
        dim_groups = target["dimension_groups"]
        if not dim_groups:
            if "dimension" in node_by:
                raise config.AutoReviewError(
                    f"Target '{target['id']}' uses general holistic review (dimensions=[]), "
                    "which cannot be grouped by 'dimension' in initial.node_by. Remove 'dimension' from initial.node_by.",
                    code="general_review_cannot_split_by_dimension",
                    details={"target": target["id"], "node_by": node_by},
                )
            for run_idx, run_spec in enumerate(runs, start=1):
                unit_parts: list[str] = []
                if not target.get("implicit_id") and not is_multi_chain:
                    unit_parts.append(target["id"])
                unit_parts.append("general")
                if len(runs) > 1:
                    unit_parts.append(f"run{run_idx}")
                unit_id = "-".join(unit_parts)
                units.append(
                    {
                        "unit_id": unit_id,
                        "target_id": target["id"],
                        "target_implicit_id": target.get("implicit_id", False),
                        "target_scope": target["scope"],
                        "dimension_group_id": "general",
                        "dimension_group_slug": "general",
                        "joint": False,
                        "is_general": True,
                        "dimensions": [],
                        "dimension_ids": [],
                        "run_index": run_idx,
                        "exec_spec": copy.deepcopy(run_spec),
                        "basis": merged_basis,
                    }
                )
            continue

        for dim_group in dim_groups:
            for run_idx, run_spec in enumerate(runs, start=1):
                unit_parts = []
                if not target.get("implicit_id") and not is_multi_chain:
                    unit_parts.append(target["id"])
                unit_parts.append(_slugify(dim_group["group_id"]))
                if len(runs) > 1:
                    unit_parts.append(f"run{run_idx}")
                unit_id = "-".join(unit_parts)
                units.append(
                    {
                        "unit_id": unit_id,
                        "target_id": target["id"],
                        "target_implicit_id": target.get("implicit_id", False),
                        "target_scope": target["scope"],
                        "dimension_group_id": dim_group["group_id"],
                        "dimension_group_slug": _slugify(dim_group["group_id"]),
                        "joint": dim_group["joint"],
                        "is_general": False,
                        "dimensions": copy.deepcopy(dim_group["dimensions"]),
                        "dimension_ids": [d["id"] for d in dim_group["dimensions"]],
                        "run_index": run_idx,
                        "exec_spec": copy.deepcopy(run_spec),
                        "basis": merged_basis,
                    }
                )

    # Group units according to initial.node_by while preserving stable declaration order.
    grouped_map: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    group_order: list[tuple[Any, ...]] = []
    for u in units:
        key_parts: list[Any] = []
        label_parts: list[str] = []
        for axis in node_by:
            if axis == "target":
                key_parts.append(("target", u["target_id"]))
                if len(chain_targets) > 1 or not (is_multi_chain or u["target_implicit_id"]):
                    label_parts.append(u["target_id"])
            elif axis == "dimension":
                key_parts.append(("dimension", u["dimension_group_id"]))
                label_parts.append(u["dimension_group_slug"])
            elif axis == "run":
                key_parts.append(("run", u["run_index"]))
                label_parts.append(f"run{u['run_index']}")
        gkey = tuple(key_parts)
        if gkey not in grouped_map:
            grouped_map[gkey] = []
            group_order.append(gkey)
        grouped_map[gkey].append(u)

    groups: list[dict[str, Any]] = []
    used_group_ids: set[str] = set()
    for gidx, gkey in enumerate(group_order, start=1):
        g_units = grouped_map[gkey]
        # Check execution spec compatibility within the same CodeDAG node.
        distinct_specs = {_exec_spec_key(u["exec_spec"]) for u in g_units}
        if len(distinct_specs) > 1:
            split_count = len(group_order) * len(runs)
            raise config.AutoReviewError(
                f"Initial review node grouping (node_by={node_by}) places units with incompatible "
                f"execution configs into the same node. Add 'run' to initial.node_by so each run "
                f"gets its own node (yielding {split_count} initial node(s) per round in chain '{chain['chain_id']}').",
                code="incompatible_node_exec",
                details={
                    "chain": chain["chain_id"],
                    "node_by": node_by,
                    "suggested_node_by": [*node_by, "run"],
                    "initial_nodes_after_split": split_count,
                },
            )

        # Build stable group_id matching specification examples.
        parts: list[str] = []
        for axis_name, axis_val in gkey:
            if axis_name == "target":
                if len(chain_targets) > 1 or (not is_multi_chain and not g_units[0]["target_implicit_id"]):
                    parts.append(str(axis_val))
            elif axis_name == "dimension":
                parts.append(_slugify(str(axis_val)))
            elif axis_name == "run":
                parts.append(f"run{axis_val}")
        raw_gid = "-".join(parts) if parts else f"group{gidx}"
        gid = raw_gid
        suffix = 2
        while gid in used_group_ids:
            gid = f"{raw_gid}-{suffix}"
            suffix += 1
        used_group_ids.add(gid)

        groups.append(
            {
                "group_id": gid,
                "exec_spec": copy.deepcopy(g_units[0]["exec_spec"]),
                "units": g_units,
                "targets": list(dict.fromkeys(u["target_id"] for u in g_units)),
                "dimension_groups": list(dict.fromkeys(u["dimension_group_id"] for u in g_units)),
                "runs": list(dict.fromkeys(u["run_index"] for u in g_units)),
            }
        )

    return units, groups


def _parse_resume_spec(
    raw_resume: dict[str, Any] | None,
    chains: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if raw_resume is None:
        return None
    if not isinstance(raw_resume, dict):
        raise config.AutoReviewError("Resume configuration must be a JSON object.", code="invalid_resume")

    allowed_root = {"source_workflow", "base_ref", "entries", "chain", "mode", "round", "from_round", "completed_groups", "next_pass", "extra_passes", "total_passes"}
    unknown = sorted(set(raw_resume.keys()) - allowed_root)
    if unknown:
        raise config.AutoReviewError(
            f"Unknown field(s) in resume config: {', '.join(unknown)}.",
            code="invalid_resume",
        )

    chain_ids = [c["chain_id"] for c in chains]
    entries_raw = raw_resume.get("entries")
    if entries_raw is None:
        # Shorthand single-entry resume config.
        single_entry = {
            k: v
            for k, v in raw_resume.items()
            if k not in ("source_workflow", "base_ref", "entries")
        }
        if not single_entry:
            raise config.AutoReviewError(
                "Resume configuration must specify 'entries' or a single resume mode.",
                code="invalid_resume",
            )
        if "chain" not in single_entry:
            if len(chain_ids) == 1:
                single_entry["chain"] = chain_ids[0]
            else:
                raise config.AutoReviewError(
                    "Multi-chain resume must specify 'chain' or 'entries'.",
                    code="invalid_resume",
                )
        entries_raw = [single_entry]

    if not isinstance(entries_raw, list) or not entries_raw:
        raise config.AutoReviewError("resume.entries must be a non-empty list.", code="invalid_resume")

    by_chain: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(entries_raw):
        if not isinstance(entry, dict):
            raise config.AutoReviewError(f"resume.entries[{idx}] must be an object.", code="invalid_resume")
        cid = entry.get("chain") or (chain_ids[0] if len(chain_ids) == 1 else None)
        if cid not in chain_ids:
            raise config.AutoReviewError(
                f"resume.entries[{idx}].chain {cid!r} not found in workflow chains {chain_ids}.",
                code="invalid_resume",
            )
        if cid in by_chain:
            raise config.AutoReviewError(
                f"Duplicate resume entry for chain {cid!r}.", code="invalid_resume"
            )
        mode = entry.get("mode")
        if mode not in ("initial_partial", "remediation", "next_round"):
            raise config.AutoReviewError(
                f"resume.entries[{idx}].mode must be 'initial_partial', 'remediation', or 'next_round'.",
                code="invalid_resume",
            )
        clean_entry: dict[str, Any] = {"chain": cid, "mode": mode}
        if mode == "initial_partial":
            rnd = entry.get("round")
            completed = entry.get("completed_groups")
            if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 1:
                raise config.AutoReviewError(
                    "initial_partial resume requires integer 'round' >= 1.", code="invalid_resume"
                )
            if not isinstance(completed, list) or not completed or any(
                not isinstance(g, str) or not g.strip() for g in completed
            ):
                raise config.AutoReviewError(
                    "initial_partial resume requires non-empty string list 'completed_groups'.",
                    code="invalid_resume",
                )
            clean_entry["round"] = rnd
            clean_entry["completed_groups"] = [g.strip() for g in completed]
        elif mode == "remediation":
            rnd = entry.get("round")
            if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 1:
                raise config.AutoReviewError(
                    "remediation resume requires integer 'round' >= 1.", code="invalid_resume"
                )
            clean_entry["round"] = rnd
            for int_key in ("next_pass", "extra_passes", "total_passes"):
                if entry.get(int_key) is not None:
                    val = entry[int_key]
                    min_val = 0 if int_key == "extra_passes" else 1
                    if not isinstance(val, int) or isinstance(val, bool) or val < min_val:
                        raise config.AutoReviewError(
                            f"resume.{int_key} must be an integer >= {min_val}.",
                            code="invalid_resume",
                        )
                    clean_entry[int_key] = val
        elif mode == "next_round":
            fr = entry.get("from_round") or entry.get("round")
            if not isinstance(fr, int) or isinstance(fr, bool) or fr < 2:
                raise config.AutoReviewError(
                    "next_round resume requires integer 'from_round' >= 2.", code="invalid_resume"
                )
            clean_entry["from_round"] = fr
        by_chain[cid] = clean_entry

    return {
        "source_workflow": raw_resume.get("source_workflow"),
        "base_ref": raw_resume.get("base_ref"),
        "by_chain": by_chain,
    }


def _file_readable_in_baseline(repo_root: Path | None, rel_path: str, base_ref: str | None) -> bool:
    if repo_root is None:
        return True
    if (repo_root / rel_path).is_file():
        return True
    if base_ref:
        proc = subprocess.run(
            ["git", "cat-file", "-e", f"{base_ref}:{rel_path}"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return True
    return False


def _override_matches(match: dict[str, Any], task: dict[str, Any]) -> bool:
    if "role" in match and task["role"] != match["role"]:
        return False
    if "agent" in match and task["exec_spec"].get("agent", "default") != match["agent"]:
        return False
    if "round" in match and task["round"] != match["round"]:
        return False
    if "chain" in match and task["chain"] != match["chain"]:
        return False
    if "target" in match:
        if match["target"] not in task.get("targets", []):
            return False
    if "dimension_group" in match:
        if task["role"] != "initial":
            return False
        if match["dimension_group"] not in task.get("dimension_groups", []):
            return False
    if "run" in match:
        if task["role"] != "initial":
            return False
        if match["run"] not in task.get("runs", []):
            return False
    if "pass" in match:
        if task["role"] != "remediation":
            return False
        if match["pass"] == "last":
            if not task.get("is_last_pass"):
                return False
        elif task.get("pass_num") != match["pass"]:
            return False
    return True


def apply_overrides(
    tasks: list[dict[str, Any]],
    overrides: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Apply overrides to expanded tasks, checking conflicts and zero-hit warnings."""
    hits: list[dict[str, Any]] = []
    warnings: list[str] = []
    assigned_fields: dict[int, dict[str, tuple[Any, int]]] = {t["id"]: {} for t in tasks}

    for rule_idx, rule in enumerate(overrides):
        matched_ids: list[int] = []
        for task in tasks:
            if not _override_matches(rule["match"], task):
                continue
            matched_ids.append(task["id"])
            tid = task["id"]
            for field, value in rule.get("set", {}).items():
                if field in assigned_fields[tid]:
                    prev_val, prev_idx = assigned_fields[tid][field]
                    if prev_val != value:
                        raise config.AutoReviewError(
                            f"Override conflict on task {tid} field '{field}': "
                            f"overrides[{prev_idx}] sets {prev_val!r}, overrides[{rule_idx}] sets {value!r}.",
                            code="override_conflict",
                            details={
                                "task_id": tid,
                                "field": field,
                                "rules": [prev_idx, rule_idx],
                            },
                        )
                assigned_fields[tid][field] = (value, rule_idx)
                if field == "autoAccepted":
                    task["autoAccepted"] = value
                else:
                    task["exec_spec"][field] = value
            if "append_node_instructions" in rule:
                task.setdefault("appended_node_instructions", []).append(
                    rule["append_node_instructions"]
                )

        hit_entry: dict[str, Any] = {
            "rule_index": rule_idx,
            "match": rule["match"],
            "task_ids": matched_ids,
        }
        if "set" in rule:
            hit_entry["set"] = rule["set"]
        if "append_node_instructions" in rule:
            hit_entry["append_node_instructions"] = rule["append_node_instructions"]
        hits.append(hit_entry)
        if not matched_ids:
            warnings.append(
                f"overrides[{rule_idx}] (match={rule['match']}) matched 0 tasks."
            )

    return hits, warnings


def _workspace_path_keys(raw: str, base_dir: Path | None) -> set[str]:
    cleaned = raw.rstrip("/") or "/"
    p = Path(raw).expanduser()
    if not p.is_absolute():
        if base_dir is None:
            return {cleaned}
        p = base_dir / p
    keys = {os.path.normpath(str(p))}
    try:
        keys.add(str(p.resolve()))
    except Exception:
        pass
    return keys


def _compute_workspace_availability(
    norm: dict[str, Any],
    codedag_info: dict[str, Any] | None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    registered = (codedag_info or {}).get("registered_workspaces") or []
    primary_raw = (codedag_info or {}).get("primary_workdir")
    base_dir: Path | None = None
    if primary_raw:
        base_dir = Path(primary_raw).expanduser()
    elif repo_root is not None:
        base_dir = Path(repo_root).expanduser()
    elif registered:
        base_dir = Path(registered[0]).expanduser()

    excluded_raw = norm["workflow"].get("excludeWorkspaces") or []
    excluded_norm: set[str] = set()
    for e in excluded_raw:
        excluded_norm.update(_workspace_path_keys(e, base_dir))

    available: list[str] = []
    for ws in registered:
        ws_keys = _workspace_path_keys(ws, base_dir)
        ws_keys.add(ws.rstrip("/") or "/")
        if ws_keys & excluded_norm:
            continue
        available.append(ws)

    return {
        "registered_workspaces": registered,
        "excluded_workspaces": excluded_raw,
        "available_workspaces": available,
        "available_workspace_count": len(available),
        "codedag_initialized": bool((codedag_info or {}).get("initialized")),
    }


def expand_workflow_plan(
    norm: dict[str, Any],
    *,
    skill_dir: Path = config.SKILL_DIR,
    skills_root_override: str | None = None,
    portable: bool = False,
    repo_root: Path | None = None,
    resume_spec: dict[str, Any] | None = None,
    codedag_info: dict[str, Any] | None = None,
    strict_existing_conflict: bool = False,
) -> dict[str, Any]:
    """Expand normalized config into a deterministic task plan, paths, and diagnostics."""
    messages = config.load_messages(skill_dir)
    dims_asset = config.load_dimensions(skill_dir)
    skills_info = config.resolve_atomic_skills(
        skill_dir, skills_root_override, portable=portable
    )

    # Verify selected built-in dimension skills exist in source/installation.
    used_builtin_dims: set[str] = set()
    for target in norm["targets"]:
        for grp in target["dimension_groups"]:
            for d in grp["dimensions"]:
                if d["kind"] == "builtin":
                    used_builtin_dims.add(d["id"])
    missing_skills: list[str] = []
    for dim_id in sorted(used_builtin_dims):
        entry = skills_info["atomic"][dim_id]
        if not entry["exists"]:
            missing_skills.append(f"{entry['skill']} ({entry['path']})")
    if missing_skills:
        raise config.AutoReviewError(
            f"Missing required built-in review skill(s) for selected dimensions: {', '.join(missing_skills)}.",
            code="missing_atomic_skill",
            details={"missing_skills": missing_skills},
        )

    chains = _build_chains(norm)
    is_multi_chain = len(chains) > 1
    parsed_resume = _parse_resume_spec(resume_spec, chains)

    effective_workflow = copy.deepcopy(norm["workflow"])
    if parsed_resume and parsed_resume.get("base_ref"):
        effective_workflow["baseRef"] = parsed_resume["base_ref"]

    warnings: list[str] = []
    concurrency_warnings: list[dict[str, Any]] = []

    # Shared-workspace multi-chain concurrency protection.
    shared_ws_multi_chain = (
        effective_workflow.get("executionMode") == "shared-workspace" and is_multi_chain
    )
    if shared_ws_multi_chain:
        if effective_workflow.get("maxConcurrency", 1) > 1:
            raise config.AutoReviewError(
                "shared-workspace with multiple independent remediation chains requires maxConcurrency=1 "
                "so one chain's fixes do not race with another chain's read-only verification. "
                "Set workflow.maxConcurrency to 1 or switch workflow.executionMode to 'isolated-branches'.",
                code="shared_workspace_concurrency_conflict",
            )
        effective_workflow["maxConcurrency"] = 1
        warnings.append(
            "shared-workspace with multiple independent remediation chains sets effective maxConcurrency=1; "
            "switch to 'isolated-branches' to run chains concurrently."
        )

    timing = norm["remediation"]["timing"]
    default_passes = norm["remediation"]["depth"] if timing == "consensus" else 1
    rem_agents = norm["remediation"]["agents"]
    prefix = norm["record_file_prefix"]
    rounds = norm["rounds"]

    tasks: list[dict[str, Any]] = []
    next_id = 1
    all_record_paths: list[str] = []
    retained_paths: set[str] = set()
    artifacts: list[dict[str, Any]] = []
    total_units = 0
    max_parallel_per_chain: dict[str, int] = {}

    resume_snapshot_entries: list[dict[str, Any]] = []

    for chain in chains:
        chain_id = chain["chain_id"]
        chain_units, initial_groups = _expand_chain_initial_units(
            norm, chain, is_multi_chain=is_multi_chain
        )
        total_units += len(chain_units)
        chain_resume = parsed_resume["by_chain"].get(chain_id) if parsed_resume else None
        chain_target_ids = [t["id"] for t in chain["targets"]]

        # Build chain-level mappings embedded into remediation self-contained contexts.
        dim_standards: dict[str, dict[str, Any]] = {}
        target_map: dict[str, dict[str, Any]] = {}
        for t in chain["targets"]:
            t_basis = _merge_target_basis(norm["basis"], t["basis"])
            t_dims: list[str] = []
            for grp in t["dimension_groups"]:
                for d in grp["dimensions"]:
                    t_dims.append(d["id"])
                    if d["kind"] == "builtin":
                        dim_standards[d["id"]] = {
                            "kind": "builtin",
                            "id": d["id"],
                            "name": dims_asset["dimensions"][d["id"]]["name"],
                            "skill": dims_asset["dimensions"][d["id"]]["skill"],
                            "skill_path": skills_info["atomic"][d["id"]]["path"],
                        }
                    else:
                        custom_std: dict[str, Any] = {
                            "kind": "custom",
                            "id": d["id"],
                            "name": d["name"],
                        }
                        if d.get("criteria"):
                            custom_std["criteria"] = d["criteria"]
                        dim_standards[d["id"]] = custom_std
            target_map[t["id"]] = {
                "id": t["id"],
                "implicit_id": t.get("implicit_id", False),
                "scope": t["scope"],
                "basis": t_basis,
                "dimensions": t_dims,
            }

        prev_round_tail: int | None = None
        chain_max_parallel = 1

        start_round = 1
        if chain_resume and chain_resume["mode"] == "next_round":
            start_round = chain_resume["from_round"]
            if start_round > rounds:
                raise config.AutoReviewError(
                    f"Resume from_round={start_round} exceeds configured rounds={rounds} for chain '{chain_id}'.",
                    code="invalid_resume",
                )
            completed_rounds = list(range(1, start_round))
            for cr in completed_rounds:
                cr_master = derive_master_record_path(
                    prefix, cr, chain_id, is_multi_chain=is_multi_chain
                )
                retained_paths.add(cr_master)
                artifacts.append(
                    {
                        "chain": chain_id,
                        "round": cr,
                        "master_record": cr_master,
                        "shard_records": [],
                        "expected_passes": default_passes,
                        "timing": timing,
                        "blocking": norm["blocking"],
                        "retained_from_resume": True,
                    }
                )
            resume_snapshot_entries.append(
                {
                    "chain": chain_id,
                    "mode": "next_round",
                    "from_round": start_round,
                    "completed_rounds": completed_rounds,
                }
            )
        elif chain_resume and chain_resume["mode"] in ("initial_partial", "remediation"):
            start_round = chain_resume["round"]
            if start_round > rounds:
                raise config.AutoReviewError(
                    f"Resume round={start_round} exceeds configured rounds={rounds} for chain '{chain_id}'.",
                    code="invalid_resume",
                )
            for cr in range(1, start_round):
                cr_master = derive_master_record_path(
                    prefix, cr, chain_id, is_multi_chain=is_multi_chain
                )
                retained_paths.add(cr_master)
                artifacts.append(
                    {
                        "chain": chain_id,
                        "round": cr,
                        "master_record": cr_master,
                        "shard_records": [],
                        "expected_passes": default_passes,
                        "timing": timing,
                        "blocking": norm["blocking"],
                        "retained_from_resume": True,
                    }
                )

        for r in range(start_round, rounds + 1):
            master_record = derive_master_record_path(
                prefix, r, chain_id, is_multi_chain=is_multi_chain
            )
            all_record_paths.append(master_record)
            multi_initial = len(initial_groups) > 1
            shard_records_all = (
                [derive_shard_record_path(master_record, g["group_id"]) for g in initial_groups]
                if multi_initial
                else []
            )
            all_record_paths.extend(shard_records_all)

            is_resume_round = (
                chain_resume is not None
                and chain_resume["mode"] in ("initial_partial", "remediation")
                and r == chain_resume["round"]
            )

            prev_id: int | None = prev_round_tail
            pass_start = 1
            pass_end = default_passes

            if is_resume_round and chain_resume["mode"] == "remediation":
                retained_paths.add(master_record)
                retained_paths.update(shard_records_all)
                if not _file_readable_in_baseline(
                    repo_root, master_record, effective_workflow.get("baseRef")
                ):
                    raise config.AutoReviewError(
                        f"Remediation resume requires existing master record '{master_record}' to be readable in baseline.",
                        code="resume_artifact_missing",
                        details={"file": master_record},
                    )
                if chain_resume.get("next_pass") is not None:
                    pass_start = chain_resume["next_pass"]
                else:
                    # Inspect master record to infer next_pass from last complete group.
                    import records as records_mod

                    if repo_root is None or not (repo_root / master_record).is_file():
                        raise config.AutoReviewError(
                            f"Cannot infer next_pass without readable '{master_record}'; pass next_pass explicitly.",
                            code="resume_artifact_missing",
                            details={"file": master_record},
                        )
                    parsed_rec = records_mod.parse_and_validate_record(
                        (repo_root / master_record).read_text(encoding="utf-8"),
                        blocking_threshold=norm["blocking"],
                        timing=timing,
                        record_path=master_record,
                    )
                    pass_start = parsed_rec["last_complete_pass"] + 1

                if chain_resume.get("total_passes") is not None:
                    pass_end = chain_resume["total_passes"]
                else:
                    pass_end = default_passes + chain_resume.get("extra_passes", 0)
                if pass_start > pass_end:
                    raise config.AutoReviewError(
                        f"Remediation resume has next_pass={pass_start} > total_passes={pass_end}; "
                        "specify extra_passes or total_passes to append more remediation passes.",
                        code="invalid_resume",
                    )
                resume_snapshot_entries.append(
                    {
                        "chain": chain_id,
                        "mode": "remediation",
                        "round": r,
                        "master_record": master_record,
                        "next_pass": pass_start,
                        "total_passes": pass_end,
                    }
                )
            else:
                # Initial review + optional synthesis.
                completed_group_ids: set[str] = set()
                if is_resume_round and chain_resume["mode"] == "initial_partial":
                    if not multi_initial:
                        raise config.AutoReviewError(
                            f"initial_partial resume is only valid when round {r} chain '{chain_id}' has multiple initial review nodes.",
                            code="invalid_resume",
                        )
                    valid_gids = {g["group_id"]: derive_shard_record_path(master_record, g["group_id"]) for g in initial_groups}
                    path_to_gid = {p: gid for gid, p in valid_gids.items()}
                    for raw_item in chain_resume["completed_groups"]:
                        if raw_item in valid_gids:
                            gid = raw_item
                        elif raw_item in path_to_gid:
                            gid = path_to_gid[raw_item]
                        else:
                            raise config.AutoReviewError(
                                f"Unknown completed group/shard {raw_item!r} in resume config; "
                                f"expected one of {sorted(valid_gids.keys())}.",
                                code="invalid_resume",
                            )
                        completed_group_ids.add(gid)
                        shard_path = valid_gids[gid]
                        retained_paths.add(shard_path)
                        if not _file_readable_in_baseline(
                            repo_root, shard_path, effective_workflow.get("baseRef")
                        ):
                            raise config.AutoReviewError(
                                f"Retained shard record '{shard_path}' must exist and be readable in the resume baseline.",
                                code="resume_artifact_missing",
                                details={"file": shard_path, "group_id": gid},
                            )
                    if len(completed_group_ids) == len(initial_groups):
                        raise config.AutoReviewError(
                            "All initial review groups are already listed in completed_groups; "
                            "if synthesis is done use mode='remediation', or omit groups that still need to run.",
                            code="invalid_resume",
                        )
                    resume_snapshot_entries.append(
                        {
                            "chain": chain_id,
                            "mode": "initial_partial",
                            "round": r,
                            "completed_groups": sorted(completed_group_ids),
                            "retained_shard_records": [valid_gids[g] for g in sorted(completed_group_ids)],
                        }
                    )

                new_rev_ids: list[int] = []
                for g in initial_groups:
                    if g["group_id"] in completed_group_ids:
                        continue
                    tid = next_id
                    next_id += 1
                    record_out = (
                        derive_shard_record_path(master_record, g["group_id"])
                        if multi_initial
                        else master_record
                    )
                    exec_spec = _select_initial_exec_spec(
                        g["exec_spec"],
                        round_num=r,
                        run_count=len(norm["initial"]["runs"]),
                        rem_agents=rem_agents,
                    )
                    chain_suffix = f" [{chain_id}]" if is_multi_chain else ""
                    group_suffix = f" ({g['group_id']})" if multi_initial else ""
                    title_key = "initial_single" if len(g["units"]) == 1 else "initial_multi"
                    title = messages["task_titles"][title_key].format(
                        round=r,
                        chain_suffix=chain_suffix,
                        group_suffix=group_suffix,
                        agent_suffix=_format_agent_suffix(exec_spec, norm["language"]),
                        unit_count=len(g["units"]),
                    )
                    task_obj: dict[str, Any] = {
                        "id": tid,
                        "role": "initial",
                        "title": title,
                        "round": r,
                        "chain": chain_id,
                        "group_id": g["group_id"],
                        "is_master_record": not multi_initial,
                        "record_path": record_out,
                        "input_records": [],
                        "dependencies": [prev_round_tail] if prev_round_tail is not None else [],
                        "exec_spec": exec_spec,
                        "units": copy.deepcopy(g["units"]),
                        "targets": list(g["targets"]),
                        "dimension_groups": list(g["dimension_groups"]),
                        "runs": list(g["runs"]),
                        "dim_standards": dim_standards,
                        "target_map": target_map,
                    }
                    tasks.append(task_obj)
                    new_rev_ids.append(tid)

                chain_max_parallel = max(chain_max_parallel, len(new_rev_ids))

                if multi_initial:
                    synth_id = next_id
                    next_id += 1
                    synth_spec = (
                        copy.deepcopy(norm["synthesis_agent"])
                        if norm["synthesis_agent"] is not None
                        else {"agent": "default"}
                    )
                    chain_suffix = f" [{chain_id}]" if is_multi_chain else ""
                    synth_title = messages["task_titles"]["synthesis"].format(
                        round=r,
                        chain_suffix=chain_suffix,
                        agent_suffix=_format_agent_suffix(synth_spec, norm["language"]),
                        shard_count=len(shard_records_all),
                    )
                    synth_task: dict[str, Any] = {
                        "id": synth_id,
                        "role": "synthesis",
                        "title": synth_title,
                        "round": r,
                        "chain": chain_id,
                        "is_master_record": True,
                        "record_path": master_record,
                        "input_records": list(shard_records_all),
                        "dependencies": list(new_rev_ids),
                        "exec_spec": synth_spec,
                        "targets": list(chain_target_ids),
                        "dim_standards": dim_standards,
                        "target_map": target_map,
                    }
                    tasks.append(synth_task)
                    prev_id = synth_id
                else:
                    prev_id = new_rev_ids[0]

            # Remediation nodes for this round and chain.
            for p_num in range(pass_start, pass_end + 1):
                rem_id = next_id
                next_id += 1
                if rem_agents:
                    # Shift starting position by round so odd and even rounds alternate starting models.
                    rem_spec = copy.deepcopy(rem_agents[(p_num - 1 + r - 1) % len(rem_agents)])
                else:
                    rem_spec = {"agent": "default"}
                chain_suffix = f" [{chain_id}]" if is_multi_chain else ""
                if timing == "consensus":
                    rem_title = messages["task_titles"]["remediation_consensus"].format(
                        round=r,
                        pass_num=p_num,
                        total_passes=pass_end,
                        chain_suffix=chain_suffix,
                        agent_suffix=_format_agent_suffix(rem_spec, norm["language"]),
                    )
                else:
                    rem_title = messages["task_titles"]["remediation_immediate"].format(
                        round=r,
                        chain_suffix=chain_suffix,
                        agent_suffix=_format_agent_suffix(rem_spec, norm["language"]),
                    )
                rem_task: dict[str, Any] = {
                    "id": rem_id,
                    "role": "remediation",
                    "title": rem_title,
                    "round": r,
                    "chain": chain_id,
                    "pass_num": p_num,
                    "total_passes": pass_end,
                    "is_last_pass": p_num == pass_end,
                    "timing": timing,
                    "record_path": master_record,
                    "input_records": [master_record],
                    "dependencies": [prev_id] if prev_id is not None else [],
                    "exec_spec": rem_spec,
                    "targets": list(chain_target_ids),
                    "dim_standards": dim_standards,
                    "target_map": target_map,
                }
                tasks.append(rem_task)
                prev_id = rem_id

            prev_round_tail = prev_id
            artifacts.append(
                {
                    "chain": chain_id,
                    "round": r,
                    "master_record": master_record,
                    "shard_records": shard_records_all,
                    "expected_passes": pass_end,
                    "timing": timing,
                    "blocking": norm["blocking"],
                    "retained_from_resume": False,
                }
            )

        max_parallel_per_chain[chain_id] = chain_max_parallel

    # Apply overrides and refresh agent tags in titles if overrides changed agent/model.
    override_hits, override_warnings = apply_overrides(tasks, norm["overrides"])
    warnings.extend(override_warnings)
    for task in tasks:
        # Refresh title agent suffix cleanly if an override changed exec_spec.
        chain_suffix = f" [{task['chain']}]" if is_multi_chain else ""
        ag_suffix = _format_agent_suffix(task["exec_spec"], norm["language"])
        if task["role"] == "initial":
            multi_initial = not task["is_master_record"]
            group_suffix = f" ({task['group_id']})" if multi_initial else ""
            title_key = "initial_single" if len(task["units"]) == 1 else "initial_multi"
            task["title"] = messages["task_titles"][title_key].format(
                round=task["round"],
                chain_suffix=chain_suffix,
                group_suffix=group_suffix,
                agent_suffix=ag_suffix,
                unit_count=len(task["units"]),
            )
        elif task["role"] == "synthesis":
            task["title"] = messages["task_titles"]["synthesis"].format(
                round=task["round"],
                chain_suffix=chain_suffix,
                agent_suffix=ag_suffix,
                shard_count=len(task["input_records"]),
            )
        elif task["role"] == "remediation":
            if task["timing"] == "consensus":
                task["title"] = messages["task_titles"]["remediation_consensus"].format(
                    round=task["round"],
                    pass_num=task["pass_num"],
                    total_passes=task["total_passes"],
                    chain_suffix=chain_suffix,
                    agent_suffix=ag_suffix,
                )
            else:
                task["title"] = messages["task_titles"]["remediation_immediate"].format(
                    round=task["round"],
                    chain_suffix=chain_suffix,
                    agent_suffix=ag_suffix,
                )

    # Validate repository constraints (baseRef alignment, .gitignore, existing files).
    repo_check = None
    if repo_root is not None:
        repo_check = config.validate_repo_constraints(
            {**norm, "workflow": effective_workflow},
            all_record_paths,
            repo_root,
            retained_paths=retained_paths,
            strict_existing_conflict=strict_existing_conflict,
        )
        warnings.extend(repo_check["warnings"])

    max_parallel_tasks = sum(max_parallel_per_chain.values())
    ws_avail = _compute_workspace_availability(norm, codedag_info, repo_root=repo_root)
    effective_max_conc = effective_workflow.get("maxConcurrency")
    if effective_max_conc is None:
        proj_mc = (codedag_info or {}).get("project_max_concurrency")
        if proj_mc is not None:
            effective_max_conc = min(proj_mc, ws_avail["available_workspace_count"] or proj_mc)
        elif ws_avail["available_workspace_count"] > 0:
            effective_max_conc = ws_avail["available_workspace_count"]
        else:
            effective_max_conc = 1

    if effective_workflow.get("executionMode") == "isolated-branches" and max_parallel_tasks > 1:
        avail_cnt = ws_avail["available_workspace_count"]
        if ws_avail["codedag_initialized"]:
            if effective_workflow.get("maxConcurrency") is not None and effective_workflow["maxConcurrency"] > avail_cnt:
                concurrency_warnings.append(
                    {
                        "code": "concurrency_exceeds_workspaces",
                        "parallelizable_tasks": max_parallel_tasks,
                        "requested_max_concurrency": effective_workflow["maxConcurrency"],
                        "available_workspaces": avail_cnt,
                        "options": [
                            f"Lower workflow.maxConcurrency to {max(1, avail_cnt)}.",
                            f"Add more Git worktrees and re-run `cdg init` so at least {effective_workflow['maxConcurrency']} workspaces are registered.",
                        ],
                    }
                )
            elif effective_workflow.get("maxConcurrency") is None and avail_cnt <= 1:
                concurrency_warnings.append(
                    {
                        "code": "single_workspace_for_parallel_tasks",
                        "parallelizable_tasks": max_parallel_tasks,
                        "available_workspaces": avail_cnt,
                        "options": [
                            "Keep concurrency at 1 (parallel initial review tasks will run serially).",
                            f"Add Git worktrees and re-run `cdg init` (up to {max_parallel_tasks} workspaces for full parallelism).",
                        ],
                    }
                )

    if timing == "immediate" and rounds == 1:
        warnings.append(
            "Immediate fix with rounds=1 modifies code without a same-round fix review or subsequent fresh-session re-review; "
            "the summary will report those changes as 'fixed' separately from independently verified 'resolved' items."
        )

    initial_parallel_nodes = max(1, min(max_parallel_tasks, effective_max_conc))
    remediation_parallel_nodes = max(1, min(len(chains), effective_max_conc))
    machine_info = None if portable else config.probe_machine_resources()
    recommended_subagent = (
        config.DEFAULT_SUBAGENT_CONCURRENCY
        if portable
        else machine_info["recommended_subagent_concurrency"]
    )
    effective_subagent = (
        norm["subagent_concurrency"]
        if norm.get("subagent_concurrency") is not None
        else config.DEFAULT_SUBAGENT_CONCURRENCY
    )
    initial_node_subagent = config.split_subagent_concurrency(
        effective_subagent, initial_parallel_nodes
    )
    remediation_node_subagent = config.split_subagent_concurrency(
        effective_subagent, remediation_parallel_nodes
    )

    severity_scopes = states.compute_severity_scopes(norm["blocking"])
    return {
        "normalized_config": norm,
        "effective_workflow": effective_workflow,
        "chains": [c["chain_id"] for c in chains],
        "is_multi_chain": is_multi_chain,
        "tasks": tasks,
        "task_count": len(tasks),
        "initial_unit_count": total_units,
        "max_parallel_tasks": max_parallel_tasks,
        "effective_max_concurrency": effective_max_conc,
        "effective_subagent_concurrency": effective_subagent,
        "initial_node_subagent_concurrency": initial_node_subagent,
        "remediation_node_subagent_concurrency": remediation_node_subagent,
        "recommended_subagent_concurrency": recommended_subagent,
        "machine": machine_info,
        "workspace_availability": ws_avail,
        "concurrency_warnings": concurrency_warnings,
        "severity_scopes": severity_scopes,
        "override_hits": override_hits,
        "artifacts": artifacts,
        "record_paths": all_record_paths,
        "retained_paths": sorted(retained_paths),
        "skills": skills_info,
        "warnings": warnings,
        "resume": (
            {
                "source_workflow": parsed_resume.get("source_workflow"),
                "base_ref": parsed_resume.get("base_ref"),
                "entries": resume_snapshot_entries,
            }
            if parsed_resume
            else None
        ),
    }
