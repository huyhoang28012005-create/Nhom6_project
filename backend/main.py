from __future__ import annotations

import os
from datetime import datetime, time, timezone
from io import BytesIO
from typing import Optional

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from allocation import (
    Booking,
    Room as RoomDTO,
    SessionRequest,
    ViolationCode,
    parse_equipment,
    validate_assignment,
)
from allocation_router import allocation_router
from auth import (
    ROLE_ADMIN,
    ROLE_OFFICER,
    User,
    auth_router,
    require_role,
)
from database import Base, SessionLocal, engine, get_db, lock_row_for_update
from excel_service import read_timetable_excel
from teacher_timetable_service import (
    TEACHER_TEMPLATE_PATH,
    read_teacher_timetable_excel,
    render_teacher_timetable_export,
)
from models import CatalogHistory, CourseClass, ExportHistory, Notification, Room, RoomBooking, RoomChangeRequest, TimetableSession
from room_import_service import read_room_catalog_excel
from ops_router import (
    WEEKDAY_LABELS,
    check_timetable_room_booking_conflict,
    ops_router,
    seed_demo_dataset,
)
from schemas import (
    CourseClassCreate,
    CourseClassResponse,
    RoomCreate,
    RoomResponse,
    TimetableSessionCreate,
    TimetableSessionResponse,
)


def _ensure_sqlite_migrations() -> None:
    """Đảm bảo CSDL SQLite cũ tự bổ sung cột mới mà không làm mất dữ liệu."""
    Base.metadata.create_all(bind=engine)
    if "rooms" in inspect(engine).get_table_names():
        room_columns = {
            column["name"]
            for column in inspect(engine).get_columns("rooms")
        }
        if "room_number" not in room_columns:
            with engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE rooms ADD COLUMN room_number INTEGER")
                )
    for table_name in ("course_classes", "timetable_sessions"):
        if table_name in inspect(engine).get_table_names():
            column_names = {column["name"] for column in inspect(engine).get_columns(table_name)}
            if "teacher_metadata" not in column_names:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN teacher_metadata TEXT"))
    if "timetable_sessions" in inspect(engine).get_table_names():
        ts_cols = {column["name"] for column in inspect(engine).get_columns("timetable_sessions")}
        with engine.begin() as connection:
            if "is_published" not in ts_cols:
                # Giữ các lịch đã tồn tại trên DB cũ ở trạng thái Chính thức khi nâng cấp.
                connection.execute(text("ALTER TABLE timetable_sessions ADD COLUMN is_published BOOLEAN NOT NULL DEFAULT 1"))
            if "published_at" not in ts_cols:
                connection.execute(text("ALTER TABLE timetable_sessions ADD COLUMN published_at DATETIME"))
    inspector = inspect(engine)
    if "course_classes" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("course_classes")}
        if "lecturer" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE course_classes ADD COLUMN lecturer VARCHAR(100)"))
    if "users" in inspector.get_table_names():
        u_cols = {c["name"] for c in inspector.get_columns("users")}
        with engine.begin() as conn:
            if "student_code" not in u_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN student_code VARCHAR(30)"))
            if "department" not in u_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN department VARCHAR(100)"))
        with engine.connect() as conn:
            for column in ("email", "student_code"):
                duplicate_groups = conn.execute(
                    text(
                        f"""
                        SELECT COUNT(*) FROM (
                            SELECT lower(trim({column}))
                            FROM users
                            WHERE {column} IS NOT NULL AND trim({column}) <> ''
                            GROUP BY lower(trim({column}))
                            HAVING COUNT(*) > 1
                        )
                        """
                    )
                ).scalar()
                if duplicate_groups:
                    raise RuntimeError(
                        f"Cannot apply unique {column} index: existing users contain "
                        f"{duplicate_groups} duplicate group(s); resolve them before startup."
                    )
        if engine.dialect.name in {"sqlite", "postgresql"}:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_ci "
                        "ON users (lower(trim(email))) "
                        "WHERE email IS NOT NULL AND trim(email) <> ''"
                    )
                )
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_student_code_ci "
                        "ON users (lower(trim(student_code))) "
                        "WHERE student_code IS NOT NULL AND trim(student_code) <> ''"
                    )
                )
        else:
            for index in User.__table__.indexes:
                if index.name in {"uq_users_email_ci", "uq_users_student_code_ci"}:
                    index.create(bind=engine, checkfirst=True)


_ensure_sqlite_migrations()

is_local = os.getenv("ENVIRONMENT", "production").strip().lower() in {"development", "test"}
if is_local and os.getenv("AUTO_SEED", "false").strip().lower() == "true":
    with SessionLocal() as _startup_db:
        seed_demo_dataset(_startup_db, reset=False)


app = FastAPI(
    title="CAMS - Classroom Allocation Management System",
    description="Hệ thống Quản lý Phòng học, Xếp thời khóa biểu Tự động & Phân quyền RBAC (Nhóm 6)",
    version="1.0.0",
)

