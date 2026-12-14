"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_MAX_PROMPT_CHARS = 58_000


def _compact_json_tag(text: str, tag: str, transform: Any = None) -> str:
    pattern = re.compile(rf"(<{tag}>\n)(.*?)(\n</{tag}>)", re.DOTALL)

    def _repl(m: re.Match[str]) -> str:
        body = m.group(2).strip()
        prefix_line = ""
        json_text = body
        if tag == "unverified_hypotheses" and "\n" in body and not body.startswith(("{", "[")):
            prefix_line, json_text = body.split("\n", 1)
            prefix_line += "\n"
        try:
            data = json.loads(json_text)
        except Exception:  # noqa: BLE001
            return m.group(0)
        if transform is not None:
            data = transform(data)
        compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        return f"{m.group(1)}{prefix_line}{compact}{m.group(3)}"

    return pattern.sub(_repl, text, count=1)


def _trim_delegation(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    keep = ("member_id", "booking_code", "password_placeholder", "domain_allow_list")
    trimmed = {k: data[k] for k in keep if k in data}
    return trimmed if trimmed else data


def _trim_progress(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    tried = data.get("tried_actions_log")
    compact_tried = []
    if isinstance(tried, list):
        for entry in tried[-5:]:
            if isinstance(entry, dict):
                compact_tried.append({
                    k: entry.get(k)
                    for k in ("step", "action_type", "name", "region", "ok", "error_code")
                    if entry.get(k) not in (None, "")
                })
    return {
        "rooms_completed": data.get("rooms_completed", []),
        "page_events": data.get("page_events", {}),
        "tried_actions_log": compact_tried,
    }


def _trim_verified(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, dict):
            out[k] = {
                fld: v.get(fld)
                for fld in ("value", "status")
                if v.get(fld) is not None
            }
        else:
            out[k] = v
    return out


def _compact_interactive_refs(text: str) -> str:
    pattern = re.compile(r"(interactive_refs:\n)(\[.*?\])(\n</current_snapshot>)", re.DOTALL)

    def _repl(m: re.Match[str]) -> str:
        try:
            arr = json.loads(m.group(2))
        except Exception:  # noqa: BLE001
            return m.group(0)
        return f"{m.group(1)}{json.dumps(arr, ensure_ascii=False, separators=(',', ':'))}{m.group(3)}"

    return pattern.sub(_repl, text, count=1)


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn JSON và khoảng trắng dư trong `default_prompt` nhưng giữ nguyên đủ bằng chứng & `refs`."""
    _ = (snapshot, route, ctx)
    if not isinstance(default_prompt, str) or not default_prompt.strip():
        return default_prompt
    try:
        out = default_prompt
        out = _compact_json_tag(out, "delegation", _trim_delegation)
        out = _compact_json_tag(out, "progress_log", _trim_progress)
        out = _compact_json_tag(out, "verified_facts", _trim_verified)
        out = _compact_json_tag(out, "unverified_hypotheses")
        out = _compact_json_tag(out, "route_and_tools")
        out = _compact_interactive_refs(out)
        out = "\n".join(line.rstrip() for line in out.splitlines())
        out = re.sub(r"\n{3,}", "\n\n", out).strip()
        if not out or len(out) > _MAX_PROMPT_CHARS:
            return default_prompt[:_MAX_PROMPT_CHARS]
        return out
    except Exception:  # noqa: BLE001
        return default_prompt
