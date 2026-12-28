"""Import/export CAMS theo template TKB do giảng viên cung cấp.

Template hiện được xác định bằng worksheet "File mẫu", tiêu đề 2 hàng,
hàng 3 là số thứ tự cột và dữ liệu bắt đầu từ hàng 4.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from models import ShiftConfig

TEACHER_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "teacher_timetable_template.xlsx"
TEACHER_SHEET_NAME = "File mẫu"
ECE_SHEET_NAME = "Giảng dạy HK2"
HEADER_ROW = 3
DATA_START_ROW = 4
LEGACY_COLUMN_COUNT = 22
COLUMN_COUNT = 23

# A..W theo đúng thứ tự template của thầy.
CSV_HEADERS = [
    "Mã học phần", "Tên học phần", "Số tín chỉ", "Mã lớp học phần", "Khóa", "CTĐT",
    "Số sinh viên theo lớp học phần dự kiến", "Thứ", "Tiết đầu", "Tiết cuối",
    "Học hàm, học vị", "Họ và tên giảng viên", "Đơn vị công tác", "Email", "SĐT",
    "Địa điểm giảng dạy", "Hình thức giảng dạy", "Ngôn ngữ giảng dạy", "Yêu cầu đặc biệt khác",
    "Giảng viên điều phối học phần", "Đơn vị điều phối học phần", "Ghi chú","Yêu cầu thiết bị",
]


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_int(value: Any, label: str) -> int:
    if value is None or isinstance(value, bool):
        raise ValueError(f"{label} phải là số nguyên")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label} phải là số nguyên") from None
    if not number.is_integer():
        raise ValueError(f"{label} phải là số nguyên")
    return int(number)


def _weekday(value: Any) -> int:
    text = _clean(value)
    names = {
        "thứ 2": 1, "thu 2": 1, "thứ hai": 1, "t2": 1,
        "thứ 3": 2, "thu 3": 2, "thứ ba": 2, "t3": 2,
        "thứ 4": 3, "thu 4": 3, "thứ tư": 3, "t4": 3,
        "thứ 5": 4, "thu 5": 4, "thứ năm": 4, "t5": 4,
        "thứ 6": 5, "thu 6": 5, "thứ sáu": 5, "t6": 5,
        "thứ 7": 6, "thu 7": 6, "thứ bảy": 6, "t7": 6,
        "chủ nhật": 7, "chu nhat": 7, "cn": 7,
    }
    if text and text.casefold() in names:
        return names[text.casefold()]
    number = _as_int(value, "Thứ")
    if not 1 <= number <= 7:
        raise ValueError("Thứ phải nằm trong khoảng 1 đến 7")
    return number


def _period_range(label: str | None) -> tuple[int, int] | None:
    if not label:
        return None
    normalized = label.casefold().replace("–", "-").replace("—", "-")
    match = re.search(r"(?:tiết\s*)?(\d+)\s*(?:-|đến|to)\s*(\d+)", normalized)
    if not match:
        return None
    first, last = int(match.group(1)), int(match.group(2))
    return (first, last) if first <= last else None


def _resolve_period_times(db: Any, first_period: int, last_period: int) -> tuple[time, time]:
    """Chỉ quy đổi đúng khoảng tiết đã khai báo trong ShiftConfig, không tự đoán giờ."""
    matches = []
    for config in db.query(ShiftConfig).all():
        if _period_range(config.period_range) == (first_period, last_period):
            matches.append(config)
    if len(matches) != 1:
        if not matches:
            raise ValueError(
                f"Khoảng tiết {first_period}–{last_period} chưa có cấu hình giờ tương ứng. "
                "Hãy khai báo khoảng tiết và giờ bắt đầu/kết thúc trong cấu hình ca học trước khi nhập."
            )
        raise ValueError(f"Khoảng tiết {first_period}–{last_period} bị khai báo trùng trong cấu hình ca học")
    start_time, end_time = matches[0].start_time, matches[0].end_time
    if end_time <= start_time:
        raise ValueError("Cấu hình giờ của khoảng tiết không hợp lệ")
    return start_time, end_time


def _resolve_ece_period_times(db: Any, first_period: int, last_period: int) -> tuple[time, time]:
    """Map numeric periods across configured shift ranges without guessing clock times."""
    if first_period <= 0 or last_period < first_period:
        raise ValueError("Tiết đầu/cuối không hợp lệ")

    period_ranges = [
        (config, _period_range(config.period_range))
        for config in db.query(ShiftConfig).all()
    ]
    covering = []
    for period in range(first_period, last_period + 1):
        matches = [
            (config, bounds)
            for config, bounds in period_ranges
            if bounds and bounds[0] <= period <= bounds[1]
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Tiết {period} chưa có đúng một cấu hình ca học. "
                "Hãy kiểm tra cấu hình ca trước khi nhập."
            )
        covering.append((period, matches[0][0], matches[0][1]))

    def boundary(period: int, at_end: bool) -> time:
        _, config, bounds = next(item for item in covering if item[0] == period)
        assert bounds is not None
        group_start, group_end = bounds
        start = datetime.combine(datetime.min.date(), config.start_time)
        end = datetime.combine(datetime.min.date(), config.end_time)
        if end <= start:
            raise ValueError("Cấu hình giờ của ca học không hợp lệ")
        period_count = group_end - group_start + 1
        offset = period - group_start + (1 if at_end else 0)
        value = start + timedelta(seconds=(end - start).total_seconds() * offset / period_count)
        return value.time()

    return boundary(first_period, False), boundary(last_period, True)


def _split_lines(value: Any) -> list[str]:
    if value is None:
        return []
    parts = [part.strip() for part in str(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return [part for part in parts if part]


def _ece_weekday(value: Any) -> int:
    text = _clean(value)
    if text is None:
        raise ValueError("Thiếu thứ học")
    try:
        number = _as_int(value, "Thứ")
    except ValueError:
        return _weekday(value)
    if 2 <= number <= 8:
        return number - 1
    if number == 1:
        return 1
    raise ValueError("Thứ trong file ECE phải nằm trong khoảng 2 đến 8")


def _read_ece_timetable(worksheet: Any, db: Any) -> dict[str, Any] | None:
    main_headers = [_clean(worksheet.cell(2, column).value) for column in (1, 2, 4)]
    time_headers = [_clean(worksheet.cell(3, column).value) for column in (11, 12, 13)]
    if main_headers != ["Mã học phần", "Tên học phần", "Mã lớp học phần"] or time_headers != [
        "Thứ", "Tiết đầu", "Tiết cuối",
    ]:
        return None

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    last_class: dict[str, Any] | None = None
    duplicate_sessions: dict[tuple[Any, ...], dict[str, Any]] = {}

    for row_num in range(4, worksheet.max_row + 1):
        values = [worksheet.cell(row_num, column).value for column in range(1, 28)]
        if all(_clean(value) is None for value in values):
            continue

        course_code = _clean(values[0])
        course_name = " / ".join(_split_lines(values[1])) or None
        class_code = _clean(values[3])
        explicit_class = bool(course_code or course_name or class_code)
        has_schedule = any(_clean(values[index]) is not None for index in (10, 11, 12))

        if explicit_class and class_code:
            context = {
                "course_code": course_code,
                "course_name": course_name or class_code,
                "class_code": class_code,
                "student_count": values[9],
                "credits": values[2],
                "cohort": _clean(values[7]),
                "program": _clean(values[8]),
            }
            last_class = context
        elif explicit_class:
            last_class = None
            context = None
        else:
            context = last_class

        if not has_schedule:
            continue
        if context is None:
            warnings.append({
                "row": row_num,
                "message": "Bỏ qua dòng lịch chưa có mã lớp học phần.",
            })
            continue

        note_text = " ".join(
            line for index in (25, 26) for line in _split_lines(values[index])
        )
        if "không phải xếp phòng" in note_text.casefold():
            warnings.append({
                "row": row_num,
                "message": "Bỏ qua lịch được ghi chú là không phải xếp phòng.",
            })
            continue

        try:
            weekdays = _split_lines(values[10])
            first_periods = _split_lines(values[11])
            last_periods = _split_lines(values[12])
            if not weekdays or not first_periods or not last_periods:
                raise ValueError("Cần có Thứ, Tiết đầu và Tiết cuối")

            schedule_count = max(len(weekdays), len(first_periods), len(last_periods))
            schedule_values = []
            for parts, label in (
                (weekdays, "Thứ"),
                (first_periods, "Tiết đầu"),
                (last_periods, "Tiết cuối"),
            ):
                if len(parts) == 1:
                    parts = parts * schedule_count
                elif len(parts) != schedule_count:
                    raise ValueError(f"Số dòng {label} không khớp giữa các lịch")
                schedule_values.append(parts)

            student_count = _as_int(context["student_count"], "Số sinh viên tối đa") if _clean(context["student_count"]) else 40
            if student_count <= 0:
                raise ValueError("Số sinh viên tối đa phải lớn hơn 0")

            degree = _clean(values[15])
            lecturer = " / ".join(_split_lines(values[16])) or " / ".join(_split_lines(values[13]))
            department = _clean(values[17])
            class_metadata = {
                **{key: context[key] for key in ("course_code", "credits", "cohort", "program")},
                "lecturer_degree": degree,
                "lecturer_department": department or _clean(values[14]),
                "lecturer_email": _clean(values[18]),
                "lecturer_phone": _clean(values[19]),
                "old_lecturer": " / ".join(_split_lines(values[13])) or None,
                "co_instructors": [],
            }

            for weekday_value, first_value, last_value in zip(*schedule_values):
                weekday = _ece_weekday(weekday_value)
                first_period = _as_int(first_value, "Tiết đầu")
                last_period = _as_int(last_value, "Tiết cuối")
                start_time, end_time = _resolve_ece_period_times(db, first_period, last_period)
                session_metadata = {
                    "period_start": first_period,
                    "period_end": last_period,
                    "teaching_location": _clean(values[21]),
                    "teaching_format": _clean(values[22]),
                    "language": _clean(values[23]),
                    "special_requirements": _clean(values[24]),
                    "notes": _clean(values[25]),
                    "schedule_adjustment": _clean(values[26]),
                }
                signature = (
                    context["class_code"].casefold(),
                    weekday,
                    start_time,
                    end_time,
                )
                existing = duplicate_sessions.get(signature)
                if existing:
                    if lecturer and lecturer != existing["lecturer"]:
                        metadata = _load_metadata(existing["_teacher_class_metadata_json"])
                        instructors = metadata.setdefault("co_instructors", [])
                        if lecturer not in instructors and lecturer != existing["lecturer"]:
                            instructors.append(lecturer)
                        existing["_teacher_class_metadata_json"] = _metadata_json(metadata)
                        session_data = _load_metadata(existing["_teacher_session_metadata_json"])
                        session_instructors = session_data.setdefault("co_instructors", [])
                        if lecturer not in session_instructors:
                            session_instructors.append(lecturer)
                        existing["_teacher_session_metadata_json"] = _metadata_json(session_data)
                    continue

                row = {
                    "class_code": context["class_code"],
                    "course_name": context["course_name"],
                    "lecturer": lecturer or None,
                    "student_count": student_count,
                    "weekday": weekday,
                    "start_time": start_time.strftime("%H:%M:%S"),
                    "end_time": end_time.strftime("%H:%M:%S"),
                    "room_code": None,
                    "required_room_type": "classroom",
                    "required_equipment": None,
                    "_teacher_template": True,
                    "_source_row": row_num,
                    "_teacher_class_metadata_json": _metadata_json(class_metadata),
                    "_teacher_session_metadata_json": _metadata_json(session_metadata),
                }
                rows.append(row)
                duplicate_sessions[signature] = row
        except (ValueError, TypeError, IndexError) as exc:
            errors.append({"row": row_num, "message": str(exc)})

    merged_rows: list[dict[str, Any]] = []
    consumed: set[int] = set()
    linked_class_pattern = re.compile(r"học ghép\s+(?:cùng\s+)?với\s+([A-Za-z0-9_-]+)", re.IGNORECASE)
    for row_index, row in enumerate(rows):
        if row_index in consumed:
            continue
        class_metadata = _load_metadata(row["_teacher_class_metadata_json"])
        session_metadata = _load_metadata(row["_teacher_session_metadata_json"])
        own_code = row["class_code"]
        row_text = " ".join(
            str(session_metadata.get(key) or "")
            for key in ("notes", "schedule_adjustment", "special_requirements")
        ).casefold()
        linked_codes = {match.casefold() for match in linked_class_pattern.findall(row_text)}
        for candidate_index in range(row_index + 1, len(rows)):
            if candidate_index in consumed:
                continue
            candidate = rows[candidate_index]
            candidate_class_metadata = _load_metadata(candidate["_teacher_class_metadata_json"])
            candidate_session_metadata = _load_metadata(candidate["_teacher_session_metadata_json"])
            candidate_text = " ".join(
                str(candidate_session_metadata.get(key) or "")
                for key in ("notes", "schedule_adjustment", "special_requirements")
            ).casefold()
            candidate_links = {
                match.casefold() for match in linked_class_pattern.findall(candidate_text)
            }
            if (
                candidate["class_code"].casefold() not in linked_codes
                and own_code.casefold() not in candidate_links
            ):
                continue
            same_meeting = (
                row["weekday"] == candidate["weekday"]
                and row["start_time"] == candidate["start_time"]
                and row["end_time"] == candidate["end_time"]
            )
            same_lecturer = (row.get("lecturer") or "").strip().casefold() == (
                candidate.get("lecturer") or ""
            ).strip().casefold()
            if not same_meeting or not same_lecturer:
                continue

            source_classes = class_metadata.get("source_classes", [class_metadata])
            source_classes += candidate_class_metadata.get(
                "source_classes", [candidate_class_metadata]
            )
            class_codes = [own_code, candidate["class_code"]]
            class_metadata = {
                **class_metadata,
                "course_codes": [
                    item
                    for item in (class_metadata.get("course_code"), candidate_class_metadata.get("course_code"))
                    if item
                ],
                "source_classes": source_classes,
            }
            row["class_code"] = "+".join(class_codes)
            row["course_name"] = " / ".join(
                dict.fromkeys((row["course_name"], candidate["course_name"]))
            )
            row["student_count"] += candidate["student_count"]
            row["_teacher_class_metadata_json"] = _metadata_json(class_metadata)
            session_metadata["combined_class_codes"] = class_codes
            row["_teacher_session_metadata_json"] = _metadata_json(session_metadata)
            consumed.add(candidate_index)
            break
        merged_rows.append(row)

    rows = merged_rows
    if not rows and not errors and not warnings:
        errors.append({"row": 4, "message": "File chưa có dòng thời khóa biểu có thể xếp phòng"})
    return {"rows": rows, "errors": errors, "warnings": warnings}


def _metadata_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _load_metadata(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _read_teacher_csv_using_template(
    file_content: bytes, db: Any
) -> dict[str, Any] | None:
    """Đọc CSV 22 cột theo mẫu thời khóa biểu giảng viên."""

    try:
        csv_rows = list(
            csv.reader(
                io.StringIO(file_content.decode("utf-8-sig"))
            )
        )
    except (UnicodeDecodeError, csv.Error):
        return None

    if not csv_rows:
        return None

    actual_headers = [
        str(value).strip().casefold() for value in csv_rows[0]
    ]
    expected_headers = [
        value.strip().casefold() for value in CSV_HEADERS
    ]
    legacy_headers = expected_headers[:LEGACY_COLUMN_COUNT]

    # Chấp nhận cả CSV mẫu cũ 22 cột và mẫu mới 23 cột.
    if actual_headers not in (legacy_headers, expected_headers):
        return None

    csv_column_count = len(actual_headers)

    if not TEACHER_TEMPLATE_PATH.exists():
        return {
            "rows": [],
            "errors": [{
                "row": 1,
                "message": "Không tìm thấy file template thời khóa biểu giảng viên."
            }],
        }

    workbook = None
    csv_errors = []

    try:
        workbook = load_workbook(TEACHER_TEMPLATE_PATH)

        if TEACHER_SHEET_NAME not in workbook.sheetnames:
            return {
                "rows": [],
                "errors": [{
                    "row": 1,
                    "message": "Template không có worksheet File mẫu."
                }],
            }

        worksheet = workbook[TEACHER_SHEET_NAME]

        for csv_row_number, csv_values in enumerate(
            csv_rows[1:], start=2
        ):
            if not any(_clean(value) is not None for value in csv_values):
                continue

            if len(csv_values) > csv_column_count:
                csv_errors.append({
                    "row": csv_row_number,
                    "message": (
                        f"Dòng CSV có nhiều hơn {csv_column_count} cột "
                        "so với tiêu đề."
                    )
                })
                continue

            csv_values = csv_values + [""] * (
                COLUMN_COUNT - len(csv_values)
            )

            excel_row_number = DATA_START_ROW + csv_row_number - 2

            for column, value in enumerate(csv_values, start=1):
                worksheet.cell(excel_row_number, column).value = value

        buffer = io.BytesIO()
        workbook.save(buffer)
        workbook.close()
        workbook = None

        # Sử dụng lại logic kiểm tra dữ liệu của Excel.
        result = read_teacher_timetable_excel(
            buffer.getvalue(),
            "teacher_template.xlsx",
            db,
        )

        if result is None:
            return {
                "rows": [],
                "errors": [{
                    "row": 1,
                    "message": "Không thể xử lý dữ liệu CSV theo template giảng viên."
                }],
            }

        # Điều chỉnh số dòng lỗi và dòng dữ liệu về vị trí trong CSV.
        for error in result["errors"]:
            if isinstance(error.get("row"), int):
                error["row"] = max(2, error["row"] - 2)

        for row in result["rows"]:
            row["_source_row"] = max(2, row["_source_row"] - 2)

        result["errors"] = csv_errors + result["errors"]
        return result

    except Exception as exc:
        return {
            "rows": [],
            "errors": [{
                "row": 1,
                "message": f"Không thể đọc CSV theo mẫu giảng viên: {exc}"
            }],
        }

    finally:
        if workbook is not None:
            workbook.close()
def read_teacher_timetable_excel(file_content: bytes, filename: str, db: Any) -> dict[str, Any] | None:
    """Đọc template của thầy; trả None nếu đây là file theo template cũ của CAMS."""

    if filename.lower().endswith(".csv"):
        return _read_teacher_csv_using_template(file_content, db)

    if not filename.lower().endswith((".xlsx", ".xlsm")):
        return None

    try:
        wb_values = load_workbook(io.BytesIO(file_content), data_only=True, read_only=False)
        wb_formulas = load_workbook(io.BytesIO(file_content), data_only=False, read_only=False)
    except Exception:
        # Để parser cũ trả về thông báo lỗi phù hợp cho file không đọc được.
        return None

    try:
        ws = next((s for s in wb_values.worksheets if s.title.strip().casefold() == TEACHER_SHEET_NAME.casefold()), None)
        ws_formula = wb_formulas[ws.title] if ws is not None else None
        if ws is None or ws_formula is None:
            ece_ws = next(
                (s for s in wb_values.worksheets if s.title.strip().casefold() == ECE_SHEET_NAME.casefold()),
                None,
            )
            return _read_ece_timetable(ece_ws, db) if ece_ws is not None else None

        errors: list[dict[str, Any]] = []
        actual_numbers = []

        for col in range(1, COLUMN_COUNT + 1):
            value = ws.cell(HEADER_ROW, col).value

            try:
                number = int(value)
                if float(value) != number:
                    number = None
                actual_numbers.append(number)
            except (TypeError, ValueError):
                actual_numbers.append(None)

        if actual_numbers == list(range(1, COLUMN_COUNT + 1)):
            detected_column_count = COLUMN_COUNT

        elif (
            actual_numbers[:LEGACY_COLUMN_COUNT]
            == list(range(1, LEGACY_COLUMN_COUNT + 1))
            and actual_numbers[LEGACY_COLUMN_COUNT] is None
        ):
            detected_column_count = LEGACY_COLUMN_COUNT

        else:
            return {
                "rows": [],
                "errors": [{
                    "row": HEADER_ROW,
                    "message": "Cấu trúc template phải có thứ tự cột từ 1 đến 22 hoặc từ 1 đến 23."
                }]
            }
        rows: list[dict[str, Any]] = []
        seen_class_codes: dict[str, tuple[Any, ...]] = {}
        for row_num in range(DATA_START_ROW, ws.max_row + 1):
            values = [
                ws.cell(row_num, col).value
                for col in range(1, detected_column_count + 1)
            ]
            if all(_clean(value) is None for value in values):
                continue
            # Bỏ qua dòng ví dụ nguyên bản của template: chỉ có mã học phần và công thức VLOOKUP,
            # chưa có mã lớp, sĩ số hay bất kỳ thông tin lịch học nào.
            untouched_example = (
                _clean(values[0]) is not None
                and all(_clean(value) is None for value in values[3:])
                and isinstance(ws_formula.cell(row_num, 2).value, str)
                and ws_formula.cell(row_num, 2).value.startswith("=")
            )
            if untouched_example:
                continue

            try:
                # B/C trong file mẫu ban đầu có thể là công thức VLOOKUP nhưng chưa có Course_list.
                for col, label in ((2, "Tên học phần"), (3, "Số tín chỉ")):
                    formula_value = ws_formula.cell(row_num, col).value
                    cached_value = ws.cell(row_num, col).value
                    formula_has_no_result = cached_value is None or (
                        isinstance(cached_value, str)
                        and cached_value.strip().casefold() in {"không tìm thấy", "not found", "#n/a", "#ref!", "#value!"}
                    )
                    if isinstance(formula_value, str) and formula_value.startswith("=") and formula_has_no_result:
                        if col == 2:
                            raise ValueError(
                                "Không tra cứu được Tên học phần từ công thức VLOOKUP. "
                                "File hiện tại không có sheet Course_list; hãy nhập Tên học phần thành giá trị hoặc bổ sung sheet nguồn."
                            )
                        values[col - 1] = None

                course_code = _clean(values[0])
                course_name = _clean(values[1])
                credits_raw = values[2]
                class_code = _clean(values[3])
                cohort = _clean(values[4])
                program = _clean(values[5])
                student_count = _as_int(values[6], "Số sinh viên dự kiến")
                weekday = _weekday(values[7])
                first_period = _as_int(values[8], "Tiết đầu")
                last_period = _as_int(values[9], "Tiết cuối")

                if not course_code:
                    raise ValueError("Thiếu Mã học phần ở cột A")
                if not course_name:
                    raise ValueError("Thiếu Tên học phần ở cột B")
                if not class_code:
                    raise ValueError("Thiếu Mã lớp học phần ở cột D")
                if student_count <= 0:
                    raise ValueError("Số sinh viên dự kiến phải lớn hơn 0")
                if first_period <= 0 or last_period < first_period:
                    raise ValueError("Tiết đầu/cuối không hợp lệ")

                start_time, end_time = _resolve_period_times(db, first_period, last_period)
                lecturer_name = _clean(values[11])
                class_signature = (course_code, course_name, student_count, lecturer_name)
                previous_signature = seen_class_codes.get(class_code)
                if previous_signature and previous_signature != class_signature:
                    raise ValueError(f"Mã lớp học phần {class_code} có thông tin học phần/giảng viên/sĩ số không thống nhất giữa các dòng")
                seen_class_codes[class_code] = class_signature

                try:
                    credits = _as_int(credits_raw, "Số tín chỉ") if _clean(credits_raw) is not None else None
                    if credits is not None and credits <= 0:
                        raise ValueError("Số tín chỉ phải lớn hơn 0")
                except ValueError:
                    raise

                class_metadata = {
                    "course_code": course_code,
                    "credits": credits,
                    "cohort": cohort,
                    "program": program,
                    "lecturer_degree": _clean(values[10]),
                    "lecturer_department": _clean(values[12]),
                    "lecturer_email": _clean(values[13]),
                    "lecturer_phone": _clean(values[14]),
                    "coordinator_lecturer": _clean(values[19]),
                    "coordinator_unit": _clean(values[20]),
                }
                required_equipment = (
                    _clean(values[22])
                    if detected_column_count >= 23
                    else None
                )
                session_metadata = {
                    "period_start": first_period,
                    "period_end": last_period,
                    "teaching_location": _clean(values[15]),
                    "teaching_format": _clean(values[16]),
                    "language": _clean(values[17]),
                    "special_requirements": _clean(values[18]),
                    "notes": _clean(values[21]),
                }
                rows.append({
                    "class_code": class_code,
                    "course_name": course_name,
                    "lecturer": lecturer_name,
                    "student_count": student_count,
                    "weekday": weekday,
                    "start_time": start_time.strftime("%H:%M:%S"),
                    "end_time": end_time.strftime("%H:%M:%S"),
                    "room_code": None,
                    "required_room_type": "classroom",
                    "required_equipment": required_equipment,
                    "_teacher_template": True,
                    "_source_row": row_num,
                    "_teacher_class_metadata_json": _metadata_json(class_metadata),
                    "_teacher_session_metadata_json": _metadata_json(session_metadata),
                })
            except (ValueError, TypeError, IndexError) as exc:
                errors.append({"row": row_num, "message": str(exc)})

        if not rows and not errors:
            errors.append({"row": DATA_START_ROW, "message": "File chưa có dòng dữ liệu thời khóa biểu"})
        return {"rows": rows, "errors": errors}
    finally:
        wb_values.close()
        wb_formulas.close()


def _periods_for_times(db: Any, start_time: time, end_time: time) -> tuple[int | None, int | None]:
    for config in db.query(ShiftConfig).all():
        if config.start_time == start_time and config.end_time == end_time:
            value = _period_range(config.period_range)
            if value:
                return value
    return None, None


def render_teacher_timetable_export(
    sessions: Iterable[tuple[Any, Any, Any]], db: Any, fmt: str = "xlsx"
) -> tuple[bytes, str, str]:
    """Tạo file xuất theo template thầy. sessions là các tuple (session, course_class, room)."""
    records = list(sessions)
    if fmt == "csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(CSV_HEADERS)
        for session, course_class, room in records:
            course_meta = _load_metadata(getattr(course_class, "teacher_metadata", None))
            session_meta = _load_metadata(getattr(session, "teacher_metadata", None))
            first, last = session_meta.get("period_start"), session_meta.get("period_end")
            if first is None or last is None:
                first, last = _periods_for_times(db, session.start_time, session.end_time)
            note = session_meta.get("notes") or ""
            if room is not None and getattr(room, "room_code", None):
                note = f"{note}; " if note else ""
                note += f"Phòng được xếp: {room.room_code}"
            writer.writerow([
                course_meta.get("course_code", ""), course_class.course_name,
                course_meta.get("credits", ""), course_class.class_code,
                course_meta.get("cohort", ""), course_meta.get("program", ""),
                course_class.student_count, session.weekday, first or "", last or "",
                course_meta.get("lecturer_degree", ""), course_class.lecturer or "",
                course_meta.get("lecturer_department", ""), course_meta.get("lecturer_email", ""),
                course_meta.get("lecturer_phone", ""), session_meta.get("teaching_location", ""),
                session_meta.get("teaching_format", ""), session_meta.get("language", ""),
                session_meta.get("special_requirements", ""), course_meta.get("coordinator_lecturer", ""),
                course_meta.get("coordinator_unit", ""), note,
                getattr(course_class, "required_equipment", None) or "",
            ])
        return stream.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", "CAMS_timetable_export.csv"

    if not TEACHER_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Không tìm thấy template: {TEACHER_TEMPLATE_PATH}")
    wb = load_workbook(TEACHER_TEMPLATE_PATH)
    ws = wb[TEACHER_SHEET_NAME]

    # Giữ nguyên merge, format, màu sắc và bố cục của workbook; chỉ xóa dữ liệu cũ từ hàng 4.
    for row_num in range(DATA_START_ROW, ws.max_row + 1):
        for col in range(1, COLUMN_COUNT + 1):
            ws.cell(row_num, col).value = None

    output_rows = []
    for session, course_class, room in records:
        course_meta = _load_metadata(getattr(course_class, "teacher_metadata", None))
        session_meta = _load_metadata(getattr(session, "teacher_metadata", None))
        first, last = session_meta.get("period_start"), session_meta.get("period_end")
        if first is None or last is None:
            first, last = _periods_for_times(db, session.start_time, session.end_time)
        note = session_meta.get("notes") or ""
        if room is not None and getattr(room, "room_code", None):
            note = f"{note}; " if note else ""
            note += f"Phòng được xếp: {room.room_code}"
        output_rows.append([
            course_meta.get("course_code", ""), course_class.course_name,
            course_meta.get("credits", ""), course_class.class_code,
            course_meta.get("cohort", ""), course_meta.get("program", ""),
            course_class.student_count, session.weekday, first or "", last or "",
            course_meta.get("lecturer_degree", ""), course_class.lecturer or "",
            course_meta.get("lecturer_department", ""), course_meta.get("lecturer_email", ""),
            course_meta.get("lecturer_phone", ""), session_meta.get("teaching_location", ""),
            session_meta.get("teaching_format", ""), session_meta.get("language", ""),
            session_meta.get("special_requirements", ""), course_meta.get("coordinator_lecturer", ""),
            course_meta.get("coordinator_unit", ""), note,
            getattr(course_class, "required_equipment", None) or "",
        ])

    template_last_row = ws.max_row
    for offset, row_values in enumerate(output_rows):
        row_num = DATA_START_ROW + offset
        if row_num > template_last_row:
            # Mượn kiểu hàng mẫu đầu tiên cho các hàng vượt quá vùng định dạng sẵn.
            for col in range(1, COLUMN_COUNT + 1):
                source = ws.cell(DATA_START_ROW, col)
                target = ws.cell(row_num, col)
                if source.has_style:
                    target._style = source._style
                if source.number_format:
                    target.number_format = source.number_format
                if source.alignment:
                    target.alignment = source.alignment.copy()
        for col, value in enumerate(row_values, start=1):
            ws.cell(row_num, col).value = value

    # Bảo đảm văn bản dài không làm thay đổi bố cục template.
    for row_num in range(DATA_START_ROW, DATA_START_ROW + len(output_rows)):
        for col in range(1, COLUMN_COUNT + 1):
            cell = ws.cell(row_num, col)
            if cell.value is not None and not cell.alignment.wrap_text:
                cell.alignment = cell.alignment.copy(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "CAMS_timetable_export.xlsx"
