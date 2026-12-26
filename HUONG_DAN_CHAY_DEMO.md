# WorkSpaceHub: hướng dẫn chạy demo

Hệ thống đặt chỗ không gian làm việc theo hướng Microservice, môn Kiến trúc và thiết kế phần mềm (INT1427).
GVHD: ThS. Lâm Duy Quý. Nhóm 14: Vũ Công Cảnh (K23DTCN330), Nguyễn Ngọc Tú (K23DTCN402), Lê Việt Hưng (K23DTCN502).

Dự án có hai bản, dùng chung một bộ API và một giao diện:

| | Bản Python (`demo-server/`) | Bản Spring Boot (`spring-boot-microservices/`) |
|---|---|---|
| Mục đích | Demo nhanh khi bảo vệ | Hiện thực đúng công nghệ trong báo cáo |
| Cần cài | Python 3.9 trở lên | Docker Desktop, cấp khoảng 6 GB RAM |
| Service | 5 service, mỗi service là tiến trình riêng, booking chạy 3 bản sao | 5 service, mỗi service là container riêng, booking chạy 3 bản sao |
| CSDL | 5 file SQLite riêng | PostgreSQL (4 database) và MongoDB |
| RabbitMQ, Redis, Eureka | Mô phỏng | Thật |
| Tua thời gian, bật/tắt service trên giao diện | Có | Không |

## 1. Chạy bản Python

```bash
cd workspacehub-demo
python3 demo-server/server.py
```

Đợi dòng `WorkSpaceHub đã sẵn sàng`, rồi mở **http://localhost:8080**. Service Registry ở http://localhost:8761. Nhấn `Ctrl+C` để dừng.

Nếu báo cổng đang bận: `PORT=9080 python3 demo-server/server.py`, rồi mở http://localhost:9080.

## 2. Chạy bản Spring Boot

Tắt bản Python trước vì hai bản dùng chung cổng 8080 và 8761.

```bash
cd workspacehub-demo/spring-boot-microservices
docker compose up -d --build     # lần đầu tải thư viện nên khá lâu, hãy chạy trước buổi bảo vệ
docker compose ps
```

| Địa chỉ | Nội dung |
|---|---|
| http://localhost:8088 hoặc https://localhost:8443 | Giao diện, qua Nginx (chứng chỉ tự ký nên trình duyệt sẽ cảnh báo) |
| http://localhost:8761 | Eureka |
| http://localhost:8080/swagger-ui.html | Tài liệu API (OpenAPI) |
| http://localhost:15672 | RabbitMQ, tài khoản `wsh` / `wsh_secret_password` |
| http://localhost:8025 | Hộp thư giả, xem email kèm mã QR |

Tắt thử một service: `docker compose stop notification-service`, bật lại bằng `start`.
Xem Zipkin (:9411) và Prometheus (:9090): `TRACING_ENABLED=true docker compose --profile observability up -d`.
Dừng: `docker compose down`. Thêm `-v` nếu muốn xóa cả dữ liệu.

## 3. Tài khoản demo

Mật khẩu chung: `Demo@123`. Mỗi tab trình duyệt giữ một phiên đăng nhập riêng, nên có thể mở sẵn mỗi tab một tài khoản.

| Email | Vai trò | Hạng | Chi nhánh quản lý |
|---|---|---|---|
| member@wsh.vn | MEMBER | STANDARD | |
| gold@wsh.vn | MEMBER | GOLD | |
| manager@wsh.vn | SPACE_MANAGER | | Hà Nội |
| manager.hcm@wsh.vn | SPACE_MANAGER | | TP. Hồ Chí Minh |
| admin@wsh.vn | ADMIN | | Toàn hệ thống |

Trang *Quản trị* (tài khoản manager và admin) có menu bên trái: Tổng quan, Vận hành (Lịch phòng, Đơn đặt chỗ, Giao dịch), Cơ sở (Không gian, Dịch vụ, Bảo trì, Chi nhánh); admin có thêm Hội viên (Danh sách, Hạng và ưu đãi) và Phân quyền (Tài khoản, Vai trò). Menu chỉ hiện mục mà vai trò có quyền. Khi chưa có đơn, bấm *Nạp đơn mẫu* ở Tổng quan để có 26 đơn mẫu (mã `MAU-xx`). *Làm mới dữ liệu* xóa các đơn này.

