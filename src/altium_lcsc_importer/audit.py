"""Read-back checks for Altium library records, in millimetres."""

from collections import Counter, defaultdict
from altium_monkey import AltiumPcbLib, AltiumSchLib
from .catalog import _symbol_footprint_name, list_catalog_entries
from .revision import stage


def pad_info(p):
    unit = 0.0254 / 10000
    return dict(
        num=str(p.designator).strip(),
        x=p.x_mils * 0.0254,
        y=p.y_mils * 0.0254,
        w=p.top_width * unit,
        h=p.top_height * unit,
        rot=p.rotation % 360,
        hole=p.hole_size_mils * 0.0254,
        slot=p.slot_size * unit,
        layer=int(p.layer),
        shape=int(p.shape),
        drill=int(p.hole_shape),
        slot_rotation=p.slot_rotation,
        mask=p.soldermask_expansion_mils,
        paste=p.pastemask_expansion_mils,
        mask_rule=str(p.soldermask_expansion_mode),
        paste_rule=str(p.pastemask_expansion_mode),
        bottom=(p.bot_width, p.bot_height, str(p.bot_shape)),
        mid=(p.mid_width, p.mid_height, str(p.mid_shape)),
    )


def signature(fp):
    return tuple(
        sorted(
            tuple(
                round(v, 5) if isinstance(v, float) else v for v in pad_info(p).values()
            )
            for p in fp.pads
        )
    )


def mapping(symbol, foot):
    pins = {str(x.designator).strip() for x in symbol.pins if str(x.designator).strip()}
    pads = {str(x.designator).strip() for x in foot.pads if str(x.designator).strip()}
    return sorted(pins - pads), sorted(pads - pins)


def validate_pair(sch, pcb, sname, fname):
    if not (sname and fname):
        return
    sym = sch.get_symbol(sname)
    fp = pcb.find_footprint(fname)
    if not sym or not fp:
        raise ValueError("Thiếu symbol hoặc footprint sau khi ghi")
    missing, extra = mapping(sym, fp)
    if sym.pins and (missing or extra):
        raise ValueError(
            f"Pin/pad không khớp: thiếu pad {missing}, pad dư {extra}. Kiểm tra EP/NC."
        )
    check_models(pcb, fp)


def check_models(lib, fp):
    ids = {m.id for m in lib.embedded_model_summaries() if m.payload_available}
    for b in fp.component_bodies:
        if b.model_is_embedded and b.model_id not in ids:
            raise ValueError("Thiếu model nhúng " + fp.name)


def audit(paths):
    with stage(paths) as (copies, _):
        a, b, d = copies
        sch = AltiumSchLib(a) if a.exists() else AltiumSchLib()
        pcb = AltiumPcbLib(b) if b.exists() else AltiumPcbLib()
        rows = list_catalog_entries(d) if d.exists() else []
        issues = []
        used = set()
        names = set()
        shapes = defaultdict(list)
        links = set()
        for path in copies:
            if not path.exists():
                issues.append("Thiếu tệp · " + path.name)
        for s in sch.symbols:
            names.add(s.name)
            for k, n in Counter(x.name.casefold() for x in s.parameters).items():
                if n > 1:
                    issues.append(f"{s.name} · tham số trùng {k}")
            name = _symbol_footprint_name(s)
            used.add(name)
            fp = pcb.find_footprint(name) if name else None
            if not fp:
                issues.append(f"{s.name} · không tìm thấy footprint {name}")
                continue
            missing, extra = mapping(s, fp)
            if missing or extra:
                issues.append(f"{s.name} · thiếu pad {missing} · pad dư {extra}")
            if not s.pins:
                issues.append(s.name + " · không có chân")
            links.add((s.name, name))
        for name in pcb.footprint_names():
            fp = pcb.find_footprint(name)
            if name not in used:
                issues.append(name + " · chưa thấy liên kết chính trong SchLib này")
            if not fp.pads:
                issues.append(name + " · không có pad")
            else:
                shapes[signature(fp)].append(name)
            try:
                check_models(pcb, fp)
            except ValueError as e:
                issues.append(str(e))
            for p in fp.pads:
                info = pad_info(p)
                if min(info["w"], info["h"]) <= 0 or info["hole"] > min(
                    info["w"], info["h"]
                ):
                    issues.append(
                        f"{name} · kiểm tra kích thước/drill pad {p.designator}"
                    )
        for group in shapes.values():
            if len(group) > 1:
                issues.append("Trùng bố trí pad · " + ", ".join(group))
        for r in rows:
            key = (r["Symbol Name"], r["Package / Footprint"])
            if key not in links:
                issues.append(
                    str(r["LCSC Part #"]) + " · Catalog lệch / liên kết chưa đủ"
                )
        for sym in names - {r["Symbol Name"] for r in rows}:
            issues.append(sym + " · chưa có trong Catalog")
        return [
            f"{len(names)} symbol · {len(pcb.footprint_names())} footprint · {len(rows)} dòng Catalog · {len(issues)} mục cần xem"
        ] + issues
