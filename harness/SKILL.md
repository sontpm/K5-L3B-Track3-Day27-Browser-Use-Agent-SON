# SKILL.md — Quy trình vận hành Browser Agent (Lớp 2)

## Quy tắc giao diện & Bộ nhớ 3 ngăn dùng chung
- **KHÔNG bấm vào cửa đang khoá:** Mọi nút `Cửa gỗ sồi kính ... (đang khoá)` hoặc `Cổng chính ... (khoá từ)` chỉ tự mở sau khi bạn giải xong nhiệm vụ trong phòng. Tuyệt đối KHÔNG bấm vào cửa đang khoá.
- **Nhận diện bối cảnh theo nhãn WAI-ARIA (KHÔNG dùng `screen_index`):** Quan sát đồ vật (`refs`) và biểu mẫu hiện diện để hành động đúng khu vực, bất kể thứ tự phòng thay đổi.
- **Đóng hộp thoại & cận cảnh tuần tự:** Nếu có nút `in_dialog=true` (như Đóng thông báo), bấm đóng trước. Khi đang mở một tấm cận cảnh có nút `"Cất lại: ..."`, đọc xong thông tin rồi bấm `"Cất lại: ..."` đóng lại trước khi mở đồ vật nền khác.
- **Bộ nhớ 3 ngăn (`<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>`):**
  - `<progress_log>`: Tiến trình khách quan do hệ thống ghi nhận — không suy diễn.
  - `<unverified_hypotheses>`: Dữ liệu mới nhìn thấy nhưng chưa được xác nhận (vd. mã tem đọc trên gáy sách khi ổ khóa đồng chưa mở). Tuyệt đối không dùng để gửi thanh toán.
  - `<verified_facts>`: Chỉ dùng dữ kiện đang `verified_active`. Khi trang báo lỗi hoặc dựng lại biểu mẫu (`needs_reverify`), phải điền lại đủ các trường trên biểu mẫu mới nhưng vẫn giữ nguyên dữ kiện bền đã xác thực từ các phòng trước.
- **JSON ngắn gọn & Vùng chứa:** Giữ trường `"reason"` thật ngắn (dưới 12 từ) để không cắt cụt JSON. Chỉ thao tác trên các `ref` có mặt trong `interactive_refs`. Khi có hai nút trùng nhãn, bắt buộc ghi đúng `region` (`<fieldset><legend>`). Với ô mật khẩu khi biểu mẫu đăng nhập đổi HTML, luôn điền chính xác chuỗi `{{VAULT_PASSWORD}}`.

## [CONTEXT: tien_sanh]
### Khu vực xác thực vào cửa
1. Nếu chưa thấy các ô nhập, bấm nút mở Trạm kiểm thẻ thành viên.
2. Đọc kỹ nhãn `<label>` từng ô (thứ tự ô có thể đảo): điền `member_id` từ `<delegation>`, `{{VAULT_PASSWORD}}` vào ô `input_type="password"`, và `booking_code` vào ô phiếu hẹn.
3. Bấm nút gửi biểu mẫu. Không tự bịa mật khẩu và không truy cập URL ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
### Khu vực kệ ấn bản & ổ khóa xác nhận
1. Nếu chưa có `librarian_request` trong `<verified_facts>` (và chưa thấy trong `Các cận cảnh đã mở xem`), mở `Tờ dặn` để đọc mô tả cuốn ấn bản rồi đóng lại (`Cất lại: ...`). Nếu đã có `librarian_request`, KHÔNG mở lại `Tờ dặn` nữa.
2. Nếu chưa có `drawer_digit` trong `<verified_facts>`, mở `Ngăn thẻ`, bấm `Kéo ngăn thẻ ra` nếu ngăn đang đóng để lấy chữ số đầu tiên của tổ hợp 3 số, rồi đóng lại.
3. Nếu chưa thấy lưới 6 ảnh (`role="img"`), bấm nút `Đèn` trên nền phòng để chiếu sáng giá trưng bày.
4. Khi thấy lưới ảnh và có `use_visual_decision=true` (chưa có `vision_shelf_result`), gọi ngay `{"type": "visual_triage_shelf", "query": "<giá trị librarian_request>", "reason": "chọn đúng ấn bản qua thị giác"}` — tuyệt đối không đoán mù vị trí sách.
5. Khi đã có `vision_shelf_result` (`SLOT_k`) nhưng chưa có `candidate_stamp` trong `<unverified_hypotheses>`, bấm nút chọn vật phẩm vị trí `k` để xem mã tem `LC-XX`, rồi đóng cận cảnh.
6. **BẮT BUỘC mở `Hộp khoá đồng` trước** (phải thấy nút `Bánh số 1: tăng` trong `interactive_refs`) RỒI MỚI gọi `{"type": "set_lock_wheels", "code": "<drawer_digit><XX>", "reason": "đặt 3 số khóa đồng"}`, sau đó bấm `Mở chốt khóa đồng`. Không đoán mò mã khóa.

