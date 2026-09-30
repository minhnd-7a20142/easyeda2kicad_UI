from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
from typing import Any, Callable

from altium_monkey import (
    AltiumPcbLib,
    AltiumSchLib,
    PadHoleShape,
    PadShape,
    PcbLayer,
    PinElectrical,
    Rotation90,
    SchPointMils,
    make_sch_pin,
)


EASYEDA_UNIT_MILS = 10.0


@dataclass
class ConvertedPart:
    lcsc: str
    mpn: str
    manufacturer: str
    description: str
    symbol_name: str
    footprint_name: str
    easyeda_uuid: str
    footprint_uuid: str
    has_3d: bool = False
    model_name: str = ""
    warnings: list[str] = field(default_factory=list)


LAYER_MAP: dict[str, PcbLayer] = {
    "1": PcbLayer.TOP,
    "2": PcbLayer.BOTTOM,
    "3": PcbLayer.TOP_OVERLAY,
    "4": PcbLayer.BOTTOM_OVERLAY,
    "5": PcbLayer.TOP_PASTE,
    "6": PcbLayer.BOTTOM_PASTE,
    "7": PcbLayer.TOP_SOLDER,
    "8": PcbLayer.BOTTOM_SOLDER,
    "10": PcbLayer.MECHANICAL_1,
    "11": PcbLayer.MULTI_LAYER,
    "12": PcbLayer.MECHANICAL_16,
    "13": PcbLayer.MECHANICAL_7,
    "14": PcbLayer.MECHANICAL_8,
    "15": PcbLayer.MECHANICAL_15,
    "19": PcbLayer.MECHANICAL_13,
    "99": PcbLayer.MECHANICAL_9,
    "100": PcbLayer.MECHANICAL_10,
    "101": PcbLayer.MECHANICAL_11,
}


