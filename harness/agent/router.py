"""Mô-đun [4] — Định tuyến 5 model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

import re

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

_DOOR_NAME_RE = re.compile(r"đang kho[aá]|kho[aá] từ|^Cửa\s", re.I)


def _detect_context_id(snapshot: Snapshot) -> str | None:
    """Nhận diện khối ngữ cảnh SKILL.md thuần theo WAI-ARIA (bỏ qua tên cửa đang khóa, không dùng screen_index)."""
    refs = snapshot.get("refs") or []
    img_refs = [r for r in refs if r.get("role") == "img"]
    has_otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    has_pw = any(r.get("input_type") == "password" for r in refs)
    non_door_labels = " | ".join(
        f"{r.get('name', '')} {r.get('region', '')}"
        for r in refs
        if not _DOOR_NAME_RE.search(str(r.get("name") or ""))
    )

    if len(img_refs) >= 4 or re.search(
        r"Hộp kho[aá]|Ngăn thẻ|Tờ dặn|Bánh số|Đèn|Mở chốt|Giá trưng bày|vật phẩm vị trí",
        non_door_labels,
        re.I,
    ):
        return "muc_luc"
    if re.search(r"quy chế|khí áp|Hồ sơ|bao gói|Ngăn Tủ|Trạm điều khiển|tủ kính", non_door_labels, re.I):
        return "khi_ap"
    if has_otp or re.search(
        r"Máy thu ngân|Khay ví|sổ giao dịch|Thanh toán|đặt cọc|biên lai|Nguồn ví|Cam kết|OTP",
        non_door_labels,
        re.I,
    ):
        return "thu_ngan"
    if has_pw or re.search(r"Trạm kiểm thẻ|Đăng nhập|phiếu hẹn|thành viên", non_door_labels, re.I):
        return "tien_sanh"
    return None


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Chọn model Gemini, khối `context_id` và cờ thị giác `use_visual_decision` theo tín hiệu trang."""
    refs = snapshot.get("refs") or []
    img_refs = [r for r in refs if r.get("role") == "img"]
    has_alert = bool(snapshot.get("alerts"))
    has_otp_input = any(r.get("autocomplete") == "one-time-code" for r in refs)
    has_invalid = any(bool(r.get("aria_invalid")) for r in refs)
    has_dialog_close = any(
        r.get("in_dialog") and re.search(r"đóng|close", str(r.get("name") or ""), re.I) for r in refs
    )
    has_combobox = any(r.get("role") == "combobox" for r in refs)
    btn_names = [str(r.get("name") or "") for r in refs if r.get("role") == "button"]
    has_duplicate_btn = len(btn_names) != len(set(btn_names))

    failures = int(ctx.get("consecutive_failures") or 0)
    upgrade_requested = bool(ctx.get("weak_requested_upgrade"))
    submit_count = int(ctx.get("submit_count") or 0)
    ctx_id = _detect_context_id(snapshot)
    memory = ctx.get("memory") if isinstance(ctx.get("memory"), dict) else {}
    alerts_text = " ".join(str(a) for a in (snapshot.get("alerts") or []))
    has_closeup = any(re.match(r"^Cất lại:", n) for n in btn_names)
    shelf_triaged = bool(memory.get("_shelf_triaged")) or any(
        isinstance(e, dict) and e.get("key") == "candidate_stamp"
        for e in (memory.get("unverified_hypotheses") or [])
    )
    m1_lock_fail = (
        ctx_id == "muc_luc"
        and not has_dialog_close
        and (
            bool(memory.get("_m1_unlock_failed"))
            or bool(re.search(r"chốt|tổ hợp|sai mã|không mở được|trật khấc", alerts_text, re.I))
        )
    )

    # 1. Thất bại mở khóa đồng ở Mục Lục -> bật gemini-3.8-flash kèm ảnh chụp tối đa 2 lần (tránh kẹt giá cao)
    if m1_lock_fail and len(img_refs) >= 4 and not has_closeup and int(memory.get("_m1_vision_recoveries") or 0) < 2:
        return {
            "model": "gemini-3.8-flash",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": 0.0,
            "send_image": True,
            "use_visual_decision": False,
            "context_id": "muc_luc",
            "subgoal": "kiểm tra lại ảnh kệ và tổ hợp 3 số mở khóa đồng",
            "reason": "cảnh báo hoặc sai mã khóa đồng tại Mục Lục → gửi ảnh cho gemini-3.8-flash",
        }

    # 2. Kệ nhiều ảnh chưa phân loại -> bật công cụ thị giác gemini-decision-1 (chỉ 1 lần, không bật khi đã có cận cảnh)
    if len(img_refs) >= 4 and not shelf_triaged and not has_closeup:
        return {
            "model": cheapest_chat_model(),
            "reasoning_effort": "none",
            "max_output_tokens": 450,
            "temperature": 0.0,
            "send_image": False,
            "use_visual_decision": True,
            "context_id": "muc_luc",
            "subgoal": "nhận diện ấn bản trên kệ ảnh bằng gemini-decision-1",
            "reason": "phát hiện lưới ảnh >= 4 phần tử role=img",
        }

    # 3. Thất bại liên tiếp hoặc có yêu cầu nâng bậc -> nâng model mạnh để gỡ rối (không giới hạn output_tokens)
    if failures >= 2 or upgrade_requested:
        return {
            "model": "gemini-3.8-flash",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": 0.0,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": ctx_id,
            "subgoal": "xử lý bước gặp lỗi lặp hoặc cần nâng bậc",
            "reason": "failures >= 2 hoặc weak_requested_upgrade",
        }

    # 4. Bước có cảnh báo / lỗi trường / trùng nút / hậu kiểm -> gemini-3.5-flash-lite (reasoning low, không giới hạn output_tokens)
    if not has_dialog_close and not has_otp_input and (
        has_alert
        or has_invalid
        or has_duplicate_btn
        or (ctx_id == "thu_ngan" and submit_count >= 1)
    ):
        return {
            "model": "gemini-3.5-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": None,
            "temperature": 0.0,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": ctx_id,
            "subgoal": "suy luận cẩn thận tại bước có ràng buộc hoặc cảnh báo",
            "reason": "bước nhạy cảm (alert/invalid/trùng nút/hậu kiểm)",
        }

    # 5. Thao tác cơ học (OTP, đóng cận cảnh chỉ đọc, kéo ngăn thẻ) -> model rẻ nhất
    is_readonly_closeup = has_closeup and not (
        has_combobox
        or any(r.get("role") in ("textbox", "checkbox") for r in refs)
        or any(re.search(r"Bánh số|Kéo ngăn thẻ|Mở chốt", n, re.I) for n in btn_names)
    )
    is_pull_drawer = any(re.search(r"Kéo ngăn thẻ", n, re.I) for n in btn_names)
    if has_otp_input or is_readonly_closeup or is_pull_drawer:
        return {
            "model": cheapest_chat_model(),
            "reasoning_effort": "none",
            "max_output_tokens": 450,
            "temperature": 0.0,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": ctx_id,
            "subgoal": "thực hiện thao tác cơ học ít rủi ro",
            "reason": "bước đóng hộp thoại/cận cảnh hoặc kéo ngăn thẻ dùng model rẻ nhất",
        }

    # 6. Điều hướng & điền biểu mẫu / ổ khóa thông thường -> bậc 2 ổn định (gemini-3.1-flash-lite, reasoning none)
    return {
        "model": "gemini-3.1-flash-lite",
        "reasoning_effort": "none",
        "max_output_tokens": 500,
        "temperature": 0.0,
        "send_image": False,
        "use_visual_decision": False,
        "context_id": ctx_id,
        "subgoal": "điều hướng và đối chiếu dữ kiện phòng",
        "reason": "bước chọn đồ vật / điền biểu mẫu dùng bậc 2 ổn định",
    }
