from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from unittest.mock import patch

from app import catalog_path_for_schlib, safe_download_stem, user_config_path


class AppPathTests(unittest.TestCase):
    def test_catalog_is_always_placed_next_to_schlib(self) -> None:
        path = catalog_path_for_schlib(
            Path("E:/Altium_Data/Doc_Altium/MyLib/CustomLib/CustomLib1.SchLib")
        )

        self.assertEqual(
            path,
            Path("E:/Altium_Data/Doc_Altium/MyLib/CustomLib/Library_Catalog.db"),
        )

    def test_user_config_is_stored_outside_the_install_directory(self) -> None:
        with patch.dict("os.environ", {"LOCALAPPDATA": "C:/Users/example/AppData/Local"}):
            self.assertEqual(
                user_config_path(),
                Path("C:/Users/example/AppData/Local/EasyEDA2Altium/library-targets.json"),
            )

    def test_download_filename_removes_windows_reserved_characters(self) -> None:
        self.assertEqual(safe_download_stem('Part:1/2*?"'), "Part_1_2___")


if __name__ == "__main__":
    unittest.main()