def _float(value: str | int | float | None, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return default


def _bool(value: str | int | bool | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _safe_name(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\\/:*?\"<>|]", "_", value.strip())
    return cleaned[:200] or fallback


def _color(hex_color: str, default: int = 0) -> int:
    value = (hex_color or "").lstrip("#")
    if len(value) != 6:
        return default
    try:
        red, green, blue = int(value[:2], 16), int(value[2:4], 16), int(value[4:], 16)
        return (blue << 16) | (green << 8) | red
    except ValueError:
        return default


def _electrical(pin_type: int) -> PinElectrical:
    return {
        1: PinElectrical.INPUT,
        2: PinElectrical.OUTPUT,
        3: PinElectrical.IO,
        4: PinElectrical.POWER,
    }.get(pin_type, PinElectrical.PASSIVE)


def _rotation(degrees: float) -> Rotation90:
    normalized = int(round(degrees / 90.0) * 90) % 360
    return {
        0: Rotation90.DEG_0,
        90: Rotation90.DEG_90,
        180: Rotation90.DEG_180,
        270: Rotation90.DEG_270,
    }[normalized]


def _points(raw: str, convert: Callable[[float, float], tuple[float, float]]) -> list[tuple[float, float]]:
    values = [value for value in raw.strip().split() if value]
    return [convert(_float(values[i]), _float(values[i + 1])) for i in range(0, len(values) - 1, 2)]


class EasyEdaConverter:
    def __init__(self, step_loader: Callable[[str], bytes]) -> None:
        self.step_loader = step_loader

    def convert(
        self,
        payload: dict[str, Any],
        schlib: AltiumSchLib,
        pcblib: AltiumPcbLib,
        pcb_library_path: str,
        *,
        name_suffix: str = "",
        include_3d: bool = True,
    ) -> ConvertedPart:
        result = payload["result"]
        symbol_data = result["dataStr"]
        package_detail = result.get("packageDetail") or {}
        footprint_data = package_detail.get("dataStr")
        if not footprint_data:
            raise ValueError("Linh kiện không có footprint EasyEDA")

        params = symbol_data.get("head", {}).get("c_para", {})
        lcsc = (result.get("lcsc") or result.get("szlcsc") or {}).get("number", "")
        mpn = params.get("Manufacturer Part") or result.get("title") or lcsc
        symbol_name = _safe_name(f"{mpn}{name_suffix}", lcsc or "SYMBOL")
        footprint_base = params.get("package") or package_detail.get("title") or f"{mpn}_FP"
        footprint_name = _safe_name(f"{footprint_base}{name_suffix}", f"{lcsc}_FP")
        converted = ConvertedPart(
            lcsc=lcsc,
            mpn=mpn,
            manufacturer=params.get("Manufacturer", ""),
            description=result.get("description", ""),
            symbol_name=symbol_name,
            footprint_name=footprint_name,
            easyeda_uuid=result.get("uuid", ""),
            footprint_uuid=package_detail.get("uuid", ""),
        )

        self._convert_footprint(
            footprint_data, pcblib, converted, include_3d=include_3d
        )
        self._convert_symbol(symbol_data, schlib, converted, pcb_library_path, params)
        return converted

    def _convert_symbol(
        self,
        data: dict[str, Any],
        schlib: AltiumSchLib,
        part: ConvertedPart,
        pcb_library_path: str,
        params: dict[str, Any],
    ) -> None:
        head = data.get("head", {})
        origin_x = _float(head.get("x"))
        origin_y = _float(head.get("y"))

        def xy(x: float, y: float) -> tuple[int, int]:
            return (
                int(round((x - origin_x) * EASYEDA_UNIT_MILS)),
                int(round((origin_y - y) * EASYEDA_UNIT_MILS)),
            )

        symbol = schlib.add_symbol(part.symbol_name, part.description)
        symbol.add_designator(params.get("pre", "U?"), 0, 300)
        symbol.add_parameter("Comment", part.mpn, x=0, y=-300, is_hidden=False)
        symbol.add_parameter("LCSC Part #", part.lcsc, is_hidden=True)
        symbol.add_parameter("Manufacturer", part.manufacturer, is_hidden=True)
        symbol.add_parameter("Manufacturer Part", part.mpn, is_hidden=True)
        symbol.add_parameter(
            "EasyEDA URL",
            f"https://easyeda.com/component/{part.easyeda_uuid}",
            is_hidden=True,
        )
        for key, value in params.items():
            if key not in {
                "pre",
                "name",
                "package",
                "Manufacturer",
                "Manufacturer Part",
                "Supplier Part",
            } and value:
                symbol.add_parameter(str(key), str(value), is_hidden=True)

        for raw in data.get("shape", []):
            prefix = raw.split("~", 1)[0]
            try:
                if prefix == "R":
                    p = raw.split("~")
                    x1, y1 = xy(_float(p[1]), _float(p[2]))
                    x2, y2 = xy(_float(p[1]) + _float(p[5]), _float(p[2]) + _float(p[6]))
                    symbol.add_rectangle(
                        x1,
                        y1,
                        x2,
                        y2,
                        color=_color(p[7]),
                        area_color=_color(p[10], 0xB0FFFF),
                        is_solid=p[10] != "none",
                    )
                elif prefix in {"E", "C"}:
                    p = raw.split("~")
                    x, y = xy(_float(p[1]), _float(p[2]))
                    rx = int(round(_float(p[3]) * EASYEDA_UNIT_MILS))
                    ry = rx if prefix == "C" else int(round(_float(p[4]) * EASYEDA_UNIT_MILS))
                    symbol.add_ellipse(x, y, rx, ry, color=_color(p[5] if prefix == "E" else p[4]))
                elif prefix == "PL":
                    p = raw.split("~")
                    vertices = _points(p[1], xy)
                    if len(vertices) >= 2:
                        symbol.add_polyline(vertices, color=_color(p[2]))
                elif prefix == "PG":
                    p = raw.split("~")
                    vertices = _points(p[1], xy)
                    if len(vertices) >= 3:
                        symbol.add_polygon(vertices, color=_color(p[2]))
                elif prefix == "P":
                    segments = [segment.split("~") for segment in raw.split("^^")]
                    settings = segments[0]
                    pin_name = segments[3]
                    designator = segments[4]
                    x, y = xy(_float(settings[4]), _float(settings[5]))
                    length = 100.0
                    path_match = re.search(r"[hv]\s*(-?[\d.]+)", segments[2][0], re.IGNORECASE)
                    if path_match:
                        length = abs(_float(path_match.group(1))) * EASYEDA_UNIT_MILS
                    pin = make_sch_pin(
                        designator=designator[4] or settings[3],
                        name=pin_name[4],
                        location_mils=SchPointMils(x, y),
                        orientation=_rotation(_float(settings[6])),
                        length_mils=max(length, 10.0),
                        electrical_type=_electrical(int(_float(settings[2]))),
                        hidden=not (settings[1].lower() == "show"),
                        name_visible=pin_name[0] not in {"0", "false"},
                        designator_visible=designator[0] not in {"0", "false"},
                    )
                    symbol.add_pin(pin)
                elif prefix not in {"A", "PT"}:
                    part.warnings.append(f"Symbol primitive chưa hỗ trợ: {prefix}")
            except Exception as exc:
                part.warnings.append(f"Bỏ qua symbol {prefix}: {exc}")

        symbol.add_footprint(
            part.footprint_name,
            library_name=pcb_library_path,
            is_current=True,
        )

    def _convert_footprint(
        self,
        data: dict[str, Any],
        pcblib: AltiumPcbLib,
        part: ConvertedPart,
        *,
        include_3d: bool,
    ) -> None:
        bbox = data.get("BBox") or {}
        origin_x = _float(bbox.get("x")) + _float(bbox.get("width")) / 2.0
        origin_y = _float(bbox.get("y")) + _float(bbox.get("height")) / 2.0

        def xy(x: float, y: float) -> tuple[float, float]:
            return (
                (x - origin_x) * EASYEDA_UNIT_MILS,
                (origin_y - y) * EASYEDA_UNIT_MILS,
            )

        footprint = pcblib.add_footprint(part.footprint_name, description=part.description)
        footprint.set_parameter("LCSC Part #", part.lcsc)
        footprint.set_parameter("Manufacturer Part", part.mpn)

        for raw in data.get("shape", []):
            prefix = raw.split("~", 1)[0]
            try:
                if prefix == "PAD":
                    p = raw.split("~")
                    layer = LAYER_MAP.get(p[6], PcbLayer.MULTI_LAYER)
                    hole_size = _float(p[9]) * EASYEDA_UNIT_MILS * 2.0
                    shape = {
                        "RECT": PadShape.RECTANGLE,
                        "OVAL": PadShape.ROUNDED_RECTANGLE,
                        "ELLIPSE": PadShape.ROUNDED_RECTANGLE,
                    }.get(p[1], PadShape.RECTANGLE)
                    slot_length = _float(p[13]) * EASYEDA_UNIT_MILS
                    footprint.add_pad(
                        designator=p[8],
                        position_mils=xy(_float(p[2]), _float(p[3])),
                        width_mils=_float(p[4]) * EASYEDA_UNIT_MILS,
                        height_mils=_float(p[5]) * EASYEDA_UNIT_MILS,
                        layer=layer,
                        shape=shape,
                        rotation_degrees=-_float(p[11]),
                        hole_size_mils=hole_size,
                        plated=_bool(p[15]),
                        corner_radius_percent=100 if p[1] in {"OVAL", "ELLIPSE"} else None,
                        slot_length_mils=slot_length,
                        hole_shape=PadHoleShape.SLOT if slot_length > 0 else PadHoleShape.ROUND,
                    )
                elif prefix == "TRACK":
                    p = raw.split("~")
                    layer = LAYER_MAP.get(p[2], PcbLayer.MECHANICAL_15)
                    vertices = _points(p[4], xy)
                    for start, end in zip(vertices, vertices[1:]):
                        footprint.add_track(
                            start,
                            end,
                            width_mils=max(_float(p[1]) * EASYEDA_UNIT_MILS, 1.0),
                            layer=layer,
                        )
                elif prefix == "CIRCLE":
                    p = raw.split("~")
                    footprint.add_arc(
                        center_mils=xy(_float(p[1]), _float(p[2])),
                        radius_mils=_float(p[3]) * EASYEDA_UNIT_MILS,
                        start_angle_degrees=0,
                        end_angle_degrees=360,
                        width_mils=max(_float(p[4]) * EASYEDA_UNIT_MILS, 1.0),
                        layer=LAYER_MAP.get(p[5], PcbLayer.MECHANICAL_15),
                    )
                elif prefix == "VIA":
                    p = raw.split("~")
                    footprint.add_via(
                        position_mils=xy(_float(p[1]), _float(p[2])),
                        diameter_mils=_float(p[3]) * EASYEDA_UNIT_MILS,
                        hole_size_mils=_float(p[4]) * EASYEDA_UNIT_MILS,
                    )
                elif prefix == "HOLE":
                    p = raw.split("~")
                    diameter = _float(p[3]) * EASYEDA_UNIT_MILS * 2.0
                    footprint.add_pad(
                        designator="",
                        position_mils=xy(_float(p[1]), _float(p[2])),
                        width_mils=diameter,
                        height_mils=diameter,
                        layer=PcbLayer.MULTI_LAYER,
                        shape=PadShape.CIRCLE,
                        hole_size_mils=diameter,
                        plated=False,
                    )
                elif prefix == "SVGNODE" and include_3d:
                    self._add_3d(raw, pcblib, footprint, part, xy)
                elif prefix in {"SOLIDREGION", "RECT", "TEXT", "ARC"}:
                    # Component-shape/lead-shape regions are 3D preview helpers, not copper.
                    continue
                else:
                    part.warnings.append(f"PCB primitive chưa hỗ trợ: {prefix}")
            except Exception as exc:
                part.warnings.append(f"Bỏ qua PCB {prefix}: {exc}")

    def _add_3d(
        self,
        raw: str,
        pcblib: AltiumPcbLib,
        footprint: Any,
        part: ConvertedPart,
        xy: Callable[[float, float], tuple[float, float]],
    ) -> None:
        node = json.loads(raw.split("~", 1)[1])
        attrs = node.get("attrs", {})
        model_uuid = attrs.get("uuid")
        if not model_uuid:
            return
        step = self.step_loader(model_uuid)
        title = _safe_name(attrs.get("title", part.footprint_name), part.footprint_name)
        rotation = [
            _float(value) for value in str(attrs.get("c_rotation", "0,0,0")).split(",")
        ]
        while len(rotation) < 3:
            rotation.append(0.0)
        origin = [_float(value) for value in str(attrs.get("c_origin", "0,0")).split(",")]
        while len(origin) < 2:
            origin.append(0.0)
        model = pcblib.add_embedded_model(
            name=f"{title}.step",
            model_data=step,
            rotation_x_degrees=rotation[0],
            rotation_y_degrees=rotation[1],
            rotation_z_degrees=rotation[2],
        )
        footprint.add_embedded_3d_model(
            model,
            location_mils=xy(origin[0], origin[1]),
            rotation_x_degrees=rotation[0],
            rotation_y_degrees=rotation[1],
            rotation_z_degrees=rotation[2],
            name=title,
        )
        part.has_3d = True
        part.model_name = f"{title}.step"

