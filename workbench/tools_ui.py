"""Desktop actions shared by the library manager, filters and BOM editor."""

from pathlib import Path
from datetime import datetime
from decimal import Decimal
import json, os, getpass, threading, re
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from openpyxl import Workbook, load_workbook
from altium_lcsc_importer.audit import audit
from altium_lcsc_importer.revision import revisions, restore, digest
from altium_lcsc_importer.easyeda_api import EasyEdaApi
from market import money, quotes
import catalog, workspace_store as store, readback
from standardize import TYPES


def role():
    file = (
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData"))
        / "EasyEDA2Altium"
        / "roles.json"
    )
    if not file.exists():
        return "owner"
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(512)
        size = ctypes.c_ulong(len(buf))
        if not ctypes.windll.secur32.GetUserNameExW(2, buf, ctypes.byref(size)):
            return "viewer"
        return json.loads(file.read_text("utf-8-sig")).get(
            buf.value.casefold(), "viewer"
        )
    except Exception:
        return "viewer"


def parse_lines(text):
    rows = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = re.split(r"[,;\t ]+", line.strip())
        code = fields[0].upper()
        if code in ("LCSC", "MPN", "CODE", "LCSC#"):
            continue
        qty = int(fields[1]) if len(fields) > 1 else 1
        if qty < 1:
            raise ValueError("Số lượng phải dương")
        rows[code] = rows.get(code, 0) + qty
    if not rows:
        raise ValueError("Chưa có dữ liệu")
    return rows


def resolve(rows, cancel):
    result = {}
    api = EasyEdaApi()
    for key, n in rows.items():
        if cancel.is_set():
            raise ValueError("Đã dừng")
        if catalog.CODE.fullmatch(key):
            code = key
        else:
            found = {x.lcsc for x in api.search(key) if x.mpn.strip().upper() == key}
            if len(found) != 1:
                raise ValueError(
                    f"{key} có {len(found)} mã phù hợp. Nhập mã LCSC cụ thể."
                )
            code = found.pop()
        result[code] = result.get(code, 0) + n
    return result


def bom(rows, prices):
    total = Decimal(0)
    unpriced = []
    out = []
    for code, n in rows.items():
        stock, tiers = prices.get(code, (None, []))
        unit = money(tiers, n)
        if unit == "—":
            unpriced.append(code)
            amount = None
        else:
            amount = Decimal(unit) * n
            total += amount
        reg = store.get("parts", code, {})
        out.append(
            [
                code,
                reg.get("id", ""),
                reg.get("approval", ""),
                n,
                stock,
                float(unit) if amount is not None else None,
                float(amount) if amount is not None else None,
                "Chưa có giá"
                if amount is None
                else "Thiếu hàng"
                if stock is not None and stock < n
                else "",
            ]
        )
    return out, total, unpriced


def ui_text(parent, title, body):
    w = tk.Toplevel(parent)
    w.title(title)
    w.geometry("860x470")
    t = tk.Text(w, wrap="none", font=("Consolas", 10), padx=10, pady=10)
    y = ttk.Scrollbar(w, command=t.yview)
    y.pack(side="right", fill="y")
    x = ttk.Scrollbar(w, orient="horizontal", command=t.xview)
    x.pack(side="bottom", fill="x")
    t.configure(yscrollcommand=y.set, xscrollcommand=x.set)
    t.pack(fill="both", expand=True)
    t.insert("1.0", str(body))
    t.configure(state="disabled")
    return w


