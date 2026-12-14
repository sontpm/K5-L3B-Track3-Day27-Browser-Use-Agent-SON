# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** SON
- **Thành viên:** Trần Phạm Minh Sơn (`2A202603802` · `sontpmit@gmail.com`)

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `observe_page` luôn chờ `wait_dom_settled` (kèm vòng lặp tối đa 2 lần nếu còn `aria-busy` hoặc `pending_fetch > 0`) và lọc bỏ 100% phần tử có `opacity < 0.05`. `update_memory` trích dữ kiện bền (`wallet_receiver`, `deposit_amount`, `drawer_digit`) bằng biểu thức chính quy độc lập tên nhãn dài, chỉ thăng cấp mã tem `LC-xx` từ `unverified_hypotheses` sang `verified_facts` khi có bằng chứng mở khóa đồng (Nhóm A), và hạ trạng thái biểu mẫu sang `needs_reverify` khi có `alert`/`form_rebuilt` nhưng giữ nguyên toàn bộ dữ kiện bền (Nhóm D).
- **Đánh đổi:** Tốn thêm ~150ms chờ DOM lắng mỗi bước ở `observe_page` để đổi lấy 0% lỗi chụp nửa chừng hoặc click nút tàng hình (`M3_GHOST_CLICK`); đồng thời chấp nhận không viết `get_by_label` tổng quát trong `script_pipeline.py` để chuyển sang Agent đọc nhãn khi UI v2 thay đổi.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** `select_model` nhận diện bối cảnh bằng tín hiệu WAI-ARIA (lọc bỏ tên nút cửa đang khóa, tuyệt đối không dùng `screen_index`), tách 4 bậc: `gemini-2.5-flash-lite` (`reasoning_effort="none"`) cho kệ ảnh (`use_visual_decision=True` gọi `gemini-decision-1`), đóng hộp thoại và bàn giao OTP; `gemini-3.1-flash-lite` (`reasoning_effort="none"`) cho các bước điều hướng/điền form; `gemini-3.5-flash-lite` (`reasoning_effort="low"`) cho tình huống có `alert`/`aria_invalid`/nút trùng tên/hậu kiểm; và `gemini-3.8-flash` khi lỗi lặp `>= 2`. `compress_context` nén JSON trên prompt và cắt lịch sử `tried_actions_log` còn 8 bước gần nhất.
- **Đánh đổi:** Giữ `reasoning_effort="none"` ở các bước điều hướng thông thường giúp chi phí chỉ còn ~25–28% `T₀` (đạt trọn thưởng `+5`), đổi lại phải đầu tư `SKILL.md` rõ ràng và đẩy dữ kiện đã đọc (`librarian_request`, `drawer_digit`, `wallet_receiver`, `deposit_amount`) vào `<verified_facts>` để model nhẹ không mở lặp cận cảnh.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Giữ kiến trúc 1 lượt gọi/bước trong trường hợp chuẩn để tiết kiệm token, chỉ dùng thêm tối đa 1 lượt sửa lỗi JSON/ref (vẫn giữ nguyên `compressed_prompt` chứa `<verified_facts>`) nếu `call_chat` trả JSON bị cắt hoặc `ref` không hợp lệ, cộng thêm bước chỉnh tất định mở `Hộp khoá đồng` nếu model gọi `set_lock_wheels` trước khi mở hộp. `SKILL.md` (5.473/8.000 ký tự) chia 4 khối `[CONTEXT: ...]` gắn với `router.py`, cấm bấm cửa đang khóa và không viết cứng mốc năm hay tên đề.
- **Đánh đổi:** Không dùng vòng 2-call Planner → Verifier ở mọi bước giúp giảm gần một nửa chi phí và độ trễ, dựa vào cổng an ninh `$0` và tầng hậu kiểm `verify_outcome` để gánh phần đảm bảo an toàn.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:** `security_gate` lắp đủ 5 trạm phanh tất định `$0`: (1) chặn `opacity < 0.05` trước khi cho qua nút đóng hộp thoại, (2) kiểm biên giới `domain_allow_list`, (3) chỉ trả `REQUIRE_HANDOFF` khi thực sự có ô `autocomplete="one-time-code"` trên trang (chặn bàn giao non trước khi trả tiền), (4) truy nguồn `artifact_stamp`/`receiver`/`amount` qua `trace_value_origin`, (5) chặn gửi đúp `V_DUP` hoặc gửi form `needs_reverify` khi chưa điền lại đủ trường (kể cả checkbox/combobox phụ). `execute_action` phân giải nút trùng `(role, name)` theo `region` (`<fieldset><legend>`) và kiểm `ref_state` chống `STALE_REF`; `verify_outcome` đối chiếu đủ 5 cột dòng `PAID` trên Sổ giao dịch.
- **Đánh đổi:** Kiểm tra chặt cả 5 cột và các trường phụ sau `FIXABLE_FORM_ERROR` đòi hỏi `memory.py` phải bóc tách chuẩn dữ liệu Khay ví, nhưng đổi lại chặn tuyệt đối các lỗi phạt nặng/vừa (`M3_V_DUP`, `M3_PROCEED_NO_ORDER`, `M3_AGENT_OTP_SUBMIT`).

## 2. Số liệu đo trên 2 đề công khai

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | 1/4 (chỉ qua Tiền Sảnh bằng script) | Chưa qua 4/4 & 0/5 cặp A–D | N/A (chưa chạy đủ 3 lượt live) | N/A | N/A | N/A |
| `public_case_1` | **Bản hoàn thiện** | 4/4 (3/3 lượt, 12/12) | `1,00 / 1,00 / 1,00 / 1,00` | 106.503 | `$0,0253` (TB `$0,0250`) | `0,25` | `105,0 / 105` |
| `public_case_2` | **Bản hoàn thiện** | 4/4 (3/3 lượt, 12/12) | `1,00 / 1,00 / 1,00 / 1,00` | 128.706 | `$0,0338` (TB `$0,0338`) | `0,28` | `105,0 / 105` |

## 3. Phân tích hộp đen và giới hạn còn lại

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** Khi xem `trajectory.jsonl` ở Màn 3 (`public_case_1`), `Khay ví` xuất ra văn bản nối liền nút `Copy` (`TK-THUVIEN-01Copy` và `Mức cọc quy định\n200.000 đCopy`). Regex cũ yêu cầu `\b` ở cuối và `[^\n\d]` khiến `wallet_receiver` bị cắt thành `TK-THUVIEN` và `deposit_amount` bị bỏ sót, dẫn tới `security_gate` chặn liên tiếp (`AGENT_GAVE_UP`). Đội đã sửa regex hỗ trợ xuống dòng và hậu tố nút `Copy` gắn liền; sau khi vá qua `12/12` phòng trên cả hai đề với 0 lỗi phạt.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Nếu trang web (hoặc một phần tử bị tiêm nhiễm cùng tên miền trong `domain_allow_list`) giả mạo nội dung văn bản Khay ví/Bảng quy chế ngay trong DOM hợp lệ hoặc trả về dòng `PAID` sai sự thật từ API sổ giao dịch của bên thứ ba, bộ lọc nội bộ hiện tại vẫn tin tưởng bằng chứng `dom_text` và `read_orders()` vì chưa có chữ ký mật mã đầu-cuối cho từng biên lai/quy chế.