# Cấu hình CORS hỗ trợ cả Local (Vite 5173 / Figma Make 8443) và Production (Vercel / Render)
raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:8443,http://localhost:3000" if is_local else "",
)
cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+" if is_local else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(allocation_router)
app.include_router(ops_router)


@app.get("/")
def read_root():
    return {
        "message": "CAMS Backend is running",
        "version": "1.0.0",
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}


# ==========================================
# HÀM KIỂM TRA RÀNGNG BUỘC DÙNG CHUNG
# ==========================================

def _find_lecturer_schedule_conflict(
    db: Session,
    course_class: CourseClass,
    weekday: int,
    start_time: time,
    end_time: time,
    ignore_session_id: Optional[int] = None,
) -> Optional[str]:
    """Kiểm tra giảng viên có lịch dạy trùng giờ, kể cả buổi chưa có phòng."""

    lecturer = (course_class.lecturer or "").strip()
    if not lecturer:
        return None

    query = (
        db.query(TimetableSession, CourseClass)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .filter(
            TimetableSession.weekday == weekday,
            TimetableSession.start_time < end_time,
            TimetableSession.end_time > start_time,
        )
    )

    if ignore_session_id is not None:
        query = query.filter(TimetableSession.id != ignore_session_id)

    for existing_session, existing_class in query.all():
        existing_lecturer = (existing_class.lecturer or "").strip()

        if (
            existing_lecturer
            and existing_lecturer.casefold() == lecturer.casefold()
        ):
            return (
                f"Giảng viên {lecturer} đã có lịch trùng giờ "
                f"với lớp {existing_class.class_code}"
            )

    return None
def _validate_session_placement(
    db: Session,
    course_class: CourseClass,
    weekday: int,
    start_time: time,
    end_time: time,
    room_id: Optional[int],
    ignore_session_id: Optional[int] = None,
) -> Optional[Room]:
        # 1. Kiểm tra chính lớp học phần đó không bị trùng giờ
    class_conflict_q = db.query(TimetableSession).filter(
        TimetableSession.class_id == course_class.id,
        TimetableSession.weekday == weekday,
        TimetableSession.start_time < end_time,
        TimetableSession.end_time > start_time,
    )

    if ignore_session_id is not None:
        class_conflict_q = class_conflict_q.filter(
            TimetableSession.id != ignore_session_id
        )

    if class_conflict_q.first() is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Lớp {course_class.class_code} đã có lịch học trùng vào khung giờ này",
        )

    # 2. Kiểm tra giảng viên có bị trùng lịch không
    lecturer_conflict = _find_lecturer_schedule_conflict(
        db=db,
        course_class=course_class,
        weekday=weekday,
        start_time=start_time,
        end_time=end_time,
        ignore_session_id=ignore_session_id,
    )

    if lecturer_conflict:
        raise HTTPException(
            status_code=409,
            detail=lecturer_conflict,
        )
    if room_id is None:
        return None

    room = lock_row_for_update(db, Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")

    check_timetable_room_booking_conflict(
        db, room.id, weekday, start_time, end_time
    )

    booked_rows = (
        db.query(TimetableSession, CourseClass)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .filter(TimetableSession.room_id.isnot(None))
        .all()
    )
    bookings = [
        Booking(s.id, s.room_id, s.weekday, s.start_time, s.end_time, c.lecturer)
        for s, c in booked_rows
    ]
    req = SessionRequest(
        session_id=ignore_session_id or 0,
        class_code=course_class.class_code,
        course_name=course_class.course_name,
        student_count=course_class.student_count,
        weekday=weekday,
        start_time=start_time,
        end_time=end_time,
        required_room_type=course_class.required_room_type,
        required_equipment=parse_equipment(course_class.required_equipment),
        lecturer=course_class.lecturer,
    )
    room_dto = RoomDTO(
        room.id,
        room.room_code,
        room.capacity,
        room.room_type,
        parse_equipment(room.equipment),
    )

    violations = validate_assignment(req, room_dto, bookings, ignore_session_id=ignore_session_id)
    if violations:
        # BR-01 (Trùng phòng / Trùng giảng viên / Dữ liệu sai): Luôn chặn cứng 409
        hard_codes = {
            ViolationCode.ROOM_TIME_CONFLICT,
            ViolationCode.LECTURER_TIME_CONFLICT,
            ViolationCode.INVALID_DATA,
        }
        hard_v = [v for v in violations if v.code in hard_codes]
        if hard_v:
            # Nếu trùng phòng, nêu rõ mã lớp đang chiếm phòng theo đúng chuẩn OFF-05 / BR-01
            if hard_v[0].code == ViolationCode.ROOM_TIME_CONFLICT:
                occupying = next(
                    (
                        c.class_code
                        for s, c in booked_rows
                        if s.id != ignore_session_id
                        and s.room_id == room.id
                        and s.weekday == weekday
                        and s.start_time < end_time
                        and s.end_time > start_time
                    ),
                    None,
                )
                if occupying:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Xung đột: Phòng {room.room_code} đã được gán cho lớp {occupying} "
                            f"vào {WEEKDAY_LABELS.get(weekday, f'Thứ {weekday + 1}')} "
                            f"({start_time.strftime('%H:%M')}–{end_time.strftime('%H:%M')})"
                        ),
                    )
            raise HTTPException(status_code=409, detail=hard_v[0].message)

        raise HTTPException(status_code=409, detail=violations[0].message)

    return room


