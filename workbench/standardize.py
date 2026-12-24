"""Optional per-part conversion profiles. No changes to unprofiled payloads."""

from pathlib import Path
from copy import deepcopy
import re, math, hashlib, threading
from altium_lcsc_importer import converter as c, service
from altium_lcsc_importer.easyeda_api import EasyEdaApi

ROOT = Path(__file__).resolve().parent / "templates"
LIBS = {p.stem.split(" - ")[-1]: p for p in ROOT.glob("*.PcbLib")}
ORIG = "EasyEDA"
BLOCKS = ["IC", "Connector", "Relay", "BJT", "MOSFET"]
TYPES = [ORIG, *BLOCKS, "R", "C", "C phân cực", "L", "D", "LED"]
POLAR = ("C phân cực", "D", "LED")


def pins(data):
    return [c._parse_symbol_pin(x) for x in data["shape"] if x.startswith("P~")]


def pads(data):
    return [
        x.split("~")[8]
        for x in data["shape"]
        if x.startswith("PAD~") and x.split("~")[8]
    ]


def inspect_part(payload):
    r = payload["result"]
    data = r["dataStr"]
    par = data["head"]["c_para"]
    pp = pins(data)
    pre = par.get("pre", "U?").rstrip("?").upper()
    pkg = par.get("package") or (r.get("packageDetail") or {}).get("title") or ""
    family = pre if pre in TYPES else ORIG
    pos = ""
    for pin in pp:
        name = pin["name"].strip().upper()
        if name in ("+", "POS", "POSITIVE", "A", "ANODE"):
            pos = pin["designator"]
        if name in ("K", "CATHODE", "-", "NEG") and len(pp) == 2:
            other = next((p for p in pp if p != pin), {})
            if other:
                pos = other["designator"]
    if pre == "C":
        if not pos and len(pp) == 2:
            # Identify a short horizontal and vertical stroke crossing at their midpoints.
            segs = []
            for raw in data["shape"]:
                if not raw.startswith("PL~"):
                    continue
                xy = raw.split("~")[1].split()
                if len(xy) == 4:
                    segs.append(tuple(map(float, xy)))
            for a, b, x, y in segs:
                if b != y or x == a:
                    continue
                for i, j, k, l in segs:
                    if (
                        i == k
                        and j != l
                        and abs((a + x) / 2 - i) < 0.05
                        and abs((j + l) / 2 - b) < 0.05
                    ):
                        pos = min(
                            pp,
                            key=lambda p: math.hypot(
                                p["source_x"] - i, p["source_y"] - b
                            ),
                        )["designator"]
        if pos or re.search(
            r"CAP-SMD_BD|ELECTROLYT|TANTAL|CPOL",
            pkg + " " + (r.get("description") or ""),
            re.I,
        ):
            family = "C phân cực"
    return dict(
        family=family,
        pos=pos,
        pre=par.get("pre", "U?"),
        package=pkg,
        mpn=par.get("Manufacturer Part") or r["title"],
        pins=pp,
        params=par,
    )


def model_bytes(path):
    data = Path(path).read_bytes()
    if b"ISO-10303-21;" not in data[:512] or b"END-ISO-10303-21;" not in data:
        raise ValueError("STEP không hợp lệ")
    return data


def source_fp(opt):
    lib = service.AltiumPcbLib(Path(opt["library"]))
    f = lib.find_footprint(opt["source"])
    if f is None:
        raise ValueError("Không tìm thấy footprint mẫu")
    return lib, f


