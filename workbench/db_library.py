"""Isolated database library with reviewed, transactional publication."""

from pathlib import Path
from types import SimpleNamespace
import hashlib, json, re, os
from copy import deepcopy
from openpyxl import Workbook
from altium_monkey import AltiumPcbLib, AltiumSchLib
from altium_lcsc_importer import converter as c, revision as rev
from altium_lcsc_importer.audit import signature, validate_pair
import standardize as st
import workspace_store as store

FILES = (
    "Shared.SchLib",
    "Shared.PcbLib",
    "Parts.xlsx",
    "Workbench.DbLib",
    "workbench-index.json",
)
FIELDS = [
    "Part Number",
    "LCSC Part",
    "Manufacturer Part",
    "Manufacturer",
    "Value",
    "Comment",
    "Package",
    "Library Ref",
    "Library Path",
    "Footprint Ref",
    "Footprint Path",
    "Description",
    "Model",
    "Tolerance",
    "Power",
    "Voltage",
]


def paths(root):
    return [(Path(root).resolve() / f) for f in FILES]


def key(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def model_key(lib, f):
    models = {m.id: (i, m) for i, (m, _) in enumerate(lib.get_embedded_model_entries())}
    rows = []
    for b in f.component_bodies:
        if b.model_id not in models:
            raise ValueError("Model không nhúng hoặc thiếu dữ liệu")
        i, m = models[b.model_id]
        rows.append(
            [
                hashlib.sha256(lib.get_embedded_model_payload(i)).hexdigest(),
                m.rotation_x,
                m.rotation_y,
                m.rotation_z,
                m.z_offset,
                b.model_2d_x,
                b.model_2d_y,
                b.model_2d_rotation,
                b.model_3d_rotx,
                b.model_3d_roty,
                b.model_3d_rotz,
                b.standoff_height,
                b.overall_height,
                b.model_3d_dz,
            ]
        )
    return key(rows) if rows else ""


def export(rows, files, target):
    wb = Workbook()
    sh = wb.active
    sh.title = "Parts"
    field_map = {}
    for k in FIELDS + [k for r in rows for k in r]:
        field_map.setdefault(k.casefold(), k)
    fields = list(field_map.values())
    sh.append(fields)
    for number, row in enumerate(rows, 2):
        row = {field_map[k.casefold()]: v for k, v in row.items()}
        for i, k in enumerate(fields, 1):
            cell = sh.cell(number, i, str(row.get(k, "")))
            cell.data_type = "s"
    sh.freeze_panes = "B2"
    wb.save(files[2])
    wb.close()
    src = str(target[2])
    if any(ch in src for ch in ';"|'):
        raise ValueError("Đổi thư mục DbLib, đường dẫn không được chứa ; hoặc |")
    lines = [
        "[OutputDatabaseLinkFile]",
        "Version=1.1",
        "",
        "[DatabaseLinks]",
        f'ConnectionString=Provider=Microsoft.ACE.OLEDB.12.0;Data Source={src};Extended Properties="Excel 12.0 Xml;HDR=YES;IMEX=1";',
        "AddMode=3",
        "RemoveMode=1",
        "UpdateMode=2",
        "LeftQuote=[",
        "RightQuote=]",
        "QuoteTableNames=1",
        "UseTableSchemaName=0",
        "DefaultColumnType=VARCHAR(255)",
        "DatabasePathRelative=0",
        "LastFocusedTable=Parts$",
        "",
        "[Table1]",
        "TableName=Parts$",
        "Enabled=True",
        "UserWhere=0",
        "UserWhereText=",
    ]
    for i, k in enumerate(fields, 1):
        param = (
            f"[{k}]"
            if k
            in (
                "Library Ref",
                "Library Path",
                "Footprint Ref",
                "Footprint Path",
                "Description",
            )
            else k
        )
        lines.extend(
            [
                "",
                f"[FieldMap{i}]",
                f"Options=FieldName=Parts$.{k}|TableNameOnly=Parts$|FieldNameOnly={k}|FieldType={int(i != 1)}|ParameterName={param}|VisibleOnAdd=False|AddMode=0|RemoveMode=0|UpdateMode=0",
            ]
        )
    files[3].write_text("\n".join(lines) + "\n", encoding="utf8")


def create_symbol(sch, name, part, raw, opt, kind):
    data = raw["result"]["dataStr"]
    part = deepcopy(part)
    part.symbol_name = name
    part.description = name
    if kind != st.ORIG:
        sym = sch.add_symbol(name, name)
        info = st.inspect_part(raw)
        w, h = st.block_size(info["pins"]) if kind in st.BLOCKS else (150, 100)
        sym.add_designator(opt["pre"], w, h + 150)
        sym.add_parameter("Comment", "=Value", x=w, y=h + 50, is_hidden=False)
        st.draw(sym, opt, info)
    else:
        cv = c.EasyEdaConverter(None)
        cv.database_symbol = True
        cv._convert_symbol(data, sch, part, "", dict(pre=opt["pre"]))
    if any("pin" in w.lower() for w in part.warnings):
        raise ValueError("\n".join(part.warnings))


def inspect_code(api, code):
    payload = api.api.get_component(code)
    profile = st.local.ctx
    raw = profile[1] if profile else payload
    params = raw["result"]["dataStr"]["head"]["c_para"]
    opt = (
        profile[0]
        if profile
        else dict(pre=params.get("pre", "U?"), family=st.ORIG, span=500)
    )
    pins = st.pins(raw["result"]["dataStr"])
    if (
        not profile
        and opt["pre"].rstrip("?") == "R"
        and sorted(p["designator"] for p in pins) == ["1", "2"]
    ):
        opt["family"] = "R"
    cv = api.converter_type(api.api.download_step)
    pcb = AltiumPcbLib()
    part = cv.convert(
        payload,
        AltiumSchLib(),
        pcb,
        "",
        include_symbol=False,
        include_footprint=True,
        include_3d=True,
    )
    return raw, opt, part, pcb


def unique(base, names):
    used = {n.casefold() for n in names}
    base = c._safe_name(base, "PART")[:26]
    n = 1
    name = base
    while name.casefold() in used:
        n += 1
        name = f"{base}_{n}"
    return name


def prepare(
    api,
    root,
    code,
    value="",
    internal="",
    reuse_symbol=True,
    reuse_fp=True,
    reuse_model=True,
    only=False,
):
    target = paths(root)
    entry = store.get("parts", code, {})
    if entry.get("approval") == "Cấm dùng":
        raise ValueError("Linh kiện đang bị cấm dùng")
    with rev.stage(target) as (files, before):
        a, b, x, d, index = files
        state = {"rows": [], "symbols": {}, "feet": {}}
        if any(before):
            if not all(before):
                raise ValueError(
                    "Bộ thư viện DbLib thiếu tệp hoặc trùng tên với tệp có sẵn"
                )
            state = json.loads(index.read_text("utf8"))
            if state["hashes"] != before[:4]:
                raise ValueError(
                    "Thư viện đã sửa ngoài Workbench. Dừng để bảo toàn dữ liệu."
                )
        rows = state["rows"]
        if any(r["LCSC Part"] == code for r in rows):
            raise ValueError(code + " đã có trong Database Library")
        raw, opt, part, source = api.run_profile(lambda k: inspect_code(api, k), code)
        if part.lcsc and part.lcsc.upper() != code:
            raise ValueError("Mã nguồn không khớp")
        data = raw["result"]["dataStr"]
        params = {**data["head"]["c_para"], **opt.get("params", {})}
        kind = opt["family"]
        pre = opt["pre"].rstrip("?")
        value = (
            value.strip()
            or params.get("Value")
            or params.get("Resistance")
            or params.get("Capacitance")
            or ""
        )
        if not value and pre in ("R", "C", "L"):
            raise ValueError("Nhập Value trước khi ghi")
        value = str(value or part.mpn)
        family = {"R": "RES", "C": "CAP", "L": "IND"}.get(pre, pre or "PART")
        internal = internal.strip() or entry.get("id", "").strip()
        ids = {r["Part Number"].casefold() for r in rows}
        if not internal:
            n = 1
            while f"{family}-{n:05d}".casefold() in ids:
                n += 1
            internal = f"{family}-{n:05d}"
        if internal.casefold() in ids:
            raise ValueError("Trùng mã nội bộ " + internal)
        # Compare the actual shared drawing without the commercial part name.
        preview = AltiumSchLib(show_comments_designators=True)
        create_symbol(preview, "MODEL", part, raw, opt, kind)
        preview_path = a.parent / "probe.SchLib"
        preview.save(preview_path)
        preview = AltiumSchLib(preview_path)
        pins = st.pins(data)
        symbol_key = key(
            [
                pre,
                kind,
                re.sub(r'\bid\s*=\s*"[A-Z]{8}"', "", preview.symbol_to_svg("MODEL"))
                if kind == st.ORIG
                else opt.get("span"),
                [(p["designator"], p["type"], p["name"]) for p in pins]
                if kind == st.ORIG or kind in st.BLOCKS
                else sorted(p["designator"] for p in pins),
                opt.get("positive"),
            ]
        )

        sch = (
            AltiumSchLib(a)
            if a.exists()
            else AltiumSchLib(show_comments_designators=True)
        )
        pcb = AltiumPcbLib(b) if b.exists() else AltiumPcbLib()
        probe = a.parent / "probe.PcbLib"
        source.save(probe)
        source = AltiumPcbLib(probe)
        fp = source.find_footprint(part.footprint_name)
        if not fp or not fp.pads:
            raise ValueError("Thiếu footprint hoặc pad")
        model = model_key(source, fp)
        geo = key(
            [signature(fp), fp.to_svg(), part.warnings, code if part.warnings else ""]
        )
        symbols = state["symbols"]
        feet = state["feet"]
        sn = next(
            (n for n, k in symbols.items() if k == symbol_key and reuse_symbol), None
        )
        fn = next(
            (
                n
                for n, k in feet.items()
                if k == [geo, model] and reuse_fp and (reuse_model or not model)
            ),
            None,
        )
        if only and not (sn and fn):
            raise ValueError("Chưa đủ symbol và footprint tương thích để chỉ thêm dòng")
        new_s, new_f = not sn, not fn
        if new_s:
            sn = unique(family if kind != st.ORIG else part.symbol_name, symbols)
            create_symbol(sch, sn, part, raw, opt, kind)
            symbols[sn] = symbol_key
            sch.save(a)
        if new_f:
            fn = unique(part.footprint_name, feet)
            blank = SimpleNamespace(footprint_name=fn, description=fn, lcsc="", mpn="")
            st.copy_fp(
                pcb,
                blank,
                dict(library=str(probe), source=part.footprint_name, shared=True),
            )
            pcb.save(b)
            feet[fn] = [geo, model]
        sch, pcb = AltiumSchLib(a), AltiumPcbLib(b)
        validate_pair(sch, pcb, sn, fn)
        if not sch.get_symbol(sn).pins:
            raise ValueError("Thiếu pin")
        saved = pcb.find_footprint(fn)
        if model_key(pcb, saved) != model or signature(saved) != signature(fp):
            raise ValueError("Sai khác pad hoặc STEP sau khi lưu")
        row = dict(
            zip(
                FIELDS,
                [
                    internal,
                    code,
                    part.mpn,
                    part.manufacturer,
                    value,
                    value,
                    params.get("package", part.footprint_name),
                    sn,
                    str(target[0]),
                    fn,
                    str(target[1]),
                    part.description,
                    part.model_name or "",
                    params.get("Tolerance", ""),
                    params.get("Power", ""),
                    params.get("Voltage", ""),
                ],
            )
        )
        for k, v in params.items():
            if (
                re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]{0,49}", k)
                and k.casefold()
                not in {
                    f.casefold()
                    for f in FIELDS
                    + ["pre", "name", "nameAlias", "Supplier Part", "Designator"]
                }
                and isinstance(v, (str, int, float))
            ):
                row[k] = str(v)
        rows.append(row)
        export(rows, files, target)
        state["hashes"] = [rev.digest(p) for p in files[:4]]
        index.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
        return SimpleNamespace(
            row=row,
            news=new_s,
            newf=new_f,
            model=model,
            notes=part.warnings,
            target=target,
            before=before,
            changes={
                i: p.read_bytes()
                for i, p in enumerate(files)
                if rev.digest(p) != before[i]
            },
            count=len(rows),
        )


