# Đặc tả Auto Allocation Engine (Greedy Best-fit)

Phụ trách: Phan Quang Hoàng · Mã nguồn: `backend/allocation/`

## 1. Đối tượng
- **Buổi học cần xếp** = một dòng `timetable_sessions` chưa có `room_id`, kèm thông tin lớp (`course_classes`).
- **Booking cố định** = các buổi ngoài nhóm đang xếp và các đơn đặt phòng `PENDING`/`APPROVED` còn hiệu lực. Buổi đã có phòng giữ phòng và lịch giảng viên; đơn đặt phòng giữ phòng theo ngày, thứ và khung giờ.

## 2. Ràng buộc cứng (hàm duy nhất `validate_assignment`)
| Mã | Quy tắc |
|---|---|
| `INVALID_DATA` | sĩ số > 0; thứ 1–7; giờ kết thúc > giờ bắt đầu |
| `ROOM_CAPACITY` | sức chứa phòng ≥ sĩ số |
| `ROOM_TYPE` | `room_type` phòng = `required_room_type` của lớp |
| `ROOM_EQUIPMENT` | thiết bị yêu cầu ⊆ thiết bị phòng (không phân biệt hoa/thường, tách bằng dấu phẩy) |
| `ROOM_TIME_CONFLICT` | cùng phòng, cùng thứ, khoảng [bắt đầu, kết thúc) giao nhau → trùng. Sát nhau (9:00–9:00) không trùng |
| `LECTURER_TIME_CONFLICT` | cùng giảng viên, cùng thứ, giờ giao nhau. Bỏ qua nếu chưa có dữ liệu giảng viên |

Đổi phòng thủ công gọi cùng hàm với `ignore_session_id` = buổi đang sửa.

Sức chứa là giới hạn cứng trên mọi luồng; không hỗ trợ ghi đè quá tải. Không thể giảm sức chứa phòng thấp hơn sĩ số lớp đang được xếp hoặc số người của đơn đặt còn hiệu lực; cũng không thể đổi loại phòng/bỏ thiết bị khiến lớp đã xếp không còn phù hợp. Đơn đặt `PENDING` giữ slot cho đến khi được xử lý; nếu được duyệt, slot tiếp tục bị giữ đến hết khung giờ, còn từ chối/hủy sẽ giải phóng chỗ.

Tạo/sửa buổi học, sửa lớp đã có lịch và import thời khóa biểu đều kiểm tra lại các ràng buộc bằng cùng logic phân phòng. Import kiểm tra cả xung đột giữa các dòng trong cùng file và rollback toàn bộ nếu có lỗi.

Các luồng đặt phòng và gán lịch khóa bản ghi phòng trong giao dịch trước khi kiểm tra slot. SQLite dùng giao dịch ghi sớm; các cơ sở dữ liệu hỗ trợ row lock dùng `FOR UPDATE`. Kiểm thử tích hợp xác nhận hai yêu cầu đồng thời cùng slot chỉ có một yêu cầu thành công.

## 3. Thuật toán
1. Tách các buổi dữ liệu không hợp lệ vào `invalid` (không làm hỏng cả lượt).
2. Sắp xếp theo độ khó giảm dần: số thiết bị yêu cầu ↓, sĩ số ↓, rồi thứ/giờ/mã lớp/id để kết quả tái lập.
3. Với mỗi buổi, duyệt phòng từ nhỏ đến lớn (sức chứa, mã phòng); phòng đầu tiên qua `validate_assignment` là best-fit.
4. Chọn xong thì thêm vào danh sách booking để các buổi sau tránh trùng.
5. Không có phòng → `unassigned` kèm lý do.

Độ phức tạp ≈ O(n log n + n·m·b).
Giới hạn: tham lam nên không đảm bảo tối ưu toàn cục; có thể bỏ sót lời giải tồn tại khi các lớp cạnh tranh phòng phức tạp.

## 4. Lý do không xếp được
`NO_ROOMS`, `ROOM_TYPE` (không có phòng loại đó), `ROOM_CAPACITY` (nêu sức chứa lớn nhất), `ROOM_EQUIPMENT`,
`ROOM_TIME_CONFLICT` (nêu số phòng phù hợp đều bận), `LECTURER_TIME_CONFLICT`.

## 5. API
- `POST /api/allocation/run` body `{ "session_ids": [..] | null, "apply": false }`
  → `{ applied, summary, assigned[], unassigned[], invalid[] }`. `apply=false` chỉ xem trước.
- `POST /api/allocation/validate` body `{ "session_id", "room_id" }` → `{ valid, violations[] }`.

## 6. Kiểm thử và giới hạn
- Unit tests kiểm tra sức chứa đúng biên, thiếu một chỗ, loại phòng, thiết bị và giao nhau của khoảng giờ.
- API integration tests kiểm tra đặt phòng đồng thời, đơn `PENDING` giữ slot, giới hạn đầu vào và xung đột giữa booking với lịch học.
- Greedy Best-fit là heuristic: phù hợp quy mô hiện tại nhưng không đảm bảo nghiệm tối ưu toàn cục; chỉ cân nhắc thuật toán tối ưu khác nếu dữ liệu kiểm thử cho thấy cần thiết.
