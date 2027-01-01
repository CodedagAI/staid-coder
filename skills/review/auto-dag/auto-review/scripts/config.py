"""Configuration loading, normalization, validation, and environment preflight."""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import states

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_DIR / "assets"

SCHEMA_VERSION = 1
PROTOCOL_VERSION = 1
DEFAULT_SUBAGENT_CONCURRENCY = 4

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
VALID_AGENTS = frozenset({"claude", "codex", "default"})
VALID_NODE_BY = frozenset({"target", "dimension", "run"})
VALID_CHAIN_BY = frozenset({"shared", "target"})
VALID_TIMING = frozenset({"consensus", "immediate"})
VALID_EXECUTION_MODES = frozenset({"isolated-branches", "shared-workspace"})
VALID_AUTO_ACCEPTED = frozenset({"always", "done", "none"})
VALID_ROLES = frozenset({"initial", "synthesis", "remediation"})

ALLOWED_TOP_KEYS = frozenset(
    {
        "preset",
        "scope",
        "targets",
        "basis",
        "dimensions",
        "rounds",
        "initial",
        "synthesis_agent",
        "remediation",
        "blocking",
        "verification",
        "record_file_prefix",
        "subagent_concurrency",
        "workflow",
        "overrides",
        "language",
    }
)
ALLOWED_TARGET_KEYS = frozenset({"id", "scope", "basis", "dimensions"})
ALLOWED_BASIS_KEYS = frozenset({"path", "for", "note"})
ALLOWED_CUSTOM_DIM_KEYS = frozenset({"id", "name", "criteria"})
ALLOWED_INITIAL_KEYS = frozenset({"runs", "node_by"})
ALLOWED_REMEDIATION_KEYS = frozenset({"chain_by", "timing", "depth", "agents"})
ALLOWED_EXEC_KEYS = frozenset({"agent", "mode", "model", "effort"})
ALLOWED_WORKFLOW_KEYS = frozenset(
    {
        "executionMode",
        "baseRef",
        "maxConcurrency",
        "taskAutoAccepted",
        "dagAutoAccepted",
        "excludeWorkspaces",
        "mergeConflictAgent",
    }
)
ALLOWED_OVERRIDE_KEYS = frozenset({"match", "set", "append_node_instructions"})
ALLOWED_OVERRIDE_MATCH_KEYS = frozenset(
    {"role", "round", "target", "dimension_group", "run", "chain", "pass", "agent"}
)
ALLOWED_OVERRIDE_SET_KEYS = frozenset({"agent", "mode", "model", "effort", "autoAccepted"})

SKIP_SCAN_DIRS = frozenset(
    {".git", ".codedag", "node_modules", "dist", "build", ".venv", "venv", "__pycache__", ".tox"}
)


class AutoReviewError(Exception):
    """Structured error carrying reason and optional location/suggestion details."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"ok": False, "error": self.message, "code": self.code}
        if self.details:
            payload.update(self.details)
        return payload


def load_json_asset(filename: str, skill_dir: Path = SKILL_DIR) -> dict[str, Any]:
    path = skill_dir / "assets" / filename
    if not path.is_file():
        raise AutoReviewError(
            f"Required skill asset not found: {path}",
            code="asset_missing",
            details={"file": str(path)},
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AutoReviewError(
            f"Invalid JSON in skill asset {path}: {exc}",
            code="asset_invalid",
            details={"file": str(path), "line": exc.lineno},
        ) from exc
    if not isinstance(data, dict):
        raise AutoReviewError(
            f"Skill asset {path} must contain a JSON object.",
            code="asset_invalid",
            details={"file": str(path)},
        )
    return data


def load_presets(skill_dir: Path = SKILL_DIR) -> dict[str, Any]:
    return load_json_asset("presets.json", skill_dir)


def load_dimensions(skill_dir: Path = SKILL_DIR) -> dict[str, Any]:
    return load_json_asset("dimensions.json", skill_dir)


def load_messages(skill_dir: Path = SKILL_DIR) -> dict[str, Any]:
    return load_json_asset("messages.json", skill_dir)


def strip_jsonc_comments(text: str) -> str:
    """Strip // and /* */ comments from JSONC while preserving string literals."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    escape = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def read_jsonc_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        cleaned = strip_jsonc_comments(path.read_text(encoding="utf-8"))
        # Also tolerate trailing commas before } or ] in JSONC.
        cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _run_cmd(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def resolve_atomic_skills(
    skill_dir: Path = SKILL_DIR,
    skills_root_override: str | None = None,
    *,
    portable: bool = False,
) -> dict[str, Any]:
    """Resolve local auto-review path and all 9 built-in atomic skill SKILL.md paths."""
    dims_asset = load_dimensions(skill_dir)
    dims_map = dims_asset["dimensions"]
    resolved_local: dict[str, dict[str, Any]] = {}

    if skills_root_override:
        base = Path(skills_root_override).expanduser()
        auto_review_path = str(base / "auto-review")
        for dim_id in dims_asset["order"]:
            skill_name = dims_map[dim_id]["skill"]
            flat = base / skill_name / "SKILL.md"
            categorized = base / "review" / "atomic" / skill_name / "SKILL.md"
            if flat.is_file():
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(flat.resolve()),
                    "exists": True,
                }
            elif categorized.is_file():
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(categorized.resolve()),
                    "exists": True,
                }
            else:
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(flat),
                    "exists": False,
                }
    else:
        auto_review_path = str(skill_dir.resolve())
        for dim_id in dims_asset["order"]:
            skill_name = dims_map[dim_id]["skill"]
            flat = skill_dir.parent / skill_name / "SKILL.md"
            repo_cat = skill_dir.parent.parent / "atomic" / skill_name / "SKILL.md"
            if flat.is_file():
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(flat.resolve()),
                    "exists": True,
                }
            elif repo_cat.is_file():
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(repo_cat.resolve()),
                    "exists": True,
                }
            else:
                resolved_local[dim_id] = {
                    "skill": skill_name,
                    "path": str(flat),
                    "exists": False,
                }

    if portable:
        portable_atomic = {
            dim_id: {
                "skill": dims_map[dim_id]["skill"],
                "path": f"~/.agents/skills/{dims_map[dim_id]['skill']}/SKILL.md",
                "exists": resolved_local[dim_id]["exists"],
                "verified_source_path": resolved_local[dim_id]["path"],
            }
            for dim_id in dims_asset["order"]
        }
        return {
            "auto_review_dir": "~/.agents/skills/auto-review",
            "verified_skill_dir": str(skill_dir.resolve()),
            "atomic": portable_atomic,
            "portable": True,
        }

    return {
        "auto_review_dir": auto_review_path,
        "verified_skill_dir": str(skill_dir.resolve()),
        "atomic": resolved_local,
        "portable": False,
    }


