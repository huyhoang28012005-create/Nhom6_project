from datetime import time
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import json

from openpyxl import Workbook, load_workbook

from teacher_timetable_service import (
    TEACHER_TEMPLATE_PATH,
    read_teacher_timetable_excel,
    render_teacher_timetable_export,
)


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeDB:
    def __init__(self):
        self.configs = [
            SimpleNamespace(period_range="Tiết 1–3", start_time=time(7, 0), end_time=time(9, 30)),
            SimpleNamespace(period_range="Tiết 4–6", start_time=time(9, 45), end_time=time(12, 0)),
            SimpleNamespace(period_range="Tiết 7–9", start_time=time(13, 0), end_time=time(15, 30)),
            SimpleNamespace(period_range="Tiết 10–12", start_time=time(15, 45), end_time=time(18, 0)),
            SimpleNamespace(period_range="Tiết 13–15", start_time=time(18, 15), end_time=time(20, 15)),
        ]

    def query(self, model):
        return FakeQuery(self.configs)


def _teacher_workbook_bytes(first_period=1, last_period=3):
    wb = load_workbook(TEACHER_TEMPLATE_PATH)
    ws = wb["File mẫu"]
    values = [
        "INT101", "Nhập môn Công nghệ thông tin", 3, "INT101-01", "K66", "CNTT", 45,
        2, first_period, last_period, "TS.", "Nguyễn Văn An", "Khoa CNTT",
        "an@example.edu.vn", "0900000000", "Mỹ Đình", "Trực tiếp", "Tiếng Việt",
        "Không", "PGS. Trần Văn B", "Khoa CNTT", "Dữ liệu kiểm thử",
    ]
    for col, value in enumerate(values, start=1):
        ws.cell(4, col).value = value
    output = BytesIO()
    wb.save(output)
    wb.close()
    return output.getvalue()


def test_reads_teacher_template_and_maps_periods_to_existing_shift_config():
    result = read_teacher_timetable_excel(_teacher_workbook_bytes(), "teacher.xlsx", FakeDB())
    assert result is not None
    assert result["errors"] == []
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["class_code"] == "INT101-01"
    assert row["weekday"] == 2
    assert row["start_time"] == "07:00:00"
    assert row["end_time"] == "09:30:00"
    assert row["_source_row"] == 4


def test_rejects_period_range_without_configured_time_mapping():
    result = read_teacher_timetable_excel(_teacher_workbook_bytes(2, 5), "teacher.xlsx", FakeDB())
    assert result is not None
    assert result["rows"] == []
    assert result["errors"][0]["row"] == 4
    assert "chưa có cấu hình giờ" in result["errors"][0]["message"]


def test_exports_using_teacher_template_layout():
    db = FakeDB()
    course = SimpleNamespace(
        course_name="Nhập môn Công nghệ thông tin",
        class_code="INT101-01",
        student_count=45,
        required_equipment="Máy chiếu, micro",
        lecturer="Nguyễn Văn An",
        teacher_metadata='{"course_code":"INT101","credits":3,"cohort":"K66","program":"CNTT"}',
    )
    session = SimpleNamespace(
        weekday=2,
        start_time=time(7, 0),
        end_time=time(9, 30),
        teacher_metadata='{"period_start":1,"period_end":3,"teaching_location":"Mỹ Đình"}',
    )
    payload, media_type, filename = render_teacher_timetable_export([(session, course, None)], db)
    wb = load_workbook(BytesIO(payload), data_only=True)
    ws = wb["File mẫu"]
    assert ws.cell(1, 8).value == "Thời gian thể hiện trên thời khóa biểu"
    assert ws.cell(4, 1).value == "INT101"
    assert ws.cell(4, 4).value == "INT101-01"
    assert ws.cell(4, 8).value == 2
    assert ws.cell(4, 9).value == 1
    assert ws.cell(4, 10).value == 3
    assert "openxmlformats" in media_type
    assert filename.endswith(".xlsx")
    wb.close()


def test_skips_untouched_example_row_and_reports_empty_timetable():
    result = read_teacher_timetable_excel(TEACHER_TEMPLATE_PATH.read_bytes(), "teacher.xlsx", FakeDB())
    assert result is not None
    assert result["rows"] == []
    assert "chưa có dòng dữ liệu" in result["errors"][0]["message"]