Trang *Tổng quan* lọc được theo chi nhánh và thời gian (hôm nay, 7 hoặc 30 ngày qua, tháng này, 7 ngày tới, tự chọn). Doanh thu tính theo ngày thanh toán, số đơn theo ngày tạo, công suất theo ngày sử dụng.

Ở trang *Dịch vụ*, giá 0đ là tiện ích có sẵn của phòng, có giá thì khách chọn thêm khi đặt chỗ (tính theo đơn hoặc theo giờ). Hạng thành viên và mã khuyến mãi chỉ giảm tiền phòng.

Phân quyền gồm hai lớp. *Quyền* trả lời "được làm gì", *phạm vi dữ liệu* trả lời "trên dữ liệu nào". Mỗi vai trò có phạm vi toàn hệ thống hoặc theo chi nhánh; với vai trò theo chi nhánh, admin chọn một hoặc nhiều chi nhánh cho từng tài khoản ở trang *Tài khoản*. JWT mang danh sách chi nhánh, từng service tự lọc phòng, đơn, giao dịch, thông báo, phiếu bảo trì và báo cáo; sửa dữ liệu ngoài phạm vi trả về 403. Dữ liệu dùng chung (danh mục dịch vụ, danh sách chi nhánh, hội viên, tài khoản, vai trò) chỉ người có phạm vi toàn hệ thống sửa được. Admin cũng thêm, sửa, đặt lại mật khẩu và khóa tài khoản ở trang này; thay đổi có hiệu lực ngay. Phạm vi chi nhánh chỉ có ở bản Python.

Ở trang *Bảo trì*, quản lý lập phiếu gồm phòng, thời gian và lý do. Màn hình liệt kê trước các đơn trùng giờ. Khi lập phiếu, Space Service phát `maintenance.scheduled`; Booking Service khóa khung giờ, hủy các đơn đó; Payment Service hoàn 100% đơn đã thanh toán; Notification Service báo khách kèm lý do. Hủy phiếu hoặc kết thúc sớm thì phòng nhận đơn lại ngay, nhưng đơn đã hủy không được khôi phục. Phòng đang có khách sử dụng thì không lập phiếu trùng giờ đó được. Phiếu bảo trì chỉ có ở bản Python; bản Spring Boot vẫn dùng trạng thái bật tắt.

## 4. Kịch bản demo 5 bước (bản Python)

Trước khi demo, tích **Chế độ trình bày** ở cuối trang. Khi tắt, giao diện chỉ còn phần dành cho khách; khi bật mới có trang *Hệ thống*, thanh tua giờ, tên Strategy và diễn biến Saga của từng đơn.

1. **Hạ tầng (Hưng).** Mở trang *Hệ thống*, chỉ 5 service đang chạy, mỗi service một cổng, riêng booking có 3 bản sao. Mở `localhost:8761` cho thấy mã tiến trình (pid) khác nhau.
2. **Tìm phòng và tính giá (Tú).** Ở trang *Đặt chỗ*, lọc phòng họp ở Hà Nội, chọn ngày thường rồi kéo 09:00-11:00 trên hàng Meeting Room A1: giá **360.000đ** (`PeakHourPricingStrategy`). Đăng xuất, đăng nhập `gold@wsh.vn` rồi chọn lại khung giờ: còn **255.000đ** (`GoldMemberPricingStrategy`). Có thể thử mã `WELCOME10`.
3. **50 request đồng thời (Cảnh).** Ở trang *Hệ thống*, bấm *Gửi 50 yêu cầu*: **1** thành công, **49** bị chặn, kèm số request do từng lớp chặn. Muốn bắn lại thì đổi khung giờ hoặc bấm *Làm mới dữ liệu*.
4. **State và Saga (Cảnh, Hưng).** *Thử check-in sớm* bị chặn. Bấm *Thanh toán*: đơn sang `CONFIRMED` kèm mã QR, mở *Diễn biến qua các service* để thấy từng sự kiện. *Tua tới giờ check-in* rồi *Check-in*.
5. **Hủy và hoàn tiền (Hưng).** Tạo và thanh toán một đơn khác, bấm *Tua tới trước 5 giờ*, rồi *Hủy đơn*: đơn sang `REFUNDED`, hoàn 50%. Với đơn chưa trả tiền, *Thử thanh toán lỗi* cho thấy Saga bù trừ.

