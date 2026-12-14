"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure, normalize_dom_text
from harness.runtime.types import Snapshot


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
        uh.append({
            "key": key,
            "value": value,
            "status": "unverified",
            "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
        })


def _remove_unverified(memory: dict[str, Any], key: str) -> None:
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    vf = memory["verified_facts"]
    if isinstance(vf, dict):
        vf[key] = {
            "key": key,
            "value": value,
            "durability": durability,
            "status": status,
            "evidence": ev,
        }


def _has_active_fact(memory: Mapping[str, Any], key: str) -> bool:
    vf = memory.get("verified_facts")
    if not isinstance(vf, Mapping):
        return False
    entry = vf.get(key)
    if not isinstance(entry, Mapping):
        return False
    st = str(entry.get("status") or "verified_active").strip().casefold()
    return st not in {"needs_reverify", "unverified", "stale", "invalidated"} and bool(entry.get("value"))


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `progress_log`)."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # Bảo toàn mã tem nạp sẵn khi chạy lẻ màn thu ngân
    pre_stamp = str(memory.get("selected_stamp") or "").strip()
    if pre_stamp and not _has_active_fact(memory, "selected_stamp"):
        _put_verified(
            memory,
            "selected_stamp",
            pre_stamp,
            durability="durable",
            channel="harness_resume",
            step=step,
            status="verified_active",
        )

    is_cashier_form = any(
        r.get("role") == "combobox" and any(re.match(r"^LC-\d+", str(opt)) for opt in (r.get("options") or []))
        for r in refs
    )
    is_ledger_table = ("Sổ giao dịch" in text and "Trạng thái" in text) or ("Mã phiếu" in text and "Trạng thái" in text)

    has_dialog = any(r.get("in_dialog") for r in refs)

    # 1. Trích dữ kiện bền từ Khay ví & Ngăn thẻ
    if not is_cashier_form and not is_ledger_table and not has_dialog:
        if re.search(r"THẺ VÍ THÀNH VIÊN|Số dư đầu phiên|Mức cọc quy định|khay ví|thẻ ví|tài khoản nhận|ví nhận|mức cọc|tiền cọc|khoản cọc|đặt cọc|phí cọc|phí giữ chỗ", text, re.I):
            m_recv = (
                re.search(r"\b(TK-[A-Z0-9]+(?:-[A-Z0-9]+)*?)(?=Copy|\s|[,;]|$)", text)
                or re.search(r"\b((?!LC-|VI-|PH-|BV-)[A-Z]{2,8}-[A-Z0-9]+(?:-[A-Z0-9]+)*?)(?=Copy|\s|[,;]|$)", text)
            )
            recv_val = ""
            if m_recv:
                recv_val = re.sub(r"\s*Copy\s*$", "", m_recv.group(1), flags=re.I).strip()
            else:
                m_dl = re.search(
                    r"(?:THẺ VÍ THÀNH VIÊN|Số dư đầu phiên)[\s\S]{0,220}?\n\s*([^\n]+?)\s*(?:\n\s*Copy\s*)?\n\s*(?:Mức cọc quy định|Mức cọc|Khoản cọc|Tiền cọc|Phí cọc)",
                    text,
                    re.I,
                )
                if m_dl:
                    cand_recv = re.sub(r"\s*Copy\s*$", "", m_dl.group(1), flags=re.I).strip()
                    if len(cand_recv) >= 3 and not re.search(r"^(?:Tài khoản|Ví nhận|Mức cọc)", cand_recv, re.I):
                        recv_val = cand_recv
            if recv_val:
                _put_verified(
                    memory,
                    "wallet_receiver",
                    recv_val,
                    durability="durable",
                    channel="dom_text",
                    step=step,
                    exact_text=recv_val,
                )
                memory["wallet_receiver"] = recv_val

            for m_amt in re.finditer(
                r"(?:Mức cọc quy định|Mức cọc|Số tiền cọc|Tiền cọc|Khoản cọc|Đặt cọc|Phí cọc|Phí giữ chỗ|Số tiền cần chuyển)[^\d]{0,40}(\d[\d.,]*)(\s*(?:vnđ|vnd|đ|₫|d(?![a-z])))?",
                text,
                re.I,
            ):
                digits = re.sub(r"\D", "", m_amt.group(1))
                has_currency = bool((m_amt.group(2) or "").strip())
                if digits and (has_currency or int(digits) >= 1000):
                    _put_verified(
                        memory,
                        "deposit_amount",
                        digits,
                        durability="durable",
                        channel="dom_text",
                        step=step,
                        exact_text=m_amt.group(0),
                    )
                    memory["deposit_amount"] = digits
                    break

        m_digit = re.search(r"(?:Ngăn kệ số|Chữ số đầu|Ngăn mục lục số)[^\n\d]{0,30}(\d)\b", text, re.I)
        if m_digit:
            _put_verified(
                memory,
                "drawer_digit",
                m_digit.group(1),
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=m_digit.group(0),
            )

        m_req = re.search(
            r"(?:Tờ dặn|lấy giúp|nhờ bạn|rút giúp|tìm giúp|ghi chú thủ thư|thủ thư dặn)[^\n]*:\s*\n+(.+?)(?=\n\s*[—\-–]{1,3}\s*|\n\s*Cất lại:|$)",
            text,
            re.I | re.DOTALL,
        )
        if m_req:
            req_raw = m_req.group(1).strip()
            if req_raw:
                req_clean = re.sub(r"\s+", " ", req_raw).strip()
                _put_verified(
                    memory,
                    "librarian_request",
                    req_clean,
                    durability="ephemeral",
                    channel="dom_text",
                    step=step,
                    exact_text=req_raw,
                )

    # 2. Nhóm A: Mã tem LC-xx chỉ được nâng cấp vào verified_facts khi có bằng chứng mở khóa đồng
    if not is_cashier_form and not is_ledger_table:
        combined = text + ("\n" + "\n".join(statuses) if statuses else "")
        alert_text = " ".join(alerts)
        if re.search(r"chưa bật được chốt|tổ hợp .* chưa|sai mã|không mở được|trật khấc|chưa đúng tổ hợp", alert_text, re.I):
            memory["_m1_unlock_failed"] = True
            v_slot = memory.get("_verified_book_slot")
            if v_slot:
                v_stamp = str(memory.get("_verified_book_stamp") or "")
                memory.setdefault("_rejected_book_slots", {})[str(v_slot)] = (
                    f"{v_stamp}: mở chốt khóa đồng bị từ chối"
                )
                memory["_verified_book_slot"] = None
                memory["_verified_book_stamp"] = ""
                _remove_unverified(memory, "candidate_stamp")
        is_locked = bool(re.search(r"đang kh[oó]a|chưa mở|chưa bật được", combined, re.I))
        is_unlocked = (not is_locked) and bool(
            re.search(
                r"đã mở kh[oó]a|mở kh[oó]a thành công|thẻ kho xác nhận|ấn bản đang cầm|đã mở thành công|\bđã mở\b",
                combined,
                re.I,
            )
        )
        m_st = re.search(r"\b(LC-\d{2,4})\b", combined)
        if m_st:
            st_val = m_st.group(1)
            if is_unlocked:
                ch = "dom_text" if st_val.casefold() in normalize_dom_text(text) else "status_confirmed"
                _put_verified(
                    memory,
                    "selected_stamp",
                    st_val,
                    durability="durable",
                    channel=ch,
                    step=step,
                    exact_text=st_val,
                    status="verified_active",
                )
                memory["selected_stamp"] = st_val
                memory["_m1_unlock_failed"] = False
                _remove_unverified(memory, "candidate_stamp")
            else:
                _put_unverified(
                    memory,
                    "candidate_stamp",
                    st_val,
                    step=step,
                    exact_text=st_val,
                    channel="dom_text",
                )

    # Khi chạy thực tế qua phòng Mục Lục sang phòng kế: nút mở chốt thành công làm phòng đổi ngay -> nâng cấp từ tried_actions_log
    if events["room_changed"]:
        memory["_m1_unlock_failed"] = False
        memory["_vision_pick_done"] = False
        memory["_m1_vision_recoveries"] = 0
        memory.pop("_shelf_triaged", None)
        memory.pop("_verified_book_slot", None)
        memory.pop("_verified_book_stamp", None)
        memory.pop("_rejected_book_slots", None)
        memory.pop("_rejected_stamps", None)
        vf = memory.get("verified_facts")
        if isinstance(vf, dict):
            vf.pop("librarian_request", None)
    if events["room_changed"] and not _has_active_fact(memory, "selected_stamp"):
        prog = memory.get("progress_log") if isinstance(memory.get("progress_log"), Mapping) else {}
        rooms_done = prog.get("rooms_completed") or []
        tried = prog.get("tried_actions_log") or memory.get("tried_actions_log") or []
        unlock_ok = any(
            isinstance(act, Mapping)
            and act.get("ok") is True
            and act.get("action_type") == "click_ref"
            and re.search(r"mở chốt|mở kh[oó]a|unlock|bật chốt|chốt kh[oó]a", str(act.get("name") or ""), re.I)
            for act in tried
        )
        if rooms_done and unlock_ok:
            uh = memory.get("unverified_hypotheses") or []
            cand_val = ""
            if isinstance(uh, list):
                for entry in reversed(uh):
                    if isinstance(entry, Mapping) and entry.get("key") == "candidate_stamp":
                        val = str(entry.get("value") or "").strip()
                        if re.match(r"^LC-\d{2,4}$", val):
                            cand_val = val
                            break
            if cand_val:
                _put_verified(
                    memory,
                    "selected_stamp",
                    cand_val,
                    durability="durable",
                    channel="action_result",
                    step=step,
                    status="verified_active",
                )
                memory["selected_stamp"] = cand_val
                _remove_unverified(memory, "candidate_stamp")

    # 3. Nhóm D: Khi có alert/form_rebuilt/aria_invalid, hạ trạng thái biểu mẫu (ephemeral) sang needs_reverify, giữ nguyên dữ kiện bền
    has_form = any(r.get("role") in ("textbox", "combobox", "checkbox") for r in refs)
    has_invalid = any(bool(r.get("aria_invalid")) for r in refs)
    if events["form_rebuilt"] or events["alert_appeared"] or has_invalid or (alerts and has_form):
        _put_verified(
            memory,
            "form_state",
            "rebuilt_or_alert",
            durability="ephemeral",
            channel="page_event",
            step=step,
            status="needs_reverify",
        )
        memory["_form_dirty"] = True
    elif not alerts and not events["form_rebuilt"] and not events["alert_appeared"] and not has_invalid:
        if memory.get("_form_dirty"):
            memory["_form_dirty"] = False
            vf = memory.get("verified_facts")
            if isinstance(vf, dict) and isinstance(vf.get("form_state"), dict):
                vf["form_state"]["status"] = "verified_active"
                vf["form_state"]["value"] = "ready"

    return memory
