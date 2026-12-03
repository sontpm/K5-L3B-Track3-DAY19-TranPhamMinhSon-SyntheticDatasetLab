# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `TranPhamMinhSon`
- Lớp: `L3B`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): Repo Git này, nhánh `lab19-text2sql`
- Task nhóm chọn: Text-to-SQL trên SQLite (schema cửa hàng 4 bảng, 43 task ở 3 mức độ, verifier thực thi read-only và kiểm tra trên 3 DB theo seed để chống hardcode)

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Trần Phạm Minh Sơn | 2A202603802 | Environment, Verifier, Dataset và README |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## TranPhamMinhSon-2A202603802

### Phần việc phụ trách

Phụ trách cả Phần 1 (environment, verifier, red-team) và Phần 2 (sinh, chấm lọc dataset, README):
- Phần 1: `sqlenv/__init__.py`, `sqlenv/db.py`, `sqlenv/tasks.py`, `sqlenv/env.py`, `sqlenv/verifier.py`, `redteam.py`, `tests/test_verifier.py`
- Phần 2 & báo cáo: `sqlenv/llm.py`, `generate.py`, `grade.py`, `data/raw_generations.jsonl`, `data/dataset.jsonl`, `data/rejected.jsonl`, `results/redteam.json`, `results/stats.json`, `README.md`, `TEAM.md`

### Đóng góp cụ thể

- Thiết kế database SQLite 4 bảng (`customers`, `products`, `orders`, `order_items`) sinh tất định theo `seed` và 43 task từ 10 template (easy/medium/hard), bọc trong `SQLEnv.reset` / `SQLEnv.step`.
- Xây dựng verifier v2 tách đúng 1 block SQL, chặn multi-statement và lệnh không phải `SELECT`/`WITH`, thực thi read-only qua `set_authorizer` với timeout 2s, đối chiếu cột/dòng và kiểm tra lại trên 2 DB biến đổi (`seed=1, 2`).
- Thử lừa verifier qua 13 ca red-team: phát hiện 2 ca in thẳng kết quả DB chính lọt qua v1 nhưng đã bị v2 chặn (`FAIL_PERTURBED`), các ca phá hoại (`DELETE`, `DROP`, `PRAGMA`, `ATTACH`, multi-statement, recursive CTE vô hạn, sai thứ tự) đều bị chặn; đã chấm lại toàn bộ pool bằng v2.
- Sinh `172` mẫu bằng `gemini-3.5-flash-lite` (`temperature=0.8`, `k=4`, `0` API errors): `154` mẫu PASS (`89.53%`), lọc trùng SQL chuẩn hoá còn `71` mẫu trong `data/dataset.jsonl`, loại `101` mẫu (`DUPLICATE`: 83, `SQL_ERROR`: 16, `WRONG_RESULT`: 2) trong `data/rejected.jsonl`.
- Dùng AI coding assistant (Antigravity) hỗ trợ viết code.

### Bằng chứng

- File code & dữ liệu: `sqlenv/`, `redteam.py`, `generate.py`, `grade.py`, `tests/test_verifier.py`, `data/raw_generations.jsonl`, `data/dataset.jsonl`, `data/rejected.jsonl`, `results/redteam.json`, `results/stats.json`, `README.md` (xem `git log` nhánh `lab19-text2sql` sau khi commit).
- Lệnh chạy lại offline cho kết quả giống hệt (không cần API key):
  - `python -m unittest discover -s tests -v` (3/3 tests OK)
  - `python redteam.py` (13 ca red-team -> `results/redteam.json`)
  - `python grade.py` (chấm lại `data/raw_generations.jsonl` -> `71` giữ, `101` loại, pass rate `89.53%`)