def commit(plan):
    if store.get("parts", plan.row["LCSC Part"], {}).get("approval") == "Cấm dùng":
        raise ValueError("Cấm dùng")
    with rev.stage(plan.target) as (files, before):
        if before != plan.before:
            raise ValueError("Thư viện vừa thay đổi. Hãy đối chiếu lại.")
        for i, data in plan.changes.items():
            files[i].write_bytes(data)
        rev.publish(plan.target, files, before, "DbLib " + plan.row["LCSC Part"])
    return plan.target[3]


def dialog(app):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    w = tk.Toplevel(app)
    w.title("Database Library · Altium")
    w.geometry("780x570")
    w.minsize(670, 490)
    body = ttk.Frame(w, padding=14)
    body.pack(fill="both", expand=True)
    body.columnconfigure(1, weight=1)
    body.rowconfigure(7, weight=1)
    root = tk.StringVar(
        value=store.get(
            "settings",
            "dblib",
            str(Path.home() / "Documents" / "EasyEDA2Altium" / "DbLib"),
        )
    )
    code = tk.StringVar(value=app.selected or "")
    value = tk.StringVar()
    internal = tk.StringVar()
    flags = [tk.BooleanVar(value=x) for x in [True, True, True, False]]
    state = {}

    def reset(*_):
        state.clear()
        save.configure(state="disabled")
        status.set("Đối chiếu lại sau khi thay đổi lựa chọn.")

    def browse():
        path = filedialog.askdirectory(parent=w)
        if path:
            root.set(path)

    def folder():
        p = Path(root.get().strip())
        if not p.is_absolute() or not p.is_dir():
            raise ValueError("Chưa tạo thư mục DbLib")
        os.startfile(str(p))

    for i, (label, var) in enumerate(
        [
            ("Thư mục DbLib", root),
            ("Mã LCSC", code),
            ("Giá trị (tự lấy nếu trống)", value),
            ("Mã nội bộ (tự tạo nếu trống)", internal),
        ]
    ):
        ttk.Label(body, text=label).grid(row=i, column=0, sticky="w", pady=5)
        ttk.Entry(body, textvariable=var).grid(row=i, column=1, sticky="ew", padx=8)
    ttk.Button(body, text="Chọn…", command=browse).grid(row=0, column=2)
    ttk.Button(body, text="Lấy mã chọn", command=lambda: code.set(app.require())).grid(
        row=1, column=2
    )
    box = ttk.Frame(body)
    box.grid(row=4, column=0, columnspan=3, sticky="w", pady=8)
    for v, label in zip(
        flags,
        ["Dùng lại Symbol", "Dùng lại Footprint", "Dùng lại STEP", "Chỉ thêm dòng"],
    ):
        ttk.Checkbutton(box, text=label, variable=v).pack(side="left", padx=5)
    ttk.Label(
        body,
        text="Tự so khớp pad, hình vẽ và model nhúng. STEP đi cùng footprint. Kiểm tra cực tính trước khi ghi.",
        wraplength=630,
    ).grid(row=5, column=0, columnspan=3, sticky="w")
    status = tk.StringVar(
        value="Chế độ riêng · Không ghi vào SchLib/PcbLib đang chọn trên cửa sổ chính."
    )
    ttk.Label(body, textvariable=status, wraplength=635).grid(
        row=6, column=0, columnspan=3, sticky="w", pady=8
    )
    table = ttk.Treeview(body, columns=("field", "data"), show="headings", height=9)
    table.heading("field", text="Trường")
    table.heading("data", text="Dữ liệu dự kiến")
    table.column("field", width=155, stretch=False)
    table.column("data", width=430)
    table.grid(row=7, column=0, columnspan=3, sticky="nsew")
    scroll = ttk.Scrollbar(body, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.grid(row=7, column=3, sticky="ns")

    def check():
        reset()
        table.delete(*table.get_children())
        k = code.get().strip().upper()
        p = Path(root.get().strip())
        if not p.is_absolute() or not re.fullmatch(r"C[1-9]\d{2,10}", k):
            raise ValueError("Kiểm tra thư mục và mã LCSC")
        args = (
            app.importer,
            p,
            k,
            value.get(),
            internal.get(),
            *(v.get() for v in flags),
        )
        token = object()
        state["token"] = token
        status.set("Đang tải và đối chiếu thư viện…")

        def show(plan):
            if not w.winfo_exists() or state.get("token") != token:
                return
            if isinstance(plan, Exception):
                status.set(str(plan))
                return
            state["plan"] = plan
            for f, v in plan.row.items():
                table.insert("", "end", values=(f, v))
            status.set(
                "Symbol "
                + ("tạo mới" if plan.news else "dùng lại")
                + "   ·   Footprint "
                + ("tạo mới" if plan.newf else "dùng lại")
                + "   ·   STEP "
                + (
                    "thiếu"
                    if not plan.model
                    else "nhúng mới"
                    if plan.newf
                    else "dùng lại"
                )
                + "   ·   "
                + str(plan.count)
                + " dòng sau ghi"
            )
            for note in plan.notes:
                table.insert("", "end", values=("Cảnh báo", note))
            save.configure(state="normal")

        app.enqueue(lambda: prepare(*args), show)

    def write():
        app.check_role()
        plan = state["plan"]
        if not messagebox.askyesno(
            "Database Library",
            plan.row["LCSC Part"]
            + " · "
            + plan.row["Part Number"]
            + " · "
            + plan.row["Value"]
            + "\n"
            + status.get()
            + "\n"
            + "\n".join(plan.notes)
            + "\nGhi vào "
            + str(plan.target[0].parent)
            + "?",
            parent=w,
        ):
            return

        def finish(result):
            if isinstance(result, Exception):
                messagebox.showerror("DbLib", str(result))
                if w.winfo_exists():
                    status.set("Ghi thất bại. Đóng tệp đang mở và đối chiếu lại.")
                return
            store.put("settings", "dblib", str(result.parent))
            app.status.set("Đã ghi " + str(result))
            if w.winfo_exists():
                status.set("Đã ghi. Mở Workbench.DbLib trong Altium để sử dụng.")

        reset()
        status.set("Đang ghi thư viện…")
        app.enqueue(lambda: commit(plan), finish)

    buttons = ttk.Frame(body)
    buttons.grid(row=8, column=0, columnspan=3, sticky="ew", pady=10)
    ttk.Button(buttons, text="Đối chiếu trước khi ghi", command=check).pack(side="left")
    save = ttk.Button(buttons, text="Ghi DbLib", command=write, state="disabled")
    save.pack(side="left", padx=8)
    ttk.Button(buttons, text="Mở thư mục", command=folder).pack(side="right")
    for v in (root, code, value, internal, *flags):
        v.trace_add("write", reset)
    return w
