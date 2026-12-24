from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable

from altium_monkey import AltiumSchLib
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

DB_COLUMNS = {
    "Imported At": "imported_at",
    "LCSC Part #": "lcsc",
    "MPN": "mpn",
    "Manufacturer": "manufacturer",
    "Description": "description",
    "Package / Footprint": "footprint_name",
    "Symbol Name": "symbol_name",
    "3D Model": "model_3d",
    "SchLib Path": "schlib_path",
    "PcbLib Path": "pcblib_path",
    "EasyEDA UUID": "easyeda_uuid",
    "Footprint UUID": "footprint_uuid",
    "Source URL": "source_url",
    "Status": "status",
    "Warnings": "warnings",
}


def _is_excel(path: Path) -> bool:
    return path.suffix.casefold() in {".xlsx", ".xlsm"}


def _read_excel_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook["Components"] if "Components" in workbook.sheetnames else workbook.active
        headers = [cell.value for cell in sheet[1]]
        return [dict(zip(headers, values)) for values in sheet.iter_rows(min_row=2, values_only=True)]
    finally:
        workbook.close()


def _connect_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS catalog_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS components (
            lcsc TEXT PRIMARY KEY COLLATE NOCASE,
            imported_at TEXT NOT NULL,
            mpn TEXT NOT NULL DEFAULT '',
            manufacturer TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            footprint_name TEXT NOT NULL DEFAULT '',
            symbol_name TEXT NOT NULL DEFAULT '',
            model_3d TEXT NOT NULL DEFAULT '',
            schlib_path TEXT NOT NULL DEFAULT '',
            pcblib_path TEXT NOT NULL DEFAULT '',
            easyeda_uuid TEXT NOT NULL DEFAULT '',
            footprint_uuid TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            warnings TEXT NOT NULL DEFAULT '',
            symbol_present INTEGER NOT NULL DEFAULT 0,
            footprint_present INTEGER NOT NULL DEFAULT 0,
            model_3d_present INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    connection.execute(
        "INSERT OR REPLACE INTO catalog_metadata(key, value) VALUES('schema_version', '1')"
    )
    connection.commit()
    return connection


@contextmanager
def _database(path: Path):
    connection = _connect_database(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _normalise_datetime(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="milliseconds")
    if value:
        return str(value)
    return datetime.now().isoformat(timespec="milliseconds")


def _public_row_to_database(row: dict[str, Any]) -> dict[str, Any]:
    values = {
        column: row.get(header) if row.get(header) is not None else ""
        for header, column in DB_COLUMNS.items()
    }
    values["imported_at"] = _normalise_datetime(row.get("Imported At"))
    values["lcsc"] = str(values["lcsc"]).strip().upper()
    values["symbol_present"] = int(bool(values["symbol_name"]))
    values["footprint_present"] = int(bool(values["footprint_name"]))
    values["model_3d_present"] = int(bool(values["model_3d"]))
    return values


def _database_row_to_public(row: sqlite3.Row) -> dict[str, Any]:
    return {header: row[column] for header, column in DB_COLUMNS.items()}


def _upsert_database_row(connection: sqlite3.Connection, values: dict[str, Any]) -> None:
    columns = [*DB_COLUMNS.values(), "symbol_present", "footprint_present", "model_3d_present"]
    placeholders = ", ".join("?" for _ in columns)
    assignments = ", ".join(
        f"{column}=excluded.{column}" for column in columns if column != "lcsc"
    )
    connection.execute(
        f"""
        INSERT INTO components ({', '.join(columns)})
        VALUES ({placeholders})
        ON CONFLICT(lcsc) DO UPDATE SET {assignments}
        """,
        [values[column] for column in columns],
    )


def _symbol_parameters(symbol: Any) -> dict[str, str]:
    parameters: dict[str, str] = {}
    for parameter in symbol.parameters:
        name = str(getattr(parameter, "name", "") or "").strip()
        text = str(getattr(parameter, "text", "") or "").strip()
        if name and name.casefold() not in parameters:
            parameters[name.casefold()] = text
    return parameters


def _symbol_footprint_name(symbol: Any) -> str:
    candidates: list[tuple[bool, str]] = []
    seen: set[str] = set()
    for impl_params in symbol.impl_params:
        implementation = getattr(impl_params, "parent", None)
        model_type = str(getattr(implementation, "model_type", "") or "")
        model_name = str(getattr(implementation, "model_name", "") or "").strip()
        if model_type.casefold() != "pcblib" or not model_name:
            continue
        key = model_name.casefold()
        if key in seen:
            continue
        seen.add(key)
        candidates.append((bool(getattr(implementation, "is_current", False)), model_name))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _easyeda_uuid(source_url: str) -> str:
    if "easyeda.com/component/" not in source_url.casefold():
        return ""
    return source_url.rstrip("/").rsplit("/", 1)[-1]


def scan_schlib_catalog_rows(
    catalog_path: Path,
    schlib_path: Path,
    pcblib_path: Path,
    *,
    created_at: datetime,
) -> list[dict[str, Any]]:
    schlib = AltiumSchLib(schlib_path)
    rows: list[dict[str, Any]] = []
    for symbol in schlib.symbols:
        parameters = _symbol_parameters(symbol)
        lcsc = parameters.get("lcsc part #", "").upper()
        if not re.fullmatch(r"C\d+", lcsc, flags=re.IGNORECASE):
            continue
        source_url = parameters.get("easyeda url", "")
        comment = parameters.get("comment", "")
        mpn = parameters.get("manufacturer part", "") or (
            comment if comment not in {"", "*"} else symbol.name
        )
        rows.append(
            {
                "Imported At": created_at,
                "LCSC Part #": lcsc,
                "MPN": mpn,
                "Manufacturer": parameters.get("manufacturer", ""),
                "Description": str(getattr(symbol, "description", "") or ""),
                "Package / Footprint": _symbol_footprint_name(symbol),
                "Symbol Name": symbol.name,
                "3D Model": "",
                "SchLib Path": _portable_library_path(schlib_path, catalog_path),
                "PcbLib Path": _portable_library_path(pcblib_path, catalog_path),
                "EasyEDA UUID": _easyeda_uuid(source_url),
                "Footprint UUID": "",
                "Source URL": source_url,
                "Status": "Scanned from SchLib",
                "Warnings": "",
            }
        )
    return rows


def create_catalog_from_schlib(
    database_path: Path,
    schlib_path: Path,
    pcblib_path: Path,
    *,
    created_at: datetime | None = None,
) -> int:
    if database_path.exists():
        raise FileExistsError(f"Catalog đã tồn tại: {database_path}")
    if not schlib_path.exists():
        raise FileNotFoundError(f"Không tìm thấy SchLib: {schlib_path}")
    catalog_created_at = created_at or datetime.now().astimezone()
    rows = scan_schlib_catalog_rows(
        database_path,
        schlib_path,
        pcblib_path,
        created_at=catalog_created_at,
    )
    with _database(database_path) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO catalog_metadata(key, value) VALUES(?, ?)",
            ("created_at", catalog_created_at.isoformat(timespec="milliseconds")),
        )
        connection.execute(
            "INSERT OR REPLACE INTO catalog_metadata(key, value) VALUES(?, ?)",
            ("source_schlib", str(schlib_path.resolve())),
        )
        for row in rows:
            _upsert_database_row(connection, _public_row_to_database(row))
        stored_count = connection.execute("SELECT COUNT(*) FROM components").fetchone()[0]
    return int(stored_count)


def find_catalog_entry(path: Path, query: str) -> dict[str, Any] | None:
    wanted = query.strip()
    if not wanted:
        return None
    if _is_excel(path):
        for row in _read_excel_rows(path):
            if str(row.get("LCSC Part #", "")).casefold() == wanted.casefold() or str(
                row.get("MPN", "")
            ).casefold() == wanted.casefold():
                return row
        return None

    with _database(path) as connection:
        row = connection.execute(
            """
            SELECT * FROM components
            WHERE lcsc = ? COLLATE NOCASE OR mpn = ? COLLATE NOCASE
            LIMIT 1
            """,
            (wanted, wanted),
        ).fetchone()
        return _database_row_to_public(row) if row else None


def list_catalog_entries(path: Path) -> list[dict[str, Any]]:
    if _is_excel(path):
        return _read_excel_rows(path)
    with _database(path) as connection:
        rows = connection.execute(
            "SELECT * FROM components ORDER BY imported_at DESC, lcsc COLLATE NOCASE"
        ).fetchall()
        return [_database_row_to_public(row) for row in rows]


def _portable_library_path(library: Path, catalog_path: Path) -> str:
    try:
        return library.resolve().relative_to(catalog_path.parent.resolve()).as_posix()
    except ValueError:
        return str(library.resolve())


def _part_row(
    catalog_path: Path,
    part: ConvertedPart,
    schlib: Path,
    pcblib: Path,
) -> dict[str, Any]:
    return {
        "Imported At": datetime.now(),
        "LCSC Part #": part.lcsc,
        "MPN": part.mpn,
        "Manufacturer": part.manufacturer,
        "Description": part.description,
        "Package / Footprint": part.footprint_name,
        "Symbol Name": part.symbol_name,
        "3D Model": part.model_name if part.has_3d else "",
        "SchLib Path": _portable_library_path(schlib, catalog_path),
        "PcbLib Path": _portable_library_path(pcblib, catalog_path),
        "EasyEDA UUID": part.easyeda_uuid,
        "Footprint UUID": part.footprint_uuid,
        "Source URL": f"https://easyeda.com/component/{part.easyeda_uuid}",
        "Status": "Imported",
        "Warnings": " | ".join(part.warnings),
    }


def update_catalog(path: Path, part: ConvertedPart, schlib: Path, pcblib: Path, *, reference_path=None) -> None:
    row = _part_row(reference_path or path, part, schlib, pcblib)
    if _is_excel(path):
        rows = _read_excel_rows(path)
        replacement_index = next(
            (
                index
                for index, existing in enumerate(rows)
                if str(existing.get("LCSC Part #", "")).casefold() == part.lcsc.casefold()
            ),
            None,
        )
        if replacement_index is None:
            rows.append(row)
        else:
            rows[replacement_index] = row
        _write_excel(path, rows)
        return

    values = _public_row_to_database(row)
    with _database(path) as connection:
        _upsert_database_row(connection, values)


def export_catalog_to_excel(catalog_path: Path, excel_path: Path) -> None:
    _write_excel(excel_path, list_catalog_entries(catalog_path))


def _write_excel(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Components"
    sheet.append(HEADERS)
    for row in rows:
        sheet.append([row.get(header, "") for header in HEADERS])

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

    if sheet.max_row >= 2:
        table = Table(displayName="ComponentsTable", ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
        )
        sheet.add_table(table)
    workbook.save(path)
