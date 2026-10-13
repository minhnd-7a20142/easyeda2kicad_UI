from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

from altium_monkey import AltiumSchLib
from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_lcsc_importer.catalog import (
    create_catalog_from_schlib,
    export_catalog_to_excel,
    find_catalog_entry,
    list_catalog_entries,
    update_catalog,
)
from altium_lcsc_importer.converter import ConvertedPart


class CatalogDatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(dir=ROOT / ".tools")
        self.root = Path(self.temp_dir.name)
        self.database = self.root / "Library_Catalog.db"
        self.part = ConvertedPart(
            lcsc="C209903",
            mpn="HLK-PM01",
            manufacturer="HI-LINK",
            description="AC/DC power module",
            symbol_name="HLK-PM01",
            footprint_name="PWRM-TH_HLK-PM01",
            easyeda_uuid="component-id",
            footprint_uuid="footprint-id",
            has_3d=True,
            model_name="HLK-PM01.step",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_sqlite_catalog_can_update_while_another_reader_is_open(self) -> None:
        list_catalog_entries(self.database)
        reader = sqlite3.connect(self.database)
        try:
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM components").fetchall()

            update_catalog(
                self.database,
                self.part,
                self.root / "CustomLib1.SchLib",
                self.root / "CustomLib1.PcbLib",
            )
        finally:
            reader.close()

        entry = find_catalog_entry(self.database, "HLK-PM01")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["LCSC Part #"], "C209903")
        self.assertEqual(entry["3D Model"], "HLK-PM01.step")

    def test_database_is_exported_as_a_formatted_excel_snapshot(self) -> None:
        update_catalog(
            self.database,
            self.part,
            self.root / "CustomLib1.SchLib",
            self.root / "CustomLib1.PcbLib",
        )
        destination = self.root / "catalog-export.xlsx"

        export_catalog_to_excel(self.database, destination)

        workbook = load_workbook(destination, read_only=True, data_only=True)
        try:
            sheet = workbook["Components"]
            self.assertEqual(sheet["B2"].value, "C209903")
            self.assertEqual(sheet["C2"].value, "HLK-PM01")
        finally:
            workbook.close()

    def test_new_catalog_scans_schlib_and_does_not_import_adjacent_excel(self) -> None:
        legacy_excel = self.database.with_suffix(".xlsx")
        update_catalog(
            legacy_excel,
            self.part,
            self.root / "CustomLib1.SchLib",
            self.root / "CustomLib1.PcbLib",
        )
        schlib_path = self.root / "CustomLib1.SchLib"
        pcblib_path = self.root / "CustomLib1.PcbLib"
        schlib = AltiumSchLib(show_comments_designators=True)
        symbol = schlib.add_symbol("SCANNED-PART", "Scanned description")
        symbol.add_designator("U?", 0, 300)
        symbol.add_parameter("Comment", "SCANNED-PART")
        symbol.add_parameter("LCSC Part #", "C123")
        symbol.add_parameter("Manufacturer", "ACME")
        symbol.add_parameter("Manufacturer Part", "SCANNED-PART")
        symbol.add_parameter(
            "EasyEDA URL", "https://easyeda.com/component/scanned-component-id"
        )
        symbol.add_footprint("SCANNED-FP", library_name=str(pcblib_path), is_current=True)
        symbol_without_lcsc = schlib.add_symbol("MANUAL-PART", "Manual part")
        symbol_without_lcsc.add_designator("U?", 0, 300)
        schlib.save(schlib_path)
        created_at = datetime(2026, 10, 13, 9, 30, tzinfo=timezone.utc)

        count = create_catalog_from_schlib(
            self.database,
            schlib_path,
            pcblib_path,
            created_at=created_at,
        )
        entries = list_catalog_entries(self.database)

        self.assertEqual(count, 1)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["LCSC Part #"], "C123")
        self.assertEqual(entries[0]["Symbol Name"], "SCANNED-PART")
        self.assertEqual(entries[0]["Package / Footprint"], "SCANNED-FP")
        self.assertEqual(
            entries[0]["Imported At"], created_at.isoformat(timespec="milliseconds")
        )


if __name__ == "__main__":
    unittest.main()
