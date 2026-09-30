from __future__ import annotations

import argparse
import json
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_lcsc_importer import LibraryImporter


DEFAULT_LIBRARY_DIR = Path(r"E:\Altium_Data\Doc_Altium\MyLib\CustomLib")


class ImporterUi(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("LCSC / EasyEDA → Altium Library")
        self.geometry("1120x720")
        self.minsize(920, 600)
        self.importer = LibraryImporter()
        self.events: queue.Queue = queue.Queue()
        self.results = []
        self._build()
        self.after(100, self._drain_events)

    def _build(self) -> None:
        style = ttk.Style(self)
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Hint.TLabel", foreground="#555555")
        container = ttk.Frame(self, padding=18)
        container.pack(fill="both", expand=True)
        ttk.Label(container, text="LCSC / EasyEDA → Altium", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            container,
            text="Tìm theo LCSC Part # hoặc MPN, xem thông tin rồi ghi trực tiếp vào SchLib/PcbLib.",
            style="Hint.TLabel",
        ).pack(anchor="w", pady=(2, 14))

        form = ttk.LabelFrame(container, text="Nguồn và thư viện đích", padding=12)
        form.pack(fill="x")
        self.query = tk.StringVar(value="C2970074")
        self.schlib = tk.StringVar(value=str(DEFAULT_LIBRARY_DIR / "CustomLib1.SchLib"))
        self.pcblib = tk.StringVar(value=str(DEFAULT_LIBRARY_DIR / "CustomLib1.PcbLib"))
        self.catalog = tk.StringVar(value=str(DEFAULT_LIBRARY_DIR / "Library_Catalog.xlsx"))
        self.mode = tk.StringVar(value="skip")
        self.include_3d = tk.BooleanVar(value=True)

        self._row(form, 0, "LCSC Part # / MPN", self.query, None)
        self._row(form, 1, "SchLib đích", self.schlib, "sch")
        self._row(form, 2, "PcbLib đích", self.pcblib, "pcb")
        self._row(form, 3, "Excel catalog", self.catalog, "xlsx")
        controls = ttk.Frame(form)
        controls.grid(row=4, column=1, sticky="w", pady=(8, 0))
        ttk.Label(controls, text="Nếu trùng:").pack(side="left")
        ttk.Combobox(
            controls,
            textvariable=self.mode,
            values=("skip", "rename"),
            width=10,
            state="readonly",
        ).pack(side="left", padx=(6, 16))
        ttk.Checkbutton(controls, text="Tải và nhúng model 3D", variable=self.include_3d).pack(side="left")
        self.search_button = ttk.Button(form, text="Tìm linh kiện", command=self._search)
        self.search_button.grid(row=4, column=2, sticky="e", pady=(8, 0))
        form.columnconfigure(1, weight=1)

        result_frame = ttk.LabelFrame(container, text="Kết quả", padding=8)
        result_frame.pack(fill="both", expand=True, pady=(14, 0))
        columns = ("lcsc", "mpn", "manufacturer", "package", "stock")
        self.tree = ttk.Treeview(result_frame, columns=columns, show="headings", height=10)
        labels = {
            "lcsc": "LCSC Part #",
            "mpn": "MPN",
            "manufacturer": "Manufacturer",
            "package": "Package",
            "stock": "Stock",
        }
        widths = {"lcsc": 120, "mpn": 220, "manufacturer": 210, "package": 220, "stock": 90}
        for column in columns:
            self.tree.heading(column, text=labels[column])
            self.tree.column(column, width=widths[column], anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)

        bottom = ttk.Frame(container)
        bottom.pack(fill="x", pady=(12, 0))
        self.status = tk.StringVar(value="Sẵn sàng")
        ttk.Label(bottom, textvariable=self.status).pack(side="left", fill="x", expand=True)
        self.import_button = ttk.Button(bottom, text="Import linh kiện đã chọn", command=self._import, state="disabled")
        self.import_button.pack(side="right")

    def _row(self, parent, row: int, label: str, variable: tk.StringVar, kind: str | None) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=4)
        if kind:
            ttk.Button(parent, text="Chọn…", command=lambda: self._browse(variable, kind)).grid(
                row=row, column=2, padx=(8, 0), pady=4
            )

    def _browse(self, variable: tk.StringVar, kind: str) -> None:
        patterns = {
            "sch": ("Altium SchLib", "*.SchLib"),
            "pcb": ("Altium PcbLib", "*.PcbLib"),
            "xlsx": ("Excel workbook", "*.xlsx"),
        }
        selected = filedialog.asksaveasfilename(
            initialfile=Path(variable.get()).name,
            initialdir=Path(variable.get()).parent,
            filetypes=(patterns[kind], ("All files", "*.*")),
            defaultextension=patterns[kind][1].replace("*", ""),
        )
        if selected:
            variable.set(selected)

    def _run(self, fn) -> None:
        threading.Thread(target=lambda: self._worker(fn), daemon=True).start()

    def _worker(self, fn) -> None:
        try:
            self.events.put(("ok", fn()))
        except Exception as exc:
            self.events.put(("error", exc))

    def _drain_events(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                self.search_button.configure(state="normal")
                if kind == "error":
                    self.status.set(f"Lỗi: {value}")
                    messagebox.showerror("Lỗi", str(value))
                elif isinstance(value, list):
                    self._show_results(value)
                else:
                    self.status.set(value.message)
                    if value.status == "imported":
                        warnings = "\n".join(value.part.warnings) if value.part else ""
                        messagebox.showinfo("Hoàn tất", value.message + (f"\n\nCảnh báo:\n{warnings}" if warnings else ""))
                    else:
                        messagebox.showinfo("Không import", value.message)
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _search(self) -> None:
        self.search_button.configure(state="disabled")
        self.import_button.configure(state="disabled")
        self.status.set("Đang tìm trên EasyEDA/LCSC…")
        self._run(lambda: self.importer.search(self.query.get()))

    def _show_results(self, results) -> None:
        self.results = results
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(results):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(item.lcsc, item.mpn, item.manufacturer, item.package, item.stock if item.stock is not None else ""),
            )
        self.status.set(f"Tìm thấy {len(results)} kết quả")
        if results:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self.import_button.configure(state="normal")

    def _selection_changed(self, _event=None) -> None:
        self.import_button.configure(state="normal" if self.tree.selection() else "disabled")

    def _import(self) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        item = self.results[int(selection[0])]
        if not messagebox.askyesno(
            "Xác nhận import",
            f"Import {item.lcsc} / {item.mpn}\n\nSchLib: {self.schlib.get()}\nPcbLib: {self.pcblib.get()}?",
        ):
            return
        self.import_button.configure(state="disabled")
        self.status.set("Đang chuyển đổi, backup và ghi thư viện…")
        self._run(
            lambda: self.importer.import_part(
                item.lcsc,
                Path(self.schlib.get()),
                Path(self.pcblib.get()),
                Path(self.catalog.get()),
                duplicate_mode=self.mode.get(),
                include_3d=self.include_3d.get(),
            )
        )


def run_cli(args: argparse.Namespace) -> int:
    importer = LibraryImporter()
    result = importer.import_part(
        args.query,
        Path(args.schlib),
        Path(args.pcblib),
        Path(args.catalog),
        duplicate_mode=args.duplicate,
        include_3d=not args.no_3d,
    )
    print(
        json.dumps(
            {
                "status": result.status,
                "message": result.message,
                "part": result.part.__dict__ if result.part else None,
                "backups": [str(path) for path in result.backups],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Import LCSC/EasyEDA parts into Altium libraries")
    parser.add_argument("--query", help="LCSC Part #, ví dụ C2970074")
    parser.add_argument("--schlib")
    parser.add_argument("--pcblib")
    parser.add_argument("--catalog")
    parser.add_argument("--duplicate", choices=("skip", "rename"), default="skip")
    parser.add_argument("--no-3d", action="store_true")
    args = parser.parse_args()
    if args.query:
        missing = [name for name in ("schlib", "pcblib", "catalog") if not getattr(args, name)]
        if missing:
            parser.error("Thiếu tham số: " + ", ".join(missing))
        return run_cli(args)
    ImporterUi().mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

