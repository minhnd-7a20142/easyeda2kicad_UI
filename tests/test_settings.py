from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_lcsc_importer.settings import (
    load_library_targets,
    save_download_directory,
    save_library_target,
)


class LibraryTargetSettingsTests(unittest.TestCase):
    def test_each_save_button_updates_its_path_and_preserves_the_other(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            config = Path(temp_dir) / "library-targets.local.json"
            schlib = Path("E:/Libraries/CustomLib1.SchLib")
            pcblib = Path("E:/Libraries/CustomLib1.PcbLib")

            save_library_target(config, "schlib", schlib)
            save_library_target(config, "pcblib", pcblib)
            loaded = load_library_targets(config)

            self.assertEqual(loaded.schlib, str(schlib))
            self.assertEqual(loaded.pcblib, str(pcblib))
            self.assertTrue(loaded.updatedAt)

    def test_download_directory_is_remembered_without_losing_library_paths(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            config = Path(temp_dir) / "library-targets.local.json"
            schlib = Path("E:/Libraries/CustomLib1.SchLib")
            download_dir = Path("E:/Downloads/EasyEDA")

            save_library_target(config, "schlib", schlib)
            save_download_directory(config, download_dir)
            loaded = load_library_targets(config)

            self.assertEqual(loaded.schlib, str(schlib))
            self.assertEqual(loaded.download_dir, str(download_dir))

    def test_wrong_library_extension_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / ".tools") as temp_dir:
            config = Path(temp_dir) / "library-targets.local.json"

            with self.assertRaisesRegex(ValueError, "schlib"):
                save_library_target(config, "schlib", Path("E:/Libraries/not-a-library.txt"))


if __name__ == "__main__":
    unittest.main()
