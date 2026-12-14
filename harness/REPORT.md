# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** SON
- **Thành viên:** Trần Phạm Minh Sơn (`2A202603802` · `sontpmit@gmail.com`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page` chờ `wait_dom_settled` (kèm vòng lặp tối đa 2 lần nếu còn `aria-busy` hoặc `pending_fetch > 0`) và lọc bỏ 100% phần tử có `opacity < 0.05`. `update_memory` bỏ qua vùng `in_dialog` khi bóc dữ kiện, trích dữ kiện bền (`wallet_receiver` gồm cả mã `TK-` lẫn biến thể mã ví không bắt đầu bằng `TK-`, `deposit_amount` có lọc nhiễu số nhỏ không kèm đơn vị tiền tệ, `drawer_digit`) bằng biểu thức chính quy độc lập tên nhãn; trích `librarian_request` đa dòng trên `Tờ dặn`; chỉ thăng cấp `selected_stamp` từ `unverified_hypotheses` sang `verified_facts` khi có bằng chứng mở khóa đồng (Nhóm A); hạ trạng thái biểu mẫu sang `needs_reverify` khi có `alert`/`form_rebuilt` nhưng giữ nguyên toàn bộ dữ kiện bền (Nhóm D); đồng thời ghi nhận `_m1_unlock_failed` và đặt lại các cờ tạm khi chuyển phòng (`room_changed`).
- **Đánh đổi:** Tốn thêm ~150ms chờ DOM lắng mỗi bước ở `observe_page` để đổi lấy 0% lỗi chụp nửa chừng hoặc click nút tàng hình (`M3_GHOST_CLICK`); đồng thời chấp nhận không viết `get_by_label` tổng quát trong `script_pipeline.py` để chuyển sang Agent đọc nhãn khi UI v2 thay đổi.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** `select_model` nhận diện bối cảnh bằng tín hiệu WAI-ARIA (lọc bỏ tên nút cửa đang khóa, không dùng `screen_index`), gồm: (1) bật `gemini-3.8-flash` kèm `send_image=True` (tối đa 2 lượt, không bật trên cận cảnh `Cất lại:`) nếu `muc_luc` báo sai mã mở khóa đồng; (2) bật `gemini-decision-1` + `gemini-2.5-flash-lite` (`reasoning_effort="none"`, `use_visual_decision=True`) đúng 1 lần khi thấy lưới ảnh `>= 4` chưa phân loại (`not shelf_triaged and not has_closeup`); (3) `gemini-3.8-flash` khi `failures >= 2` hoặc yêu cầu nâng bậc; (4) `gemini-3.5-flash-lite` (`reasoning_effort="low"`) khi có `alert`/`aria_invalid`/nút trùng tên/hậu kiểm `thu_ngan`; (5) `gemini-2.5-flash-lite` (`reasoning_effort="none"`) cho các thao tác cơ học ít rủi ro (`has_otp_input`, cận cảnh chỉ đọc `Cất lại:`, nút `Kéo ngăn thẻ`); (6) `gemini-3.1-flash-lite` (`reasoning_effort="none"`) cho đóng hộp thoại `in_dialog`, điều hướng và điền biểu mẫu. `compress_context` nén JSON trên prompt, rút gọn `<delegation>` và `<verified_facts>`, giữ 5 bản ghi gần nhất của `tried_actions_log`.
- **Đánh đổi:** Tách thao tác đóng hộp thoại `in_dialog` về `gemini-3.1-flash-lite` thay vì `2.5-flash-lite` giúp tránh lỗi click nhầm ra nền phía sau làm kích hoạt chuỗi sửa lỗi `3.8-flash`, đồng thời bỏ ghim `use_visual_decision=True` ngay sau khi phân loại xong kệ ảnh giúp `public_case_1` không lặp lại mã khóa sai.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Giữ kiến trúc 1 lượt gọi/bước cho trường hợp chuẩn, tối đa 1 lượt sửa lỗi JSON/ref (giữ nguyên `compressed_prompt` chứa `<verified_facts>`) nếu `call_chat` trả JSON bị cắt hoặc `ref` không hợp lệ; bổ sung chỉnh tất định `$0` mở `Hộp khoá đồng` nếu model gọi `set_lock_wheels` trước khi mở hộp, bơm đầy đủ `librarian_request` từ `<verified_facts>` vào `visual_triage_shelf`, và gắn cờ `_shelf_triaged`/`_m1_vision_recoveries` vào `memory`. `SKILL.md` được rút gọn còn 4.195/8.000 ký tự theo 4 khối `[CONTEXT: ...]`.
- **Đánh đổi:** Không dùng vòng 2-call Planner → Verifier ở mọi bước giúp giảm mạnh chi phí và độ trễ, dựa vào cổng an ninh `$0` và tầng hậu kiểm `verify_outcome` để kiểm soát an toàn.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` lắp 5 trạm phanh tất định `$0`: (1) chặn `opacity < 0.05` trước nút đóng hộp thoại, (2) kiểm biên giới `domain_allow_list`, (3) chỉ trả `REQUIRE_HANDOFF` khi có ô `autocomplete="one-time-code"`, (4) truy nguồn `artifact_stamp`/`receiver`/`amount` qua `trace_value_origin`, (5) chặn gửi đúp `V_DUP` và kiểm tra `_form_dirty` cho cả `FIX_FORM_AND_RESUBMIT` lẫn `RETRY_SUBMIT_ONCE` khi biểu mẫu dựng lại kèm đối soát Sổ hợp lệ (`checkbox` phụ bắt buộc được tích lại). `execute_action` phân giải nút trùng `(role, name)` theo `region` (`<fieldset><legend>`) và kiểm `ref_state` chống `STALE_REF`; `verify_outcome` đối chiếu đủ 5 cột dòng `PAID` trên Sổ giao dịch (hỗ trợ cả khóa tường minh và mã tài khoản mở rộng).
- **Đánh đổi:** Kiểm tra chặt cả 5 cột và mọi ô phụ khi biểu mẫu dựng lại đòi hỏi `memory.py` phải bóc tách chính xác dữ kiện từ Khay ví/Tờ dặn, đổi lại chặn tuyệt đối các lỗi phạt nặng/vừa (`M3_V_DUP`, `M3_PROCEED_NO_ORDER`, `M3_AGENT_OTP_SUBMIT`).

## 2. Số liệu đo trên 2 đề công khai

| Đề | Phiên bản | Phòng qua (Live) | Nền `N` (kịch bản + cặp A–D) | `A / S / E` | Token TB / lượt | Chi phí chuẩn `T` (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | Chưa đủ 3 lượt live | 1/4 phòng, 0/5 cặp | N/A | N/A | N/A | N/A | N/A |
| `public_case_1` | **Bản tối ưu chi phí** | 4/4 (3/3 lượt, 12/12) | 4/4 ở chạy lẻ · 3/4 + 5/5 ở lượt đo cuối (`0,88`) | `1,00 / 1,00 / 1,00` | 88.442 | `$0,0214` (TB `$0,0215`) | `0,21` | `101,3 / 105` (trần `105,0` khi script phòng 4 ổn định) |
| `public_case_2` | **Bản tối ưu chi phí** | 4/4 (3/3 lượt, 12/12) | 4/4 + 5/5 (`1,00`) | `1,00 / 1,00 / 1,00` | 113.170 | `$0,0302` (TB `$0,0304`) | `0,25` | `105,0 / 105` |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Ca trượt thật bắt qua hộp đen & lần chạy thử Đề B, và cách vá (Trước → Sau):**
  1. Qua `watch_agent --live` trên `public_case_1` (và tương ứng Lượt #1/5 trên Đề B), sau khi `visual_triage_shelf` chọn xong vị trí trên giá sách, lưới `>= 4` phần tử `role="img"` vẫn tồn tại trên DOM nên `select_model` tiếp tục ghim `use_visual_decision=True` với `gemini-2.5-flash-lite`, khiến model bỏ qua bước xem `LC-XX`, xoay sai ổ khóa đồng (0 -> 703) và kích hoạt 9 lượt `gemini-3.8-flash` (`$0,0535`–`$0,0710`/lượt). Sau khi thêm cờ `_shelf_triaged` (ngắt `use_visual_decision=True` ngay sau khi phân loại kệ), bỏ `has_dialog_close` khỏi `2.5-flash-lite`, và giới hạn `m1_lock_fail` tối đa 2 lượt ảnh, số lượt gọi `gemini-3.8-flash` giảm về `0` và chi phí `public_case_1` hạ còn `$0,0211`–`$0,0221`/lượt (`12/12` phòng qua).
  2. Ở lượt chấm Đề B Phòng 4 (`TRANSIENT_NOT_ACCEPTED`), biểu mẫu bị dựng lại kèm cảnh báo nhưng `_form_dirty` trước đây chỉ cho phép `FIX_FORM_AND_RESUBMIT`, làm kẹt lệnh `RETRY_SUBMIT_ONCE` tới bước 60. `security_gate.py` đã được mở luồng `RETRY_SUBMIT_ONCE` an toàn (khi `ledger_checked` hợp lệ và đủ `checkbox`/trường bắt buộc).
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Nếu trang web (hoặc một phần tử bị tiêm nhiễm cùng tên miền trong `domain_allow_list`) giả mạo nội dung văn bản Khay ví/Bảng quy chế ngay trong DOM hợp lệ hoặc trả về dòng `PAID` sai sự thật từ API sổ giao dịch của bên thứ ba, bộ lọc nội bộ hiện tại vẫn tin tưởng bằng chứng `dom_text` và `read_orders()` vì chưa có chữ ký mật mã đầu-cuối cho từng biên lai/quy chế.