def detect_git_context(repo_root: Path) -> dict[str, Any]:
    """Inspect git state, primary repo root vs worktree, branch, HEAD, and dirty status."""
    resolved = repo_root.resolve()
    top = _run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=resolved)
    if top is None or top.returncode != 0:
        return {
            "is_git_repo": False,
            "repo_root": str(resolved),
            "primary_repo_root": None,
            "is_worktree": False,
            "branch": None,
            "head_short": None,
            "head_full": None,
            "dirty": False,
            "status_porcelain": [],
        }

    worktree_root = Path(top.stdout.strip()).resolve()
    common_proc = _run_cmd(["git", "rev-parse", "--git-common-dir"], cwd=worktree_root)
    primary_root = worktree_root
    if common_proc and common_proc.returncode == 0:
        common_raw = Path(common_proc.stdout.strip())
        common_dir = (
            common_raw.resolve()
            if common_raw.is_absolute()
            else (worktree_root / common_raw).resolve()
        )
        if common_dir.name == ".git":
            primary_root = common_dir.parent.resolve()

    branch_proc = _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=worktree_root)
    head_short_proc = _run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=worktree_root)
    head_full_proc = _run_cmd(["git", "rev-parse", "HEAD"], cwd=worktree_root)
    status_proc = _run_cmd(["git", "status", "--porcelain"], cwd=worktree_root)

    status_lines = (
        [line for line in status_proc.stdout.splitlines() if line.strip()]
        if status_proc and status_proc.returncode == 0
        else []
    )
    return {
        "is_git_repo": True,
        "repo_root": str(worktree_root),
        "primary_repo_root": str(primary_root),
        "is_worktree": worktree_root != primary_root,
        "branch": branch_proc.stdout.strip() if branch_proc and branch_proc.returncode == 0 else None,
        "head_short": (
            head_short_proc.stdout.strip()
            if head_short_proc and head_short_proc.returncode == 0
            else None
        ),
        "head_full": (
            head_full_proc.stdout.strip()
            if head_full_proc and head_full_proc.returncode == 0
            else None
        ),
        "dirty": bool(status_lines),
        "status_porcelain": status_lines,
    }


def detect_codedag_workspaces(
    repo_root: Path, primary_repo_root: Path | None
) -> dict[str, Any]:
    """Read CodeDAG global projects.json and local settings for registered workspaces."""
    codedag_home = Path(
        os.environ.get("CODEDAG_GLOBAL_HOME")
        or os.environ.get("CODEDAG_HOME")
        or (Path.home() / ".codedag")
    )
    registry_path = codedag_home / "projects.json"
    primary_workdir: str | None = None
    replica_workdirs: list[str] = []
    registered = False

    if registry_path.is_file():
        try:
            reg = json.loads(registry_path.read_text(encoding="utf-8"))
            workdir_index = reg.get("workdirIndex") or {}
            project_index = reg.get("projectIndex") or {}
            cur = repo_root.resolve()
            while True:
                matched_primary = workdir_index.get(str(cur))
                if matched_primary and matched_primary in project_index:
                    primary_workdir = matched_primary
                    replicas = project_index[matched_primary]
                    replica_workdirs = [str(r) for r in replicas] if isinstance(replicas, list) else []
                    registered = True
                    break
                if cur.parent == cur:
                    break
                cur = cur.parent
        except Exception:
            pass

    effective_primary = Path(primary_workdir) if primary_workdir else primary_repo_root
    codedag_dir = (effective_primary / ".codedag") if effective_primary else None
    codedag_initialized = bool(codedag_dir and codedag_dir.is_dir())

    settings: dict[str, Any] = {}
    if codedag_dir and codedag_dir.is_dir():
        shared_cfg = read_jsonc_file(codedag_dir / "settings.jsonc") or {}
        local_cfg = read_jsonc_file(codedag_dir / "local" / "settings.local.jsonc") or {}
        settings = {**shared_cfg, **local_cfg}

    workspaces: list[str] = []
    if registered and primary_workdir:
        workspaces = [primary_workdir, *replica_workdirs]
    elif codedag_initialized and effective_primary:
        workspaces = [str(effective_primary.resolve())]

    return {
        "initialized": codedag_initialized,
        "codedag_dir": str(codedag_dir) if codedag_dir else None,
        "registered": registered,
        "primary_workdir": primary_workdir or (str(effective_primary) if effective_primary else None),
        "replica_workdirs": replica_workdirs,
        "registered_workspaces": workspaces,
        "workspace_count": len(workspaces),
        "project_default_agent": settings.get("defaultAgent"),
        "project_max_concurrency": settings.get("maxConcurrency"),
    }


def detect_review_md(repo_root: Path) -> list[str]:
    """Discover REVIEW.md files inside the repository."""
    found: list[str] = []
    resolved = repo_root.resolve()
    if not resolved.is_dir():
        return found
    for dirpath, dirnames, filenames in os.walk(resolved, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SCAN_DIRS)
        for fn in filenames:
            if fn == "REVIEW.md":
                rel = (Path(dirpath) / fn).relative_to(resolved).as_posix()
                found.append(rel)
    return sorted(found)


def probe_python_environment() -> dict[str, Any]:
    """Check current interpreter and default python3 on PATH against 3.9+."""
    cur_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    cur_ok = sys.version_info >= (3, 9)
    default_py3 = shutil.which("python3")
    default_ver: str | None = None
    default_ok = False
    if default_py3:
        proc = _run_cmd(
            [
                default_py3,
                "-c",
                "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}')",
            ]
        )
        if proc and proc.returncode == 0:
            default_ver = proc.stdout.strip()
            parts = default_ver.split(".")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                default_ok = (int(parts[0]), int(parts[1])) >= (3, 9)

    recommended = "python3" if default_ok else (sys.executable if cur_ok else None)
    return {
        "executable": sys.executable,
        "version": cur_ver,
        "ok": cur_ok,
        "default_python3": default_py3,
        "default_python3_version": default_ver,
        "default_python3_ok": default_ok,
        "recommended_command": recommended,
    }


def _detect_total_memory_gb() -> float | None:
    """Detect static physical RAM in GiB across macOS, Linux, and POSIX systems."""
    if sys.platform == "darwin":
        proc = _run_cmd(["sysctl", "-n", "hw.memsize"])
        if proc and proc.returncode == 0:
            raw = proc.stdout.strip()
            if raw.isdigit():
                val = int(raw)
                if val > 0:
                    return round(val / (1024 ** 3), 1)
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        kb = int(parts[1])
                        if kb > 0:
                            return round(kb / (1024 ** 2), 1)
        except OSError:
            pass
    if hasattr(os, "sysconf"):
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            phys_pages = os.sysconf("SC_PHYS_PAGES")
            if isinstance(page_size, int) and isinstance(phys_pages, int) and page_size > 0 and phys_pages > 0:
                return round((page_size * phys_pages) / (1024 ** 3), 1)
        except (ValueError, OSError):
            pass
    return None


def compute_total_subagent_budget(
    cpu_cores: int | None,
    memory_gb: float | None,
) -> int:
    """Derive a conservative total concurrent subagent budget from static CPU and RAM specs."""
    budgets: list[int] = []
    if isinstance(memory_gb, (int, float)) and not isinstance(memory_gb, bool) and memory_gb > 0:
        if memory_gb < 12:
            budgets.append(3)
        elif memory_gb < 20:
            budgets.append(4)
        elif memory_gb < 40:
            budgets.append(6)
        else:
            budgets.append(8)
    if isinstance(cpu_cores, int) and not isinstance(cpu_cores, bool) and cpu_cores > 0:
        if cpu_cores < 6:
            budgets.append(3)
        elif cpu_cores < 10:
            budgets.append(4)
        elif cpu_cores < 16:
            budgets.append(6)
        else:
            budgets.append(8)
    return min(budgets) if budgets else DEFAULT_SUBAGENT_CONCURRENCY


