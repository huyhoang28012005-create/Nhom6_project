"""Create the first administrator from the service shell, never via HTTP."""

import os
from getpass import getpass

from auth import ROLE_ADMIN, User, hash_password
from database import SessionLocal


def main():
    if os.getenv("ENVIRONMENT", "").strip().lower() != "production":
        raise SystemExit("Chỉ dùng lệnh này trên hệ thống production đã khởi động.")
    with SessionLocal() as db:
        if db.query(User).first():
            raise SystemExit("Đã có tài khoản. Không thay đổi dữ liệu.")
        password = getpass("Mật khẩu admin (ít nhất 12 ký tự): ")
        if len(password.strip()) < 12 or password != getpass("Nhập lại mật khẩu: "):
            raise SystemExit("Mật khẩu quá ngắn hoặc không khớp.")
        db.add(User(username="admin", full_name="Quản trị viên", role=ROLE_ADMIN,
                    hashed_password=hash_password(password), is_active=True))
        db.commit()
        print("Đã tạo tài khoản admin.")


if __name__ == "__main__":
    main()
