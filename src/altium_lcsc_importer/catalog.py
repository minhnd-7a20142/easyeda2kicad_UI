from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from .converter import ConvertedPart


HEADERS = [
    "Imported At",
    "LCSC Part #",
    "MPN",
    "Manufacturer",
    "Description",
    "Package / Footprint",
    "Symbol Name",
    "3D Model",
    "SchLib Path",
    "PcbLib Path",
    "EasyEDA UUID",
    "Footprint UUID",
    "Source URL",
    "Status",
    "Warnings",
]


def find_catalog_entry(path: Path, query: str) -> dict[str, Any] | None:
    if not path.exists():
        return None
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook["Components"] if "Components" in workbook.sheetnames else workbook.active
    headers = [cell.value for cell in sheet[1]]
    wanted = query.strip().casefold()
    for values in sheet.iter_rows(min_row=2, values_only=True):
        row = dict(zip(headers, values))
        if str(row.get("LCSC Part #", "")).casefold() == wanted or str(
            row.get("MPN", "")
        ).casefold() == wanted:
            workbook.close()
            return row
    workbook.close()
    return None


def update_catalog(path: Path, part: ConvertedPart, schlib: Path, pcblib: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        workbook = load_workbook(path)
        sheet = workbook["Components"] if "Components" in workbook.sheetnames else workbook.active
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Components"
        sheet.append(HEADERS)

    header_map = {cell.value: index for index, cell in enumerate(sheet[1], start=1)}
    for header in HEADERS:
        if header not in header_map:
            sheet.cell(1, sheet.max_column + 1, header)
    header_map = {cell.value: index for index, cell in enumerate(sheet[1], start=1)}

    target_row = sheet.max_row + 1
    for row_index in range(2, sheet.max_row + 1):
        lcsc = str(sheet.cell(row_index, header_map["LCSC Part #"]).value or "")
        if lcsc.casefold() == part.lcsc.casefold():
            target_row = row_index
            break

    def portable_library_path(library: Path) -> str:
        try:
            return library.resolve().relative_to(path.parent.resolve()).as_posix()
        except ValueError:
            return library.name

    values = {
        "Imported At": datetime.now(),
        "LCSC Part #": part.lcsc,
        "MPN": part.mpn,
        "Manufacturer": part.manufacturer,
        "Description": part.description,
        "Package / Footprint": part.footprint_name,
        "Symbol Name": part.symbol_name,
        "3D Model": part.model_name if part.has_3d else "",
        "SchLib Path": portable_library_path(schlib),
        "PcbLib Path": portable_library_path(pcblib),
        "EasyEDA UUID": part.easyeda_uuid,
        "Footprint UUID": part.footprint_uuid,
        "Source URL": f"https://easyeda.com/component/{part.easyeda_uuid}",
        "Status": "Imported",
        "Warnings": " | ".join(part.warnings),
    }
    for header, value in values.items():
        sheet.cell(target_row, header_map[header], value)

    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = {
        "A": 20,
        "B": 16,
        "C": 24,
        "D": 24,
        "E": 42,
        "F": 38,
        "G": 28,
        "H": 32,
        "I": 48,
        "J": 48,
        "K": 34,
        "L": 34,
        "M": 48,
        "N": 14,
        "O": 50,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    for cell in sheet["A"][1:]:
        cell.number_format = "yyyy-mm-dd hh:mm:ss"
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    if "ComponentsTable" not in sheet.tables and sheet.max_row >= 2:
        table = Table(displayName="ComponentsTable", ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
        )
        sheet.add_table(table)
    elif "ComponentsTable" in sheet.tables:
        sheet.tables["ComponentsTable"].ref = sheet.dimensions
    workbook.save(path)