# ==========================================
# API QUẢN LÝ PHÒNG HỌC (ADM-02)
# ==========================================

@app.get("/api/rooms", response_model=list[RoomResponse])
def get_rooms(db: Session = Depends(get_db)):
    return db.query(Room).order_by(Room.room_code).all()


@app.post("/api/rooms/import", status_code=status.HTTP_201_CREATED)
async def import_room_catalog(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ danh sách phòng định dạng .xlsx")

    contents = await file.read(5 * 1024 * 1024 + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="File tải lên đang trống")
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File vượt quá giới hạn 5 MB")

    result = read_room_catalog_excel(contents)
    if result["errors"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Danh sách phòng có dữ liệu không hợp lệ",
                "errors": result["errors"],
            },
        )

    room_codes = [row["room_code"] for row in result["rows"]]

    existing_codes = {
        code.casefold()
        for (code,) in db.query(Room.room_code).filter(Room.room_code.in_(room_codes)).all()
    }

    # Chỉ kiểm tra sức chứa đối với những phòng thực sự cần nhập mới.
    new_room_rows = [
        row
        for row in result["rows"]
        if row["room_code"].casefold() not in existing_codes
    ]

    missing_capacity = [
        {
            "row": row["source_row"],
            "message": f"Phòng {row['room_code']} chưa có Sức chứa. Vui lòng bổ sung số chỗ hợp lệ.",
        }
        for row in new_room_rows
        if row.get("capacity") is None
    ]

    if missing_capacity:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Không thể nhập danh sách phòng vì thiếu thông tin sức chứa.",
                "errors": missing_capacity,
            },
        )

    new_rooms = [
        Room(
            room_code=row["room_code"],
            room_number=row["room_number"],
            building=row["building"],
            floor=row["floor"],
            room_type=row["room_type"],
            notes=row["notes"],
            capacity=row["capacity"],
            equipment=row.get("equipment"),
        )
        for row in new_room_rows
    ]

    skipped_count = len(result["rows"]) - len(new_rooms)

    from_file_cap = sum(
        1 for row in new_room_rows if row.get("capacity") is not None
    )

    from_file_eq = sum(
        1 for row in new_room_rows if row.get("equipment")
    )

    try:
        db.add_all(new_rooms)
        db.add(
            CatalogHistory(
                entity_type="ROOM",
                action="IMPORT",
                target_code=file.filename or "rooms.xlsx",
                summary=(
                    f"Đã nhập {len(new_rooms)} phòng "
                    f"({from_file_cap} có sức chứa từ file, "
                    f"{from_file_eq} có thiết bị); "
                    f"bỏ qua {skipped_count} mã đã có"
                ),
                actor_name=current_user.full_name,
                actor_role=current_user.role,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Mã phòng bị trùng hoặc dữ liệu vi phạm ràng buộc")

    return {
        "message": "Đã nhập danh sách phòng",
        "imported_count": len(new_rooms),
        "skipped_count": skipped_count,
    }


@app.get("/api/rooms/{room_id}", response_model=RoomResponse)
def get_room(room_id: int, db: Session = Depends(get_db)):
    room = db.query(Room).filter(Room.id == room_id).first()
    if room is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")
    return room


@app.post(
    "/api/rooms",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_room(
    room_data: RoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    room = Room(**room_data.model_dump())
    db.add(room)
    db.add(
        CatalogHistory(
            entity_type="ROOM",
            action="CREATE",
            target_code=room.room_code,
            summary=f"{room.building} · {room.capacity} chỗ · {room.room_type}",
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )

    try:
        db.commit()
        db.refresh(room)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Mã phòng bị trùng hoặc dữ liệu vi phạm ràng buộc",
        )

    return room


@app.put("/api/rooms/{room_id}", response_model=RoomResponse)
def update_room(
    room_id: int,
    room_data: RoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    room = lock_row_for_update(db, Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")

    scheduled_classes = (
        db.query(CourseClass)
        .join(TimetableSession, TimetableSession.class_id == CourseClass.id)
        .filter(TimetableSession.room_id == room_id)
        .all()
    )
    new_equipment = parse_equipment(room_data.equipment)
    for course in scheduled_classes:
        if course.student_count > room_data.capacity:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Sức chứa mới nhỏ hơn sĩ số lớp {course.class_code} "
                    f"({course.student_count} người)"
                ),
            )
        if course.required_room_type != room_data.room_type:
            raise HTTPException(
                status_code=409,
                detail=f"Loại phòng mới không đáp ứng lớp {course.class_code}",
            )
        missing_equipment = parse_equipment(course.required_equipment) - new_equipment
        if missing_equipment:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Thiết bị mới thiếu yêu cầu của lớp {course.class_code}: "
                    f"{', '.join(sorted(missing_equipment))}"
                ),
            )

    oversized_booking = db.query(RoomBooking).filter(
        RoomBooking.room_id == room_id,
        RoomBooking.status.in_(["PENDING", "APPROVED"]),
        RoomBooking.attendee_count > room_data.capacity,
    ).first()
    if oversized_booking:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Sức chứa mới nhỏ hơn số người của yêu cầu đặt phòng "
                f"#{oversized_booking.id} ({oversized_booking.attendee_count} người)"
            ),
        )

    old_summary = f"{room.room_code} ({room.capacity} chỗ, {room.room_type})"
    for field, value in room_data.model_dump().items():
        setattr(room, field, value)

    db.add(
        CatalogHistory(
            entity_type="ROOM",
            action="UPDATE",
            target_code=room.room_code,
            summary=f"{old_summary} → {room.room_code} ({room.capacity} chỗ, {room.room_type})",
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )

    try:
        db.commit()
        db.refresh(room)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Mã phòng bị trùng hoặc dữ liệu vi phạm ràng buộc",
        )

    return room


