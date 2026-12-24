"""Offline checks using synthetic data and the included passive profiles."""

from pathlib import Path
import sys
import unittest
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "workbench")]
from standardize import (
    LIBS,
    TYPES,
    Importer,
    c,
    copy_fp,
    inspect_part,
    service,
    validate,
)
from market import money


def sample():
    def pin(num, name):
        return f"P~show~1~{num}~0~0~180~id{num}~0^^0~0^^M 0 0 h 10~#000000^^0~10~3~0~{name}~start~~~#000000^^0~0~-1~0~{num}~end~~~#000000^^0~2~0^^0~M 5 3 L 8 0 L 5 -3"

    return {
        "result": {
            "title": "Demo",
            "lcsc": {"number": "C12345"},
            "dataStr": {
                "head": {
                    "c_para": {
                        "pre": "D?",
                        "Manufacturer Part": "Demo",
                        "package": "SOD",
                    }
                },
                "shape": [pin("1", "K"), pin("2", "A")],
            },
            "packageDetail": {
                "dataStr": {
                    "shape": ["PAD~RECT~0~0~4~5~1~~1", "PAD~RECT~10~0~4~5~1~~2"]
                }
            },
        }
    }


class StandardTests(unittest.TestCase):
    def test_polarity_and_profile_isolation(self):
        payload = sample()
        self.assertEqual(inspect_part(payload)["pos"], "2")
        api = Importer()
        opt = dict(
            pre="D?",
            family="D",
            symbol="D_Demo",
            foot="F_Demo",
            positive="2",
            confirm=False,
            mpn="Demo",
            manufacturer="Example",
            description="Diode",
            comment="Test",
            params={"Value": "example"},
            span=400,
        )
        with self.assertRaises(ValueError):
            validate(opt, payload)
        opt["confirm"] = True
        api.profiles["C12345"] = (opt, payload)
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / "Demo.SchLib"
            api.download_part_asset("C12345", "symbol", dest)
            sym = service.AltiumSchLib(dest).get_symbol("D_Demo")
            self.assertEqual({p.designator for p in sym.pins}, {"1", "2"})
            self.assertEqual(
                next(p.text for p in sym.parameters if p.name == "Comment"), "Test"
            )
            self.assertEqual(inspect_part(payload)["mpn"], "Demo")

    def test_templates_preserve_model(self):
        self.assertEqual(len(LIBS), 16)
        with tempfile.TemporaryDirectory() as root:
            for name, path in LIBS.items():
                with self.subTest(name=name):
                    dest = Path(root) / "demo.PcbLib"
                    lib = service.AltiumPcbLib()
                    part = c.ConvertedPart(
                        "C12345", "Demo", "Example", "test", "SYM", "FP", "x", "y"
                    )
                    copy_fp(lib, part, dict(library=str(path), source=name))
                    lib.save(dest)
                    saved = service.AltiumPcbLib(dest)
                    self.assertEqual(
                        {p.designator for p in saved.find_footprint("FP").pads},
                        {"1", "2"},
                    )
                    self.assertEqual(
                        saved.get_embedded_model_payload(0),
                        service.AltiumPcbLib(path).get_embedded_model_payload(0),
                    )

    def test_unavailable_tiers(self):
        self.assertEqual(money([(20, 100, 0.12)], 1), "—")
        self.assertEqual(money([(20, 100, 0.12)], 100), "0.12")
        self.assertEqual(money([(20, 100, 0.12)], 101), "—")
