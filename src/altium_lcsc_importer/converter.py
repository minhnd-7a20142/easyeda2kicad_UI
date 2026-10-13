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
ALTIUM_SYMBOL_BORDER_COLOR = 0x000080
ALTIUM_SYMBOL_BODY_COLOR = 0xB0FFFF
ALTIUM_SYMBOL_GRID_MILS = 100
ALTIUM_SYMBOL_PIN_LENGTH_MILS = 200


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


def _pcb_layer(layer_id: str) -> PcbLayer:
    try:
        return LAYER_MAP[layer_id]
    except KeyError as exc:
        raise ValueError(f"Layer EasyEDA không được hỗ trợ: {layer_id}") from exc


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


def _electrical(pin_type: int) -> PinElectrical:
    return {
        1: PinElectrical.INPUT,
        2: PinElectrical.OUTPUT,
        3: PinElectrical.IO,
        4: PinElectrical.POWER,
    }.get(pin_type, PinElectrical.PASSIVE)


def _points(raw: str, convert: Callable[[float, float], tuple[float, float]]) -> list[tuple[float, float]]:
    values = [value for value in raw.strip().split() if value]
    return [convert(_float(values[i]), _float(values[i + 1])) for i in range(0, len(values) - 1, 2)]


def _svg_arc(path: str) -> tuple[float, float, float, float, float, bool] | None:
    """Return center, radius, angles and sweep using EasyEDA Loader's SVG math."""
    tokens = re.findall(r"[MA]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", path.upper())
    if len(tokens) < 11 or tokens[0] != "M" or "A" not in tokens:
        raise ValueError(f"Đường cong SVG không hợp lệ: {path}")
    arc_index = tokens.index("A")
    start_x, start_y = map(float, tokens[1:3])
    radius_x, radius_y, angle_degrees = map(float, tokens[arc_index + 1 : arc_index + 4])
    large_arc = tokens[arc_index + 4] == "1"
    sweep = tokens[arc_index + 5] == "1"
    end_x, end_y = map(float, tokens[arc_index + 6 : arc_index + 8])
    if radius_y == 0:
        return None

    dx2 = (start_x - end_x) / 2.0
    dy2 = (start_y - end_y) / 2.0
    angle = math.radians(angle_degrees % 360.0)
    cos_angle = math.cos(angle)
    sin_angle = math.sin(angle)
    x1 = cos_angle * dx2 + sin_angle * dy2
    y1 = -sin_angle * dx2 + cos_angle * dy2
    radius_x = abs(radius_x)
    radius_y = abs(radius_y)
    radius_x_sq = radius_x * radius_x
    radius_y_sq = radius_y * radius_y
    x1_sq = x1 * x1
    y1_sq = y1 * y1
    radii_check = x1_sq / radius_x_sq + y1_sq / radius_y_sq if radius_x_sq and radius_y_sq else 0
    if radii_check > 1:
        scale = math.sqrt(radii_check)
        radius_x *= scale
        radius_y *= scale
        radius_x_sq = radius_x * radius_x
        radius_y_sq = radius_y * radius_y

    denominator = radius_x_sq * y1_sq + radius_y_sq * x1_sq
    square = (radius_x_sq * radius_y_sq - radius_x_sq * y1_sq - radius_y_sq * x1_sq) / denominator if denominator else 0
    coefficient = (-1 if large_arc == sweep else 1) * math.sqrt(max(square, 0))
    cx1 = coefficient * radius_x * y1 / radius_y
    cy1 = coefficient * -(radius_y * x1 / radius_x) if radius_x else 0
    center_x = (start_x + end_x) / 2.0 + cos_angle * cx1 - sin_angle * cy1
    center_y = (start_y + end_y) / 2.0 + sin_angle * cx1 + cos_angle * cy1
    start_angle = math.degrees(math.atan2(start_y - center_y, start_x - center_x)) % 360
    end_angle = math.degrees(math.atan2(end_y - center_y, end_x - center_x)) % 360
    if sweep and end_angle < start_angle:
        end_angle += 360
    elif not sweep and end_angle > start_angle:
        end_angle -= 360
    return center_x, center_y, (radius_x + radius_y) / 2.0, start_angle, end_angle, sweep


