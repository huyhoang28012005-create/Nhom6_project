"""Import phòng học từ danh mục phòng VJU."""
from __future__ import annotations

import io
import unicodedata
from typing import Any

from openpyxl import load_workbook


ROOM_SHEET_NAME = "Du lieu"
REQUIRED_FIELDS = {
    "ma_phong",
    "co_so",
    "toa_nha",
    "tang",
    "so_phong",
    "chuc_nang_phong",
}
CAPACITY_ALIASES = {
    "suc_chua",
    "suc chua",
    "suc_chua_phong",
    "suc chua phong",
    "so_cho",
    "so cho",
    "so_cho_ngoi",
    "so cho ngoi",
    "so_ghe",
    "so ghe",
    "capacity",
}
EQUIPMENT_ALIASES = {
    "thiet_bi",
    "thiet bi",
    "trang_thiet_bi",
    "trang thiet bi",
    "co_so_vat_chat",
    "co so vat chat",
    "tien_ich",
    "tien ich",
    "equipment",
}


def _find_optional_column(worksheet, aliases: set[str]) -> int | None:
    for header_row in (2, 1):
        for column in range(1, worksheet.max_column + 1):
            raw = worksheet.cell(header_row, column).value
            if raw is None:
                continue
            key = _normalize(str(raw).strip())
            if key in aliases:
                return column
    return None


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def _to_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} phải là số nguyên")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label} phải là số nguyên") from None
    if not number.is_integer():
        raise ValueError(f"{label} phải là số nguyên")
    return int(number)


def read_room_catalog_excel(file_content: bytes) -> dict[str, Any]:
    try:
        workbook = load_workbook(io.BytesIO(file_content), data_only=True, read_only=True)
    except Exception as exc:
        return {"rows": [], "errors": [{"row": 1, "message": f"Không đọc được file Excel: {exc}"}]}

    try:
        worksheet = next(
            (sheet for sheet in workbook.worksheets if _normalize(sheet.title) == _normalize(ROOM_SHEET_NAME)),
            None,
        )
        if worksheet is None:
            return {
                "rows": [],
                "errors": [{"row": 1, "message": f"File cần có worksheet '{ROOM_SHEET_NAME}'."}],
            }

        technical_names = {
            str(worksheet.cell(2, column).value or "").strip().casefold(): column
            for column in range(1, worksheet.max_column + 1)
        }
        missing_fields = REQUIRED_FIELDS - technical_names.keys()
        if missing_fields:
            return {
                "rows": [],
                "errors": [{
                    "row": 2,
                    "message": f"Thiếu các cột kỹ thuật: {', '.join(sorted(missing_fields))}",
                }],
            }

        capacity_col = _find_optional_column(worksheet, CAPACITY_ALIASES)
        equipment_col = _find_optional_column(worksheet, EQUIPMENT_ALIASES)

        rows: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        seen_codes: set[str] = set()
        for row_number in range(3, worksheet.max_row + 1):
            values = {
                field: worksheet.cell(row_number, column).value
                for field, column in (
                    (name, technical_names[name]) for name in REQUIRED_FIELDS
                )
            }
            if all(_clean(value) is None for value in values.values()):
                continue

            try:
                room_code = _clean(values["ma_phong"])
                campus = _clean(values["co_so"])
                building_name = _clean(values["toa_nha"])
                function = _clean(values["chuc_nang_phong"])
                if not room_code or len(room_code) > 20:
                    raise ValueError("Mã phòng bắt buộc và tối đa 20 ký tự")
                if not campus or not building_name:
                    raise ValueError("Cần có Cơ sở và Tòa nhà")
                if not function:
                    raise ValueError("Thiếu Chức năng phòng")
                building = f"{campus} · {building_name}"
                if len(building) > 100:
                    raise ValueError("Cơ sở và Tòa nhà ghép lại vượt quá 100 ký tự")

                normalized_function = _normalize(function)
                if "may tinh" in normalized_function:
                    room_type = "lab"
                elif "tu hoc" in normalized_function:
                    room_type = "group"
                elif "hoc thuong" in normalized_function:
                    room_type = "classroom"
                else:
                    raise ValueError(f"Chức năng phòng chưa được hỗ trợ: {function}")

                if room_code.casefold() in seen_codes:
                    raise ValueError(f"Mã phòng {room_code} bị lặp trong file")
                seen_codes.add(room_code.casefold())

                floor = _to_int(values["tang"], "Tầng")
                room_number = _to_int(values["so_phong"], "Số phòng")

                if room_number <= 0:
                    raise ValueError("Số phòng phải là số nguyên dương")

                room_capacity: int | None = None
                if capacity_col is not None:
                    raw_cap = worksheet.cell(row_number, capacity_col).value
                    if _clean(raw_cap) is not None:
                        room_capacity = _to_int(raw_cap, "Sức chứa")
                        if room_capacity <= 0:
                            raise ValueError("Sức chứa phải là số nguyên dương")

                room_equipment: str | None = None
                if equipment_col is not None:
                    room_equipment = _clean(worksheet.cell(row_number, equipment_col).value)

                rows.append({
                    "source_row": row_number,
                    "room_code": room_code,
                    "room_number": room_number,
                    "building": building,
                    "floor": floor,
                    "room_type": room_type,
                    "capacity": room_capacity,
                    "equipment": room_equipment,
                    "notes": f"Chức năng: {function}",
                })
            except (TypeError, ValueError) as exc:
                errors.append({"row": row_number, "message": str(exc)})

        if not rows and not errors:
            errors.append({"row": 3, "message": "File chưa có dữ liệu phòng học"})
        return {"rows": rows, "errors": errors}
    finally:
        workbook.close()