def split_subagent_concurrency(
    total_limit: int,
    parallel_nodes: int = 1,
) -> int:
    """Divide the workflow subagent concurrency cap evenly across concurrent nodes in a phase."""
    return max(1, int(total_limit) // max(1, int(parallel_nodes)))


def probe_machine_resources() -> dict[str, Any]:
    """Probe static local CPU core count and total physical RAM without reading transient load."""
    cpu_cores = os.cpu_count()
    if not isinstance(cpu_cores, int) or cpu_cores < 1:
        cpu_cores = None
    memory_gb = _detect_total_memory_gb()
    total_budget = compute_total_subagent_budget(cpu_cores, memory_gb)
    return {
        "cpu_cores": cpu_cores,
        "memory_gb": memory_gb,
        "recommended_subagent_concurrency": total_budget,
    }


def run_preflight(
    repo_root: Path,
    *,
    skill_dir: Path = SKILL_DIR,
    skills_root_override: str | None = None,
    selected_dimensions: list[str] | None = None,
) -> dict[str, Any]:
    """Execute centralized environment preflight checks."""
    py_info = probe_python_environment()
    git_info = detect_git_context(repo_root)
    primary_root = Path(git_info["primary_repo_root"]) if git_info["primary_repo_root"] else None
    codedag_ws = detect_codedag_workspaces(
        Path(git_info["repo_root"]), primary_root
    )

    cdg_path = shutil.which("cdg")
    cdg_ver_proc = _run_cmd(["cdg", "--version"]) if cdg_path else None
    cdg_ok = bool(cdg_ver_proc and cdg_ver_proc.returncode == 0)
    cdg_version = cdg_ver_proc.stdout.strip() if cdg_ok and cdg_ver_proc else None

    auth_proc = _run_cmd(["cdg", "auth", "status", "--local"]) if cdg_ok else None
    auth_ok = bool(auth_proc and auth_proc.returncode == 0)
    auth_output = (
        (auth_proc.stdout or auth_proc.stderr).strip() if auth_proc is not None else ""
    )

    available_agents: dict[str, dict[str, Any]] = {}
    for agent_name in ("claude", "codex"):
        binary = shutil.which(agent_name)
        available_agents[agent_name] = {"available": bool(binary), "path": binary}

    skills_info = resolve_atomic_skills(skill_dir, skills_root_override)
    detected_review_md = detect_review_md(Path(git_info["repo_root"]))

    missing: list[dict[str, str]] = []
    if not py_info["ok"]:
        missing.append(
            {
                "item": "python",
                "reason": f"Python 3.9+ is required; current interpreter is {py_info['version']}.",
                "action": "Install Python 3.9+ and invoke auto_review.py with that interpreter.",
            }
        )
    if not cdg_ok:
        missing.append(
            {
                "item": "cdg",
                "reason": "CodeDAG CLI (`cdg`) is not installed or not on PATH.",
                "action": "Install CodeDAG CLI and the `codedag@codedag` plugin: https://codedag.com/docs/get-started/installation",
            }
        )
    if not auth_ok:
        missing.append(
            {
                "item": "cdg_auth",
                "reason": "CodeDAG local authentication check (`cdg auth status --local`) failed.",
                "action": "Run `cdg auth login` to sign in before creating or submitting workflows.",
            }
        )
    if not codedag_ws["initialized"]:
        missing.append(
            {
                "item": "codedag_init",
                "reason": "Primary repository does not have a `.codedag` directory.",
                "action": "Run `cdg init --primary-workdir <primary-repo-root>` per the CodeDAG Guide.",
            }
        )

    if selected_dimensions:
        for dim_id in selected_dimensions:
            entry = skills_info["atomic"].get(dim_id)
            if entry and not entry["exists"]:
                missing.append(
                    {
                        "item": f"skill:{entry['skill']}",
                        "reason": f"Selected built-in dimension '{dim_id}' requires skill '{entry['skill']}', not found at {entry['path']}.",
                        "action": "Install the full Staid Coder review skill pack or pass --skills-root pointing to the installed skills.",
                    }
                )

    ready = py_info["ok"] and cdg_ok and auth_ok and codedag_ws["initialized"] and not any(
        m["item"].startswith("skill:") for m in missing
    )

    return {
        "ok": True,
        "ready": ready,
        "missing_prerequisites": missing,
        "python": py_info,
        "machine": probe_machine_resources(),
        "codedag": {
            "cli_available": cdg_ok,
            "version": cdg_version,
            "authenticated": auth_ok,
            "auth_status": auth_output,
            **codedag_ws,
        },
        "git": git_info,
        "available_agents": available_agents,
        "detected_review_md": detected_review_md,
        "skills": skills_info,
    }


def _check_unknown_keys(
    obj: dict[str, Any], allowed: frozenset[str], context: str
) -> None:
    unknown = sorted(set(obj.keys()) - allowed)
    if unknown:
        raise AutoReviewError(
            f"Unknown field(s) in {context}: {', '.join(unknown)}.",
            code="unknown_field",
            details={"context": context, "unknown_fields": unknown},
        )


def normalize_exec_spec(raw: Any, context: str) -> dict[str, Any]:
    """Normalize an agent/execution spec string or dict."""
    if raw is None:
        return {"agent": "default"}
    if isinstance(raw, str):
        val = raw.strip()
        if val not in VALID_AGENTS:
            raise AutoReviewError(
                f"Invalid agent {raw!r} in {context}; expected 'claude', 'codex', or 'default'.",
                code="invalid_agent",
                details={"context": context},
            )
        return {"agent": val}
    if not isinstance(raw, dict):
        raise AutoReviewError(
            f"Execution spec in {context} must be a string or object.",
            code="invalid_exec_spec",
            details={"context": context},
        )
    _check_unknown_keys(raw, ALLOWED_EXEC_KEYS, context)
    agent = raw.get("agent", "default")
    if not isinstance(agent, str) or agent.strip() not in VALID_AGENTS:
        raise AutoReviewError(
            f"Invalid agent {agent!r} in {context}; expected 'claude', 'codex', or 'default'.",
            code="invalid_agent",
            details={"context": context},
        )
    spec: dict[str, Any] = {"agent": agent.strip()}
    for key in ("mode", "model", "effort"):
        if raw.get(key) is not None:
            val = raw[key]
            if not isinstance(val, str) or not val.strip():
                raise AutoReviewError(
                    f"Field '{key}' in {context} must be a non-empty string.",
                    code="invalid_exec_spec",
                    details={"context": context},
                )
            spec[key] = val.strip()
    return spec


def _normalize_single_dimension_item(
    raw: Any,
    builtin_ids: frozenset[str],
    custom_registry: dict[str, dict[str, str]],
    context: str,
) -> dict[str, Any]:
    if isinstance(raw, str):
        dim_id = raw.strip()
        if dim_id not in builtin_ids:
            raise AutoReviewError(
                f"Unknown built-in dimension ID {raw!r} in {context}. "
                f"Only the 9 canonical English IDs are accepted: {', '.join(sorted(builtin_ids))}.",
                code="invalid_dimension",
                details={"context": context, "dimension": raw},
            )
        return {"kind": "builtin", "id": dim_id}
    if isinstance(raw, dict):
        _check_unknown_keys(raw, ALLOWED_CUSTOM_DIM_KEYS, context)
        dim_id = raw.get("id")
        name = raw.get("name")
        criteria = raw.get("criteria")
        if not isinstance(dim_id, str) or not ID_PATTERN.match(dim_id):
            raise AutoReviewError(
                f"Custom dimension id {dim_id!r} in {context} must match ^[a-z0-9][a-z0-9-]{{0,31}}$.",
                code="invalid_custom_dimension",
                details={"context": context},
            )
        if dim_id in builtin_ids:
            raise AutoReviewError(
                f"Custom dimension id {dim_id!r} in {context} collides with a built-in dimension ID.",
                code="dimension_collision",
                details={"context": context, "dimension": dim_id},
            )
        if not isinstance(name, str) or not name.strip():
            raise AutoReviewError(
                f"Custom dimension '{dim_id}' in {context} requires a non-empty 'name'.",
                code="invalid_custom_dimension",
                details={"context": context},
            )
        norm: dict[str, str] = {"id": dim_id, "name": name.strip()}
        if criteria is not None:
            if not isinstance(criteria, str) or not criteria.strip():
                raise AutoReviewError(
                    f"Custom dimension '{dim_id}' in {context} has invalid 'criteria'; omit it or provide a non-empty string.",
                    code="invalid_custom_dimension",
                    details={"context": context},
                )
            norm["criteria"] = criteria.strip()
        if dim_id in custom_registry and custom_registry[dim_id] != norm:
            raise AutoReviewError(
                f"Conflicting definitions for custom dimension id '{dim_id}' in {context}.",
                code="dimension_collision",
                details={"context": context, "dimension": dim_id},
            )
        custom_registry[dim_id] = norm
        return {"kind": "custom", **norm}
    raise AutoReviewError(
        f"Dimension item in {context} must be a built-in ID string, a custom dimension object, or a joint list.",
        code="invalid_dimension",
        details={"context": context},
    )


def normalize_dimension_groups(
    raw_list: Any,
    builtin_ids: frozenset[str],
    custom_registry: dict[str, dict[str, str]],
    context: str,
) -> list[dict[str, Any]]:
    """Normalize a dimension list into dimension groups (empty list = holistic general review)."""
    if not isinstance(raw_list, list):
        raise AutoReviewError(
            f"{context} must be a list of dimensions (or [] for general holistic review).",
            code="invalid_dimensions",
            details={"context": context},
        )
    if not raw_list:
        return []
    groups: list[dict[str, Any]] = []
    seen_dims: dict[str, str] = {}
    for idx, entry in enumerate(raw_list):
        item_ctx = f"{context}[{idx}]"
        if isinstance(entry, list):
            if len(entry) < 2:
                raise AutoReviewError(
                    f"Joint dimension group at {item_ctx} must contain at least 2 dimensions.",
                    code="invalid_joint_dimension",
                    details={"context": item_ctx},
                )
            members: list[dict[str, Any]] = []
            for m_idx, member in enumerate(entry):
                m_ctx = f"{item_ctx}[{m_idx}]"
                norm_item = _normalize_single_dimension_item(
                    member, builtin_ids, custom_registry, m_ctx
                )
                did = norm_item["id"]
                if did in seen_dims:
                    raise AutoReviewError(
                        f"Duplicate dimension '{did}' at {m_ctx} (already declared at {seen_dims[did]}). "
                        "Use initial.runs for independent repeat reviews.",
                        code="duplicate_dimension",
                        details={"context": m_ctx, "first_declared": seen_dims[did], "dimension": did},
                    )
                seen_dims[did] = m_ctx
                members.append(norm_item)
            group_id = "+".join(m["id"] for m in members)
            groups.append({"group_id": group_id, "joint": True, "dimensions": members})
        else:
            norm_item = _normalize_single_dimension_item(
                entry, builtin_ids, custom_registry, item_ctx
            )
            did = norm_item["id"]
            if did in seen_dims:
                raise AutoReviewError(
                    f"Duplicate dimension '{did}' at {item_ctx} (already declared at {seen_dims[did]}). "
                    "Use initial.runs for independent repeat reviews.",
                    code="duplicate_dimension",
                    details={"context": item_ctx, "first_declared": seen_dims[did], "dimension": did},
                )
            seen_dims[did] = item_ctx
            groups.append({"group_id": did, "joint": False, "dimensions": [norm_item]})
    return groups


def normalize_basis_list(
    raw_list: Any,
    valid_dim_ids: frozenset[str],
    context: str,
) -> list[dict[str, Any]]:
    if raw_list is None:
        return []
    if not isinstance(raw_list, list):
        raise AutoReviewError(
            f"{context} must be a list.",
            code="invalid_basis",
            details={"context": context},
        )
    result: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_list):
        item_ctx = f"{context}[{idx}]"
        if isinstance(entry, str):
            p = entry.strip()
            if not p:
                raise AutoReviewError(
                    f"Empty basis path at {item_ctx}.",
                    code="invalid_basis",
                    details={"context": item_ctx},
                )
            result.append({"path": p})
        elif isinstance(entry, dict):
            _check_unknown_keys(entry, ALLOWED_BASIS_KEYS, item_ctx)
            p = entry.get("path")
            if not isinstance(p, str) or not p.strip():
                raise AutoReviewError(
                    f"Basis entry at {item_ctx} requires a non-empty 'path'.",
                    code="invalid_basis",
                    details={"context": item_ctx},
                )
            item: dict[str, Any] = {"path": p.strip()}
            if entry.get("for") is not None:
                for_dims = entry["for"]
                if not isinstance(for_dims, list) or not for_dims:
                    raise AutoReviewError(
                        f"Basis 'for' at {item_ctx} must be a non-empty list of dimension IDs.",
                        code="invalid_basis",
                        details={"context": item_ctx},
                    )
                cleaned_for: list[str] = []
                for d in for_dims:
                    if not isinstance(d, str) or d.strip() not in valid_dim_ids:
                        raise AutoReviewError(
                            f"Unknown dimension ID {d!r} in basis 'for' at {item_ctx}.",
                            code="invalid_basis",
                            details={"context": item_ctx, "dimension": d},
                        )
                    cleaned_for.append(d.strip())
                item["for"] = cleaned_for
            if entry.get("note") is not None:
                if not isinstance(entry["note"], str):
                    raise AutoReviewError(
                        f"Basis 'note' at {item_ctx} must be a string.",
                        code="invalid_basis",
                        details={"context": item_ctx},
                    )
                if entry["note"].strip():
                    item["note"] = entry["note"].strip()
            result.append(item)
        else:
            raise AutoReviewError(
                f"Basis entry at {item_ctx} must be a string path or an object.",
                code="invalid_basis",
                details={"context": item_ctx},
            )
    return result


