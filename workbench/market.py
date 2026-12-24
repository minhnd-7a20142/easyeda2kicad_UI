import json, re, threading, queue, os, io, tempfile, webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import catalog, jlcpcb_live as jlc
import workspace_store as store
from datetime import datetime
from dataclasses import asdict
from altium_lcsc_importer.easyeda_api import SearchResult, EasyEdaApi

QUANTITIES = (1, 100, 1000, 10000)


def money(tiers, n):
    options = [
        (start, price)
        for start, end, price in tiers
        if start <= n and (end is None or n <= end) and price > 0
    ]
    return f"{max(options)[1]:.7f}".rstrip("0").rstrip(".") if options else "—"


def quotes(codes):
    result = {}
    for off in range(0, len(codes), 60):
        data = json.loads(
            catalog.download(
                catalog.STOCK_API,
                payload={"numbers": codes[off : off + 60], "path": "1"},
                limit=3000000,
            )
        )
        for row in data.get("result") or []:
            code = row.get("component_code")
            if code not in codes:
                continue
            stock = 0 if int(row.get("onSale", 1)) == 0 else row.get("stock_num")
            tiers = [
                (
                    int(t["startNumber"]),
                    int(t["endNumber"]) if t.get("endNumber") else None,
                    float(t["price"]),
                )
                for t in row.get("priceList") or []
                if t.get("price") and t.get("startNumber")
            ]
            result[code] = (int(stock) if stock is not None else None, tiers)
    return result


def product(code, hint):
    if not catalog.CODE.fullmatch(code):
        raise ValueError(code)
    try:
        p = (
            json.loads(catalog.download(catalog.PRODUCT_API + code, limit=2000000)).get(
                "result"
            )
            or {}
        )
        if p.get("productCode") != code:
            p = {}
    except Exception:
        p = {}
    tiers = [
        (int(t["ladder"]), None, float(t["usdPrice"]))
        for t in p.get("productPriceList") or []
        if t.get("usdPrice") and t.get("ladder")
    ]
    pdf = next(
        (
            catalog.datasheet_url(v)
            for v in (p.get("pdfUrl"), p.get("pdfLinkUrl"), hint.get("datasheet"))
            if catalog.datasheet_url(v).startswith("https://")
        ),
        "",
    )
    photo = None
    urls = p.get("productImages") or []
    if not urls and hint.get("image"):
        urls = ["https://assets.lcsc.com/images/lcsc/900x900/" + hint["image"]]
    for url in urls[:2]:
        if urlparse(url).netloc not in catalog.PHOTO_HOSTS or not url.startswith(
            "https://"
        ):
            continue
        try:
            pic = Image.open(io.BytesIO(catalog.download(url)))
            if pic.width * pic.height > 24000000:
                continue
            pic.thumbnail((820, 820))
            photo = pic.convert("RGB")
            break
        except Exception:
            continue
    return (
        p.get("stockNumber"),
        tiers,
        pdf,
        photo,
        p.get("productDescEn") or p.get("productIntroEn") or "",
    )


def combine(query, source, hints):
    rows = list(source)
    known = {r.lcsc for r in rows}
    for code, p in hints.items():
        if code not in known:
            rows.append(
                SearchResult(
                    code,
                    p["mpn"],
                    p["maker"],
                    p["package"],
                    p["description"],
                    p["stock"],
                )
            )
    package = re.search(
        r"(?<!\S)(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?!\S)", query
    )
    if package and len(query.split()) > 1:
        pattern = re.compile(r"(?<![0-9])" + package.group(1) + r"(?![0-9])")
        rows = [
            r
            for r in rows
            if pattern.search(
                r.package or hints.get(r.lcsc, {}).get("package") or r.description or ""
            )
        ]
    return rows


