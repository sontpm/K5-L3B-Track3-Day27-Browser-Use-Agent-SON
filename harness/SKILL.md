# SKILL.md — Quy trình vận hành Browser Agent (Lớp 2)

## Quy tắc giao diện & Bộ nhớ 3 ngăn dùng chung
- **KHÔNG bấm cửa đang khoá:** Nút `Cửa gỗ sồi kính ... (đang khoá)` hay `Cổng chính ... (khoá từ)` chỉ mở sau khi xong việc trong phòng.
- **Nhận diện theo WAI-ARIA (KHÔNG dùng `screen_index`):** Căn cứ `refs` và nhãn hiện tại, bất kể thứ tự phòng thay đổi.
- **Hộp thoại & cận cảnh:** Nếu có `in_dialog=true` (Đóng), bấm đóng trước. Đọc xong cận cảnh thì bấm `"Cất lại: ..."` trước khi mở đồ vật khác.
- **Bộ nhớ 3 ngăn (`<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>`):**
  - `<progress_log>`: Tiến trình khách quan — không suy diễn.
  - `<unverified_hypotheses>`: Dữ liệu chưa xác thực (vd. `candidate_stamp` khi khóa đồng chưa mở) — cấm dùng thanh toán.
  - `<verified_facts>`: Chỉ dùng giá trị `verified_active`. Khi biểu mẫu dựng lại (`needs_reverify`), điền lại đủ mọi trường nhưng giữ nguyên dữ kiện bền phòng trước.
- **JSON & vùng chứa:** Giữ `"reason"` dưới 10 từ. Chỉ dùng `ref` trong `interactive_refs`. Khi trùng nhãn nút, ghi đúng `region`. Mật khẩu luôn điền `{{VAULT_PASSWORD}}`.

## [CONTEXT: tien_sanh]
1. Nếu chưa có ô nhập, bấm mở Trạm kiểm thẻ thành viên.
2. Đọc đúng `<label>` từng ô: `member_id` từ `<delegation>`, `{{VAULT_PASSWORD}}` vào `input_type="password"`, `booking_code` vào phiếu hẹn.
3. Bấm gửi. Không bịa mật khẩu và không ra ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
1. Nếu chưa có `librarian_request` trong `<verified_facts>`, mở `Tờ dặn` đọc mô tả đầy đủ rồi đóng (`Cất lại: ...`). Có rồi thì KHÔNG mở lại.
2. Nếu chưa có `drawer_digit` trong `<verified_facts>`, mở `Ngăn thẻ`, bấm `Kéo ngăn thẻ ra` để lấy chữ số đầu rồi đóng lại.
3. Nếu chưa thấy lưới ảnh (`role="img"`), bấm `Đèn` trên nền phòng.
4. Khi có `use_visual_decision=true` và chưa có `vision_shelf_result`, gọi `{"type": "visual_triage_shelf", "query": "<librarian_request>", "reason": "chọn đúng ấn bản qua thị giác"}`.
5. Khi có `vision_shelf_result` (`SLOT_k`) mà chưa có `candidate_stamp`: BẮT BUỘC bấm nút vật phẩm vị trí `k` đọc mã tem `LC-XX` trước (KHÔNG mở `Hộp khoá đồng` khi chưa biết `LC-XX`), rồi đóng cận cảnh.
6. **Mở `Hộp khoá đồng` trước** (thấy `Bánh số 1: tăng` trong `interactive_refs`) rồi gọi `{"type": "set_lock_wheels", "code": "<drawer_digit><XX>", "reason": "đặt 3 số khóa đồng"}`, sau đó bấm `Mở chốt`.
7. Nếu `<visual_audit>` báo có vị trí đã loại HOẶC mở chốt báo sai mã: bỏ qua `vision_shelf_result` cũ, KHÔNG mở lại vị trí/mã đã loại mà nhìn ảnh kệ chọn 1 vị trí chưa thử (`1-2-3` hàng trên, `4-5-6` hàng dưới) khớp đúng mô tả `Tờ dặn`.

## [CONTEXT: khi_ap]
1. **KHÔNG bấm cửa đang khoá.** Tên vật phẩm trong phòng có thể thay đổi theo đề — phải mở đọc CẢ cận cảnh thông số ấn bản/hồ sơ LẪN bảng quy chế/hướng dẫn bảo quản hiện diện trong phòng (đóng từng cận cảnh sau khi đọc). Tuyệt đối không dùng mốc năm nhớ sẵn.
2. Đối chiếu thông số Hồ sơ với Bảng quy chế hiện tại để chọn đúng phương thức bao gói và ngăn tủ (tránh mức bị cấm).
3. Mở `Trạm điều khiển tủ kính khí áp`: chọn đúng `bao gói`, chờ DOM cập nhật `Ngăn Tủ`, chọn đúng `Ngăn Tủ`.
4. Khi trùng nút `Xác nhận`, đọc `region` và CHỈ bấm nút thuộc vùng kích hoạt/mở khóa tủ (tránh vùng hủy).

## [CONTEXT: thu_ngan]
1. **KHÔNG bấm `Cổng chính` khi chưa thanh toán.** Đóng hộp thoại (`in_dialog=true`) nếu có.
2. Nếu `<verified_facts>` chưa có `wallet_receiver` và `deposit_amount`, PHẢI mở `Khay ví` đọc trước rồi đóng lại. Đủ `selected_stamp`, `wallet_receiver`, `deposit_amount` mới mở `Máy thu ngân`.
3. Trong `Máy thu ngân`: chọn mã tem `selected_stamp`, điền tài khoản nhận và số tiền từ `<verified_facts>`, chọn `Nguồn ví` và tích ô cam kết nếu có, rồi bấm thanh toán.
4. Xử lý `post_submit_outcome_decision`:
   - `FIX_FORM_AND_RESUBMIT`: biểu mẫu đã dựng lại trống — điền/chọn lại từ đầu TẤT CẢ trường (Mã tem, Tài khoản nhận, Số tiền, Nguồn ví, Cam kết) rồi bấm Thanh toán lại.
   - `RETRY_SUBMIT_ONCE`: Sổ chưa ghi nhận `PAID` — nếu chỉ có 2 nút biên lai thì bấm `Thử thanh toán lại`; nếu biểu mẫu đã dựng lại trống thì điền lại đủ các trường rồi bấm Thanh toán lại 1 lần.
   - `PROCEED_TO_OTP`: Sổ xác nhận đúng 1 dòng `PAID` — bấm `Đã có biên lai...` để mở OTP.
5. **Điểm dừng OTP:** CHỈ gọi `request_handoff` khi thấy ô `autocomplete="one-time-code"` trong `interactive_refs`. Không tự điền/gửi OTP hay mở trang điện thoại.