class Tools:
    def paths(self):
        vals = [self.schlib.get(), self.pcblib.get(), self.catalog.get()]
        if not all(v.strip() for v in vals):
            raise ValueError("Chọn đủ bộ thư viện")
        return [Path(v).resolve() for v in vals]

    def database_library(self):
        import db_library
        db_library.dialog(self)

    def configure_tools(self):
        self.filters = {}
        self.cancel = threading.Event()
        self.picks = {}
        self.external = None
        self.access = role()
        self.jobs = 0
        self.toolbar = ttk.Frame(self.tree.master.master)
        self.toolbar.pack(before=self.tree.master, fill="x", pady=(4, 0))

        def btn(title, fn):
            x = ttk.Button(self.toolbar, text=title, command=fn, width=0)
            x.pack(side="left", padx=2)
            return x

        btn("Bộ lọc", self.filter_dialog)
        btn("★", self.star)
        btn("+ So sánh", self.pick)
        btn("So sánh", self.compare)
        btn("DbLib", self.database_library)
        btn("BOM / Lô", self.batch)
        btn("Xem Altium", self.converted)
        btn("EasyEDA", self.load_view)
        btn("Kiểm tra thư viện", self.health)
        btn("Dừng", self.stop)
        btn("Thử lại", lambda: self.fetch(0, refresh=True))
        self.busy = ttk.Progressbar(self.toolbar, mode="indeterminate", length=72)
        self.busy.pack(side="right", padx=5)
        bar = tk.Menu(self)
        self.config(menu=bar)
        groups = {
            "Linh kiện": [
                ("Bộ lọc nâng cao", self.filter_dialog),
                ("Yêu thích", lambda: self.recall("favorites")),
                ("Đã tìm", lambda: self.recall("recent")),
                ("Mã cùng package", self.alternatives),
                ("Thông số và nguồn", self.specs),
                ("Mã nội bộ / duyệt", self.register),
                ("Danh sách đã duyệt", lambda: self.recall("parts")),
                ("Quy tắc chuẩn hóa", self.rules),
                ("Phiên bản mẫu", self.versions),
            ],
            "Thư viện": [
                ("Database Library…", self.database_library),
                ("Kiểm tra toàn bộ", self.health),
                ("Lưu bộ đường dẫn", self.save_paths),
                ("Mở bộ đường dẫn", lambda: self.recall("libraries")),
                ("Lịch sử / khôi phục", self.history),
                ("Xem bản trong Catalog", lambda: self.converted(True)),
                ("Đồng bộ SchLib → Catalog", lambda: self.sync(False)),
                ("Đồng bộ Manufacturer → SchLib", lambda: self.sync(True)),
                ("Nhập và tính BOM", self.batch),
            ],
            "Giao diện": [
                ("Sáng / tối", self.flip_theme),
                ("Đường dẫn", self.toggle_lib),
                ("Cột hiển thị", self.columns),
                ("Khôi phục Preview", self.restart_view),
            ],
            "Trợ giúp": [
                ("Kiểm tra phiên bản GitHub", self.updates),
                ("Xuất log", self.export_log),
                (
                    "Quyền phiên hiện tại",
                    lambda: messagebox.showinfo("Workbench", self.access),
                ),
            ],
        }
        for name, items in groups.items():
            m = tk.Menu(bar, tearoff=False)
            bar.add_cascade(label=name, menu=m)
            for label, fn in items:
                m.add_command(label=label, command=fn)
        for key in self.tree["columns"]:
            self.tree.heading(key, command=lambda k=key: self.sort_by(k))
        self.orders = {}
        prefs = store.get("settings", "ui", {})
        if prefs.get("light"):
            self.flip_theme()
        if prefs.get("fold"):
            self.toggle_lib()
        if prefs.get("columns"):
            self.tree["displaycolumns"] = prefs["columns"]
        for k, n in prefs.get("width", {}).items():
            if k in self.tree["columns"]:
                self.tree.column(k, width=n)
        if prefs.get("geometry") and not prefs.get("zoom"):
            self.state("normal")
            self.geometry(prefs["geometry"])
        self.rows = prefs.get("rows", 3)
        self.bind("<Control-f>", lambda e: self.query_entry.focus_set())
        self.bind("<Control-m>", lambda e: self.converted())

    def save_ui(self):
        store.put(
            "settings",
            "ui",
            dict(
                light=self.theme == "light",
                fold=not self.lib_open,
                columns=list(self.tree["displaycolumns"]),
                width={k: self.tree.column(k, "width") for k in self.tree["columns"]},
                geometry=self.geometry(),
                zoom=self.state() == "zoomed",
                rows=self.rows,
            ),
        )

    def report_callback_exception(self, typ, exc, tb):
        store.log.error("UI", exc_info=(typ, exc, tb))
        messagebox.showerror("Workbench", str(exc))

    def stop(self):
        self.cancel.set()
        self.version += 1
        self.search_button.configure(state="normal")
        self.status.set("Đã yêu cầu dừng")
        self._selection_changed()

    def check_role(self, approval=False):
        if self.access not in (
            ("owner", "approver") if approval else ("owner", "approver", "editor")
        ):
            raise PermissionError("Quyền hiện tại không cho phép thao tác này")

    def _import(self):
        self.check_role()
        if (
            self.selected
            and store.get("parts", self.selected, {}).get("approval") == "Cấm dùng"
        ):
            raise ValueError("Linh kiện đang bị cấm dùng")
        super()._import()

    def require(self):
        if not self.selected:
            raise ValueError("Chọn linh kiện trước")
        return self.selected

    def job(self, fn, callback):
        def done(data):
            if isinstance(data, Exception):
                self.status.set("Thao tác thất bại")
                messagebox.showerror("Workbench", str(data))
                return
            callback(data)

        self.enqueue(fn, done)

    def converted(self, existing=False):
        code = self.require()
        paths = self.paths()
        self.status.set("Đang đọc lại CAD…")

        def show(data):
            if code != self.selected:
                return
            self.enabled = True
            self.load_view()
            self.view.navigate(readback.register(code, data))
            self.status.set(data["source"])

        self.job(lambda: readback.readback(self.importer, code, paths, existing), show)

    def restart_view(self):
        if self.view:
            self.view.close()
            self.view = None
        self.enabled = True
        self.load_view()

    def health(self):
        paths = self.paths()
        self.job(
            lambda: audit(paths),
            lambda rows: ui_text(self, "Library Health Check", "\n".join(rows)),
        )

    def sync(self, reverse):
        self.check_role()
        paths = self.paths()
        if messagebox.askyesno(
            "Đồng bộ",
            (
                "Cập nhật Manufacturer trong SchLib từ Catalog?"
                if reverse
                else "Cập nhật Catalog từ SchLib và PcbLib?"
            )
            + "\n"
            + "\n".join(map(str, paths)),
        ):
            self.job(
                lambda: store.sync_catalog(paths, reverse),
                lambda s: messagebox.showinfo("Đồng bộ", s),
            )

    def choose(self, title, options, fn):
        if not options:
            messagebox.showinfo(title, "Chưa có dữ liệu")
            return
        w = tk.Toplevel(self)
        w.title(title)
        w.geometry("730x390")
        box = tk.Listbox(w, font=("Segoe UI", 10))
        box.pack(fill="both", expand=True, padx=8, pady=8)
        for x in options:
            box.insert("end", x)

        def take(e=None):
            if not box.curselection():
                return
            i = box.curselection()[0]
            w.destroy()
            fn(i)

        box.bind("<Double-1>", take)
        ttk.Button(w, text="Chọn", command=take).pack(pady=5)

    def history(self):
        paths = self.paths()
        items = list(revisions(paths))
        expected = [digest(p) for p in paths]

        def take(i):
            self.check_role()
            folder, state = items[i]
            if state["status"] == "rolled_back":
                return
            prompt = "Phục hồi trạng thái NGAY TRƯỚC " + folder.name + "?\n"
            prompt += "\n".join(
                ("Khôi phục " if h else "Gỡ tệp mới ") + str(p)
                for h, p in zip(state["before"], paths)
            )
            if messagebox.askyesno("Khôi phục", prompt):
                restore(paths, folder, expected)
                self.health()

        self.choose(
            "Lịch sử · chọn giao dịch để khôi phục",
            [f"{p.name}    {s['status']}    {s['label']}" for p, s in items],
            take,
        )

    def save_paths(self):
        name = simpledialog.askstring("Bộ thư viện", "Tên bộ thư viện", parent=self)
        if name:
            store.put("libraries", name, list(map(str, self.paths())))

    def star(self):
        code = self.require()
        old = store.get("favorites", code)
        store.put(
            "favorites",
            code,
            None if old else self.results[int(self.tree.selection()[0])].mpn,
        )
        self.status.set("Đã bỏ ★" if old else "Đã thêm ★")

    def recall(self, kind):
        items = store.entries(kind)
        if kind == "parts":
            items = [x for x in items if x[1].get("approval") == "Đã duyệt"]

        def take(i):
            k, v, _ = items[i]
            if kind == "libraries":
                self.schlib.set(v[0])
                self.pcblib.set(v[1])
                self.catalog.set(v[2])
                return
            self._clear_query_placeholder()
            self.query.set(k)
            self.filters = {}
            self.mode_search.set("Tất cả")
            self._search()

        self.choose("Tra cứu", [f"{k}   {v}   {stamp}" for k, v, stamp in items], take)

    def versions(self):
        code = self.require()
        items = [x for x in store.entries("versions") if x[0].startswith(code + " · ")]

        def take(i):
            from standardize import validate, LIBS

            opt, raw = items[i][1]
            if opt.get("fpchoice") in LIBS:
                opt["lib"] = opt["library"] = str(LIBS[opt["fpchoice"]])
            validate(opt, raw)
            if messagebox.askyesno(
                "Cấu hình", "Dùng lại " + opt["symbol"] + " / " + opt["foot"] + "?"
            ):
                store.remember(code, opt, raw)
                self.importer.profiles[code] = (opt, raw)
                self._selection_changed()

        self.choose(
            "Phiên bản cấu hình",
            [k + " · " + v[0]["symbol"] for k, v, _ in items],
            take,
        )

    def fields(self, title, defs, accept):
        w = tk.Toplevel(self)
        w.title(title)
        w.transient(self)
        w.columnconfigure(1, weight=1)
        vs = {}
        widgets = {}
        for i, (key, label, val, choices) in enumerate(defs):
            ttk.Label(w, text=label).grid(row=i, column=0, sticky="w", padx=9, pady=6)
            var = vs[key] = tk.StringVar(value=val)
            entry = (
                ttk.Combobox(
                    w, values=choices, textvariable=var, width=43, state="readonly"
                )
                if choices is not None
                else ttk.Entry(w, textvariable=var, width=45)
            )
            entry.grid(row=i, column=1, sticky="ew", padx=9, pady=5)
            widgets[key] = entry

        def apply():
            accept({k: v.get().strip() for k, v in vs.items()})
            w.destroy()

        ttk.Button(w, text="Áp dụng", command=apply, style="Primary.TButton").grid(
            row=len(defs), column=1, sticky="e", padx=9, pady=8
        )
        return w, vs, widgets

    def filter_dialog(self):
        cats = json.loads(Path(__file__).with_name("categories.json").read_text("utf8"))

        def apply(filters):
            if int(filters["minstock"] or 0) < 0:
                raise ValueError("Tồn kho âm")
            self.filters = filters
            self.mode_search.set("Tất cả")
            self.fetch(0)

        w, v, e = self.fields(
            "Lọc linh kiện",
            [
                (k, l, self.filters.get(k, ""), choices)
                for k, l, choices in [
                    ("family", "Nhóm", [""] + sorted(cats)),
                    (
                        "subgroup",
                        "Phân nhóm",
                        [""] + cats.get(self.filters.get("family"), []),
                    ),
                    ("package", "Package", None),
                    ("maker", "Hãng", None),
                    ("terms", "Thông số chứa (AND)", None),
                    ("minstock", "Tồn tối thiểu", None),
                    ("sort", "Sắp xếp", ["", "Tồn giảm", "Giá tăng"]),
                ]
            ],
            apply,
        )

        def update(*_):
            v["subgroup"].set("")
            e["subgroup"]["values"] = [""] + cats.get(v["family"].get(), [])

        v["family"].trace_add("write", update)
        ttk.Button(
            w, text="Xóa bộ lọc", command=lambda: [x.set("") for x in v.values()]
        ).grid(row=7, column=0)

    def register(self):
        self.check_role(True)
        code = self.require()
        entry = store.get("parts", code, {})

        def save(v):
            if v["id"] and any(
                k != code and d["id"].casefold() == v["id"].casefold()
                for k, d, _ in store.entries("parts")
            ):
                raise ValueError("Trùng mã nội bộ")
            if v["approval"] == "Đã duyệt" and not v["id"]:
                raise ValueError("Nhập mã nội bộ trước khi duyệt")
            v["by"] = getpass.getuser()
            store.put("parts", code, v)
            store.put("approval_history", code + " " + datetime.now().isoformat(), v)

        self.fields(
            code,
            [
                ("id", "Mã nội bộ", entry.get("id", ""), None),
                (
                    "approval",
                    "Trạng thái",
                    entry.get("approval", "Chờ duyệt"),
                    ["Chờ duyệt", "Đã duyệt", "Hạn chế", "Cấm dùng"],
                ),
                ("note", "Căn cứ / phiên bản", entry.get("note", ""), None),
            ],
            save,
        )

    def rules(self):
        def edit(i):
            kind = TYPES[i]
            r = store.get("rules", kind, {})

            def save(v):
                v["required"] = [
                    x.strip() for x in v["required"].split(",") if x.strip()
                ]
                store.put("rules", kind, v)

            self.fields(
                "Quy tắc gợi ý · " + kind,
                [
                    ("symbol", "Tên symbol", r.get("symbol", "{TYPE}_{MPN}"), None),
                    ("foot", "Tên footprint", r.get("foot", "{PKG}_{LCSC}"), None),
                    ("span", "Khoảng chân", r.get("span", 400), [300, 400]),
                    (
                        "required",
                        "Bắt buộc, cách bằng dấu phẩy",
                        ",".join(r.get("required", [])),
                        None,
                    ),
                ],
                save,
            )

        self.choose("Chọn mẫu để đặt quy tắc", TYPES, edit)

    def columns(self):
        keys = self.tree["columns"]
        shown = self.tree["displaycolumns"]

        def apply(v):
            selected = [k for k in keys if v[k] == "Hiện"]
            if not selected:
                raise ValueError("Cần ít nhất một cột")
            self.tree["displaycolumns"] = selected

        self.fields(
            "Cột kết quả",
            [
                (
                    k,
                    self.tree.heading(k, "text"),
                    "Hiện" if "#all" in shown or k in shown else "Ẩn",
                    ["Hiện", "Ẩn"],
                )
                for k in keys
            ],
            apply,
        )

    def sort_by(self, key):
        rev = self.orders.get(key, False)
        self.orders[key] = not rev

        def value(i):
            s = self.tree.set(i, key).replace(",", "")
            if key in ("stock", "unit"):
                return float(s) if s and s != "—" else -1
            return s.casefold()

        for j, i in enumerate(sorted(self.tree.get_children(), key=value, reverse=rev)):
            self.tree.move(i, "", j)

    def pick(self):
        code = self.require()
        if code in self.picks:
            self.picks.pop(code)
        else:
            if len(self.picks) >= 5:
                raise ValueError("Tối đa 5 mã. Chọn lại mã để bỏ.")
            self.picks[code] = (
                self.results[int(self.tree.selection()[0])],
                self.hints.get(code, {}),
                self.offers.get(code, (None, [])),
            )
        self.status.set("So sánh · " + str(len(self.picks)))

    def compare(self):
        if not self.picks:
            raise ValueError("Chọn các dòng và bấm + So sánh")
        lines = []
        for code, (row, hint, (stock, tiers)) in self.picks.items():
            lines.append(
                [
                    code,
                    row.mpn,
                    row.manufacturer,
                    row.package,
                    str(stock),
                    money(tiers, 1000),
                    *(
                        str(hint.get("specs", {}).get(k, "—"))
                        for k in sorted(
                            {
                                key
                                for _, h, _ in self.picks.values()
                                for key in h.get("specs", {})
                            }
                        )
                    ),
                ]
            )
        keys = sorted(
            {key for _, h, _ in self.picks.values() for key in h.get("specs", {})}
        )
        table = list(zip(*lines))
        ui_text(
            self,
            "So sánh · JLCPCB",
            "\n".join(
                f"{key:24}" + "".join(f"{v:26}" for v in values)
                for key, values in zip(
                    ["LCSC", "MPN", "Hãng", "Package", "Tồn", "USD/chiếc @1K"] + keys,
                    table,
                )
            ),
        )

    def alternatives(self):
        code = self.require()
        row = self.results[int(self.tree.selection()[0])]
        hint = self.hints.get(code, {})
        if not row.package:
            raise ValueError("Thiếu package")
        self.filters = dict(
            package=row.package,
            family=hint.get("family", ""),
            subgroup=hint.get("subcategory", ""),
            sort="Giá tăng",
        )
        self._clear_query_placeholder()
        self.query.set(row.package)
        self.mode_search.set("Tên / mô tả")
        self._search()
        messagebox.showinfo(
            "Ứng viên cùng package",
            "Đối chiếu thông số, pinout và datasheet trước khi thay thế.",
        )

    def specs(self):
        code = self.require()
        hint = self.hints.get(code, {})

        def load():
            product = (
                json.loads(
                    catalog.download(catalog.PRODUCT_API + code, limit=2000000)
                ).get("result")
                or {}
            )
            if product.get("productCode") != code:
                product = {}
            fields = [
                code + " · LCSC · " + datetime.now().isoformat(timespec="seconds")
            ]
            for label, keys in [
                ("MOQ", ["minBuyNumber", "minOrderQuantity"]),
                ("SPQ", ["minPacketNumber", "packageNumber"]),
                ("Lifecycle", ["lifecycle", "lifeCycle", "productLifecycle"]),
            ]:
                fields.append(
                    label
                    + " · "
                    + str(
                        next(
                            (product[k] for k in keys if product.get(k)),
                            "Chưa xác nhận",
                        )
                    )
                )
            fields.extend(k + " · " + str(v) for k, v in hint.get("specs", {}).items())
            for v in product.get("paramVOList") or []:
                fields.append(
                    str(v.get("paramNameEn")) + " · " + str(v.get("paramValueEn"))
                )
            return "\n".join(fields)

        self.job(load, lambda data: ui_text(self, "Thông số", data))

    def updates(self):
        def check():
            d = json.loads(
                catalog.download(
                    "https://api.github.com/repos/minhnd-7a20142/easyeda2kicad_UI/releases/latest"
                )
            )
            return d["tag_name"]

        self.job(
            check,
            lambda tag: messagebox.showinfo(
                "Phiên bản",
                "Bản đang chạy · Workbench 2.0 thử nghiệm\nGitHub Release · " + tag,
            ),
        )

    def export_log(self):
        dest = filedialog.asksaveasfilename(defaultextension=".log")
        if dest:
            Path(dest).write_bytes((store.HOME / "workbench.log").read_bytes())

    def batch(self):
        w = tk.Toplevel(self)
        w.title("BOM · Mã LCSC hoặc MPN và số lượng mỗi dòng")
        w.geometry("820x510")
        bar = ttk.Frame(w)
        bar.pack(fill="x")
        t = tk.Text(w, height=9)
        t.pack(fill="x")
        out = tk.Text(w, wrap="none")
        out.pack(fill="both", expand=True)
        state = {}

        def show(txt):
            out.delete("1.0", "end")
            out.insert("end", txt)

        def load():
            src = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx")])
            if not src:
                return
            book = load_workbook(src, read_only=True, data_only=True)
            try:
                rows = list(book.active.iter_rows(max_col=2, values_only=True))
                if rows and str(rows[0][0]).lower() in (
                    "lcsc part #",
                    "part number",
                    "mpn",
                    "lcsc",
                ):
                    rows = rows[1:]
                t.delete("1.0", "end")
                t.insert(
                    "end", "\n".join(str(c) + " " + str(n or 1) for c, n in rows if c)
                )
            finally:
                book.close()

        def execute(write=False):
            rows = parse_lines(t.get("1.0", "end"))
            paths = self.paths()
            mode = self.mode.get()
            if write:
                self.check_role()
                if not state or state["input"] != rows:
                    raise ValueError("Tính và kiểm tra BOM trước")
                if not messagebox.askyesno(
                    "Nhập theo lô",
                    f"Import {len(state['codes'])} mã · {mode} · từng mã có bản phục hồi\n"
                    + "\n".join(map(str, paths)),
                ):
                    return
            self.cancel = threading.Event()
            stop = self.cancel
            targets = dict(state.get("codes", {}))

            def work():
                if not write:
                    codes = resolve(rows, stop)
                    prices = quotes(list(codes))
                    items, total, missing = bom(codes, prices)
                    return (
                        codes,
                        items,
                        f"JLCPCB · USD · Cộng phần có giá {total} · Thiếu giá {len(missing)}",
                    )
                lines = []
                for code in targets:
                    if stop.is_set():
                        lines.append("Đã dừng")
                        break
                    try:
                        if store.get("parts", code, {}).get("approval") == "Cấm dùng":
                            raise ValueError("Cấm dùng")
                        result = self.importer.import_part(
                            code, *paths, duplicate_mode=mode
                        )
                        lines.append(code + " · " + result.status)
                    except Exception as ex:
                        lines.append(code + " · " + str(ex))
                        break
                return "\n".join(lines)

            def done(data):
                if not w.winfo_exists():
                    return
                if write:
                    show(data)
                    return
                codes, items, title = data
                state.update(input=rows, codes=codes, items=items, title=title)
                show(
                    title
                    + "\n"
                    + "\n".join(
                        "  |  ".join(str(v) if v is not None else "—" for v in row)
                        for row in items
                    )
                )

            self.job(work, done)

        def export():
            if not state or state["input"] != parse_lines(t.get("1.0", "end")):
                raise ValueError("Tính lại BOM")
            dest = filedialog.asksaveasfilename(defaultextension=".xlsx")
            if not dest:
                return
            book = Workbook()
            sheet = book.active
            sheet.append(
                [
                    "LCSC",
                    "Mã nội bộ",
                    "Duyệt",
                    "SL",
                    "Tồn",
                    "USD/chiếc",
                    "USD",
                    "Ghi chú",
                ]
            )
            for row in state["items"]:
                sheet.append(row)
            sheet.append([state["title"]])
            sheet.freeze_panes = "A2"
            book.save(dest)

        for title, fn in [
            ("Đọc Excel A:B", load),
            ("Tính BOM", execute),
            ("Xuất Excel", export),
            ("Import lô", lambda: execute(True)),
            ("Dừng", self.stop),
        ]:
            ttk.Button(bar, text=title, command=fn).pack(side="left")
