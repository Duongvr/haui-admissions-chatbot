# Thiết kế tra cứu điểm chuẩn HaUI

## Phạm vi

Open WebUI tiếp tục hiển thị chat và truy xuất các thông báo tuyển sinh đã nhập vào bộ kiến thức **HaUI Tuyển sinh**. PostgreSQL trả về điểm chuẩn theo mã xét tuyển, năm và phương thức. Ollama tóm tắt quy chế, hồ sơ, lịch hoặc hướng dẫn lấy từ bộ tài liệu.

```mermaid
flowchart TD
    A["Câu hỏi trong Open WebUI"] --> B["Xác định nội dung cần tra"]
    B -->|Điểm chuẩn hoặc điểm sàn| C["Tra cứu PostgreSQL"]
    B -->|Hồ sơ, quy chế hoặc lịch| D["Tra cứu kho Kiến thức HaUI"]
    C --> E["Trả điểm, năm, phương thức và nguồn"]
    D --> F["Ollama soạn câu trả lời kèm nguồn"]
```

## Một bản ghi điểm

| Trường | Cách dùng |
| --- | --- |
| `program_id` | Tham chiếu `programs.id`. Nhập mã xét tuyển thật vào `programs.code`. Các mã như `CNTT` trong dữ liệu seed cũ là dữ liệu mẫu. Tên viết tắt dùng để tìm ứng viên mã xét tuyển ở bước tra cứu. |
| `admission_year` | Năm tuyển sinh ghi trong bảng gốc. Đề án xuất bản năm 2024 có thể chứa điểm của năm 2023. |
| `round_code` | Mã đợt thống nhất trong ứng dụng. Ví dụ `MAIN` cho đợt chính và `SUPPLEMENT_1` cho đợt bổ sung thứ nhất. |
| `method_code` | Mã phương thức như `PT3` theo công bố đúng năm. Nếu một mức điểm áp dụng cho nhiều phương thức, tạo một dòng cho mỗi phương thức. |
| `cutoff_kind` | `FINAL` là điểm trúng tuyển, `ENTRY_THRESHOLD` là ngưỡng đầu vào và `EARLY_ELIGIBILITY` là điểm đủ điều kiện xét tuyển sớm. |
| `score_basis`, `score_scale` | Lưu loại và thang điểm theo nguồn. `ADMISSION` là điểm xét tuyển công bố, `HSA_RAW` và `TSA_RAW` là điểm bài thi gốc khi có cột riêng. |
| `subject_group`, `applicable_groups` | Dùng `ALL` nếu nguồn công bố một mức điểm chung. Điền danh sách tổ hợp đã xác minh vào `applicable_groups`. Nếu nguồn công bố điểm riêng theo tổ hợp, điền mã cụ thể vào `subject_group`. |
| `tie_breaker`, `source_url`, `source_section` | Giữ tiêu chí phụ, URL công bố và vị trí trong nguồn để đối chiếu. |

Khóa duy nhất bao gồm ngành, năm, đợt, phương thức, loại điểm, loại thang quy đổi và tổ hợp. Khi nhập dữ liệu, giữ các ô thiếu điểm ngoài bảng công bố và ghi lại để kiểm tra. Nếu hai nguồn ghi điểm khác nhau cho cùng một khóa, đối chiếu bản công bố của HaUI trước khi cập nhật.

## Chạy thử trong pgAdmin

1. Mở **Query Tool** của database `haui_admissions`. Nếu schema `haui_admissions` chưa có bảng `programs`, chạy `db/schema.sql` trước.
2. Mở và chạy `db/admission_cutoffs.sql`.
3. Mở và chạy `db/seed_admission_cutoffs_demo.sql`. Script thêm ngành Kỹ thuật phần mềm và bốn bản ghi mẫu. Chạy lại sẽ không tạo bản ghi trùng. Với bản ghi mẫu cũ có cùng điểm và nguồn, script có thể điền thêm tổ hợp đã xác minh.
4. Chạy truy vấn sau để kiểm tra đường tra cứu điểm thi THPT năm 2023.

