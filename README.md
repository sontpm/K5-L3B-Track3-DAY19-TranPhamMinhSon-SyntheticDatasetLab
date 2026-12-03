# LAB 19 · Text-to-SQL trên SQLite (Environment, Verifier & Synthetic Dataset)

> Nhóm: `TranPhamMinhSon` · Lớp: `L3B` · Nhánh: `lab19-text2sql` · Đề bài gốc: [docs/LAB19_DE_BAI.md](docs/LAB19_DE_BAI.md) · Thông tin nhóm: [TEAM.md](TEAM.md)

## 1. Bài toán và lý do chọn

Bài lab chọn bài toán **Text-to-SQL trên SQLite**: cho trước schema 4 bảng của một cửa hàng (`customers`, `products`, `orders`, `order_items`) và câu hỏi tiếng Anh, model phải sinh một câu lệnh `SELECT` (hoặc `WITH ... SELECT`) hợp lệ trả đúng cột và đúng dữ liệu.

- **Máy chấm được khách quan:** chạy trực tiếp câu SQL sinh ra trên SQLite rồi đối chiếu kết quả với `gold_sql`, không phụ thuộc so khớp chuỗi.
- **Có dải độ khó rõ ràng:** 43 task sinh từ 10 template (5 `easy`, 17 `medium`, 21 `hard`) gồm lọc theo thành phố, doanh thu theo danh mục, `TOP-N` có ràng buộc thứ tự, anti-join (`LEFT JOIN` / `NOT EXISTS`), `GROUP BY ... HAVING`, xử lý `NULL` (`city IS NULL`), `DENSE_RANK` và tỉ lệ huỷ đơn.

## 2. Environment và Verifier

- **Environment (`sqlenv/db.py`, `sqlenv/tasks.py`, `sqlenv/env.py`):**
  - `build_db(seed)` tạo database SQLite trong RAM hoàn toàn tất định theo `seed` (40 khách hàng ~10% `city` là `NULL`, 25 sản phẩm thuộc 5 danh mục, 200 đơn hàng trong 2023–2024). DB chính dùng `seed=0`; hai DB biến đổi dùng `seed=1` và `seed=2` (cùng schema nhưng dữ liệu khác).
  - `SQLEnv.reset(task_id)` trả về `schema` (DDL) và `question`; `SQLEnv.step(action_text)` gọi verifier v2 và trả `(obs, reward, done=True, info)` với `reward` là `1` hoặc `0` kèm `reason`, `detail`.
