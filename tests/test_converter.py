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
    ALTIUM_SYMBOL_BODY_COLOR,
    ConvertedPart,
    EasyEdaConverter,
)


class _CapturedSymbol:
    def __init__(self) -> None:
        self.rectangles: list[tuple[tuple, dict]] = []
        self.round_rectangles: list[tuple[tuple, dict]] = []
        self.polylines: list[tuple[tuple, dict]] = []
        self.ellipses: list[tuple[tuple, dict]] = []
        self.pins = []

    def add_designator(self, *args, **kwargs) -> None:
        pass

    def add_parameter(self, *args, **kwargs) -> None:
        pass

    def add_rectangle(self, *args, **kwargs) -> None:
        self.rectangles.append((args, kwargs))

    def add_round_rectangle(self, *args, **kwargs) -> None:
        self.round_rectangles.append((args, kwargs))

    def add_polyline(self, *args, **kwargs) -> None:
        self.polylines.append((args, kwargs))

    def add_ellipse(self, *args, **kwargs) -> None:
        self.ellipses.append((args, kwargs))

    def add_polygon(self, *args, **kwargs) -> None:
        pass

    def add_label(self, *args, **kwargs) -> None:
        pass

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
        self.models: list[tuple[tuple, dict]] = []

    def add_footprint(self, *args, **kwargs) -> _CapturedFootprint:
        return self.footprint

    def add_embedded_model(self, *args, **kwargs):
        self.models.append((args, kwargs))
        return object()


class ConverterSymbolTests(unittest.TestCase):
    def test_rectangular_symbol_keeps_easyeda_geometry_and_gets_yellow_body(self) -> None:
        data = {
            "head": {"x": 400, "y": 300},
            "BBox": {"x": 315, "y": 195, "width": 170, "height": 210},
            "shape": [
                "R~325~205~0~0~150~190~#880000~1~0~none~body~0~",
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
        self.assertEqual(rectangle_args, (-750, 950, 750, -950))
        self.assertEqual(rectangle_options["color"], 0x000088)
        self.assertEqual(rectangle_options["area_color"], ALTIUM_SYMBOL_BODY_COLOR)
        self.assertTrue(rectangle_options["is_solid"])

        pins = schlib.symbol.pins
        self.assertEqual(len(pins), 1)
        self.assertEqual(pins[0].orientation, Rotation90.DEG_180)
        self.assertEqual(pins[0].length_mils, 100.0)
        self.assertEqual((pins[0].location.x, pins[0].location.y), (-75, 35))

    def test_switch_symbol_preserves_easyeda_lines_contacts_and_pin_positions(self) -> None:
        data = {
            "head": {"x": 400, "y": 300},
            "BBox": {"x": 368, "y": 290, "width": 64, "height": 27},
            "shape": [
                "P~show~0~2~430~300~0~p2~0^^430~300^^M 430 300 h -10~#880000^^0~418~303~0~B~end~~~#0000FF^^1~420~299~0~2~start~~~#0000FF",
                "P~show~0~1~370~300~180~p1~0^^370~300^^M 370 300 h 10~#880000^^0~382~303~0~A~start~~~#0000FF^^1~380~299~0~1~end~~~#0000FF",
                "PL~420 300 411 300~#880000~1~0~none~l1~0",
                "PL~380 300 386 300 390 300~#880000~1~0~none~l2~0",
                "E~409~300~1.5~1.5~#880000~1~0~none~e1~0",
                "E~392~300~1.5~1.5~#880000~1~0~none~e2~0",
                "PL~391 298 408 293~#880000~1~0~none~arm~0",
                "PL~380 310 420 310~#880000~1~0~none~bottom~0",
                "P~show~0~3~370~310~180~p3~0^^370~310^^M 370 310 h 10~#880000^^0~382~313~0~3~start~~~#0000FF^^1~380~309~0~3~end~~~#0000FF",
                "P~show~0~4~430~310~0~p4~0^^430~310^^M 430 310 h -10~#880000^^0~418~313~0~4~end~~~#0000FF^^1~420~309~0~4~start~~~#0000FF",
                "PL~400 310 400 313~#880000~1~0~none~g1~0",
                "PL~395 313 405 313~#880000~1~0~none~g2~0",
                "PL~396 315 404 315~#880000~1~0~none~g3~0",
                "PL~397 317 403 317~#880000~1~0~none~g4~0",
            ],
        }
        part = ConvertedPart("C398057", "TS6643ZJ", "", "", "TS6643ZJ", "SW", "", "")
        schlib = _CapturedSchLib()

        EasyEdaConverter(lambda _: b"")._convert_symbol(data, schlib, part, "parts.PcbLib", {})

        self.assertEqual(schlib.symbol.rectangles, [])
        self.assertEqual(schlib.symbol.round_rectangles, [])
        self.assertEqual(len(schlib.symbol.polylines), 8)
        self.assertEqual(len(schlib.symbol.ellipses), 2)
        arm_points = schlib.symbol.polylines[2][0][0]
        self.assertEqual(arm_points, [(-90, 20), (80, 70)])
        pins = {pin.designator: pin for pin in schlib.symbol.pins}
        self.assertEqual((pins["1"].location.x, pins["1"].location.y), (-20, 0))
        self.assertEqual(pins["1"].orientation, Rotation90.DEG_180)
        self.assertEqual((pins["2"].location.x, pins["2"].location.y), (20, 0))
        self.assertEqual(pins["2"].orientation, Rotation90.DEG_0)
        self.assertTrue(all(pin.length_mils == 100.0 for pin in pins.values()))


class ConverterFootprintTests(unittest.TestCase):
    def test_3d_can_be_added_to_an_existing_footprint(self) -> None:
        payload = {
            "result": {
                "packageDetail": {
                    "dataStr": {
                        "BBox": {"x": 0, "y": 0, "width": 20, "height": 20},
                        "shape": [
                            'SVGNODE~{"attrs":{"uuid":"model-id","title":"Body",'
                            '"c_rotation":"0,0,90","c_origin":"15,5"}}'
                        ],
                    }
                }
            }
        }
        part = ConvertedPart("C1", "PART", "", "", "PART", "PKG", "", "")
        pcblib = _CapturedPcbLib()

        EasyEdaConverter(lambda _uuid: b"STEP").add_3d_to_existing_footprint(
            payload,
            pcblib,
            pcblib.footprint,
            part,
        )

        self.assertEqual(pcblib.models[0][1]["name"], "Body.step")
        body_calls = [
            call for call in pcblib.footprint.calls if call[0] == "add_embedded_3d_model"
        ]
        self.assertEqual(body_calls[0][2]["location_mils"], (50.0, 50.0))
        self.assertTrue(part.has_3d)
        self.assertEqual(part.model_name, "Body.step")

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