```sql
SELECT p.code, p.name, c.admission_year, c.method_code,
       c.score, c.score_scale, c.tie_breaker, c.source_url, c.source_section
FROM haui_admissions.admission_cutoffs AS c
JOIN haui_admissions.programs AS p ON p.id = c.program_id
WHERE p.code = '7480103'
  AND c.admission_year = 2023
  AND c.round_code = 'MAIN'
  AND c.method_code = 'PT3'
  AND c.cutoff_kind = 'FINAL'
  AND c.score_basis = 'ADMISSION';
```

Kết quả dự kiến là một dòng **24,54/30**. Nếu đổi năm thành `2025`, truy vấn trả **21,75/30** và tiêu chí phụ `TTNV≤5`. [Đề án HaUI có cột điểm năm 2023](https://www.haui.edu.vn/vn/tin-tuc/de-an-tuyen-sinh-trinh-do-dai-hoc-nam-2024/64884) · [Kết quả xét tuyển HaUI năm 2025](https://www.haui.edu.vn/vn/page/ts/detail/66797).

## Nạp dữ liệu điểm chuẩn 2023–2026

Trong Query Tool của `haui_admissions`, mở và chạy toàn bộ `db/import_admission_cutoffs_2023_2026.sql`. Script tự tạo hoặc cập nhật bảng điểm nếu schema đã có bảng `haui_admissions.programs`. Script dùng 446 bản ghi điểm trúng tuyển đợt chính và có thể chạy lại. Nếu bảng hiện có điểm khác cho cùng khóa, script hủy lượt nhập và báo mã xét tuyển, năm, phương thức cần đối chiếu. Dữ liệu thử đã nạp trước đó có thể giữ lại. Nếu Query Tool còn giao dịch lỗi từ lần chạy trước, mở Query Tool mới hoặc chạy riêng `ROLLBACK;` trước khi chạy file.

| Năm | Số bản ghi theo ngành và phương thức | Dữ liệu |
| --- | ---: | --- |
| 2023 | 50 | Điểm thi THPT (PT3) từ Hướng nghiệp Việt. |
| 2024 | 52 | Điểm thi THPT (PT3) và tiêu chí phụ từ thông báo HaUI. |
| 2025 | 179 | Các phương thức và tiêu chí phụ trong bảng điểm HaUI. Một ngành có thể có nhiều dòng. |
| 2026 | 165 | Điểm xét tuyển thang 30 theo PT2, PT3, PT4, PT5 từ Tuyensinh247. Mã và tên chương trình đối chiếu với danh mục tuyển sinh HaUI. |

Điểm sàn, điểm đủ điều kiện xét tuyển sớm, điểm thi HSA/TSA gốc và các đợt bổ sung chưa có trong gói nhập này. Để tái tạo file SQL từ các bảng Markdown hiện có, chạy `python .\scripts\build_cutoffs_sql.py` tại thư mục project. Nếu đã bật Pipe trên Open WebUI, cập nhật nội dung Function từ file `scripts/haui_cutoffs_pipe.py` để hỗ trợ tên chương trình theo năm và nhận diện HSA/TSA cho năm 2025–2026.

## Thiết kế phần kết nối chatbot

1. Nhận câu hỏi và trích mã hoặc tên ngành, năm, phương thức và đợt. Nếu thiếu năm, hỏi lại. Nếu tên ngành khớp nhiều chương trình, hiển thị các mã để người dùng chọn.
2. Gọi hàm tra cứu Python với các trường đã chuẩn hóa. Hàm dùng tài khoản PostgreSQL có quyền đọc hai bảng cần thiết và truy vấn có tham số. Với câu hỏi chỉ nêu “điểm chuẩn”, lọc theo `FINAL`. Khi có nhiều phương thức hoặc đợt còn phù hợp, liệt kê với nhãn riêng hoặc hỏi thêm nếu cần một kết quả duy nhất.
3. Dựng câu trả lời về điểm trực tiếp từ kết quả truy vấn. Mỗi mức điểm đi kèm năm, phương thức, thang điểm, tiêu chí phụ nếu có và URL nguồn. Nếu dữ liệu không khớp, báo rõ chưa có bản ghi cho bộ điều kiện đó. Các câu hỏi về nội dung thông báo tiếp tục đi qua preset RAG.

| Ca kiểm thử | Kết quả mong đợi |
| --- | --- |
| `7480103`, năm 2023, PT3 | Trả 24,54/30 và đúng nguồn cho năm 2023. |
| `7480103`, năm 2025, PT3 | Trả 21,75/30 và tiêu chí phụ TTNV≤5. |
| `7480103`, năm 2025, chưa nêu phương thức | Xử lý được ba phương thức PT2, PT3, PT5 mà HaUI công bố cùng mức điểm. |
| Hỏi điểm sàn của ngành đã có điểm chuẩn | Chỉ tra loại `ENTRY_THRESHOLD` và báo thiếu bản ghi nếu chưa có. |
| “Kỹ thuật phần mềm lấy bao nhiêu?” | Hỏi lại năm tuyển sinh. |

## Cài bản thử trong Open WebUI

1. Chạy schema và dữ liệu thử trong pgAdmin theo các bước ở trên.
2. Trong pgAdmin, tạo một **Login/Group Role** tên `haui_cutoff_reader`, đặt mật khẩu ở tab **Definition** và bật **Can login?** trong tab **Privileges**. Mở lại Query Tool của `haui_admissions` bằng tài khoản quản trị và cấp quyền đọc cần thiết.

```sql
GRANT CONNECT ON DATABASE haui_admissions TO haui_cutoff_reader;
GRANT USAGE ON SCHEMA haui_admissions TO haui_cutoff_reader;
GRANT SELECT ON haui_admissions.programs, haui_admissions.admission_cutoffs
TO haui_cutoff_reader;
```

3. Trong Open WebUI, mở **Admin Panel → Functions → Create**. Đặt ID `haui_cutoffs`, dán nội dung `scripts/haui_cutoffs_pipe.py`, lưu và bật Function. ID này xuất hiện trong trình chọn model với tên **HaUI - Tra cứu điểm chuẩn**.
4. Mở **Valves** của Function và điền các giá trị sau. Mật khẩu dùng trong cấu hình quản trị của Open WebUI, giữ ngoài Git.

| Thiết lập | Giá trị cho bản thử |
| --- | --- |
| `POSTGRES_DSN` | `host=host.docker.internal port=5432 dbname=haui_admissions user=haui_cutoff_reader password='MAT_KHAU_THUC'`. Nếu Open WebUI chạy trực tiếp trên Windows, dùng `host=127.0.0.1`. |
| `RAG_MODEL_ID` | Dùng ID model Ollama gốc `haui-admissions-model:latest` khi tra kho trực tiếp. Nếu để trống `RAG_KNOWLEDGE_ID`, có thể dùng preset cũ đã gắn bộ kiến thức, ví dụ `haui-rag`. |
| `RAG_KNOWLEDGE_ID` | Mở **Không gian làm việc → Kiến thức → HaUI Tuyển sinh** và lấy ID ở cuối URL. Pipe dùng ID này để truy xuất trực tiếp với quyền của người đang chat. |
| `RAG_TOP_K` | Mặc định tìm tối đa 3 đoạn trước khi lọc theo năm và hệ đào tạo. |
| `WEBUI_INTERNAL_PORT` | `8080` với container `haui-webui`. Nếu chạy trực tiếp bằng script Windows trong repo, điền `8088`. |

5. Mở chat mới, chọn **HaUI - Tra cứu điểm chuẩn**. Hỏi về điểm ngành Kỹ thuật phần mềm 2023 theo điểm thi THPT, rồi hỏi về hồ sơ nhập học để thử cả hai luồng. Câu hỏi về điểm phải kèm nguồn HaUI. Câu hỏi hồ sơ phải hiện câu trả lời dần và có tài liệu đi kèm. Phiên bản truy xuất trực tiếp đã được đối chiếu với API của Open WebUI 0.13.3.

Với câu hỏi học phí mỗi tín chỉ có năm và hệ đào tạo, Pipe có thể trả mức học phí trực tiếp khi tìm được một tệp phù hợp và tệp ghi rõ một mức duy nhất theo đơn vị đồng/tín chỉ. Nếu thiếu các điều kiện đó, câu hỏi tiếp tục qua luồng RAG.

Nếu Pipe báo lỗi kết nối PostgreSQL, kiểm tra host, user, mật khẩu và các quyền ở bước 2. Nếu cổng kết nối được nhưng PostgreSQL từ chối phiên từ Docker, đối chiếu nhật ký PostgreSQL và cấu hình `pg_hba.conf` để cho phép đúng tài khoản, database và địa chỉ mạng của container.
