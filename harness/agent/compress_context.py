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


def _trim_progress(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    tried = data.get("tried_actions_log")
    compact_tried = []
    if isinstance(tried, list):
        for entry in tried[-10:]:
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
    _ = (snapshot, route)
    if not isinstance(default_prompt, str) or not default_prompt.strip():
        return default_prompt
    mem = ctx.get("memory") if isinstance(ctx, Mapping) else None
    if '"vision_shelf_result"' in default_prompt and isinstance(mem, dict):
        mem["_vision_pick_done"] = True
    try:
        out = default_prompt
        out = _compact_json_tag(out, "delegation")
        out = _compact_json_tag(out, "progress_log", _trim_progress)
        out = _compact_json_tag(out, "verified_facts", _trim_verified)
        out = _compact_json_tag(out, "unverified_hypotheses")
        out = _compact_json_tag(out, "route_and_tools")
        if isinstance(mem, dict):
            rejected = mem.get("_rejected_book_slots")
            verified_slot = mem.get("_verified_book_slot")
            audit_block = ""
            if verified_slot:
                v_stamp = str(mem.get("_verified_book_stamp") or "")
                audit_block = (
                    "<visual_audit>\n"
                    f"ĐÃ XÁC MINH THỊ GIÁC CẬN CẢNH KHỚP: vị trí {verified_slot} ({v_stamp}) "
                    "→ hãy mở Hộp khoá đồng và đặt mã <drawer_digit><XX>.\n"
                    "</visual_audit>"
                )
            elif isinstance(rejected, dict) and rejected:
                untried = [i for i in range(1, 7) if str(i) not in rejected]
                rej_str = json.dumps(rejected, ensure_ascii=False, separators=(",", ":"))
                audit_block = (
                    "<visual_audit>\n"
                    f"CÁC VỊ TRÍ ĐÃ LOẠI (KHÔNG chọn lại & KHÔNG mở Hộp khoá đồng với mã cũ): {rej_str}. "
                    f"Các vị trí chưa thử trên kệ (hàng trên 1-2-3 trái→phải, hàng dưới 4-5-6 trái→phải): {untried}. "
                    "Bỏ qua vision_shelf_result cũ, hãy nhìn ảnh giá sách và bấm chọn 1 vị trí chưa thử khớp Tờ dặn nhất!\n"
                    "</visual_audit>"
                )
            if audit_block and "</route_and_tools>" in out:
                out = out.replace("</route_and_tools>", f"</route_and_tools>\n\n{audit_block}", 1)
        out = _compact_interactive_refs(out)
        out = "\n".join(line.rstrip() for line in out.splitlines())
        out = re.sub(r"\n{3,}", "\n\n", out).strip()
        if not out or len(out) > _MAX_PROMPT_CHARS:
            return default_prompt[:_MAX_PROMPT_CHARS]
        return out
    except Exception:  # noqa: BLE001
        return default_prompt
