from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_monkey import AltiumPcbLib, AltiumSchLib

from altium_lcsc_importer.service import LibraryImporter


def _payload() -> dict:
    return {
        "result": {
            "title": "HLK-PM01",
            "uuid": "component-id",
            "lcsc": {"number": "C209903"},
            "description": "AC/DC power module",
            "dataStr": {
                "head": {
                    "c_para": {
                        "pre": "U?",
                        "Manufacturer Part": "HLK-PM01",
                        "Manufacturer": "HI-LINK",
                        "package": "PWRM-TH_HLK-PM01",
                    }
                },
                "shape": [],
            },
            "packageDetail": {
                "title": "PWRM-TH_HLK-PM01",
                "uuid": "footprint-id",
                "dataStr": {
                    "BBox": {"x": 0, "y": 0, "width": 20, "height": 20},
                    "shape": ["PAD~RECT~10~10~4~8~1~~1~2~~0~pad~0~~Y~0"],
                },
            },
        }
    }


def _payload_with_3d() -> dict:
    payload = _payload()
    payload["result"]["packageDetail"]["dataStr"]["shape"].append(
        'SVGNODE~{"attrs":{"uuid":"model-id","title":"HLK-PM01",'
        '"c_rotation":"0,0,0","c_origin":"10,10"}}'
    )
    return payload


class _FakeApi:
    def get_component(self, _lcsc: str) -> dict:
        return _payload()

    def download_step(self, _model_uuid: str) -> bytes:
        raise AssertionError("No 3D model is expected in this fixture")


class _Fake3dApi(_FakeApi):
    def get_component(self, _lcsc: str) -> dict:
        return _payload_with_3d()

    def download_step(self, _model_uuid: str) -> bytes:
        return b"ISO-10303-21;\nTEST STEP\nEND-ISO-10303-21;\n"


class ImportRepairTests(unittest.TestCase):
    def test_assets_can_be_downloaded_as_separate_files(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            importer = LibraryImporter(api=_Fake3dApi())
            symbol_path = root / "HLK-PM01.SchLib"
            footprint_path = root / "HLK-PM01.PcbLib"
            model_path = root / "HLK-PM01.step"

            symbol = importer.download_part_asset("C209903", "symbol", symbol_path)
            footprint = importer.download_part_asset(
                "C209903", "footprint", footprint_path
            )
            model = importer.download_part_asset("C209903", "3d", model_path)

            self.assertEqual(symbol.status, "downloaded")
            self.assertIsNotNone(AltiumSchLib(symbol_path).get_symbol("HLK-PM01"))
            self.assertEqual(footprint.status, "downloaded")
            self.assertIsNotNone(
                AltiumPcbLib(footprint_path).find_footprint("PWRM-TH_HLK-PM01")
            )
            self.assertEqual(model.part.model_name, "HLK-PM01.step")
            self.assertEqual(model_path.read_bytes(), _Fake3dApi().download_step("model-id"))

    def test_asset_download_rejects_the_wrong_file_extension(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            importer = LibraryImporter(api=_FakeApi())

            with self.assertRaisesRegex(ValueError, r"\.schlib"):
                importer.download_part_asset(
                    "C209903",
                    "symbol",
                    Path(temp_dir) / "HLK-PM01.txt",
                )

    def test_symbol_can_be_imported_without_creating_pcblib(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            schlib_path = root / "CustomLib1.SchLib"
            pcblib_path = root / "CustomLib1.PcbLib"
            catalog_path = root / "Library_Catalog.db"
            importer = LibraryImporter(api=_FakeApi())

            result = importer.import_part(
                "C209903",
                schlib_path,
                pcblib_path,
                catalog_path,
                include_symbol=True,
                include_footprint=False,
                include_3d=False,
            )

            self.assertEqual(result.status, "imported")
            self.assertTrue(schlib_path.exists())
            self.assertFalse(pcblib_path.exists())
            entry = importer.catalog_lookup(catalog_path, "C209903")
            self.assertEqual(entry["Symbol Name"], "HLK-PM01")
            self.assertEqual(entry["Package / Footprint"], "")
            self.assertEqual(entry["3D Model"], "")

    def test_footprint_can_be_imported_without_creating_schlib(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            schlib_path = root / "CustomLib1.SchLib"
            pcblib_path = root / "CustomLib1.PcbLib"
            catalog_path = root / "Library_Catalog.db"
            importer = LibraryImporter(api=_FakeApi())

            result = importer.import_part(
                "C209903",
                schlib_path,
                pcblib_path,
                catalog_path,
                include_symbol=False,
                include_footprint=True,
                include_3d=False,
            )

            self.assertEqual(result.status, "imported")
            self.assertFalse(schlib_path.exists())
            self.assertTrue(pcblib_path.exists())
            entry = importer.catalog_lookup(catalog_path, "C209903")
            self.assertEqual(entry["Symbol Name"], "")
            self.assertEqual(entry["Package / Footprint"], "PWRM-TH_HLK-PM01")
            self.assertEqual(entry["3D Model"], "")

    def test_at_least_one_import_option_is_required(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            importer = LibraryImporter(api=_FakeApi())

            with self.assertRaisesRegex(ValueError, "ít nhất một mục"):
                importer.import_part(
                    "C209903",
                    root / "CustomLib1.SchLib",
                    root / "CustomLib1.PcbLib",
                    root / "Library_Catalog.db",
                    include_symbol=False,
                    include_footprint=False,
                    include_3d=False,
                )

    def test_3d_only_requires_an_existing_footprint(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            importer = LibraryImporter(api=_FakeApi())

            with self.assertRaisesRegex(ValueError, "chọn thêm Footprint"):
                importer.import_part(
                    "C209903",
                    root / "CustomLib1.SchLib",
                    root / "CustomLib1.PcbLib",
                    root / "Library_Catalog.db",
                    include_symbol=False,
                    include_footprint=False,
                    include_3d=True,
                )

    def test_missing_symbol_is_restored_without_rewriting_existing_footprint(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            root = Path(temp_dir)
            schlib_path = root / "CustomLib1.SchLib"
            pcblib_path = root / "CustomLib1.PcbLib"
            catalog_path = root / "Library_Catalog.db"
            importer = LibraryImporter(api=_FakeApi())

            first = importer.import_part(
                "C209903",
                schlib_path,
                pcblib_path,
                catalog_path,
                include_3d=False,
            )
            self.assertEqual(first.status, "imported")

            schlib = AltiumSchLib(schlib_path)
            self.assertTrue(schlib.remove_symbol("HLK-PM01"))
            schlib.save(schlib_path)
            footprint_hash = hashlib.sha256(pcblib_path.read_bytes()).digest()

            repaired = importer.import_part(
                "C209903",
                schlib_path,
                pcblib_path,
                catalog_path,
                include_3d=False,
            )

            self.assertEqual(repaired.status, "imported")
            self.assertIn("SchLib", repaired.message)
            self.assertIsNotNone(AltiumSchLib(schlib_path).get_symbol("HLK-PM01"))
            self.assertIsNotNone(
                AltiumPcbLib(pcblib_path).find_footprint("PWRM-TH_HLK-PM01")
            )
            self.assertEqual(hashlib.sha256(pcblib_path.read_bytes()).digest(), footprint_hash)


if __name__ == "__main__":
    unittest.main()