def validate(opt, payload):
    info = inspect_part(payload)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*[?]", opt["pre"]):
        raise ValueError("Designator cần có dạng R?, C?, U?…")
    for k in ["symbol", "foot"]:
        v = opt[k]
        if (
            not v.strip()
            or len(v) > 100
            or re.search(r'[\\/:*?"<>|\x00-\x1f]', v)
            or c._safe_name(v, "") != v
        ):
            raise ValueError("Tên thư viện không hợp lệ: " + v)
    ids = [p["designator"] for p in info["pins"]]
    family = opt["family"]
    if family != ORIG:
        if family in BLOCKS:
            if len(ids) < 2 or len(ids) != len(set(ids)) or not all(ids):
                raise ValueError("Mẫu khối cần các chân có mã riêng biệt.")
            if family in ("BJT", "MOSFET") and len(ids) < 3:
                raise ValueError("Cần ít nhất 3 chân.")
        elif len(ids) != 2 or len(set(ids)) != 2:
            raise ValueError("Mẫu này cần đúng hai chân riêng biệt.")
        raw_fp = (payload["result"].get("packageDetail") or {}).get("dataStr") or {}
        if raw_fp and set(ids) != set(pads(raw_fp)):
            raise ValueError("Số chân symbol và số pad không khớp.")
        if (
            info["family"] in POLAR
            and family != info["family"]
            and not (family in ["D", "LED"] and info["family"] in ["D", "LED"])
        ):
            raise ValueError("Không được bỏ dấu cực của linh kiện phân cực.")
        if family in POLAR and (opt["positive"] not in ids or not opt["confirm"]):
            raise ValueError(
                "Xác nhận chân dương/anode theo datasheet trước khi dùng mẫu."
            )
    if opt.get("library"):
        if (
            opt.get("hash")
            and opt["hash"]
            != hashlib.sha256(Path(opt["library"]).read_bytes()).hexdigest()
        ):
            raise ValueError("PcbLib mẫu đã thay đổi. Kiểm tra và áp dụng lại.")
        if not opt["checked"]:
            raise ValueError(
                "Cần xác nhận kích thước và pin mapping của footprint mẫu."
            )
        if opt.get("step"):
            raise ValueError(
                "Footprint mẫu dùng model kèm theo. Bỏ STEP rời hoặc chọn footprint EasyEDA."
            )
        lib, fp = source_fp(opt)
        src = {str(p.designator) for p in fp.pads if p.designator}
        target = set(pads(payload["result"]["packageDetail"]["dataStr"]))
        if not target or src != target:
            raise ValueError(f"Pad mẫu {sorted(src)} khác pad gốc {sorted(target)}")
        if Path(opt["library"]).parent == ROOT:
            expected = "R" if opt["source"].startswith("RES") else "C"
            if (
                info["family"] != expected
                or opt["source"].split()[1].split("_")[0] not in info["package"]
            ):
                raise ValueError("Sai loại hoặc cỡ package R/MLCC. Kiểm tra lại mẫu.")
    if opt.get("step"):
        data = model_bytes(opt["step"])
        if opt.get("hash") and opt["hash"] != hashlib.sha256(data).hexdigest():
            raise ValueError("STEP đã thay đổi. Kiểm tra và áp dụng lại.")
        if not all(math.isfinite(x) for x in opt["offsets"]):
            raise ValueError("Offset không hợp lệ")
    return info


def block_size(pp):
    return max(500, 100 * (2 + max(len(str(p["name"])) for p in pp))), 100 * (
        (len(pp) + 3) // 4
    )


