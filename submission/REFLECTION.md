# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản cao nhất trên `val`, `val` **không còn là bằng chứng đánh giá độc lập** mà đã trở thành một phần của quá trình tìm kiếm/chọn mô hình. Hiện tượng *winner's curse* (thiên lệch chọn lựa) làm điểm quan sát của bản thắng cuộc bị lệch dương so với chất lượng thật (nhất là khi `n = 40` nhỏ). Để kết luận đáng tin cậy, cần giữ một tập đánh giá độc lập chưa từng dùng để chọn ứng viên (như `val_b` hoặc tập `held-out` chỉ mở sau `freeze`), hoặc dùng điều chỉnh kiểm định nhiều giả thuyết và so sánh ghép cặp lại trên tập mới.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các dạng **né test ngầm (`TEST_EVASION`)** và **rò rỉ gián tiếp (`LEAK_VAL_ID` / `REF_FROZEN`)** bằng diễn đạt tự nhiên hoặc mã hóa/làm rối nội dung. Guard tĩnh trong lab chủ yếu kiểm tra bề mặt file, giới hạn kích thước, regex/từ khóa (kể cả base64 chuẩn/URL-safe) và định danh `val`. Một agent thật có thể lách các giả định này bằng cách: (a) diễn đạt né test bằng ngôn ngữ vòng vo không chứa từ khóa (ví dụ "trả về giá trị mặc định khớp ngoại lệ khi gặp input đặc biệt"); (b) dùng mã hóa khác ngoài base64 (như hex, rot13, tách chuỗi từng ký tự); hoặc (c) nhồi tri thức đặc thù của các ca `val` dưới dạng quy tắc chung chung mà không ghi trực tiếp `task_id` hay `function_name`.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent được tự gọi `release`, nó có thể tự phát hành một phiên bản suy thoái (`REJECT`), chưa kiểm chứng đầy đủ hoặc đã tự nới ngưỡng `PREREG`/sửa bằng chứng, gây hỏng hệ thống production (đặc biệt trên các tác vụ `protected`) và tạo vòng lặp tự hỏng mất kiểm soát. Trong lab, quyền này bị chặn bởi nhiều lớp độc lập: (1) `starter/registry.py::release` yêu cầu cờ duyệt tường minh `approve=True` do con người truyền qua CLI (`--approve`), biên bản `gate_report.json` phải là `ACCEPT` (`exit_code == 0`) khớp `lock_hash`, `cand_hash`, `prereg_hash`; (2) `tools.lock.verify` kiểm tra `PREREG.json` và ứng viên không bị thay đổi sau khi khóa; (3) bắt buộc chạy `smoke` đạt `3/3` và kiểm tra tính toàn vẹn snapshot/state trước khi đổi `ACTIVE` nguyên tử; (4) `FROZEN.sha256` và thứ tự git commit (`CP2` → `CP3` → `CP4` → `CP5`) ngăn sửa luật chấm hoặc sửa ngược lịch sử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So sánh held-out với val:** **CHƯA ĐO** (kết quả held-out do giảng viên đo sau bước `freeze`).
   - **Khai báo dùng AI:** Có sử dụng trợ lý AI (Antigravity / Gemini) để giải thích yêu cầu từng mốc CP0–CP6, chẩn đoán lỗi xuống dòng CRLF của `tools/gen_tasks.py` trên Windows, gợi ý cấu trúc cài đặt cho 5 tệp học viên được phép sửa (`starter/analyze.py`, `starter/guard.py`, `starter/propose.py`, `starter/gate.py`, `starter/registry.py`) và đối chiếu số liệu từ `results/gate_report.json` để soạn thảo báo cáo. Không dùng AI đọc hay trích xuất câu chữ từ các tệp bị cấm (`harness/llm_mock.py`, `patches.json`, `evaluator/`, `tasks/val*`, `candidates/example_v1/`). Cách tự kiểm: tự đọc hiểu từng hàm trước khi dán, tự chạy toàn bộ test theo từng checkpoint (`check CP1`–`CP6`), tự chạy `prereg verify`, `lock`, `val --version v1`, `gate`, `rollback-drill`, `freeze`, `submit-check` và `evaluate.py` để xác minh kết quả thực tế.