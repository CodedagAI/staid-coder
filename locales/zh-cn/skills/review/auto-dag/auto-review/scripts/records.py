"""Structured review record parsing, validation, atomic appending, and summary."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import config
import render
import states

GROUP_BEGIN_RE = re.compile(r"^<!--\s*auto-review:group\s+(\{.*\})\s*-->$")
GROUP_END_RE = re.compile(r"^<!--\s*auto-review:group-end\s+(\{.*\})\s*-->$")
ITEM_BEGIN_RE = re.compile(r"^<!--\s*auto-review:item\s+(\{.*\})\s*-->$")
SECTION_BEGIN_RE = re.compile(r"^<!--\s*auto-review:section\s+([a-z][a-z0-9_]*)\s*-->$")
SECTION_END_RE = re.compile(r"^<!--\s*auto-review:end-section\s*-->$")
ANY_MARKER_RE = re.compile(r"^<!--\s*auto-review:.*-->$")
ITEM_HEADING_RE = re.compile(r"^###\s+(ISSUE-\d{3,})\s*$")
RESULT_SECTION_RE = re.compile(r"^<!--\s*section:\s*([a-z][a-z0-9_]*)\s*-->$", re.MULTILINE)
RESULT_END_SECTION_RE = re.compile(r"^<!--\s*end-section\s*-->$", re.MULTILINE)
FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
JSON_FENCE_RE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)

REQUIRED_SECTIONS_BY_OP: dict[str, tuple[str, ...]] = {
    "initial": ("body",),
    "synthesis": ("body",),
    "meta-review": ("review_of_previous", "assessment"),
    "fix_applied": ("problem_confirmation", "fix_summary"),
    "fix_skipped": ("problem_confirmation", "skip_reason"),
    "fix-review_pass": ("problem_confirmation", "fix_review"),
    "fix-review_fail": ("problem_confirmation", "fix_review", "rejection_reason"),
    "fix-meta-review": ("problem_confirmation", "review_of_previous", "assessment"),
}


def _json_compact(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_marker_json(raw: str, record_path: str, line_no: int) -> dict[str, Any]:
    try:
        val = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise config.AutoReviewError(
            f"Corrupted auto-review marker JSON in {record_path}:{line_no}: {exc}",
            code="corrupted_record",
            details={"file": record_path, "line": line_no},
        ) from exc
    if not isinstance(val, dict):
        raise config.AutoReviewError(
            f"auto-review marker payload must be a JSON object in {record_path}:{line_no}.",
            code="corrupted_record",
            details={"file": record_path, "line": line_no},
        )
    return val


def _required_sections_for_item(item_meta: dict[str, Any]) -> tuple[str, ...]:
    op = item_meta.get("op")
    if op in ("initial", "synthesis"):
        return REQUIRED_SECTIONS_BY_OP["initial"]
    if op == "meta-review":
        return REQUIRED_SECTIONS_BY_OP["meta-review"]
    if op == "fix":
        return (
            REQUIRED_SECTIONS_BY_OP["fix_applied"]
            if item_meta.get("applied")
            else REQUIRED_SECTIONS_BY_OP["fix_skipped"]
        )
    if op == "fix-review":
        return (
            REQUIRED_SECTIONS_BY_OP["fix-review_pass"]
            if item_meta.get("state") == "resolved"
            else REQUIRED_SECTIONS_BY_OP["fix-review_fail"]
        )
    if op == "fix-meta-review":
        return REQUIRED_SECTIONS_BY_OP["fix-meta-review"]
    raise ValueError(f"Unsupported item operation {op!r}.")


def parse_and_validate_record(
    text: str,
    *,
    blocking_threshold: str,
    timing: str,
    record_path: str = "<record>",
    is_shard: bool = False,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Parse and strictly validate a current-format auto-review Markdown record."""
    messages = config.load_messages(skill_dir)
    state_labels = messages["states"]
    state_prefix = messages["record"]["state_line_prefix"]
    known_headings = {v.strip().lower() for v in messages["record"]["section_headings"].values()}

    lines = text.splitlines()
    groups: list[dict[str, Any]] = []
    current_group: dict[str, Any] | None = None
    current_item: dict[str, Any] | None = None
    current_section: str | None = None
    section_buf: list[str] = []
    in_fence = False

    def flush_section(line_no: int) -> None:
        nonlocal current_section, section_buf
        if current_section is not None:
            assert current_item is not None
            current_item["sections"][current_section] = _strip_leading_section_heading(
                current_section, "\n".join(section_buf), known_headings
            )
            current_section = None
            section_buf = []

    def flush_item(line_no: int) -> None:
        nonlocal current_item
        if current_item is not None:
            if current_section is not None:
                raise config.AutoReviewError(
                    f"Unclosed section '{current_section}' in item {current_item['id']} ({record_path}:{line_no}).",
                    code="corrupted_record",
                    details={"file": record_path, "line": line_no, "issue": current_item["id"]},
                )
            assert current_group is not None
            current_group["items"].append(current_item)
            current_item = None

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            if current_section is not None:
                section_buf.append(line)
            continue

        if in_fence:
            if current_section is not None:
                section_buf.append(line)
            continue

        m_gbegin = GROUP_BEGIN_RE.match(stripped)
        if m_gbegin:
            if current_group is not None:
                raise config.AutoReviewError(
                    f"Incomplete group before line {idx} in {record_path}: missing group-end marker.",
                    code="incomplete_group",
                    details={"file": record_path, "line": idx, "group": current_group["meta"]},
                )
            meta = _parse_marker_json(m_gbegin.group(1), record_path, idx)
            if meta.get("version") != config.PROTOCOL_VERSION:
                raise config.AutoReviewError(
                    f"Unsupported record group version {meta.get('version')!r} in {record_path}:{idx}.",
                    code="unsupported_protocol_version",
                    details={"file": record_path, "line": idx},
                )
            current_group = {"meta": meta, "start_line": idx, "items": [], "end_meta": None}
            continue

        m_gend = GROUP_END_RE.match(stripped)
        if m_gend:
            if current_group is None:
                raise config.AutoReviewError(
                    f"Unexpected group-end marker without opening group in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            flush_item(idx)
            end_meta = _parse_marker_json(m_gend.group(1), record_path, idx)
            if end_meta.get("item_count") != len(current_group["items"]):
                raise config.AutoReviewError(
                    f"Group item_count mismatch in {record_path}:{idx}: "
                    f"end marker declares {end_meta.get('item_count')}, parsed {len(current_group['items'])}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            current_group["end_meta"] = end_meta
            current_group["end_line"] = idx
            groups.append(current_group)
            current_group = None
            continue

        m_item = ITEM_BEGIN_RE.match(stripped)
        if m_item:
            if current_group is None:
                raise config.AutoReviewError(
                    f"Item marker outside any group in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            flush_item(idx)
            imeta = _parse_marker_json(m_item.group(1), record_path, idx)
            iid = imeta.get("id")
            if not isinstance(iid, str) or not re.match(r"^ISSUE-\d{3,}$", iid):
                raise config.AutoReviewError(
                    f"Invalid item id {iid!r} in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            current_item = {
                "id": iid,
                "meta": imeta,
                "line": idx,
                "heading_id": None,
                "visible_state": None,
                "sections": {},
            }
            continue

        m_sbegin = SECTION_BEGIN_RE.match(stripped)
        if m_sbegin:
            if current_item is None:
                raise config.AutoReviewError(
                    f"Section marker outside any item in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            if current_section is not None:
                raise config.AutoReviewError(
                    f"Nested section marker '{m_sbegin.group(1)}' inside '{current_section}' in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx, "issue": current_item["id"]},
                )
            current_section = m_sbegin.group(1)
            section_buf = []
            continue

        if SECTION_END_RE.match(stripped):
            if current_section is None:
                raise config.AutoReviewError(
                    f"Unexpected end-section marker in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            flush_section(idx)
            continue

        if ANY_MARKER_RE.match(stripped):
            raise config.AutoReviewError(
                f"Malformed or unrecognized auto-review marker in {record_path}:{idx}: {stripped}",
                code="corrupted_record",
                details={"file": record_path, "line": idx},
            )

        if current_section is not None:
            section_buf.append(line)
            continue

        m_heading = ITEM_HEADING_RE.match(stripped)
        if m_heading:
            if current_item is None:
                raise config.AutoReviewError(
                    f"Unattributed item heading '{m_heading.group(1)}' without item marker in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx},
                )
            if m_heading.group(1) != current_item["id"]:
                raise config.AutoReviewError(
                    f"Item heading '{m_heading.group(1)}' does not match marker id '{current_item['id']}' in {record_path}:{idx}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": idx, "issue": current_item["id"]},
                )
            current_item["heading_id"] = m_heading.group(1)
            continue

        if current_item is not None and not is_shard:
            if line.startswith(state_prefix) and current_item["visible_state"] is None:
                current_item["visible_state"] = line[len(state_prefix) :].strip()

    if current_group is not None:
        raise config.AutoReviewError(
            f"Incomplete group starting at line {current_group['start_line']} in {record_path}: missing group-end marker.",
            code="incomplete_group",
            details={
                "file": record_path,
                "line": current_group["start_line"],
                "group": current_group["meta"],
            },
        )

    if not groups:
        raise config.AutoReviewError(
            f"Record file {record_path} contains no valid auto-review groups.",
            code="corrupted_record",
            details={"file": record_path},
        )

    # Structural and state-machine validation across groups.
    if is_shard:
        if len(groups) != 1 or groups[0]["meta"].get("kind") != "shard":
            raise config.AutoReviewError(
                f"Shard record {record_path} must contain exactly one 'shard' group.",
                code="corrupted_record",
                details={"file": record_path},
            )
        seen_ids: set[str] = set()
        for item in groups[0]["items"]:
            iid = item["id"]
            if iid in seen_ids:
                raise config.AutoReviewError(
                    f"Duplicate item {iid} in shard record {record_path}:{item['line']}.",
                    code="duplicate_item",
                    details={"file": record_path, "line": item["line"], "issue": iid},
                )
            seen_ids.add(iid)
            if "body" not in item["sections"] or not item["sections"]["body"]:
                raise config.AutoReviewError(
                    f"Missing required 'body' section for {iid} in {record_path}:{item['line']}.",
                    code="missing_section",
                    details={"file": record_path, "line": item["line"], "issue": iid},
                )
        return {
            "record_path": record_path,
            "is_shard": True,
            "groups": groups,
            "items": groups[0]["items"],
            "last_complete_pass": 0,
        }

    # Master record validation.
    first_meta = groups[0]["meta"]
    if first_meta.get("kind") != "initial" or first_meta.get("pass") != 0:
        raise config.AutoReviewError(
            f"Master record {record_path} must start with an 'initial' group (pass=0).",
            code="missing_initial_group",
            details={"file": record_path, "line": groups[0]["start_line"]},
        )

    items_history: dict[str, list[dict[str, Any]]] = {}
    latest_items: dict[str, dict[str, Any]] = {}
    initial_items: list[dict[str, Any]] = []
    expected_pass = 0

    for g_idx, grp in enumerate(groups):
        gmeta = grp["meta"]
        gkind = gmeta.get("kind")
        gpass = gmeta.get("pass")
        if gpass != expected_pass:
            raise config.AutoReviewError(
                f"Group pass sequence gap in {record_path}:{grp['start_line']}: expected pass {expected_pass}, found {gpass}.",
                code="pass_sequence_error",
                details={"file": record_path, "line": grp["start_line"]},
            )
        if g_idx == 0:
            seen_in_group: set[str] = set()
            for item in grp["items"]:
                iid = item["id"]
                imeta = item["meta"]
                if iid in seen_in_group:
                    raise config.AutoReviewError(
                        f"Duplicate item {iid} in initial group ({record_path}:{item['line']}).",
                        code="duplicate_item",
                        details={"file": record_path, "line": item["line"], "issue": iid},
                    )
                seen_in_group.add(iid)
                state = imeta.get("state")
                if state not in states.ALL_STATES:
                    raise config.AutoReviewError(
                        f"Unknown state {state!r} for {iid} in {record_path}:{item['line']}.",
                        code="unknown_state",
                        details={"file": record_path, "line": item["line"], "issue": iid},
                    )
                expected_visible = state_labels.get(state)
                if item["visible_state"] != expected_visible:
                    raise config.AutoReviewError(
                        f"Visible state mismatch for {iid} in {record_path}:{item['line']}: "
                        f"visible={item['visible_state']!r}, marker={expected_visible!r} ({state}).",
                        code="state_mismatch",
                        details={"file": record_path, "line": item["line"], "issue": iid},
                    )
                try:
                    existence, sev = states.validate_existence_and_severity(
                        imeta.get("existence"), imeta.get("severity"), allow_not_exists=False
                    )
                except ValueError as exc:
                    raise config.AutoReviewError(
                        f"Invalid initial judgment for {iid} in {record_path}:{item['line']}: {exc}",
                        code="invalid_judgment",
                        details={"file": record_path, "line": item["line"], "issue": iid},
                    ) from exc
                expected_init_state = states.initial_state_for_finding(
                    sev, blocking_threshold, timing
                )
                if state != expected_init_state:
                    raise config.AutoReviewError(
                        f"Invalid initial state for {iid} ({sev}) under timing={timing}, blocking={blocking_threshold}: "
                        f"expected '{expected_init_state}', found '{state}'.",
                        code="invalid_state_transition",
                        details={"file": record_path, "line": item["line"], "issue": iid},
                    )
                for req_sec in _required_sections_for_item(imeta):
                    if not item["sections"].get(req_sec):
                        raise config.AutoReviewError(
                            f"Missing required section '{req_sec}' for {iid} in {record_path}:{item['line']}.",
                            code="missing_section",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                enriched = {**item, "pass": 0, "group_kind": gkind}
                items_history[iid] = [enriched]
                latest_items[iid] = enriched
                initial_items.append(enriched)
        else:
            if timing == "immediate" and gpass > 1:
                raise config.AutoReviewError(
                    f"Immediate-fix mode allows at most 1 remediation group, found pass {gpass} in {record_path}:{grp['start_line']}.",
                    code="invalid_remediation_group",
                    details={"file": record_path, "line": grp["start_line"]},
                )
            if gkind not in ("remediation", "noop"):
                raise config.AutoReviewError(
                    f"Group pass {gpass} must have kind 'remediation' or 'noop', found {gkind!r} in {record_path}:{grp['start_line']}.",
                    code="corrupted_record",
                    details={"file": record_path, "line": grp["start_line"]},
                )

            expected_active = {
                iid
                for iid, it in latest_items.items()
                if not states.is_terminal_state(it["meta"]["state"], timing)
            }

            if gkind == "noop":
                if grp["items"]:
                    raise config.AutoReviewError(
                        f"No-op group pass {gpass} cannot contain items ({record_path}:{grp['start_line']}).",
                        code="invalid_noop_group",
                        details={"file": record_path, "line": grp["start_line"]},
                    )
                if expected_active:
                    raise config.AutoReviewError(
                        f"No-op group pass {gpass} declared while non-terminal items remain: {sorted(expected_active)} ({record_path}:{grp['start_line']}).",
                        code="invalid_noop_group",
                        details={
                            "file": record_path,
                            "line": grp["start_line"],
                            "pending_items": sorted(expected_active),
                        },
                    )
            else:
                if not expected_active:
                    raise config.AutoReviewError(
                        f"Remediation group pass {gpass} must be a no-op group when all items are terminal ({record_path}:{grp['start_line']}).",
                        code="invalid_remediation_group",
                        details={"file": record_path, "line": grp["start_line"]},
                    )
                seen_in_group = set()
                for item in grp["items"]:
                    iid = item["id"]
                    imeta = item["meta"]
                    if iid in seen_in_group:
                        raise config.AutoReviewError(
                            f"Duplicate item {iid} in remediation pass {gpass} ({record_path}:{item['line']}).",
                            code="duplicate_item",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    seen_in_group.add(iid)
                    if iid not in latest_items:
                        raise config.AutoReviewError(
                            f"Unknown item {iid} introduced in remediation pass {gpass} ({record_path}:{item['line']}).",
                            code="unknown_item",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    prev_state = latest_items[iid]["meta"]["state"]
                    if iid not in expected_active:
                        raise config.AutoReviewError(
                            f"Terminal item {iid} (state={prev_state}) reappeared in remediation pass {gpass} ({record_path}:{item['line']}).",
                            code="terminal_item_reentered",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    op = imeta.get("op")
                    next_state = imeta.get("state")
                    if next_state not in states.ALL_STATES:
                        raise config.AutoReviewError(
                            f"Unknown state {next_state!r} for {iid} in {record_path}:{item['line']}.",
                            code="unknown_state",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    expected_op = states.next_operation_for_state(prev_state, timing)
                    if op != expected_op or not states.is_valid_transition(
                        prev_state, str(op), next_state, timing
                    ):
                        raise config.AutoReviewError(
                            f"Illegal transition for {iid} in pass {gpass} ({record_path}:{item['line']}): "
                            f"{prev_state} --({op})--> {next_state} (expected op {expected_op}).",
                            code="invalid_state_transition",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    expected_visible = state_labels.get(next_state)
                    if item["visible_state"] != expected_visible:
                        raise config.AutoReviewError(
                            f"Visible state mismatch for {iid} in {record_path}:{item['line']}: "
                            f"visible={item['visible_state']!r}, marker={expected_visible!r} ({next_state}).",
                            code="state_mismatch",
                            details={"file": record_path, "line": item["line"], "issue": iid},
                        )
                    for req_sec in _required_sections_for_item(imeta):
                        if not item["sections"].get(req_sec):
                            raise config.AutoReviewError(
                                f"Missing required section '{req_sec}' for {iid} in {record_path}:{item['line']}.",
                                code="missing_section",
                                details={"file": record_path, "line": item["line"], "issue": iid},
                            )
                    enriched = {**item, "pass": gpass, "group_kind": gkind}
                    items_history[iid].append(enriched)
                    latest_items[iid] = enriched

                missing_items = sorted(expected_active - seen_in_group)
                if missing_items:
                    raise config.AutoReviewError(
                        f"Remediation pass {gpass} omitted active non-terminal item(s): {missing_items} ({record_path}:{grp['start_line']}).",
                        code="incomplete_item_coverage",
                        details={
                            "file": record_path,
                            "line": grp["start_line"],
                            "missing_items": missing_items,
                        },
                    )
        expected_pass += 1

    return {
        "record_path": record_path,
        "is_shard": False,
        "groups": groups,
        "last_complete_pass": expected_pass - 1,
        "initial_items": initial_items,
        "items_history": items_history,
        "latest_items": latest_items,
    }


def parse_operation_result_file(
    path: Path,
    *,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Parse an operation subagent's JSON or JSON+Markdown result file."""
    if not path.is_file():
        raise config.AutoReviewError(
            f"Expected result file does not exist: {path}",
            code="missing_result_file",
            details={"file": str(path)},
        )
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise config.AutoReviewError(
            f"Result file is empty: {path}",
            code="empty_result_file",
            details={"file": str(path)},
        )

    # Support pure JSON or bare leading JSON object followed by Markdown sections.
    judgment: dict[str, Any]
    remainder = ""
    if raw.startswith("{"):
        try:
            decoded, end_idx = json.JSONDecoder().raw_decode(raw)
        except json.JSONDecodeError as exc:
            raise config.AutoReviewError(
                f"Invalid JSON in result file {path}: {exc}",
                code="invalid_result_json",
                details={"file": str(path), "line": exc.lineno},
            ) from exc
        if not isinstance(decoded, dict):
            raise config.AutoReviewError(
                f"Result file {path} must contain a JSON object.",
                code="invalid_result_json",
                details={"file": str(path)},
            )
        judgment = decoded
        remainder = raw[end_idx:].strip()
        if not remainder:
            sections = judgment.get("sections") or {}
            if not isinstance(sections, dict):
                raise config.AutoReviewError(
                    f"'sections' in {path} must be a JSON object.",
                    code="invalid_result_format",
                    details={"file": str(path)},
                )
            return {
                "judgment": judgment,
                "sections": {k: str(v).strip() for k, v in sections.items() if v is not None},
            }
    else:
        # Standard fenced JSON block + Markdown sections format.
        m = JSON_FENCE_RE.search(raw)
        if not m:
            raise config.AutoReviewError(
                f"Result file {path} must start with a fenced ```json block or a JSON object.",
                code="invalid_result_format",
                details={"file": str(path)},
            )
        try:
            decoded = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise config.AutoReviewError(
                f"Invalid JSON block in result file {path}: {exc}",
                code="invalid_result_json",
                details={"file": str(path), "line": exc.lineno},
            ) from exc
        if not isinstance(decoded, dict):
            raise config.AutoReviewError(
                f"JSON block in {path} must be an object.",
                code="invalid_result_json",
                details={"file": str(path)},
            )
        judgment = decoded
        remainder = raw[m.end() :].strip()

    sections: dict[str, str] = {}
    if isinstance(judgment.get("sections"), dict):
        for k, v in judgment["sections"].items():
            if v is not None:
                sections[k] = str(v).strip()

    if remainder:
        remainder_lines = remainder.splitlines()
        # First pass: explicit <!-- section: name --> markers outside fenced code blocks.
        if _has_explicit_result_section(remainder_lines):
            cur_name: str | None = None
            buf: list[str] = []
            fence: tuple[str, int] | None = None
            for line in remainder_lines:
                st = line.strip()
                fence, in_fence = _step_fence(st, fence)
                if in_fence:
                    if cur_name is not None:
                        buf.append(line)
                    continue
                ms = RESULT_SECTION_RE.match(st)
                if ms:
                    if cur_name is not None:
                        sections[cur_name] = "\n".join(buf).strip()
                    cur_name = ms.group(1)
                    buf = []
                    continue
                if RESULT_END_SECTION_RE.match(st):
                    if cur_name is not None:
                        sections[cur_name] = "\n".join(buf).strip()
                        cur_name = None
                        buf = []
                    continue
                if cur_name is not None:
                    buf.append(line)
            if cur_name is not None:
                sections[cur_name] = "\n".join(buf).strip()
        else:
            # Fallback: map #### Heading lines using localized section_headings.
            messages = config.load_messages(skill_dir)
            heading_to_key = {
                v.strip().lower(): k for k, v in messages["record"]["section_headings"].items()
            }
            cur_name = None
            buf = []
            fence = None
            for line in remainder_lines:
                st = line.strip()
                fence, in_fence = _step_fence(st, fence)
                if in_fence:
                    if cur_name is not None:
                        buf.append(line)
                    continue
                hm = re.match(r"^#{3,4}\s+(.*)$", st)
                if hm:
                    candidate = hm.group(1).strip().lower()
                    if candidate in heading_to_key:
                        if cur_name is not None:
                            sections[cur_name] = "\n".join(buf).strip()
                        cur_name = heading_to_key[candidate]
                        buf = []
                        continue
                if cur_name is not None:
                    buf.append(line)
            if cur_name is not None:
                sections[cur_name] = "\n".join(buf).strip()

    # Strip duplicated leading #### heading line inside explicit marker sections.
    messages = config.load_messages(skill_dir)
    known_headings = {v.strip().lower() for v in messages["record"]["section_headings"].values()}
    for k, val in list(sections.items()):
        sections[k] = _strip_leading_section_heading(k, val, known_headings)

    return {"judgment": judgment, "sections": sections}


def _step_fence(
    stripped: str, fence: tuple[str, int] | None
) -> tuple[tuple[str, int] | None, bool]:
    """Advance Markdown fenced-code state (``` or ~~~) for a stripped line."""
    if fence is not None:
        fence_char, fence_len = fence
        if len(stripped) >= fence_len and stripped == fence_char * len(stripped):
            return None, True
        return fence, True
    m = FENCE_OPEN_RE.match(stripped)
    if m:
        marker, info = m.group(1), m.group(2)
        if marker[0] == "~" or "`" not in info:
            return (marker[0], len(marker)), True
    return None, False


def _has_explicit_result_section(lines: list[str]) -> bool:
    """Return True if any explicit <!-- section: ... --> marker appears outside code fences."""
    fence: tuple[str, int] | None = None
    for line in lines:
        st = line.strip()
        fence, in_fence = _step_fence(st, fence)
        if in_fence:
            continue
        if RESULT_SECTION_RE.match(st):
            return True
    return False


def _strip_leading_section_heading(key: str, text: str, known_headings: set[str]) -> str:
    cleaned = text.strip()
    vlines = cleaned.splitlines()
    if vlines and re.match(r"^#{3,4}\s+", vlines[0].strip()):
        heading_txt = re.sub(r"^#{3,4}\s+", "", vlines[0].strip()).strip().lower()
        if heading_txt in known_headings or heading_txt == key:
            return "\n".join(vlines[1:]).strip()
    return cleaned


def _render_section(name: str, heading: str, body: str) -> str:
    return (
        f"<!-- auto-review:section {name} -->\n"
        f"#### {heading}\n"
        f"{body.strip()}\n"
        f"<!-- auto-review:end-section -->"
    )


def _format_targets_dimensions_lines(
    targets_map: dict[str, list[str]],
    dim_standards: dict[str, dict[str, Any]],
    messages: dict[str, Any],
) -> list[str]:
    rec = messages["record"]
    all_dims: list[str] = []
    for dim_list in targets_map.values():
        for d in dim_list:
            if d not in all_dims:
                all_dims.append(d)
    dim_names = [
        dim_standards[d]["name"] if d in dim_standards else d for d in all_dims
    ]
    lines: list[str] = []
    if list(targets_map.keys()) != ["default"]:
        lines.append(f"- {rec['meta_targets']}: {', '.join(targets_map.keys())}")
    if dim_names:
        lines.append(f"- {rec['meta_dimensions']}: {', '.join(dim_names)}")
    return lines


def render_group_markdown(
    *,
    group_meta: dict[str, Any],
    items: list[dict[str, Any]],
    dim_standards: dict[str, dict[str, Any]],
    skill_dir: Path = config.SKILL_DIR,
    include_doc_header: bool = False,
    doc_title: str | None = None,
) -> str:
    """Render one complete record group with stable machine markers."""
    messages = config.load_messages(skill_dir)
    rec = messages["record"]
    state_labels = messages["states"]
    existence_labels = rec["existence_labels"]
    sec_headings = rec["section_headings"]

    out: list[str] = []
    if include_doc_header and doc_title:
        out.append(f"# {doc_title}")
        out.append("")

    kind = group_meta["kind"]
    out.append(f"<!-- auto-review:group {_json_compact(group_meta)} -->")
    if kind == "initial":
        out.append(f"## {rec['group_initial']}")
    elif kind == "shard":
        out.append(f"## {rec['group_shard'].format(group_id=group_meta.get('group_id', ''))}")
    else:
        out.append(f"## {rec['group_remediation'].format(pass_num=group_meta['pass'])}")
    out.append("")

    if kind == "noop":
        reason_key = group_meta.get("reason", "all_terminal")
        reason_map = {
            "no_findings": rec["noop_no_findings"],
            "all_terminal": rec["noop_all_terminal"],
            "no_blocking": rec["noop_no_blocking"],
        }
        out.append(reason_map.get(reason_key, str(reason_key)))
        out.append("")
    elif not items:
        out.append(rec["no_findings_text"])
        out.append("")
    else:
        for item in items:
            imeta = item["meta"]
            sections = item["sections"]
            out.append(f"<!-- auto-review:item {_json_compact(imeta)} -->")
            out.append(f"### {imeta['id']}")
            if kind != "shard":
                st = imeta["state"]
                out.append(f"{rec['state_line_prefix']}{state_labels[st]}")
            out.append(
                f"- {rec['meta_existence']}: {existence_labels[imeta['existence']]}"
            )
            out.append(f"- {rec['meta_severity']}: {imeta['severity']}")
            if kind != "shard":
                blk = rec["yes"] if imeta.get("blocking") else rec["no"]
                out.append(f"- {rec['meta_blocking']}: {blk}")
            if imeta.get("targets"):
                out.extend(
                    _format_targets_dimensions_lines(imeta["targets"], dim_standards, messages)
                )
            if imeta.get("sources"):
                out.append(f"- {rec['meta_sources']}: {', '.join(imeta['sources'])}")
            if imeta.get("fix_start_commit"):
                out.append(f"- {rec['meta_fix_commit']}: `{imeta['fix_start_commit']}`")
            if imeta.get("non_blocking_residuals"):
                summary_parts = [
                    f"{r['check']}({r['severity']}): {r['detail']}"
                    for r in imeta["non_blocking_residuals"]
                ]
                out.append(
                    f"- {rec['meta_non_blocking_residuals']}: {'; '.join(summary_parts)}"
                )
            out.append("")

            # Emit sections in deterministic canonical order.
            ordered_keys = [
                "body",
                "problem_confirmation",
                "review_of_previous",
                "assessment",
                "fix_summary",
                "skip_reason",
                "fix_review",
                "rejection_reason",
            ]
            for skey in ordered_keys:
                if sections.get(skey):
                    out.append(_render_section(skey, sec_headings[skey], sections[skey]))
                    out.append("")

    end_meta = {
        "version": config.PROTOCOL_VERSION,
        "kind": kind,
        "round": group_meta["round"],
        "chain": group_meta["chain"],
        "pass": group_meta["pass"],
        "item_count": len(items),
    }
    out.append(f"<!-- auto-review:group-end {_json_compact(end_meta)} -->")
    out.append("")
    return "\n".join(out)


def _git_show_file(repo_root: Path, commit: str, rel_path: str) -> str | None:
    proc = subprocess.run(
        ["git", "show", f"{commit}:{rel_path}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return proc.stdout
    return None


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".auto-review-write-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def append_group_safely(
    *,
    repo_root: Path,
    record_rel_path: str,
    group_meta: dict[str, Any],
    items: list[dict[str, Any]],
    dim_standards: dict[str, dict[str, Any]],
    blocking_threshold: str,
    timing: str,
    is_shard: bool = False,
    baseline_text: str | None = None,
    baseline_commit: str | None = None,
    doc_title: str | None = None,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Verify historical prefix integrity, handle idempotent re-entry, and atomically append a group."""
    target = (repo_root / record_rel_path).resolve()
    if not target.is_relative_to(repo_root.resolve()):
        raise config.AutoReviewError(
            f"Record path escapes repository root: {record_rel_path}",
            code="invalid_record_path",
        )

    # Determine expected historical prefix from Git start commit (preferred) or dispatch baseline.
    expected_prefix: str | None = None
    if baseline_commit:
        git_text = _git_show_file(repo_root, baseline_commit, record_rel_path)
        if git_text is not None:
            expected_prefix = git_text
    if expected_prefix is None and baseline_text is not None:
        expected_prefix = baseline_text

    existing_text = target.read_text(encoding="utf-8") if target.is_file() else ""

    if expected_prefix:
        if not existing_text.startswith(expected_prefix):
            raise config.AutoReviewError(
                f"Historical prefix tampering detected in {record_rel_path}: existing content no longer "
                "preserves the verified upstream prefix. Refusing to overwrite or append.",
                code="prefix_tampered",
                details={"file": record_rel_path},
            )
        tail = existing_text[len(expected_prefix) :]
        if tail.strip():
            # Existing file already has appended content after baseline; validate full file.
            parsed_existing = parse_and_validate_record(
                existing_text,
                blocking_threshold=blocking_threshold,
                timing=timing,
                record_path=record_rel_path,
                is_shard=is_shard,
                skill_dir=skill_dir,
            )
            if is_shard or parsed_existing["last_complete_pass"] >= group_meta["pass"]:
                return {
                    "ok": True,
                    "idempotent": True,
                    "record_path": record_rel_path,
                    "pass": group_meta["pass"],
                    "item_count": len(items),
                }
            raise config.AutoReviewError(
                f"Unexpected trailing content in {record_rel_path} after baseline prefix.",
                code="corrupted_record",
                details={"file": record_rel_path},
            )
    elif existing_text.strip():
        # Initial / shard creation when file already exists: check idempotency vs conflict.
        parsed_existing = parse_and_validate_record(
            existing_text,
            blocking_threshold=blocking_threshold,
            timing=timing,
            record_path=record_rel_path,
            is_shard=is_shard,
            skill_dir=skill_dir,
        )
        if is_shard:
            return {
                "ok": True,
                "idempotent": True,
                "record_path": record_rel_path,
                "pass": 0,
                "item_count": len(parsed_existing["items"]),
            }
        if group_meta["pass"] == 0 and parsed_existing["last_complete_pass"] >= 0:
            return {
                "ok": True,
                "idempotent": True,
                "record_path": record_rel_path,
                "pass": 0,
                "item_count": len(parsed_existing["initial_items"]),
            }

    include_header = not bool(existing_text.strip())
    rendered_group = render_group_markdown(
        group_meta=group_meta,
        items=items,
        dim_standards=dim_standards,
        skill_dir=skill_dir,
        include_doc_header=include_header,
        doc_title=doc_title,
    )

    if existing_text:
        sep = "" if existing_text.endswith("\n\n") else ("\n" if existing_text.endswith("\n") else "\n\n")
        new_content = f"{existing_text}{sep}{rendered_group}"
    else:
        new_content = rendered_group

    # Validate the resulting full document before atomically writing it to disk.
    parse_and_validate_record(
        new_content,
        blocking_threshold=blocking_threshold,
        timing=timing,
        record_path=record_rel_path,
        is_shard=is_shard,
        skill_dir=skill_dir,
    )
    _atomic_write_text(target, new_content)

    return {
        "ok": True,
        "idempotent": False,
        "record_path": record_rel_path,
        "pass": group_meta["pass"],
        "kind": group_meta["kind"],
        "item_count": len(items),
        "sha256": _sha256_text(new_content),
    }


def _normalize_finding_targets(
    raw_targets: Any,
    target_map: dict[str, dict[str, Any]],
    dim_standards: dict[str, dict[str, Any]],
    context: str,
) -> dict[str, list[str]]:
    """Validate and normalize per-target canonical dimension ID mappings."""
    if not isinstance(raw_targets, dict) or not raw_targets:
        raise config.AutoReviewError(
            f"{context}: 'targets' must be a non-empty object mapping target_id -> list of dimension IDs.",
            code="invalid_result_format",
        )
    cleaned: dict[str, list[str]] = {}
    for tid, dims in raw_targets.items():
        if tid not in target_map:
            raise config.AutoReviewError(
                f"{context}: unknown target_id {tid!r}; valid targets: {sorted(target_map.keys())}.",
                code="invalid_result_format",
            )
        if not isinstance(dims, list):
            raise config.AutoReviewError(
                f"{context}: targets[{tid!r}] must be a list of dimension IDs.",
                code="invalid_result_format",
            )
        allowed_dims = set(target_map[tid].get("dimensions") or [])
        if not allowed_dims:
            # General holistic review target: no fixed dimensions configured.
            if dims:
                raise config.AutoReviewError(
                    f"{context}: target {tid!r} uses general holistic review (dimensions=[]); targets[{tid!r}] must be [].",
                    code="invalid_result_format",
                )
            cleaned[tid] = []
            continue
        if not dims:
            raise config.AutoReviewError(
                f"{context}: targets[{tid!r}] must be a non-empty list of dimension IDs.",
                code="invalid_result_format",
            )
        uniq: list[str] = []
        for d in dims:
            if not isinstance(d, str) or d not in dim_standards or d not in allowed_dims:
                raise config.AutoReviewError(
                    f"{context}: dimension {d!r} is not valid for target {tid!r}; allowed: {sorted(allowed_dims)}.",
                    code="invalid_result_format",
                )
            if d not in uniq:
                uniq.append(d)
        cleaned[tid] = uniq
    return cleaned


def _format_finding_body(
    finding: dict[str, Any],
    messages: dict[str, Any] | None = None,
) -> str:
    """Build structured Markdown body from a finding entry if raw body text is not directly supplied."""
    if isinstance(finding.get("body"), str) and finding["body"].strip():
        return finding["body"].strip()
    rec = (messages or {}).get("record", {})
    body_fields = rec.get("body_fields") or {}
    line_tpl = rec.get("body_field_line", "- **{label}:** {value}")
    parts: list[str] = []
    for key, default_label in (
        ("location", "Location"),
        ("problem", "Problem & Root Cause"),
        ("evidence", "Verification Evidence"),
        ("fix_proposal", "Proposed Fix"),
        ("dimension_fields", "Dimension-Specific Fields"),
    ):
        label = body_fields.get(key, default_label)
        val = finding.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(line_tpl.format(label=label, value=val.strip()))
        elif isinstance(val, dict) and val:
            sub = "; ".join(f"{k}={v}" for k, v in val.items())
            parts.append(line_tpl.format(label=label, value=sub))
    if not parts:
        raise config.AutoReviewError(
            "Finding must provide either a non-empty 'body' Markdown string or structured location/problem/evidence/fix_proposal fields.",
            code="invalid_result_format",
        )
    return "\n".join(parts)


def _commit_initial_or_synthesis_findings(
    meta_source: dict[str, Any],
    result_path: Path,
    *,
    repo_root: Path,
    skill_dir: Path = config.SKILL_DIR,
    default_single_unit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate an initial/synthesis findings file and atomically write the official review record."""
    role = meta_source["role"]
    blocking = meta_source["blocking"]
    timing = meta_source["timing"]
    record_rel_path = meta_source["record_path"]
    target_map = meta_source["target_map"]
    dim_standards = meta_source["dim_standards"]
    messages = config.load_messages(skill_dir)
    rec = messages["record"]

    parsed_res = parse_operation_result_file(result_path, skill_dir=skill_dir)
    judgment = parsed_res["judgment"]
    findings = judgment.get("findings")
    if not isinstance(findings, list):
        raise config.AutoReviewError(
            f"Consolidated result {result_path} must provide a 'findings' list (may be empty []).",
            code="invalid_result_format",
            details={"file": str(result_path)},
        )

    is_shard = role == "initial" and not meta_source.get("is_master_record", True)
    op_name = "initial" if role == "initial" else "synthesis"
    items_to_write: list[dict[str, Any]] = []
    for idx, finding in enumerate(findings, start=1):
        if not isinstance(finding, dict):
            raise config.AutoReviewError(
                f"findings[{idx - 1}] must be a JSON object.",
                code="invalid_result_format",
            )
        fctx = f"findings[{idx - 1}]"
        try:
            existence, sev = states.validate_existence_and_severity(
                finding.get("existence", "exists"),
                finding.get("severity"),
                allow_not_exists=False,
            )
        except ValueError as exc:
            raise config.AutoReviewError(
                f"{fctx}: {exc}", code="invalid_judgment"
            ) from exc

        raw_targets = finding.get("targets")
        if raw_targets is None and default_single_unit is not None:
            raw_targets = {
                default_single_unit["target_id"]: list(default_single_unit["dimension_ids"])
            }
        norm_targets = _normalize_finding_targets(
            raw_targets, target_map, dim_standards, fctx
        )

        raw_sources = finding.get("sources")
        if (raw_sources is None or raw_sources == []) and default_single_unit is not None:
            sources: list[str] = [default_single_unit["unit_id"]]
        else:
            sources = raw_sources or []
        if not isinstance(sources, list) or any(not isinstance(s, str) for s in sources):
            raise config.AutoReviewError(
                f"{fctx}.sources must be a list of strings.", code="invalid_result_format"
            )
        body_text = _format_finding_body(finding, messages)
        issue_id = f"ISSUE-{idx:03d}"
        imeta: dict[str, Any] = {
            "id": issue_id,
            "op": op_name,
            "existence": existence,
            "severity": sev,
            "targets": norm_targets,
            "sources": sources,
        }
        if not is_shard:
            imeta["state"] = states.initial_state_for_finding(sev, blocking, timing)
            imeta["blocking"] = (
                states.is_blocking_severity(sev, blocking) if existence == "exists" else False
            )
        items_to_write.append({"meta": imeta, "sections": {"body": body_text}})

    group_meta: dict[str, Any] = {
        "version": config.PROTOCOL_VERSION,
        "kind": "shard" if is_shard else "initial",
        "round": meta_source["round"],
        "chain": meta_source["chain"],
        "pass": 0,
        "timing": timing,
    }
    if is_shard:
        group_meta["group_id"] = meta_source.get("group_id", "")

    chain_label = "" if meta_source["chain"] == "shared" else f", {meta_source['chain']}"
    doc_title = (
        rec["shard_title"].format(
            round=meta_source["round"], group_id=meta_source.get("group_id", "")
        )
        if is_shard
        else rec["doc_title"].format(round=meta_source["round"], chain_label=chain_label)
    )

    return append_group_safely(
        repo_root=repo_root,
        record_rel_path=record_rel_path,
        group_meta=group_meta,
        items=items_to_write,
        dim_standards=dim_standards,
        blocking_threshold=blocking,
        timing=timing,
        is_shard=is_shard,
        doc_title=doc_title,
        skill_dir=skill_dir,
    )


def _cleanup_temp_input_file(input_path: Path, repo_root: Path) -> None:
    """Safely remove a temporary result file only when strictly inside a system temp dir and outside repo_root."""
    try:
        resolved = input_path.expanduser().resolve()
        repo_resolved = repo_root.resolve()
        if not resolved.is_file():
            return
        if resolved == repo_resolved or resolved.is_relative_to(repo_resolved):
            return
        temp_roots = {Path(tempfile.gettempdir()).resolve()}
        posix_tmp = Path("/tmp")
        if posix_tmp.exists():
            temp_roots.add(posix_tmp.resolve())
        if any(resolved.is_relative_to(root) and resolved != root for root in temp_roots):
            resolved.unlink(missing_ok=True)
    except OSError:
        pass


def commit_single_initial_record(
    ctx: dict[str, Any],
    input_path: Path,
    *,
    repo_root: Path,
    cleanup_input: bool = False,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Directly validate and commit a single-unit initial review result without a dispatch manifest."""
    if not isinstance(ctx, dict):
        raise config.AutoReviewError("Single-unit record context must be a JSON object.", code="invalid_context")
    if ctx.get("protocol_version") != config.PROTOCOL_VERSION:
        raise config.AutoReviewError(
            f"Unsupported context protocol_version {ctx.get('protocol_version')!r}; expected {config.PROTOCOL_VERSION}.",
            code="unsupported_protocol_version",
        )
    if ctx.get("role") != "initial":
        raise config.AutoReviewError(
            f"Direct record --input is only supported for single-unit initial review nodes, got role={ctx.get('role')!r}.",
            code="invalid_context",
        )
    for req in ("round", "chain", "record_path", "blocking", "timing", "target_map", "dim_standards"):
        if req not in ctx:
            raise config.AutoReviewError(
                f"Single-unit record context missing required field '{req}'.",
                code="invalid_context",
            )
    units = ctx.get("units") or []
    if not isinstance(units, list) or len(units) != 1:
        raise config.AutoReviewError(
            f"Direct record --input requires exactly 1 initial review unit, got {len(units) if isinstance(units, list) else 'invalid'}.",
            code="invalid_context",
        )

    res = _commit_initial_or_synthesis_findings(
        ctx,
        input_path,
        repo_root=repo_root,
        skill_dir=skill_dir,
        default_single_unit=units[0],
    )
    if cleanup_input:
        _cleanup_temp_input_file(input_path, repo_root)
    return res


def commit_batch_record(
    manifest_path: Path,
    *,
    repo_root: Path,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Validate all collected results referenced by a dispatch manifest and commit one official group."""
    if not manifest_path.is_file():
        raise config.AutoReviewError(
            f"Dispatch manifest not found: {manifest_path}",
            code="manifest_not_found",
            details={"file": str(manifest_path)},
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("protocol_version") != config.PROTOCOL_VERSION:
        raise config.AutoReviewError(
            f"Unsupported manifest protocol_version {manifest.get('protocol_version')!r}.",
            code="unsupported_protocol_version",
        )

    role = manifest["role"]
    blocking = manifest["blocking"]
    timing = manifest["timing"]
    record_rel_path = manifest["record_path"]
    target_map = manifest["target_map"]
    dim_standards = manifest["dim_standards"]

    if role in ("initial", "synthesis"):
        # Verify all expected unit result files exist for initial review before accepting consolidation.
        default_unit: dict[str, Any] | None = None
        if role == "initial":
            manifest_tasks = manifest.get("tasks", [])
            missing_units = [
                t["unit_id"]
                for t in manifest_tasks
                if not Path(t["result_path"]).is_file()
            ]
            if missing_units:
                raise config.AutoReviewError(
                    f"Cannot commit initial review record while unit result(s) are missing: {missing_units}.",
                    code="missing_unit_results",
                    details={"missing_units": missing_units},
                )
            if len(manifest_tasks) == 1:
                default_unit = manifest_tasks[0]

        res = _commit_initial_or_synthesis_findings(
            manifest,
            Path(manifest["consolidated_result_path"]),
            repo_root=repo_root,
            skill_dir=skill_dir,
            default_single_unit=default_unit,
        )
        _cleanup_manifest_temp_dir(manifest)
        return res

    if role == "remediation":
        tasks = manifest.get("tasks") or []
        pass_num = manifest["pass"]
        baseline_text = manifest.get("baseline_text")
        baseline_commit = manifest.get("baseline_commit")
        execution_mode = manifest.get("execution_mode", "isolated-branches")

        errors: list[dict[str, Any]] = []
        items_to_write = []

        for task in tasks:
            issue_id = task["issue_id"]
            expected_op = task["operation"]
            rpath = Path(task["result_path"])
            try:
                parsed = parse_operation_result_file(rpath, skill_dir=skill_dir)
                j = parsed["judgment"]
                secs = parsed["sections"]

                if j.get("issue") != issue_id:
                    raise config.AutoReviewError(
                        f"Result file belongs to issue {j.get('issue')!r}, expected {issue_id!r}.",
                        code="task_ownership_mismatch",
                    )
                if j.get("operation") != expected_op:
                    raise config.AutoReviewError(
                        f"Result operation {j.get('operation')!r} does not match expected {expected_op!r}.",
                        code="operation_mismatch",
                    )

                item_targets = task["targets"]
                if j.get("targets") is not None:
                    item_targets = _normalize_finding_targets(
                        j["targets"], target_map, dim_standards, issue_id
                    )

                if expected_op == "meta-review":
                    skip_ver = bool(task.get("skip_verification", False))
                    adv = states.advance_meta_review(
                        task["prev_judgment"],
                        j,
                        blocking,
                        skip_verification=skip_ver,
                    )
                    for req_sec in REQUIRED_SECTIONS_BY_OP["meta-review"]:
                        if not secs.get(req_sec):
                            raise config.AutoReviewError(
                                f"Missing required Markdown section '{req_sec}'.",
                                code="missing_section",
                            )
                    imeta = {
                        "id": issue_id,
                        "op": "meta-review",
                        "state": adv["next_state"],
                        "existence": adv["existence"],
                        "severity": adv["severity"],
                        "blocking": adv["blocking"],
                        "targets": item_targets,
                        "skip_verification": skip_ver,
                        "derived_agreement": adv["derived_agreement"],
                    }
                    kept_secs = {
                        "review_of_previous": secs["review_of_previous"],
                        "assessment": secs["assessment"],
                    }

                elif expected_op == "fix":
                    adv = states.advance_fix(j, blocking, timing)
                    req_key = "fix_applied" if adv["applied"] else "fix_skipped"
                    for req_sec in REQUIRED_SECTIONS_BY_OP[req_key]:
                        if not secs.get(req_sec):
                            raise config.AutoReviewError(
                                f"Missing required Markdown section '{req_sec}'.",
                                code="missing_section",
                            )
                    imeta = {
                        "id": issue_id,
                        "op": "fix",
                        "state": adv["next_state"],
                        "existence": adv["existence"],
                        "severity": adv["severity"],
                        "blocking": adv["blocking"],
                        "targets": item_targets,
                        "applied": adv["applied"],
                        "intentionally_skipped": adv["intentionally_skipped"],
                    }
                    if adv["applied"] and execution_mode == "isolated-branches" and baseline_commit:
                        imeta["fix_start_commit"] = baseline_commit
                    kept_secs = {"problem_confirmation": secs["problem_confirmation"]}
                    if adv["applied"]:
                        kept_secs["fix_summary"] = secs["fix_summary"]
                    else:
                        kept_secs["skip_reason"] = secs["skip_reason"]

                elif expected_op == "fix-review":
                    adv = states.advance_fix_review(j, blocking)
                    req_key = "fix-review_pass" if adv["next_state"] == "resolved" else "fix-review_fail"
                    for req_sec in REQUIRED_SECTIONS_BY_OP[req_key]:
                        if not secs.get(req_sec):
                            raise config.AutoReviewError(
                                f"Missing required Markdown section '{req_sec}'.",
                                code="missing_section",
                            )
                    imeta = {
                        "id": issue_id,
                        "op": "fix-review",
                        "state": adv["next_state"],
                        "existence": adv["existence"],
                        "severity": adv["severity"],
                        "blocking": adv["blocking"],
                        "targets": item_targets,
                        "checks": adv["checks"],
                        "outcome": adv["outcome"],
                    }
                    if adv["non_blocking_residuals"]:
                        imeta["non_blocking_residuals"] = adv["non_blocking_residuals"]
                    kept_secs = {
                        "problem_confirmation": secs["problem_confirmation"],
                        "fix_review": secs["fix_review"],
                    }
                    if secs.get("rejection_reason"):
                        kept_secs["rejection_reason"] = secs["rejection_reason"]

                elif expected_op == "fix-meta-review":
                    adv = states.advance_fix_meta_review(task["prev_checks"], j, blocking)
                    for req_sec in REQUIRED_SECTIONS_BY_OP["fix-meta-review"]:
                        if not secs.get(req_sec):
                            raise config.AutoReviewError(
                                f"Missing required Markdown section '{req_sec}'.",
                                code="missing_section",
                            )
                    imeta = {
                        "id": issue_id,
                        "op": "fix-meta-review",
                        "state": adv["next_state"],
                        "existence": adv["existence"],
                        "severity": adv["severity"],
                        "blocking": adv["blocking"],
                        "targets": item_targets,
                        "checks": adv["checks"],
                        "outcome": adv["outcome"],
                        "agreed": adv["agreed"],
                    }
                    if adv["non_blocking_residuals"]:
                        imeta["non_blocking_residuals"] = adv["non_blocking_residuals"]
                    kept_secs = {
                        "problem_confirmation": secs["problem_confirmation"],
                        "review_of_previous": secs["review_of_previous"],
                        "assessment": secs["assessment"],
                    }
                else:
                    raise config.AutoReviewError(f"Unsupported operation {expected_op!r}.")

                items_to_write.append({"meta": imeta, "sections": kept_secs})
            except (config.AutoReviewError, ValueError) as exc:
                msg = exc.message if isinstance(exc, config.AutoReviewError) else str(exc)
                errors.append({"issue": issue_id, "operation": expected_op, "file": str(rpath), "error": msg})

        if errors:
            raise config.AutoReviewError(
                f"Validation failed for {len(errors)} remediation item(s); fix only the reported items and re-run record.",
                code="batch_validation_failed",
                details={"item_errors": errors},
            )

        group_meta = {
            "version": config.PROTOCOL_VERSION,
            "kind": "remediation",
            "round": manifest["round"],
            "chain": manifest["chain"],
            "pass": pass_num,
            "timing": timing,
        }
        res = append_group_safely(
            repo_root=repo_root,
            record_rel_path=record_rel_path,
            group_meta=group_meta,
            items=items_to_write,
            dim_standards=dim_standards,
            blocking_threshold=blocking,
            timing=timing,
            is_shard=False,
            baseline_text=baseline_text,
            baseline_commit=baseline_commit,
            skill_dir=skill_dir,
        )
        _cleanup_manifest_temp_dir(manifest)
        return res

    raise config.AutoReviewError(f"Unsupported manifest role {role!r}.")


def _cleanup_manifest_temp_dir(manifest: dict[str, Any]) -> None:
    temp_dir_str = manifest.get("temp_dir")
    if not temp_dir_str:
        return
    temp_dir = Path(temp_dir_str)
    sys_tmp = Path(tempfile.gettempdir()).resolve()
    try:
        resolved = temp_dir.resolve()
        if resolved.is_relative_to(sys_tmp) and resolved != sys_tmp and resolved.name.startswith("auto-review-"):
            import shutil

            shutil.rmtree(resolved, ignore_errors=True)
    except Exception:
        pass


def summarize_workflow(
    workflow_path: Path,
    *,
    repo_root: Path,
    skill_dir: Path = config.SKILL_DIR,
) -> dict[str, Any]:
    """Read workflow snapshot, validate all expected master records, and compute convergence summary."""
    snapshot = render.read_workflow_snapshot(workflow_path)
    artifacts = snapshot["artifacts"]

    rounds_summary: list[dict[str, Any]] = []
    incomplete_execution: list[dict[str, Any]] = []
    all_uncertain: list[dict[str, Any]] = []
    all_unresolved_non_blocking: list[dict[str, Any]] = []

    by_chain: dict[str, list[dict[str, Any]]] = {}

    for art in artifacts:
        chain = art["chain"]
        rnd = art["round"]
        master_rel = art["master_record"]
        expected_passes = art["expected_passes"]
        timing = art["timing"]
        blocking = art["blocking"]
        master_file = repo_root / master_rel

        if not master_file.is_file():
            inc = {
                "chain": chain,
                "round": rnd,
                "record_path": master_rel,
                "reason": "master_record_missing",
                "expected_passes": expected_passes,
                "completed_passes": -1,
            }
            incomplete_execution.append(inc)
            entry = {
                "chain": chain,
                "round": rnd,
                "record_path": master_rel,
                "complete": False,
                "round_converged": False,
                "missing": True,
            }
            rounds_summary.append(entry)
            by_chain.setdefault(chain, []).append(entry)
            continue

        parsed = parse_and_validate_record(
            master_file.read_text(encoding="utf-8"),
            blocking_threshold=blocking,
            timing=timing,
            record_path=master_rel,
            is_shard=False,
            skill_dir=skill_dir,
        )

        completed_passes = parsed["last_complete_pass"]
        complete = completed_passes >= expected_passes
        if not complete:
            incomplete_execution.append(
                {
                    "chain": chain,
                    "round": rnd,
                    "record_path": master_rel,
                    "reason": "missing_remediation_passes",
                    "expected_passes": expected_passes,
                    "completed_passes": completed_passes,
                }
            )

        # Initial severity distribution (distinct from final states).
        initial_dist = {s: 0 for s in states.SEVERITIES}
        for init_item in parsed["initial_items"]:
            sev = init_item["meta"]["severity"]
            if sev in initial_dist:
                initial_dist[sev] += 1

        categories: dict[str, list[dict[str, Any]]] = {
            "resolved": [],
            "fixed": [],
            "dismissed": [],
            "unresolved_blocking": [],
            "unresolved_non_blocking": [],
            "uncertain": [],
        }

        for iid, item in parsed["latest_items"].items():
            imeta = item["meta"]
            st = imeta["state"]
            ref = {
                "id": iid,
                "record_path": master_rel,
                "line": item["line"],
                "state": st,
                "severity": imeta["severity"],
                "existence": imeta["existence"],
            }
            if st == "resolved":
                categories["resolved"].append(ref)
                if imeta.get("non_blocking_residuals"):
                    for res_item in imeta["non_blocking_residuals"]:
                        nb_entry = {
                            "id": iid,
                            "record_path": master_rel,
                            "line": item["line"],
                            "severity": res_item["severity"],
                            "check": res_item["check"],
                            "detail": res_item["detail"],
                        }
                        categories["unresolved_non_blocking"].append(nb_entry)
                        all_unresolved_non_blocking.append({**nb_entry, "chain": chain, "round": rnd})
            elif st == "fixed":
                categories["fixed"].append(ref)
            elif st == "consensus_rejected":
                categories["dismissed"].append(ref)
            elif st == "consensus_uncertain":
                categories["uncertain"].append(ref)
                all_uncertain.append({**ref, "chain": chain, "round": rnd})
            elif st in ("exempt_non_blocking", "consensus_non_blocking", "non_blocking"):
                categories["unresolved_non_blocking"].append(ref)
                all_unresolved_non_blocking.append({**ref, "chain": chain, "round": rnd})
            elif st == "intentionally_skipped" or imeta.get("blocking") or st in (
                "consensus_confirmed",
                "fixed_pending_review",
                "fixed_pending_meta_review",
                "pending_fix",
            ):
                categories["unresolved_blocking"].append(ref)
            else:
                categories["unresolved_non_blocking"].append(ref)
                all_unresolved_non_blocking.append({**ref, "chain": chain, "round": rnd})

        round_converged = (
            complete
            and not categories["unresolved_blocking"]
            and not categories["uncertain"]
        )

        entry = {
            "chain": chain,
            "round": rnd,
            "record_path": master_rel,
            "timing": timing,
            "blocking": blocking,
            "expected_passes": expected_passes,
            "completed_passes": completed_passes,
            "complete": complete,
            "initial_finding_count": len(parsed["initial_items"]),
            "initial_severity_distribution": initial_dist,
            "counts": {k: len(v) for k, v in categories.items()},
            "details": categories,
            "round_converged": round_converged,
        }
        rounds_summary.append(entry)
        by_chain.setdefault(chain, []).append(entry)

    # Global convergence: all expected artifacts complete, no consensus-uncertain items,
    # and the final round of every chain converged (no unresolved blocking issues).
    final_round_ok = True
    final_unresolved_blocking: list[dict[str, Any]] = []
    earlier_round_carryover: list[dict[str, Any]] = []
    for chain, entries in by_chain.items():
        entries_sorted = sorted(entries, key=lambda e: e["round"])
        final_entry = entries_sorted[-1]
        if not final_entry["round_converged"]:
            final_round_ok = False
        if not final_entry.get("missing"):
            for item_ref in final_entry["details"]["unresolved_blocking"]:
                final_unresolved_blocking.append(
                    {**item_ref, "chain": chain, "round": final_entry["round"]}
                )
        for earlier in entries_sorted[:-1]:
            if earlier.get("missing"):
                continue
            carry = earlier["details"]["unresolved_blocking"]
            if carry:
                earlier_round_carryover.append(
                    {
                        "chain": chain,
                        "round": earlier["round"],
                        "record_path": earlier["record_path"],
                        "items": carry,
                    }
                )

    converged = not incomplete_execution and not all_uncertain and final_round_ok
    return {
        "ok": True,
        "workflow": str(workflow_path),
        "converged": converged,
        "incomplete_execution": incomplete_execution,
        "unresolved_blocking": final_unresolved_blocking,
        "uncertain": all_uncertain,
        "unresolved_non_blocking": all_unresolved_non_blocking,
        "earlier_round_carryover": earlier_round_carryover,
        "rounds": rounds_summary,
    }
