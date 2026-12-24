"""Read back staged CAD files instead of assuming conversion is lossless."""

import base64, tempfile, math, json, secrets
from pathlib import Path
from altium_monkey import AltiumPcbLib, AltiumSchLib
from altium_lcsc_importer.audit import pad_info, signature, mapping, check_models
from altium_lcsc_importer.catalog import _symbol_footprint_name
import preview


def encode(data):
    return base64.b64encode(data).decode("ascii")


def measure(pads):
    rows = []
    for p in pads:
        x, y = p["x"], p["y"]
        w, h = p["w"], p["h"]
        drill = max(p["hole"], p["slot"])
        text = f"{p['num']} · {x:.3f}, {y:.3f} · {w:.3f} × {h:.3f}"
        if drill:
            text += f" · Ø {p['hole']:.3f} · slot {p['slot']:.3f} · vòng xấp xỉ {(min(w, h) - drill) / 2:.3f}"
        choices = [
            (math.hypot(q["x"] - x, q["y"] - y), j)
            for j, q in enumerate(pads)
            if q != p
        ]
        if choices:
            pitch, j = min(choices)
            other = pads[j]
            text += f" · tâm → {other['num']} {pitch:.3f}"
            if all(q["rot"] % 90 == 0 for q in (p, other)):
                ax, ay = (h, w) if p["rot"] % 180 else (w, h)
                bx, by = (
                    (other["h"], other["w"])
                    if other["rot"] % 180
                    else (other["w"], other["h"])
                )
                gap = math.hypot(
                    max(0, abs(x - other["x"]) - (ax + bx) / 2),
                    max(0, abs(y - other["y"]) - (ay + by) / 2),
                )
                text += f" · khe bao {gap:.3f}"
        rows.append(text)
    return rows


def readback(api, code, paths, existing=False):
    with tempfile.TemporaryDirectory(prefix="wb-check-") as folder:
        a, b, d = paths
        warnings = []
        if existing:
            from altium_lcsc_importer.catalog import find_catalog_entry

            if not d.is_file():
                raise ValueError("Chưa có Catalog")
            entry = find_catalog_entry(d, code)
            if not entry:
                raise ValueError("Không thấy mã này trong Catalog")
            sn, fn = entry["Symbol Name"], entry["Package / Footprint"]
        else:
            a, b, d = [
                Path(folder) / f for f in ["test.SchLib", "test.PcbLib", "test.db"]
            ]
            item = api.import_part(code, a, b, d).part
            sn, fn = item.symbol_name, item.footprint_name
            warnings = list(item.warnings)
        sch = AltiumSchLib(a)
        pcb = AltiumPcbLib(b)
        s = sch.get_symbol(sn)
        f = pcb.find_footprint(fn)
        if not s or not f:
            raise ValueError("Thiếu symbol hoặc footprint")
        check_models(pcb, f)
        missing, extra = mapping(s, f)
        if missing or extra:
            warnings.append(f"Thiếu pad {missing} · pad dư {extra}")
        if _symbol_footprint_name(s) != fn:
            warnings.append("Liên kết footprint không khớp")
        pads = [pad_info(p) for p in f.pads]
        if not pads or not s.pins:
            warnings.append("Thiếu pin hoặc pad")
        same = []
        if not existing and paths[1].exists():
            target = AltiumPcbLib(paths[1])
            key = signature(f)
            for name in target.footprint_names():
                other = target.find_footprint(name)
                if signature(other) == key:
                    same.append(name)
                elif name.casefold() == fn.casefold():
                    warnings.append(
                        "Trùng tên nhưng pad khác thư viện đích. Chọn rename."
                    )
        models = []
        for body in f.component_bodies:
            for i, (model, _) in enumerate(pcb.get_embedded_model_entries()):
                if model.id != body.model_id:
                    continue
                raw = pcb.get_embedded_model_payload(i)
                if b"ISO-10303-21" in raw[:512]:
                    models.append(
                        dict(
                            format="step",
                            name=model.name,
                            data=encode(raw),
                            rotation=[
                                body.model_3d_rotx,
                                body.model_3d_roty,
                                body.model_3d_rotz,
                            ],
                            translation=[
                                v * 0.0254 / 10000
                                for v in (
                                    body.model_2d_x,
                                    body.model_2d_y,
                                    body.model_3d_dz,
                                )
                            ],
                        )
                    )
        info = dict(
            title=code + " · " + sn + " / " + fn,
            source="Thư viện hiện tại" if existing else "Bản chuyển đổi tạm",
            symbol=encode(sch.symbol_to_svg(sn).encode()),
            footprint=encode(f.to_svg().encode()),
            pins=[str(x.designator) + "  " + str(x.name) for x in s.pins],
            pads=measure(pads),
            models=models,
            center=[
                (min(p[k] for p in pads) + max(p[k] for p in pads)) / 2
                for k in ("x", "y")
            ]
            if pads
            else None,
            warnings=warnings,
            same=same,
        )
        return info


def register(code, info):
    url = preview.address(code, "").split("index.html")[0]
    key = secrets.token_hex(12)
    preview.reports[key] = json.dumps(info).encode()
    while len(preview.reports) > 3:
        preview.reports.pop(next(iter(preview.reports)))
    return url + "review.html?id=" + key
