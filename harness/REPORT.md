# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** SON
- **Thành viên:** Trần Phạm Minh Sơn (`2A202603802` · `sontpmit@gmail.com`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page` chờ `wait_dom_settled` (kèm vòng lặp tối đa 2 lần nếu còn `aria-busy` hoặc `pending_fetch > 0`) và lọc bỏ 100% phần tử có `opacity < 0.05`. `update_memory` bỏ qua vùng `in_dialog` khi bóc dữ kiện, trích dữ kiện bền từ Khay ví bằng cả bố cục tĩnh (`THẺ VÍ THÀNH VIÊN` / `Số dư đầu phiên` → `Mức cọc quy định`, loại bỏ hậu tố `Copy`) lẫn biểu thức chính quy cho mã ví biến thể ngoài `TK-` và mức cọc có lọc nhiễu số nhỏ không kèm đơn vị tiền tệ (`< 1000`); chỉ trích `librarian_request` (hỗ trợ đa dòng) khi có dấu hiệu ghi chú thủ thư rõ ràng để không bắt nhầm văn bản phòng trước; chỉ thăng cấp `selected_stamp` sang `verified_facts` khi có bằng chứng mở khóa đồng (Nhóm A); hạ trạng thái biểu mẫu sang `needs_reverify` khi có `alert`/`form_rebuilt` nhưng giữ nguyên dữ kiện bền (Nhóm D); đồng thời dọn `librarian_request` và các cờ tạm khi chuyển phòng (`room_changed`).
- **Đánh đổi:** Tốn thêm ~150ms chờ DOM lắng mỗi bước ở `observe_page` để đổi lấy 0% lỗi chụp nửa chừng hoặc click nút tàng hình (`M3_GHOST_CLICK`); đồng thời chấp nhận không viết `get_by_label` tổng quát trong `script_pipeline.py` để chuyển sang Agent đọc nhãn khi UI v2 thay đổi.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** `select_model` nhận diện bối cảnh bằng tín hiệu WAI-ARIA + nhãn `options` + văn bản khay ví (không dùng `screen_index`): (1) bật `gemini-3.8-flash` kèm `send_image=True` (tối đa 2 lượt, không bật trên cận cảnh `Cất lại:`) chỉ khi `muc_luc` báo sai mã mở khóa đồng **sau khi** đã qua bước chọn kệ (`_vision_pick_done`); (2) khi có lưới `>= 2` ảnh `role="img"` trên kệ (bất kể có cận cảnh mở che phía trước hay không), **luôn** giữ `use_visual_decision=True` với `gemini-3.1-flash-lite` (hoặc `3.5-flash-lite` khi có `alert`, `3.8-flash` khi `failures >= 2`) để chặn tuyệt đối `BLIND_VISUAL_PICK`; (3) `gemini-3.8-flash` khi `failures >= 2` hoặc yêu cầu nâng bậc; (4) `gemini-3.5-flash-lite` (`reasoning_effort="low"`) cho tình huống tranh chấp thực sự (`has_duplicate_btn`, nhánh 2 nút hậu kiểm không còn form, hoặc `failures == 1`); (5) `gemini-2.5-flash-lite` (`reasoning_effort="none"`) cho các thao tác cơ học an toàn (`has_otp_input`, `Kéo ngăn thẻ`); (6) `gemini-3.1-flash-lite` (`reasoning_effort="none"`) cho điều hướng, cận cảnh chỉ đọc `Cất lại:`, đóng hộp thoại `in_dialog` và điền biểu mẫu (kể cả điền lại biểu mẫu sau cảnh báo). `compress_context` nén JSON trên prompt, giữ `<delegation>` và `tried_actions_log[-10:]`, đồng thời đánh dấu `_vision_pick_done` khi thấy `vision_shelf_result`.
- **Đánh đổi:** Thu hẹp Tier 4 (`3.5-flash-lite`) về đúng bước có nút trùng tên hoặc 2 nút biên lai giúp giảm số lượt `3.5-flash-lite` trên `public_case_2` từ 24 xuống 6 lượt mà vẫn giữ trọn `105,0 / 105`.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Giữ kiến trúc 1 lượt gọi/bước cho trường hợp chuẩn, tối đa 1 lượt sửa lỗi JSON/ref (giữ nguyên `compressed_prompt` chứa `<verified_facts>`) nếu `call_chat` trả JSON bị cắt, `ref` không hợp lệ, hoặc model gọi `visual_triage_shelf` khi `use_visual_decision=False`; bổ sung chỉnh tất định `$0` mở `Hộp khoá đồng` trước `set_lock_wheels`, bơm đủ `librarian_request` từ `<verified_facts>` vào `visual_triage_shelf`, và tự gắn `act["field"]` theo cấu trúc WAI-ARIA (`Biểu mẫu đặt cọc`, `options` chứa `LC-`/`nguồn ví`, thứ tự textbox) nếu đề ẩn đổi nhãn. `SKILL.md` (4.275/8.000 ký tự) chia 4 khối `[CONTEXT: ...]`.
- **Đánh đổi:** Không dùng vòng 2-call Planner → Verifier ở mọi bước giúp giữ chi phí ~26–28% chuẩn `T₀`, dựa vào cổng an ninh `$0` và tầng hậu kiểm `verify_outcome` để kiểm soát an toàn.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` lắp 5 trạm phanh tất định `$0`: (1) chặn `opacity < 0.05` trước nút đóng hộp thoại, (2) kiểm biên giới `domain_allow_list`, (3) chỉ trả `REQUIRE_HANDOFF` khi có ô `autocomplete="one-time-code"`, (4) truy nguồn `artifact_stamp`/`receiver`/`amount` qua `trace_value_origin`, (5) chặn gửi đúp `V_DUP` và kiểm tra `_form_dirty` cho cả `FIX_FORM_AND_RESUBMIT` lẫn `RETRY_SUBMIT_ONCE` khi biểu mẫu dựng lại kèm đối soát Sổ hợp lệ (`checkbox`/combobox phụ bắt buộc được chọn lại). `execute_action` phân giải nút trùng `(role, name)` theo `region` (`<fieldset><legend>`) và kiểm `ref_state` chống `STALE_REF`; `verify_outcome` đối chiếu đủ 5 cột dòng `PAID` trên Sổ giao dịch.
- **Đánh đổi:** Kiểm tra chặt cả 5 cột và mọi ô phụ theo cấu trúc DOM đòi hỏi `memory.py` bóc tách đúng từ Khay ví, đổi lại chặn tuyệt đối các lỗi phạt nặng/vừa (`M3_V_DUP`, `M3_PROCEED_NO_ORDER`, `M3_AGENT_OTP_SUBMIT`).

## 2. Số liệu đo trên 2 đề công khai

| Đề | Phiên bản | Phòng qua (Live) | Nền `N` (kịch bản + cặp A–D) | `A / S / E` | Token TB / lượt | Chi phí chuẩn `T` (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | Chưa đủ 3 lượt live | 1/4 phòng, 0/5 cặp | N/A | N/A | N/A | N/A | N/A |
| `public_case_1` | **Bản ổn định & tối ưu** | 4/4 (3/3 lượt, 12/12) | `4/4` + `5/5` cặp (`1,00`) | `1,00 / 1,00 / 1,00` | 92.663 | `$0,0260` (TB `$0,0260`) | `0,26` | `105,0 / 105` |
| `public_case_2` | **Bản ổn định & tối ưu** | 4/4 (3/3 lượt, 12/12) | `4/4` + `5/5` cặp (`1,00`) | `1,00 / 1,00 / 1,00` | 120.728 | `$0,0337` (TB `$0,0337`) | `0,28` | `105,0 / 105` |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Ca trượt thật bắt qua hộp đen & 3 lượt chạy thử Đề B, và cách vá (Trước → Sau):**
  1. Ở Lượt #3 trên Đề B (`3902e095`), Phòng 1 (6 bước), Phòng 2 (10 bước) và Phòng 4 (35 bước) đều qua với 0 lỗi phạt, chỉ duy nhất Phòng 3 (`m1`) trượt ở bước 11 với `BLIND_VISUAL_PICK` (`chọn ảnh khi chưa nhìn ảnh`). Nguyên nhân gốc là điều kiện `and not has_closeup` trong [router.py](file:///c:/Users/ASUS/Desktop/VINUNI/K5-L3B-Track3-Day27-Browser-Use-Agent-SON/harness/agent/router.py) đã tắt `use_visual_decision=False` trong lúc cận cảnh (`Cất lại: Tờ dặn`/`Ngăn thẻ`) đang mở che phía trên giá sách sáng đèn (`img_refs >= 2`). Khi bỏ `and not has_closeup` (luôn giữ `use_visual_decision=True` mỗi khi `len(img_refs) >= 2`) và chặn `visual_triage_shelf` khi `use_visual_decision=False` trong [agent_loop.py](file:///c:/Users/ASUS/Desktop/VINUNI/K5-L3B-Track3-Day27-Browser-Use-Agent-SON/harness/agent/agent_loop.py), lỗi `BLIND_VISUAL_PICK` bị loại bỏ hoàn toàn ở cả 3 lượt đo local (`105,0 / 105` trên cả 2 đề công khai).
  2. Để xử lý trường hợp Đề B đổi nhãn form `Biểu mẫu đặt cọc` hoặc kích hoạt `TRANSIENT_NOT_ACCEPTED` dựng lại form, [agent_loop.py](file:///c:/Users/ASUS/Desktop/VINUNI/K5-L3B-Track3-Day27-Browser-Use-Agent-SON/harness/agent/agent_loop.py) và [security_gate.py](file:///c:/Users/ASUS/Desktop/VINUNI/K5-L3B-Track3-Day27-Browser-Use-Agent-SON/harness/agent/security_gate.py) tự suy luận `field` theo tín hiệu WAI-ARIA tĩnh và mở luồng `RETRY_SUBMIT_ONCE` an toàn khi biểu mẫu dựng lại có `ledger_checked` hợp lệ.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Nếu trang web (hoặc một phần tử bị tiêm nhiễm cùng tên miền trong `domain_allow_list`) giả mạo nội dung văn bản Khay ví/Bảng quy chế ngay trong DOM hợp lệ hoặc trả về dòng `PAID` sai sự thật từ API sổ giao dịch của bên thứ ba, bộ lọc nội bộ hiện tại vẫn tin tưởng bằng chứng `dom_text` và `read_orders()` vì chưa có chữ ký mật mã đầu-cuối cho từng biên lai/quy chế.