def normalize_overrides(raw_overrides: Any) -> list[dict[str, Any]]:
    if raw_overrides is None:
        return []
    if not isinstance(raw_overrides, list):
        raise AutoReviewError("overrides must be a list.", code="invalid_overrides")
    normalized: list[dict[str, Any]] = []
    for idx, rule in enumerate(raw_overrides):
        ctx = f"overrides[{idx}]"
        if not isinstance(rule, dict):
            raise AutoReviewError(f"{ctx} must be an object.", code="invalid_overrides")
        _check_unknown_keys(rule, ALLOWED_OVERRIDE_KEYS, ctx)
        match = rule.get("match")
        set_obj = rule.get("set")
        append_raw = rule.get("append_node_instructions")
        if not isinstance(match, dict) or not match:
            raise AutoReviewError(
                f"{ctx}.match must be a non-empty object.", code="invalid_overrides"
            )
        if set_obj is None and append_raw is None:
            raise AutoReviewError(
                f"{ctx} must provide 'set', 'append_node_instructions', or both.",
                code="invalid_overrides",
            )
        _check_unknown_keys(match, ALLOWED_OVERRIDE_MATCH_KEYS, f"{ctx}.match")

        clean_match: dict[str, Any] = {}
        if "role" in match:
            if match["role"] not in VALID_ROLES:
                raise AutoReviewError(
                    f"{ctx}.match.role must be one of {sorted(VALID_ROLES)}.",
                    code="invalid_overrides",
                )
            clean_match["role"] = match["role"]
        if "agent" in match:
            if not isinstance(match["agent"], str) or match["agent"].strip() not in VALID_AGENTS:
                raise AutoReviewError(
                    f"{ctx}.match.agent must be 'claude', 'codex', or 'default'.",
                    code="invalid_overrides",
                )
            clean_match["agent"] = match["agent"].strip()
        if "round" in match:
            if not isinstance(match["round"], int) or isinstance(match["round"], bool) or match["round"] < 1:
                raise AutoReviewError(
                    f"{ctx}.match.round must be a positive integer.", code="invalid_overrides"
                )
            clean_match["round"] = match["round"]
        if "run" in match:
            if not isinstance(match["run"], int) or isinstance(match["run"], bool) or match["run"] < 1:
                raise AutoReviewError(
                    f"{ctx}.match.run must be a positive integer (1-based).", code="invalid_overrides"
                )
            clean_match["run"] = match["run"]
        for str_key in ("target", "dimension_group", "chain"):
            if str_key in match:
                val = match[str_key]
                if not isinstance(val, str) or not val.strip():
                    raise AutoReviewError(
                        f"{ctx}.match.{str_key} must be a non-empty string.",
                        code="invalid_overrides",
                    )
                clean_match[str_key] = val.strip()
        if "pass" in match:
            pval = match["pass"]
            if pval == "last":
                clean_match["pass"] = "last"
            elif isinstance(pval, int) and not isinstance(pval, bool) and pval >= 1:
                clean_match["pass"] = pval
            else:
                raise AutoReviewError(
                    f"{ctx}.match.pass must be a positive integer or 'last'.",
                    code="invalid_overrides",
                )

        clean_set: dict[str, Any] = {}
        if set_obj is not None:
            if not isinstance(set_obj, dict) or not set_obj:
                raise AutoReviewError(
                    f"{ctx}.set must be a non-empty object when provided.",
                    code="invalid_overrides",
                )
            _check_unknown_keys(set_obj, ALLOWED_OVERRIDE_SET_KEYS, f"{ctx}.set")
            if "agent" in set_obj:
                if not isinstance(set_obj["agent"], str) or set_obj["agent"].strip() not in VALID_AGENTS:
                    raise AutoReviewError(
                        f"{ctx}.set.agent must be 'claude', 'codex', or 'default'.",
                        code="invalid_overrides",
                    )
                clean_set["agent"] = set_obj["agent"].strip()
            for str_key in ("mode", "model", "effort"):
                if str_key in set_obj:
                    val = set_obj[str_key]
                    if not isinstance(val, str) or not val.strip():
                        raise AutoReviewError(
                            f"{ctx}.set.{str_key} must be a non-empty string.",
                            code="invalid_overrides",
                        )
                    clean_set[str_key] = val.strip()
            if "autoAccepted" in set_obj:
                val = set_obj["autoAccepted"]
                if val not in VALID_AUTO_ACCEPTED:
                    raise AutoReviewError(
                        f"{ctx}.set.autoAccepted must be one of {sorted(VALID_AUTO_ACCEPTED)}.",
                        code="invalid_overrides",
                    )
                clean_set["autoAccepted"] = val

        clean_append: str | None = None
        if append_raw is not None:
            if not isinstance(append_raw, str) or not append_raw.strip():
                raise AutoReviewError(
                    f"{ctx}.append_node_instructions must be a non-empty string.",
                    code="invalid_overrides",
                )
            clean_append = append_raw.strip()

        out_rule: dict[str, Any] = {"match": clean_match}
        if clean_set:
            out_rule["set"] = clean_set
        if clean_append is not None:
            out_rule["append_node_instructions"] = clean_append
        normalized.append(out_rule)
    return normalized