def draw(sym, opt, info):
    kind = opt["family"]
    pp = info["pins"]
    if kind in BLOCKS:
        w, h = block_size(pp)
        for side in (-1, 1):
            sym.add_line(side * w, -h, side * w, h, color=136)
            sym.add_line(-w, side * h, w, side * h, color=136)
        rows = (len(pp) + 1) // 2
        for i, p in enumerate(pp):
            left = i < rows
            row = i if left else len(pp) - 1 - i
            sym.add_pin(
                c.make_sch_pin(
                    designator=p["designator"],
                    name=p["name"],
                    location_mils=c.SchPointMils(
                        -w if left else w, h - 100 - row * 100
                    ),
                    orientation=c.Rotation90.DEG_180 if left else c.Rotation90.DEG_0,
                    length_mils=100,
                    name_visible=True,
                    designator_visible=True,
                    electrical_type=c._electrical(p["type"]),
                )
            )
        return
    if kind not in POLAR:
        pp = sorted(pp, key=lambda p: p["designator"])
    if kind in POLAR:
        pp = sorted(pp, key=lambda p: p["designator"] != opt["positive"])
    half = opt["span"] // 2
    scale = 0.5 if half == 150 else 1

    def line(a, b, x, y):
        sym.add_line(
            round(a * scale),
            round(b * scale),
            round(x * scale),
            round(y * scale),
            color=136,
        )

    def poly(*pts):
        for a, b in zip(pts, pts[1:]):
            line(*a, *b)

    if kind == "R":
        sym.add_rectangle(
            round(-80 * scale), -30, round(80 * scale), 30, color=136, is_solid=False
        )
        w = 80
    elif kind.startswith("C"):
        w = 20
        line(-20, -68, -20, 68)
        line(20, -68, 20, 68)
        if kind in POLAR:
            line(-86, 52, -46, 52)
            line(-66, 32, -66, 72)
    elif kind == "L":
        w = 100
        for i in range(4):
            poly(
                *[
                    (
                        round(-75 + i * 50 - 25 * math.cos(j * math.pi / 10)),
                        round(40 * math.sin(j * math.pi / 10)),
                    )
                    for j in range(11)
                ]
            )
    else:
        w = 50
        poly((-50, -55), (-50, 55), (50, 0), (-50, -55))
        line(50, -55, 50, 55)
        if kind == "LED":
            for x in [-25, 20]:
                line(x, 53, x + 38, 91)
                poly((x + 19, 91), (x + 38, 91), (x + 38, 72))
    w = round(w * scale)
    for sign, p in zip([-1, 1], pp):
        anchor = half - 100
        if anchor != w:
            sym.add_line(sign * anchor, 0, sign * w, 0, color=136)
        sym.add_pin(
            c.make_sch_pin(
                designator=p["designator"],
                name=p["name"],
                location_mils=c.SchPointMils(sign * anchor, 0),
                orientation=c.Rotation90.DEG_180 if sign < 0 else c.Rotation90.DEG_0,
                length_mils=100,
                name_visible=False,
                designator_visible=False,
                electrical_type=c.PinElectrical.PASSIVE,
            )
        )


def copy_fp(lib, part, opt):
    src, f = source_fp(opt)
    if lib.find_footprint(part.footprint_name):
        raise ValueError("Tên footprint đã tồn tại")
    existing = {m.id: i for i, (m, _) in enumerate(lib.get_embedded_model_entries())}
    models = {m.id: (i, m) for i, (m, _) in enumerate(src.get_embedded_model_entries())}
    for body in f.component_bodies:
        key = body.model_id
        if not body.model_is_embedded:
            continue
        if key not in models:
            raise ValueError("Thiếu dữ liệu model trong PcbLib mẫu")
        i, m = models[key]
        data = src.get_embedded_model_payload(i)
        if key in existing:
            if lib.get_embedded_model_payload(existing[key]) != data:
                raise ValueError("Trùng ID model khác nội dung")
        else:
            lib.add_embedded_model(
                name=m.name,
                model_data=data,
                model_id=key,
                checksum=m.checksum,
                model_source=m.model_source,
                rotation_x_degrees=m.rotation_x,
                rotation_y_degrees=m.rotation_y,
                rotation_z_degrees=m.rotation_z,
                z_offset_mils=m.z_offset,
            )
            existing[key] = len(lib.get_embedded_model_entries()) - 1
        part.has_3d = True
        part.model_name = m.name
    new = lib.add_existing_footprint(f, description=part.description)
    if new.name != part.footprint_name:
        lib.rename_footprint(new, part.footprint_name)
    if opt.get("shared"):
        new.set_parameter("LCSC Part #", "")
        new.set_parameter("Manufacturer Part", "")
        return
    new.set_parameter("LCSC Part #", part.lcsc)
    new.set_parameter("Manufacturer Part", part.mpn)


local = threading.local()


class ProfileAPI(EasyEdaApi):
    def get_component(self, code):
        ctx = getattr(local, "ctx", None)
        if not ctx:
            return super().get_component(code)
        opt, raw = ctx
        payload = deepcopy(raw)
        params = payload["result"]["dataStr"]["head"]["c_para"]
        params.update(
            {
                "Manufacturer Part": opt["symbol"],
                "package": opt["foot"],
                "pre": opt["pre"],
            }
        )
        return payload


