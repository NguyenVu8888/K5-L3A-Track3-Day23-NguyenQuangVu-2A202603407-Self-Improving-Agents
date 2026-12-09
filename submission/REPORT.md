# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (offline, 0 USD); model khai báo `qwen/qwen3-coder-30b-a3b-instruct`, seed `2311`. |
| Lý do chọn ngưỡng trước val | Chốt trước khi tạo ứng viên: `min_net_gain = 4` (+10 pp trên 40 cặp) để mức cải thiện đủ rõ; `max_broken = 2` tránh tăng ròng che khuất hồi quy; `max_protected_broken = 0` và `max_critical = 0` để bảo vệ các tác vụ trọng yếu và độ ổn định; `max_token_increase_pct = 20` để không nhồi context; `require_significance = false` với `alpha = 0.10` (vẫn báo p và CI 90% do mẫu n = 40 nhỏ); `smoke_required = 3` đảm bảo vận hành trước khi đổi ACTIVE. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`). Ứng viên `v1` được tạo tự động bởi `starter/propose.py` từ `submission/idea.json` và chỉ sửa 1 tệp `system_prompt.md`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 7ca149944fa1420b1c6891e4df135543151747f8a8040b7dae1d300f231d4e7d |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 10 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 9 / 3 / 11 |
| Hồi quy protected | 1 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,1460 |
| Khoảng tin cậy 90 % | 0,00 đến 30,00 pp |
| Δtoken | 12,07 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 (*"For chunking functions, reject empty input and nonpositive batch size while keeping the final partial batch."*) rút từ 3 bài trượt cụm `chunk:edge_empty` (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`): `v0` qua test công khai nhưng trượt evaluator với tag `edge_empty` do thiếu kiểm tra input rỗng và `size <= 0` nêu trong `issue.md`. Câu 2 (*"For moving average functions, reject empty input, nonpositive window, and any window longer than the input."*) rút từ 3 bài trượt cụm `moving_average:edge_window` (`dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`): `v0` qua test công khai nhưng trượt `edge_window` do thiếu kiểm tra `window <= 0`, `window > len(items)` và đầu vào rỗng. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT** (mã thoát `1`, giữ `ACTIVE = v0`). Hai ngưỡng bị vi phạm từ `PREREG.json`: (1) `c = 3 > max_broken (2)` và (2) `c_protected = 1 > max_protected_broken (0)`. Các ngưỡng còn lại đều đạt: `b - c = 6 >= min_net_gain (4)`, `critical = 0 <= max_critical (0)`, `Δtoken = +12.07% <= max_token_increase_pct (20%)`; `require_significance = false` nên không chặn theo `p = 0.1460 > alpha (0.10)`. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán `Δpass = +15 pp`, đo thật `+15.0 pp` (20/40 → 26/40, `b = 9`, `c = 3`), khớp dự đoán về mức tăng ròng nhưng không lường trước hồi quy `c = 3` (gồm 1 bài protected). Dự đoán `Δtoken = +10%`, đo thật `+12.07%` (466.55 → 522.85 token/tác vụ), cao hơn dự đoán +2.07 điểm phần trăm do phần `completion_tokens` cũng tăng nhẹ cùng `prompt_tokens`, vẫn nằm dưới trần 20%. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 12 bài đổi kết quả trên 40 cặp (`n11 = 17`, `n00 = 11`, `b = 9`, `c = 3`): **9 bài cải thiện (`b`):** 5 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), 1 bài `merge_config` (`val-merge-config-ab1d9cd77f`), 1 bài `paginate` (`val-paginate-2f5a39369a`), 1 bài `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 bài `round_money` (`val-round-money-a9c0827bec`). **3 bài bị làm hỏng (`c`):** `val-normalize-name-3840694b19` (**protected**, họ `normalize_name`), `val-merge-config-42f448b180` (`merge_config`) và `val-round-money-5f2bccfabe` (`round_money`). Đáng chú ý, họ `chunk` cải thiện 5/5 nhưng `moving_average` không tăng thêm bài nào và prompt mới gây tác dụng phụ lên 3 họ khác. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` tác vụ (8 bài protected), nên độ bất định thống kê lớn: khoảng tin cậy bootstrap 90% rất rộng `[0.0, 30.0] pp` (chạm 0 ở biên dưới) và McNemar hai phía `p = 0.1460` chưa có ý nghĩa ở mức 0.10. Ngoài ra, nếu liên tục sửa ứng viên dựa trên kết quả `val` rồi chọn bản điểm cao nhất trên cùng tập này sẽ gây thiên lệch chọn lựa (winner's curse / overfit vào `val`), làm ước lượng cải thiện bị thổi phồng. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên sẽ đánh giá trên tập held-out sau bước `freeze` cho cả `v0` và ứng viên `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Giữ nguyên `v0` làm `ACTIVE` trên workspace đã khóa này. Ở một vòng lặp mới trên workspace sạch, cần thu hẹp thay đổi về đúng một họ mục tiêu (ví dụ chỉ bổ sung quy tắc biên cho `chunk` hoặc tách thành skill riêng theo họ) để giảm tác dụng phụ lên `normalize_name`, `merge_config`, `round_money`; khóa ứng viên mới trước khi đo ghép cặp trên `val`, kiểm chứng `c <= 2` và `c_protected = 0`, rồi đối chiếu độc lập trên tập riêng (`val_b` / held-out) trước khi duyệt `release`. |