def test_reports_lookup_formula_without_course_list_when_row_is_used():
    wb = load_workbook(TEACHER_TEMPLATE_PATH)
    ws = wb["File mẫu"]
    # Để nguyên công thức tên học phần ở B4, nhưng điền những trường còn lại để thể hiện một dòng TKB.
    values = {1: "PEC1008", 4: "PEC1008-01", 7: 40, 8: 2, 9: 1, 10: 3}
    for col, value in values.items():
        ws.cell(4, col).value = value
    output = BytesIO()
    wb.save(output)
    wb.close()
    result = read_teacher_timetable_excel(output.getvalue(), "teacher.xlsx", FakeDB())
    assert result is not None
    assert result["rows"] == []
    assert "không có sheet Course_list" in result["errors"][0]["message"]


def test_skips_original_example_row_when_real_data_starts_on_row_five():
    wb = load_workbook(TEACHER_TEMPLATE_PATH)
    ws = wb["File mẫu"]
    values = [
        "INT101", "Nhập môn CNTT", 3, "INT101-01", "K66", "CNTT", 45,
        2, 1, 3, "TS.", "Nguyễn Văn An", "Khoa CNTT", "an@example.edu.vn",
        "0900000000", "Mỹ Đình", "Trực tiếp", "Tiếng Việt", "Không",
        "PGS. B", "Khoa CNTT", "Ghi chú",
    ]
    for col, value in enumerate(values, 1):
        ws.cell(5, col).value = value
    output = BytesIO()
    wb.save(output)
    wb.close()
    result = read_teacher_timetable_excel(output.getvalue(), "teacher.xlsx", FakeDB())
    assert result is not None and result["errors"] == []
    assert len(result["rows"]) == 1 and result["rows"][0]["_source_row"] == 5

def test_csv_export_can_be_imported_back_using_teacher_template():
    db = FakeDB()

    course = SimpleNamespace(
        course_name="Nhập môn Công nghệ thông tin",
        class_code="INT101-01",
        student_count=45,
        required_equipment="Máy chiếu, micro",
        lecturer="Nguyễn Văn An",
        teacher_metadata=json.dumps({
            "course_code": "INT101",
            "credits": 3,
            "cohort": "K66",
            "program": "CNTT",
            "lecturer_degree": "TS.",
            "lecturer_department": "Khoa CNTT",
            "lecturer_email": "an@example.edu.vn",
            "lecturer_phone": "0900000000",
        }, ensure_ascii=False),
    )

    session = SimpleNamespace(
        weekday=2,
        start_time=time(7, 0),
        end_time=time(9, 30),
        teacher_metadata=json.dumps({
            "period_start": 1,
            "period_end": 3,
            "teaching_location": "Mỹ Đình",
            "teaching_format": "Trực tiếp",
            "language": "Tiếng Việt",
            "special_requirements": "Không",
            "notes": "Kiểm thử CSV",
        }, ensure_ascii=False),
    )

    payload, _, filename = render_teacher_timetable_export(
        [(session, course, None)],
        db,
        fmt="csv",
    )

    result = read_teacher_timetable_excel(payload, filename, db)

    assert result is not None
    assert result["errors"] == []
    assert len(result["rows"]) == 1

    row = result["rows"][0]

    assert row["class_code"] == "INT101-01"
    assert row["course_name"] == "Nhập môn Công nghệ thông tin"
    assert row["weekday"] == 2
    assert row["start_time"] == "07:00:00"
    assert row["end_time"] == "09:30:00"
    assert row["required_equipment"] == "Máy chiếu, micro"

    class_metadata = json.loads(row["_teacher_class_metadata_json"])
    session_metadata = json.loads(row["_teacher_session_metadata_json"])

    assert class_metadata["course_code"] == "INT101"
    assert class_metadata["lecturer_email"] == "an@example.edu.vn"
    assert session_metadata["teaching_location"] == "Mỹ Đình"
    assert session_metadata["notes"] == "Kiểm thử CSV"

