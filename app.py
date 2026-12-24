from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_lcsc_importer import LibraryImporter
from altium_lcsc_importer.settings import (
    load_library_targets,
    save_download_directory,
    save_library_target,
)


DEFAULT_LIBRARY_DIR = Path(
    os.environ.get("ALTIUM_LIBRARY_DIR", Path.home() / "Documents" / "Altium_Libraries")
)
QUERY_PLACEHOLDER = "Ví dụ: C2040 hoặc STM32F103C8T6"
DEFAULT_DOWNLOAD_DIR = Path.home() / "Downloads"


def safe_download_stem(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return cleaned or "EasyEDA-part"


def user_config_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "EasyEDA2Altium" / "library-targets.json"
    return Path.home() / ".easyeda2altium" / "library-targets.json"


LIBRARY_TARGETS_CONFIG = user_config_path()


def catalog_path_for_schlib(schlib_path: str | Path) -> Path:
    value = str(schlib_path).strip()
    if not value:
        return DEFAULT_LIBRARY_DIR / "Library_Catalog.db"
    return Path(value).parent / "Library_Catalog.db"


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
        style.configure("Query.TEntry", foreground="#111111")
        style.configure("Placeholder.Query.TEntry", foreground="#777777")
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 10))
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
        saved_targets = load_library_targets(LIBRARY_TARGETS_CONFIG)
        self.query = tk.StringVar(value="")
        self.schlib = tk.StringVar(
            value=saved_targets.schlib or str(DEFAULT_LIBRARY_DIR / "CustomLib1.SchLib")
        )
        self.pcblib = tk.StringVar(
            value=saved_targets.pcblib or str(DEFAULT_LIBRARY_DIR / "CustomLib1.PcbLib")
        )
        self.catalog = tk.StringVar(value=str(catalog_path_for_schlib(self.schlib.get())))
        self.mode = tk.StringVar(value="skip")
        self.download_dir = Path(saved_targets.download_dir or DEFAULT_DOWNLOAD_DIR)
        self.schlib.trace_add("write", self._sync_catalog_to_schlib)

        self.query_entry = self._row(form, 0, "LCSC Part # / MPN", self.query, None)
        self._query_placeholder_active = False
        self._show_query_placeholder()
        self.query_entry.bind("<FocusIn>", self._clear_query_placeholder)
        self.query_entry.bind("<FocusOut>", self._restore_query_placeholder)
        self.query_entry.bind("<Return>", lambda _event: self._search())
        self._row(form, 1, "SchLib đích", self.schlib, None)
        self._library_target_controls(form, 1, self.schlib, "sch")
        self._row(form, 2, "PcbLib đích", self.pcblib, None)
        self._library_target_controls(form, 2, self.pcblib, "pcb")
        catalog_entry = self._row(form, 3, "Catalog (cùng SchLib)", self.catalog, None)
        catalog_entry.configure(state="readonly")
        catalog_controls = ttk.Frame(form)
        catalog_controls.grid(row=3, column=2, sticky="e", padx=(8, 0), pady=4)
        ttk.Button(
            catalog_controls,
            text="Load / Xem",
            width=13,
            command=self._show_catalog,
        ).grid(row=0, column=0, sticky="ew")
        ttk.Button(
            catalog_controls,
            text="Xuất Excel",
            width=13,
            command=self._export_catalog,
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))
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
        self.search_button = ttk.Button(form, text="Tìm linh kiện", command=self._search)
        self.search_button.grid(row=4, column=2, sticky="e", pady=(8, 0))
        form.columnconfigure(1, weight=1)

        result_frame = ttk.LabelFrame(container, text="Kết quả", padding=8)
        result_frame.pack(fill="both", expand=True, pady=(14, 0))
        columns = ("fp", "3d", "name", "description")
        self.tree = ttk.Treeview(
            result_frame,
            columns=columns,
            show="headings",
            height=10,
            selectmode="browse",
        )
        labels = {
            "fp": "FP",
            "3d": "3D",
            "name": "Name",
            "description": "Description",
        }
        widths = {"fp": 48, "3d": 48, "name": 250, "description": 600}
        for column in columns:
            centered = column in {"fp", "3d"}
            self.tree.heading(column, text=labels[column], anchor="center" if centered else "w")
            self.tree.column(
                column,
                width=widths[column],
                minwidth=40 if centered else 120,
                anchor="center" if centered else "w",
                stretch=column == "description",
            )
        scrollbar = ttk.Scrollbar(result_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        result_frame.columnconfigure(0, weight=1)
        result_frame.rowconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)

        bottom = ttk.Frame(container)
        bottom.pack(fill="x", pady=(12, 0))
        self.status = tk.StringVar(value="Sẵn sàng")
        ttk.Label(bottom, textvariable=self.status).pack(side="left", fill="x", expand=True)
        download_controls = ttk.Frame(bottom)
        download_controls.pack(side="left", padx=(12, 18))
        self.download_symbol_button = ttk.Button(
            download_controls,
            text="Tải SYM…",
            command=lambda: self._download_asset("symbol"),
            state="disabled",
        )
        self.download_symbol_button.pack(side="left", padx=(0, 6))
        self.download_footprint_button = ttk.Button(
            download_controls,
            text="Tải FOOT…",
            command=lambda: self._download_asset("footprint"),
            state="disabled",
        )
        self.download_footprint_button.pack(side="left", padx=(0, 6))
        self.download_3d_button = ttk.Button(
            download_controls,
            text="Tải 3D…",
            command=lambda: self._download_asset("3d"),
            state="disabled",
        )
        self.download_3d_button.pack(side="left")
        self.import_button = ttk.Button(bottom, text="Import linh kiện đã chọn", command=self._import, state="disabled")
        self.import_button.pack(side="right")

    def _row(self, parent, row: int, label: str, variable: tk.StringVar, kind: str | None) -> ttk.Entry:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=4)
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row, column=1, sticky="ew", pady=4)
        if kind:
            ttk.Button(parent, text="Chọn…", command=lambda: self._browse(variable, kind)).grid(
                row=row, column=2, padx=(8, 0), pady=4
            )
        return entry

    def _library_target_controls(
        self,
        parent,
        row: int,
        variable: tk.StringVar,
        kind: str,
    ) -> None:
        controls = ttk.Frame(parent)
        controls.grid(row=row, column=2, sticky="e", padx=(8, 0), pady=4)
        ttk.Button(
            controls,
            text="Chọn…",
            width=13,
            command=lambda: self._browse(variable, kind),
        ).grid(row=0, column=0, sticky="ew")
        ttk.Button(
            controls,
            text="Save",
            width=13,
            command=lambda: self._save_library_target(variable, kind),
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _save_library_target(self, variable: tk.StringVar, kind: str) -> None:
        try:
            saved = save_library_target(
                LIBRARY_TARGETS_CONFIG,
                "schlib" if kind == "sch" else "pcblib",
                Path(variable.get()),
            )
        except Exception as exc:
            messagebox.showerror("Không lưu được", str(exc))
            return
        label = "SchLib" if kind == "sch" else "PcbLib"
        saved_path = saved.schlib if kind == "sch" else saved.pcblib
        messagebox.showinfo(
            "Save thành công",
            f"Đã lưu {label}:\n{saved_path}\n\nLần mở tool tiếp theo sẽ tự chọn thư viện này.",
        )

    def _show_query_placeholder(self) -> None:
        if self.query.get():
            return
        self._query_placeholder_active = True
        self.query.set(QUERY_PLACEHOLDER)
        self.query_entry.configure(style="Placeholder.Query.TEntry")

    def _clear_query_placeholder(self, _event=None) -> None:
        if not self._query_placeholder_active:
            return
        self._query_placeholder_active = False
        self.query.set("")
        self.query_entry.configure(style="Query.TEntry")

    def _restore_query_placeholder(self, _event=None) -> None:
        if not self.query.get().strip():
            self._show_query_placeholder()

    def _query_value(self) -> str:
        if self._query_placeholder_active:
            return ""
        return self.query.get().strip()

    def _browse(self, variable: tk.StringVar, kind: str) -> None:
        patterns = {
            "sch": ("Altium SchLib", "*.SchLib"),
            "pcb": ("Altium PcbLib", "*.PcbLib"),
        }
        selected = filedialog.asksaveasfilename(
            initialfile=Path(variable.get()).name,
            initialdir=Path(variable.get()).parent,
            filetypes=(patterns[kind], ("All files", "*.*")),
            defaultextension=patterns[kind][1].replace("*", ""),
        )
        if selected:
            variable.set(selected)

    def _sync_catalog_to_schlib(self, *_args) -> None:
        catalog_path = catalog_path_for_schlib(self.schlib.get())
        if self.catalog.get() != str(catalog_path):
            self.catalog.set(str(catalog_path))

    def _catalog_path(self) -> Path:
        self._sync_catalog_to_schlib()
        return Path(self.catalog.get())

    def _ensure_catalog_exists(self) -> bool:
        catalog_path = self._catalog_path()
        if catalog_path.exists():
            return True
        if not messagebox.askyesno(
            "Tạo catalog",
            (
                f"Chưa có catalog tại:\n{catalog_path}\n\n"
                "Bạn có muốn tạo mới bằng cách quét SchLib đang chọn không?\n\n"
                "Excel cũ sẽ không được đọc hoặc chuyển dữ liệu."
            ),
        ):
            return False
        try:
            count = self.importer.create_catalog(
                catalog_path,
                Path(self.schlib.get()),
                Path(self.pcblib.get()),
            )
        except Exception as exc:
            messagebox.showerror("Không tạo được catalog", str(exc))
            return False
        messagebox.showinfo(
            "Tạo catalog thành công",
            f"Đã quét SchLib và tạo catalog với {count} linh kiện có mã LCSC.",
        )
        return True

    def _show_catalog(self) -> None:
        if not self._ensure_catalog_exists():
            return
        try:
            entries = self.importer.catalog_entries(self._catalog_path())
        except Exception as exc:
            messagebox.showerror("Không mở được catalog", str(exc))
            return

        window = tk.Toplevel(self)
        window.title("Catalog linh kiện")
        window.geometry("1000x560")
        window.minsize(760, 400)
        content = ttk.Frame(window, padding=12)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text=f"{len(entries)} linh kiện").pack(anchor="w", pady=(0, 8))

        table_frame = ttk.Frame(content)
        table_frame.pack(fill="both", expand=True)
        columns = ("lcsc", "mpn", "fp", "3d", "description")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = {
            "lcsc": "LCSC Part #",
            "mpn": "Name",
            "fp": "FP",
            "3d": "3D",
            "description": "Description",
        }
        widths = {"lcsc": 120, "mpn": 210, "fp": 46, "3d": 46, "description": 500}
        for column in columns:
            centered = column in {"fp", "3d"}
            tree.heading(column, text=headings[column], anchor="center" if centered else "w")
            tree.column(
                column,
                width=widths[column],
                anchor="center" if centered else "w",
                stretch=column == "description",
            )
        for entry in entries:
            tree.insert(
                "",
                "end",
                values=(
                    entry.get("LCSC Part #", ""),
                    entry.get("MPN", ""),
                    "✓" if entry.get("Package / Footprint") else "",
                    "✓" if entry.get("3D Model") else "",
                    entry.get("Description", ""),
                ),
            )
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

    def _export_catalog(self) -> None:
        if not self._ensure_catalog_exists():
            return
        catalog_path = self._catalog_path()
        destination = filedialog.asksaveasfilename(
            initialdir=catalog_path.parent,
            initialfile="Library_Catalog_export.xlsx",
            filetypes=(("Excel workbook", "*.xlsx"), ("All files", "*.*")),
            defaultextension=".xlsx",
        )
        if not destination:
            return
        try:
            self.importer.export_catalog(catalog_path, Path(destination))
        except PermissionError:
            messagebox.showerror(
                "Không thể xuất Excel",
                "File Excel đích đang được mở. Hãy chọn tên file khác hoặc đóng file đó rồi thử lại.",
            )
            return
        except Exception as exc:
            messagebox.showerror("Không thể xuất Excel", str(exc))
            return
        messagebox.showinfo("Hoàn tất", f"Đã xuất catalog:\n{destination}")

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
                    if value.status == "downloaded":
                        messagebox.showinfo("Tải hoàn tất", value.message)
                    elif value.status == "imported":
                        warnings = "\n".join(value.part.warnings) if value.part else ""
                        reload_note = (
                            "\n\nNếu thư viện đang mở trong Altium, hãy lưu phần đang làm, "
                            "đóng SchLib/PcbLib rồi mở lại để Altium nạp dữ liệu mới."
                        )
                        messagebox.showinfo(
                            "Hoàn tất",
                            value.message
                            + (f"\n\nCảnh báo:\n{warnings}" if warnings else "")
                            + reload_note,
                        )
                    else:
                        messagebox.showinfo("Không import", value.message)
                self._selection_changed()
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _search(self) -> None:
        query = self._query_value()
        if not query:
            self.status.set("Hãy nhập LCSC Part # hoặc MPN")
            messagebox.showwarning("Thiếu thông tin", "Hãy nhập LCSC Part # hoặc MPN cần tìm.")
            self.query_entry.focus_set()
            return
        self.search_button.configure(state="disabled")
        self._disable_part_actions()
        self.status.set("Đang tìm trên EasyEDA/LCSC…")
        self._run(lambda: self.importer.search(query))

    def _show_results(self, results) -> None:
        self.results = results
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(results):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    "✓" if item.has_footprint else "",
                    "✓" if item.has_3d else "",
                    item.mpn or item.lcsc,
                    item.description,
                ),
            )
        self.status.set(f"Tìm thấy {len(results)} kết quả")
        if results:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._selection_changed()

    def _selection_changed(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            self._disable_part_actions()
            return
        item = self.results[int(selection[0])]
        self.import_button.configure(state="normal")
        self.download_symbol_button.configure(state="normal")
        self.download_footprint_button.configure(
            state="normal" if item.has_footprint else "disabled"
        )
        self.download_3d_button.configure(
            state="normal" if item.has_3d else "disabled"
        )

    def _disable_part_actions(self) -> None:
        self.import_button.configure(state="disabled")
        self.download_symbol_button.configure(state="disabled")
        self.download_footprint_button.configure(state="disabled")
        self.download_3d_button.configure(state="disabled")

    def _download_asset(self, kind: str) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        item = self.results[int(selection[0])]
        specs = {
            "symbol": ("Altium SchLib", ".SchLib"),
            "footprint": ("Altium PcbLib", ".PcbLib"),
            "3d": ("STEP 3D model", ".step"),
        }
        label, suffix = specs[kind]
        destination = filedialog.asksaveasfilename(
            initialdir=self.download_dir,
            initialfile=f"{safe_download_stem(item.mpn or item.lcsc)}{suffix}",
            filetypes=((label, f"*{suffix}"), ("All files", "*.*")),
            defaultextension=suffix,
        )
        if not destination:
            return
        destination_path = Path(destination)
        self.download_dir = destination_path.parent
        try:
            save_download_directory(LIBRARY_TARGETS_CONFIG, self.download_dir)
        except Exception as exc:
            messagebox.showwarning(
                "Không nhớ được thư mục",
                f"Vẫn tiếp tục tải file nhưng không lưu được vị trí mặc định:\n{exc}",
            )
        self._disable_part_actions()
        self.status.set(f"Đang tải {label}…")
        self._run(
            lambda: self.importer.download_part_asset(
                item.lcsc,
                kind,
                destination_path,
            )
        )

    def _import(self) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        if not self._ensure_catalog_exists():
            return
        item = self.results[int(selection[0])]
        if not messagebox.askyesno(
            "Xác nhận import",
            f"Import {item.lcsc} / {item.mpn}\n\nSchLib: {self.schlib.get()}\nPcbLib: {self.pcblib.get()}?",
        ):
            return
        self.import_button.configure(state="disabled")
        self.status.set("Đang chuyển đổi, backup và ghi thư viện…")
        schlib_path = Path(self.schlib.get())
        pcblib_path = Path(self.pcblib.get())
        catalog_path = self._catalog_path()
        duplicate_mode = self.mode.get()
        self._run(
            lambda: self.importer.import_part(
                item.lcsc,
                schlib_path,
                pcblib_path,
                catalog_path,
                duplicate_mode=duplicate_mode,
                include_symbol=True,
                include_footprint=True,
                include_3d=True,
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


def main(ui_class=ImporterUi) -> int:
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
    ui_class().mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

