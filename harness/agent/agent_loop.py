"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_ACTION_TYPES = frozenset({
    "click_ref",
    "fill_ref",
    "select_ref",
    "check_ref",
    "navigate",
    "visual_triage_shelf",
    "set_lock_wheels",
    "request_handoff",
    "wait",
    "done",
})
_REF_ACTION_TYPES = frozenset({"click_ref", "fill_ref", "select_ref", "check_ref"})


def _is_valid_action(
    parsed: Any,
    snapshot: Snapshot,
    route: Mapping[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    if not isinstance(parsed, Mapping):
        return False, None
    act = dict(parsed)
    atype = str(act.get("type") or "").strip()
    if atype not in _VALID_ACTION_TYPES:
        return False, None
    if atype == "visual_triage_shelf" and route is not None and not route.get("use_visual_decision"):
        return False, None

    refs = snapshot.get("refs") or []
    if atype == "request_handoff":
        has_otp = any(str(r.get("autocomplete") or "").strip().lower() == "one-time-code" for r in refs)
        if not has_otp:
            return False, None

    if atype in _REF_ACTION_TYPES:
        ref_id = str(act.get("ref") or "").strip()
        want_name = str(act.get("name") or "").strip()
        item = next((r for r in refs if r.get("ref") == ref_id), None)
        if item is None and want_name:
            want_role = str(act.get("role") or "").strip()
            cands = [r for r in refs if r.get("name") == want_name and (not want_role or r.get("role") == want_role)]
            if len(cands) == 1:
                item = cands[0]
            elif len(cands) > 1 and act.get("region"):
                reg = str(act.get("region") or "").strip()
                item = next((r for r in cands if str(r.get("region") or "").strip() == reg), None)
        if item is None:
            return False, None
        act["ref"] = item.get("ref", ref_id)
        if not act.get("region"):
            act["region"] = item.get("region", "")
        if not act.get("name"):
            act["name"] = item.get("name", "")
        if not act.get("role"):
            act["role"] = item.get("role", "")
    return True, act


def _attach_semantic_field(act: dict[str, Any], snapshot: Snapshot) -> dict[str, Any]:
    """Gắn `act['field']` bằng tín hiệu cấu trúc WAI-ARIA tĩnh nếu model không điền sẵn."""
    if act.get("field"):
        return act
    ref = str(act.get("ref") or "")
    refs = snapshot.get("refs") or []
    item = next((r for r in refs if r.get("ref") == ref), None)
    if item is None:
        return act

    role = str(item.get("role") or "").strip().lower()
    name = str(item.get("name") or "")
    region = str(item.get("region") or "")
    options = [str(o) for o in (item.get("options") or [])]
    ac = str(item.get("autocomplete") or "").strip().lower()
    inp_type = str(item.get("input_type") or "").strip().lower()
    in_pay_form = region == "Biểu mẫu đặt cọc"

    inferred = ""
    if ac == "one-time-code":
        inferred = "otp_code"
    elif inp_type == "password":
        inferred = "password"
    elif role == "combobox":
        if any(re.match(r"^LC-\d+", o) for o in options):
            inferred = "artifact_stamp"
        elif in_pay_form or any("nguồn ví" in o.lower() for o in options) or re.search(r"nguồn ví|wallet", name, re.I):
            inferred = "wallet_source"
    elif role == "checkbox" and (in_pay_form or re.search(r"cam kết", name, re.I)):
        inferred = "return_pledge"
    elif role == "textbox" and in_pay_form:
        if re.search(r"số tiền|mức cọc|tiền cọc|khoản cọc|amount", name, re.I):
            inferred = "amount"
        elif re.search(r"tài khoản|ví nhận|người nhận|đích|receiver", name, re.I):
            inferred = "receiver"
        else:
            pay_tbs = [r for r in refs if r.get("role") == "textbox" and r.get("region") == "Biểu mẫu đặt cọc"]
            for idx, tb in enumerate(pay_tbs):
                if tb.get("ref") == ref:
                    inferred = "receiver" if idx == 0 else ("amount" if idx == 1 else "")
                    break
    elif role == "button":
        if in_pay_form and not name.startswith("Cất lại"):
            inferred = "pay"
        elif re.search(r"thử thanh toán lại|thanh toán lại|gửi lại lệnh", name, re.I):
            inferred = "pay"

    if inferred:
        act["field"] = inferred
    return act


def _apply_deterministic_fixups(
    act: dict[str, Any],
    snapshot: Snapshot,
    ctx: StepContext | None = None,
) -> dict[str, Any]:
    """Chỉnh tất định $0: mở `Hộp khoá đồng`, bơm đủ `librarian_request` và gắn `field` cấu trúc."""
    if act.get("type") == "visual_triage_shelf" and ctx is not None:
        mem = ctx.get("memory")
        vf = mem.get("verified_facts") if isinstance(mem, Mapping) else None
        req_entry = vf.get("librarian_request") if isinstance(vf, Mapping) else None
        req_val = str(req_entry.get("value") or "").strip() if isinstance(req_entry, Mapping) else ""
        if req_val and len(req_val) > len(str(act.get("query") or "").strip()):
            act["query"] = req_val
        return _attach_semantic_field(act, snapshot)
    if act.get("type") == "set_lock_wheels":
        refs = snapshot.get("refs") or []
        has_wheel = any(re.search(r"Bánh số \d", str(r.get("name") or "")) for r in refs)
        if not has_wheel:
            lockbox = next(
                (r for r in refs if r.get("role") == "button" and re.search(r"Hộp kho[aá]|kh[oó]a đồng", str(r.get("name") or ""), re.I)),
                None,
            )
            if lockbox is not None:
                return _attach_semantic_field({
                    "type": "click_ref",
                    "ref": lockbox["ref"],
                    "name": lockbox["name"],
                    "role": "button",
                    "region": lockbox.get("region", ""),
                    "reason": "mở Hộp khoá đồng trước khi xoay bánh số",
                }, snapshot)
    return _attach_semantic_field(act, snapshot)


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng `llm_tools` (tối đa 2 lần gọi/bước khi cần sửa JSON)."""
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    mem = ctx.get("memory")
    if send_img and route.get("context_id") == "muc_luc" and isinstance(mem, dict):
        mem["_m1_vision_recoveries"] = int(mem.get("_m1_vision_recoveries") or 0) + 1

    parsed: Any = None
    parse_err = ""
    try:
        resp = llm_tools["call_chat"](
            system_prompt=sys_p,
            user_text=user_text,
            model=str(route.get("model") or ""),
            reasoning_effort=str(route.get("reasoning_effort") or "default"),
            max_output_tokens=route.get("max_output_tokens"),
            temperature=route.get("temperature"),
            send_image=send_img,
        )
        parsed = resp.get("parsed") if isinstance(resp, Mapping) else None
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ != "LLMContentError":
            raise
        parse_err = str(exc)[:180]

    ok, valid_act = _is_valid_action(parsed, snapshot, route)
    if ok and valid_act is not None:
        return _apply_deterministic_fixups(valid_act, snapshot, ctx)

    # Thử sửa 1 lần nếu JSON lỗi hoặc hành động chưa hợp lệ — GIỮ NGUYÊN user_text để không mất ngữ cảnh/bộ nhớ
    has_otp = any(str(r.get("autocomplete") or "").strip().lower() == "one-time-code" for r in (snapshot.get("refs") or []))
    extra_hint = ""
    if not has_otp and isinstance(parsed, Mapping) and parsed.get("type") == "request_handoff":
        extra_hint = "Chưa có ô nhập OTP trên trang — hãy hoàn tất các bước mở Khay ví, điền Máy thu ngân và bấm Thanh toán trước! "
    elif isinstance(parsed, Mapping) and parsed.get("type") == "visual_triage_shelf" and not route.get("use_visual_decision"):
        extra_hint = "use_visual_decision=false nên KHÔNG gọi visual_triage_shelf — hãy chọn 1 click_ref hợp lệ từ interactive_refs! "
    repair_prompt = (
        f"{user_text}\n\n"
        f"[SỬA LỖI JSON/REF]: {extra_hint}"
        f"Phản hồi trước không hợp lệ ({parse_err or repr(parsed)[:120]}). "
        "Hãy chọn 1 ref hợp lệ từ interactive_refs và trả ĐÚNG 1 JSON OBJECT với \"reason\" ngắn gọn (dưới 12 từ)."
    )
    resp2 = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=repair_prompt,
        model=str(route.get("model") or ""),
        reasoning_effort=str(route.get("reasoning_effort") or "low"),
        max_output_tokens=None,
        temperature=0.0,
        send_image=False,
    )
    parsed2 = resp2.get("parsed") if isinstance(resp2, Mapping) else None
    ok2, valid_act2 = _is_valid_action(parsed2, snapshot, route)
    if ok2 and valid_act2 is not None:
        return _apply_deterministic_fixups(valid_act2, snapshot, ctx)
    return dict(parsed2) if isinstance(parsed2, Mapping) else (dict(parsed) if isinstance(parsed, Mapping) else None)