def test_xlsx_export_import_preserves_required_equipment():
    db = FakeDB()

    course = SimpleNamespace(
        course_name="Nhập môn Công nghệ thông tin",
        class_code="INT101-01",
        student_count=45,
        required_equipment="Máy chiếu, micro",
        lecturer="Nguyễn Văn An",
        teacher_metadata=json.dumps({
            "course_code": "INT101",
            "credits": 3,
            "cohort": "K66",
            "program": "CNTT",
        }, ensure_ascii=False),
    )

    session = SimpleNamespace(
        weekday=2,
        start_time=time(7, 0),
        end_time=time(9, 30),
        teacher_metadata=json.dumps({
            "period_start": 1,
            "period_end": 3,
            "notes": "Kiểm thử Excel",
        }, ensure_ascii=False),
    )

    payload, _, filename = render_teacher_timetable_export(
        [(session, course, None)],
        db,
        fmt="xlsx",
    )

    # Kiểm tra trực tiếp dữ liệu trong file Excel.
    workbook = load_workbook(BytesIO(payload))
    worksheet = workbook.worksheets[0]

    assert worksheet["W3"].value == 23
    assert worksheet["W4"].value == "Máy chiếu, micro"

    workbook.close()

    # Kiểm tra nhập lại file Excel có giữ được yêu cầu thiết bị.
    result = read_teacher_timetable_excel(payload, filename, db)

    assert result is not None
    assert result["errors"] == []
    assert len(result["rows"]) == 1
    assert result["rows"][0]["required_equipment"] == "Máy chiếu, micro"
def test_legacy_cams_csv_is_not_mistaken_for_teacher_csv():
    legacy_csv = (
        "class_code,course_name,lecturer,student_count,weekday,"
        "start_time,end_time,room_code\n"
        "INT101-01,Nhap mon CNTT,Nguyen Van An,45,2,"
        "07:00:00,09:30:00,\n"
    ).encode("utf-8")

    result = read_teacher_timetable_excel(
        legacy_csv,
        "legacy.csv",
        FakeDB(),
    )

    assert result is None


def test_reads_ece_timetable_with_multiline_periods_and_duplicate_instructor_rows():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Giảng dạy HK2"
    for column, value in {
        1: "Mã học phần",
        2: "Tên học phần",
        3: "Số tín chỉ",
        4: "Mã lớp học phần",
    }.items():
        worksheet.cell(2, column).value = value
    for column, value in {
        11: "Thứ",
        12: "Tiết đầu",
        13: "Tiết cuối",
    }.items():
        worksheet.cell(3, column).value = value
    parent_row = {
        1: "ECE1004",
        2: "Tin học ứng dụng trong xây dựng",
        3: 2,
        4: "ECE1004-01",
        10: 80,
        11: "6\n3",
        12: "6\n11",
        13: "8\n11",
        16: "TS.",
        17: "Nguyễn Tiến Dũng",
        18: "Trường ĐH Việt Nhật",
    }
    for column, value in parent_row.items():
        worksheet.cell(4, column).value = value
    continuation_row = {
        11: "6\n3",
        12: "6\n11",
        13: "8\n11",
        16: "TS.",
        17: "Nguyễn Ngọc Vinh",
        18: "Trường ĐH Việt Nhật",
    }
    for column, value in continuation_row.items():
        worksheet.cell(5, column).value = value
    for row_number, course_code, count, linked_code in (
        (6, "ECE3007", 70, "BCE3007"),
        (7, "BCE3007", 20, "ECE3007"),
    ):
        for column, value in {
            1: course_code,
            2: "Máy xây dựng",
            3: 2,
            4: course_code,
            10: count,
            11: "6",
            12: 1,
            13: 3,
            17: "Đoàn Văn Tú",
            27: f"Mỹ Đình bắt đầu tiết 2 (học ghép với {linked_code})",
        }.items():
            worksheet.cell(row_number, column).value = value

    output = BytesIO()
    workbook.save(output)
    workbook.close()

    result = read_teacher_timetable_excel(output.getvalue(), "ece.xlsx", FakeDB())
    assert result is not None
    assert result["errors"] == []
    assert len(result["rows"]) == 3
    assert [row["weekday"] for row in result["rows"]] == [5, 2, 5]
    assert result["rows"][0]["start_time"] == "11:15:00"
    assert result["rows"][0]["end_time"] == "14:40:00"
    metadata = json.loads(result["rows"][0]["_teacher_class_metadata_json"])
    assert metadata["co_instructors"] == ["Nguyễn Ngọc Vinh"]
    joint_class = result["rows"][2]
    assert joint_class["class_code"] == "ECE3007+BCE3007"
    assert joint_class["student_count"] == 90
    assert json.loads(joint_class["_teacher_session_metadata_json"])["combined_class_codes"] == [
        "ECE3007",
        "BCE3007",
    ]
