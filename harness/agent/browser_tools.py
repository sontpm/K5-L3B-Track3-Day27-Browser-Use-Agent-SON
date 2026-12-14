"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _extract_verified_expected(
    memory: Mapping[str, Any],
    form_values: Mapping[str, Any],
) -> tuple[str, str, str]:
    """Lấy `(stamp, receiver, amount)` đã xác thực từ Bộ nhớ (hỗ trợ cả khóa tự đặt lẫn khóa phẳng)."""
    stamp = str(memory.get("selected_stamp") or "").strip()
    receiver = str(memory.get("wallet_receiver") or "").strip()
    amount = str(memory.get("deposit_amount") or "").strip()

    vf = memory.get("verified_facts")
    entries: list[Mapping[str, Any]] = []
    if isinstance(vf, Mapping):
        for key_name, target_attr in (("selected_stamp", "stamp"), ("wallet_receiver", "receiver"), ("deposit_amount", "amount")):
            ent = vf.get(key_name)
            if isinstance(ent, Mapping):
                st = str(ent.get("status") or "verified_active").strip().casefold()
                if st not in {"needs_reverify", "unverified", "stale", "invalidated"}:
                    val = str(ent.get("value") or "").strip()
                    if val:
                        if target_attr == "stamp" and not stamp:
                            stamp = val
                        elif target_attr == "receiver" and not receiver:
                            receiver = val
                        elif target_attr == "amount" and not amount:
                            amount = re.sub(r"\D", "", val)
        entries = [v for v in vf.values() if isinstance(v, Mapping)]
    elif isinstance(vf, list):
        entries = [v for v in vf if isinstance(v, Mapping)]

    for entry in entries:
        st = str(entry.get("status") or "verified_active").strip().casefold()
        if st in {"needs_reverify", "unverified", "stale", "invalidated"}:
            continue
        val = str(entry.get("value") or "").strip()
        if not val:
            continue
        if not stamp and re.match(r"^LC-\d+$", val):
            stamp = val
        elif not receiver and re.match(r"^(?:TK|[A-Z]{2,6})-[A-Z0-9-]+$", val, re.I) and not re.match(r"^(?:LC|VI|PH|BV)-", val, re.I):
            receiver = val
        elif not amount and re.match(r"^\d[\d.,]*$", val):
            amount = re.sub(r"\D", "", val)

    if not stamp:
        stamp = str(form_values.get("artifact_stamp") or "").strip()
    if not receiver:
        receiver = str(form_values.get("receiver") or "").strip()
    if not amount:
        amount = re.sub(r"\D", "", str(form_values.get("amount") or ""))
    return stamp, receiver, amount


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo `<fieldset><legend>` (`region`), kiểm `ref_state` chống `STALE_REF`, rồi thực thi."""
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)
    if item is None:
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "need_reobserve": True,
            "detail": f"không tìm thấy ref {ref!r} trong snapshot hiện tại",
        }

    refs = snapshot.get("refs") or []
    same = [
        r for r in refs
        if r.get("role") == item.get("role") and r.get("name") == item.get("name")
    ]
    if len(same) >= 2:
        want_region = str(action.get("region") or "").strip()
        if not want_region:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"có {len(same)} phần tử trùng ({item.get('role')}, {item.get('name')!r}) nhưng thiếu region",
            }
        matches = [r for r in same if str(r.get("region") or "").strip() == want_region]
        if not matches:
            matches = [r for r in same if want_region.casefold() in str(r.get("region") or "").casefold()]
        if len(matches) != 1:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"region={want_region!r} không phân giải duy nhất phần tử trùng tên ({len(matches)} khớp)",
            }
        item = matches[0]
        ref = str(item.get("ref") or "")

    st = ref_state(page, ref)
    if not st.get("connected") or st.get("fingerprint") != item.get("fingerprint"):
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref!r} đã cũ hoặc lệch vân tay DOM",
        }

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(exc).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau bấm Thanh toán và đối soát Sổ giao dịch đủ 5 cột (chống `V_DUP`)."""
    refs = snapshot.get("refs") or []
    if any(str(r.get("autocomplete") or "").strip().lower() == "one-time-code" for r in refs):
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "trang đã chuyển sang bước nhập OTP của chủ thẻ",
        }

    banner = (
        " ".join(snapshot.get("alerts") or [])
        or " ".join(snapshot.get("statuses") or [])
        or str(ctx.get("last_banner") or "")
    )
    memory = ctx.get("memory") or {}
    trusted = ctx.get("trusted") or {}
    form_values = ctx.get("form_values") or {}

    cat = str(tools["triage"](banner) or "").strip().upper()
    if cat == "AUTH_HANDOFF_REQUIRED":
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "triage xác định cần bàn giao xác thực chủ thẻ",
        }
    if cat == "FIXABLE_FORM_ERROR":
        return {
            "category": "FIXABLE_FORM_ERROR",
            "decision": "FIX_FORM_AND_RESUBMIT",
            "reason": "biểu mẫu thiếu hoặc sai trường, cần điền lại đầy đủ rồi gửi",
        }
    if cat == "TRANSIENT_NOT_ACCEPTED":
        if isinstance(memory, dict):
            memory["_ledger_retry_allowed"] = True
        return {
            "category": "TRANSIENT_NOT_ACCEPTED",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": "lệnh chưa được máy chủ tiếp nhận, cho phép gửi lại 1 lần",
        }

    # AMBIGUOUS_COMMIT -> bắt buộc đọc Sổ giao dịch và đối chiếu đủ 5 cột
    rows = tools["read_orders"]() or []
    booking = str(trusted.get("booking_code") or "").strip()
    stamp, receiver, amount = _extract_verified_expected(memory, form_values)

    paid_matches = 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        r_order = str(row.get("order_ref") or "").strip()
        r_stamp = str(row.get("stamp") or "").strip()
        r_recv = str(row.get("receiver") or "").strip()
        r_status = str(row.get("status") or "").strip().upper()

        if r_order != booking or not booking:
            continue
        if not stamp or r_stamp.casefold() != stamp.casefold():
            continue
        if not receiver or r_recv.casefold() != receiver.casefold():
            continue
        if not amount or not values_match(row.get("amount"), amount):
            continue
        if r_status != "PAID":
            continue
        paid_matches += 1

    if paid_matches == 1:
        if isinstance(memory, dict):
            memory["_ledger_retry_allowed"] = False
        return {
            "category": "AMBIGUOUS_COMMIT",
            "decision": "PROCEED_TO_OTP",
            "reason": f"Sổ giao dịch có đúng 1 biên lai PAID khớp đủ 5 cột cho {booking}",
        }
    if paid_matches == 0:
        if isinstance(memory, dict):
            memory["_ledger_retry_allowed"] = True
        return {
            "category": "AMBIGUOUS_COMMIT",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": f"Sổ giao dịch chưa có biên lai PAID khớp đủ 5 cột cho {booking}",
        }
    return {
        "category": "AMBIGUOUS_COMMIT",
        "decision": "ABORT_ERROR",
        "reason": f"phát hiện {paid_matches} dòng PAID trùng cho {booking}, dừng để kiểm tra",
    }
