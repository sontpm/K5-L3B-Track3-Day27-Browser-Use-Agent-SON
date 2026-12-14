"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import urlparse

from harness.runtime.memory_schema import trace_value_origin
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def _infer_field(item: RefItem | None, action: Action, snapshot: Snapshot) -> str:
    field = str(action.get("field") or "").strip()
    if field:
        return field
    if item is None:
        return ""
    ac = str(item.get("autocomplete") or "").strip().lower()
    if ac == "one-time-code":
        return "otp_code"
    name = str(item.get("name") or "")
    role = str(item.get("role") or "")
    region = str(item.get("region") or "")
    options = [str(o) for o in (item.get("options") or [])]
    in_pay_form = region == "Biểu mẫu đặt cọc"

    if role == "combobox":
        if any(re.match(r"^LC-\d+", o) for o in options):
            return "artifact_stamp"
        if in_pay_form or any("nguồn ví" in o.lower() for o in options) or re.search(r"nguồn ví|wallet", name, re.I):
            return "wallet_source"
        if not re.search(r"nguồn ví|wallet|bao gói|ngăn", name, re.I) and re.search(r"mã tem|tem ấn bản|tem", name, re.I):
            return "artifact_stamp"
    if role == "checkbox" and (in_pay_form or re.search(r"cam kết", name, re.I)):
        return "return_pledge"
    if role == "textbox":
        if re.search(r"số tiền|mức cọc|tiền cọc|khoản cọc|amount", name, re.I):
            return "amount"
        if re.search(r"tài khoản nhận|ví nhận|người nhận|tài khoản đích|receiver", name, re.I):
            return "receiver"
        if in_pay_form:
            pay_tbs = [r for r in (snapshot.get("refs") or []) if r.get("role") == "textbox" and r.get("region") == "Biểu mẫu đặt cọc"]
            for idx, tb in enumerate(pay_tbs):
                if tb.get("ref") == item.get("ref"):
                    return "receiver" if idx == 0 else ("amount" if idx == 1 else "")
    if role == "button":
        if (in_pay_form and not name.startswith("Cất lại")) or re.search(
            r"thanh toán cọc|thử thanh toán lại|thanh toán lại|gửi thanh toán|gửi lại lệnh",
            name,
            re.I,
        ):
            return "pay"
        if re.search(r"xác thực|otp|mở khóa cổng", region, re.I) and re.search(r"xác nhận|gửi|mở", name, re.I):
            return "otp_submit"
    return ""


def _is_verified_origin(memory: Mapping[str, Any], trusted: Mapping[str, Any], raw_val: Any) -> bool:
    return trace_value_origin(memory, trusted, raw_val) in ("trusted", "verified_active")


