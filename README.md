# Bài tập: thông báo đăng ký môn bằng RabbitMQ

Bốn chương trình Python chạy độc lập, tương ứng bốn ô trên slide:

| Chương trình | Lệnh | Chức năng |
| --- | --- | --- |
| Đăng ký | `python -m enrollment.registration` | Gửi đăng ký, lưu lịch sử, gửi lại thông báo cũ |
| Email | `python -m enrollment.email` | In “Đã gửi email cho SV…” |
| Học phí | `python -m enrollment.tuition` | Cộng tín chỉ theo sinh viên, nhân đơn giá, in tổng tiền |
| Thời khóa biểu | `python -m enrollment.timetable` | Thêm môn, in danh sách môn của sinh viên |

Email được mô phỏng bằng việc in ra màn hình theo đúng đề. Thời khóa biểu là danh sách môn; ảnh đề không yêu cầu ngày, giờ hay phòng học. Phần 5 câu hỏi ở slide sau chưa được cung cấp. Các tình huống demo bên dưới giúp quan sát hành vi của chương trình, không phải nội dung suy đoán của slide đó.

## Cài đặt

Cần Python 3.10 trở lên và Docker Desktop đang chạy với Linux containers. Mở PowerShell tại thư mục dự án:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
docker compose up -d --wait
```

Nếu PowerShell không cho chạy `Activate.ps1`, dùng trực tiếp `.\.venv\Scripts\python.exe` thay cho `python` trong các lệnh dưới đây. Mỗi terminal cần kích hoạt môi trường riêng.

RabbitMQ Management: <http://localhost:15672>, tài khoản demo `student` / `local-demo-only`. Cổng AMQP `5672`; cả hai cổng chỉ được mở trên localhost. Đây là tài khoản công khai dành cho bài tập chạy cục bộ.

## Chạy bốn chương trình

Mở ba terminal cho ba dịch vụ nhận:

```powershell
# Terminal 1
python -m enrollment.email
```

```powershell
# Terminal 2: mặc định 500.000 VND/tín chỉ
python -m enrollment.tuition --unit-price 500000
```

```powershell
# Terminal 3
python -m enrollment.timetable
```

Trong terminal thứ tư, gửi hai đăng ký cho cùng sinh viên:

```powershell
python -m enrollment.registration register SV001 CSDL 3
python -m enrollment.registration register SV001 MMT 2
```

Kết quả mong đợi ở mỗi terminal:

```text
Email:
Đã gửi email cho SV SV001: đăng ký môn CSDL (3 tín chỉ) [mã thông báo]
Đã gửi email cho SV SV001: đăng ký môn MMT (2 tín chỉ) [mã thông báo]

Học phí:
SV SV001: 3 tín chỉ, tổng học phí 1.500.000 VND
SV SV001: 5 tín chỉ, tổng học phí 2.500.000 VND

Thời khóa biểu:
SV SV001: danh sách môn: CSDL
SV SV001: danh sách môn: CSDL, MMT
```

Xem lịch sử và gửi lại một thông báo cũ; thay giá trị ví dụ bằng mã thực tế từ lịch sử:

```powershell
python -m enrollment.registration history
python -m enrollment.registration resend MA_THONG_BAO_TU_LICH_SU
```

Lệnh `resend` giữ nguyên mã và nội dung. Ba dịch vụ in “Bỏ qua thông báo trùng”; học phí không tăng và email không được mô phỏng lần nữa. Mã chống trùng được lưu trên đĩa nên vẫn có hiệu lực sau khi tắt/mở dịch vụ.

`register` luôn tạo một mã mới và được hiểu là một đăng ký mới. Nếu gọi `register` hai lần với cùng môn, học phí được cộng hai lần; danh sách môn chỉ hiển thị môn đó một lần. Dùng `resend` khi cần thử lại cùng một đăng ký. Đề chưa quy định cấm đăng ký lại môn hoặc hủy môn.

## Thông báo và kiến trúc

Mỗi thông báo có đủ bốn trường bắt buộc và thêm phiên bản cấu trúc:

```json
{
  "event_id": "d81e0276-132b-4af3-a9ef-c0a4789148c7",
  "student_id": "SV001",
  "course_id": "CSDL",
  "credits": 3,
  "schema_version": 1
}
```

`event_id` là UUID do chương trình đăng ký tạo. Tín chỉ là số nguyên từ 1–30; mã sinh viên, mã môn và mã thông báo là chuỗi không rỗng, không có khoảng trắng ở hai đầu.

```mermaid
flowchart LR
    R[Đăng ký] --> X{enrollment.registered<br/>fanout}
    X --> E[enrollment.email] --> EC[Email]
    X --> T[enrollment.tuition] --> TC[Học phí]
    X --> S[enrollment.timetable] --> SC[Thời khóa biểu]
    E & T & S -. thông báo lỗi .-> D[enrollment.rejected]
    D --> DL[enrollment.dead_letters]
