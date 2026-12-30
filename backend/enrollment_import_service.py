"""Dịch vụ đọc file Excel (.xlsx) và CSV (.csv) đăng ký sinh viên – lớp học phần."""

from __future__ import annotations

import csv
import unicodedata
from io import BytesIO, StringIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

HEADER_ALIASES: dict[str, set[str]] = {
    "student_code": {
        "student_code",
        "student code",
        "mssv",
        "msv",
        "ma_sinh_vien",
        "ma sinh vien",
        "ma_sv",
        "ma sv",
    },
    "class_code": {
        "class_code",
        "class code",
        "ma_lop",
        "ma lop",
        "ma_lop_hoc_phan",
        "ma lop hoc phan",
        "ma_lhp",
        "ma lhp",
    },
    "student_name": {
        "student_name",
        "student name",
        "ho_ten",
        "ho ten",
        "ho_va_ten",
        "ho va ten",
        "ten_sinh_vien",
        "ten sinh vien",
        "ten sv",
    },
    "administrative_class": {
        "administrative_class",
        "administrative class",
        "lop_hanh_chinh",
        "lop hanh chinh",
        "lop_hc",
        "lop hc",
        "lop_khoa_hoc",
        "lop khoa hoc",
        "lop",
    },
    "department": {
        "department",
        "khoa",
        "don_vi",
        "don vi",
        "vien",
        "khoa / vien",
        "khoa/vien",
    },
}

TEMPLATE_HEADERS = [
    "student_code",
    "class_code",
    "student_name",
    "administrative_class",
    "department",
]


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.replace("đ", "d").replace("-", " ").split())


def _clean_text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value).strip()
    return text or None


def _resolve_header_map(raw_headers: list[Any] | tuple[Any, ...]) -> dict[str, int]:
    positions: dict[str, int] = {}
    for idx, val in enumerate(raw_headers):
        if val is None:
            continue
        key = _normalize(str(val))
        for canonical, aliases in HEADER_ALIASES.items():
            if key in aliases and canonical not in positions:
                positions[canonical] = idx
                break
    return positions


def _extract_raw_rows(
    file_content: bytes,
    filename: str,
) -> tuple[list[Any], list[tuple[Any, ...]]]:
    if filename.lower().endswith(".csv"):
        text = file_content.decode("utf-8-sig")
        reader = list(csv.reader(StringIO(text)))
        if not reader:
            return [], []
        return reader[0], [tuple(row) for row in reader[1:]]

    workbook = load_workbook(BytesIO(file_content), read_only=True, data_only=True)
    try:
        worksheet = next(
            (
                ws
                for ws in workbook.worksheets
                if any(
                    kw in _normalize(ws.title)
                    for kw in ("sinh vien", "enrollment", "dang ky")
                )
            ),
            workbook.active,
        )
        if worksheet is None:
            raise ValueError("File Excel không có worksheet")
        all_rows = list(worksheet.iter_rows(values_only=True))
        if not all_rows:
            return [], []
        return list(all_rows[0]), [tuple(row) for row in all_rows[1:]]
    finally:
        workbook.close()


def read_enrollment_file(
    file_content: bytes,
    filename: str = "enrollments.xlsx",
) -> dict[str, list[dict[str, Any]]]:
    """Đọc và kiểm tra cú pháp file danh sách sinh viên – lớp học phần."""
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    try:
        raw_headers, data_rows = _extract_raw_rows(file_content, filename)
        if not raw_headers:
            return {
                "rows": [],
                "errors": [{"row": 1, "message": "File không có dòng tiêu đề cột"}],
            }

        col = _resolve_header_map(raw_headers)
        missing: list[str] = []
        if "student_code" not in col:
            missing.append("student_code (MSSV)")
        if "class_code" not in col:
            missing.append("class_code (Mã lớp học phần)")

        if missing:
            return {
                "rows": [],
                "errors": [
                    {
                        "row": 1,
                        "message": "Thiếu các cột bắt buộc: " + ", ".join(missing),
                    }
                ],
            }

        def cell(values: tuple[Any, ...], name: str) -> Any:
            idx = col.get(name)
            if idx is None or idx >= len(values):
                return None
            return values[idx]

        for row_number, values in enumerate(data_rows, start=2):
            if all(_clean_text(v) is None for v in values):
                continue

            try:
                student_code = _clean_text(cell(values, "student_code"))
                class_code = _clean_text(cell(values, "class_code"))
                student_name = _clean_text(cell(values, "student_name"))
                administrative_class = _clean_text(cell(values, "administrative_class"))
                department = _clean_text(cell(values, "department"))

                if not student_code:
                    raise ValueError("Thiếu MSSV (student_code)")
                if len(student_code) > 30:
                    raise ValueError("MSSV vượt quá 30 ký tự")
                if not class_code:
                    raise ValueError("Thiếu mã lớp học phần (class_code)")
                if len(class_code) > 30:
                    raise ValueError("Mã lớp học phần vượt quá 30 ký tự")
                if student_name and len(student_name) > 100:
                    raise ValueError("Họ tên sinh viên vượt quá 100 ký tự")
                if administrative_class and len(administrative_class) > 50:
                    raise ValueError("Lớp hành chính vượt quá 50 ký tự")
                if department and len(department) > 100:
                    raise ValueError("Khoa/đơn vị vượt quá 100 ký tự")

                rows.append(
                    {
                        "source_row": row_number,
                        "student_code": student_code,
                        "class_code": class_code,
                        "student_name": student_name,
                        "administrative_class": administrative_class,
                        "department": department,
                    }
                )
            except (ValueError, TypeError) as exc:
                errors.append({"row": row_number, "message": str(exc)})

    except Exception as exc:
        return {
            "rows": [],
            "errors": [{"row": 0, "message": f"Không thể đọc file: {exc}"}],
        }

    if not rows and not errors:
        errors.append({"row": 2, "message": "File chưa có dữ liệu sinh viên – lớp học phần"})

    return {"rows": rows, "errors": errors}


def build_enrollment_template_xlsx() -> bytes:
    """Tạo file mẫu Excel cho import danh sách sinh viên – lớp học phần."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Dang ky lop"

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(TEMPLATE_HEADERS)
    for col_idx in range(1, len(TEMPLATE_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    sample_rows = [
        ["21021234", "CSE3077-T1", "Nguyễn Minh Anh", "K66-CNTT2", "Công nghệ thông tin"],
        ["21021234", "CSE2010-T1", "Nguyễn Minh Anh", "K66-CNTT2", "Công nghệ thông tin"],
        ["SV001", "CSE3077-T1", "Trần Quốc Khánh", "K67-CNTT1", "Công nghệ thông tin"],
    ]
    for row in sample_rows:
        ws.append(row)
        ws.cell(row=ws.max_row, column=1).number_format = "@"

    widths = [18, 18, 26, 22, 26]
    for col_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + col_idx)].width = width

    buf = BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()
