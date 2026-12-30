"""
CAMS - Module Tích hợp Nghiệp vụ Sprint 2 & Sprint 3 (Đặng Huy Hoàng)
Bao gồm:
- Tra cứu Phòng trống & Tra cứu Thời khóa biểu theo MSSV / Giảng viên / Lớp (STU-01, STU-02, LEC-01, LEC-02)
- Thống kê & Báo cáo hiệu suất khai thác phòng học (Sprint 3 Analytics)
- Đơn xin đổi phòng & Phê duyệt tự động cập nhật TKB (LEC-03, LEC-04, OFF-07)
- Đặt phòng học nhóm, Báo cáo sự cố & Thông báo (STU-03)
- Khởi tạo bộ dữ liệu mẫu chuẩn nghiệm thu (Seed Demo Data)
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timezone
from io import BytesIO
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from allocation import (
    Booking as AllocationBooking,
    Room as RoomDTO,
    SessionRequest,
    parse_equipment,
    times_overlap,
    validate_assignment,
    ViolationCode,
)
from auth import (
    ROLE_ADMIN,
    ROLE_LECTURER,
    ROLE_OFFICER,
    ROLE_STUDENT,
    User,
    ensure_demo_users,
    get_current_user,
    get_optional_user,
    require_role,
)
from database import get_db, lock_row_for_update
from enrollment_import_service import (
    build_enrollment_template_xlsx,
    read_enrollment_file,
)
from excel_service import DEFAULT_SHIFT_TIMES, parse_shift
from models import (
    CourseClass,
    IssueReport,
    Notification,
    NotificationRead,
    Room,
    RoomBooking,
    RoomChangeRequest,
    ShiftConfig,
    StudentEnrollment,
    TimetableSession,
)

ops_router = APIRouter(prefix="/api", tags=["Integration, Lookup & Stats"])


WEEKDAY_LABELS = {
    1: "Thứ 2",
    2: "Thứ 3",
    3: "Thứ 4",
    4: "Thứ 5",
    5: "Thứ 6",
    6: "Thứ 7",
    7: "Chủ nhật",
}

STANDARD_SHIFTS = [
    (1, "Ca 1", "Tiết 1–3", time(7, 0), time(9, 30)),
    (2, "Ca 2", "Tiết 4–6", time(9, 45), time(12, 0)),
    (3, "Ca 3", "Tiết 7–9", time(13, 0), time(15, 30)),
    (4, "Ca 4", "Tiết 10–12", time(15, 45), time(18, 0)),
    (5, "Ca 5", "Tiết 13–15", time(18, 15), time(20, 15)),
    (6, "Ca 6", "Ca tối phụ", time(20, 20), time(21, 50)),
]


def infer_shift_number(start_t: time, end_t: time) -> Optional[int]:
    for num, _, _, s, e in STANDARD_SHIFTS:
        if times_overlap(start_t, end_t, s, e):
            return num
    return None


def ensure_shifts(db: Session) -> None:
    if db.query(ShiftConfig).count() == 0:
        for num, name, periods, s, e in STANDARD_SHIFTS:
            db.add(
                ShiftConfig(
                    shift_number=num,
                    shift_name=name,
                    period_range=periods,
                    start_time=s,
                    end_time=e,
                )
            )
        db.commit()


def serialize_enriched_session(
    s: TimetableSession,
    c: CourseClass,
    r: Optional[Room],
) -> dict[str, Any]:
    shift_no = infer_shift_number(s.start_time, s.end_time)
    overloaded = bool(r and c.student_count > r.capacity)
    wasted = (r.capacity - c.student_count) if (r and r.capacity >= c.student_count) else 0
    return {
        "id": s.id,
        "class_id": c.id,
        "class_code": c.class_code,
        "course_name": c.course_name,
        "lecturer": c.lecturer or "Chưa phân công",
        "student_count": c.student_count,
        "required_room_type": c.required_room_type,
        "required_equipment": c.required_equipment or "",
        "weekday": s.weekday,
        "weekday_label": WEEKDAY_LABELS.get(s.weekday, f"Thứ {s.weekday + 1}"),
        "start_time": s.start_time.strftime("%H:%M:%S"),
        "end_time": s.end_time.strftime("%H:%M:%S"),
        "time_range": f"{s.start_time.strftime('%H:%M')} – {s.end_time.strftime('%H:%M')}",
        "shift": shift_no,
        "shift_label": f"Ca {shift_no}" if shift_no else f"{s.start_time.strftime('%H:%M')}",
        "room_id": r.id if r else None,
        "room_code": r.room_code if r else None,
        "building": r.building if r else None,
        "room_capacity": r.capacity if r else None,
        "room_type": r.room_type if r else None,
        "room_equipment": r.equipment if r else None,
        "status": "OVERLOADED" if overloaded else ("ASSIGNED" if r else "UNASSIGNED"),
        "wasted_seats": wasted,
        "is_published": bool(s.is_published),
        "published_at": s.published_at.strftime("%d/%m/%Y %H:%M") if s.published_at else None,
    }


# ==============================================================================
# 1. API TRA CỨU PHÒNG TRỐNG & THỜI KHÓA BIỂU (STU-01, STU-02, LEC-01, LEC-02)
# ==============================================================================

@ops_router.get("/lookup/available-rooms", summary="Tra cứu danh sách phòng học & trạng thái trống theo ca")
def lookup_available_rooms(
    weekday: int = Query(default=1, ge=1, le=7),
    shift: Optional[int] = Query(default=None, ge=1, le=9),
    start_time: Optional[str] = Query(default=None),
    end_time: Optional[str] = Query(default=None),
    use_date: Optional[str] = Query(default=None),
    building: Optional[str] = Query(default=None),
    min_capacity: int = Query(default=1, ge=1),
    room_type: Optional[str] = Query(default=None),
    equipment: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    only_free: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    selected_date: Optional[date] = None
    if use_date is not None:
        try:
            selected_date = date.fromisoformat(use_date)
        except ValueError:
            raise HTTPException(status_code=422, detail="Ngày tra cứu phải có dạng YYYY-MM-DD")
        if selected_date.isoformat() != use_date or selected_date < date.today():
            raise HTTPException(status_code=422, detail="Ngày tra cứu phải hợp lệ và không ở quá khứ")
        if selected_date.isoweekday() != weekday:
            raise HTTPException(status_code=422, detail="Ngày tra cứu không khớp với thứ đã chọn")

    if start_time is not None or end_time is not None:
        try:
            q_start = time.fromisoformat(start_time or "")
            q_end = time.fromisoformat(end_time or "")
            if q_start.tzinfo or q_end.tzinfo or q_end <= q_start:
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=422, detail="Cần đủ giờ bắt đầu và kết thúc hợp lệ trong cùng ngày")
    elif shift and shift in DEFAULT_SHIFT_TIMES:
        s_str, e_str = DEFAULT_SHIFT_TIMES[shift]
        q_start = time.fromisoformat(s_str)
        q_end = time.fromisoformat(e_str)
    else:
        q_start = time(7, 0)
        q_end = time(9, 30)

    rooms_q = db.query(Room).filter(Room.capacity >= min_capacity)
    if building and building != "Tất cả":
        rooms_q = rooms_q.filter(Room.building.ilike(f"%{building.strip()}%"))
    if room_type and room_type != "Tất cả":
        rooms_q = rooms_q.filter(Room.room_type == room_type.strip())
    if q and q.strip():
        kw = f"%{q.strip()}%"
        rooms_q = rooms_q.filter((Room.room_code.ilike(kw)) | (Room.building.ilike(kw)) | (Room.notes.ilike(kw)))

    rooms = rooms_q.order_by(Room.room_code).all()
    day_sessions = (
        db.query(TimetableSession, CourseClass)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .filter(TimetableSession.weekday == weekday, TimetableSession.room_id.isnot(None))
        .all()
    )
    booking_query = db.query(RoomBooking).filter(
        RoomBooking.status.in_(["PENDING", "APPROVED"])
    )
    if use_date is not None:
        booking_query = booking_query.filter(RoomBooking.use_date == use_date)
    active_bookings_by_room: dict[int, list[tuple[RoomBooking, time, time]]] = {}
    for booking in booking_query.all():
        try:
            booking_date = date.fromisoformat(booking.use_date)
            booking_start, booking_end = map(time.fromisoformat, parse_shift(booking.shift_label))
        except ValueError:
            raise HTTPException(
                status_code=409,
                detail=f"Đơn đặt phòng #{booking.id} có ngày hoặc ca không hợp lệ",
            )
        if booking_date < date.today():
            continue
        if selected_date is None and booking_date.isoweekday() != weekday:
            continue
        active_bookings_by_room.setdefault(booking.room_id, []).append(
            (booking, booking_start, booking_end)
        )

    req_eq = parse_equipment(equipment)
    items: list[dict[str, Any]] = []

    for r in rooms:
        room_eq = parse_equipment(r.equipment)
        if req_eq and not req_eq.issubset(room_eq):
            continue

        r_sessions = [(s, c) for s, c in day_sessions if s.room_id == r.id]
        busy_shifts = [
            number for number, _, _, start, end in STANDARD_SHIFTS
            if any(times_overlap(start, end, s.start_time, s.end_time) for s, _ in r_sessions)
        ]
        occupying = next(
            (
                c.class_code
                for s, c in r_sessions
                if times_overlap(q_start, q_end, s.start_time, s.end_time)
            ),
            None,
        )
        room_bookings = active_bookings_by_room.get(r.id, [])
        occupying_booking = next(
            (
                f"Đơn đặt phòng #{booking.id} ({booking.shift_label})"
                for booking, booking_start, booking_end in room_bookings
                if times_overlap(q_start, q_end, booking_start, booking_end)
            ),
            None,
        )
        busy_shifts.extend(
            number
            for number, _, _, start, end in STANDARD_SHIFTS
            if any(
                times_overlap(start, end, booking_start, booking_end)
                for _, booking_start, booking_end in room_bookings
            )
            and number not in busy_shifts
        )
        is_free = occupying is None and occupying_booking is None
        if only_free and not is_free:
            continue

        items.append(
            {
                "id": r.id,
                "room_code": r.room_code,
                "building": r.building,
                "floor": r.floor,
                "capacity": r.capacity,
                "room_type": r.room_type,
                "equipment": r.equipment or "",
                "equipment_list": sorted(room_eq),
                "notes": r.notes or "",
                "is_available": is_free,
                "occupying_class": occupying,
                "occupying_booking": occupying_booking,
                "busy_shifts": busy_shifts,
                "availability_date": use_date,
                "availability_shift": shift,
            }
        )

    return {
        "weekday": weekday,
        "weekday_label": WEEKDAY_LABELS.get(weekday, ""),
        "use_date": use_date,
        "start_time": q_start.strftime("%H:%M:%S"),
        "end_time": q_end.strftime("%H:%M:%S"),
        "total": len(items),
        "available_count": sum(1 for x in items if x["is_available"]),
        "rooms": items,
    }


@ops_router.get("/lookup/timetable", summary="Tra cứu lịch học theo MSSV, giảng viên, lớp, môn, phòng (STU-01, LEC-01)")
def lookup_timetable(
    student_code: Optional[str] = Query(default=None, description="MSSV để tra cứu lịch cá nhân (STU-01)"),
    lecturer: Optional[str] = Query(default=None),
    class_code: Optional[str] = Query(default=None),
    weekday: Optional[int] = Query(default=None, ge=1, le=7),
    building: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    include_drafts: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    student_info: Optional[dict[str, Any]] = None
    enrolled_class_ids: Optional[set[int]] = None

    if student_code and student_code.strip():
        code_clean = student_code.strip()
        enrollments = (
            db.query(StudentEnrollment)
            .filter(func.lower(StudentEnrollment.student_code) == code_clean.lower())
            .all()
        )
        if enrollments:
            first = enrollments[0]
            student_info = {
                "student_code": first.student_code,
                "student_name": first.student_name,
                "administrative_class": first.administrative_class,
                "department": first.department,
            }
            enrolled_class_ids = {e.class_id for e in enrollments}
        else:
            enrolled_class_ids = set()

    query = (
        db.query(TimetableSession, CourseClass, Room)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .outerjoin(Room, Room.id == TimetableSession.room_id)
    )
    can_view_drafts = bool(
        include_drafts
        and current_user is not None
        and current_user.role in (ROLE_ADMIN, ROLE_OFFICER)
    )
    if not can_view_drafts:
        query = query.filter(TimetableSession.is_published.is_(True))

    if enrolled_class_ids is not None:
        if not enrolled_class_ids:
            return {"student": None, "total": 0, "sessions": []}
        query = query.filter(TimetableSession.class_id.in_(enrolled_class_ids))

    if lecturer and lecturer.strip():
        query = query.filter(CourseClass.lecturer.ilike(f"%{lecturer.strip()}%"))
    if class_code and class_code.strip():
        query = query.filter(CourseClass.class_code.ilike(f"%{class_code.strip()}%"))
    if weekday is not None:
        query = query.filter(TimetableSession.weekday == weekday)
    if building and building != "Tất cả":
        query = query.filter(Room.building.ilike(f"%{building.strip()}%"))
    if q and q.strip():
        kw = f"%{q.strip()}%"
        # Nếu gõ đúng MSSV vào thanh tìm kiếm chung cũng tự nhận diện
        mssv_matches = (
            db.query(StudentEnrollment.class_id)
            .filter(func.lower(StudentEnrollment.student_code) == q.strip().lower())
            .all()
        )
        if mssv_matches:
            cids = [m[0] for m in mssv_matches]
            first_st = db.query(StudentEnrollment).filter(
                func.lower(StudentEnrollment.student_code) == q.strip().lower()
            ).first()
            if first_st:
                student_info = {
                    "student_code": first_st.student_code,
                    "student_name": first_st.student_name,
                    "administrative_class": first_st.administrative_class,
                    "department": first_st.department,
                }
            query = query.filter(TimetableSession.class_id.in_(cids))
        else:
            query = query.filter(
                (CourseClass.class_code.ilike(kw))
                | (CourseClass.course_name.ilike(kw))
                | (CourseClass.lecturer.ilike(kw))
                | (Room.room_code.ilike(kw))
            )

    rows = query.order_by(TimetableSession.weekday, TimetableSession.start_time).all()
    sessions = [serialize_enriched_session(s, c, r) for s, c, r in rows]
    return {
        "student": student_info,
        "total": len(sessions),
        "sessions": sessions,
    }


# ==============================================================================
# 2. API THỐNG KÊ & DASHBOARD HIỆU SUẤT PHÒNG HỌC (SPRINT 3 - TUẦN 5)
# ==============================================================================

@ops_router.get("/stats/overview", summary="Thống kê tổng quan & tỷ lệ khai thác phòng học")
def get_statistics_overview(
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    rooms = db.query(Room).order_by(Room.room_code).all()
    classes = db.query(CourseClass).all()
    session_rows = (
        db.query(TimetableSession, CourseClass, Room)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .outerjoin(Room, Room.id == TimetableSession.room_id)
        .all()
    )

    total_rooms = len(rooms)
    total_classes = len(classes)
    total_sessions = len(session_rows)
    assigned = [(s, c, r) for s, c, r in session_rows if r is not None]
    unassigned_count = total_sessions - len(assigned)
    overloaded_count = sum(1 for _, c, r in assigned if r and c.student_count > r.capacity)
    total_wasted_seats = sum(max(0, r.capacity - c.student_count) for _, c, r in assigned if r)

    # Mỗi phòng có 36 ca tiêu chuẩn/tuần (6 ngày Thứ 2-Thứ 7 × 6 ca/ngày)
    weekly_slots_per_room = 36
    by_room: list[dict[str, Any]] = []
    building_agg: dict[str, dict[str, Any]] = {}

    for r in rooms:
        r_assigned = [(s, c) for s, c, rm in assigned if rm and rm.id == r.id]
        used_slots = len(r_assigned)
        util_pct = round(min(100.0, (used_slots / weekly_slots_per_room) * 100), 1)
        wasted = sum(max(0, r.capacity - c.student_count) for _, c in r_assigned)
        avg_fill = (
            round(sum(min(1.0, c.student_count / r.capacity) for _, c in r_assigned) / used_slots * 100, 1)
            if used_slots > 0
            else 0.0
        )
        by_room.append(
            {
                "room_id": r.id,
                "room_code": r.room_code,
                "building": r.building,
                "room_type": r.room_type,
                "capacity": r.capacity,
                "sessions_count": used_slots,
                "utilization_pct": util_pct,
                "seat_fill_pct": avg_fill,
                "wasted_seats": wasted,
            }
        )

        b = building_agg.setdefault(
            r.building,
            {"building": r.building, "room_count": 0, "sessions_count": 0, "total_capacity": 0},
        )
        b["room_count"] += 1
        b["sessions_count"] += used_slots
        b["total_capacity"] += r.capacity

    by_building = []
    for b in building_agg.values():
        max_slots = b["room_count"] * weekly_slots_per_room
        b["utilization_pct"] = round((b["sessions_count"] / max_slots) * 100, 1) if max_slots else 0.0
        by_building.append(b)

    by_weekday = []
    for wd in range(1, 7):
        wd_total = sum(1 for s, _, _ in session_rows if s.weekday == wd)
        wd_assigned = sum(1 for s, _, r in assigned if s.weekday == wd)
        by_weekday.append(
            {
                "weekday": wd,
                "label": WEEKDAY_LABELS[wd],
                "total_sessions": wd_total,
                "assigned_sessions": wd_assigned,
            }
        )

    pending_changes = db.query(RoomChangeRequest).filter(RoomChangeRequest.status == "PENDING").count()
    pending_bookings = db.query(RoomBooking).filter(RoomBooking.status == "PENDING").count()
    open_issues = db.query(IssueReport).filter(IssueReport.status != "RESOLVED").count()

    avg_util = (
        round((len(assigned) / (total_rooms * weekly_slots_per_room)) * 100, 1)
        if total_rooms > 0
        else 0.0
    )

    return {
        "total_rooms": total_rooms,
        "total_classes": total_classes,
        "total_sessions": total_sessions,
        "assigned_sessions": len(assigned),
        "unassigned_sessions": unassigned_count,
        "assignment_rate": round((len(assigned) / total_sessions) * 100, 1) if total_sessions else 0.0,
        "overloaded_sessions": overloaded_count,
        "total_wasted_seats": total_wasted_seats,
        "average_utilization_pct": avg_util,
        "pending_change_requests": pending_changes,
        "pending_bookings": pending_bookings,
        "open_issues": open_issues,
        "by_room": sorted(by_room, key=lambda x: (-x["sessions_count"], x["room_code"])),
        "by_building": sorted(by_building, key=lambda x: x["building"]),
        "by_weekday": by_weekday,
    }


# ==============================================================================
# 3. ĐƠN XIN ĐỔI PHÒNG CỦA GIẢNG VIÊN & PHÊ DUYỆT (LEC-03, LEC-04, OFF-07)
# ==============================================================================

class ChangeRequestCreate(BaseModel):
    session_id: int = Field(gt=0)
    requested_room_id: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=500)


class ReviewDecision(BaseModel):
    action: str = Field(pattern="^(APPROVE|REJECT)$")
    reject_reason: Optional[str] = None


@ops_router.get("/change-requests", summary="Danh sách đơn xin đổi phòng")
def list_change_requests(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Sinh viên không có chức năng xem đơn đổi phòng.
    # Trả về danh sách rỗng để không làm lỗi Promise.all ở Frontend.
    if current_user.role == ROLE_STUDENT:
        return []

    q = db.query(RoomChangeRequest).order_by(
        RoomChangeRequest.created_at.desc(),
        RoomChangeRequest.id.desc(),
    )

    if current_user.role == ROLE_LECTURER:
        # Giảng viên chỉ xem đơn do tài khoản của mình gửi.
        q = q.filter(
            RoomChangeRequest.requester_username == current_user.username
        )
    elif current_user.role not in (ROLE_ADMIN, ROLE_OFFICER):
        raise HTTPException(
            status_code=403,
            detail="Bạn không có quyền xem danh sách đơn đổi phòng",
        )

    if status_filter and status_filter != "ALL":
        q = q.filter(
            RoomChangeRequest.status == status_filter.upper()
        )

    reqs = q.all()

    rooms_map = {
        r.id: r for r in db.query(Room).all()
    }

    sessions_map = {
        s.id: (s, c)
        for s, c in db.query(TimetableSession, CourseClass)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .all()
    }

    result = []

    for item in reqs:
        sc = sessions_map.get(item.session_id)
        old_r = rooms_map.get(item.old_room_id) if item.old_room_id else None
        new_r = rooms_map.get(item.requested_room_id)
        s_obj, c_obj = sc if sc else (None, None)

        result.append(
            {
                "id": item.id,
                "session_id": item.session_id,
                "class_code": c_obj.class_code if c_obj else f"#{item.session_id}",
                "course_name": c_obj.course_name if c_obj else "",
                "student_count": c_obj.student_count if c_obj else 0,
                "weekday": s_obj.weekday if s_obj else 1,
                "weekday_label": WEEKDAY_LABELS.get(s_obj.weekday, "") if s_obj else "",
                "time_range": (
                    f"{s_obj.start_time.strftime('%H:%M')} – "
                    f"{s_obj.end_time.strftime('%H:%M')}"
                ) if s_obj else "",
                "lecturer_name": item.lecturer_name,
                "old_room_id": item.old_room_id,
                "old_room_code": old_r.room_code if old_r else "Chưa gán",
                "requested_room_id": item.requested_room_id,
                "requested_room_code": new_r.room_code if new_r else "?",
                "requested_room_capacity": new_r.capacity if new_r else 0,
                "reason": item.reason,
                "status": item.status,
                "reject_reason": item.reject_reason,
                "reviewed_by": item.reviewed_by,
                "created_at": (
                    item.created_at.strftime("%d/%m/%Y %H:%M")
                    if item.created_at else ""
                ),
            }
        )

    return result


@ops_router.post(
    "/change-requests",
    status_code=status.HTTP_201_CREATED,
    summary="Giảng viên gửi đơn xin đổi phòng (LEC-03)",
)
def create_change_request(
    body: ChangeRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_LECTURER, ROLE_OFFICER, ROLE_ADMIN])),
):
    session = db.query(TimetableSession).filter(TimetableSession.id == body.session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Không tìm thấy buổi học")
    course = db.query(CourseClass).filter(
        CourseClass.id == session.class_id
    ).first()

    if not course:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy lớp học phần",
        )

    # Giảng viên chỉ được xin đổi phòng cho lớp mình phụ trách.
    if current_user.role == ROLE_LECTURER:
        assigned_lecturer = (course.lecturer or "").strip().casefold()
        requester_name = (current_user.full_name or "").strip().casefold()

        if not assigned_lecturer or assigned_lecturer != requester_name:
            raise HTTPException(
                status_code=403,
                detail="Bạn không được phép xin đổi phòng cho lớp học phần này",
            )

    new_room = db.query(Room).filter(
        Room.id == body.requested_room_id
    ).first()
    if not new_room:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học đề nghị")
    if session.room_id == new_room.id:
        raise HTTPException(status_code=409, detail="Phòng đề nghị trùng với phòng hiện tại của lớp")

    conflict = (
        db.query(TimetableSession)
        .filter(
            TimetableSession.id != session.id,
            TimetableSession.room_id == new_room.id,
            TimetableSession.weekday == session.weekday,
            TimetableSession.start_time < session.end_time,
            TimetableSession.end_time > session.start_time,
        )
        .first()
    )
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=f"Xung đột BR-01: Phòng {new_room.room_code} đã có lịch vào khung giờ này",
        )

    req = RoomChangeRequest(
        session_id=session.id,
        lecturer_name=course.lecturer or current_user.full_name,
        requester_username=current_user.username,
        old_room_id=session.room_id,
        requested_room_id=new_room.id,
        reason=body.reason.strip(),
        status="PENDING",
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return {"message": "Đã gửi đơn xin đổi phòng, đang chờ Phòng Đào tạo xét duyệt", "id": req.id}


@ops_router.post(
    "/change-requests/{req_id}/review",
    summary="Cán bộ Đào tạo duyệt / từ chối đơn đổi phòng (OFF-07)",
)
def review_change_request(
    req_id: int,
    body: ReviewDecision,
    db: Session = Depends(get_db),
    officer: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    req = db.query(RoomChangeRequest).filter(RoomChangeRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn xin đổi phòng")
    new_room = (
        lock_row_for_update(db, Room, req.requested_room_id)
        if body.action == "APPROVE"
        else db.query(Room).filter(Room.id == req.requested_room_id).first()
    )
    # Claim the decision in this transaction; failed validation rolls it back.
    claimed = db.query(RoomChangeRequest).filter_by(id=req_id, status="PENDING").update(
        {RoomChangeRequest.status: "APPROVED" if body.action == "APPROVE" else "REJECTED"}
    )
    if not claimed:
        raise HTTPException(status_code=409, detail="Đơn này đã được xử lý trước đó")

    session = db.query(TimetableSession).filter(TimetableSession.id == req.session_id).first()
    course = db.query(CourseClass).filter(CourseClass.id == session.class_id).first() if session else None
    old_room = db.query(Room).filter(Room.id == req.old_room_id).first() if req.old_room_id else None

    if body.action == "REJECT":
        if not body.reject_reason or not body.reject_reason.strip():
            raise HTTPException(status_code=422, detail="Bắt buộc nhập lý do từ chối đơn (OFF-07)")
        req.reject_reason = body.reject_reason.strip()
        req.reviewed_by = officer.full_name
        req.reviewed_at = datetime.now(timezone.utc)

        db.add(
            Notification(
                target_username=req.requester_username,
                category="Kết quả duyệt",
                tone="r",
                message=(
                    f"Đơn xin đổi phòng lớp {course.class_code if course else ''} sang "
                    f"{new_room.room_code if new_room else ''} đã bị từ chối: {req.reject_reason}"
                ),
            )
        )
        db.commit()
        return {"message": "Đã từ chối đơn đổi phòng", "status": "REJECTED"}

    # APPROVE -> Kiểm tra xung đột bằng bộ validate chung trước khi cập nhật TKB
    if not session or not course or not new_room:
        raise HTTPException(status_code=404, detail="Dữ liệu buổi học hoặc phòng không còn tồn tại")

    all_booked = (
        db.query(TimetableSession, CourseClass)
        .join(CourseClass, CourseClass.id == TimetableSession.class_id)
        .filter(TimetableSession.weekday == session.weekday)
        .all()
    )
    bookings = [
        AllocationBooking(s.id, s.room_id, s.weekday, s.start_time, s.end_time, c.lecturer)
        for s, c in all_booked
    ]
    s_req = SessionRequest(
        session_id=session.id,
        class_code=course.class_code,
        course_name=course.course_name,
        student_count=course.student_count,
        weekday=session.weekday,
        start_time=session.start_time,
        end_time=session.end_time,
        required_room_type=course.required_room_type,
        required_equipment=parse_equipment(course.required_equipment),
        lecturer=course.lecturer,
    )
    r_dto = RoomDTO(
        new_room.id,
        new_room.room_code,
        new_room.capacity,
        new_room.room_type,
        parse_equipment(new_room.equipment),
    )
    violations = validate_assignment(s_req, r_dto, bookings, ignore_session_id=session.id)
    hard_codes = {ViolationCode.ROOM_TIME_CONFLICT, ViolationCode.LECTURER_TIME_CONFLICT, ViolationCode.INVALID_DATA}
    hard_v = [v for v in violations if v.code in hard_codes]
    if hard_v:
        raise HTTPException(status_code=409, detail=hard_v[0].message)
    if violations:
        raise HTTPException(status_code=409, detail=violations[0].message)
    check_timetable_room_booking_conflict(
        db, new_room.id, session.weekday, session.start_time, session.end_time
    )

    old_code = old_room.room_code if old_room else "Chưa gán"
    moved = db.query(TimetableSession).filter_by(id=session.id, room_id=req.old_room_id).update(
        {TimetableSession.room_id: new_room.id}
    )
    if not moved:
        raise HTTPException(status_code=409, detail="Phòng hiện tại đã thay đổi từ khi gửi đơn. Vui lòng kiểm tra lại.")
    req.reviewed_by = officer.full_name
    req.reviewed_at = datetime.now(timezone.utc)

    db.add(
        Notification(
            target_role=None,
            category="Đổi phòng",
            tone="b",
            message=(
                f"Môn {course.course_name} ({course.class_code}) chuyển từ phòng "
                f"{old_code} sang {new_room.room_code} ({WEEKDAY_LABELS.get(session.weekday, '')})."
            ),
        )
    )
    db.commit()
    return {"message": f"Đã duyệt và cập nhật phòng {new_room.room_code}", "status": "APPROVED"}


# ==============================================================================
# 4. ĐẶT PHÒNG HỌC NHÓM, BÁO CÁO SỰ CỐ & THÔNG BÁO (STU-03)
# ==============================================================================

class RoomBookingCreate(BaseModel):
    room_id: int = Field(gt=0)
    use_date: str = Field(min_length=4, max_length=20)
    shift_label: str = Field(min_length=2, max_length=50)
    attendee_count: int = Field(gt=0)
    purpose: str = Field(min_length=10, max_length=500)


class IssueReportCreate(BaseModel):
    room_id: Optional[int] = None
    room_name: str = Field(min_length=1, max_length=100)
    issue_type: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=10, max_length=1000)


class IssueStatusUpdate(BaseModel):
    status: str = Field(pattern="^(RECEIVED|IN_PROGRESS|RESOLVED)$")


@ops_router.get("/bookings", summary="Lịch sử đặt phòng học")
def list_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(RoomBooking, Room).join(
        Room,
        Room.id == RoomBooking.room_id,
    )

    if current_user.role not in (ROLE_ADMIN, ROLE_OFFICER):
        q = q.filter(
            RoomBooking.requester_username == current_user.username
        )

    rows = q.order_by(
        RoomBooking.created_at.desc(),
        RoomBooking.id.desc(),
    ).all()

    return [
        {
            "id": b.id,
            "room_id": r.id,
            "room_code": r.room_code,
            "room_label": f"{r.room_code} ({r.building})",
            "requester_name": b.requester_name,
            "use_date": b.use_date,
            "shift_label": b.shift_label,
            "attendee_count": b.attendee_count,
            "purpose": b.purpose,
            "status": b.status,
        }
        for b, r in rows
    ]


def check_booking_slot(db: Session, room_id: int, use_date: str, shift_label: str, exclude_id: int | None = None):
    try:
        day = date.fromisoformat(use_date)
        start, end = map(time.fromisoformat, parse_shift(shift_label))
    except ValueError:
        raise HTTPException(status_code=422, detail="Ngày sử dụng hoặc ca học không hợp lệ")
    if day.isoformat() != use_date or day < date.today():
        raise HTTPException(status_code=422, detail="Ngày sử dụng phải có dạng YYYY-MM-DD và không ở quá khứ")

    occupied = db.query(TimetableSession.id).filter(
        TimetableSession.room_id == room_id, TimetableSession.weekday == day.isoweekday(),
        TimetableSession.start_time < end, TimetableSession.end_time > start,
    ).first()
    if occupied:
        raise HTTPException(status_code=409, detail="Phòng đã có lịch học trong khung giờ này")

    reservations = db.query(RoomBooking).filter(
        RoomBooking.room_id == room_id, RoomBooking.use_date == use_date,
        RoomBooking.status.in_(["PENDING", "APPROVED"]), RoomBooking.id != exclude_id,
    )
    for reservation in reservations:
        try:
            other_start, other_end = map(time.fromisoformat, parse_shift(reservation.shift_label))
        except ValueError:
            raise HTTPException(status_code=409, detail="Phòng có lượt đặt cùng ngày chưa xác định được giờ")
        if times_overlap(start, end, other_start, other_end):
            raise HTTPException(status_code=409, detail="Phòng đã có lượt đặt trùng giờ")


def check_timetable_room_booking_conflict(
    db: Session,
    room_id: int,
    weekday: int,
    start_time: time,
    end_time: time,
) -> None:
    reservations = db.query(RoomBooking).filter(
        RoomBooking.room_id == room_id,
        RoomBooking.status.in_(["PENDING", "APPROVED"]),
    )
    for reservation in reservations:
        try:
            use_date = date.fromisoformat(reservation.use_date)
            booking_start, booking_end = map(
                time.fromisoformat, parse_shift(reservation.shift_label)
            )
        except ValueError:
            raise HTTPException(
                status_code=409,
                detail="Phòng có lượt đặt chưa xác định được ngày hoặc giờ",
            )
        if use_date < date.today():
            continue
        if (
            use_date.isoweekday() == weekday
            and times_overlap(start_time, end_time, booking_start, booking_end)
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Phòng đã được đặt ngày {use_date.isoformat()} trong khung giờ này",
            )


@ops_router.post("/bookings", status_code=status.HTTP_201_CREATED, summary="Gửi yêu cầu đặt phòng")
def create_booking(
    body: RoomBookingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    room = lock_row_for_update(db, Room, body.room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")
    if body.attendee_count > room.capacity:
        raise HTTPException(
            status_code=409,
            detail=f"Số người ({body.attendee_count}) vượt quá sức chứa phòng {room.room_code} ({room.capacity})",
        )

    check_booking_slot(db, room.id, body.use_date, body.shift_label)

    booking = RoomBooking(
        room_id=room.id,
        requester_username=current_user.username,
        requester_name=current_user.full_name,
        use_date=body.use_date,
        shift_label=body.shift_label,
        attendee_count=body.attendee_count,
        purpose=body.purpose.strip(),
        status="PENDING",
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return {"message": "Đã gửi yêu cầu đặt phòng, chờ duyệt", "id": booking.id}


def finish_pending_booking(db: Session, booking_id: int, new_status: str) -> None:
    # Compare and update in one statement: only the winning request may notify or log.
    updated = db.query(RoomBooking).filter(
        RoomBooking.id == booking_id,
        RoomBooking.status == "PENDING",
    ).update({RoomBooking.status: new_status}, synchronize_session="fetch")
    if not updated:
        raise HTTPException(status_code=409, detail="Yêu cầu không còn ở trạng thái chờ duyệt")


@ops_router.post("/bookings/{booking_id}/cancel", summary="Hủy yêu cầu đặt phòng")
def cancel_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    booking = db.query(RoomBooking).filter(RoomBooking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt đặt phòng")
    if current_user.role not in (ROLE_ADMIN, ROLE_OFFICER) and booking.requester_username != current_user.username:
        raise HTTPException(status_code=403, detail="Bạn không có quyền hủy lượt đặt phòng này")
    lock_row_for_update(db, Room, booking.room_id)
    finish_pending_booking(db, booking.id, "CANCELLED")
    db.commit()
    return {"message": "Đã hủy đặt phòng thành công"}


@ops_router.post("/bookings/{booking_id}/review", summary="Duyệt / Từ chối đặt phòng")
def review_booking(
    booking_id: int,
    body: ReviewDecision,
    db: Session = Depends(get_db),
    officer: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    booking = db.query(RoomBooking).filter(RoomBooking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt đặt phòng")
    room = lock_row_for_update(db, Room, booking.room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng học")
    if body.action == "APPROVE":
        db.refresh(booking)
    finish_pending_booking(db, booking.id, "APPROVED" if body.action == "APPROVE" else "REJECTED")
    if body.action == "APPROVE":
        check_booking_slot(db, booking.room_id, booking.use_date, booking.shift_label, booking.id)
        if booking.attendee_count > room.capacity:
            raise HTTPException(status_code=409, detail="Số người vượt quá sức chứa hiện tại của phòng")
    db.add(
        Notification(
            target_username=booking.requester_username,
            category="Kết quả duyệt",
            tone="g" if booking.status == "APPROVED" else "r",
            message=(
                f"Yêu cầu đặt phòng {room.room_code if room else ''} ngày {booking.use_date} ({booking.shift_label}) "
                f"đã {'được duyệt' if booking.status == 'APPROVED' else 'bị từ chối'}."
            ),
        )
    )
    db.commit()
    return {"message": "Đã cập nhật trạng thái đặt phòng", "status": booking.status}


@ops_router.get("/issues", summary="Danh sách báo cáo sự cố phòng học")
def list_issues(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (
        db.query(IssueReport)
        .order_by(
            IssueReport.created_at.desc(),
            IssueReport.id.desc(),
        )
        .all()
    )

    return [
        {
            "id": x.id,
            "room_id": x.room_id,
            "room_name": x.room_name,
            "reporter_name": x.reporter_name,
            "issue_type": x.issue_type,
            "description": x.description,
            "status": x.status,
            "created_at": (
                x.created_at.strftime("%d/%m/%Y %H:%M")
                if x.created_at else ""
            ),
        }
        for x in rows
    ]


@ops_router.post("/issues", status_code=status.HTTP_201_CREATED, summary="Gửi báo cáo sự cố thiết bị/phòng")
def create_issue(
    body: IssueReportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = IssueReport(
        room_id=body.room_id,
        room_name=body.room_name.strip(),
        reporter_name=current_user.full_name,
        issue_type=body.issue_type.strip(),
        description=body.description.strip(),
        status="RECEIVED",
    )

    db.add(issue)
    db.commit()
    db.refresh(issue)

    return {
        "message": "Đã gửi báo cáo sự cố thành công",
        "id": issue.id,
    }


@ops_router.patch("/issues/{issue_id}", summary="Cập nhật tiến độ xử lý sự cố")
def update_issue_status(
    issue_id: int,
    body: IssueStatusUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    issue = db.query(IssueReport).filter(IssueReport.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo sự cố")
    issue.status = body.status
    db.commit()
    return {"message": "Đã cập nhật trạng thái sự cố", "status": issue.status}


@ops_router.get("/notifications", summary="Xem danh sách thông báo (STU-03, LEC-04)")
def list_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Notification).filter(
        (
            Notification.target_username.is_(None)
            & Notification.target_role.is_(None)
        )
        | (Notification.target_role == current_user.role)
        | (Notification.target_username == current_user.username)
    )

    rows = q.order_by(
        Notification.created_at.desc(),
        Notification.id.desc(),
    ).limit(30).all()

    read_ids = {
        row[0]
        for row in db.query(NotificationRead.notification_id)
        .filter(NotificationRead.user_id == current_user.id)
        .all()
    }

    return [
        {
            "id": n.id,
            "category": n.category,
            "tone": n.tone,
            "message": n.message,
            "is_unread": n.id not in read_ids,
            "created_at": n.created_at.strftime("%d/%m/%Y %H:%M")
            if n.created_at else "",
        }
        for n in rows
    ]


@ops_router.post("/notifications/read-all", summary="Đánh dấu đã đọc tất cả thông báo")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    visible_notifications = db.query(Notification.id).filter(
        (
            Notification.target_username.is_(None)
            & Notification.target_role.is_(None)
        )
        | (Notification.target_role == current_user.role)
        | (Notification.target_username == current_user.username)
    ).all()

    visible_ids = {row[0] for row in visible_notifications}

    existing_read_ids = {
        row[0]
        for row in db.query(NotificationRead.notification_id)
        .filter(
            NotificationRead.user_id == current_user.id,
            NotificationRead.notification_id.in_(visible_ids),
        )
        .all()
    } if visible_ids else set()

    new_reads = [
        NotificationRead(
            notification_id=notification_id,
            user_id=current_user.id,
        )
        for notification_id in visible_ids - existing_read_ids
    ]

    if new_reads:
        db.add_all(new_reads)
        db.commit()

    return {
        "message": "Đã đánh dấu đã đọc",
        "updated": len(new_reads),
    }


# ==============================================================================
# 5. KHỞI TẠO BỘ DỮ LIỆU MẪU CHUẨN NGHIỆM THU SPRINT 2 & SPRINT 3
# ==============================================================================

def seed_demo_dataset(db: Session, reset: bool = False) -> dict[str, Any]:
    ensure_shifts(db)
    ensure_demo_users(db)

    if reset:
        db.query(RoomChangeRequest).delete()
        db.query(RoomBooking).delete()
        db.query(StudentEnrollment).delete()
        db.query(TimetableSession).delete()
        db.query(CourseClass).delete()
        db.query(IssueReport).delete()
        db.query(Room).delete()
        db.commit()

    if db.query(Room).count() > 0:
        return {
            "seeded": False,
            "rooms": db.query(Room).count(),
            "classes": db.query(CourseClass).count(),
            "sessions": db.query(TimetableSession).count(),
        }

    demo_rooms = [
        Room(room_code="A2-305", building="Tòa A2", floor=3, capacity=200, room_type="hall", equipment="Máy chiếu, Điều hòa, Micro, Loa, Wi-Fi, Ổ cắm", notes="Giảng đường bậc thang lớn"),
        Room(room_code="B2-110", building="Tòa B2", floor=1, capacity=120, room_type="hall", equipment="Máy chiếu, Điều hòa, Micro, Loa, Wi-Fi", notes="Giảng đường tiêu chuẩn"),
        Room(room_code="A1-402", building="Tòa A1", floor=4, capacity=70, room_type="classroom", equipment="Máy chiếu, Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng lý thuyết 70 chỗ"),
        Room(room_code="B1-204", building="Tòa B1", floor=2, capacity=60, room_type="classroom", equipment="Máy chiếu, Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng học tiêu chuẩn"),
        Room(room_code="B1-205", building="Tòa B1", floor=2, capacity=50, room_type="classroom", equipment="Máy chiếu, Điều hòa, Wi-Fi", notes="Phòng học tiêu chuẩn"),
        Room(room_code="A1-201", building="Tòa A1", floor=2, capacity=45, room_type="classroom", equipment="Máy chiếu, Điều hòa, Wi-Fi", notes="Phòng học vừa"),
        Room(room_code="A1-202", building="Tòa A1", floor=2, capacity=35, room_type="classroom", equipment="Điều hòa, Wi-Fi", notes="Phòng ngoại ngữ / thảo luận"),
        Room(room_code="C3-101", building="Tòa C3", floor=1, capacity=45, room_type="lab", equipment="Máy tính, Máy chiếu, Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng Lab mạng & lập trình"),
        Room(room_code="C3-102", building="Tòa C3", floor=1, capacity=50, room_type="lab", equipment="Máy tính, Máy chiếu, Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng Lab CSDL & AI"),
        Room(room_code="TV-12", building="Thư viện", floor=2, capacity=15, room_type="group", equipment="Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng học nhóm sinh viên"),
        Room(room_code="TV-301", building="Thư viện", floor=3, capacity=30, room_type="classroom", equipment="Máy chiếu, Điều hòa, Wi-Fi, Ổ cắm", notes="Phòng chuyên đề thư viện"),
    ]
    db.add_all(demo_rooms)
    db.flush()
    rm = {r.room_code: r for r in demo_rooms}

    demo_classes = [
        CourseClass(class_code="INT2211-02", course_name="Cơ sở dữ liệu", lecturer="TS. Nguyễn Văn An", student_count=58, required_room_type="classroom", required_equipment="Máy chiếu, Điều hòa"),
        CourseClass(class_code="MAT1101-05", course_name="Giải tích 2", lecturer="PGS. Trần Thị Mai", student_count=95, required_room_type="hall", required_equipment="Máy chiếu, Micro"),
        CourseClass(class_code="INT3304-01", course_name="Thực hành Mạng máy tính", lecturer="ThS. Lê Hoàng Nam", student_count=40, required_room_type="lab", required_equipment="Máy tính, Máy chiếu"),
        CourseClass(class_code="ENG1001-03", course_name="Tiếng Anh học thuật 1", lecturer="ThS. Phạm Thu Hà", student_count=32, required_room_type="classroom", required_equipment="Điều hòa"),
        CourseClass(class_code="INT3401-01", course_name="Trí tuệ nhân tạo", lecturer="TS. Nguyễn Văn An", student_count=65, required_room_type="classroom", required_equipment="Máy chiếu, Điều hòa"),
        CourseClass(class_code="INT2204-01", course_name="Lập trình hướng đối tượng", lecturer="TS. Vũ Đức Minh", student_count=48, required_room_type="classroom", required_equipment="Máy chiếu"),
        CourseClass(class_code="INT2204-LAB", course_name="Thực hành OOP", lecturer="TS. Vũ Đức Minh", student_count=44, required_room_type="lab", required_equipment="Máy tính, Máy chiếu"),
        CourseClass(class_code="PHY1100-01", course_name="Vật lý đại cương", lecturer="PGS. Hoàng Quốc Bảo", student_count=150, required_room_type="hall", required_equipment="Máy chiếu, Micro, Loa"),
        CourseClass(class_code="INT3110-02", course_name="Đảm bảo chất lượng phần mềm", lecturer="TS. Đỗ Minh Tuấn", student_count=42, required_room_type="classroom", required_equipment="Máy chiếu, Điều hòa"),
        CourseClass(class_code="INT3507-01", course_name="Phát triển ứng dụng Web", lecturer="ThS. Lê Hoàng Nam", student_count=46, required_room_type="lab", required_equipment="Máy tính, Máy chiếu"),
        CourseClass(class_code="STA2001-01", course_name="Xác suất thống kê", lecturer="PGS. Trần Thị Mai", student_count=55, required_room_type="classroom", required_equipment="Máy chiếu"),
        CourseClass(class_code="POL1001-04", course_name="Triết học Mác - Lênin", lecturer="TS. Ngô Thanh Tùng", student_count=180, required_room_type="hall", required_equipment="Máy chiếu, Micro"),
    ]
    db.add_all(demo_classes)
    db.flush()
    cm = {c.class_code: c for c in demo_classes}

    # Một phần buổi học đã có phòng, một phần để trống (room_id=None) để demo Auto Allocation Engine!
    demo_sessions = [
        # Đã gán phòng sẵn (dữ liệu mẫu được công bố để SV/GV tra cứu ngay)
        TimetableSession(class_id=cm["INT2211-02"].id, weekday=1, start_time=time(7, 0), end_time=time(9, 30), room_id=rm["B1-204"].id, is_published=True),
        TimetableSession(class_id=cm["MAT1101-05"].id, weekday=1, start_time=time(9, 45), end_time=time(12, 0), room_id=rm["B2-110"].id, is_published=True),
        TimetableSession(class_id=cm["INT3304-01"].id, weekday=1, start_time=time(13, 0), end_time=time(15, 30), room_id=rm["C3-101"].id, is_published=True),
        TimetableSession(class_id=cm["PHY1100-01"].id, weekday=2, start_time=time(7, 0), end_time=time(9, 30), room_id=rm["A2-305"].id, is_published=True),
        TimetableSession(class_id=cm["INT3110-02"].id, weekday=3, start_time=time(7, 0), end_time=time(9, 30), room_id=rm["A1-201"].id, is_published=True),
        TimetableSession(class_id=cm["ENG1001-03"].id, weekday=4, start_time=time(9, 45), end_time=time(12, 0), room_id=rm["A1-202"].id, is_published=True),
        # Chờ tự động xếp phòng (room_id=None -> Bản nháp, sẽ sáng nút Lưu & công bố sau khi xếp)
        TimetableSession(class_id=cm["INT3401-01"].id, weekday=2, start_time=time(9, 45), end_time=time(12, 0), room_id=None, is_published=False),
        TimetableSession(class_id=cm["INT2204-01"].id, weekday=2, start_time=time(13, 0), end_time=time(15, 30), room_id=None, is_published=False),
        TimetableSession(class_id=cm["INT2204-LAB"].id, weekday=3, start_time=time(13, 0), end_time=time(15, 30), room_id=None, is_published=False),
        TimetableSession(class_id=cm["INT3507-01"].id, weekday=4, start_time=time(7, 0), end_time=time(9, 30), room_id=None, is_published=False),
        TimetableSession(class_id=cm["STA2001-01"].id, weekday=5, start_time=time(7, 0), end_time=time(9, 30), room_id=None, is_published=False),
        TimetableSession(class_id=cm["POL1001-04"].id, weekday=5, start_time=time(9, 45), end_time=time(12, 0), room_id=None, is_published=False),
        TimetableSession(class_id=cm["INT3110-02"].id, weekday=6, start_time=time(7, 0), end_time=time(9, 30), room_id=None, is_published=False),
        TimetableSession(class_id=cm["INT2211-02"].id, weekday=4, start_time=time(13, 0), end_time=time(15, 30), room_id=None, is_published=False),
    ]
    db.add_all(demo_sessions)
    db.flush()

    # Đăng ký học phần cho sinh viên demo (MSSV: 21021234 và SV001)
    for code in ["INT2211-02", "MAT1101-05", "INT3304-01", "INT3110-02", "INT3401-01"]:
        db.add(
            StudentEnrollment(
                student_code="21021234",
                student_name="Nguyễn Minh Anh",
                administrative_class="K66-CNTT2",
                department="Công nghệ thông tin",
                class_id=cm[code].id,
            )
        )
    for code in ["PHY1100-01", "ENG1001-03", "INT2204-01", "INT2204-LAB"]:
        db.add(
            StudentEnrollment(
                student_code="SV001",
                student_name="Trần Quốc Khánh",
                administrative_class="K67-CNTT1",
                department="Công nghệ thông tin",
                class_id=cm[code].id,
            )
        )

    # Đơn xin đổi phòng mẫu
    db.add_all(
        [
            RoomChangeRequest(
                session_id=demo_sessions[0].id,
                lecturer_name="TS. Nguyễn Văn An",
                requester_username="gv_an",
                old_room_id=rm["B1-204"].id,
                requested_room_id=rm["A1-402"].id,
                reason="Sĩ số lớp tăng thêm sinh viên đăng ký bổ sung, cần phòng rộng hơn.",
                status="PENDING",
            ),
            RoomChangeRequest(
                session_id=demo_sessions[1].id,
                lecturer_name="PGS. Trần Thị Mai",
                requester_username="gv_an",
                old_room_id=rm["B2-110"].id,
                requested_room_id=rm["A2-305"].id,
                reason="Micro không dây phòng B2-110 chập chờn, xin chuyển sang A2-305.",
                status="PENDING",
            ),
        ]
    )

    # Lịch sử đặt phòng học nhóm mẫu
    db.add_all(
        [
            RoomBooking(
                room_id=rm["TV-12"].id,
                requester_username="sv_minhanh",
                requester_name="Nguyễn Minh Anh",
                use_date="2026-11-27",
                shift_label="Ca 4 · 15:45",
                attendee_count=8,
                purpose="Họp nhóm Sprint 3 môn Đảm bảo chất lượng phần mềm",
                status="PENDING",
            ),
            RoomBooking(
                room_id=rm["TV-301"].id,
                requester_username="sv_minhanh",
                requester_name="Nguyễn Minh Anh",
                use_date="2026-11-20",
                shift_label="Ca 3 · 13:00",
                attendee_count=18,
                purpose="Ôn tập nhóm môn Cơ sở dữ liệu",
                status="APPROVED",
            ),
        ]
    )

    # Sự cố & thông báo mẫu
    db.add_all(
        [
            IssueReport(
                room_id=rm["A2-305"].id,
                room_name="A2-305 (Tòa A2)",
                reporter_name="TS. Nguyễn Văn An",
                issue_type="Thiết bị (máy chiếu, micro)",
                description="Cổng HDMI máy chiếu chính chập chờn khi kết nối laptop.",
                status="IN_PROGRESS",
            ),
            IssueReport(
                room_id=rm["B1-204"].id,
                room_name="B1-204 (Tòa B1)",
                reporter_name="Nguyễn Minh Anh",
                issue_type="Điều hòa / điện",
                description="Điều hòa cuối phòng phát tiếng kêu nhỏ khi bật 22 độ.",
                status="RESOLVED",
            ),
        ]
    )

    db.add_all(
        [
            Notification(
                target_role=None,
                category="Đổi phòng",
                tone="b",
                message="Cơ sở dữ liệu (INT2211-02) học tại B1-204 Thứ 2 Ca 1; buổi thực hành Thứ 5 đang chờ xếp phòng.",
                is_unread=True,
            ),
            Notification(
                target_username="sv_minhanh",
                category="Kết quả duyệt",
                tone="g",
                message="Yêu cầu đặt phòng TV-301 phục vụ ôn tập nhóm đã được Phòng Đào tạo phê duyệt.",
                is_unread=True,
            ),
        ]
    )

    db.commit()

    return {
        "seeded": True,
        "rooms": len(demo_rooms),
        "classes": len(demo_classes),
        "sessions": len(demo_sessions),
    }


@ops_router.post("/demo/seed", summary="Nạp / Khởi tạo lại bộ dữ liệu mẫu Demo")
def trigger_demo_seed(
    reset: bool = Query(default=False, description="true = làm mới lại dữ liệu mẫu ban đầu"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    if os.getenv("ENVIRONMENT", "production").strip().lower() not in {"development", "test"}:
        raise HTTPException(status_code=404, detail="Không hỗ trợ dữ liệu mẫu trong môi trường này")
    info = seed_demo_dataset(db, reset=reset)
    return {"message": "Đã đồng bộ dữ liệu mẫu thành công", **info}


@ops_router.post("/admin/reset-data", summary="Xóa toàn bộ lịch đã xếp, giữ nguyên phòng học và các tài nguyên khác")
def reset_business_data(
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    deleted = {
        "room_change_requests": db.query(RoomChangeRequest).delete(synchronize_session=False),
        "student_enrollments": db.query(StudentEnrollment).delete(synchronize_session=False),
        "timetable_sessions": db.query(TimetableSession).delete(synchronize_session=False),
        "course_classes": db.query(CourseClass).delete(synchronize_session=False),
    }
    db.commit()
    return {"message": "Đã xóa toàn bộ lịch đã xếp và giữ nguyên các tài nguyên khác", "deleted": deleted}


# ==============================================================================
# 6. QUẢN LÝ & IMPORT ĐĂNG KÝ HỌC PHẦN (MSSV ↔ MÃ LỚP HỌC PHẦN)
# ==============================================================================

class EnrollmentCreate(BaseModel):
    student_code: str = Field(min_length=1, max_length=30)
    class_code: str = Field(min_length=1, max_length=30)
    student_name: Optional[str] = Field(default=None, max_length=100)
    administrative_class: Optional[str] = Field(default=None, max_length=50)
    department: Optional[str] = Field(default=None, max_length=100)


class EnrollmentBulkDeleteRequest(BaseModel):
    enrollment_ids: list[int] = Field(min_length=1, max_length=500)


def _serialize_enrollment(e: StudentEnrollment, c: CourseClass) -> dict[str, Any]:
    return {
        "id": e.id,
        "student_code": e.student_code,
        "student_name": e.student_name,
        "administrative_class": e.administrative_class or "",
        "department": e.department or "",
        "class_id": c.id,
        "class_code": c.class_code,
        "course_name": c.course_name,
        "lecturer": c.lecturer or "Chưa phân công",
    }


def _find_user_map_by_student_codes(db: Session, student_codes: set[str]) -> dict[str, User]:
    lowered = [code.casefold() for code in student_codes if code]
    if not lowered:
        return {}
    users = (
        db.query(User)
        .filter(
            User.student_code.is_not(None),
            func.lower(func.trim(User.student_code)).in_(lowered),
        )
        .all()
    )
    return {
        u.student_code.strip().casefold(): u
        for u in users
        if u.student_code
    }


@ops_router.get("/enrollments/template", response_class=StreamingResponse, summary="Tải file mẫu import sinh viên – lớp học phần")
def download_enrollment_template():
    return StreamingResponse(
        BytesIO(build_enrollment_template_xlsx()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="CAMS_student_enrollment_template.xlsx"'},
    )


@ops_router.get("/enrollments", summary="Danh sách liên kết sinh viên (MSSV) – lớp học phần")
def list_enrollments(
    q: Optional[str] = Query(default=None),
    class_id: Optional[int] = Query(default=None, gt=0),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    query = (
        db.query(StudentEnrollment, CourseClass)
        .join(CourseClass, CourseClass.id == StudentEnrollment.class_id)
    )
    if class_id is not None:
        query = query.filter(StudentEnrollment.class_id == class_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        query = query.filter(
            (StudentEnrollment.student_code.ilike(kw))
            | (StudentEnrollment.student_name.ilike(kw))
            | (CourseClass.class_code.ilike(kw))
            | (CourseClass.course_name.ilike(kw))
        )
    total = query.count()
    rows = query.order_by(CourseClass.class_code, StudentEnrollment.student_code).limit(limit).all()
    return {
        "total": total,
        "items": [_serialize_enrollment(e, c) for e, c in rows],
    }


@ops_router.post(
    "/enrollments",
    status_code=status.HTTP_201_CREATED,
    summary="Liên kết thủ công một MSSV vào lớp học phần",
)
def create_enrollment(
    body: EnrollmentCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    student_code = body.student_code.strip()
    class_code = body.class_code.strip()
    if not student_code or not class_code:
        raise HTTPException(status_code=422, detail="Vui lòng nhập đủ MSSV và mã lớp học phần")

    course = (
        db.query(CourseClass)
        .filter(func.lower(func.trim(CourseClass.class_code)) == class_code.casefold())
        .first()
    )
    if course is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lớp học phần '{class_code}'")

    duplicate = (
        db.query(StudentEnrollment)
        .filter(
            StudentEnrollment.class_id == course.id,
            func.lower(func.trim(StudentEnrollment.student_code)) == student_code.casefold(),
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Sinh viên {student_code} đã được liên kết với lớp {course.class_code}",
        )

    matched_user = _find_user_map_by_student_codes(db, {student_code}).get(student_code.casefold())
    student_name = (
        (body.student_name or "").strip()
        or (matched_user.full_name if matched_user else student_code)
    )
    department = (
        (body.department or "").strip()
        or (matched_user.department if matched_user and matched_user.department else None)
    )
    administrative_class = (body.administrative_class or "").strip() or None

    enrollment = StudentEnrollment(
        student_code=student_code,
        student_name=student_name,
        administrative_class=administrative_class,
        department=department,
        class_id=course.id,
    )
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)
    return _serialize_enrollment(enrollment, course)


@ops_router.post(
    "/enrollments/import",
    status_code=status.HTTP_201_CREATED,
    summary="Import hàng loạt danh sách sinh viên – lớp học phần từ Excel/CSV",
)
async def import_enrollments(
    file: UploadFile = File(...),
    replace: bool = Form(default=False),
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    if not file.filename or not file.filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(
            status_code=400,
            detail="Chỉ hỗ trợ file danh sách sinh viên định dạng .xlsx hoặc .csv",
        )

    contents = await file.read(5 * 1024 * 1024 + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="File tải lên đang trống")
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File vượt quá giới hạn 5 MB")

    parsed = read_enrollment_file(contents, filename=file.filename)
    if parsed["errors"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "File danh sách sinh viên có dữ liệu không hợp lệ",
                "errors": parsed["errors"],
            },
        )

    all_classes = db.query(CourseClass).all()
    classes_by_code = {c.class_code.strip().casefold(): c for c in all_classes}

    row_errors: list[dict[str, Any]] = []
    resolved_rows: list[tuple[dict[str, Any], CourseClass]] = []
    for row in parsed["rows"]:
        course = classes_by_code.get(row["class_code"].casefold())
        if course is None:
            row_errors.append(
                {
                    "row": row["source_row"],
                    "message": f"Không tìm thấy lớp học phần '{row['class_code']}'",
                }
            )
            continue
        resolved_rows.append((row, course))

    if row_errors:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Có mã lớp học phần chưa tồn tại. Không có dữ liệu nào được nhập.",
                "errors": row_errors,
            },
        )

    existing_pairs: set[tuple[str, int]] = set()
    replaced_count = 0
    if not replace:
        existing_pairs = {
            (sc.strip().casefold(), cid)
            for sc, cid in db.query(StudentEnrollment.student_code, StudentEnrollment.class_id).all()
        }

    student_codes = {row["student_code"] for row, _ in resolved_rows}
    users_by_code = _find_user_map_by_student_codes(db, student_codes)

    seen_in_file: set[tuple[str, int]] = set()
    to_create: list[StudentEnrollment] = []
    skipped_count = 0
    affected_class_ids: set[int] = set()

    for row, course in resolved_rows:
        pair = (row["student_code"].casefold(), course.id)
        if pair in seen_in_file or pair in existing_pairs:
            skipped_count += 1
            continue
        seen_in_file.add(pair)

        matched_user = users_by_code.get(pair[0])
        student_name = row["student_name"] or (matched_user.full_name if matched_user else row["student_code"])
        department = row["department"] or (
            matched_user.department if matched_user and matched_user.department else None
        )
        to_create.append(
            StudentEnrollment(
                student_code=row["student_code"],
                student_name=student_name,
                administrative_class=row["administrative_class"],
                department=department,
                class_id=course.id,
            )
        )
        affected_class_ids.add(course.id)

    if replace:
        replaced_count = db.query(StudentEnrollment).delete(synchronize_session=False)

    if to_create:
        db.add_all(to_create)
    db.commit()

    # Cảnh báo nếu số sinh viên thực tế gán vào lớp vượt quá sức chứa phòng đã xếp
    warnings: list[dict[str, Any]] = []
    if affected_class_ids:
        counts = dict(
            db.query(StudentEnrollment.class_id, func.count(StudentEnrollment.id))
            .filter(StudentEnrollment.class_id.in_(affected_class_ids))
            .group_by(StudentEnrollment.class_id)
            .all()
        )
        class_map = {c.id: c for c in all_classes if c.id in affected_class_ids}
        session_rooms = (
            db.query(TimetableSession.class_id, Room.room_code, Room.capacity)
            .join(Room, Room.id == TimetableSession.room_id)
            .filter(TimetableSession.class_id.in_(affected_class_ids))
            .all()
        )
        min_room_by_class: dict[int, tuple[str, int]] = {}
        for cid, r_code, r_cap in session_rooms:
            current = min_room_by_class.get(cid)
            if current is None or r_cap < current[1]:
                min_room_by_class[cid] = (r_code, r_cap)

        for cid in sorted(affected_class_ids, key=lambda x: class_map[x].class_code):
            course = class_map[cid]
            enrolled_total = counts.get(cid, 0)
            room_info = min_room_by_class.get(cid)
            if room_info and enrolled_total > room_info[1]:
                warnings.append(
                    {
                        "row": 0,
                        "message": (
                            f"Lớp {course.class_code} hiện có {enrolled_total} sinh viên, "
                            f"vượt sức chứa phòng {room_info[0]} ({room_info[1]} chỗ)."
                        ),
                    }
                )
            elif enrolled_total > course.student_count:
                warnings.append(
                    {
                        "row": 0,
                        "message": (
                            f"Lớp {course.class_code} hiện có {enrolled_total} sinh viên, "
                            f"lớn hơn sĩ số dự kiến ({course.student_count} SV)."
                        ),
                    }
                )

    return {
        "message": f"Đã nhập {len(to_create)} liên kết sinh viên – lớp học phần",
        "imported_count": len(to_create),
        "skipped_count": skipped_count,
        "replaced_count": replaced_count,
        "warnings": warnings,
    }


@ops_router.delete("/enrollments/{enrollment_id}", summary="Gỡ liên kết sinh viên khỏi lớp học phần")
def delete_enrollment(
    enrollment_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    enrollment = db.query(StudentEnrollment).filter(StudentEnrollment.id == enrollment_id).first()
    if enrollment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy liên kết sinh viên – lớp học phần")
    db.delete(enrollment)
    db.commit()
    return {"message": "Đã gỡ liên kết sinh viên khỏi lớp học phần"}


@ops_router.post("/enrollments/bulk-delete", summary="Xóa hàng loạt liên kết sinh viên – lớp học phần")
def bulk_delete_enrollments(
    body: EnrollmentBulkDeleteRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_role([ROLE_ADMIN, ROLE_OFFICER])),
):
    ids = list(dict.fromkeys(body.enrollment_ids))
    deleted = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.id.in_(ids))
        .delete(synchronize_session=False)
    )
    db.commit()
    return {
        "deleted_count": deleted,
        "message": f"Đã xóa {deleted} liên kết sinh viên – lớp học phần",
    }
