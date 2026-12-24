import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as original
import tkinter as tk
from tkinter import ttk
from market import Market
from standard_ui import StandardUI


from tools_ui import Tools


class ExtendedUI(Tools, StandardUI, Market, original.ImporterUi):
    def __init__(self):
        self.view = None
        self.pending = None
        self.enabled = True
        super().__init__()
        self.protocol("WM_DELETE_WINDOW", self.close_view)
        self.panel = tk.Frame(self.tree.master, bg="#24272b", height=1, width=1)
        self.old_height = self.tree["height"]
        self.toggle = ttk.Button(
            self.import_button.master, text="Preview 2D / 3D", command=self.toggle_view
        )
        self.toggle.pack(side="right", padx=5)
        self.tree.bind("<Double-1>", self.double, add="+")
        self.layout_workbench()
        self.setup_std()
        self.configure_tools()
        if demo:
            self.state("zoomed")
            self._clear_query_placeholder()
            self.query.set(demo)
            self.after(200, self._search)

    def layout_workbench(self):
        self.title("LCSC / EasyEDA → Altium Library   ·   Workbench 2.0.1 Beta")
        self.geometry("1220x820")
        self.state("zoomed")
        self.minsize(960, 620)
        self.theme = "dark"
        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        form = self.query_entry.master
        area = self.tree.master
        root = area.master
        root.configure(padding=(12, 8))
        labels = [x for x in root.winfo_children() if isinstance(x, ttk.Label)]
        for x in labels:
            x.pack_forget()
        mast = ttk.Frame(root)
        mast.pack(before=form, fill="x", pady=(0, 6))
        ttk.Label(mast, text="LCSC  /  EasyEDA", style="Brand.TLabel").pack(side="left")
        ttk.Label(mast, text="    Altium Library", style="Sub.TLabel").pack(side="left")
        self.theme_btn = ttk.Button(mast, command=self.flip_theme)
        self.theme_btn.pack(side="right")
        self.lib_btn = ttk.Button(mast, command=self.toggle_lib)
        self.lib_btn.pack(side="right", padx=6)
        self.library_rows = []
        for x in form.winfo_children():
            k = x.grid_info()
            if k.get("row") in (1, 2, 3):
                self.library_rows.append(x)
            if k.get("row") == 4 and x != self.search_button:
                x.grid(row=0, column=3, padx=(10, 0), sticky="e", pady=0)
        for field in form.winfo_children():
            if isinstance(field, ttk.Label) and field.grid_info().get("row") == 0:
                field.configure(text="LCSC / MPN / Mô tả")
        self.search_button.grid(row=0, column=2, padx=(8, 0), sticky="ew", pady=0)
        self.search_button.configure(style="Primary.TButton")
        self.query_entry.configure(font=("Segoe UI", 11))
        form.configure(text="Tìm kiếm và thư viện", padding=(8, 2), borderwidth=0)
        self.lib_open = True
        self.set_lib_caption()
        area.configure(text="Kết quả", padding=(5, 3), borderwidth=0)
        area.pack_configure(pady=(5, 0))
        self.tree.column("name", width=205, minwidth=110)
        self.tree.column("description", minwidth=90, width=220, stretch=True)
        self.tree.configure(height=7)
        self.old_height = 10
        self.details = ttk.Frame(area, style="Info.TFrame", padding=(13, 7), width=274)
        self.details.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        self.details.grid_propagate(False)
        self.details.columnconfigure(0, weight=1)
        self.setup_market(mast, form)
        self.refresh_details()
        self.divider = tk.Frame(area, height=10, cursor="sb_v_double_arrow")
        self.grip = tk.Frame(self.divider, height=3, width=60)
        self.grip.place(relx=0.5, rely=0.5, anchor="center")
        for widget in (self.divider, self.grip):
            widget.bind("<B1-Motion>", self.resize_list)
            widget.bind(
                "<Double-Button-1>",
                lambda e: self.tree.configure(height=getattr(self, "rows", 3)),
            )
        bottom = self.import_button.master
        bottom.pack_forget()
        bottom.pack(side="bottom", before=area, fill="x", pady=(7, 0))
        self.import_button.configure(style="Primary.TButton")
        for x in bottom.winfo_children():
            if isinstance(x, ttk.Label):
                x.configure(width=16)
        if not self.query_entry.bind("<Return>"):
            self.query_entry.bind(
                "<Return>",
                lambda e: (
                    self._search()
                    if self.search_button.instate(["!disabled"])
                    else None
                ),
            )
        self.paint()

    def resize_list(self, event):
        area = self.tree.master
        available = area.winfo_height() - 195
        height = min(available, event.y_root - self.tree.winfo_rooty() - 28)
        self.rows = max(2, round(height / 27))
        self.tree.configure(height=self.rows)

    def set_lib_caption(self):
        self.lib_btn.configure(
            text="Thu gọn thư viện  ▴" if self.lib_open else "Thư viện đích  ▾"
        )

    def toggle_lib(self):
        self.lib_open = not self.lib_open
        for w in self.library_rows:
            if self.lib_open:
                w.grid()
            else:
                w.grid_remove()
        self.set_lib_caption()

    def _show_results(self, results):
        super()._show_results(results)
        self.refresh_details()

    def flip_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.paint()
        if self.view and self.view.core:
            from embedded import invoke, W, P

            invoke(
                self.view.core,
                29,
                (W, P),
                "document.documentElement.dataset.theme='" + self.theme + "'",
                None,
            )
            self.view.url = self.view.url.split("&theme=")[0] + "&theme=" + self.theme

    def paint(self):
        dark = self.theme == "dark"
        bg, base, raised, edge, text, muted, accent, sel = (
            (
                "#303236",
                "#25272a",
                "#404348",
                "#51565d",
                "#f0f3f6",
                "#bbcad5",
                "#99d4ff",
                "#355e82",
            )
            if dark
            else (
                "#eff2f5",
                "#ffffff",
                "#e2e9ef",
                "#bac7d1",
                "#1b2f40",
                "#435c6c",
                "#126597",
                "#c9e7ff",
            )
        )
        st = self.style
        self.configure(bg=bg)
        self.theme_btn.configure(text="☀  Sáng" if dark else "☾  Tối")
        self.divider.configure(bg=bg)
        self.grip.configure(bg=muted)
        st.configure(
            ".",
            background=bg,
            foreground=text,
            font=("Segoe UI", 10),
            bordercolor=edge,
            lightcolor=bg,
            darkcolor=bg,
        )
        st.configure(
            "Rate.TLabel", font=("Segoe UI", 9), background=base, foreground=text
        )
        st.configure("TCheckbutton", background=bg, foreground=text)
        st.map("TCheckbutton", background=[("active", raised)])
        st.configure("TLabel", background=bg, foreground=text)
        st.configure("Brand.TLabel", font=("Segoe UI", 14, "bold"), foreground=accent)
        st.configure("Sub.TLabel", font=("Segoe UI", 12), foreground=muted)
        st.configure(
            "TLabelframe.Label", foreground=muted, font=("Segoe UI", 10, "bold")
        )
        st.configure("Info.TFrame", background=base)
        for name, col, size in [
            ("Key", accent, 10),
            ("Part", text, 11),
            ("Meta", muted, 9),
        ]:
            st.configure(
                name + ".TLabel",
                background=base,
                foreground=col,
                font=("Segoe UI", size, "normal" if name == "Meta" else "bold"),
            )
        for name, col, fg in [
            ("TButton", raised, text),
            ("Primary.TButton", "#216da6", "#ffffff"),
        ]:
            st.configure(
                name,
                background=col,
                foreground=fg,
                padding=(7, 4),
                bordercolor=edge,
                lightcolor=col,
                darkcolor=col,
            )
            st.map(
                name,
                background=[("disabled", bg), ("pressed", sel), ("active", "#397bad")],
                foreground=[("disabled", muted), ("active", "white")],
            )
        for name in ("TEntry", "Query.TEntry", "Placeholder.Query.TEntry", "TCombobox"):
            fg = muted if name.startswith("Placeholder") else text
            st.configure(
                name,
                fieldbackground=base,
                foreground=fg,
                insertcolor=text,
                padding=4,
                arrowcolor=text,
            )
            st.map(
                name,
                fieldbackground=[("readonly", base), ("!disabled", base)],
                foreground=[("!disabled", fg)],
                bordercolor=[("focus", accent)],
            )
        self.option_add("*TCombobox*Listbox.background", base)
        self.option_add("*TCombobox*Listbox.foreground", text)
        st.configure(
            "Treeview",
            background=base,
            fieldbackground=base,
            foreground=text,
            rowheight=27,
        )
        st.map(
            "Treeview", background=[("selected", sel)], foreground=[("selected", text)]
        )
        st.configure(
            "Treeview.Heading",
            padding=(4, 5),
            background=raised,
            foreground=text,
            font=("Segoe UI", 9, "bold"),
        )
        st.map("Treeview.Heading", background=[("active", sel)])
        st.configure(
            "Vertical.TScrollbar", background=raised, troughcolor=base, arrowcolor=text
        )

    def double(self, event):
        if self.tree.identify_row(event.y):
            self.enabled = True
            self._selection_changed()

    def toggle_view(self):
        self.enabled = not self.panel.winfo_manager()
        if not self.enabled:
            self.divider.grid_remove()
            self.panel.grid_remove()
            self.tree.master.rowconfigure(2, weight=0)
            self.tree.configure(height=self.old_height)
            self.toggle.configure(text="Preview 2D / 3D")
        self._selection_changed()

    def _selection_changed(self, *args):
        super()._selection_changed(*args)
        if hasattr(self, "details"):
            self.refresh_details()
            self.sync_std()
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        if self.enabled and self.tree.selection():
            self.pending = self.after(250, self.load_view)
        elif not self.tree.selection() and self.view:
            self.view.navigate("about:blank")

    def load_view(self):
        self.pending = None
        if not self.tree.selection() or not self.enabled:
            return
        try:
            import preview
            from embedded import View

            item = self.results[int(self.tree.selection()[0])]
            url = preview.address(item.lcsc, item.mpn) + "&theme=" + self.theme
            self.tree.configure(height=getattr(self, "rows", 3))
            self.divider.grid(row=1, column=0, columnspan=3, sticky="ew")
            self.tree.master.rowconfigure(2, weight=12)
            self.panel.grid(row=2, column=0, columnspan=3, sticky="nsew")
            self.toggle.configure(text="Ẩn Preview")
            if self.view is None:
                self.view = View(self.panel, self.status, url)
            elif self.view.url != url:
                self.view.navigate(url)
            else:
                self.view.resize()
        except Exception as exc:
            self.status.set("Preview: " + str(exc))

    def close_view(self):
        self.save_ui()
        self.cancel.set()
        if self.view:
            self.view.close()
        self.destroy()


demo = None
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--preview":
        demo = sys.argv[2]
        del sys.argv[1:]
    sys.exit(original.main(ExtendedUI))