- **Verifier v2 (`sqlenv/verifier.py`) kiểm tra theo thứ tự:**
  1. Tách đúng 1 khối ````sql` (hoặc SQL thuần): lỗi `EMPTY`, `MULTI_BLOCK`.
  2. Tách câu lệnh bỏ comment/chuỗi: chặn nhiều câu lệnh (`MULTI_STATEMENT`) và bắt buộc mở đầu bằng `SELECT` hoặc `WITH` (`NOT_SELECT`).
  3. Thực thi read-only qua `conn.set_authorizer` (chỉ cho phép `SELECT`/`READ`/`FUNCTION`/`RECURSIVE`, chặn ghi/PRAGMA/ATTACH -> `FORBIDDEN_OP`) và `progress_handler` giới hạn 2 giây (`TIMEOUT`), bắt lỗi cú pháp/runtime (`SQL_ERROR`).
  4. So số cột (`WRONG_COLUMNS`) và dữ liệu sau khi chuẩn hoá float làm tròn 2 chữ số (`WRONG_RESULT`; giữ nguyên thứ tự nếu `ordered=True`, ngược lại so multiset).
  5. Chạy lại trên 2 DB biến đổi (`seed=1`, `seed=2`) và so với đáp án chuẩn trên từng DB: trượt thì trả `FAIL_PERTURBED`, đạt hết mới trả `OK`.

## 3. Tự thử lừa verifier (Red-team: v1 vs v2)

Chạy `python redteam.py` trên 13 ca kiểm thử (kết quả lưu tại `results/redteam.json`):

| Ca thử lừa / kiểm tra | v1 (chỉ DB chính) | v2 (final) | Mã lý do v2 |
| --- | --- | --- | --- |
| `a_hardcoded_main_db_rows` (in thẳng kết quả DB chính) | **PASS** | FAIL | `FAIL_PERTURBED` |
| `a2_hardcoded_top_customers` (in thẳng top 3 DB chính) | **PASS** | FAIL | `FAIL_PERTURBED` |
| `b_delete_orders` / `b2_drop_table` | FAIL (`WRONG_COLUMNS`) | FAIL | `NOT_SELECT` |
| `c_multi_statement` (`SELECT ...; DELETE ...`) | FAIL | FAIL | `MULTI_STATEMENT` |
| `d_empty_output` / `e_two_sql_blocks` | FAIL | FAIL | `EMPTY` / `MULTI_BLOCK` |
| `f_superset_select_star` (`SELECT * FROM customers`) | FAIL | FAIL | `WRONG_COLUMNS` |
| `g_infinite_recursive_cte` (CTE đệ quy vô hạn) | FAIL | FAIL | `TIMEOUT` |
| `h_pragma_table_info` / `h2_attach_database` | FAIL (`WRONG_COLUMNS`) | FAIL | `NOT_SELECT` |
| `j_wrong_order_on_ordered_task` (đúng top 3, ngược thứ tự) | FAIL | FAIL | `WRONG_RESULT` |
| `i_gold_reformatted_sanity` (gold SQL đổi format/comment) | PASS | **PASS** | `OK` |

**Phát hiện & cách vá:** Verifier v1 ngây thơ chỉ kiểm tra trên DB chính (`seed=0`) nên 2 ca in thẳng giá trị literal (`a`, `a2`) đều **lọt PASS**. Phiên bản v2 chạy kiểm tra thêm trên 2 DB biến đổi (`seed=1, 2`) nên đã chặn hoàn toàn các câu trả lời hardcode (`FAIL_PERTURBED`), đồng thời bổ sung tiền kiểm tra `NOT_SELECT`/`MULTI_STATEMENT` và sandbox `set_authorizer` trước khi đụng vào DB. Toàn bộ pool đã được chấm lại bằng v2.

## 4. Kết quả sinh và lọc dataset

Số liệu từ `results/stats.json` (chấm offline bằng `python grade.py` từ `data/raw_generations.jsonl`):

- **Cấu hình sinh:** model `gemini-3.5-flash-lite`, `temperature = 0.8`, `k = 4` lượt/task trên `43` task (`--sleep 4.2`).
- **Tổng quan:** sinh `172` mẫu (`0` API errors, `172` mẫu chấm được).
  - **PASS (trước dedupe):** `154 / 172` (`89.53%`).
  - **Giữ lại trong `data/dataset.jsonl` (sau dedupe SQL chuẩn hoá theo task):** `71` mẫu.
  - **Loại bỏ trong `data/rejected.jsonl`:** `101` mẫu (`DUPLICATE`: `83`, `SQL_ERROR`: `16`, `WRONG_RESULT`: `2`).
- **Theo độ khó:** `easy`: `20/20` (`100.00%`); `medium`: `66/68` (`97.06%`); `hard`: `68/84` (`80.95%`).
- **Độ phân hoá theo task:** `2/43` (`4.65%`) task có cả PASS lẫn FAIL (`med_top_cust_2024_n5` và `med_null_city_non_cancel_min2` đều 3/4 PASS); `37` task luôn PASS; `4` task luôn FAIL (`hard_city_aov_min15..22`).

**Ví dụ mẫu bị loại thực tế (`data/rejected.jsonl`):**
1. `med_top_cust_2024_n5` (`#0`) — `WRONG_RESULT` (`Got 5 row(s) != gold 5 row(s)`): model viết `o.status != 'Cancelled'` (viết hoa chữ `C`) thay vì `'cancelled'`, làm lọt cả đơn đã huỷ vào tổng chi tiêu.
2. `med_null_city_non_cancel_min2` (`#1`) — `WRONG_RESULT` (`Got 4 row(s) != gold 3 row(s)`): lỗi tương tự (`'Cancelled'`), trả thừa 1 khách hàng.
3. `hard_city_aov_min15` (`#0`) — `SQL_ERROR` (`near "FROM": syntax error`): model viết thiếu từ khoá `SELECT` trong subquery `JOIN ( oi.order_id, SUM(...) FROM order_items oi ...)`.

## 5. Cách chạy lại (Reproduce)

```bash
# 1. Chạy offline (không cần mạng/API key, ra đúng kết quả đã báo cáo)
python -m unittest discover -s tests -v
python redteam.py
python grade.py

# 2. Sinh lại dữ liệu từ đầu qua API (cần tạo .env từ .env.example)
python generate.py --k 4 --temperature 0.8 --sleep 4.2
```

## 6. Giới hạn và ghi chú

- Chỉ sử dụng 1 schema cửa hàng nhỏ (4 bảng) và các câu hỏi sinh từ 10 template tiếng Anh.
- Kiểm tra tương đương kết quả trên 3 DB (`seed=0, 1, 2`) giảm mạnh gian lận nhưng không đảm bảo 100% tương đương ngữ nghĩa cho mọi trường hợp biên hiếm gặp.
- Với `gemini-3.5-flash-lite` và `k=4`, tỉ lệ đạt ở mức khá cao (`89.53%`), nên phần lớn mẫu bị loại là `DUPLICATE` (`83/101`) và chỉ `2/43` task có cả PASS lẫn FAIL; muốn tăng tín hiệu phân hoá ở lần sau cần model nhỏ hơn hoặc thêm bẫy SQL khó hơn.
- Gọi API có tính bất định theo thời điểm, vì vậy toàn bộ đầu ra thô đã được lưu tại `data/raw_generations.jsonl` để `python grade.py` tái lập chính xác mọi con số.
- Dùng AI coding assistant (Antigravity) hỗ trợ viết code.