def search_parts(
    query,
    kind,
    only,
    page,
    filters=None,
    *,
    progress=None,
    refresh=False,
    cancelled=lambda: False,
):
    filters = filters or {}
    category = filters.get("family", "")
    sub = filters.get("subgroup", "")
    selection = {k: [filters[k]] for k in ("maker", "package") if filters.get(k)}
    terms = filters.get("terms", "").casefold().split()
    key = store.cache_key([query, kind, only, page, filters])
    if not refresh:
        cached = store.get("query", key, ttl=120)
        if cached:
            prior, price, hints, total, stamp = cached
            return (
                [SearchResult(**r) for r in prior],
                price,
                hints,
                total,
                ["Cache " + stamp],
            )
    exact = bool(catalog.CODE.fullmatch(query))
    rows = []
    hints = {}
    notes = []
    total = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        easy = (
            pool.submit(EasyEdaApi().search, query)
            if page == 0
            and (exact or not (category or sub or selection))
            and (kind != "Tên / mô tả" or exact)
            else None
        )
        live = (
            pool.submit(
                jlc.search,
                query=query,
                in_stock_only=only,
                page=page,
                family=category,
                subgroup=sub,
                selected=selection,
                sort=("unit_price", False)
                if filters.get("sort") == "Giá tăng"
                else ("stock", True),
            )
            if not exact and kind != "LCSC / MPN"
            else None
        )
        for future in as_completed([f for f in (easy, live) if f]):
            if cancelled():
                return
            try:
                if future is easy:
                    rows = future.result()
                else:
                    _, total, items = future.result()
                    hints = {item["code"]: item for item in items}
            except Exception:
                notes.append(
                    "EasyEDA không phản hồi"
                    if future is easy
                    else "Thiếu dữ liệu JLCPCB"
                )
            if progress and not (
                only
                or terms
                or filters.get("minstock")
                or filters.get("sort") in ("Giá tăng", "Tồn giảm")
            ):
                found = combine(query, rows, hints)
                if found:
                    progress(
                        (
                            found,
                            {k: (v.get("stock"), []) for k, v in hints.items()},
                            hints,
                            total,
                            ["Đang cập nhật…"],
                        )
                    )
    rows = combine(query, rows, hints)
    if cancelled():
        return
    try:
        price = quotes([r.lcsc for r in rows])
    except Exception:
        price = {}
        notes.append("Chưa lấy được giá")
    for code, p in hints.items():
        price.setdefault(code, (p.get("stock"), []))
    if only:
        rows = [r for r in rows if (price.get(r.lcsc, (None,))[0] or 0) > 0]
    if not rows and notes:
        saved = store.get("query", key)
        if saved:
            prior, price, hints, total, stamp = saved
            return (
                [SearchResult(**r) for r in prior],
                price,
                hints,
                total,
                ["Cache " + stamp],
            )
    if terms:
        rows = [
            r
            for r in rows
            if all(
                t in (str(r) + " " + str(hints.get(r.lcsc, {}))).casefold()
                for t in terms
            )
        ]
    minimum = int(filters.get("minstock") or 0)
    if minimum:
        rows = [r for r in rows if (price.get(r.lcsc, (None,))[0] or 0) >= minimum]
    if filters.get("sort") == "Giá tăng":
        rows.sort(
            key=lambda r: float(
                money(price.get(r.lcsc, (0, []))[1], 1000).replace("—", "inf")
            )
        )
    if filters.get("sort") == "Tồn giảm":
        rows.sort(key=lambda r: price.get(r.lcsc, (0,))[0] or 0, reverse=True)
    stamp = datetime.now().strftime("%d/%m %H:%M")
    if rows and not notes and not cancelled():
        store.put("query", key, [[asdict(r) for r in rows], price, hints, total, stamp])
    return rows, price, hints, total, notes + [stamp]


