from __future__ import annotations

import csv
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from io import BytesIO, StringIO
from threading import Barrier

os.environ["AUTO_SEED"] = "false"

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth import create_access_token
from database import Base, get_db
from main import app
from models import CourseClass, RoomChangeRequest
from ops_router import seed_demo_dataset


@pytest.fixture()
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    with TestingSessionLocal() as db:
        seed_demo_dataset(db, reset=False)
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)


def auth_header(client: TestClient, username: str, password: str = "123") -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_auth_and_rbac_4_roles(client: TestClient):
    # Chưa đăng nhập -> 401
    r = client.post(
        "/api/rooms",
        json={"room_code": "X-101", "building": "Tòa X", "capacity": 40, "room_type": "classroom"},
    )
    assert r.status_code == 401

    # Sinh viên -> không được tạo phòng (403)
    sv_h = auth_header(client, "sv_minhanh")
    r_sv = client.post(
        "/api/rooms",
        json={"room_code": "X-101", "building": "Tòa X", "capacity": 40, "room_type": "classroom"},
        headers=sv_h,
    )
    assert r_sv.status_code == 403

    # Giảng viên -> không được chạy auto allocation (403)
    gv_h = auth_header(client, "gv_an")
    assert client.post("/api/allocation/run", json={"apply": False}, headers=gv_h).status_code == 403

    # Cán bộ Đào tạo -> có quyền tương đương Admin (tạo phòng, quản lý tài khoản)
    off_h = auth_header(client, "officer01")
    r_off = client.post(
        "/api/rooms",
        json={"room_code": "X-101", "building": "Tòa X", "capacity": 40, "room_type": "classroom"},
        headers=off_h,
    )
    assert r_off.status_code == 201
    assert client.get("/api/auth/users", headers=off_h).status_code == 200
    assert client.get("/api/auth/users", headers=sv_h).status_code == 403

    # Admin -> toàn quyền ADM-01 (xem, tạo, khóa/mở khóa, cấp lại mật khẩu)
    adm_h = auth_header(client, "admin")
    users_res = client.get("/api/auth/users", headers=adm_h)
    assert users_res.status_code == 200
    assert len(users_res.json()) >= 4

    new_u = client.post(
        "/api/auth/users",
        json={"username": "gv_moi", "password": "456", "full_name": "TS. Trần Bình", "role": "LECTURER"},
        headers=adm_h,
    )
    assert new_u.status_code == 201
    uid = new_u.json()["id"]

    # Khóa tài khoản -> đăng nhập bị 403
    client.patch(f"/api/auth/users/{uid}/toggle-active", headers=adm_h)
    assert client.post("/api/auth/login", json={"username": "gv_moi", "password": "456"}).status_code == 403