```

Exchange `fanout` gửi một bản sao đến mỗi queue riêng. Nếu dùng chung một queue cho cả ba dịch vụ, các dịch vụ sẽ chia nhau thông báo và không đáp ứng yêu cầu mỗi bên đều nhận được đăng ký.

- Publisher khai báo cả ba queue trước khi gửi, nên dịch vụ chưa chạy vẫn có thông báo chờ.
- Exchange và queue là **durable**, thông báo là **persistent**, Docker có volume dữ liệu RabbitMQ.
- **Publisher confirm** xác nhận broker đã nhận; `mandatory=True` phát hiện trường hợp không có queue nhận. Xác nhận này không đồng nghĩa ba dịch vụ đã xử lý xong.
- Consumer dùng **manual ACK** và `prefetch_count=1`. Chỉ ACK sau khi giao dịch SQLite đã commit. Nếu kết nối mất trước ACK, RabbitMQ có thể giao lại thông báo.
- Mỗi dịch vụ có SQLite riêng, dùng `event_id` duy nhất để bỏ qua bản giao lại. Trùng mã nhưng khác nội dung bị từ chối. Đây là giao nhận có thể lặp với xử lý chống trùng, không phải cam kết truyền đúng một lần.
- Thông báo sai định dạng hoặc xung đột mã được NACK với `requeue=False` và chuyển đến dead-letter queue. Lỗi lưu trữ làm consumer dừng; thông báo chưa ACK được giao lại khi kết nối đóng.
- Publisher lưu thông báo trước khi gửi. Nếu RabbitMQ ngừng hoặc mất xác nhận, lấy mã trong `history` và dùng `resend`. Việc gửi lại là thủ công.

Dữ liệu ứng dụng nằm ở `data/registration.sqlite3`, `email.sqlite3`, `tuition.sqlite3`, `timetable.sqlite3`. Giữ thư mục này để bảo toàn lịch sử và chống trùng. Khi tăng số consumer cùng dịch vụ trên một máy, chúng phải dùng chung tệp SQLite của dịch vụ đó. Đơn giá được áp dụng cho tổng tín chỉ khi in kết quả; hãy giữ cùng một đơn giá giữa các consumer học phí.

Dòng email là mô phỏng bằng stdout sau giao dịch lưu trữ. Nếu tiến trình dừng đúng giữa commit và in, có thể thiếu dòng in; không có giao dịch nguyên tử giữa SQLite và stdout hoặc SMTP thật.

## Tình huống trình diễn

1. **Một đăng ký, ba bên nhận:** chạy bốn chương trình và đăng ký `SV001 CSDL 3`.
2. **Cộng dồn và tách sinh viên:** đăng ký thêm `SV001 MMT 2` và `SV002 CTDL 4`; học phí lần lượt là 2.500.000 và 2.000.000 VND.
3. **Dịch vụ tạm tắt:** dừng email bằng Ctrl+C, tạo đăng ký mới, mở lại email; thông báo chờ được xử lý.
4. **Gửi lại thông báo cũ:** dùng `history` và `resend`; quan sát cả ba dịch vụ bỏ qua trùng, kể cả sau khởi động lại.
5. **RabbitMQ tạm dừng:** chạy `docker compose stop rabbitmq`, tạo đăng ký; chương trình báo lỗi nhưng lưu mã. Chạy `docker compose up -d --wait`, gửi lại theo mã đó. Có thể dùng `docker compose restart rabbitmq` để quan sát queue và thông báo persistent sau khởi động broker.

Trên trang Management, xem exchange `enrollment.registered`, ba queue và số `Ready`/`Unacked`. Thông báo lỗi nằm trong `enrollment.dead_letters`.

## Kiểm thử

Kiểm thử xử lý thông báo và dữ liệu cục bộ, không cần broker:

```powershell
python -m unittest discover -v
```

Kiểm thử tích hợp với RabbitMQ thật:

```powershell
docker compose up -d --wait
$env:RUN_RABBITMQ_TESTS = "1"
python -m unittest discover -v
Remove-Item Env:\RUN_RABBITMQ_TESTS
```

Bộ tích hợp tạo một virtual host ngẫu nhiên và thư mục dữ liệu tạm, xóa chúng khi hoàn tất, không sử dụng queue hay lịch sử demo. Nó kiểm tra fanout khi consumer offline, cộng học phí, chống trùng sau khởi động lại, dead-letter, giao lại khi chưa ACK và gửi lại sau lỗi publish. Tài khoản kiểm thử cần quyền quản trị để tạo/xóa virtual host; tài khoản trong Compose đáp ứng điều này.

Biến môi trường tùy chọn:

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `RABBITMQ_URL` | `amqp://student:local-demo-only@localhost:5672/%2F` | Kết nối của ứng dụng |
| `DATA_DIR` | `data` | Thư mục SQLite |
| `RUN_RABBITMQ_TESTS` | Chưa đặt | Đặt `1` để chạy tích hợp |
| `RABBITMQ_TEST_URL` | Giống URL mặc định của ứng dụng | Broker kiểm thử; bộ test tự thay virtual host |
| `RABBITMQ_MANAGEMENT_URL` | `http://localhost:15672` | API quản trị cho bộ test, dùng tài khoản trong URL kiểm thử |

Các consumer nhận `--max-messages N` để dừng sau N lần nhận (kể cả thông báo trùng/lỗi), tiện khi demo và kiểm thử tự động.

Dừng các consumer bằng Ctrl+C. Dừng hạ tầng bằng `docker compose down`; volume RabbitMQ và thư mục `data/` vẫn được giữ.
