import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import hashlib
import workspace_store as store
from standardize import (
    Importer,
    LIBS,
    ORIG,
    POLAR,
    BLOCKS,
    TYPES,
    draw,
    inspect_part,
    validate,
    EasyEdaApi,
    service,
)
from pathlib import Path


def expand(rule, values):
    for k, v in values.items():
        rule = rule.replace("{" + k + "}", str(v))
    if "{" in rule or "}" in rule:
        raise ValueError("Biến không hợp lệ trong quy tắc đặt tên")
    return rule.strip()


class Dialog(tk.Toplevel):
    def __init__(self, owner, code, payload):
        super().__init__(owner)
        self.owner = owner
        self.code = code
        self.payload = payload
        info = self.info = inspect_part(payload)
        prior = owner.importer.profiles.get(code, ({},))[0]
        self.title("Chuẩn hóa linh kiện  ·  " + code)
        self.transient(owner)
        self.geometry("860x660")
        self.minsize(810, 630)
        self.configure(bg=owner.style.lookup("TFrame", "background"))
        dark = owner.theme == "dark"
        owner.style.configure(
            "TNotebook.Tab",
            padding=(13, 7),
            background="#414955" if dark else "#dde6ed",
            foreground="#ffffff" if dark else "#183751",
        )
        owner.style.map(
            "TNotebook.Tab",
            background=[("selected", "#216da6")],
            foreground=[("selected", "#ffffff")],
        )
        self.vars = {}
        self.library = prior.get("library", "")
        self.source = prior.get("source", "")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        header = ttk.Frame(self, padding=(16, 12))
        header.grid(sticky="ew", row=0)
        ttk.Label(header, text=info["mpn"], style="Brand.TLabel").pack(side="left")
        ttk.Label(header, text=f"   {code}    ·    {info['package']}").pack(side="left")
        ttk.Button(header, text="Dùng bản gốc EasyEDA", command=self.reset).pack(
            side="right"
        )
        ttk.Label(
            self,
            text="    Áp dụng riêng cho mã đang chọn và lưu trên máy. Preview chính vẫn hiển thị bản EasyEDA.",
        ).grid(row=1, sticky="w")
        self.book = ttk.Notebook(self)
        self.book.grid(row=2, sticky="nsew", padx=14, pady=10)
        a, b, d = [self.tab(n) for n in ["Symbol và tên", "Tham số", "Footprint và 3D"]]
        self.field(a, 0, "family", "Mẫu symbol", prior.get("family", ORIG), TYPES)
        self.field(
            a, 1, "span", "Khoảng cách chân (mil)", prior.get("span", 400), [300, 400]
        )
        self.field(a, 2, "pre", "Designator", prior.get("pre", info["pre"]))
        self.field(
            a,
            3,
            "positive",
            "Chân + / Anode",
            prior.get("positive", info["pos"]),
            [""] + [p["designator"] for p in info["pins"]],
        )
        self.confirm = tk.BooleanVar(value=prior.get("confirm", False))
        ttk.Checkbutton(
            a,
            text="Đã kiểm tra cực tính và số chân theo datasheet",
            variable=self.confirm,
        ).grid(row=4, column=1, sticky="w", pady=4)
        self.field(a, 5, "srule", "Quy tắc tên symbol", prior.get("srule", "{MPN}"))
        self.field(a, 6, "frule", "Quy tắc tên footprint", prior.get("frule", "{PKG}"))
        ttk.Label(
            a, text="Biến hỗ trợ   {MPN}   {LCSC}   {PKG}   {TYPE}   {VALUE}   {MFR}"
        ).grid(row=7, column=1, sticky="w")
        ttk.Button(a, text="Gợi ý theo linh kiện", command=self.suggest).grid(
            row=8, column=0, sticky="w", pady=6
        )
        pintext = "   ".join(
            p["designator"] + "=" + p["name"] for p in info["pins"][:8]
        )
        ttk.Label(
            a,
            text=f"Nhận diện: {info['family']}   ·   + / A dự kiến: {info['pos'] or 'chưa rõ'}   ·   {pintext}",
            wraplength=545,
        ).grid(row=8, column=1, sticky="w")
        ttk.Label(
            a,
            text="Mẫu phân cực đặt chân + / A bên trái. Mẫu R, C, L dùng hai chân thụ động.",
            wraplength=690,
        ).grid(row=9, columnspan=2, sticky="w")
        self.canvas = tk.Canvas(a, height=85, bg="#17242f", highlightthickness=0)
        self.canvas.grid(row=10, columnspan=2, sticky="ew", pady=4)
        self.canvas.bind("<Configure>", self.update_names)
        self.field(
            b,
            0,
            "manufacturer",
            "Manufacturer",
            prior.get("manufacturer", info["params"].get("Manufacturer", "")),
        )
        self.field(b, 1, "comment", "Comment", prior.get("comment", info["mpn"]))
        self.field(
            b,
            2,
            "description",
            "Description",
            prior.get("description", payload["result"].get("description") or ""),
        )
        ttk.Label(
            b,
            text="Mỗi dòng một tham số dạng Tên = Giá trị. MPN và mã LCSC giữ nguyên để truy xuất nguồn.",
        ).grid(row=3, columnspan=2, sticky="w", pady=7)
        self.params = tk.Text(
            b, height=7, font=("Consolas", 10), undo=True, wrap="none"
        )
        self.params.configure(
            bg="#25272a" if dark else "white",
            fg="white" if dark else "#183751",
            insertbackground="white" if dark else "black",
        )
        self.params.grid(row=4, columnspan=2, sticky="nsew")
        b.rowconfigure(4, weight=1)
        self.reserved = {
            "pre",
            "name",
            "package",
            "manufacturer",
            "manufacturer part",
            "supplier part",
            "lcsc part #",
            "designator",
            "comment",
            "easyeda url",
        }
        self.params.insert(
            "1.0",
            "\n".join(
                str(k) + " = " + str(v)
                for k, v in prior.get("params", info["params"]).items()
                if k.casefold() not in self.reserved and v
            ),
        )
        choice = (
            self.source
            if self.source in LIBS and self.library == str(LIBS[self.source])
            else ("PcbLib nội bộ" if self.library else ORIG)
        )
        self.field(
            d,
            0,
            "fpchoice",
            "Nguồn footprint",
            choice,
            [ORIG, "PcbLib nội bộ"] + sorted(LIBS),
        )
        self.field(d, 1, "lib", "Thư viện mẫu", self.library)
        self.vars["lib"][1].configure(state="readonly")
        ttk.Button(d, text="Chọn PcbLib…", command=self.pick_lib).grid(
            row=1, column=2, padx=5
        )
        self.field(
            d, 2, "source", "Footprint trong thư viện", self.source, [self.source]
        )
        self.checked = tk.BooleanVar(value=prior.get("checked", False))
        ttk.Checkbutton(
            d,
            text="Đã đối chiếu kích thước pad, pitch, hướng và số chân",
            variable=self.checked,
        ).grid(row=3, column=1, sticky="w", pady=5)
        ttk.Label(
            d,
            text="Mẫu RES / CAP là footprint danh định của Workbench, chưa được duyệt cho sản xuất.\nMẫu PcbLib giữ model nhúng. Chọn EasyEDA nếu muốn dùng STEP rời.",
            wraplength=710,
        ).grid(row=4, columnspan=3, sticky="w", pady=7)
        self.field(d, 5, "step", "STEP dùng lại", prior.get("step", ""))
        ttk.Button(d, text="Chọn STEP…", command=self.pick_step).grid(
            row=5, column=2, padx=5
        )
        self.field(
            d,
            6,
            "offsets",
            "X, Y, Z (mm), góc Z (°)",
            ", ".join(map(str, prior.get("offsets", [0, 0, 0, 0]))),
        )
        ttk.Label(
            d,
            text="STEP rời lấy gốc footprint làm mốc. Kiểm tra căn chỉnh trong Altium. Xóa đường dẫn để dùng model gốc.",
            wraplength=700,
        ).grid(row=7, columnspan=3, sticky="w", pady=6)
        self.vars["fpchoice"][1].bind("<<ComboboxSelected>>", self.select_source)
        self.vars["source"][1].bind(
            "<<ComboboxSelected>>", lambda e: self.checked.set(False)
        )
        for k in ["positive", "family"]:
            self.vars[k][1].bind(
                "<<ComboboxSelected>>", lambda e: self.confirm.set(False)
            )
        footer = ttk.Frame(self, padding=(14, 9))
        footer.grid(row=3, sticky="ew")
        ttk.Button(
            footer, text="Áp dụng", command=self.apply, style="Primary.TButton"
        ).pack(side="right")
        ttk.Button(footer, text="Hủy", command=self.destroy).pack(side="right", padx=8)
        self.summary = ttk.Label(footer, wraplength=550)
        self.summary.pack(side="left")
        self.params.bind("<KeyRelease>", self.update_names)
        for v, _ in self.vars.values():
            v.trace_add("write", self.update_names)
        self.update_names()
        self.grab_set()
        self.bind("<Escape>", lambda e: self.destroy())

    def tab(self, name):
        f = ttk.Frame(self.book, padding=12)
        self.book.add(f, text="  " + name + "  ")
        f.columnconfigure(1, weight=1)
        return f

    def field(self, parent, row, key, title, value, values=None):
        ttk.Label(parent, text=title, width=25).grid(
            row=row, column=0, sticky="w", pady=3
        )
        var = tk.StringVar(value=value)
        w = (
            ttk.Entry(parent, textvariable=var)
            if values is None
            else ttk.Combobox(parent, textvariable=var, values=values, state="readonly")
        )
        w.grid(row=row, column=1, sticky="ew", pady=3)
        self.vars[key] = (var, w)

    def val(self, k):
        return self.vars[k][0].get().strip()

    def put(self, k, v):
        self.vars[k][0].set(v)

    def suggest(self):
        i = self.info
        family = i["family"] if len(i["pins"]) == 2 else ORIG
        self.put("family", family)
        self.put("positive", i["pos"])
        self.confirm.set(False)
        self.put("pre", i["pre"])
        rule = store.get("rules", family, {})
        self.put("span", rule.get("span", 400))
        self.put("srule", rule.get("symbol", "{TYPE}_{MPN}"))
        self.put("frule", rule.get("foot", "{PKG}_{LCSC}"))
        self.put("fpchoice", ORIG)
        for name in LIBS:
            kind, size = name.split()
            if (
                (kind == "RES" and family == "R") or (kind == "CAP" and family == "C")
            ) and i["package"] == family + size.split("_")[0]:
                self.put("fpchoice", name)
                break
        self.select_source()

    def select_source(self, event=None):
        choice = self.val("fpchoice")
        self.checked.set(False)
        self.put("lib", str(LIBS.get(choice, "")))
        self.put("source", choice if choice in LIBS else "")
        self.vars["source"][1].configure(values=[self.val("source")])
        if choice == "PcbLib nội bộ":
            self.pick_lib()

    def pick_lib(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("Altium PcbLib", "*.PcbLib")]
        )
        if not path:
            return
        try:
            names = service.AltiumPcbLib.get_footprint_names(Path(path))
            if not names:
                raise ValueError("Thư viện trống")
            self.put("fpchoice", "PcbLib nội bộ")
            self.put("lib", path)
            self.put("source", names[0])
            self.vars["source"][1].configure(values=names)
            self.checked.set(False)
        except Exception as exc:
            messagebox.showerror("PcbLib", str(exc), parent=self)

    def pick_step(self):
        path = filedialog.askopenfilename(
            parent=self, filetypes=[("STEP", "*.step *.stp")]
        )
        if path:
            self.put("step", path)

    def properties(self):
        out = {}
        keys = set()
        for row in self.params.get("1.0", "end").splitlines():
            if not row.strip():
                continue
            key, sep, value = row.partition("=")
            key = key.strip()
            if (
                not key
                or not sep
                or "|" in row
                or key.casefold() in self.reserved | keys
            ):
                raise ValueError("Tham số trùng, dành riêng hoặc sai định dạng: " + key)
            keys.add(key.casefold())
            out[key] = value.strip()
        return out

    def names(self):
        data = dict(
            MPN=self.info["mpn"],
            LCSC=self.code,
            PKG=self.info["package"],
            TYPE=self.val("pre").rstrip("?"),
            VALUE=self.properties().get("Value", ""),
            MFR=self.val("manufacturer"),
        )
        return expand(self.val("srule"), data), expand(self.val("frule"), data)

    def sketch(self):
        surface = self.canvas
        surface.delete("all")
        w = surface.winfo_width() / 2
        kind = self.val("family")
        if kind in BLOCKS:
            surface.create_rectangle(w - 60, 12, w + 60, 74, outline="#9cd6ff")
            surface.create_text(
                w, 42, text=f"{kind} · {len(self.info['pins'])} pin", fill="#9cd6ff"
            )
            for side in (-1, 1):
                for y in (22, 42, 62):
                    surface.create_line(
                        w + side * 60, y, w + side * 80, y, fill="#9cd6ff"
                    )
            return
        if kind == ORIG or len(self.info["pins"]) != 2:
            surface.create_text(
                w, 42, text="Symbol gốc · xem tại Preview", fill="#9cd6ff"
            )
            return

        class Sketch:
            def add_line(_, a, b, x, y, **kw):
                surface.create_line(
                    w + a, 43 - b * 0.39, w + x, 43 - y * 0.39, fill="#90d9ff", width=2
                )

            def add_rectangle(_, a, b, x, y, **kw):
                surface.create_rectangle(
                    w + a,
                    43 - b * 0.39,
                    w + x,
                    43 - y * 0.39,
                    outline="#90d9ff",
                    width=2,
                )

            def add_pin(_, pin):
                pass

        span = int(self.val("span"))
        draw(
            Sketch(),
            dict(family=kind, span=span, positive=self.val("positive")),
            self.info,
        )
        pp = sorted(
            self.info["pins"],
            key=lambda p: (
                p["designator"] != self.val("positive")
                if kind in POLAR
                else p["designator"]
            ),
        )
        for sign, pin in zip([-1, 1], pp):
            x = w + sign * span / 2
            surface.create_line(x, 43, x - sign * 100, 43, fill="#ffffff", width=2)
            surface.create_oval(x - 3, 40, x + 3, 46, fill="#ffd267")
            suffix = ""
            if kind in POLAR:
                suffix = (
                    ("  +" if sign < 0 else "  −")
                    if kind == "C phân cực"
                    else ("  A" if sign < 0 else "  K")
                )
            surface.create_text(x, 24, text=pin["designator"] + suffix, fill="#ffd267")

    def update_names(self, *args):
        self.sketch()
        try:
            sym, fp = self.names()
            self.summary.configure(text=f"SYM   {sym}\nFOOT   {fp}")
        except ValueError as exc:
            self.summary.configure(text=str(exc))

    def reset(self):
        store.remember(self.code, None, None)
        self.owner.importer.profiles.pop(self.code, None)
        self.owner._selection_changed()
        self.owner.status.set("Đã dùng lại EasyEDA cho " + self.code)
        self.destroy()

    def apply(self):
        try:
            o = {k: self.val(k) for k in self.vars}
            o["symbol"], o["foot"] = self.names()
            o.update(
                mpn=self.info["mpn"],
                params=self.properties(),
                span=int(o["span"]),
                checked=self.checked.get(),
                confirm=self.confirm.get(),
                library=o["lib"],
                offsets=[float(x.strip()) for x in o["offsets"].split(",")],
            )
            if len(o["offsets"]) != 4:
                raise ValueError("Cần 4 số X, Y, Z, góc Z")
            if o["fpchoice"] != ORIG and not o["lib"]:
                raise ValueError("Chưa chọn PcbLib")
            if o["library"] or o["step"]:
                o["hash"] = hashlib.sha256(
                    Path(o["library"] or o["step"]).read_bytes()
                ).hexdigest()
            rule = store.get("rules", self.info["family"], {})
            missing = [
                k for k in rule.get("required", []) if k and not o["params"].get(k)
            ]
            if missing:
                raise ValueError("Thiếu tham số: " + ", ".join(missing))
            validate(o, self.payload)
            store.remember(self.code, o, self.payload)
            self.owner.importer.profiles[self.code] = (o, self.payload)
            self.owner.sync_std()
            self.owner.status.set("Đã áp dụng cho " + self.code)
            self.destroy()
        except Exception as exc:
            messagebox.showerror("Chuẩn hóa", str(exc), parent=self)