class Market:
    def setup_market(self, mast, form):
        self.tasks = queue.SimpleQueue()
        self.version = 0
        self.selected = None
        self.offers = {}
        self.hints = {}
        self.cache = {}
        self.sheet = ""
        self.photo = None
        self.mode_search = tk.StringVar(value="Tất cả")
        self.only = tk.BooleanVar(value=False)
        self.page = 0
        self.search_kind = ttk.Combobox(
            mast,
            textvariable=self.mode_search,
            values=("Tất cả", "LCSC / MPN", "Tên / mô tả"),
            width=14,
            state="readonly",
        )
        self.search_kind.pack(side="left", padx=(20, 8))
        self.check = ttk.Checkbutton(
            mast, text="Chỉ còn hàng JLCPCB", variable=self.only, command=self.repeat
        )
        self.check.pack(side="left")
        self.back = ttk.Button(
            mast,
            text="‹",
            width=2,
            command=lambda: self.fetch(self.page - 1),
            state="disabled",
        )
        self.back.pack(side="left", padx=(8, 0))
        self.page_label = ttk.Label(mast, text="1")
        self.page_label.pack(side="left", padx=5)
        self.forward = ttk.Button(
            mast,
            text="›",
            width=2,
            command=lambda: self.fetch(self.page + 1),
            state="disabled",
        )
        self.forward.pack(side="left")
        self.search_kind.bind("<<ComboboxSelected>>", lambda e: self.repeat())
        self.tree.configure(
            columns=("fp", "3d", "name", "description", "stock", "unit")
        )
        for col, title in zip(
            ("fp", "3d", "name", "description"), ("FP", "3D", "Name", "Description")
        ):
            self.tree.heading(
                col, text=title, anchor="center" if col in ("fp", "3d") else "w"
            )
        for key, label, w in [("stock", "Tồn JLCPCB", 99), ("unit", "USD · 1K", 88)]:
            self.tree.heading(key, text=label)
            self.tree.column(key, width=w, minwidth=68, stretch=False, anchor="e")
        for key, w in [("fp", 35), ("3d", 35), ("name", 188)]:
            self.tree.column(
                key, width=w, minwidth=32 if key != "name" else 95, stretch=False
            )
        self.tree.column("name", anchor="w")
        for col in ("fp", "3d"):
            self.tree.column(col, anchor="center")
        self.tree.column("description", minwidth=45, width=90)
        self.tree.master.rowconfigure(0, minsize=198)
        d = self.details
        d.configure(width=370, padding=(7, 5))
        d.columnconfigure(0, weight=0)
        d.columnconfigure(1, weight=1)
        self.pic = ttk.Label(
            d,
            text="Ảnh LCSC",
            style="Meta.TLabel",
            anchor="center",
            width=12,
            cursor="hand2",
        )
        self.pic.grid(row=0, column=0, rowspan=3, sticky="nsew", padx=(0, 8))
        self.pic.bind("<Button-1>", self.enlarge)
        self.info = []
        for i, sty in enumerate(["Key", "Part", "Meta"]):
            l = ttk.Label(d, style=sty + ".TLabel", width=1, wraplength=248)
            l.grid(row=i, column=1, sticky="ew")
            self.info.append(l)
        controls = ttk.Frame(d, style="Info.TFrame")
        controls.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 3))
        self.open_pdf = ttk.Button(
            controls, text="Mở datasheet", command=lambda: webbrowser.open(self.sheet)
        )
        self.save_pdf = ttk.Button(
            controls, text="Tải PDF", command=self.download_pdf, width=8
        )
        self.lcsc_link = ttk.Button(
            controls,
            text="LCSC ↗",
            width=7,
            command=lambda: webbrowser.open(
                "https://www.lcsc.com/product-detail/" + self.selected + ".html"
            ),
        )
        for b in (self.open_pdf, self.save_pdf, self.lcsc_link):
            b.pack(side="left", padx=(0, 4))
        self.table = []
        table = ttk.Frame(d, style="Info.TFrame")
        table.grid(row=4, column=0, columnspan=2, sticky="ew")
        for i in range(3):
            line = []
            for col, title in enumerate(["USD/chiếc", "Tồn", "1", "100", "1K", "10K"]):
                table.columnconfigure(col, weight=1)
                l = ttk.Label(
                    table,
                    text=title if not i else "—",
                    style="Rate.TLabel",
                    anchor="e" if col else "w",
                )
                l.grid(row=i, column=col, sticky="ew", padx=1)
                line.append(l)
            self.table.append(line)
        self.after(30, self.drain_market)

    def enqueue(self, fn, done):
        self.jobs = getattr(self, "jobs", 0) + 1
        if hasattr(self, "busy") and self.jobs == 1:
            self.busy.start(12)

        def run():
            try:
                r = fn()
            except Exception as err:
                store.log.exception("Task failed")
                r = err
            self.tasks.put((done, r, True))

        threading.Thread(target=run, daemon=True).start()

    def drain_market(self):
        self.after(30, self.drain_market)
        while not self.tasks.empty():
            done, result, complete = self.tasks.get()
            if not complete:
                done(result)
                continue
            self.jobs -= 1
            if self.jobs == 0 and hasattr(self, "busy"):
                self.busy.stop()
            done(result)

    def repeat(self):
        if self._query_value():
            self._search()

    def _search(self):
        self.fetch(0)

    def fetch(self, page, refresh=False):
        q = self._query_value()
        if not q and not getattr(self, "filters", {}).get("family"):
            self.status.set("Nhập mã LCSC, MPN hoặc mô tả")
            self.query_entry.focus_set()
            return
        kind = self.mode_search.get()
        only = self.only.get()
        self.version += 1
        version = self.version
        self.status.set("Đang tìm trên EasyEDA và JLCPCB…")
        for b in (self.back, self.forward):
            b.configure(state="disabled")
        self._disable_part_actions()

        displayed = []

        def done(data):
            if version != self.version:
                return
            self.search_button.configure(state="normal")
            if isinstance(data, Exception):
                self.status.set(str(data))
                self._selection_changed()
                return
            rows, self.offers, self.hints, total, notes = data
            self.page = page
            self.page_label.configure(text=str(page + 1))
            self.back.configure(state="normal" if page else "disabled")
            self.forward.configure(
                state="normal" if total > (page + 1) * catalog.PAGE_SIZE else "disabled"
            )
            if displayed and rows:
                # Keep tree IDs stable while details, prices and CAD arrive.
                pending = {r.lcsc: r for r in rows}
                if all(code in pending for code in displayed):
                    rows = [pending.pop(code) for code in displayed] + list(
                        pending.values()
                    )
                    for i, row in enumerate(rows):
                        if i >= len(displayed):
                            self.tree.insert(
                                "",
                                "end",
                                iid=str(i),
                                values=(
                                    "✓" if row.has_footprint else "",
                                    "✓" if row.has_3d else "",
                                    row.mpn or row.lcsc,
                                    row.description,
                                ),
                            )
                        elif row.lcsc in self.cache and self.cache[row.lcsc][-1]:
                            rows[i] = self.cache[row.lcsc][-1]
                        elif row.has_footprint or row.has_3d:
                            self.tree.set(
                                str(i), "fp", "✓" if row.has_footprint else ""
                            )
                            self.tree.set(str(i), "3d", "✓" if row.has_3d else "")
                    self.results = rows
                    self.tree.master.configure(text=f"Kết quả   ·   {len(rows)}")
                    self.rate(2, "JLCPCB", *self.offers.get(self.selected, (None, [])))
                    super(Market, self)._selection_changed()
                else:
                    displayed.clear()
            if not displayed:
                self.selected = None
                self.cache = {}
                self._show_results(rows)
            displayed[:] = [r.lcsc for r in rows]
            if not rows:
                self._disable_part_actions()
                self._selection_changed()
            for i, row in enumerate(rows):
                stock, tiers = self.offers.get(row.lcsc, (None, []))
                if row.lcsc in self.hints:
                    if not row.has_footprint:
                        self.tree.set(str(i), "fp", "…")
                    if not row.has_3d:
                        self.tree.set(str(i), "3d", "…")
                self.tree.set(
                    str(i), "stock", f"{stock:,}" if stock is not None else "—"
                )
                self.tree.set(str(i), "unit", money(tiers, 1000))
                if not row.description:
                    self.tree.set(
                        str(i),
                        "description",
                        self.hints.get(row.lcsc, {}).get("description")
                        or " · ".join(filter(None, [row.manufacturer, row.package])),
                    )
            self.status.set(
                f"{len(rows)} kết quả" + (" · " + " · ".join(notes) if notes else "")
            )

        filters = dict(getattr(self, "filters", {}))
        store.put("recent", q, kind)
        self.enqueue(
            lambda: search_parts(
                q,
                kind,
                only,
                page,
                filters,
                progress=lambda data: self.tasks.put((done, data, False)),
                refresh=refresh,
                cancelled=lambda: version != self.version,
            ),
            done,
        )

    def rate(self, i, name, stock, tiers):
        values = [name, f"{int(stock):,}" if stock is not None else "—"] + [
            money(tiers, n) for n in QUANTITIES
        ]
        for l, v in zip(self.table[i], values):
            l.configure(text=v)

    def refresh_details(self):
        ids = self.tree.selection()
        self.tree.master.configure(text="Kết quả   ·   " + str(len(self.results)))
        idx = int(ids[0]) if ids else -1
        item = self.results[idx] if 0 <= idx < len(self.results) else None
        code = item.lcsc if item else ""
        if self.selected == code:
            return
        self.selected = code
        self.photo = None
        self.sheet = ""
        self.pic.configure(image="", text="Đang tải…" if code else "Ảnh LCSC")
        self.open_pdf.configure(state="disabled")
        self.save_pdf.configure(state="disabled")
        self.lcsc_link.configure(state="normal" if code else "disabled")
        self.rate(1, "LCSC", None, [])
        self.rate(2, "JLCPCB", *self.offers.get(code, (None, [])))
        vals = (
            (
                code,
                item.mpn or code,
                " · ".join(filter(None, [item.manufacturer, item.package]))[:65],
            )
            if item
            else ("LINH KIỆN", "Chưa chọn linh kiện", "Nhập mã hoặc mô tả để tìm kiếm")
        )
        for l, v in zip(self.info, vals):
            l.configure(text=v)
        if not code:
            return
        version = self.version
        hint = self.hints.get(code, {})

        def done(result):
            if version != self.version or code != self.selected:
                return
            if isinstance(result, Exception):
                self.pic.configure(text="Thiếu ảnh")
                return
            self.cache[code] = result
            stock, tiers, self.sheet, self.photo, desc, full = result
            self.rate(1, "LCSC", stock, tiers)
            if self.sheet:
                self.open_pdf.configure(state="normal")
                self.save_pdf.configure(state="normal")
            if self.photo:
                small = self.photo.copy()
                small.thumbnail((80, 72))
                self.thumb = ImageTk.PhotoImage(small)
                self.pic.configure(image=self.thumb, text="")
            else:
                self.pic.configure(text="Thiếu ảnh")
            if full and idx < len(self.results) and self.results[idx].lcsc == code:
                self.results[idx] = full
                self.tree.set(str(idx), "fp", "✓" if full.has_footprint else "")
                self.tree.set(str(idx), "3d", "✓" if full.has_3d else "")
                super(Market, self)._selection_changed()
            if full is None and code in self.hints:
                for col in ("fp", "3d"):
                    if self.tree.set(str(idx), col) == "…":
                        self.tree.set(str(idx), col, "?")
            if desc and not item.description:
                self.tree.set(str(idx), "description", desc)

        def load():
            full = None
            if not item.has_footprint or not item.has_3d:
                try:
                    full = EasyEdaApi().search(code)[0]
                except Exception:
                    pass
            return (*product(code, hint), full)

        if code in self.cache:
            done(self.cache[code])
        else:
            self.enqueue(load, done)

    def enlarge(self, event):
        if not self.photo:
            return
        top = tk.Toplevel(self)
        top.title(self.selected + " · LCSC")
        pic = self.photo.copy()
        pic.thumbnail((760, 680))
        top.img = ImageTk.PhotoImage(pic)
        ttk.Label(top, image=top.img).pack()
        top.bind("<Escape>", lambda e: top.destroy())

    def download_pdf(self):
        if not self.sheet:
            return
        code, url = self.selected, self.sheet
        path = filedialog.asksaveasfilename(
            initialfile=code + ".pdf",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
        )
        if not path:
            return

        def save():
            data = catalog.download(url, limit=45000000)
            if not data.startswith(b"%PDF-"):
                raise ValueError("Máy chủ không trả về PDF")
            with tempfile.TemporaryDirectory(dir=Path(path).parent) as folder:
                tmp = Path(folder) / "sheet.pdf"
                tmp.write_bytes(data)
                os.replace(tmp, path)
            return path

        self.enqueue(
            save,
            lambda v: (
                messagebox.showerror("Datasheet", str(v))
                if isinstance(v, Exception)
                else messagebox.showinfo("Đã lưu", str(v))
            ),
        )