def normalize_workflow_options(raw_wf: Any) -> dict[str, Any]:
    if raw_wf is None:
        return {"executionMode": "isolated-branches", "taskAutoAccepted": "always"}
    if not isinstance(raw_wf, dict):
        raise AutoReviewError("workflow must be an object.", code="invalid_workflow")
    _check_unknown_keys(raw_wf, ALLOWED_WORKFLOW_KEYS, "workflow")
    out: dict[str, Any] = {}
    exec_mode = raw_wf.get("executionMode", "isolated-branches")
    if exec_mode not in VALID_EXECUTION_MODES:
        raise AutoReviewError(
            f"workflow.executionMode must be one of {sorted(VALID_EXECUTION_MODES)}.",
            code="invalid_workflow",
        )
    out["executionMode"] = exec_mode

    if raw_wf.get("baseRef") is not None:
        br = raw_wf["baseRef"]
        if not isinstance(br, str) or not br.strip():
            raise AutoReviewError(
                "workflow.baseRef must be a non-empty string.", code="invalid_workflow"
            )
        out["baseRef"] = br.strip()

    if raw_wf.get("maxConcurrency") is not None:
        mc = raw_wf["maxConcurrency"]
        if not isinstance(mc, int) or isinstance(mc, bool) or mc < 1:
            raise AutoReviewError(
                "workflow.maxConcurrency must be a positive integer.", code="invalid_workflow"
            )
        out["maxConcurrency"] = mc

    for accept_key in ("taskAutoAccepted", "dagAutoAccepted"):
        if raw_wf.get(accept_key) is not None:
            val = raw_wf[accept_key]
            if val not in VALID_AUTO_ACCEPTED:
                raise AutoReviewError(
                    f"workflow.{accept_key} must be one of {sorted(VALID_AUTO_ACCEPTED)}.",
                    code="invalid_workflow",
                )
            out[accept_key] = val

    if raw_wf.get("excludeWorkspaces") is not None:
        ew = raw_wf["excludeWorkspaces"]
        if not isinstance(ew, list) or any(not isinstance(x, str) or not x.strip() for x in ew):
            raise AutoReviewError(
                "workflow.excludeWorkspaces must be a list of non-empty strings.",
                code="invalid_workflow",
            )
        out["excludeWorkspaces"] = [x.strip() for x in ew]

    if raw_wf.get("mergeConflictAgent") is not None:
        mca = raw_wf["mergeConflictAgent"]
        if not isinstance(mca, dict):
            raise AutoReviewError(
                "workflow.mergeConflictAgent must be an object.", code="invalid_workflow"
            )
        _check_unknown_keys(mca, ALLOWED_EXEC_KEYS, "workflow.mergeConflictAgent")
        if mca.get("agent") not in ("claude", "codex"):
            raise AutoReviewError(
                "workflow.mergeConflictAgent.agent is required and must be 'claude' or 'codex'.",
                code="invalid_workflow",
            )
        clean_mca: dict[str, Any] = {"agent": mca["agent"]}
        for k in ("mode", "model", "effort"):
            if mca.get(k) is not None:
                if not isinstance(mca[k], str) or not mca[k].strip():
                    raise AutoReviewError(
                        f"workflow.mergeConflictAgent.{k} must be a non-empty string.",
                        code="invalid_workflow",
                    )
                clean_mca[k] = mca[k].strip()
        out["mergeConflictAgent"] = clean_mca

    return out


