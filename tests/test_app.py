from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import catalog_path_for_schlib


class AppPathTests(unittest.TestCase):
    def test_catalog_is_always_placed_next_to_schlib(self) -> None:
        path = catalog_path_for_schlib(
            Path("E:/Altium_Data/Doc_Altium/MyLib/CustomLib/CustomLib1.SchLib")
        )

        self.assertEqual(
            path,
            Path("E:/Altium_Data/Doc_Altium/MyLib/CustomLib/Library_Catalog.db"),
        )


if __name__ == "__main__":
    unittest.main()