def _parse_symbol_pin(raw: str) -> dict[str, Any]:
    segments = [segment.split("~") for segment in raw.split("^^")]
    if len(segments) < 5 or len(segments[0]) < 9:
        raise ValueError("Dữ liệu pin EasyEDA không đầy đủ")
    settings = segments[0]
    name = segments[3]
    return {
        "type": int(_float(settings[2])),
        "designator": settings[3],
        "source_x": _float(settings[4]),
        "source_y": _float(settings[5]),
        "name": name[4],
        "name_visible": name[0].strip().lower() in {"show", "1", "true"},
        "name_rotation": int(round(_float(name[3]))) % 360,
        "name_anchor": name[5].strip().lower(),
    }


def _layout_symbol_pins(
    raw_shapes: list[str],
    *,
    width_margin: int = 8,
    height_margin: int = 8,
    grid_mils: int = ALTIUM_SYMBOL_GRID_MILS,
) -> tuple[int, int, list[tuple[dict[str, Any], int, int, Rotation90]]]:
    """Port of EasyEDA Loader's SymbolDrawing.LayoutPins algorithm."""
    pins = [_parse_symbol_pin(raw) for raw in raw_shapes if raw.startswith("P~")]
    groups: list[list[dict[str, Any]]] = [[], [], [], []]  # top, left, right, bottom
    uncategorized: list[dict[str, Any]] = []

    for pin in pins:
        key = (pin["name_rotation"], pin["name_anchor"])
        if key == (270, "end"):
            groups[0].append(pin)
        elif key == (0, "start"):
            groups[1].append(pin)
        elif key == (0, "end"):
            groups[2].append(pin)
        elif key == (270, "start"):
            groups[3].append(pin)
        else:
            uncategorized.append(pin)

    groups[0].sort(key=lambda pin: pin["source_x"])
    groups[1].sort(key=lambda pin: pin["source_y"])
    groups[2].sort(key=lambda pin: pin["source_y"])
    groups[3].sort(key=lambda pin: pin["source_x"])

    populated = sorted((group for group in groups if group), key=len)
    if not populated:
        groups[1].extend(uncategorized)
    elif len(populated) == 1:
        populated[0].extend(uncategorized)
    else:
        for pin in uncategorized:
            target_index = min(range(len(groups)), key=lambda index: len(groups[index]))
            groups[target_index].append(pin)

    width_pin_count = max(len(groups[0]), len(groups[3]))
    height_pin_count = max(len(groups[1]), len(groups[2]))
    if not groups[0] and not groups[3]:
        height_margin = 0
    elif not groups[1] and not groups[2]:
        width_margin = 0

    width = (width_pin_count + width_margin + 1) * grid_mils
    height = (height_pin_count + height_margin + 1) * grid_mils
    offsets = (
        ((width_margin // 2) * grid_mils, 0),
        (0, (height_margin // 2 + 1) * grid_mils),
        (width, (height_margin // 2 + 1) * grid_mils),
        ((width_margin // 2) * grid_mils, height),
    )
    orientations = (
        Rotation90.DEG_90,
        Rotation90.DEG_180,
        Rotation90.DEG_0,
        Rotation90.DEG_270,
    )

    placed: list[tuple[dict[str, Any], int, int, Rotation90]] = []
    for side, group in enumerate(groups):
        offset_x, offset_y = offsets[side]
        for index, pin in enumerate(group):
            x = offset_x + (index * grid_mils if side in {0, 3} else 0)
            y = offset_y + (index * grid_mils if side in {1, 2} else 0)
            placed.append((pin, x, height - y, orientations[side]))
    return width, height, placed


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
        include_symbol: bool = True,
        include_footprint: bool = True,
    ) -> ConvertedPart:
        result = payload["result"]
        symbol_data = result["dataStr"]
        package_detail = result.get("packageDetail") or {}
        footprint_data = package_detail.get("dataStr")
        if include_footprint and not footprint_data:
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

        if include_footprint:
            self._convert_footprint(
                footprint_data, pcblib, converted, include_3d=include_3d
            )
        if include_symbol:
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

        width, height, placed_pins = _layout_symbol_pins(data.get("shape", []))
        symbol.add_rectangle(
            0,
            height,
            width,
            0,
            color=ALTIUM_SYMBOL_BORDER_COLOR,
            area_color=ALTIUM_SYMBOL_BODY_COLOR,
            is_solid=True,
        )
        for pin_data, x, y, orientation in placed_pins:
            try:
                pin = make_sch_pin(
                    designator=pin_data["designator"],
                    name=pin_data["name"],
                    location_mils=SchPointMils(x, y),
                    orientation=orientation,
                    length_mils=ALTIUM_SYMBOL_PIN_LENGTH_MILS,
                    electrical_type=_electrical(pin_data["type"]),
                    hidden=False,
                    name_visible=pin_data["name_visible"],
                    designator_visible=True,
                )
                symbol.add_pin(pin)
            except Exception as exc:
                part.warnings.append(f"Bỏ qua pin {pin_data['designator']}: {exc}")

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
                    layer = _pcb_layer(p[6])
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
                        rotation_degrees=_float(p[11]),
                        hole_size_mils=hole_size,
                        plated=_bool(p[15]),
                        corner_radius_percent=100 if p[1] in {"OVAL", "ELLIPSE"} else None,
                        slot_length_mils=slot_length,
                        slot_rotation_degrees=90.0 if slot_length > 0 and _float(p[5]) > _float(p[4]) else 0.0,
                        hole_shape=PadHoleShape.SLOT if slot_length > 0 else PadHoleShape.ROUND,
                    )
                elif prefix == "TRACK":
                    p = raw.split("~")
                    layer = _pcb_layer(p[2])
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
                        layer=_pcb_layer(p[5]),
                    )
                elif prefix == "ARC":
                    p = raw.split("~")
                    arc = _svg_arc(p[4])
                    if arc is not None:
                        center_x, center_y, radius, start_angle, end_angle, sweep = arc
                        converted_start = (360.0 - (start_angle if not sweep else end_angle)) % 360.0
                        converted_end = (360.0 - (end_angle if not sweep else start_angle)) % 360.0
                        footprint.add_arc(
                            center_mils=xy(center_x, center_y),
                            radius_mils=radius * EASYEDA_UNIT_MILS,
                            start_angle_degrees=converted_start,
                            end_angle_degrees=converted_end,
                            width_mils=max(_float(p[1]) * EASYEDA_UNIT_MILS, 1.0),
                            layer=_pcb_layer(p[2]),
                        )
                elif prefix == "RECT":
                    p = raw.split("~")
                    x = _float(p[1])
                    y = _float(p[2])
                    width = _float(p[3])
                    height = _float(p[4])
                    line_width = max(_float(p[8]) * EASYEDA_UNIT_MILS, 1.0)
                    layer = _pcb_layer(p[5])
                    corners = ((x, y), (x + width, y), (x + width, y + height), (x, y + height), (x, y))
                    vertices = [xy(point_x, point_y) for point_x, point_y in corners]
                    for start, end in zip(vertices, vertices[1:]):
                        footprint.add_track(start, end, width_mils=line_width, layer=layer)
                elif prefix == "TEXT":
                    p = raw.split("~")
                    footprint.add_text(
                        text=p[10],
                        position_mils=xy(_float(p[2]), _float(p[3])),
                        height_mils=max(_float(p[9]) * EASYEDA_UNIT_MILS, 1.0),
                        layer=_pcb_layer(p[7]),
                        rotation_degrees=_float(p[5]),
                        stroke_width_mils=max(_float(p[4]) * EASYEDA_UNIT_MILS, 1.0),
                    )
                elif prefix == "VIA":
                    p = raw.split("~")
                    footprint.add_via(
                        position_mils=xy(_float(p[1]), _float(p[2])),
                        diameter_mils=_float(p[3]) * EASYEDA_UNIT_MILS,
                        hole_size_mils=_float(p[5]) * EASYEDA_UNIT_MILS * 2.0,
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
                elif prefix == "SVGNODE":
                    if include_3d:
                        self._add_3d(raw, pcblib, footprint, part, xy)
                elif prefix == "SOLIDREGION":
                    # Component-shape/lead-shape regions are 3D preview helpers, not copper.
                    continue
                else:
                    part.warnings.append(f"PCB primitive chưa hỗ trợ: {prefix}")
            except Exception as exc:
                label = "model 3D" if prefix == "SVGNODE" else f"PCB {prefix}"
                part.warnings.append(f"Bỏ qua {label}: {exc}")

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