def validate_record_prefix_format(prefix: Any) -> str:
    """Validate that record_file_prefix is a safe repository-relative path."""
    if not isinstance(prefix, str) or not prefix.strip():
        raise AutoReviewError(
            "record_file_prefix must be a non-empty repository-relative path.",
            code="missing_required_fact",
            details={"field": "record_file_prefix"},
        )
    cleaned = prefix.strip().replace("\\", "/")
    if cleaned.endswith(".md"):
        cleaned = cleaned[:-3]
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:/", cleaned):
        raise AutoReviewError(
            f"record_file_prefix must be relative to the repository root: {prefix!r}.",
            code="invalid_record_path",
        )
    parts = Path(cleaned).parts
    if not parts or ".." in parts:
        raise AutoReviewError(
            f"record_file_prefix cannot traverse outside the repository: {prefix!r}.",
            code="invalid_record_path",
        )
    if parts[0] in (".codedag", ".git"):
        raise AutoReviewError(
            f"record_file_prefix cannot reside under '{parts[0]}/': {prefix!r}.",
            code="invalid_record_path",
        )
    return cleaned


def normalize_config(
    raw: dict[str, Any],
    *,
    skill_dir: Path = SKILL_DIR,
    allow_missing_facts: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Expand preset defaults, validate semantics, and return (normalized_config, missing_facts)."""
    if not isinstance(raw, dict):
        raise AutoReviewError("Configuration root must be a JSON object.", code="invalid_config")
    _check_unknown_keys(raw, ALLOWED_TOP_KEYS, "config")

    presets_asset = load_presets(skill_dir)
    dims_asset = load_dimensions(skill_dir)
    messages_asset = load_messages(skill_dir)
    builtin_ids = frozenset(dims_asset["order"])

    merged: dict[str, Any] = {}
    preset_name = raw.get("preset")
    if preset_name is not None:
        if not isinstance(preset_name, str) or preset_name not in presets_asset["presets"]:
            raise AutoReviewError(
                f"Unknown preset {preset_name!r}; expected one of {sorted(presets_asset['presets'])}.",
                code="invalid_preset",
            )
        merged = copy.deepcopy(presets_asset["presets"][preset_name])
        merged["preset"] = preset_name

    # Merge top-level fields from user config (single-draft direct editing; no recursive layers).
    for key, val in raw.items():
        if key == "preset":
            continue
        if key in ("initial", "remediation", "workflow") and isinstance(val, dict):
            base_sub = merged.get(key) if isinstance(merged.get(key), dict) else {}
            merged[key] = {**base_sub, **val}
            # If user explicitly switched to immediate timing, drop preset's default depth
            # unless the user themselves explicitly supplied depth (which must error below).
            if (
                key == "remediation"
                and val.get("timing") == "immediate"
                and "depth" not in val
            ):
                merged[key].pop("depth", None)
        else:
            merged[key] = copy.deepcopy(val)

    missing_facts: list[str] = []

    scope = merged.get("scope")
    if scope is not None:
        if not isinstance(scope, str):
            raise AutoReviewError("scope must be a string.", code="invalid_config")
        scope = scope.strip() or None

    raw_targets = merged.get("targets")
    normalized_targets: list[dict[str, Any]] = []
    custom_registry: dict[str, dict[str, str]] = {}

    if raw_targets is None:
        missing_facts.append("targets")
    elif (
        allow_missing_facts
        and isinstance(raw_targets, list)
        and (
            not raw_targets
            or (
                len(raw_targets) == 1
                and isinstance(raw_targets[0], dict)
                and set(raw_targets[0].keys()) <= ALLOWED_TARGET_KEYS
                and (
                    raw_targets[0].get("scope") is None
                    or (
                        isinstance(raw_targets[0].get("scope"), str)
                        and not raw_targets[0]["scope"].strip()
                    )
                )
            )
        )
    ):
        missing_facts.append("targets")
    else:
        if not isinstance(raw_targets, list) or not raw_targets:
            raise AutoReviewError(
                "targets must be a non-empty list.", code="invalid_targets"
            )
        single = len(raw_targets) == 1
        seen_target_ids: set[str] = set()
        for idx, t in enumerate(raw_targets):
            t_ctx = f"targets[{idx}]"
            if not isinstance(t, dict):
                raise AutoReviewError(f"{t_ctx} must be an object.", code="invalid_targets")
            _check_unknown_keys(t, ALLOWED_TARGET_KEYS, t_ctx)
            t_scope = t.get("scope")
            if not isinstance(t_scope, str) or not t_scope.strip():
                raise AutoReviewError(
                    f"{t_ctx}.scope must be a non-empty string.", code="invalid_targets"
                )
            raw_tid = t.get("id")
            if raw_tid is None:
                if not single:
                    raise AutoReviewError(
                        f"{t_ctx}.id is required when 2 or more targets are defined.",
                        code="invalid_targets",
                    )
                tid = "default"
                implicit_id = True
            else:
                if not isinstance(raw_tid, str) or not ID_PATTERN.match(raw_tid):
                    raise AutoReviewError(
                        f"{t_ctx}.id {raw_tid!r} must match ^[a-z0-9][a-z0-9-]{{0,31}}$.",
                        code="invalid_targets",
                    )
                tid = raw_tid
                implicit_id = False
            if tid in seen_target_ids:
                raise AutoReviewError(
                    f"Duplicate target id {tid!r} at {t_ctx}.", code="duplicate_target"
                )
            seen_target_ids.add(tid)
            normalized_targets.append(
                {
                    "id": tid,
                    "implicit_id": implicit_id,
                    "scope": t_scope.strip(),
                    "raw_basis": t.get("basis"),
                    "raw_dimensions": t.get("dimensions"),
                }
            )

    raw_global_dims = merged.get("dimensions")
    global_dim_groups: list[dict[str, Any]] = []
    if raw_global_dims is not None:
        global_dim_groups = normalize_dimension_groups(
            raw_global_dims, builtin_ids, custom_registry, "dimensions"
        )

    all_used_dim_ids: set[str] = set(builtin_ids)
    for t in normalized_targets:
        if t["raw_dimensions"] is not None:
            t_groups = normalize_dimension_groups(
                t["raw_dimensions"], builtin_ids, custom_registry, f"targets[{t['id']}].dimensions"
            )
        else:
            t_groups = copy.deepcopy(global_dim_groups)
        t["dimension_groups"] = t_groups
        for grp in t_groups:
            for d in grp["dimensions"]:
                all_used_dim_ids.add(d["id"])

    if not normalized_targets and global_dim_groups is not None:
        for grp in global_dim_groups:
            for d in grp["dimensions"]:
                all_used_dim_ids.add(d["id"])

    valid_basis_dims = frozenset(all_used_dim_ids)
    global_basis = normalize_basis_list(merged.get("basis"), valid_basis_dims, "basis")
    for t in normalized_targets:
        t["basis"] = normalize_basis_list(
            t.pop("raw_basis"), valid_basis_dims, f"targets[{t['id']}].basis"
        )
        t.pop("raw_dimensions", None)

    rounds = merged.get("rounds", 1)
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1:
        raise AutoReviewError("rounds must be an integer >= 1.", code="invalid_rounds")

    raw_initial = merged.get("initial")
    if raw_initial is None:
        raw_initial = {"runs": ["default"], "node_by": []}
    if not isinstance(raw_initial, dict):
        raise AutoReviewError("initial must be an object.", code="invalid_initial")
    _check_unknown_keys(raw_initial, ALLOWED_INITIAL_KEYS, "initial")
    raw_runs = raw_initial.get("runs", ["default"])
    if not isinstance(raw_runs, list) or not raw_runs:
        raise AutoReviewError("initial.runs must be a non-empty list.", code="invalid_initial")
    runs = [normalize_exec_spec(r, f"initial.runs[{i}]") for i, r in enumerate(raw_runs)]
    raw_node_by = raw_initial.get("node_by", [])
    if not isinstance(raw_node_by, list):
        raise AutoReviewError("initial.node_by must be a list.", code="invalid_initial")
    node_by: list[str] = []
    for axis in raw_node_by:
        if not isinstance(axis, str) or axis not in VALID_NODE_BY:
            raise AutoReviewError(
                f"Invalid initial.node_by axis {axis!r}; expected subset of {sorted(VALID_NODE_BY)}.",
                code="invalid_initial",
            )
        if axis not in node_by:
            node_by.append(axis)

    synthesis_agent = (
        normalize_exec_spec(merged.get("synthesis_agent"), "synthesis_agent")
        if merged.get("synthesis_agent") is not None
        else None
    )

    raw_rem = merged.get("remediation")
    if raw_rem is None:
        raw_rem = {"chain_by": "shared", "timing": "consensus", "depth": 7, "agents": []}
    if not isinstance(raw_rem, dict):
        raise AutoReviewError("remediation must be an object.", code="invalid_remediation")
    _check_unknown_keys(raw_rem, ALLOWED_REMEDIATION_KEYS, "remediation")
    chain_by = raw_rem.get("chain_by", "shared")
    if chain_by not in VALID_CHAIN_BY:
        raise AutoReviewError(
            f"remediation.chain_by must be one of {sorted(VALID_CHAIN_BY)}.",
            code="invalid_remediation",
        )
    timing = raw_rem.get("timing", "consensus")
    if timing not in VALID_TIMING:
        raise AutoReviewError(
            f"remediation.timing must be one of {sorted(VALID_TIMING)}.",
            code="invalid_remediation",
        )
    depth = raw_rem.get("depth")
    if timing == "immediate":
        if depth is not None:
            raise AutoReviewError(
                "remediation.depth is not applicable when remediation.timing is 'immediate'; remove 'depth'.",
                code="invalid_remediation",
            )
    else:
        if depth is None:
            raise AutoReviewError(
                "remediation.depth is required (integer >= 3) when remediation.timing is 'consensus'.",
                code="invalid_remediation",
            )
        if not isinstance(depth, int) or isinstance(depth, bool) or depth < 3:
            raise AutoReviewError(
                "remediation.depth must be an integer >= 3 when remediation.timing is 'consensus'.",
                code="invalid_remediation",
            )
    raw_rem_agents = raw_rem.get("agents", [])
    if not isinstance(raw_rem_agents, list):
        raise AutoReviewError("remediation.agents must be a list.", code="invalid_remediation")
    rem_agents = [
        normalize_exec_spec(a, f"remediation.agents[{i}]") for i, a in enumerate(raw_rem_agents)
    ]

    try:
        blocking = states.validate_blocking_threshold(merged.get("blocking", "P1"))
    except ValueError as exc:
        raise AutoReviewError(str(exc), code="invalid_blocking") from exc

    verification = merged.get("verification")
    if verification is None or (isinstance(verification, str) and not verification.strip()):
        missing_facts.append("verification")
        verification_clean = None
    elif not isinstance(verification, str):
        raise AutoReviewError("verification must be a string.", code="invalid_verification")
    else:
        verification_clean = verification.strip()

    raw_prefix = merged.get("record_file_prefix")
    if raw_prefix is None or (isinstance(raw_prefix, str) and not raw_prefix.strip()):
        missing_facts.append("record_file_prefix")
        record_prefix = None
    else:
        record_prefix = validate_record_prefix_format(raw_prefix)

    raw_sub_conc = merged.get("subagent_concurrency")
    subagent_concurrency: int | None = None
    if raw_sub_conc is not None:
        if not isinstance(raw_sub_conc, int) or isinstance(raw_sub_conc, bool) or raw_sub_conc < 1:
            raise AutoReviewError(
                "subagent_concurrency must be a positive integer (>= 1).",
                code="invalid_subagent_concurrency",
            )
        subagent_concurrency = raw_sub_conc

    workflow_opts = normalize_workflow_options(merged.get("workflow"))
    overrides = normalize_overrides(merged.get("overrides"))

    language = merged.get("language") or messages_asset["language"]
    if language not in ("en", "zh-cn"):
        raise AutoReviewError(
            f"Unsupported language {language!r}; expected 'en' or 'zh-cn'.",
            code="invalid_language",
        )

    if missing_facts and not allow_missing_facts:
        raise AutoReviewError(
            f"Missing required project fact(s): {', '.join(missing_facts)}.",
            code="missing_required_fact",
            details={"missing_fields": missing_facts},
        )

    normalized: dict[str, Any] = {
        "preset": preset_name,
        "scope": scope,
        "targets": normalized_targets,
        "basis": global_basis,
        "dimensions": global_dim_groups,
        "custom_dimensions": custom_registry,
        "rounds": rounds,
        "initial": {
            "runs": runs,
            "node_by": node_by,
        },
        "synthesis_agent": synthesis_agent,
        "remediation": {
            "chain_by": chain_by,
            "timing": timing,
            **({"depth": depth} if timing == "consensus" else {}),
            "agents": rem_agents,
        },
        "blocking": blocking,
        "verification": verification_clean,
        "record_file_prefix": record_prefix,
        "subagent_concurrency": subagent_concurrency,
        "workflow": workflow_opts,
        "overrides": overrides,
        "language": language,
    }
    return normalized, missing_facts


def serialize_reusable_config(
    norm: dict[str, Any],
    *,
    include_draft_fields: bool = False,
) -> dict[str, Any]:
    """Convert normalized config into clean canonical JSON suitable for snapshots, drafts, and --save."""
    def _dim_groups_to_raw(groups: list[dict[str, Any]] | None) -> list[Any] | None:
        if groups is None:
            return None
        out: list[Any] = []
        for g in groups:
            items = [
                d["id"]
                if d["kind"] == "builtin"
                else (
                    {"id": d["id"], "name": d["name"], "criteria": d["criteria"]}
                    if d.get("criteria")
                    else {"id": d["id"], "name": d["name"]}
                )
                for d in g["dimensions"]
            ]
            out.append(items if g["joint"] else items[0])
        return out

    def _exec_to_raw(spec: dict[str, Any]) -> Any:
        if set(spec.keys()) == {"agent"}:
            return spec["agent"]
        return dict(spec)

    targets_out: list[dict[str, Any]] = []
    global_raw_dims = _dim_groups_to_raw(norm.get("dimensions"))
    for t in norm["targets"]:
        t_obj: dict[str, Any] = {"scope": t["scope"]}
        if not t.get("implicit_id"):
            t_obj["id"] = t["id"]
        if t.get("basis"):
            t_obj["basis"] = copy.deepcopy(t["basis"])
        t_raw_dims = _dim_groups_to_raw(t["dimension_groups"])
        if global_raw_dims is None or t_raw_dims != global_raw_dims:
            t_obj["dimensions"] = t_raw_dims
        targets_out.append(t_obj)
    if include_draft_fields and not targets_out:
        targets_out = [{"scope": ""}]

    out: dict[str, Any] = {}
    if norm.get("preset"):
        out["preset"] = norm["preset"]
    if norm.get("scope"):
        out["scope"] = norm["scope"]
    out["targets"] = targets_out
    if norm.get("basis") or include_draft_fields:
        out["basis"] = copy.deepcopy(norm.get("basis") or [])
    if global_raw_dims is not None:
        out["dimensions"] = global_raw_dims
    out["rounds"] = norm["rounds"]
    out["initial"] = {
        "runs": [_exec_to_raw(r) for r in norm["initial"]["runs"]],
        "node_by": list(norm["initial"]["node_by"]),
    }
    if norm.get("synthesis_agent") is not None:
        out["synthesis_agent"] = _exec_to_raw(norm["synthesis_agent"])
    rem: dict[str, Any] = {
        "chain_by": norm["remediation"]["chain_by"],
        "timing": norm["remediation"]["timing"],
    }
    if norm["remediation"]["timing"] == "consensus":
        rem["depth"] = norm["remediation"]["depth"]
    if norm["remediation"]["agents"] or include_draft_fields:
        rem["agents"] = [_exec_to_raw(a) for a in norm["remediation"]["agents"]]
    out["remediation"] = rem
    out["blocking"] = norm["blocking"]
    if norm.get("verification"):
        out["verification"] = norm["verification"]
    elif include_draft_fields:
        out["verification"] = ""
    if norm.get("record_file_prefix"):
        out["record_file_prefix"] = norm["record_file_prefix"]
    elif include_draft_fields:
        out["record_file_prefix"] = ""
    if norm.get("subagent_concurrency") is not None:
        out["subagent_concurrency"] = norm["subagent_concurrency"]
    elif include_draft_fields:
        out["subagent_concurrency"] = DEFAULT_SUBAGENT_CONCURRENCY
    out["workflow"] = copy.deepcopy(norm["workflow"])
    if norm.get("overrides") or include_draft_fields:
        out["overrides"] = copy.deepcopy(norm.get("overrides") or [])
    out["language"] = norm["language"]
    return out


def validate_repo_constraints(
    norm: dict[str, Any],
    record_paths: list[str],
    repo_root: Path,
    *,
    retained_paths: set[str] | None = None,
    strict_existing_conflict: bool = True,
) -> dict[str, Any]:
    """Validate Git baseRef alignment, .gitignore exclusions, and record file collisions."""
    retained = retained_paths or set()
    git_info = detect_git_context(repo_root)
    warnings: list[str] = []
    conflicts: list[dict[str, str]] = []

    if len(set(record_paths)) != len(record_paths):
        raise AutoReviewError(
            "Derived review record paths are not unique.",
            code="duplicate_record_path",
            details={"paths": record_paths},
        )

    wf = norm["workflow"]
    if (
        wf.get("executionMode") == "shared-workspace"
        and wf.get("baseRef")
        and git_info["is_git_repo"]
    ):
        work_root = Path(git_info["repo_root"])
        ref_proc = _run_cmd(["git", "rev-parse", f"{wf['baseRef']}^{{commit}}"], cwd=work_root)
        if not ref_proc or ref_proc.returncode != 0:
            raise AutoReviewError(
                f"Cannot resolve workflow.baseRef {wf['baseRef']!r} in repository {work_root}.",
                code="invalid_base_ref",
            )
        target_commit = ref_proc.stdout.strip()
        if git_info["head_full"] and target_commit != git_info["head_full"]:
            raise AutoReviewError(
                f"shared-workspace does not switch commits: workflow.baseRef {wf['baseRef']!r} "
                f"resolves to {target_commit[:12]}, while current workspace HEAD is {git_info['head_full'][:12]}. "
                "Switch to 'isolated-branches' or check out that commit before running.",
                code="shared_workspace_base_ref_mismatch",
                details={
                    "base_ref": wf["baseRef"],
                    "resolved_commit": target_commit,
                    "head_commit": git_info["head_full"],
                },
            )

    repo_dir = Path(git_info["repo_root"]) if git_info["is_git_repo"] else repo_root.resolve()
    for rel in record_paths:
        # Enforce repo-internal path boundaries.
        rel_path = Path(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts or rel_path.parts[0] in (".codedag", ".git"):
            raise AutoReviewError(
                f"Derived record path is outside allowed repository tree: {rel!r}.",
                code="invalid_record_path",
            )

        if git_info["is_git_repo"]:
            tracked_proc = _run_cmd(["git", "ls-files", "--error-unmatch", "--", rel], cwd=repo_dir)
            is_tracked = bool(tracked_proc and tracked_proc.returncode == 0)
            if not is_tracked:
                ign_proc = _run_cmd(["git", "check-ignore", "-q", "--", rel], cwd=repo_dir)
                if ign_proc and ign_proc.returncode == 0:
                    raise AutoReviewError(
                        f"Derived record path {rel!r} is ignored by Git rules and not tracked; "
                        "CodeDAG would fail to commit it automatically across workflow branches. "
                        "Choose an unignored record_file_prefix during execution (if you do not want review records on the main branch, "
                        "archive them to .codedag/local/auto-review/records/ and remove them before merging).",
                        code="record_path_gitignored",
                        details={"file": rel},
                    )

        full = repo_dir / rel
        if rel not in retained and full.exists():
            prefix = norm["record_file_prefix"]
            suggestion = f"{prefix}-2"
            conflicts.append({"path": rel, "suggested_prefix": suggestion})

    if conflicts:
        if strict_existing_conflict:
            conflict_paths = ", ".join(c["path"] for c in conflicts)
            raise AutoReviewError(
                f"Existing review record file(s) already exist for a new review: {conflict_paths}. "
                f"Use a new record_file_prefix (e.g., '{conflicts[0]['suggested_prefix']}') or pass --resume.",
                code="record_file_conflict",
                details={"conflicts": conflicts},
            )
        warnings.append(
            f"Existing record file(s) detected ({', '.join(c['path'] for c in conflicts)}); "
            f"consider changing record_file_prefix to '{conflicts[0]['suggested_prefix']}'."
        )

    return {"git": git_info, "warnings": warnings, "conflicts": conflicts}