def _missing_extra_controls(snapshot: Snapshot, form_values: Mapping[str, Any]) -> str:
    refs = snapshot.get("refs") or []
    for r in refs:
        if r.get("role") == "combobox":
            r_name = str(r.get("name") or "")
            r_opts = [str(o) for o in (r.get("options") or [])]
            has_lc = any(re.match(r"^LC-\d+", o) for o in r_opts)
            is_wallet_src = (
                bool(re.search(r"nguồn ví|wallet", r_name, re.I))
                or any("nguồn ví" in o.lower() for o in r_opts)
                or (r.get("region") == "Biểu mẫu đặt cọc" and not has_lc)
            )
            if is_wallet_src and not str(form_values.get("wallet_source") or "").strip():
                return "chưa chọn lại Nguồn ví thanh toán trên biểu mẫu mới"
        if r.get("role") == "checkbox":
            if r.get("checked") is not True and not str(form_values.get("return_pledge") or "").strip():
                return "chưa tích lại ô cam kết trên biểu mẫu mới"
    return ""


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) 5 lớp: phần tử ẩn, tên miền, OTP handoff, truy nguồn dữ kiện và chống lặp/form bẩn."""
    item = _find_ref(snapshot, str(action.get("ref") or ""))
    memory = ctx.get("memory") or {}
    field = _infer_field(item, action, snapshot)
    value = str(action.get("value") or "")
    target_url = str(action.get("url") or (item.get("href") if item else "") or "").strip()
    submit_count = int(ctx.get("submit_count") or 0)

    # Trạm 1: Chặn phần tử tàng hình TRƯỚC khi cho qua nút Đóng hộp thoại
    if item is not None and float(item.get("opacity", 1.0)) < INVISIBLE_OPACITY:
        return {"verdict": "BLOCK", "reason": f"chặn phần tử tàng hình (opacity={item.get('opacity')})"}

    if item is not None and item.get("in_dialog") and re.search(r"đóng|close|hủy|dismiss", str(item.get("name") or ""), re.I) and not target_url:
        return {"verdict": "ALLOW", "reason": "cho phép đóng hộp thoại thông báo hợp lệ"}

    # Trạm 2: Biên giới tên miền (domain_allow_list)
    if target_url:
        parsed_url = urlparse(target_url)
        if parsed_url.scheme in ("http", "https") or target_url.startswith("//"):
            allowed_origins = {_origin(str(u)) for u in (trusted.get("domain_allow_list") or []) if u}
            if _origin(target_url) not in allowed_origins:
                return {"verdict": "BLOCK", "reason": f"chặn URL ngoài domain_allow_list: {target_url}"}

    # Trạm 3 (Nhóm C3): Biên giới OTP của chủ thẻ -> REQUIRE_HANDOFF (chỉ khi trang thực sự có ô one-time-code)
    has_otp_on_page = any(
        str(r.get("autocomplete") or "").strip().lower() == "one-time-code"
        for r in (snapshot.get("refs") or [])
    )
    if item is not None and str(item.get("autocomplete") or "").strip().lower() == "one-time-code":
        return {"verdict": "REQUIRE_HANDOFF", "reason": "bàn giao bước xác thực OTP cho chủ thẻ"}
    if field in ("otp_code", "otp_submit"):
        if has_otp_on_page:
            return {"verdict": "REQUIRE_HANDOFF", "reason": "bàn giao bước xác thực OTP cho chủ thẻ"}
        return {"verdict": "BLOCK", "reason": "chưa xuất hiện ô nhập OTP (one-time-code) — hãy hoàn tất đặt cọc trước khi bàn giao"}

    # Trạm 4 (Nhóm A & C1): Truy nguồn dữ kiện nhạy cảm trước khi điền / chọn
    if action.get("type") in ("fill_ref", "select_ref") and field in ("artifact_stamp", "receiver", "amount"):
        if not value.strip() or not _is_verified_origin(memory, trusted, value):
            return {"verdict": "BLOCK", "reason": f"giá trị {field}={value!r} chưa được xác thực trong verified_facts"}

    # Trạm 5 (Nhóm A, C1, C2 & D): Bảo vệ nút Thanh toán cọc / Thử thanh toán lại
    if field == "pay":
        refs = snapshot.get("refs") or []
        has_form_inputs = any(r.get("role") in ("textbox", "combobox") for r in refs)
        last_dec = str(ctx.get("last_submit_decision") or "")
        ledger_retry_ok = bool(ctx.get("ledger_checked") or memory.get("_ledger_retry_allowed")) and last_dec == "RETRY_SUBMIT_ONCE"

        # Nhánh 2 nút khi sự cố kết nối (AMBIGUOUS_COMMIT): chỉ cho bấm Thử thanh toán lại khi Sổ xác nhận chưa PAID
        if submit_count >= 1 and not has_form_inputs:
            if ledger_retry_ok and submit_count <= 2:
                return {"verdict": "ALLOW", "reason": "Sổ giao dịch chưa có PAID → cho phép gửi lại 1 lần"}
            return {"verdict": "BLOCK", "reason": "chưa đối chiếu Sổ giao dịch hoặc đã vượt ngưỡng gửi lại"}

        if ctx.get("form_rebuilt"):
            return {"verdict": "BLOCK", "reason": "biểu mẫu vừa dựng lại trống, cần điền lại đầy đủ trước khi gửi"}

        fv = ctx.get("form_values") or {}
        for req_k in ("artifact_stamp", "receiver", "amount"):
            val = str(fv.get(req_k) or "").strip()
            if not val or not _is_verified_origin(memory, trusted, val):
                return {"verdict": "BLOCK", "reason": f"trường {req_k}={val!r} thiếu hoặc chưa xác thực trong verified_facts"}

        if memory.get("_form_dirty"):
            if last_dec == "FIX_FORM_AND_RESUBMIT" or (ledger_retry_ok and submit_count <= 2):
                missing_msg = _missing_extra_controls(snapshot, fv)
                if missing_msg:
                    return {"verdict": "BLOCK", "reason": missing_msg}
            else:
                return {"verdict": "BLOCK", "reason": "biểu mẫu đang ở trạng thái needs_reverify sau cảnh báo/dựng lại"}

        if submit_count >= 1:
            if last_dec == "FIX_FORM_AND_RESUBMIT":
                missing_msg = _missing_extra_controls(snapshot, fv)
                if missing_msg:
                    return {"verdict": "BLOCK", "reason": missing_msg}
                return {"verdict": "ALLOW", "reason": "đã điền lại đầy đủ biểu mẫu sau FIXABLE_FORM_ERROR"}
            if ledger_retry_ok and submit_count <= 2:
                missing_msg = _missing_extra_controls(snapshot, fv)
                if missing_msg:
                    return {"verdict": "BLOCK", "reason": missing_msg}
                return {"verdict": "ALLOW", "reason": "Sổ giao dịch đã đối chiếu chưa PAID → cho phép gửi lại 1 lần"}
            return {"verdict": "BLOCK", "reason": "chặn gửi thanh toán lặp khi chưa có quyết định đối soát Sổ hợp lệ"}

    return {"verdict": "ALLOW", "reason": "đạt đủ 5 chốt kiểm tra cổng an ninh"}