class StandardUI:
    def setup_std(self):
        self.importer = Importer()
        self.importer.profiles.update(store.load_profiles())
        self.std = ttk.Button(
            self.import_button.master,
            text="Chuẩn hóa…",
            state="disabled",
            command=self.open_std,
        )
        self.std.pack(side="right", padx=4, before=self.toggle)
        self.sync_std()

    def sync_std(self):
        if not hasattr(self, "std"):
            return
        code = self.selected
        custom = bool(code in self.importer.profiles)
        self.std.configure(
            text="✓ Chuẩn hóa…" if custom else "Chuẩn hóa…",
            state="normal" if code else "disabled",
            style="Primary.TButton" if custom else "TButton",
        )
        if custom:
            o = self.importer.profiles[code][0]
            self.download_symbol_button.configure(state="normal")
            if o.get("library"):
                self.download_footprint_button.configure(state="normal")
            if o.get("step") or o.get("library"):
                self.download_3d_button.configure(state="normal")

    def open_std(self):
        code = self.selected
        if not code:
            return
        if code in self.importer.profiles:
            Dialog(self, code, self.importer.profiles[code][1])
            return
        self.std.configure(state="disabled")
        self.status.set("Đang đọc " + code)

        def show(data):
            self.sync_std()
            if code != self.selected:
                return
            if isinstance(data, Exception):
                messagebox.showerror("EasyEDA", str(data))
                return
            self.status.set("Sẵn sàng")
            Dialog(self, code, data)

        self.enqueue(lambda: EasyEdaApi().get_component(code), show)