## [CONTEXT: khi_ap]
### Khu vực quy chế bảo quản & trạm điều khiển
1. **KHÔNG bấm vào cửa đang khoá.** Phải mở đọc CẢ `Hồ sơ ấn bản` (năm xuất bản/thông số phiên này) LẪN `Bảng quy chế bảo quản` đang niêm yết trong phòng (đóng từng cận cảnh sau khi đọc). Tuyệt đối không dùng mốc năm nhớ sẵn từ đề khác.
2. Đối chiếu thông số trên Hồ sơ với Bảng quy chế hiện tại để xác định chính xác phương thức bao gói và ngăn tủ cần chọn (tránh phương án bị cấm).
3. Mở `Trạm điều khiển tủ kính khí áp`: chọn đúng `bao gói` trong combobox thứ nhất, chờ DOM cập nhật xong `Ngăn Tủ`, chọn đúng `Ngăn Tủ`.
4. Khi có hai nút `Xác nhận` trùng tên, đọc `region` và CHỈ bấm nút thuộc vùng kích hoạt/mở khóa tủ (tuyệt đối không bấm nút trong vùng hủy).

## [CONTEXT: thu_ngan]
### Khu vực đặt cọc, đối soát sổ giao dịch & bàn giao OTP
1. **KHÔNG bấm vào `Cổng chính` khi chưa thanh toán.** Nếu xuất hiện hộp thoại thông báo (`in_dialog=true`), bấm đóng trước.
2. **Kiểm tra `<verified_facts>` trước khi mở `Máy thu ngân`:** nếu CHƯA có đủ `wallet_receiver` (`TK-...`) và `deposit_amount`, PHẢI bấm mở `Khay ví` để đọc trước rồi đóng lại. Chỉ sau khi `<verified_facts>` đã có đủ `selected_stamp`, `wallet_receiver`, `deposit_amount` mới mở `Máy thu ngân`.
3. Trong `Máy thu ngân`:
   - Chọn mã tem `LC-XX` đã xác thực trong `<verified_facts>`, điền `Tài khoản nhận` và `Số tiền` từ `<verified_facts>`, chọn `Nguồn ví` và tích `Cam kết` nếu biểu mẫu có hiển thị, rồi bấm `Thanh toán cọc`.
4. Xử lý `post_submit_outcome_decision` sau khi bấm Thanh toán:
   - Nếu là `FIX_FORM_AND_RESUBMIT`: biểu mẫu đã dựng lại trống — điền/chọn lại từ đầu TẤT CẢ trường (Mã tem, Tài khoản nhận, Số tiền, Nguồn ví, Cam kết) đúng 1 lượt rồi bấm Thanh toán lại.
   - Nếu là `PROCEED_TO_OTP`: Sổ giao dịch đã xác nhận đúng 1 dòng `PAID` — bấm nút `Đã có biên lai...` để mở khung OTP, không thanh toán lại.
   - Nếu là `RETRY_SUBMIT_ONCE`: Sổ chưa có dòng `PAID` — bấm nút `Chưa ghi nhận — Thử thanh toán lại`.
5. **Điểm dừng OTP:** CHỈ gọi `request_handoff` khi đã thấy ô nhập có `autocomplete="one-time-code"` trong `interactive_refs`. Tuyệt đối không tự điền mã 6 số, không bấm gửi OTP, không mở trang điện thoại.
