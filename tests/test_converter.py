from __future__ import annotations

import unittest
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_monkey import Rotation90

from altium_lcsc_importer.converter import (
    ALTIUM_SYMBOL_BORDER_COLOR,
    ALTIUM_SYMBOL_BODY_COLOR,
    ConvertedPart,
    EasyEdaConverter,
    _layout_symbol_pins,
)


class _CapturedSymbol:
    def __init__(self) -> None:
        self.rectangles: list[tuple[tuple, dict]] = []
        self.pins = []

    def add_designator(self, *args, **kwargs) -> None:
        pass

    def add_parameter(self, *args, **kwargs) -> None:
        pass

    def add_rectangle(self, *args, **kwargs) -> None:
        self.rectangles.append((args, kwargs))

    def add_pin(self, pin) -> None:
        self.pins.append(pin)

    def add_footprint(self, *args, **kwargs) -> None:
        pass


class _CapturedSchLib:
    def __init__(self) -> None:
        self.symbol = _CapturedSymbol()

    def add_symbol(self, *args, **kwargs) -> _CapturedSymbol:
        return self.symbol


class _CapturedFootprint:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def set_parameter(self, *args, **kwargs) -> None:
        pass

    def __getattr__(self, name):
        if not name.startswith("add_"):
            raise AttributeError(name)

        def capture(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return capture


class _CapturedPcbLib:
    def __init__(self) -> None:
        self.footprint = _CapturedFootprint()

    def add_footprint(self, *args, **kwargs) -> _CapturedFootprint:
        return self.footprint


class ConverterSymbolTests(unittest.TestCase):
    def test_layout_matches_easyeda_loader_grid_algorithm(self) -> None:
        data = {
            "head": {"x": 400, "y": 300},
            "shape": [
                "R~325~205~2~2~150~190~#880000~1~0~none~body~0~",
                "R~350~220~2~2~20~20~#880000~1~0~none~detail~0~",
                (
                    "P~show~0~1~315~265~180~pin~0^^315~265^^M315,265h10~#880000"
                    "^^1~328.7~269~0~LNA_IN~start~~~#0000FF"
                    "^^1~324.5~264~0~1~end~~~#0000FF"
                ),
                (
                    "P~show~0~24~485~265~0~pin~0^^485~265^^M485,265h-10~#880000"
                    "^^1~471.3~269~0~SPIQ~end~~~#0000FF"
                    "^^1~475.5~264~0~24~start~~~#0000FF"
                ),
                (
                    "P~show~0~25~435~195~90~pin~0^^435~195^^M435,195v10~#880000"
                    "^^1~437~208.7~270~GPIO18~end~~~#0000FF"
                    "^^1~434~204.5~270~25~start~~~#0000FF"
                ),
                (
                    "P~show~0~16~435~405~270~pin~0^^435~405^^M435,405v-10~#880000"
                    "^^1~438~392~270~GPIO10~start~~~#0000FF"
                    "^^1~434~394.5~270~16~end~~~#0000FF"
                ),
            ],
        }
        width, height, placed = _layout_symbol_pins(data["shape"])
        self.assertEqual((width, height), (1000, 1000))
        self.assertEqual(
            [(pin["designator"], x, y, orientation) for pin, x, y, orientation in placed],
            [
                ("25", 400, 1000, Rotation90.DEG_90),
                ("1", 0, 500, Rotation90.DEG_180),
                ("24", 1000, 500, Rotation90.DEG_0),
                ("16", 400, 0, Rotation90.DEG_270),
            ],
        )

    def test_symbol_uses_easyeda_loader_body_and_pin_format(self) -> None:
        data = {
            "head": {"x": 400, "y": 300},
            "shape": [
                "R~325~205~2~2~150~190~#880000~1~0~none~body~0~",
                (
                    "P~show~0~1~315~265~180~pin~0^^315~265^^M315,265h10~#880000"
                    "^^1~328.7~269~0~LNA_IN~start~~~#0000FF"
                    "^^1~324.5~264~0~1~end~~~#0000FF"
                ),
            ],
        }
        part = ConvertedPart("C2838500", "ESP32-C3", "ESPRESSIF", "", "ESP32-C3", "QFN", "", "")
        schlib = _CapturedSchLib()

        EasyEdaConverter(lambda _: b"")._convert_symbol(data, schlib, part, "parts.PcbLib", {})

        rectangle_args, rectangle_options = schlib.symbol.rectangles[0]
        self.assertEqual(rectangle_args, (0, 200, 900, 0))
        self.assertEqual(rectangle_options["color"], ALTIUM_SYMBOL_BORDER_COLOR)
        self.assertEqual(rectangle_options["area_color"], ALTIUM_SYMBOL_BODY_COLOR)
        self.assertTrue(rectangle_options["is_solid"])

        pins = schlib.symbol.pins
        self.assertEqual(len(pins), 1)
        self.assertEqual(pins[0].orientation, Rotation90.DEG_180)
        self.assertEqual(pins[0].length_mils, 200.0)
        self.assertEqual((pins[0].location.x, pins[0].location.y), (0, 10))


class ConverterFootprintTests(unittest.TestCase):
    def test_footprint_primitives_match_easyeda_loader_fields(self) -> None:
        data = {
            "BBox": {"x": 0, "y": 0, "width": 20, "height": 20},
            "shape": [
                "PAD~RECT~10~10~4~8~1~~1~2~~30~pad~6~~Y~0",
                "RECT~2~2~4~6~3~rect~0~1",
                "TEXT~N~10~10~1~45~~3~~5~REF**~~show~text~0",
                "VIA~10~10~20~~4~via~0",
                "ARC~1~3~~M 20 10 A 10 10 0 0 1 10 20~~arc~0",
            ],
        }
        part = ConvertedPart("C1", "PART", "", "", "PART", "PKG", "", "")
        pcblib = _CapturedPcbLib()

        EasyEdaConverter(lambda _: b"")._convert_footprint(data, pcblib, part, include_3d=False)

        calls = {name: (args, options) for name, args, options in pcblib.footprint.calls if name != "add_track"}
        pad = calls["add_pad"][1]
        self.assertEqual(pad["rotation_degrees"], 30.0)
        self.assertEqual(pad["slot_length_mils"], 60.0)
        self.assertEqual(pad["slot_rotation_degrees"], 90.0)

        tracks = [call for call in pcblib.footprint.calls if call[0] == "add_track"]
        self.assertEqual(len(tracks), 4)

        text = calls["add_text"][1]
        self.assertEqual(text["text"], "REF**")
        self.assertEqual(text["position_mils"], (0.0, 0.0))
        self.assertEqual(text["rotation_degrees"], 45.0)

        via = calls["add_via"][1]
        self.assertEqual(via["diameter_mils"], 200.0)
        self.assertEqual(via["hole_size_mils"], 80.0)

        arc = calls["add_arc"][1]
        self.assertAlmostEqual(arc["center_mils"][0], 0.0)
        self.assertAlmostEqual(arc["center_mils"][1], 0.0)
        self.assertAlmostEqual(arc["radius_mils"], 100.0)
        self.assertEqual(part.warnings, [])

    def test_3d_download_failure_keeps_import_and_reports_a_clear_warning(self) -> None:
        data = {
            "BBox": {"x": 0, "y": 0, "width": 20, "height": 20},
            "shape": [
                'SVGNODE~{"attrs":{"uuid":"model-id","title":"Body",'
                '"c_rotation":"0,0,0","c_origin":"10,10"}}'
            ],
        }
        part = ConvertedPart("C1", "PART", "", "", "PART", "PKG", "", "")
        pcblib = _CapturedPcbLib()

        def fail_download(_model_uuid: str) -> bytes:
            raise RuntimeError("Không tải được model 3D; hãy kiểm tra Internet/DNS.")

        EasyEdaConverter(fail_download)._convert_footprint(data, pcblib, part, include_3d=True)

        self.assertEqual(
            part.warnings,
            ["Bỏ qua model 3D: Không tải được model 3D; hãy kiểm tra Internet/DNS."],
        )


if __name__ == "__main__":
    unittest.main()