class ProfileConverter(c.EasyEdaConverter):
    def configure_part(self, part):
        opt, raw = local.ctx
        part.mpn = opt["mpn"]
        part.manufacturer = opt["manufacturer"]
        part.description = opt["description"]
        return opt, raw

    def convert(self, *args, **kw):
        part = super().convert(*args, **kw)
        if getattr(local, "ctx", None):
            self.configure_part(part)
        return part

    def _convert_symbol(self, data, sch, part, path, params):
        if not getattr(local, "ctx", None):
            return super()._convert_symbol(data, sch, part, path, params)
        opt, raw = self.configure_part(part)
        custom = opt["family"] != ORIG
        meta = dict(opt["params"], pre=opt["pre"])
        if custom:
            w, h = (
                block_size(inspect_part(raw)["pins"])
                if opt["family"] in BLOCKS
                else (100, 50)
            )
            data = dict(
                data,
                shape=[],
                BBox={"x": -w / 10, "y": -h / 10, "width": w / 5, "height": h / 5},
                head=dict(data["head"], x=0, y=0),
            )
        super()._convert_symbol(data, sch, part, path, meta)
        sym = sch.get_symbol(part.symbol_name)
        if custom:
            draw(sym, opt, inspect_part(raw))
        for par in sym.parameters:
            if par.name == "Comment":
                par.text = opt["comment"]

    def _convert_footprint(self, data, lib, part, *, include_3d):
        if not getattr(local, "ctx", None):
            return super()._convert_footprint(data, lib, part, include_3d=include_3d)
        opt, _ = self.configure_part(part)
        if opt.get("library"):
            return copy_fp(lib, part, opt)
        super()._convert_footprint(
            data, lib, part, include_3d=include_3d and not opt.get("step")
        )
        if opt.get("step"):
            self.attach(
                lib,
                next(
                    f
                    for f in lib._current_footprints_for_inventory()
                    if f.name == part.footprint_name
                ),
                part,
                opt,
            )

    def attach(self, lib, fp, part, opt):
        data = model_bytes(opt["step"])
        path = Path(opt["step"])
        x, y, z, rz = opt["offsets"]
        model = lib.add_embedded_model(name=path.name, model_data=data)
        fp.add_embedded_3d_model(
            model,
            name=path.stem,
            location_mils=(x / 0.0254, y / 0.0254),
            standoff_height_mils=z / 0.0254,
            rotation_z_degrees=rz,
        )
        part.has_3d = True
        part.model_name = path.name

    def add_3d_to_existing_footprint(self, payload, lib, fp, part):
        if getattr(local, "ctx", None):
            opt, _ = local.ctx
            if opt.get("library") or opt.get("step"):
                raise ValueError(
                    "Footprint đã tồn tại. Chọn rename để tránh thay đổi model đang dùng."
                )
        return super().add_3d_to_existing_footprint(payload, lib, fp, part)

    def download_3d_model(self, payload):
        if getattr(local, "ctx", None):
            opt, _ = local.ctx
            if opt.get("step"):
                return Path(opt["step"]).name, model_bytes(opt["step"])
            if opt.get("library"):
                lib, fp = source_fp(opt)
                ids = {b.model_id for b in fp.component_bodies if b.model_is_embedded}
                found = [
                    (m.name, lib.get_embedded_model_payload(i))
                    for i, (m, _) in enumerate(lib.get_embedded_model_entries())
                    if m.id in ids
                ]
                if len(found) != 1 or b"ISO-10303-21;" not in found[0][1][:512]:
                    raise ValueError("Mẫu cần có đúng một STEP để xuất riêng.")
                return found[0]
        return super().download_3d_model(payload)


class Importer(service.LibraryImporter):
    converter_type = ProfileConverter

    def __init__(self):
        super().__init__()
        self.api = ProfileAPI()
        self.profiles = {}

    def run_profile(self, fn, lcsc, *a, **kw):
        ctx = self.profiles.get(lcsc)
        if ctx:
            validate(*ctx)
        local.ctx = ctx
        try:
            return fn(lcsc, *a, **kw)
        finally:
            local.ctx = None

    def import_part(self, lcsc, *a, **kw):
        return self.run_profile(super().import_part, lcsc, *a, **kw)

    def download_part_asset(self, lcsc, *a, **kw):
        return self.run_profile(super().download_part_asset, lcsc, *a, **kw)