**Chứng minh cô lập lỗi:** ở trang *Hệ thống*, bấm *Tắt thử* ở notification-service, đặt chỗ và thanh toán vẫn chạy, thông báo chờ trong hàng đợi. Bấm *Bật lại*, thông báo được gửi bù.

## 5. Kiểm thử

```bash
python3 demo-server/test_demo.py                       # 27 test đầu cuối, gồm TC-01 đến TC-06
k6 run k6-concurrency-test.js                          # 50 người dùng đồng thời, cần cài k6
cd spring-boot-microservices && mvn verify             # JUnit 5, Mockito, Testcontainers (cần JDK 17+, Maven, Docker)
```

Postman: import `WorkSpaceHub_Postman.json`, chạy *Đăng nhập* trước.

## 6. Nội dung báo cáo nằm ở đâu trong code

Đường dẫn Java tính từ `spring-boot-microservices/`, bỏ phần `src/main/java/vn/ptit/workspacehub/`.

| Nội dung | Spring Boot | Python (`demo-server/services/`) |
|---|---|---|
| Strategy (giá, hoàn tiền) | `booking-service/booking/pricing/` | `booking_domain.py` |
| State (7 trạng thái) | `booking-service/booking/domain/` | `booking_domain.py` |
| Factory Method | `payment-service/payment/gateway/` | `payment_service.py` |
| Builder | `space-service/space/search/SpaceSearchCriteria.java` | `space_service.py` |
| Observer | `notification-service/notification/NotificationService.java` | `notification_service.py` |
| Phân quyền theo vai trò (RBAC) | `@PreAuthorize` ở các Controller | Vai trò và quyền lưu trong `user_db`, sửa ở trang *Vai trò*; mỗi API khai báo quyền cần có, dữ liệu lọc theo chi nhánh trong JWT |
| API Gateway, JWT, rate limit | `api-gateway/` | `server.py` |
| Chống trùng lớp 1: Redis Lock | `booking-service/booking/service/SlotLock.java` | `booking_service.py`, hàm `create` |
| Chống trùng lớp 2: ràng buộc CSDL | `database/schema.sql`, `no_double_booking` | trigger `no_double_booking` |
| Chống trùng lớp 3: Optimistic Lock | `@Version` trong `Booking.java` | `booking_service.py`, hàm `save` |
| Saga | `BookingStore.onPaymentEvent`, `PaymentService.onBookingEvent` | các hàm `on_event` |
| Outbox, Idempotency | `common-lib/common/outbox/OutboxService.java` | `common.py` |
| Circuit Breaker, Retry, fallback | `SpaceCatalog.java`, `AvailabilityClient.java` | `common.py`, lớp `CircuitBreaker` |
| Hết hạn giữ chỗ, no-show | `BookingJobs.java` | `booking_service.py`, hàm `sweep` |
| Báo cáo lấp đầy (FR-14) | `ReportService.java` | `booking_service.py`, hàm `occupancy` |

## 7. Phần còn là mô phỏng

- Cổng VNPay, Stripe, MoMo là sandbox nội bộ: có ký và kiểm tra HMAC thật, nhưng không gọi ra ngoài và không trừ tiền.
- Thông báo đẩy (FCM) chỉ ghi log. Email bản Spring Boot gửi vào hộp thư giả Mailpit, bản Python chỉ lưu nội dung.
- Bản Python băm mật khẩu bằng PBKDF2 vì thư viện chuẩn không có BCrypt; bản Spring Boot dùng BCrypt.
- Giao diện là một trang HTML, chưa phải React/Next.js hay ứng dụng Flutter như trong sơ đồ kiến trúc.
