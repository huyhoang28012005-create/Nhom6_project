# 🏫 CAMS — Classroom Allocation Management System

> **Hệ thống Quản lý và Xếp phòng học Tự động theo Thời khóa biểu**  
> **Học phần:** Đảm bảo Chất lượng Phần mềm theo hướng Scrum  
> **Đơn vị thực hiện:** Nhóm 6  
> **Website:** `https://nhom6-project.vercel.app`<br>
> **Backend API:** `https://nhom6-project.onrender.com`<br>
> *Các địa chỉ trên theo thông tin nhóm đã cung cấp; cần cập nhật README nếu đổi dịch vụ hoặc domain.*

[![MIT License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Backend-Python%203.10+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Framework-FastAPI-teal.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/Frontend-React%2019%20%2F%20Vite-61dafb.svg)](https://react.dev/)

---

## 👥 THÀNH VIÊN NHÓM & PHÂN CÔNG VAI TRÒ

| STT | Họ và Tên | Vai trò Scrum | Chức danh kỹ thuật | Nhiệm vụ chính |
|:---:|---|---|---|---|
| 1 | **Trần Ngọc Duy** *(22110110)* | **Product Owner** | Project Lead | Quản lý Product Backlog, User Stories, Acceptance Criteria & nghiệm thu UAT. |
| 2 | **Phan Quang Hoàng** | **ScrumMaster** / Dev | Algorithm Lead | Điều phối Daily Scrum; lập trình Auto Allocation Engine (Greedy Best-fit) & bộ kiểm tra ràng buộc dùng chung. |
| 3 | **Phạm Minh Giang** | Development Team | Backend & Database | Thiết kế CSDL SQLAlchemy, API CRUD phòng/lớp/buổi học & xử lý Excel TKB. |
| 4 | **Phạm Minh Quang** | Development Team | Frontend & UI/UX | Thiết kế giao diện Figma Make, bảng lưới TKB trực quan, màn hình tra cứu responsive 375px. |
| 5 | **Đặng Huy Hoàng** | Development Team | **Full-stack / DevOps** | **Xác thực & RBAC 04 vai trò, tích hợp luồng End-to-End, API Tra cứu & Thống kê, Audit Log, Closure Policy & triển khai Web Online.** |
| 6 | **Nghiêm Vũ Hải** | Development Team | QA / Tester Lead | Chuẩn bị dữ liệu mẫu biên, thiết kế Test Cases, kiểm thử tích hợp/hồi quy & ghi nhật ký Scrum. |

---

## 🔑 TÀI KHOẢN DEMO 04 VAI TRÒ (RBAC)

Khi khởi chạy Backend lần đầu (`AUTO_SEED=true`), hệ thống tự động khởi tạo sẵn bộ dữ liệu mẫu gồm **11 phòng học**, **12 lớp học phần**, **14 buổi học** (trong đó có 8 buổi chờ xếp phòng để thử nghiệm ngay nút **⚡ Tự động xếp phòng**) và **04 tài khoản phân quyền**:

| Vai trò | Username local | Quyền hạn chính |
|---|---|---|---|
| **Admin** (`ADMIN`) | `admin` | Toàn quyền hệ thống, Quản lý Tài khoản & RBAC (`ADM-01`), Cấu hình Closure Dates (`ADM-04`), Xem Audit Logs (`ADM-05`). |
| **Cán bộ Đào tạo** (`OFFICER`) | `officer01` | Import/Export Excel TKB (`OFF-01`, `OFF-08`), Chạy **⚡ Tự động xếp phòng** (`OFF-02`), Điều chỉnh phòng trên Lưới TKB (`OFF-03..06`), Duyệt đơn đổi phòng (`OFF-07`), Xem Thống kê. |
| **Giảng viên** (`LECTURER`) | `gv_an` | Xem lịch giảng dạy cá nhân (`LEC-01`), Tra cứu phòng trống (`LEC-02`), Gửi đơn xin đổi phòng trực tuyến (`LEC-03`) & Theo dõi trạng thái duyệt (`LEC-04`). |
| **Sinh viên** (`STUDENT`) | `sv_minhanh` | Tra cứu TKB cá nhân theo MSSV `21021234` / `SV001` (`STU-01`), Tìm phòng trống tự học (`STU-02`), Nhận thông báo biến động phòng (`STU-03`), Báo cáo sự cố. |

Thông tin đăng nhập mẫu chỉ dùng để kiểm thử local; không công khai mật khẩu trong tài liệu hoặc dùng các tài khoản này trên production.

> 💡 **Tra cứu công khai không cần đăng nhập (`STU-01`):** Tại màn hình Đăng nhập, nhập trực tiếp MSSV `21021234` hoặc `SV001` vào ô tra cứu nhanh để xem ngay thời khóa biểu.
>
> ⚠️ **Chỉ dùng tài khoản mẫu ở môi trường local để kiểm thử.** Không dùng tài khoản mẫu trên môi trường public. Nếu chúng đã được tạo trên Render, tắt `AUTO_SEED` không tự đổi/xóa các tài khoản đó; cần đổi mật khẩu hoặc xóa chúng riêng.

---

## ✨ TÍNH NĂNG VÀ QUY TẮC NGHIỆP VỤ

* **Quản lý truy cập:** Đăng nhập theo vai trò Admin, Cán bộ Đào tạo, Giảng viên và Sinh viên; API kiểm tra quyền cho các thao tác quản trị. Phiên đăng nhập được xác minh lại với backend khi tải lại ứng dụng.
* **Quản lý thời khóa biểu:** CRUD phòng học, lớp học phần và buổi học; import thời khóa biểu bằng Excel, tải template, xem lịch dạng lưới và xuất Excel/CSV có lọc.
* **Xếp phòng tự động:** `POST /api/allocation/run` sử dụng Greedy Best-fit, có chế độ xem trước (`apply=false`) và áp dụng kết quả (`apply=true`); hỗ trợ chọn nhóm buổi cần xếp. Thuật toán ưu tiên buổi khó xếp và phòng nhỏ nhất phù hợp.
* **Quy tắc xếp/đổi phòng:** Kiểm tra sức chứa, loại phòng, thiết bị, trùng lịch phòng và trùng lịch giảng viên. Cùng bộ kiểm tra được dùng cho các luồng gán phòng liên quan; import Excel từ chối toàn bộ lô khi có lỗi.
* **Đặt phòng và tra cứu:** Đơn `PENDING`/`APPROVED` giữ phòng; kiểm tra giao nhau giữa lịch học và đơn đặt. Tra cứu phòng theo ngày xét cả lịch học lẫn đơn đang giữ chỗ.
* **Yêu cầu đổi phòng:** Giảng viên gửi yêu cầu; Cán bộ Đào tạo/Admin xem xét. Lịch sử yêu cầu và thông báo được giới hạn theo quyền/tài khoản.
* **Quản trị và hỗ trợ vận hành:** Quản lý tài khoản, ngày khóa, báo cáo sự cố, thống kê và nhật ký hoạt động. Nhật ký được cung cấp qua API chỉ đọc; đây là kiểm soát ở tầng ứng dụng, không phải cơ chế chống sửa dữ liệu trực tiếp trong CSDL.
* **Định danh tài khoản:** Email/MSSV được chuẩn hóa và kiểm tra duy nhất; đăng nhập từ chối thông tin định danh mơ hồ thay vì chọn một tài khoản tùy ý.

Chi tiết các ràng buộc và giới hạn của thuật toán được mô tả trong [đặc tả Allocation](docs/allocation-spec.md). Greedy Best-fit là thuật toán heuristic, cho kết quả tái lập nhưng **không đảm bảo tối ưu toàn cục**.

## 🧱 KIẾN TRÚC VÀ CẤU TRÚC

* `frontend/`: React, TypeScript và Vite; giao diện gọi API backend.
* `backend/`: FastAPI, SQLAlchemy và SQLite theo cấu hình mặc định; cung cấp API xác thực, nghiệp vụ, phân bổ phòng và xử lý Excel.
* `backend/allocation/`: bộ kiểm tra ràng buộc và thuật toán xếp phòng.
* `backend/tests/`: unit test cho ràng buộc/thuật toán và integration test cho API, quyền truy cập, đặt phòng, import/export và các tình huống đồng thời.
* `docs/allocation-spec.md`: đặc tả thuật toán và quy tắc xếp phòng.

## 🧪 KIỂM THỬ VÀ CI

GitHub Actions chạy pytest, kiểm tra kiểu TypeScript, build production và kiểm thử giao diện bằng Playwright trên Chromium. Các bài kiểm thử giao diện giả lập phản hồi API để kiểm tra mất kết nối, lỗi máy chủ, chuyển tài khoản và tải dữ liệu quản trị.

Kết quả trên là kiểm thử tự động trong môi trường local/CI, không thay thế kiểm thử UAT trên website đang triển khai. Khi nghiệm thu, nên lưu test case, kết quả thực tế, ảnh/log bằng chứng và lỗi phát hiện để truy vết theo yêu cầu.

---

## 🚀 CÀI ĐẶT VÀ CHẠY LOCAL (WINDOWS)

Cần Python 3.10+ và Node.js 22.12+ (hoặc Node.js 24). Mở hai cửa sổ PowerShell tại thư mục gốc dự án.

### 1. Backend

```powershell
Set-Location .\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn main:app --reload --port 8000
```

Tài liệu API: `http://localhost:8000/docs` · Health endpoint: `http://localhost:8000/health`

### 2. Frontend

Trong cửa sổ PowerShell thứ hai:

```powershell
Set-Location .\frontend
npm ci
Copy-Item .env.example .env
npm run dev
```

Mặc định giao diện chạy tại `http://localhost:8443`. Để `VITE_API_URL` trống khi dùng Vite proxy tới backend local; nếu backend ở máy/dịch vụ khác, đặt biến này thành URL API tương ứng.

### 3. Chạy kiểm thử

Từ thư mục gốc dự án, trong PowerShell đã cài dependencies:

```powershell
Set-Location .\backend
$env:DATABASE_URL = "sqlite://"
python -m pytest -v
Set-Location ..\frontend
npm run typecheck
npm run build
npx playwright install chromium
npm test
```

## 🔐 BIẾN MÔI TRƯỜNG

Các giá trị mẫu nằm trong `.env.example`, không dùng nguyên mẫu cho production:

| Biến | Mục đích |
|---|---|
| `ENVIRONMENT` | Môi trường chạy (`development`, `test`, `production`). |
| `AUTO_SEED` | Tạo dữ liệu/tài khoản mẫu khi khởi động; chỉ bật khi cần dữ liệu demo. |
| `SECRET_KEY` | Khóa ký phiên đăng nhập; đặt giá trị ngẫu nhiên, riêng biệt và giữ ngoài mã nguồn. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Thời hạn phiên đăng nhập. |
| `DATABASE_URL` | Chuỗi kết nối CSDL; mặc định local dùng `sqlite:///./cams.db`. |
| `CORS_ORIGINS` | Danh sách origin frontend được phép gọi backend, phân cách bằng dấu phẩy. |
| `VITE_API_URL` | URL backend được frontend sử dụng khi build. |

Không commit `.env` hoặc bí mật lên repository. SQLite mặc định phù hợp chạy local; trước khi dùng dữ liệu cần giữ lâu dài trên cloud, hãy xác nhận đã cấu hình CSDL/ổ lưu trữ bền vững phù hợp với dịch vụ hosting.

## ☁️ TRIỂN KHAI (VERCEL + RENDER)

Nhóm hiện cung cấp frontend `https://nhom6-project.vercel.app` và backend `https://nhom6-project.onrender.com`. Trạng thái hoạt động có thể thay đổi theo lần deploy; cần kiểm tra lại sau mỗi lần cập nhật.

* **Render:** cấu hình backend từ [render.yaml](render.yaml), hoặc đặt Root Directory là `backend`, cài `requirements.txt` và chạy `uvicorn main:app --host 0.0.0.0 --port $PORT`. Health check là `/health`.
* **Vercel:** đặt Root Directory là `frontend`, dùng cấu hình [vercel.json](frontend/vercel.json) và đặt `VITE_API_URL` thành URL Render; sau đó build/deploy lại frontend.
* **Lưu trữ:** Blueprint dùng gói Starter và ổ đĩa 1 GB có tính phí, lưu SQLite tại `/var/data/cams.db`. Sao lưu và chuyển dữ liệu cũ vào ổ đĩa trước khi đổi đường dẫn trên dịch vụ đang sử dụng. Không chạy nhiều bản sao cùng ghi vào SQLite.
* **Khởi tạo:** production không nạp dữ liệu mẫu. Sau khi dịch vụ tạo bảng lần đầu, nếu cơ sở dữ liệu trống, mở Render Shell tại thư mục backend và chạy `python bootstrap_admin.py`. Nhập mật khẩu hai lần, sau đó đăng nhập bằng `admin`. Lệnh không sửa tài khoản đã có.
* **Trước khi public:** kiểm tra domain thực tế trong `CORS_ORIGINS`, dùng khóa bí mật riêng và vô hiệu hóa tài khoản mẫu cũ. Bản build frontend dùng cùng origin nếu không có `VITE_API_URL`; khi tách Vercel và Render phải đặt biến này.

---

## 📄 GIẤY PHÉP (LICENSE)
Dự án được phân phối dưới giấy phép [MIT License](LICENSE). Bản quyền © 2026 Nhóm 6.
