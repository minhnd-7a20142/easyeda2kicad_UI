from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import re
from typing import Any, Callable

from altium_monkey import (
    AltiumPcbLib,
    AltiumSchLib,
    ColorValue,
    LineWidth,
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
    designator = segments[4]
    return {
        "type": int(_float(settings[2])),
        "designator": settings[3],
        "source_x": _float(settings[4]),
        "source_y": _float(settings[5]),
        "rotation": int(round(_float(settings[6]))) % 360,
        "visible": settings[1].strip().lower() in {"show", "1", "true"},
        "path": segments[2][0],
        "pin_color": segments[2][1] if len(segments[2]) > 1 else "#880000",
        "name": name[4],
        "name_visible": name[0].strip().lower() in {"show", "1", "true"},
        "name_color": name[8] if len(name) > 8 else "#0000FF",
        "designator_visible": designator[0].strip().lower() in {"show", "1", "true"},
        "designator_color": designator[8] if len(designator) > 8 else "#0000FF",
    }


_SVG_TOKEN = re.compile(
    r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
)


def _color(raw: str | None, default: int = ALTIUM_SYMBOL_BORDER_COLOR) -> int:
    value = str(raw or "").strip()
    if value.startswith("#") and len(value) == 7:
        try:
            return int(ColorValue.from_hex(value))
        except ValueError:
            pass
    return default


def _line_width(raw: str | int | float | None) -> LineWidth:
    width = _float(raw, 1.0)
    if width <= 0.5:
        return LineWidth.SMALLEST
    if width <= 1.0:
        return LineWidth.SMALL
    if width <= 2.0:
        return LineWidth.MEDIUM
    return LineWidth.LARGE


def _pin_path_endpoint(path: str, fallback: tuple[float, float]) -> tuple[float, float]:
    """Return the end of the simple SVG path used by EasyEDA pins."""
    tokens = _SVG_TOKEN.findall(path or "")
    x, y = fallback
    command = ""
    index = 0
    try:
        while index < len(tokens):
            token = tokens[index]
            if token.isalpha():
                command = token
                index += 1
                continue
            if command in {"M", "L"}:
                x, y = float(tokens[index]), float(tokens[index + 1])
                index += 2
            elif command in {"m", "l"}:
                x += float(tokens[index])
                y += float(tokens[index + 1])
                index += 2
            elif command == "H":
                x = float(tokens[index])
                index += 1
            elif command == "h":
                x += float(tokens[index])
                index += 1
            elif command == "V":
                y = float(tokens[index])
                index += 1
            elif command == "v":
                y += float(tokens[index])
                index += 1
            else:
                break
    except (IndexError, ValueError):
        return fallback
    return x, y


def _sample_svg_path(path: str, steps: int = 12) -> list[list[tuple[float, float]]]:
    """Convert common EasyEDA SVG path commands into display polylines."""
    tokens = _SVG_TOKEN.findall(path or "")
    paths: list[list[tuple[float, float]]] = []
    points: list[tuple[float, float]] = []
    current = (0.0, 0.0)
    start = current
    command = ""
    index = 0
    last_cubic: tuple[float, float] | None = None
    last_quad: tuple[float, float] | None = None

    def take(count: int) -> list[float]:
        nonlocal index
        values = [float(value) for value in tokens[index : index + count]]
        if len(values) != count:
            raise ValueError("Đường SVG bị thiếu tọa độ")
        index += count
        return values

    def absolute(x: float, y: float, relative: bool) -> tuple[float, float]:
        return (current[0] + x, current[1] + y) if relative else (x, y)

    def append(point: tuple[float, float]) -> None:
        if not points:
            points.append(current)
        points.append(point)

    try:
        while index < len(tokens):
            if tokens[index].isalpha():
                command = tokens[index]
                index += 1
                if command in {"Z", "z"}:
                    append(start)
                    current = start
                    command = ""
                    continue
            if not command:
                continue
            relative = command.islower()
            operation = command.upper()
            if operation == "M":
                x, y = take(2)
                target = absolute(x, y, relative)
                if points:
                    paths.append(points)
                points = [target]
                current = target
                start = target
                command = "l" if relative else "L"
            elif operation == "L":
                x, y = take(2)
                target = absolute(x, y, relative)
                append(target)
                current = target
            elif operation == "H":
                x = take(1)[0]
                target = (current[0] + x if relative else x, current[1])
                append(target)
                current = target
            elif operation == "V":
                y = take(1)[0]
                target = (current[0], current[1] + y if relative else y)
                append(target)
                current = target
            elif operation == "C":
                x1, y1, x2, y2, x, y = take(6)
                control1 = absolute(x1, y1, relative)
                control2 = absolute(x2, y2, relative)
                target = absolute(x, y, relative)
                origin = current
                for step in range(1, steps + 1):
                    t = step / steps
                    u = 1.0 - t
                    append((
                        u**3 * origin[0] + 3 * u**2 * t * control1[0] + 3 * u * t**2 * control2[0] + t**3 * target[0],
                        u**3 * origin[1] + 3 * u**2 * t * control1[1] + 3 * u * t**2 * control2[1] + t**3 * target[1],
                    ))
                current = target
                last_cubic = control2
            elif operation == "S":
                x2, y2, x, y = take(4)
                control1 = (
                    2 * current[0] - last_cubic[0],
                    2 * current[1] - last_cubic[1],
                ) if last_cubic else current
                control2 = absolute(x2, y2, relative)
                target = absolute(x, y, relative)
                origin = current
                for step in range(1, steps + 1):
                    t = step / steps
                    u = 1.0 - t
                    append((
                        u**3 * origin[0] + 3 * u**2 * t * control1[0] + 3 * u * t**2 * control2[0] + t**3 * target[0],
                        u**3 * origin[1] + 3 * u**2 * t * control1[1] + 3 * u * t**2 * control2[1] + t**3 * target[1],
                    ))
                current = target
                last_cubic = control2
            elif operation in {"Q", "T"}:
                if operation == "Q":
                    qx, qy, x, y = take(4)
                    control = absolute(qx, qy, relative)
                else:
                    x, y = take(2)
                    control = (
                        2 * current[0] - last_quad[0],
                        2 * current[1] - last_quad[1],
                    ) if last_quad else current
                target = absolute(x, y, relative)
                origin = current
                for step in range(1, steps + 1):
                    t = step / steps
                    u = 1.0 - t
                    append((
                        u**2 * origin[0] + 2 * u * t * control[0] + t**2 * target[0],
                        u**2 * origin[1] + 2 * u * t * control[1] + t**2 * target[1],
                    ))
                current = target
                last_quad = control
            elif operation == "A":
                rx, ry, angle, large, sweep, x, y = take(7)
                target = absolute(x, y, relative)
                arc = _svg_arc(
                    f"M {current[0]} {current[1]} A {rx} {ry} {angle} {int(large)} {int(sweep)} {target[0]} {target[1]}"
                )
                if arc is None:
                    append(target)
                else:
                    cx, cy, radius, start_angle, end_angle, _ = arc
                    for step in range(1, steps + 1):
                        angle_radians = math.radians(start_angle + (end_angle - start_angle) * step / steps)
                        append((cx + radius * math.cos(angle_radians), cy + radius * math.sin(angle_radians)))
                current = target
            else:
                break

            if operation not in {"C", "S"}:
                last_cubic = None
            if operation not in {"Q", "T"}:
                last_quad = None
    except (ValueError, IndexError):
        return paths + ([points] if len(points) > 1 else [])
    if len(points) > 1:
        paths.append(points)
    return paths


def _shape_fill(raw: str | None) -> tuple[int, bool]:
    value = str(raw or "").strip().lower()
    if value in {"", "none", "transparent"}:
        return 0xFFFFFF, False
    return _color(value, 0xFFFFFF), True


def _draw_symbol_graphic(
    symbol: Any,
    raw: str,
    xy: Callable[[float, float], tuple[int, int]],
) -> None:
    parts = raw.split("~")
    prefix = parts[0]
    if prefix == "R":
        x = _float(parts[1])
        y = _float(parts[2])
        corner1 = xy(x, y)
        corner2 = xy(x + _float(parts[5]), y + _float(parts[6]))
        options = {
            "color": _color(parts[7]),
            "area_color": ALTIUM_SYMBOL_BODY_COLOR,
            "is_solid": True,
            "line_width": _line_width(parts[8]),
        }
        radius_x = _float(parts[3]) * EASYEDA_UNIT_MILS
        radius_y = _float(parts[4]) * EASYEDA_UNIT_MILS
        if radius_x > 0 or radius_y > 0:
            symbol.add_round_rectangle(
                *corner1,
                *corner2,
                corner_x_radius=round(radius_x),
                corner_y_radius=round(radius_y),
                **options,
            )
        else:
            symbol.add_rectangle(*corner1, *corner2, **options)
    elif prefix in {"PL", "PG"}:
        vertices = _points(parts[1], xy)
        if len(vertices) < 2:
            return
        if prefix == "PG":
            fill_color, is_solid = _shape_fill(parts[5])
            symbol.add_polygon(
                vertices,
                color=_color(parts[2]),
                area_color=fill_color,
                is_solid=is_solid,
                line_width=_line_width(parts[3]),
            )
        else:
            symbol.add_polyline(
                vertices,
                color=_color(parts[2]),
                line_width=_line_width(parts[3]),
            )
    elif prefix == "E":
        fill_color, is_solid = _shape_fill(parts[8])
        center = xy(_float(parts[1]), _float(parts[2]))
        symbol.add_ellipse(
            *center,
            round(_float(parts[3]) * EASYEDA_UNIT_MILS),
            round(_float(parts[4]) * EASYEDA_UNIT_MILS),
            color=_color(parts[5]),
            area_color=fill_color,
            is_solid=is_solid,
            line_width=_line_width(parts[6]),
        )
    elif prefix == "C":
        fill_color, is_solid = _shape_fill(parts[7])
        center = xy(_float(parts[1]), _float(parts[2]))
        radius = round(_float(parts[3]) * EASYEDA_UNIT_MILS)
        symbol.add_ellipse(
            *center,
            radius,
            radius,
            color=_color(parts[4]),
            area_color=fill_color,
            is_solid=is_solid,
            line_width=_line_width(parts[5]),
        )
    elif prefix in {"A", "PT"}:
        path = parts[1]
        color_index = 3 if prefix == "A" else 2
        width_index = 4 if prefix == "A" else 3
        for path_points in _sample_svg_path(path):
            vertices = [xy(x, y) for x, y in path_points]
            if len(vertices) >= 2:
                symbol.add_polyline(
                    vertices,
                    color=_color(parts[color_index]),
                    line_width=_line_width(parts[width_index]),
                )
    elif prefix == "T" and len(parts) > 13:
        visible = parts[13].strip().lower() in {"show", "1", "true"}
        if visible and parts[12]:
            position = xy(_float(parts[2]), _float(parts[3]))
            symbol.add_label(
                *position,
                parts[12],
                color=_color(parts[5], 0xFF0000),
                orientation=int(round(_float(parts[4]) / 90.0)) % 4,
            )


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
        symbol_name_suffix: str | None = None,
        footprint_name_suffix: str | None = None,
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
        resolved_symbol_suffix = name_suffix if symbol_name_suffix is None else symbol_name_suffix
        resolved_footprint_suffix = (
            name_suffix if footprint_name_suffix is None else footprint_name_suffix
        )
        symbol_name = _safe_name(f"{mpn}{resolved_symbol_suffix}", lcsc or "SYMBOL")
        footprint_base = params.get("package") or package_detail.get("title") or f"{mpn}_FP"
        footprint_name = _safe_name(
            f"{footprint_base}{resolved_footprint_suffix}", f"{lcsc}_FP"
        )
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

    def download_3d_model(self, payload: dict[str, Any]) -> tuple[str, bytes]:
        """Return the first EasyEDA STEP model as a safe filename and payload."""
        result = payload["result"]
        package_detail = result.get("packageDetail") or {}
        data = package_detail.get("dataStr") or {}
        fallback_name = (
            result.get("title")
            or (result.get("lcsc") or result.get("szlcsc") or {}).get("number")
            or "EasyEDA-model"
        )
        for raw in data.get("shape", []):
            if not isinstance(raw, str) or not raw.startswith("SVGNODE~"):
                continue
            node = json.loads(raw.split("~", 1)[1])
            attrs = node.get("attrs") or {}
            model_uuid = attrs.get("uuid")
            if not model_uuid:
                continue
            title = _safe_name(attrs.get("title") or fallback_name, "EasyEDA-model")
            return f"{title}.step", self.step_loader(model_uuid)
        raise ValueError("Linh kiện này không có model 3D trên EasyEDA")

    def add_3d_to_existing_footprint(
        self,
        payload: dict[str, Any],
        pcblib: AltiumPcbLib,
        footprint: Any,
        part: ConvertedPart,
    ) -> None:
        """Download and attach EasyEDA 3D data to an existing Altium footprint."""
        package_detail = payload["result"].get("packageDetail") or {}
        data = package_detail.get("dataStr")
        if not data:
            raise ValueError("Linh kiện không có footprint EasyEDA để định vị model 3D")

        bbox = data.get("BBox") or {}
        origin_x = _float(bbox.get("x")) + _float(bbox.get("width")) / 2.0
        origin_y = _float(bbox.get("y")) + _float(bbox.get("height")) / 2.0

        def xy(x: float, y: float) -> tuple[float, float]:
            return (
                (x - origin_x) * EASYEDA_UNIT_MILS,
                (origin_y - y) * EASYEDA_UNIT_MILS,
            )

        model_nodes = [raw for raw in data.get("shape", []) if raw.startswith("SVGNODE~")]
        if not model_nodes:
            raise ValueError("Linh kiện này không có model 3D trên EasyEDA")
        for raw in model_nodes:
            self._add_3d(raw, pcblib, footprint, part, xy)

    def _convert_symbol(
        self,
        data: dict[str, Any],
        schlib: AltiumSchLib,
        part: ConvertedPart,
        pcb_library_path: str,
        params: dict[str, Any],
    ) -> None:
        symbol = schlib.add_symbol(part.symbol_name, part.description)
        head = data.get("head") or {}
        origin_x = _float(head.get("x"))
        origin_y = _float(head.get("y"))

        def xy(x: float, y: float) -> tuple[int, int]:
            return (
                round((x - origin_x) * EASYEDA_UNIT_MILS),
                round((origin_y - y) * EASYEDA_UNIT_MILS),
            )

        bbox = data.get("BBox") or {}
        bbox_right = _float(bbox.get("x")) + _float(bbox.get("width"))
        bbox_top = _float(bbox.get("y"))
        label_x, label_y = xy(bbox_right, bbox_top)
        label_x += 100
        symbol.add_designator(params.get("pre", "U?"), label_x, label_y)
        if getattr(self, "database_symbol", False):
            symbol.add_parameter("Comment", "=Value", x=label_x, y=label_y - 100, is_hidden=False)
        else:
            symbol.add_parameter(
                "Comment",
                part.mpn,
                x=label_x,
                y=label_y - 100,
                is_hidden=False,
            )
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

        raw_shapes = data.get("shape", [])
        for raw in raw_shapes:
            if raw.startswith("R~"):
                try:
                    _draw_symbol_graphic(symbol, raw, xy)
                except Exception as exc:
                    part.warnings.append(f"Bỏ qua hình chữ nhật symbol: {exc}")
        for raw in raw_shapes:
            prefix = raw.split("~", 1)[0]
            if prefix in {"P", "R"}:
                continue
            try:
                _draw_symbol_graphic(symbol, raw, xy)
            except Exception as exc:
                part.warnings.append(f"Bỏ qua nét symbol {prefix}: {exc}")

        for raw in raw_shapes:
            if not raw.startswith("P~"):
                continue
            pin_data: dict[str, Any] = {"designator": "?"}
            try:
                pin_data = _parse_symbol_pin(raw)
                source = (pin_data["source_x"], pin_data["source_y"])
                inner = _pin_path_endpoint(pin_data["path"], source)
                if math.dist(source, inner) < 0.001:
                    direction = {
                        0: (-10.0, 0.0),
                        90: (0.0, 10.0),
                        180: (10.0, 0.0),
                        270: (0.0, -10.0),
                    }.get(pin_data["rotation"], (-10.0, 0.0))
                    inner = (source[0] + direction[0], source[1] + direction[1])
                x, y = xy(*inner)
                orientation = Rotation90((pin_data["rotation"] // 90) % 4)
                length_mils = max(math.dist(source, inner) * EASYEDA_UNIT_MILS, 10.0)
                pin = make_sch_pin(
                    designator=pin_data["designator"],
                    name=pin_data["name"],
                    location_mils=SchPointMils(x, y),
                    orientation=orientation,
                    length_mils=length_mils,
                    electrical_type=_electrical(pin_data["type"]),
                    pin_color=ColorValue.from_win32(_color(pin_data["pin_color"])),
                    hidden=not pin_data["visible"],
                    name_visible=pin_data["name_visible"],
                    designator_visible=pin_data["designator_visible"],
                    name_color=ColorValue.from_win32(
                        _color(pin_data["name_color"], 0xFF0000)
                    ),
                    designator_color=ColorValue.from_win32(
                        _color(pin_data["designator_color"], 0xFF0000)
                    ),
                )
                symbol.add_pin(pin)
            except Exception as exc:
                part.warnings.append(f"Bỏ qua pin {pin_data['designator']}: {exc}")

        if getattr(self, "database_symbol", False):
            return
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