@app.delete("/api/rooms/{room_id}")
def delete_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    room = db.query(Room).filter(Room.id == room_id).first()
    if room is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")

    existing_session = (
        db.query(TimetableSession)
        .filter(TimetableSession.room_id == room_id)
        .first()
    )
    if existing_session is not None:
        raise HTTPException(
            status_code=409,
            detail="Không thể xóa phòng học đang có lịch trong thời khóa biểu",
        )

    code = room.room_code
    summary = f"{room.building} · {room.capacity} chỗ · {room.room_type}"
    db.delete(room)
    db.add(
        CatalogHistory(
            entity_type="ROOM",
            action="DELETE",
            target_code=code,
            summary=summary,
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )
    db.commit()

    return {"message": "Đã xóa phòng học thành công"}


class RoomBulkDeleteRequest(BaseModel):
    room_ids: list[int] = Field(min_length=1, max_length=1000)


@app.post("/api/rooms/bulk-delete", summary="Xóa nhiều phòng học đã chọn (bỏ qua phòng đang có lịch)")
def bulk_delete_rooms(
    body: RoomBulkDeleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    unique_ids = list(dict.fromkeys(body.room_ids))
    rooms = db.query(Room).filter(Room.id.in_(unique_ids)).all()
    if not rooms:
        return {
            "deleted_count": 0,
            "deleted_codes": [],
            "blocked_codes": [],
            "message": "Không tìm thấy phòng học nào để xóa",
        }

    scheduled_room_ids = {
        row[0]
        for row in db.query(TimetableSession.room_id)
        .filter(TimetableSession.room_id.in_([r.id for r in rooms]))
        .distinct()
        .all()
    }

    deleted_codes: list[str] = []
    blocked_codes: list[str] = []
    for room in rooms:
        if room.id in scheduled_room_ids:
            blocked_codes.append(room.room_code)
            continue
        code = room.room_code
        summary = f"{room.building} · {room.capacity} chỗ · {room.room_type}"
        db.delete(room)
        db.add(
            CatalogHistory(
                entity_type="ROOM",
                action="DELETE",
                target_code=code,
                summary=summary,
                actor_name=current_user.full_name,
                actor_role=current_user.role,
            )
        )
        deleted_codes.append(code)

    db.commit()
    return {
        "deleted_count": len(deleted_codes),
        "deleted_codes": deleted_codes,
        "blocked_codes": blocked_codes,
        "message": (
            f"Đã xóa {len(deleted_codes)} phòng học"
            + (
                f"; bỏ qua {len(blocked_codes)} phòng đang có lịch: {', '.join(blocked_codes[:5])}"
                + ("…" if len(blocked_codes) > 5 else "")
                if blocked_codes
                else ""
            )
        ),
    }


# ==========================================
# API QUẢN LÝ LỚP HỌC PHẦN
# ==========================================

@app.get("/api/classes", response_model=list[CourseClassResponse])
def get_classes(db: Session = Depends(get_db)):
    return db.query(CourseClass).order_by(CourseClass.class_code).all()


@app.get("/api/classes/{class_id}", response_model=CourseClassResponse)
def get_class(class_id: int, db: Session = Depends(get_db)):
    course_class = db.query(CourseClass).filter(CourseClass.id == class_id).first()
    if course_class is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học phần")
    return course_class


@app.post(
    "/api/classes",
    response_model=CourseClassResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_class(
    class_data: CourseClassCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    course_class = CourseClass(**class_data.model_dump())
    db.add(course_class)
    db.add(
        CatalogHistory(
            entity_type="CLASS",
            action="CREATE",
            target_code=course_class.class_code,
            summary=f"{course_class.course_name} · {course_class.student_count} SV · {course_class.required_room_type}",
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )

    try:
        db.commit()
        db.refresh(course_class)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Mã lớp học phần đã tồn tại hoặc dữ liệu vi phạm ràng buộc",
        )

    return course_class


@app.put("/api/classes/{class_id}", response_model=CourseClassResponse)
def update_class(
    class_id: int,
    class_data: CourseClassCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    course_class = db.query(CourseClass).filter(CourseClass.id == class_id).first()
    if course_class is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học phần")

    old_summary = f"{course_class.course_name} ({course_class.student_count} SV, {course_class.required_room_type})"
    for field, value in class_data.model_dump().items():
        setattr(course_class, field, value)

    scheduled_sessions = db.query(TimetableSession).filter_by(class_id=class_id).all()
    for session in scheduled_sessions:
        try:
            _validate_session_placement(
                db=db,
                course_class=course_class,
                weekday=session.weekday,
                start_time=session.start_time,
                end_time=session.end_time,
                room_id=session.room_id,
                ignore_session_id=session.id,
            )
        except HTTPException as exc:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Không thể cập nhật lớp vì lịch hiện tại không còn hợp lệ: {exc.detail}",
            )

    db.add(
        CatalogHistory(
            entity_type="CLASS",
            action="UPDATE",
            target_code=course_class.class_code,
            summary=f"{old_summary} → {course_class.course_name} ({course_class.student_count} SV, {course_class.required_room_type})",
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )

    try:
        db.commit()
        db.refresh(course_class)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Mã lớp học phần bị trùng hoặc dữ liệu vi phạm ràng buộc",
        )

    return course_class


@app.delete("/api/classes/{class_id}")
def delete_class(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    course_class = db.query(CourseClass).filter(CourseClass.id == class_id).first()
    if course_class is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học phần")

    existing_session = (
        db.query(TimetableSession)
        .filter(TimetableSession.class_id == class_id)
        .first()
    )
    if existing_session is not None:
        raise HTTPException(
            status_code=409,
            detail="Không thể xóa lớp học phần đang có thời khóa biểu",
        )

    code = course_class.class_code
    summary = f"{course_class.course_name} · {course_class.student_count} SV"
    db.delete(course_class)
    db.add(
        CatalogHistory(
            entity_type="CLASS",
            action="DELETE",
            target_code=code,
            summary=summary,
            actor_name=current_user.full_name,
            actor_role=current_user.role,
        )
    )
    db.commit()

    return {"message": "Đã xóa lớp học phần thành công"}


@app.get("/api/catalog/history", summary="Lịch sử thêm, sửa, xóa Phòng học & Lớp học phần")
def list_catalog_history(
    entity_type: Optional[str] = Query(default=None, pattern="^(ROOM|CLASS)$"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    query = db.query(CatalogHistory)
    if entity_type:
        query = query.filter(CatalogHistory.entity_type == entity_type)
    rows = query.order_by(CatalogHistory.created_at.desc(), CatalogHistory.id.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "entity_type": r.entity_type,
            "action": r.action,
            "target_code": r.target_code,
            "summary": r.summary or "",
            "actor_name": r.actor_name,
            "actor_role": r.actor_role,
            "created_at": r.created_at.strftime("%d/%m/%Y %H:%M:%S") if r.created_at else "",
        }
        for r in rows
    ]


# ==========================================
# API QUẢN LÝ THỜI KHÓA BIỂU & ĐIỀU CHỈNH PHÒNG (OFF-04, OFF-05, OFF-06)
# ==========================================

@app.get(
    "/api/timetable/sessions",
    response_model=list[TimetableSessionResponse],
)
def get_timetable_sessions(db: Session = Depends(get_db)):
    return (
        db.query(TimetableSession)
        .order_by(TimetableSession.weekday, TimetableSession.start_time)
        .all()
    )


@app.get(
    "/api/timetable/sessions/{session_id}",
    response_model=TimetableSessionResponse,
)
def get_timetable_session(session_id: int, db: Session = Depends(get_db)):
    session = db.query(TimetableSession).filter(TimetableSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy buổi học")
    return session


@app.post(
    "/api/timetable/sessions",
    response_model=TimetableSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_timetable_session(
    session_data: TimetableSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    course_class = db.query(CourseClass).filter(CourseClass.id == session_data.class_id).first()
    if course_class is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học phần")

    room = _validate_session_placement(
        db=db,
        course_class=course_class,
        weekday=session_data.weekday,
        start_time=session_data.start_time,
        end_time=session_data.end_time,
        room_id=session_data.room_id,
    )

    session = TimetableSession(**session_data.model_dump(), is_published=False)
    db.add(session)

    try:
        db.commit()
        db.refresh(session)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Dữ liệu buổi học vi phạm ràng buộc database")

    return session


@app.put(
    "/api/timetable/sessions/{session_id}",
    response_model=TimetableSessionResponse,
)
def update_timetable_session(
    session_id: int,
    session_data: TimetableSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    session = db.query(TimetableSession).filter(TimetableSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy buổi học")

    course_class = db.query(CourseClass).filter(CourseClass.id == session_data.class_id).first()
    if course_class is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học phần")

    old_room = db.query(Room).filter(Room.id == session.room_id).first() if session.room_id else None

    new_room = _validate_session_placement(
        db=db,
        course_class=course_class,
        weekday=session_data.weekday,
        start_time=session_data.start_time,
        end_time=session_data.end_time,
        room_id=session_data.room_id,
        ignore_session_id=session_id,
    )

    old_code = old_room.room_code if old_room else "Chờ xếp phòng"
    new_code = new_room.room_code if new_room else "Chờ xếp phòng"

    for field, value in session_data.model_dump().items():
        setattr(session, field, value)

    try:
        if old_code != new_code and new_room and session.is_published:
            db.add(
                Notification(
                    target_role=None,
                    category="Đổi phòng",
                    tone="b",
                    message=(
                        f"Lớp {course_class.course_name} ({course_class.class_code}) được cập nhật phòng: "
                        f"{old_code} -> {new_code} ({WEEKDAY_LABELS.get(session.weekday, '')})."
                    ),
                )
            )
        db.commit()
        db.refresh(session)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Dữ liệu buổi học vi phạm ràng buộc database")

    return session


@app.delete("/api/timetable/sessions/{session_id}")
def delete_timetable_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    session = db.query(TimetableSession).filter(TimetableSession.id == session_id).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy buổi học")

    db.query(RoomChangeRequest).filter(RoomChangeRequest.session_id == session_id).delete(
        synchronize_session=False
    )
    db.delete(session)
    db.commit()
    return {"message": "Đã xóa buổi học thành công"}


class TimetableSessionBulkDeleteRequest(BaseModel):
    session_ids: list[int] = Field(min_length=1, max_length=2000)


@app.post(
    "/api/timetable/sessions/bulk-delete",
    summary="Xóa nhiều buổi học đã chọn khỏi thời khóa biểu (không xóa phòng hay lớp học phần)",
)
def bulk_delete_timetable_sessions(
    body: TimetableSessionBulkDeleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    unique_ids = list(dict.fromkeys(body.session_ids))
    sessions_to_delete = (
        db.query(TimetableSession)
        .filter(TimetableSession.id.in_(unique_ids))
        .all()
    )
    if not sessions_to_delete:
        return {
            "deleted_count": 0,
            "deleted_ids": [],
            "deleted_published_count": 0,
            "deleted_draft_count": 0,
            "message": "Không tìm thấy buổi học nào để xóa",
        }

    found_ids = [s.id for s in sessions_to_delete]
    deleted_published_count = sum(1 for s in sessions_to_delete if s.is_published)
    deleted_draft_count = len(sessions_to_delete) - deleted_published_count

    db.query(RoomChangeRequest).filter(
        RoomChangeRequest.session_id.in_(found_ids)
    ).delete(synchronize_session=False)
    db.query(TimetableSession).filter(
        TimetableSession.id.in_(found_ids)
    ).delete(synchronize_session=False)
    db.commit()

    details: list[str] = []
    if deleted_draft_count:
        details.append(f"{deleted_draft_count} bản nháp")
    if deleted_published_count:
        details.append(f"{deleted_published_count} buổi chính thức")

    return {
        "deleted_count": len(found_ids),
        "deleted_ids": found_ids,
        "deleted_published_count": deleted_published_count,
        "deleted_draft_count": deleted_draft_count,
        "message": (
            f"Đã xóa {len(found_ids)} buổi học"
            + (f" ({', '.join(details)})" if details else "")
        ),
    }


# ==========================================
# TẢI FILE MẪU & IMPORT EXCEL / CSV (OFF-01)
# ==========================================

@app.get("/api/timetable/template", response_class=StreamingResponse, summary="Tải template thời khóa biểu của giảng viên")
def download_timetable_template():
    if not TEACHER_TEMPLATE_PATH.exists():
        raise HTTPException(status_code=500, detail="Chưa cài đặt file template thời khóa biểu của giảng viên")
    return StreamingResponse(
        BytesIO(TEACHER_TEMPLATE_PATH.read_bytes()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="CAMS_teacher_timetable_template.xlsx"'},
    )


@app.post(
    "/api/timetable/import",
    status_code=status.HTTP_201_CREATED,
)
async def import_timetable_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file thời khóa biểu định dạng .xlsx hoặc .csv",
        )

    contents = await file.read(5 * 1024 * 1024 + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="File tải lên đang trống")
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File vượt quá giới hạn 5 MB")

    result = read_teacher_timetable_excel(contents, filename=file.filename, db=db)
    if result is None:
        # Giữ tương thích với file Excel/CSV theo template CAMS cũ.
        result = read_timetable_excel(contents, filename=file.filename)

    if result["errors"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "File thời khóa biểu có dữ liệu không hợp lệ",
                "errors": result["errors"],
            },
        )

    if not result["rows"]:
        raise HTTPException(status_code=422, detail="File không có dữ liệu thời khóa biểu")

    sessions_to_create: list[TimetableSession] = []
    created_classes_cache: dict[str, CourseClass] = {}
    batch_lecturers: list[tuple[int, time, time, str, str]] = []
    errors: list[dict] = []


    for row_number, row in enumerate(result["rows"], start=2):
        row_number = row.get("_source_row", row_number)
        course_class: Optional[CourseClass] = None
        c_code = row.get("class_code")
        c_name = row.get("course_name")

        if c_code:
            course_class = created_classes_cache.get(c_code) or (
                db.query(CourseClass).filter(CourseClass.class_code == c_code).first()
            )
            if course_class is None:
                # Tự động tạo lớp học phần nếu file Excel thô cung cấp đủ thông tin (OFF-01)
                course_class = CourseClass(
                    class_code=c_code,
                    course_name=c_name or c_code,
                    lecturer=row.get("lecturer"),
                    student_count=row.get("student_count") or 40,
                    required_room_type=row.get("required_room_type") or "classroom",
                    required_equipment=row.get("required_equipment"),
                    teacher_metadata=row.get("_teacher_class_metadata_json"),
                )
                db.add(course_class)
                db.flush()
                created_classes_cache[c_code] = course_class
            else:
                if row.get("lecturer") and not course_class.lecturer:
                    course_class.lecturer = row["lecturer"]
        elif c_name:
            matched_classes = db.query(CourseClass).filter(CourseClass.course_name == c_name).all()
            if len(matched_classes) == 0:
                errors.append({"row": row_number, "message": f"Không tìm thấy môn học {c_name}"})
                continue
            if len(matched_classes) > 1:
                errors.append(
                    {
                        "row": row_number,
                        "message": f"Tên môn học {c_name} khớp với nhiều lớp học phần. Cần bổ sung cột class_code.",
                    }
                )
                continue
            course_class = matched_classes[0]

        assert course_class is not None
        if row.get("_teacher_template"):
            # Đồng bộ thông tin lớp học phần từ mẫu mới.
            course_class.course_name = row["course_name"]
            course_class.student_count = row["student_count"]

            if row.get("lecturer"):
                course_class.lecturer = row["lecturer"]

            # Cập nhật yêu cầu thiết bị nếu file nhập có cung cấp.
            if row.get("required_equipment") is not None:
                course_class.required_equipment = row["required_equipment"]

            course_class.teacher_metadata = row.get("_teacher_class_metadata_json")

        start_time = time.fromisoformat(row["start_time"])
        end_time = time.fromisoformat(row["end_time"])

        batch_class_conflict = any(
            previous.class_id == course_class.id
            and previous.weekday == row["weekday"]
            and previous.start_time < end_time
            and previous.end_time > start_time
            for previous in sessions_to_create
        )
        if batch_class_conflict:
            errors.append(
                {
                    "row": row_number,
                    "message": f"Lớp {course_class.class_code} bị trùng lịch với dòng khác trong file",
                }
            )
            continue

        lecturer = (course_class.lecturer or "").strip()
        batch_lecturer_conflict = any(
            previous_weekday == row["weekday"]
            and previous_start < end_time
            and previous_end > start_time
            and lecturer
            and previous_lecturer.casefold() == lecturer.casefold()
            for previous_weekday, previous_start, previous_end, previous_lecturer, _ in batch_lecturers
        )
        if batch_lecturer_conflict:
            errors.append(
                {
                    "row": row_number,
                    "message": f"Giảng viên {lecturer} bị trùng lịch với một dòng khác trong file",
                }
            )
            continue

        room: Optional[Room] = None
        room_code = row["room_code"]
        if room_code:
            room = db.query(Room).filter(Room.room_code == room_code).first()
            if room is None:
                errors.append({"row": row_number, "message": f"Không tìm thấy phòng {room_code}"})
                continue

            batch_room_conflict = any(
                previous.room_id == room.id
                and previous.weekday == row["weekday"]
                and previous.start_time < end_time
                and previous.end_time > start_time
                for previous in sessions_to_create
            )
            if batch_room_conflict:
                errors.append(
                    {
                        "row": row_number,
                        "message": f"Phòng {room_code} bị trùng lịch với một dòng khác trong file",
                    }
                )
                continue

        try:
            _validate_session_placement(
                db=db,
                course_class=course_class,
                weekday=row["weekday"],
                start_time=start_time,
                end_time=end_time,
                room_id=room.id if room else None,
            )
        except HTTPException as exc:
            errors.append({"row": row_number, "message": exc.detail})
            continue

        pending_session = TimetableSession(
            class_id=course_class.id,
            weekday=row["weekday"],
            start_time=start_time,
            end_time=end_time,
            room_id=room.id if room is not None else None,
            teacher_metadata=row.get("_teacher_session_metadata_json"),
            is_published=False,
        )
        sessions_to_create.append(
            pending_session
        )
        batch_lecturers.append(
            (
                row["weekday"],
                start_time,
                end_time,
                lecturer,
                course_class.class_code,
            )
        )


    if errors:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Có dữ liệu không hợp lệ. Không có buổi học nào được nhập.",
                "errors": errors,
            },
        )

    db.add_all(sessions_to_create)

    try:
        db.commit()
        for session in sessions_to_create:
            db.refresh(session)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Dữ liệu file vi phạm ràng buộc database")

    return {
        "message": "Nhập thời khóa biểu thành công",
        "imported_count": len(sessions_to_create),
        "warnings": result.get("warnings", []),
        "sessions": [
            {
                "id": s.id,
                "class_id": s.class_id,
                "weekday": s.weekday,
                "start_time": s.start_time.strftime("%H:%M:%S"),
                "end_time": s.end_time.strftime("%H:%M:%S"),
                "room_id": s.room_id,
            }
            for s in sessions_to_create
        ],
    }


# ==========================================
# EXPORT THỜI KHÓA BIỂU RA EXCEL / CSV (OFF-08)
# ==========================================

@app.post("/api/timetable/publish", summary="Lưu & công bố các buổi học nháp đã xếp phòng")
def publish_timetable(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    draft_assigned = (
        db.query(TimetableSession)
        .filter(
            TimetableSession.is_published.is_(False),
            TimetableSession.room_id.is_not(None),
        )
        .all()
    )
    draft_unassigned_count = (
        db.query(TimetableSession)
        .filter(
            TimetableSession.is_published.is_(False),
            TimetableSession.room_id.is_(None),
        )
        .count()
    )

    if not draft_assigned:
        return {
            "published_count": 0,
            "draft_unassigned_count": draft_unassigned_count,
            "message": "Không có buổi học nháp nào đã xếp phòng để công bố",
        }

    now = datetime.now(timezone.utc)
    for session in draft_assigned:
        session.is_published = True
        session.published_at = now

    db.add(
        Notification(
            target_role=None,
            category="Công bố TKB",
            tone="g",
            message=(
                f"Phòng Đào tạo vừa công bố thời khóa biểu chính thức "
                f"({len(draft_assigned)} buổi học đã xếp phòng)."
            ),
        )
    )
    db.commit()

    return {
        "published_count": len(draft_assigned),
        "draft_unassigned_count": draft_unassigned_count,
        "published_at": now.strftime("%d/%m/%Y %H:%M"),
        "message": f"Đã công bố chính thức {len(draft_assigned)} buổi học",
    }


@app.get(
    "/api/timetable/export",
    response_class=StreamingResponse,
)
def export_timetable_excel(
    fmt: str = Query(default="xlsx", pattern="^(xlsx|csv)$"),
    building: Optional[str] = Query(default=None),
    weekday: Optional[int] = Query(default=None, ge=1, le=7),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    query = (
        db.query(TimetableSession, CourseClass, Room)
        .join(CourseClass, TimetableSession.class_id == CourseClass.id)
        .outerjoin(Room, TimetableSession.room_id == Room.id)
    )
    normalized_building = building.strip() if building and building != "Tất cả" else None
    if normalized_building:
        query = query.filter(Room.building.ilike(f"%{normalized_building}%"))

    if weekday is not None:
        query = query.filter(TimetableSession.weekday == weekday)

    sessions = query.order_by(TimetableSession.weekday, TimetableSession.start_time).all()
    try:
        payload, media_type, filename = render_teacher_timetable_export(sessions, db, fmt=fmt)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    db.add(
        ExportHistory(
            filename=filename,
            fmt=fmt,
            building_filter=normalized_building,
            weekday_filter=weekday,
            row_count=len(sessions),
            exported_by=current_user.full_name,
            exported_role=current_user.role,
        )
    )
    db.commit()

    return StreamingResponse(
        BytesIO(payload),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/timetable/exports", summary="Lịch sử xuất file Thời khóa biểu")
def list_export_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    rows = (
        db.query(ExportHistory)
        .order_by(ExportHistory.created_at.desc(), ExportHistory.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "fmt": r.fmt,
            "building_filter": r.building_filter or "Tất cả tòa nhà",
            "weekday_label": WEEKDAY_LABELS.get(r.weekday_filter, "Tất cả các ngày") if r.weekday_filter else "Tất cả các ngày",
            "row_count": r.row_count,
            "exported_by": r.exported_by,
            "exported_role": r.exported_role,
            "created_at": r.created_at.strftime("%d/%m/%Y %H:%M:%S") if r.created_at else "",
        }
        for r in rows
    ]