def test_self_profile_update_and_password_change(client: TestClient):
    gv_h = auth_header(client, "gv_an")

    # Cập nhật thông tin cá nhân không đổi vai trò
    upd = client.put(
        "/api/auth/me",
        json={"full_name": "TS. Nguyễn Văn An (Updated)", "email": "an.updated@vju.edu.vn", "department": "Khoa KHMT"},
        headers=gv_h,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["full_name"] == "TS. Nguyễn Văn An (Updated)"
    assert upd.json()["email"] == "an.updated@vju.edu.vn"
    assert upd.json()["role"] == "LECTURER"

    # Đổi mật khẩu sai mật khẩu cũ -> 400
    bad_pw = client.post(
        "/api/auth/change-password",
        json={"current_password": "wrong", "new_password": "newpassword123"},
        headers=gv_h,
    )
    assert bad_pw.status_code == 400

    # Đổi mật khẩu đúng -> 200 và đăng nhập được bằng mật khẩu mới
    ok_pw = client.post(
        "/api/auth/change-password",
        json={"current_password": "123", "new_password": "newpassword123"},
        headers=gv_h,
    )
    assert ok_pw.status_code == 200
    assert client.post("/api/auth/login", json={"username": "gv_an", "password": "newpassword123"}).status_code == 200


def test_demo_auth_seed_is_disabled_outside_development(client: TestClient, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    response = client.post("/api/auth/seed")
    assert response.status_code == 404
    assert "accounts" not in response.json()

    monkeypatch.setenv("ENVIRONMENT", "development")
    response = client.post("/api/auth/seed")
    assert response.status_code == 200
    assert len(response.json()["accounts"]) == 4


def test_demo_data_seed_requires_admin_or_officer(client: TestClient, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "test")
    assert client.post("/api/demo/seed").status_code == 401
    student_headers = auth_header(client, "sv_minhanh")
    assert client.post("/api/demo/seed", headers=student_headers).status_code == 403

    admin_headers = auth_header(client, "admin")
    response = client.post("/api/demo/seed", headers=admin_headers)
    assert response.status_code == 200


def test_admin_can_reset_schedules_and_other_resources_are_preserved(client: TestClient):
    rooms_before = client.get("/api/rooms").json()
    stats_before = client.get("/api/stats/overview", headers=auth_header(client, "admin")).json()
    assert len(rooms_before) > 0

    student_headers = auth_header(client, "sv_minhanh")
    assert client.post("/api/admin/reset-data", headers=student_headers).status_code == 403

    officer_headers = auth_header(client, "officer01")
    response = client.post("/api/admin/reset-data", headers=officer_headers)
    assert response.status_code == 200, response.text
    admin_headers = auth_header(client, "admin")
    deleted = response.json()["deleted"]
    assert deleted["course_classes"] > 0
    assert deleted["timetable_sessions"] > 0
    assert deleted["room_change_requests"] > 0

    stats_response = client.get("/api/stats/overview", headers=admin_headers)
    assert stats_response.status_code == 200
    stats = stats_response.json()
    assert stats["total_rooms"] == len(rooms_before)
    assert stats["total_classes"] == 0
    assert stats["total_sessions"] == 0
    assert stats["pending_change_requests"] == 0
    assert stats["pending_bookings"] == stats_before["pending_bookings"]
    assert stats["open_issues"] == stats_before["open_issues"]
    assert len(client.get("/api/rooms").json()) == len(rooms_before)
    assert client.get("/api/lookup/timetable").json()["sessions"] == []

    users_response = client.get("/api/auth/users", headers=admin_headers)
    assert users_response.status_code == 200
    assert {user["username"] for user in users_response.json()} >= {"admin", "officer01"}
    assert client.post("/api/auth/login", json={"username": "admin", "password": "123"}).status_code == 200


def test_room_catalog_import_uses_capacity_and_skips_existing_codes(client: TestClient):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Du lieu"
    worksheet.append([
        "index", "MÃ PHÒNG", "CƠ SỞ", "TÒA NHÀ",
        "TẦNG", "SỐ PHÒNG", "CHỨC NĂNG PHÒNG", "SỨC CHỨA"
    ])
    worksheet.append([
        "index", "ma_phong", "co_so", "toa_nha",
        "tang", "so_phong", "chuc_nang_phong", "suc_chua"
    ])
    worksheet.append([
        1, "HOLA-GĐ1-1101", "HÒA LẠC-QGHN04",
        "GIẢNG ĐƯỜNG 1 (GĐ1)", 1, 1101, "PHÒNG HỌC THƯỜNG", 55
    ])
    worksheet.append([
        2, "MYDI-LHP-502", "MỸ ĐÌNH-LHP",
        "KHỐI TOÀ C", 5, 502, "PHÒNG MÁY TÍNH", 60
    ])

    file_buffer = BytesIO()
    workbook.save(file_buffer)
    workbook.close()

    upload = {
        "file": (
            "rooms.xlsx",
            file_buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    }

    student_headers = auth_header(client, "sv_minhanh")
    assert client.post(
        "/api/rooms/import",
        headers=student_headers,
        files=upload,
    ).status_code == 403

    officer_headers = auth_header(client, "officer01")
    response = client.post(
        "/api/rooms/import",
        headers=officer_headers,
        files=upload,
    )
    assert response.status_code == 201, response.text
    assert response.json()["imported_count"] == 2
    assert response.json()["skipped_count"] == 0

    admin_headers = auth_header(client, "admin")
    repeated = client.post(
        "/api/rooms/import",
        headers=admin_headers,
        files=upload,
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["imported_count"] == 0
    assert repeated.json()["skipped_count"] == 2

    imported_rooms = {
        room["room_code"]: room
        for room in client.get("/api/rooms").json()
        if room["room_code"] in {"HOLA-GĐ1-1101", "MYDI-LHP-502"}
    }

    assert imported_rooms["HOLA-GĐ1-1101"]["capacity"] == 55
    assert imported_rooms["HOLA-GĐ1-1101"]["floor"] == 1
    assert imported_rooms["HOLA-GĐ1-1101"]["room_type"] == "classroom"
    assert imported_rooms["HOLA-GĐ1-1101"]["building"] == (
        "HÒA LẠC-QGHN04 · GIẢNG ĐƯỜNG 1 (GĐ1)"
    )
    assert imported_rooms["MYDI-LHP-502"]["capacity"] == 60
    assert imported_rooms["MYDI-LHP-502"]["room_type"] == "lab"


def test_room_catalog_import_reads_capacity_and_optional_equipment(client: TestClient):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Du lieu"
    worksheet.append([
        "index", "MÃ PHÒNG", "CƠ SỞ", "TÒA NHÀ",
        "TẦNG", "SỐ PHÒNG", "CHỨC NĂNG PHÒNG",
        "SỨC CHỨA", "THIẾT BỊ"
    ])
    worksheet.append([
        "index", "ma_phong", "co_so", "toa_nha",
        "tang", "so_phong", "chuc_nang_phong",
        "suc_chua", "thiet_bi"
    ])
    worksheet.append([
        1, "OPT-CAP-101", "HÒA LẠC", "TÒA A",
        1, 101, "PHÒNG HỌC THƯỜNG", 75, "Máy chiếu, Điều hòa"
    ])
    worksheet.append([
        2, "OPT-DEF-102", "HÒA LẠC", "TÒA A",
        1, 102, "PHÒNG MÁY TÍNH", 50, None
    ])

    file_buffer = BytesIO()
    workbook.save(file_buffer)
    workbook.close()

    response = client.post(
        "/api/rooms/import",
        headers=auth_header(client, "officer01"),
        files={
            "file": (
                "rooms_ext.xlsx",
                file_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["imported_count"] == 2

    rooms = {r["room_code"]: r for r in client.get("/api/rooms").json()}
    assert rooms["OPT-CAP-101"]["capacity"] == 75
    assert rooms["OPT-CAP-101"]["equipment"] == "Máy chiếu, Điều hòa"
    assert rooms["OPT-DEF-102"]["capacity"] == 50
    assert rooms["OPT-DEF-102"]["equipment"] is None

def test_room_catalog_import_rejects_missing_capacity(client: TestClient):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Du lieu"
    worksheet.append([
        "index", "MÃ PHÒNG", "CƠ SỞ", "TÒA NHÀ",
        "TẦNG", "SỐ PHÒNG", "CHỨC NĂNG PHÒNG"
    ])
    worksheet.append([
        "index", "ma_phong", "co_so", "toa_nha",
        "tang", "so_phong", "chuc_nang_phong"
    ])
    worksheet.append([
        1, "NO-CAP-101", "HÒA LẠC", "TÒA A",
        1, 101, "PHÒNG HỌC THƯỜNG"
    ])

    file_buffer = BytesIO()
    workbook.save(file_buffer)
    workbook.close()

    response = client.post(
        "/api/rooms/import",
        headers=auth_header(client, "officer01"),
        files={
            "file": (
                "rooms_no_capacity.xlsx",
                file_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 422, response.text
    assert "sức chứa" in response.json()["detail"]["errors"][0]["message"].lower()

    rooms = {r["room_code"] for r in client.get("/api/rooms").json()}
    assert "NO-CAP-101" not in rooms


def test_room_import_preserves_source_room_code_and_room_number(client: TestClient):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Du lieu"

    worksheet.append([
        "MÃ PHÒNG", "CƠ SỞ", "TÒA NHÀ",
        "TẦNG", "SỐ PHÒNG", "CHỨC NĂNG PHÒNG", "SỨC CHỨA"
    ])
    worksheet.append([
        "ma_phong", "co_so", "toa_nha",
        "tang", "so_phong", "chuc_nang_phong", "suc_chua"
    ])

    worksheet.append([
        "MYDI-LHP-703",
        "MỸ ĐÌNH-LHP",
        "KHỐI TOÀ C, TÒA NHÀ VAS, LƯU HỮU PHƯỚC",
        7, 704, "PHÒNG HỌC THƯỜNG", 50
    ])
    worksheet.append([
        "MYDI-LHP-704",
        "MỸ ĐÌNH-LHP",
        "KHỐI TOÀ C, TÒA NHÀ VAS, LƯU HỮU PHƯỚC",
        7, 705, "PHÒNG MÁY TÍNH", 60
    ])

    file_buffer = BytesIO()
    workbook.save(file_buffer)
    workbook.close()

    response = client.post(
        "/api/rooms/import",
        headers=auth_header(client, "officer01"),
        files={
            "file": (
                "rooms_mapping_test.xlsx",
                file_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 201, response.text

    rooms = {
        room["room_code"]: room
        for room in client.get("/api/rooms").json()
    }

    assert rooms["MYDI-LHP-703"]["room_number"] == 704
    assert rooms["MYDI-LHP-704"]["room_number"] == 705

    assert rooms["MYDI-LHP-703"]["room_code"] == "MYDI-LHP-703"
    assert rooms["MYDI-LHP-704"]["room_code"] == "MYDI-LHP-704"
def test_room_bulk_delete_skips_scheduled_rooms(client: TestClient):
    sv_h = auth_header(client, "sv_minhanh")
    off_h = auth_header(client, "officer01")

    r1 = client.post(
        "/api/rooms",
        headers=off_h,
        json={"room_code": "BULK-1", "building": "Tòa Z", "capacity": 30, "room_type": "classroom"},
    ).json()
    r2 = client.post(
        "/api/rooms",
        headers=off_h,
        json={"room_code": "BULK-2", "building": "Tòa Z", "capacity": 35, "room_type": "classroom"},
    ).json()
    busy = next(r for r in client.get("/api/rooms").json() if r["room_code"] == "B1-204")

    assert client.post("/api/rooms/bulk-delete", headers=sv_h, json={"room_ids": [r1["id"]]}).status_code == 403

    res = client.post(
        "/api/rooms/bulk-delete",
        headers=off_h,
        json={"room_ids": [r1["id"], r2["id"], busy["id"]]},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["deleted_count"] == 2
    assert set(data["deleted_codes"]) == {"BULK-1", "BULK-2"}
    assert data["blocked_codes"] == ["B1-204"]

    remaining = {r["room_code"] for r in client.get("/api/rooms").json()}
    assert "B1-204" in remaining
    assert "BULK-1" not in remaining
    assert "BULK-2" not in remaining


def test_teacher_template_download_and_import(client: TestClient):
    template = client.get("/api/timetable/template")
    assert template.status_code == 200
    assert "CAMS_teacher_timetable_template.xlsx" in template.headers["content-disposition"]

    workbook = load_workbook(BytesIO(template.content))
    worksheet = workbook["File mẫu"]
    values = [
        "INT101", "Nhập môn CNTT", 3, "INT101-01", "K66", "CNTT", 45,
        2, 1, 3, "TS.", "Nguyễn Văn An", "Khoa CNTT", "an@example.edu.vn",
        "0900000000", "Mỹ Đình", "Trực tiếp", "Tiếng Việt", "Không",
        "PGS. B", "Khoa CNTT", "Kiểm thử API","Máy chiếu, micro",
    ]
    for column, value in enumerate(values, start=1):
        worksheet.cell(4, column).value = value
    file_buffer = BytesIO()
    workbook.save(file_buffer)
    workbook.close()

    response = client.post(
        "/api/timetable/import",
        headers=auth_header(client, "officer01"),
        files={
            "file": (
                "teacher.xlsx",
                file_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["imported_count"] == 1
    assert response.json()["warnings"] == []
        # Kiểm tra yêu cầu thiết bị đã được lưu vào database.
    classes_response = client.get("/api/classes")
    assert classes_response.status_code == 200

    imported_class = next(
        (
            item for item in classes_response.json()
            if item["class_code"] == "INT101-01"
        ),
        None,
    )

    assert imported_class is not None
    assert imported_class["required_equipment"] == "Máy chiếu, micro"
        # Nhập lại cùng lớp học phần với yêu cầu thiết bị mới.
    updated_values = list(values)

    # Đổi lịch để không trùng với buổi học vừa nhập.
    updated_values[7] = 3   # Thứ 3
    updated_values[8] = 4   # Tiết bắt đầu
    updated_values[9] = 6   # Tiết kết thúc

    # Dùng giảng viên riêng để tránh xung đột lịch có sẵn.
    updated_values[11] = "Giảng viên QA Thiết bị W23"

    # Thay đổi yêu cầu thiết bị.
    updated_values[22] = "Máy chiếu, loa"

    updated_workbook = load_workbook(BytesIO(template.content))
    updated_worksheet = updated_workbook.worksheets[0]

    for column, value in enumerate(updated_values, start=1):
        updated_worksheet.cell(4, column).value = value

    updated_buffer = BytesIO()
    updated_workbook.save(updated_buffer)
    updated_workbook.close()

    update_response = client.post(
        "/api/timetable/import",
        headers=auth_header(client, "officer01"),
        files={
            "file": (
                "teacher_updated.xlsx",
                updated_buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert update_response.status_code == 201, update_response.text
    assert update_response.json()["imported_count"] == 1

    # Xác nhận yêu cầu thiết bị của lớp cũ đã được cập nhật.
    updated_classes = client.get("/api/classes")
    assert updated_classes.status_code == 200

    updated_class = next(
        item for item in updated_classes.json()
        if item["class_code"] == "INT101-01"
    )

    assert updated_class["required_equipment"] == "Máy chiếu, loa"


def test_production_disables_demo_reset(client: TestClient, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    headers = auth_header(client, "admin")
    assert client.post("/api/demo/seed?reset=true", headers=headers).status_code == 404


def test_student_code_is_literal(client: TestClient):
    for code in ("%", "SV00_", "UNKNOWN"):
        result = client.get("/api/lookup/timetable", params={"student_code": code})
        assert result.status_code == 200
        assert result.json() == {"student": None, "sessions": [], "total": 0}


def test_email_and_student_code_are_case_insensitive_unique(client: TestClient):
    registration = {
        "username": "qa_identity",
        "password": "qa-password",
        "full_name": "Tài khoản kiểm thử",
        "email": "QA.Unique@Example.edu",
        "student_code": "QA-0001",
    }
    created = client.post("/api/auth/register", json=registration)
    assert created.status_code == 201, created.text
    assert created.json()["email"] == "qa.unique@example.edu"
    assert created.json()["student_code"] == "qa-0001"

    email_login = client.post("/api/auth/login", json={
        "username": "QA.UNIQUE@EXAMPLE.EDU",
        "password": "qa-password",
    })
    assert email_login.status_code == 200

    duplicate_email = client.post("/api/auth/register", json={
        **registration,
        "username": "qa_identity_2",
        "email": "qa.unique@example.edu",
        "student_code": "QA-0002",
    })
    assert duplicate_email.status_code == 409
    assert "Email" in duplicate_email.json()["detail"]

    duplicate_student_code = client.post("/api/auth/register", json={
        **registration,
        "username": "qa_identity_3",
        "email": "qa.other@example.edu",
        "student_code": "qa-0001",
    })
    assert duplicate_student_code.status_code == 409
    assert "MSSV" in duplicate_student_code.json()["detail"]

    cross_field_collision = client.post("/api/auth/register", json={
        **registration,
        "username": "qa_identity_4",
        "email": "21021234",
        "student_code": "QA-0004",
    })
    assert cross_field_collision.status_code == 409

    admin_headers = auth_header(client, "admin")
    admin_created = client.post("/api/auth/users", headers=admin_headers, json={
        "username": "qa_admin_identity",
        "password": "qa-password",
        "full_name": "Tài khoản do Admin tạo",
        "role": "STUDENT",
        "email": "qa.admin@example.edu",
        "student_code": "QA-ADMIN-1",
    })
    assert admin_created.status_code == 201, admin_created.text

    duplicate_update = client.put(
        f"/api/auth/users/{admin_created.json()['id']}",
        headers=admin_headers,
        json={"email": "QA.UNIQUE@example.edu"},
    )
    assert duplicate_update.status_code == 409
    unchanged = next(
        item for item in client.get("/api/auth/users", headers=admin_headers).json()
        if item["username"] == "qa_admin_identity"
    )
    assert unchanged["email"] == "qa.admin@example.edu"


def test_login_rejects_bad_credentials_and_expired_sessions(client: TestClient):
    bad_login = client.post(
        "/api/auth/login",
        json={"username": "sv_minhanh", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    expired = create_access_token({"sub": 1}, expires_in=-1)
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert response.status_code == 401
    assert "hết hạn" in response.json()["detail"]


def test_delete_room_with_schedule_returns_409_not_500(client: TestClient):
    off_h = auth_header(client, "officer01")
    rooms = client.get("/api/rooms").json()
    b1_204 = next(r for r in rooms if r["room_code"] == "B1-204")
    res = client.delete(f"/api/rooms/{b1_204['id']}", headers=off_h)
    assert res.status_code == 409


def test_end_to_end_import_allocate_export_and_stats(client: TestClient):
    off_h = auth_header(client, "officer01")

    # 1. Import thêm 2 lớp từ file Excel chuẩn
    wb = Workbook()
    ws = wb.active
    ws.append(["class_code", "course_name", "lecturer", "student_count", "weekday", "shift", "room_code", "required_room_type", "required_equipment"])
    ws.append(["NEW-101", "Kiến trúc máy tính", "TS. Lê Hải", 42, "Thứ 6", "Ca 3", "", "classroom", "Máy chiếu"])
    ws.append(["NEW-LAB", "Thực hành Kiến trúc MT", "TS. Lê Hải", 38, 6, 3, "", "lab", "Máy tính"])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    imp = client.post(
        "/api/timetable/import",
        files={"file": ("tkb_moi.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=off_h,
    )
    assert imp.status_code == 201, imp.text
    assert imp.json()["imported_count"] == 2

    # 2. Chạy Auto Allocation xem trước (apply=False) rồi áp dụng (apply=True)
    preview = client.post("/api/allocation/run", json={"apply": False}, headers=off_h)
    assert preview.status_code == 200
    assert preview.json()["applied"] is False
    assert preview.json()["summary"]["assigned"] >= 8

    apply_res = client.post("/api/allocation/run", json={"apply": True}, headers=off_h)
    assert apply_res.status_code == 200
    assert apply_res.json()["applied"] is True
    assert apply_res.json()["summary"]["unassigned"] == 0

    # 3. Xuất Excel & kiểm tra header Content-Disposition chuẩn
    exp = client.get("/api/timetable/export?fmt=xlsx", headers=off_h)
    assert exp.status_code == 200
    assert exp.headers["content-disposition"] == 'attachment; filename="CAMS_timetable_export.xlsx"'

    # 4. Thống kê Sprint 3 phản ánh 100% lớp đã gán phòng
    stats = client.get("/api/stats/overview", headers=off_h)
    assert stats.status_code == 200
    data = stats.json()
    assert data["assignment_rate"] == 100.0
    assert data["unassigned_sessions"] == 0


def test_class_update_cannot_invalidate_an_assigned_room(client: TestClient):
    officer = auth_header(client, "officer01")
    course = next(
        item for item in client.get("/api/classes").json()
        if item["class_code"] == "INT2211-02"
    )
    update = {
        key: course[key]
        for key in ("class_code", "course_name", "lecturer", "student_count", "required_room_type", "required_equipment")
    }
    update["student_count"] = 61

    response = client.put(f"/api/classes/{course['id']}", json=update, headers=officer)
    assert response.status_code == 409
    assert "sức chứa" in response.json()["detail"].lower()

    unchanged = client.get(f"/api/classes/{course['id']}").json()
    assert unchanged["student_count"] == course["student_count"]


def test_timetable_import_rejects_batch_lecturer_conflicts_atomically(client: TestClient):
    officer = auth_header(client, "officer01")
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([
        "class_code", "course_name", "lecturer", "student_count", "weekday",
        "shift", "room_code", "required_room_type", "required_equipment",
    ])
    sheet.append(["QA-LECT-1", "Kiểm thử lịch 1", "Giảng viên QA", 20, 5, 1, "", "classroom", ""])
    sheet.append(["QA-LECT-2", "Kiểm thử lịch 2", "Giảng viên QA", 20, 5, 1, "", "classroom", ""])
    buffer = BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/api/timetable/import",
        files={"file": ("lecturer-conflict.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=officer,
    )
    assert response.status_code == 422
    assert "Giảng viên QA" in response.text
    class_codes = {item["class_code"] for item in client.get("/api/classes").json()}
    assert "QA-LECT-1" not in class_codes
    assert "QA-LECT-2" not in class_codes


def test_timetable_import_rejects_active_room_booking(client: TestClient):
    student = auth_header(client, "sv_minhanh")
    officer = auth_header(client, "officer01")
    group_room = next(
        item for item in client.get("/api/rooms").json()
        if item["room_type"] == "group"
    )
    booking = client.post("/api/bookings", headers=student, json={
        "room_id": group_room["id"],
        "use_date": "2099-01-01",
        "shift_label": "Ca 1",
        "attendee_count": 5,
        "purpose": "Kiểm thử import không ghi đè lượt đặt phòng",
    })
    assert booking.status_code == 201, booking.text

    workbook = Workbook()
    sheet = workbook.active
    sheet.append([
        "class_code", "course_name", "lecturer", "student_count", "weekday",
        "shift", "room_code", "required_room_type", "required_equipment",
    ])
    sheet.append([
        "QA-BOOKING-IMPORT", "Kiểm thử đặt phòng", "Giảng viên đặt phòng",
        5, date(2099, 1, 1).isoweekday(), 1, group_room["room_code"], "group", "",
    ])
    buffer = BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/api/timetable/import",
        files={"file": ("booking-conflict.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=officer,
    )
    assert response.status_code == 422
    assert "đã được đặt" in response.text.lower()
    assert all(
        item["class_code"] != "QA-BOOKING-IMPORT"
        for item in client.get("/api/classes").json()
    )


def test_collision_br01_capacity_br02_and_change_request_audit_br04(client: TestClient):
    off_h = auth_header(client, "officer01")
    gv_h = auth_header(client, "gv_an")

    sessions = client.get("/api/timetable/sessions").json()
    rooms = {r["room_code"]: r for r in client.get("/api/rooms").json()}

    # Tạo 1 buổi khác cùng Thứ 2 (weekday=1), 07:00-09:30 cố tình gán trùng vào B1-204 -> chặn cứng 409 (BR-01)
    classes = client.get("/api/classes").json()
    eng = next(c for c in classes if c["class_code"] == "ENG1001-03")
    collision = client.post(
        "/api/timetable/sessions",
        json={
            "class_id": eng["id"],
            "weekday": 1,
            "start_time": "07:00:00",
            "end_time": "09:30:00",
            "room_id": rooms["B1-204"]["id"],
        },
        headers=off_h,
    )
    assert collision.status_code == 409
    assert "B1-204" in collision.json()["detail"]

    # BR-02: Sức chứa là giới hạn cứng, kể cả khi client gửi cờ ghi đè cũ.
    s_mat = next(s for s in sessions if s["room_id"] == rooms["B2-110"]["id"])
    overload_block = client.put(
        f"/api/timetable/sessions/{s_mat['id']}",
        json={**s_mat, "room_id": rooms["A1-402"]["id"]},
        headers=off_h,
    )
    assert overload_block.status_code == 409

    overload_ok = client.put(
        f"/api/timetable/sessions/{s_mat['id']}?allow_overload=true",
        json={**s_mat, "room_id": rooms["A1-402"]["id"]},
        headers=off_h,
    )
    assert overload_ok.status_code == 409

    # LEC-03 & OFF-07: Giảng viên gửi đơn xin đổi phòng -> Cán bộ Đào tạo duyệt
    s_csdl = next(s for s in sessions if s["room_id"] == rooms["B1-204"]["id"])
    incompatible = client.post(
        "/api/change-requests",
        json={
            "session_id": s_csdl["id"],
            "requested_room_id": rooms["A2-305"]["id"],
            "reason": "Kiểm thử không được bỏ qua loại phòng",
        },
        headers=gv_h,
    )
    assert incompatible.status_code == 201
    incompatible_review = client.post(
        f"/api/change-requests/{incompatible.json()['id']}/review",
        json={"action": "APPROVE", "allow_overload": True},
        headers=off_h,
    )
    assert incompatible_review.status_code == 409
    assert client.post(
        f"/api/change-requests/{incompatible.json()['id']}/review",
        json={"action": "REJECT", "reject_reason": "Phòng không đúng loại"},
        headers=off_h,
    ).status_code == 200

    cr = client.post(
        "/api/change-requests",
        json={
            "session_id": s_csdl["id"],
            "requested_room_id": rooms["A1-402"]["id"],
            "reason": "Cần phòng lý thuyết đủ sức chứa và thiết bị",
        },
        headers=gv_h,
    )
    assert cr.status_code == 201
    req_id = cr.json()["id"]

    rev = client.post(
        f"/api/change-requests/{req_id}/review",
        json={"action": "APPROVE"},
        headers=off_h,
    )
    assert rev.status_code == 200

    updated_s = client.get(f"/api/timetable/sessions/{s_csdl['id']}").json()
    assert updated_s["room_id"] == rooms["A1-402"]["id"]


def test_student_lookup_stu01(client: TestClient):
    # Tra cứu lịch sinh viên công khai theo MSSV 21021234 (STU-01)
    stu = client.get("/api/lookup/timetable?student_code=21021234")
    assert stu.status_code == 200
    assert stu.json()["student"]["student_name"] == "Nguyễn Minh Anh"
    assert stu.json()["total"] >= 4
def test_notifications_are_private_and_read_state_is_per_user(
    client: TestClient,
):
    # 1. Người chưa đăng nhập không được xem hoặc đánh dấu đã đọc
    assert client.get("/api/notifications").status_code == 401
    assert client.post("/api/notifications/read-all").status_code == 401

    # 2. Đăng nhập bằng hai tài khoản khác nhau
    student_headers = auth_header(client, "sv_minhanh")
    lecturer_headers = auth_header(client, "gv_an")

    # 3. Sinh viên xem được thông báo chung và thông báo riêng của mình
    student_res = client.get(
        "/api/notifications",
        headers=student_headers,
    )
    assert student_res.status_code == 200

    student_notifications = student_res.json()

    shared_message = "Cơ sở dữ liệu (INT2211-02)"
    private_message = "Yêu cầu đặt phòng TV-301"

    student_shared = next(
        n for n in student_notifications
        if shared_message in n["message"]
    )
    student_private = next(
        n for n in student_notifications
        if private_message in n["message"]
    )

    assert student_shared["is_unread"] is True
    assert student_private["is_unread"] is True

    # 4. Giảng viên không được xem thông báo riêng của sinh viên
    lecturer_res = client.get(
        "/api/notifications",
        headers=lecturer_headers,
    )
    assert lecturer_res.status_code == 200

    lecturer_notifications = lecturer_res.json()

    assert not any(
        private_message in n["message"]
        for n in lecturer_notifications
    )

    lecturer_shared = next(
        n for n in lecturer_notifications
        if shared_message in n["message"]
    )
    assert lecturer_shared["is_unread"] is True

    # 5. Sinh viên đánh dấu đã đọc thông báo của mình
    read_res = client.post(
        "/api/notifications/read-all",
        headers=student_headers,
    )
    assert read_res.status_code == 200

    student_after = client.get(
        "/api/notifications",
        headers=student_headers,
    ).json()

    student_shared_after = next(
        n for n in student_after
        if shared_message in n["message"]
    )
    assert student_shared_after["is_unread"] is False

    # 6. Trạng thái đọc của giảng viên không bị ảnh hưởng
    lecturer_after = client.get(
        "/api/notifications",
        headers=lecturer_headers,
    ).json()

    lecturer_shared_after = next(
        n for n in lecturer_after
        if shared_message in n["message"]
    )
    assert lecturer_shared_after["is_unread"] is True
def test_booking_history_is_private_by_user_role(client: TestClient):
    # 1. Người chưa đăng nhập không được xem lịch sử
    assert client.get("/api/bookings").status_code == 401

    # 2. Đăng nhập bằng bốn tài khoản
    student_headers = auth_header(client, "sv_minhanh")
    lecturer_headers = auth_header(client, "gv_an")
    officer_headers = auth_header(client, "officer01")
    admin_headers = auth_header(client, "admin")

    # 3. Chọn phòng có sức chứa lớn nhất
    rooms = client.get("/api/rooms").json()
    room = max(rooms, key=lambda r: r["capacity"])

    # 4. Sinh viên tạo một yêu cầu đặt phòng
    student_booking = client.post(
        "/api/bookings",
        headers=student_headers,
        json={
            "room_id": room["id"],
            "use_date": "2099-01-01",
            "shift_label": "Ca 3",
            "attendee_count": 2,
            "purpose": "Kiểm thử lịch sử đặt phòng sinh viên",
        },
    )
    assert student_booking.status_code == 201, student_booking.text
    student_booking_id = student_booking.json()["id"]

    # 5. Giảng viên tạo một yêu cầu đặt phòng khác
    lecturer_booking = client.post(
        "/api/bookings",
        headers=lecturer_headers,
        json={
            "room_id": room["id"],
            "use_date": "2099-01-02",
            "shift_label": "Ca 4",
            "attendee_count": 2,
            "purpose": "Kiểm thử lịch sử đặt phòng giảng viên",
        },
    )
    assert lecturer_booking.status_code == 201, lecturer_booking.text
    lecturer_booking_id = lecturer_booking.json()["id"]

    # 6. Sinh viên chỉ xem được yêu cầu của mình
    student_history = client.get(
        "/api/bookings",
        headers=student_headers,
    )
    assert student_history.status_code == 200

    student_ids = {b["id"] for b in student_history.json()}

    assert student_booking_id in student_ids
    assert lecturer_booking_id not in student_ids

    # 7. Giảng viên chỉ xem được yêu cầu của mình
    lecturer_history = client.get(
        "/api/bookings",
        headers=lecturer_headers,
    )
    assert lecturer_history.status_code == 200

    lecturer_ids = {b["id"] for b in lecturer_history.json()}

    assert lecturer_booking_id in lecturer_ids
    assert student_booking_id not in lecturer_ids

    # 8. Officer xem được cả hai yêu cầu
    officer_history = client.get(
        "/api/bookings",
        headers=officer_headers,
    )
    assert officer_history.status_code == 200

    officer_ids = {b["id"] for b in officer_history.json()}

    assert student_booking_id in officer_ids
    assert lecturer_booking_id in officer_ids

    # 9. Admin xem được cả hai yêu cầu
    admin_history = client.get(
        "/api/bookings",
        headers=admin_headers,
    )
    assert admin_history.status_code == 200

    admin_ids = {b["id"] for b in admin_history.json()}

    assert student_booking_id in admin_ids
    assert lecturer_booking_id in admin_ids


def test_booking_capacity_and_input_boundaries(client: TestClient):
    student = auth_header(client, "sv_minhanh")
    officer = auth_header(client, "officer01")
    room = max(client.get("/api/rooms").json(), key=lambda item: item["capacity"])
    base = {
        "room_id": room["id"],
        "use_date": "2099-01-01",
        "shift_label": "Ca 6",
        "purpose": "Kiểm thử giới hạn đặt phòng",
    }

    exact_capacity = client.post(
        "/api/bookings",
        headers=student,
        json={**base, "attendee_count": room["capacity"]},
    )
    assert exact_capacity.status_code == 201, exact_capacity.text

    room_data = {
        "room_code": room["room_code"],
        "building": room["building"],
        "floor": room["floor"],
        "capacity": room["capacity"],
        "room_type": room["room_type"],
        "equipment": room["equipment"],
        "notes": room["notes"],
    }
    incompatible_type = client.put(
        f"/api/rooms/{room['id']}",
        headers=officer,
        json={**room_data, "room_type": "classroom"},
    )
    assert incompatible_type.status_code == 409
    assert "loại phòng" in incompatible_type.json()["detail"].casefold()

    missing_equipment = client.put(
        f"/api/rooms/{room['id']}",
        headers=officer,
        json={**room_data, "equipment": "Điều hòa, Wi-Fi"},
    )
    assert missing_equipment.status_code == 409
    assert "thiết bị" in missing_equipment.json()["detail"].casefold()

    reduced_capacity = client.put(
        f"/api/rooms/{room['id']}",
        headers=officer,
        json={**room_data, "capacity": room["capacity"] - 1},
    )
    assert reduced_capacity.status_code == 409
    assert "yêu cầu đặt phòng" in reduced_capacity.json()["detail"]

    over_capacity = client.post(
        "/api/bookings",
        headers=student,
        json={**base, "use_date": "2099-01-02", "attendee_count": room["capacity"] + 1},
    )
    assert over_capacity.status_code == 409
    assert "sức chứa" in over_capacity.json()["detail"]

    zero_attendees = client.post(
        "/api/bookings",
        headers=student,
        json={**base, "use_date": "2099-01-03", "attendee_count": 0},
    )
    assert zero_attendees.status_code == 422

    past_date = client.post(
        "/api/bookings",
        headers=student,
        json={**base, "use_date": "2000-01-01", "attendee_count": 1},
    )
    assert past_date.status_code == 422

    invalid_shift = client.post(
        "/api/bookings",
        headers=student,
        json={**base, "use_date": "2099-01-04", "shift_label": "Ca không tồn tại", "attendee_count": 1},
    )
    assert invalid_shift.status_code == 422


def test_pending_booking_holds_slot_until_cancelled(client: TestClient):
    student = auth_header(client, "sv_minhanh")
    lecturer = auth_header(client, "gv_an")
    room = max(client.get("/api/rooms").json(), key=lambda item: item["capacity"])
    payload = {
        "room_id": room["id"],
        "use_date": "2099-02-01",
        "shift_label": "Ca 6",
        "attendee_count": 3,
        "purpose": "Kiểm thử giữ chỗ khi chờ duyệt",
    }
    first = client.post("/api/bookings", headers=student, json=payload)
    assert first.status_code == 201, first.text

    duplicate = client.post("/api/bookings", headers=lecturer, json=payload)
    assert duplicate.status_code == 409

    cancelled = client.post(
        f"/api/bookings/{first.json()['id']}/cancel",
        headers=student,
    )
    assert cancelled.status_code == 200
    after_release = client.post("/api/bookings", headers=lecturer, json=payload)
    assert after_release.status_code == 201, after_release.text


def test_active_room_booking_blocks_timetable_assignment(client: TestClient):
    student = auth_header(client, "sv_minhanh")
    officer = auth_header(client, "officer01")
    room = max(client.get("/api/rooms").json(), key=lambda item: item["capacity"])
    use_date = date(2099, 1, 1)

    booking = client.post("/api/bookings", headers=student, json={
        "room_id": room["id"],
        "use_date": use_date.isoformat(),
        "shift_label": "Ca 6",
        "attendee_count": 1,
        "purpose": "Kiểm thử xung đột với lịch học",
    })
    assert booking.status_code == 201, booking.text

    course = client.post("/api/classes", headers=officer, json={
        "class_code": "QA-BOOKING-CONFLICT",
        "course_name": "Kiểm thử xung đột đặt phòng",
        "lecturer": "Giảng viên kiểm thử riêng",
        "student_count": 20,
        "required_room_type": room["room_type"],
    })
    assert course.status_code == 201, course.text

    session = client.post("/api/timetable/sessions", headers=officer, json={
        "class_id": course.json()["id"],
        "weekday": use_date.isoweekday(),
        "start_time": "20:30:00",
        "end_time": "21:30:00",
        "room_id": room["id"],
    })
    assert session.status_code == 409

    group_room = next(
        item for item in client.get("/api/rooms").json()
        if item["room_type"] == "group"
    )
    group_booking = client.post("/api/bookings", headers=student, json={
        "room_id": group_room["id"],
        "use_date": use_date.isoformat(),
        "shift_label": "Ca 6",
        "attendee_count": 5,
        "purpose": "Kiểm thử thuật toán tôn trọng đơn đặt",
    })
    assert group_booking.status_code == 201, group_booking.text

    group_course = client.post("/api/classes", headers=officer, json={
        "class_code": "QA-AUTO-BOOKING",
        "course_name": "Kiểm thử xếp phòng đã được đặt",
        "lecturer": "Giảng viên kiểm thử xếp phòng",
        "student_count": 10,
        "required_room_type": "group",
    })
    assert group_course.status_code == 201, group_course.text
    unassigned = client.post("/api/timetable/sessions", headers=officer, json={
        "class_id": group_course.json()["id"],
        "weekday": use_date.isoweekday(),
        "start_time": "20:30:00",
        "end_time": "21:30:00",
        "room_id": None,
    })
    assert unassigned.status_code == 201, unassigned.text

    allocation = client.post("/api/allocation/run", headers=officer, json={
        "session_ids": [unassigned.json()["id"]],
        "only_unassigned": True,
        "apply": True,
    })
    assert allocation.status_code == 200, allocation.text
    assert allocation.json()["summary"]["assigned"] == 0
    assert allocation.json()["summary"]["unassigned"] == 1


def test_available_room_lookup_accounts_for_bookings_on_selected_date(client: TestClient):
    student = auth_header(client, "sv_minhanh")
    group_room = next(
        item for item in client.get("/api/rooms").json()
        if item["room_type"] == "group"
    )
    use_date = date(2099, 1, 1)
    booking = client.post("/api/bookings", headers=student, json={
        "room_id": group_room["id"],
        "use_date": use_date.isoformat(),
        "shift_label": "Ca 1",
        "attendee_count": 5,
        "purpose": "Kiểm thử tra cứu phòng theo ngày cụ thể",
    })
    assert booking.status_code == 201, booking.text

    params = {
        "weekday": str(use_date.isoweekday()),
        "shift": "1",
        "room_type": "group",
        "use_date": use_date.isoformat(),
    }
    occupied = client.get("/api/lookup/available-rooms", params=params)
    assert occupied.status_code == 200, occupied.text
    occupied_room = occupied.json()["rooms"][0]
    assert occupied_room["is_available"] is False
    assert "Đơn đặt phòng" in occupied_room["occupying_booking"]
    assert 1 in occupied_room["busy_shifts"]

    following_week = date(2099, 1, 8)
    params["use_date"] = following_week.isoformat()
    available = client.get("/api/lookup/available-rooms", params=params)
    assert available.status_code == 200, available.text
    assert available.json()["rooms"][0]["is_available"] is True

    params["use_date"] = date(2099, 1, 2).isoformat()
    mismatch = client.get("/api/lookup/available-rooms", params=params)
    assert mismatch.status_code == 422


def test_concurrent_bookings_for_same_slot_create_one_reservation(tmp_path):
    db_path = (tmp_path / "concurrent-bookings.sqlite").as_posix()
    test_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    with TestingSessionLocal() as db:
        seed_demo_dataset(db, reset=False)
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as setup_client:
            first_headers = auth_header(setup_client, "sv_minhanh")
            second_headers = auth_header(setup_client, "gv_an")
            room_id = max(
                setup_client.get("/api/rooms").json(),
                key=lambda item: item["capacity"],
            )["id"]

        barrier = Barrier(2)
        payload = {
            "room_id": room_id,
            "use_date": "2099-03-01",
            "shift_label": "Ca 6",
            "attendee_count": 2,
            "purpose": "Kiểm thử hai yêu cầu đồng thời",
        }

        def submit(headers):
            with TestClient(app) as concurrent_client:
                barrier.wait(timeout=10)
                response = concurrent_client.post(
                    "/api/bookings",
                    headers=headers,
                    json=payload,
                )
                return response.status_code, response.text

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [first_headers, second_headers]))

        assert sorted(status for status, _ in results) == [201, 409], results
        with TestClient(app) as verify_client:
            officer = auth_header(verify_client, "officer01")
            active = [
                item for item in verify_client.get("/api/bookings", headers=officer).json()
                if item["room_id"] == room_id
                and item["use_date"] == payload["use_date"]
                and item["status"] in {"PENDING", "APPROVED"}
            ]
        assert len(active) == 1
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()
def test_change_request_list_is_private_by_user_role(client: TestClient):
    # 1. Người chưa đăng nhập không được xem đơn đổi phòng
    assert client.get("/api/change-requests").status_code == 401

    # 2. Đăng nhập các tài khoản
    admin_headers = auth_header(client, "admin")
    lecturer_headers = auth_header(client, "gv_an")
    student_headers = auth_header(client, "sv_minhanh")
    officer_headers = auth_header(client, "officer01")

    # 3. Tạo thêm một tài khoản giảng viên để kiểm tra quyền riêng tư
    create_other = client.post(
        "/api/auth/users",
        headers=admin_headers,
        json={
            "username": "gv_other",
            "password": "123",
            "full_name": "Giảng viên khác",
            "role": "LECTURER",
        },
    )
    assert create_other.status_code in (200, 201), create_other.text

    other_lecturer_headers = auth_header(client, "gv_other")

    # 4. Chọn buổi học và phòng phù hợp
    sessions = client.get("/api/timetable/sessions").json()
    rooms = {
        r["room_code"]: r
        for r in client.get("/api/rooms").json()
    }

    session = next(
        s for s in sessions
        if s["room_id"] == rooms["B1-204"]["id"]
    )

    # 5. Giảng viên gửi đơn xin đổi phòng
    response = client.post(
        "/api/change-requests",
        headers=lecturer_headers,
        json={
            "session_id": session["id"],
            "requested_room_id": rooms["A2-305"]["id"],
            "reason": "Cần giảng đường lớn có micro cho buổi thuyết trình",
        },
    )

    assert response.status_code == 201, response.text
    request_id = response.json()["id"]

    # 6. Giảng viên gửi đơn chỉ xem được đơn của mình
    own_requests = client.get(
        "/api/change-requests",
        headers=lecturer_headers,
    )
    assert own_requests.status_code == 200

    own_ids = {item["id"] for item in own_requests.json()}
    assert request_id in own_ids

    # 7. Giảng viên khác không xem được đơn của người khác
    other_requests = client.get(
        "/api/change-requests",
        headers=other_lecturer_headers,
    )
    assert other_requests.status_code == 200

    other_ids = {item["id"] for item in other_requests.json()}
    assert request_id not in other_ids

    # 8. Sinh viên nhận danh sách rỗng
    student_requests = client.get(
        "/api/change-requests",
        headers=student_headers,
    )
    assert student_requests.status_code == 200
    assert student_requests.json() == []

    # 9. Officer xem được tất cả
    officer_requests = client.get(
        "/api/change-requests",
        headers=officer_headers,
    )
    assert officer_requests.status_code == 200
    assert request_id in {item["id"] for item in officer_requests.json()}

    # 10. Admin xem được tất cả
    admin_requests = client.get(
        "/api/change-requests",
        headers=admin_headers,
    )
    assert admin_requests.status_code == 200
    assert request_id in {item["id"] for item in admin_requests.json()}
def test_lecturer_cannot_request_room_change_for_another_lecturer(
    client: TestClient,
):
    lecturer_headers = auth_header(client, "gv_an")

    classes = client.get("/api/classes").json()
    sessions = client.get("/api/timetable/sessions").json()
    rooms = client.get("/api/rooms").json()

    class_by_id = {c["id"]: c for c in classes}

    # Tìm buổi học thuộc lớp do giảng viên khác phụ trách.
    other_session = next(
        s for s in sessions
        if class_by_id[s["class_id"]]["lecturer"]
        != "TS. Nguyễn Văn An"
    )

    target_room = next(
        r for r in rooms
        if r["id"] != other_session["room_id"]
    )

    response = client.post(
        "/api/change-requests",
        headers=lecturer_headers,
        json={
            "session_id": other_session["id"],
            "requested_room_id": target_room["id"],
            "reason": "Xin đổi phòng cho buổi học này",
        },
    )

    assert response.status_code == 403
    assert "không được phép" in response.json()["detail"].lower()
def test_issue_reporting_requires_login_and_uses_authenticated_reporter(
    client: TestClient,
):
    # 1. Người chưa đăng nhập không được xem hoặc gửi báo cáo
    assert client.get("/api/issues").status_code == 401

    anonymous_response = client.post(
        "/api/issues",
        json={
            "room_name": "A2-305",
            "issue_type": "Thiết bị",
            "description": "Máy chiếu không hoạt động bình thường",
        },
    )
    assert anonymous_response.status_code == 401

    # 2. Đăng nhập bằng sinh viên và giảng viên
    student_headers = auth_header(client, "sv_minhanh")
    lecturer_headers = auth_header(client, "gv_an")

    # 3. Sinh viên gửi báo cáo
    student_response = client.post(
        "/api/issues",
        headers=student_headers,
        json={
            "room_name": "A2-305",
            "issue_type": "Thiết bị",
            "description": "Máy chiếu phòng học không hoạt động",
            "reporter_name": "Tên giả mạo",
        },
    )
    assert student_response.status_code == 201, student_response.text
    student_issue_id = student_response.json()["id"]

    # 4. Giảng viên gửi báo cáo
    lecturer_response = client.post(
        "/api/issues",
        headers=lecturer_headers,
        json={
            "room_name": "B1-204",
            "issue_type": "Điều hòa / điện",
            "description": "Điều hòa phòng học phát ra tiếng ồn lớn",
        },
    )
    assert lecturer_response.status_code == 201, lecturer_response.text
    lecturer_issue_id = lecturer_response.json()["id"]

    # 5. Sinh viên xem danh sách và kiểm tra tên người báo cáo
    student_issues = client.get(
        "/api/issues",
        headers=student_headers,
    )
    assert student_issues.status_code == 200

    student_item = next(
        item for item in student_issues.json()
        if item["id"] == student_issue_id
    )
    assert student_item["reporter_name"] == "Nguyễn Minh Anh"

    # 6. Giảng viên cũng xem được danh sách sự cố
    lecturer_issues = client.get(
        "/api/issues",
        headers=lecturer_headers,
    )
    assert lecturer_issues.status_code == 200

    lecturer_item = next(
        item for item in lecturer_issues.json()
        if item["id"] == lecturer_issue_id
    )
    assert lecturer_item["reporter_name"] == "TS. Nguyễn Văn An"

    # 7. Cả hai tài khoản đều thấy được danh sách sự cố chung
    lecturer_visible_ids = {
        item["id"] for item in lecturer_issues.json()
    }
    assert student_issue_id in lecturer_visible_ids
def test_issue_status_update_requires_admin_or_officer(
    client: TestClient,
):
    student_headers = auth_header(client, "sv_minhanh")
    lecturer_headers = auth_header(client, "gv_an")
    officer_headers = auth_header(client, "officer01")
    admin_headers = auth_header(client, "admin")

    # Sinh viên tạo báo cáo sự cố
    created = client.post(
        "/api/issues",
        headers=student_headers,
        json={
            "room_name": "A2-305",
            "issue_type": "Thiết bị",
            "description": "Máy chiếu không hoạt động bình thường",
        },
    )
    assert created.status_code == 201

    issue_id = created.json()["id"]
    url = f"/api/issues/{issue_id}"

    # Người chưa đăng nhập không được cập nhật
    assert client.patch(
        url,
        json={"status": "IN_PROGRESS"},
    ).status_code == 401

    # Sinh viên và giảng viên không được cập nhật
    assert client.patch(
        url,
        headers=student_headers,
        json={"status": "IN_PROGRESS"},
    ).status_code == 403

    assert client.patch(
        url,
        headers=lecturer_headers,
        json={"status": "IN_PROGRESS"},
    ).status_code == 403

    # Officer được cập nhật
    officer_res = client.patch(
        url,
        headers=officer_headers,
        json={"status": "IN_PROGRESS"},
    )
    assert officer_res.status_code == 200

    # Admin cũng được cập nhật
    admin_res = client.patch(
        url,
        headers=admin_headers,
        json={"status": "RESOLVED"},
    )
    assert admin_res.status_code == 200

    # Xác nhận trạng thái cuối cùng
    issues = client.get(
        "/api/issues",
        headers=student_headers,
    ).json()

    issue = next(x for x in issues if x["id"] == issue_id)
    assert issue["status"] == "RESOLVED"

@pytest.mark.parametrize("decision", ["APPROVE", "REJECT", "CANCEL"])
def test_booking_final_decision_cannot_be_overwritten(client: TestClient, decision: str):
    student = auth_header(client, "sv_minhanh")
    officer = auth_header(client, "officer01")
    room = client.get("/api/rooms").json()[0]
    created = client.post("/api/bookings", headers=student, json={
        "room_id": room["id"], "use_date": "2099-01-01", "shift_label": "Ca 1",
        "attendee_count": 1, "purpose": "Học nhóm cuối kỳ",
    })
    assert created.status_code == 201
    booking_id = created.json()["id"]
    path = f"/api/bookings/{booking_id}"
    if decision == "CANCEL":
        result = client.post(f"{path}/cancel", headers=student)
    else:
        result = client.post(f"{path}/review", headers=officer, json={"action": decision})
    assert result.status_code == 200
    for action in ("APPROVE", "REJECT"):
        assert client.post(f"{path}/review", headers=officer, json={"action": action}).status_code == 409
    assert client.post(f"{path}/cancel", headers=student).status_code == 409
    bookings = client.get("/api/bookings", headers=student).json()
    booking = next(b for b in bookings if b["id"] == booking_id)
    assert booking["status"] == {"CANCEL": "CANCELLED", "APPROVE": "APPROVED", "REJECT": "REJECTED"}[decision]


def test_allocate_selected_pending_sessions(client: TestClient):
    headers = auth_header(client, "officer01")

    def assignments():
        return {s["id"]: s["room_id"] for s in client.get("/api/timetable/sessions").json()}

    before = assignments()
    pending = [sid for sid, room in before.items() if room is None]
    selected = pending[:2]
    payload = {"session_ids": selected, "only_unassigned": True}
    preview = client.post("/api/allocation/run", json=payload, headers=headers)
    assert preview.status_code == 200
    assert {p["session_id"] for p in preview.json()["assigned"]} == set(selected)
    assert assignments() == before

    result = client.post("/api/allocation/run", json={**payload, "apply": True}, headers=headers)
    assert result.status_code == 200
    after = assignments()
    assert {sid for sid in before if before[sid] != after[sid]} == set(selected)

    stale = client.post("/api/allocation/run", headers=headers, json={
        "session_ids": [selected[0], pending[2]], "only_unassigned": True, "apply": True,
    })
    assert stale.status_code == 409
    assert assignments() == after

@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_export_filters_weekday_and_building(client: TestClient, fmt: str):
    headers = auth_header(client, "officer01")
    sessions = client.get("/api/timetable/sessions").json()
    rooms = {r["id"]: r for r in client.get("/api/rooms").json()}
    selected = next(s for s in sessions if s["room_id"] is not None)
    weekday = selected["weekday"]
    building = rooms[selected["room_id"]]["building"]
    classes = {c["id"]: c["class_code"] for c in client.get("/api/classes").json()}
    expected = sorted(
        classes[s["class_id"]] for s in sessions
        if s["weekday"] == weekday and s["room_id"] and rooms[s["room_id"]]["building"] == building
    )

    result = client.get("/api/timetable/export", headers=headers,
                        params={"fmt": fmt, "weekday": weekday, "building": building})
    assert result.status_code == 200
    if fmt == "csv":
        csv_rows = list(csv.reader(StringIO(result.content.decode("utf-8-sig"))))
        data_rows = csv_rows[1:]
    else:
        workbook = load_workbook(BytesIO(result.content), data_only=True)
        sheet = workbook["File mẫu"]
        data_rows = [list(row) for row in sheet.iter_rows(min_row=4, values_only=True)]
        workbook.close()

    exported_codes = sorted(
        str(row[3])
        for row in data_rows
        if len(row) > 3 and row[3] is not None and str(row[3]).strip()
    )
    assert exported_codes == expected
    assert all(
        int(row[7]) == weekday
        for row in data_rows
        if len(row) > 7 and row[3] is not None
    )

def test_unselected_pending_session_reserves_lecturer(client: TestClient):
    headers = auth_header(client, "officer01")
    classes = {c["class_code"]: c for c in client.get("/api/classes").json()}
    course = classes["INT3401-01"]
    other = classes["INT2204-01"]
    sessions = client.get("/api/timetable/sessions").json()
    selected = next(s for s in sessions if s["class_id"] == course["id"])
    pending = next(s for s in sessions if s["class_id"] == other["id"])

    # Two classes in the same slot are valid until assigned the same lecturer.
    moved = client.put(f"/api/timetable/sessions/{pending['id']}", headers=headers, json={
        **pending, "start_time": selected["start_time"], "end_time": selected["end_time"],
    })
    assert moved.status_code == 200
    update = client.put(f"/api/classes/{other['id']}", headers=headers,
                        json={**other, "lecturer": course["lecturer"]})
    assert update.status_code == 409
    assert client.get(f"/api/classes/{other['id']}").json()["lecturer"] == other["lecturer"]

    # Simulate an existing timetable saved before lecturer changes were validated.
    with contextmanager(app.dependency_overrides[get_db])() as db:
        db.get(CourseClass, other["id"]).lecturer = course["lecturer"]
        db.commit()

    room_id = client.get("/api/rooms").json()[0]["id"]
    validation = client.post("/api/allocation/validate", headers=headers,
                             json={"session_id": selected["id"], "room_id": room_id})
    assert validation.status_code == 200
    assert "LECTURER_TIME_CONFLICT" in {v["code"] for v in validation.json()["violations"]}
    for apply in (False, True):
        run = client.post("/api/allocation/run", headers=headers,
                          json={"session_ids": [selected["id"]], "only_unassigned": True, "apply": apply})
        assert run.status_code == 200
        result = run.json()
        assert not result["applied"] and not result["assigned"]
        assert result["unassigned"][0]["reasons"][0]["code"] == "LECTURER_TIME_CONFLICT"
    assert client.get(f"/api/timetable/sessions/{selected['id']}").json()["room_id"] is None


def test_timetable_export_records_history(client: TestClient):
    sv_h = auth_header(client, "sv_minhanh")
    assert client.get("/api/timetable/exports", headers=sv_h).status_code == 403

    off_h = auth_header(client, "officer01")
    before = client.get("/api/timetable/exports", headers=off_h)
    assert before.status_code == 200
    assert before.json() == []

    exported = client.get("/api/timetable/export?fmt=csv", headers=off_h)
    assert exported.status_code == 200

    after = client.get("/api/timetable/exports", headers=off_h)
    assert after.status_code == 200
    items = after.json()
    assert len(items) == 1
    assert items[0]["fmt"] == "csv"
    assert items[0]["exported_role"] == "OFFICER"
    assert items[0]["row_count"] > 0


def test_draft_and_publish_timetable_workflow(client: TestClient):
    off_h = auth_header(client, "officer01")
    sv_h = auth_header(client, "sv_minhanh")
    rooms = client.get("/api/rooms").json()
    classes = client.get("/api/classes").json()
    target_class = next(c for c in classes if c["class_code"] == "INT2211-02")
    target_room = next(r for r in rooms if r["room_code"] == "B1-204")

    # Tạo buổi học mới ở Chủ nhật (mặc định là Bản nháp)
    created = client.post(
        "/api/timetable/sessions",
        headers=off_h,
        json={
            "class_id": target_class["id"],
            "weekday": 7,
            "start_time": "07:00:00",
            "end_time": "09:30:00",
            "room_id": target_room["id"],
        },
    )
    assert created.status_code == 201, created.text
    sid = created.json()["id"]

    # Công khai & Sinh viên (kể cả truyền include_drafts=true) KHÔNG thấy buổi nháp
    public_ids = {s["id"] for s in client.get("/api/lookup/timetable?include_drafts=true").json()["sessions"]}
    student_ids = {s["id"] for s in client.get("/api/lookup/timetable?include_drafts=true", headers=sv_h).json()["sessions"]}
    assert sid not in public_ids
    assert sid not in student_ids

    # Officer/Admin truyền include_drafts=true THẤY buổi nháp
    staff_rows = client.get("/api/lookup/timetable?include_drafts=true", headers=off_h).json()["sessions"]
    draft_row = next(s for s in staff_rows if s["id"] == sid)
    assert draft_row["is_published"] is False

    # Sinh viên không được gọi publish (403)
    assert client.post("/api/timetable/publish", headers=sv_h).status_code == 403

    # Officer công bố -> SV & công khai nhìn thấy ngay và có thông báo Công bố TKB
    pub = client.post("/api/timetable/publish", headers=off_h)
    assert pub.status_code == 200, pub.text
    assert pub.json()["published_count"] >= 1
    after_ids = {s["id"] for s in client.get("/api/lookup/timetable").json()["sessions"]}
    assert sid in after_ids
    notifs = client.get("/api/notifications", headers=sv_h).json()
    assert any(n["category"] == "Công bố TKB" for n in notifs)


def test_auto_allocate_marks_assigned_sessions_as_draft_for_publish(client: TestClient):
    off_h = auth_header(client, "officer01")
    run = client.post("/api/allocation/run", headers=off_h, json={"only_unassigned": True, "apply": True})
    assert run.status_code == 200
    assigned_ids = {item["session_id"] for item in run.json()["assigned"]}
    assert len(assigned_ids) > 0

    staff_sessions = client.get("/api/lookup/timetable?include_drafts=true", headers=off_h).json()["sessions"]
    for s in staff_sessions:
        if s["id"] in assigned_ids:
            assert s["is_published"] is False

    pub = client.post("/api/timetable/publish", headers=off_h)
    assert pub.status_code == 200
    assert pub.json()["published_count"] >= len(assigned_ids)


def test_undo_last_auto_allocation_reverts_only_draft_matches(client: TestClient):
    off_h = auth_header(client, "officer01")
    sv_h = auth_header(client, "sv_minhanh")

    run = client.post("/api/allocation/run", headers=off_h, json={"only_unassigned": True, "apply": True})
    assert run.status_code == 200
    assigned = run.json()["assigned"]
    assert len(assigned) > 0
    items = [{"session_id": p["session_id"], "room_id": p["room_id"]} for p in assigned]

    # Sinh viên bị chặn 403
    assert client.post("/api/allocation/undo", headers=sv_h, json={"items": items}).status_code == 403

    # Hoàn tác các buổi nháp vừa xếp -> toàn bộ về room_id = None
    undo = client.post("/api/allocation/undo", headers=off_h, json={"items": items})
    assert undo.status_code == 200, undo.text
    assert undo.json()["reverted_count"] == len(items)

    sessions = client.get("/api/lookup/timetable?include_drafts=true", headers=off_h).json()["sessions"]
    by_id = {s["id"]: s for s in sessions}
    for item in items:
        assert by_id[item["session_id"]]["room_id"] is None

    # Buổi đã công bố KHÔNG bị hoàn tác
    published = next(s for s in sessions if s["is_published"] and s["room_id"] is not None)
    skip = client.post(
        "/api/allocation/undo",
        headers=off_h,
        json={"items": [{"session_id": published["id"], "room_id": published["room_id"]}]},
    )
    assert skip.status_code == 200
    assert skip.json()["reverted_count"] == 0
    assert skip.json()["skipped_count"] == 1


def test_catalog_history_tracks_room_and_class_crud(client: TestClient):
    sv_h = auth_header(client, "sv_minhanh")
    assert client.get("/api/catalog/history", headers=sv_h).status_code == 403

    off_h = auth_header(client, "officer01")
    created_room = client.post(
        "/api/rooms",
        headers=off_h,
        json={"room_code": "HIST-101", "building": "Tòa H", "capacity": 40, "room_type": "classroom"},
    )
    assert created_room.status_code == 201
    rid = created_room.json()["id"]

    updated_room = client.put(
        f"/api/rooms/{rid}",
        headers=off_h,
        json={"room_code": "HIST-101", "building": "Tòa H", "capacity": 55, "room_type": "classroom"},
    )
    assert updated_room.status_code == 200
    assert client.delete(f"/api/rooms/{rid}", headers=off_h).status_code == 200

    hist = client.get("/api/catalog/history?entity_type=ROOM", headers=off_h).json()
    actions = [h["action"] for h in hist if h["target_code"] == "HIST-101"]
    assert "CREATE" in actions and "UPDATE" in actions and "DELETE" in actions


def test_delete_user_protects_admin_and_self(client: TestClient):
    adm_h = auth_header(client, "admin")
    off_h = auth_header(client, "officer01")
    sv_h = auth_header(client, "sv_minhanh")

    users = client.get("/api/auth/users", headers=adm_h).json()
    admin_u = next(u for u in users if u["username"] == "admin")
    officer_u = next(u for u in users if u["username"] == "officer01")
    lecturer_u = next(u for u in users if u["username"] == "gv_an")
    student_u = next(u for u in users if u["username"] == "sv_minhanh")

    # Sinh viên bị chặn 403
    assert client.delete(f"/api/auth/users/{lecturer_u['id']}", headers=sv_h).status_code == 403
    # Không được xóa ADMIN (403)
    assert client.delete(f"/api/auth/users/{admin_u['id']}", headers=off_h).status_code == 403
    assert client.delete(f"/api/auth/users/{admin_u['id']}", headers=adm_h).status_code == 403
    # Không được tự xóa chính mình (409)
    assert client.delete(f"/api/auth/users/{officer_u['id']}", headers=off_h).status_code == 409

    # Xóa được OFFICER (khác mình), LECTURER và STUDENT
    assert client.delete(f"/api/auth/users/{officer_u['id']}", headers=adm_h).status_code == 200
    assert client.delete(f"/api/auth/users/{lecturer_u['id']}", headers=adm_h).status_code == 200
    assert client.delete(f"/api/auth/users/{student_u['id']}", headers=adm_h).status_code == 200

    remaining = {u["username"] for u in client.get("/api/auth/users", headers=adm_h).json()}
    assert "admin" in remaining
    assert not ({"officer01", "gv_an", "sv_minhanh"} & remaining)


def test_timetable_sessions_bulk_delete_cleans_requests_and_preserves_catalog(client: TestClient):
    sv_h = auth_header(client, "sv_minhanh")
    off_h = auth_header(client, "officer01")

    sessions_before = client.get("/api/lookup/timetable?include_drafts=true", headers=off_h).json()["sessions"]
    published = next(s for s in sessions_before if s["is_published"])
    draft = next(s for s in sessions_before if not s["is_published"])
    rooms_before = {r["id"] for r in client.get("/api/rooms").json()}
    classes_before = {c["id"] for c in client.get("/api/classes").json()}

    # Sinh viên bị chặn 403
    assert (
        client.post(
            "/api/timetable/sessions/bulk-delete",
            headers=sv_h,
            json={"session_ids": [draft["id"]]},
        ).status_code
        == 403
    )

    # Xóa 1 buổi Chính thức (có thể gắn yêu cầu đổi phòng) + 1 buổi Nháp
    res = client.post(
        "/api/timetable/sessions/bulk-delete",
        headers=off_h,
        json={"session_ids": [published["id"], draft["id"], draft["id"]]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["deleted_count"] == 2
    assert body["deleted_published_count"] == 1
    assert body["deleted_draft_count"] == 1
    assert set(body["deleted_ids"]) == {published["id"], draft["id"]}

    remaining_ids = {s["id"] for s in client.get("/api/timetable/sessions").json()}
    assert published["id"] not in remaining_ids
    assert draft["id"] not in remaining_ids

    # Dọn sạch yêu cầu đổi phòng tham chiếu tới các buổi đã xóa
    with contextmanager(app.dependency_overrides[get_db])() as db:
        leftover_reqs = (
            db.query(RoomChangeRequest)
            .filter(RoomChangeRequest.session_id.in_([published["id"], draft["id"]]))
            .count()
        )
        assert leftover_reqs == 0

    # Phòng học và lớp học phần gốc được giữ nguyên
    assert {r["id"] for r in client.get("/api/rooms").json()} == rooms_before
    assert {c["id"] for c in client.get("/api/classes").json()} == classes_before


def test_enrollment_template_and_manual_crud_updates_student_lookup(client: TestClient):
    sv_h = auth_header(client, "sv_minhanh")
    gv_h = auth_header(client, "gv_an")
    off_h = auth_header(client, "officer01")

    # Template có thể tải trực tiếp và chứa đúng header chuẩn
    tpl = client.get("/api/enrollments/template")
    assert tpl.status_code == 200
    wb = load_workbook(BytesIO(tpl.content))
    headers = [cell.value for cell in wb.active[1]]
    wb.close()
    assert headers[:2] == ["student_code", "class_code"]

    # Chặn sinh viên & giảng viên truy cập API quản trị enrollment
    assert client.get("/api/enrollments", headers=sv_h).status_code == 403
    assert client.get("/api/enrollments", headers=gv_h).status_code == 403
    assert (
        client.post(
            "/api/enrollments",
            headers=sv_h,
            json={"student_code": "21021234", "class_code": "ENG1001-03"},
        ).status_code
        == 403
    )

    # Tạo tài khoản SV mới chưa có enrollment nào -> tra cứu TKB trả rỗng
    new_sv = client.post(
        "/api/auth/users",
        headers=auth_header(client, "admin"),
        json={
            "username": "sv_new01",
            "password": "123",
            "full_name": "Phạm Hải Đăng",
            "role": "STUDENT",
            "student_code": "22029999",
            "department": "Khoa Công nghệ",
        },
    )
    assert new_sv.status_code == 201, new_sv.text
    assert client.get("/api/lookup/timetable?student_code=22029999").json()["total"] == 0

    # Gán MSSV vào lớp đã công bố ENG1001-03 (tự lấy tên & khoa từ tài khoản users)
    created = client.post(
        "/api/enrollments",
        headers=off_h,
        json={"student_code": "22029999", "class_code": "ENG1001-03"},
    )
    assert created.status_code == 201, created.text
    data = created.json()
    assert data["student_name"] == "Phạm Hải Đăng"
    assert data["department"] == "Khoa Công nghệ"
    assert data["class_code"] == "ENG1001-03"

    # Chặn gán trùng MSSV – lớp
    dup = client.post(
        "/api/enrollments",
        headers=off_h,
        json={"student_code": "22029999", "class_code": "eng1001-03"},
    )
    assert dup.status_code == 409

    # Tra cứu công khai theo MSSV thấy ngay lịch đã công bố
    lookup = client.get("/api/lookup/timetable?student_code=22029999").json()
    assert lookup["total"] == 1
    assert lookup["sessions"][0]["class_code"] == "ENG1001-03"

    # Lọc danh sách enrollment và gỡ liên kết
    listed = client.get("/api/enrollments?q=22029999", headers=off_h).json()
    assert listed["total"] == 1
    assert client.delete(f"/api/enrollments/{data['id']}", headers=off_h).status_code == 200
    assert client.get("/api/lookup/timetable?student_code=22029999").json()["total"] == 0


def test_enrollment_import_xlsx_csv_dedup_replace_and_capacity_warning(client: TestClient):
    off_h = auth_header(client, "officer01")

    # Tạo 1 lớp nhỏ + phòng 2 chỗ để kiểm tra cảnh báo vượt sức chứa thực tế
    small_room = client.post(
        "/api/rooms",
        headers=off_h,
        json={"room_code": "SMALL-2", "building": "Tòa T", "capacity": 2, "room_type": "group"},
    ).json()
    small_cls = client.post(
        "/api/classes",
        headers=off_h,
        json={
            "class_code": "TINY-01",
            "course_name": "Nhóm nghiên cứu nhỏ",
            "student_count": 2,
            "required_room_type": "group",
        },
    ).json()
    client.post(
        "/api/timetable/sessions",
        headers=off_h,
        json={
            "class_id": small_cls["id"],
            "weekday": 1,
            "start_time": "18:15:00",
            "end_time": "20:15:00",
            "room_id": small_room["id"],
        },
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Dang ky lop"
    ws.append(["MSSV", "Mã lớp học phần", "Họ tên", "Lớp hành chính", "Khoa"])
    # MSSV kiểu float/số để kiểm tra không dính đuôi .0
    ws.append([23000001.0, "TINY-01", "SV Một", "K68-A", "CNTT"])
    ws.append(["23000002", "TINY-01", "SV Hai", "K68-A", "CNTT"])
    ws.append(["23000003", "TINY-01", "SV Ba", "K68-A", "CNTT"])
    # Trùng ngay trong file -> tự bỏ qua
    ws.append(["23000001", "TINY-01", "SV Một", "K68-A", "CNTT"])
    buf = BytesIO()
    wb.save(buf)
    wb.close()

    res = client.post(
        "/api/enrollments/import",
        headers=off_h,
        files={
            "file": (
                "enrollments.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["imported_count"] == 3
    assert body["skipped_count"] == 1
    assert any("TINY-01" in w["message"] and "SMALL-2" in w["message"] for w in body["warnings"])

    listed = client.get("/api/enrollments?q=TINY-01", headers=off_h).json()
    assert {item["student_code"] for item in listed["items"]} == {"23000001", "23000002", "23000003"}

    # Upload lại cùng file -> bỏ qua toàn bộ
    repeat = client.post(
        "/api/enrollments/import",
        headers=off_h,
        files={
            "file": (
                "enrollments.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert repeat.status_code == 201
    assert repeat.json()["imported_count"] == 0
    assert repeat.json()["skipped_count"] == 4

    # Import CSV với replace=true thay thế toàn bộ danh sách cũ
    csv_text = "student_code,class_code,student_name\n99000001,ENG1001-03,SV Thay Thế\n"
    replaced = client.post(
        "/api/enrollments/import",
        headers=off_h,
        files={"file": ("enrollments.csv", csv_text.encode("utf-8-sig"), "text/csv")},
        data={"replace": "true"},
    )
    assert replaced.status_code == 201, replaced.text
    assert replaced.json()["imported_count"] == 1
    assert replaced.json()["replaced_count"] >= 3
    all_after = client.get("/api/enrollments", headers=off_h).json()
    assert all_after["total"] == 1
    assert all_after["items"][0]["student_code"] == "99000001"


def test_enrollment_import_rejects_unknown_class_atomically(client: TestClient):
    off_h = auth_header(client, "officer01")
    before = client.get("/api/enrollments", headers=off_h).json()["total"]

    csv_text = "mssv,ma_lop_hoc_phan\n23009991,ENG1001-03\n23009992,KHONG-TON-TAI\n"
    res = client.post(
        "/api/enrollments/import",
        headers=off_h,
        files={"file": ("bad.csv", csv_text.encode("utf-8-sig"), "text/csv")},
    )
    assert res.status_code == 422, res.text
    errors = res.json()["detail"]["errors"]
    assert len(errors) == 1
    assert errors[0]["row"] == 3
    assert "KHONG-TON-TAI" in errors[0]["message"]

    after = client.get("/api/enrollments", headers=off_h).json()["total"]
    assert after == before
