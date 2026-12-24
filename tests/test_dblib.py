import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "workbench"), str(root / "src")]
import db_library as d
from openpyxl import load_workbook


class DatabaseLibrary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(d.store, "HOME", self.root))
        self.api = d.st.Importer()
        self.width = 3
        self.api.api.get_component = self.fixture
        self.api.api.download_step = lambda _: b"ISO-10303-21;TEST STEP;"

    def fixture(self, code):
        p = {
            "pre": "R?",
            "package": "R0603",
            "Manufacturer Part": "PN" + code,
            "Value": "10k" if code == "C1001" else "1k",
        }
        pins = [
            f"P~show~1~{i}~0~0~0~p~0^^0~0^^M 0 0 h10^^0~0~0~0~{i}^^0~0~0~0~{i}"
            for i in (1, 2)
        ]
        pads = [
            f"PAD~RECT~{i * 6}~10~{self.width}~4~1~~{i}~0~~0~pad{i}~0~~Y~0"
            for i in (1, 2)
        ]
        pads.append(
            'SVGNODE~{"attrs":{"uuid":"model","title":"R0603","c_rotation":"0,0,0","c_origin":"10,10"}}'
        )
        return {
            "result": {
                "lcsc": {"number": code},
                "dataStr": {"head": {"c_para": p}, "shape": pins},
                "packageDetail": {
                    "dataStr": {
                        "BBox": {"x": 0, "y": 0, "width": 20, "height": 20},
                        "shape": pads,
                    }
                },
            }
        }

    def plan(self, code, **kw):
        return d.prepare(self.api, self.root, code, **kw)

    def test_shared(self):
        d.commit(self.plan("C1001"))
        second = self.plan("C1002", only=True)
        self.assertFalse(second.news or second.newf)
        self.assertNotIn(0, second.changes)
        self.assertNotIn(1, second.changes)
        d.commit(second)
        wb = load_workbook(self.root / "Parts.xlsx", read_only=True)
        self.addCleanup(wb.close)
        rows = list(wb.active.values)
        self.assertEqual([r[4] for r in rows[1:]], ["10k", "1k"])
        self.assertEqual(rows[1][7:11], rows[2][7:11])
        self.assertNotEqual(rows[1][0], rows[2][0])
        with self.assertRaises(ValueError):
            self.plan("C1002")

    def test_mismatch(self):
        d.commit(self.plan("C1001"))
        self.width = 5
        with self.assertRaises(ValueError):
            self.plan("C1002", only=True)
        self.assertTrue(self.plan("C1002").newf)

    def test_stale(self):
        old = self.plan("C1001")
        d.commit(self.plan("C1002"))
        with self.assertRaises(ValueError):
            d.commit(old)
        with self.assertRaises(ValueError):
            self.plan("C1003", internal="RES-00001")

    def test_model_change(self):
        d.commit(self.plan("C1001"))
        self.api.api.download_step = lambda _: b"ISO-10303-21;DIFFERENT;"
        self.assertTrue(self.plan("C1002").newf)
