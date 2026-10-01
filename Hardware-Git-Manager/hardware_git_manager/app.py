from __future__ import annotations

import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, scrolledtext, ttk

from .core import (
    DubiousOwnershipError,
    GitHubProjectManager,
    IgnoreEntry,
    ProjectReport,
    discover_ignore_entries,
    get_ignore_states,
    merge_gitignore,
    scan_project,
    update_managed_gitignore,
)


class Tooltip:
    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 450):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.after_id = None
        self.window = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self.after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None

    def _show(self):
        self.after_id = None
        if self.window is not None or not self.widget.winfo_exists():
            return
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.attributes("-topmost", True)
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.window.geometry(f"+{x}+{y}")
        label = tk.Label(
            self.window,
            text=self.text,
            justify="left",
            wraplength=330,
            background="#fffbd6",
            foreground="#222222",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=6,
            font=("Segoe UI", 9),
        )
        label.pack()

    def _hide(self, _event=None):
        self._cancel()
        if self.window is not None:
            self.window.destroy()
            self.window = None


class GitIgnoreManagerDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, project_root: Path):
        super().__init__(parent)
        self.project_root = project_root.resolve()
        self.title("Quản lý .gitignore")
        self.geometry("760x610")
        self.minsize(650, 480)
        self.transient(parent)
        self.grab_set()

        self.entries: list[IgnoreEntry] = discover_ignore_entries(self.project_root)
        self.last_saved_states = get_ignore_states(self.project_root, self.entries)
        self.states = dict(self.last_saved_states)
        self._build()
        self._render()

    def _build(self):
        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="Chọn file và thư mục Git sẽ bỏ qua", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(
            root,
            text="Nhấp đúp một dòng hoặc nhấn Space để tích/bỏ tích. Thư mục được tích sẽ bỏ qua toàn bộ nội dung bên trong.",
            wraplength=700,
        ).pack(anchor="w", pady=(3, 10))

        table_frame = ttk.Frame(root)
        table_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            table_frame,
            columns=("name", "status"),
            show="headings",
            selectmode="browse",
        )
        self.tree.heading("name", text="Tên file / thư mục")
        self.tree.heading("status", text="Trạng thái ignore")
        self.tree.column("name", width=500, anchor="w")
        self.tree.column("status", width=170, anchor="center")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self._toggle_event)
        self.tree.bind("<space>", self._toggle_event)

        self.summary = tk.StringVar()
        ttk.Label(root, textvariable=self.summary).pack(anchor="w", pady=(8, 0))

        buttons = ttk.Frame(root)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Back to last status", command=self._restore_last_status).pack(side="left")
        ttk.Button(buttons, text="Hủy", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Cập nhật .gitignore", command=self._save).pack(side="right", padx=(0, 8))

    def _render(self):
        selected_iid = self.tree.focus()
        self.tree.delete(*self.tree.get_children())
        for index, entry in enumerate(self.entries):
            ignored = self.states.get(entry.relative_path, False)
            kind = "[Folder] " if entry.is_directory else ""
            missing = " (chưa tồn tại)" if not entry.exists else ""
            status = "☑ Đã ignore" if ignored else "☐ Không ignore"
            self.tree.insert("", "end", iid=str(index), values=(kind + entry.name + missing, status))
        if selected_iid and self.tree.exists(selected_iid):
            self.tree.selection_set(selected_iid)
            self.tree.focus(selected_iid)
        ignored_count = sum(self.states.values())
        self.summary.set(f"Đang ignore: {ignored_count}/{len(self.entries)} mục")

    def _toggle_event(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return "break"
        index = int(selection[0])
        entry = self.entries[index]
        self.states[entry.relative_path] = not self.states.get(entry.relative_path, False)
        self._render()
        self.tree.selection_set(str(index))
        self.tree.focus(str(index))
        return "break"

    def _restore_last_status(self):
        self.states = dict(self.last_saved_states)
        self._render()

    def _save(self):
        selected = {path for path, ignored in self.states.items() if ignored}
        path = update_managed_gitignore(self.project_root, self.entries, selected)
        self.last_saved_states = get_ignore_states(self.project_root, self.entries)
        self.states = dict(self.last_saved_states)
        self._render()
        messagebox.showinfo("Hardware Git Manager", f"Đã cập nhật:\n{path}", parent=self)


class HardwareGitManagerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        # Load account information once before showing the main window. The
        # cached value is reused for every Profile menu opening in this session.
        self.withdraw()
        self.title("Hardware Git Manager - Altium / GitHub")
        self.geometry("1060x760")
        self.minsize(900, 650)
        self.events: queue.Queue = queue.Queue()
        self.project_path = tk.StringVar()
        self.repository_name = tk.StringVar()
        self.commit_message = tk.StringVar(value="Update Altium hardware project")
        self.clone_repository = tk.StringVar()
        self.clone_destination = tk.StringVar(value=str(Path.home() / "Documents" / "HardwareProjects"))
        self.repo_visibility = tk.StringVar(value="Private")
        self.status_text = tk.StringVar(value="Sẵn sàng")
        self.github_username: str | None = GitHubProjectManager.active_github_account()
        self.account_menu: tk.Toplevel | None = None
        self.tooltips: list[Tooltip] = []
        self._build()
        self.after(100, self._drain_events)
        self.deiconify()

    def _build(self):
        style = ttk.Style(self)
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)

        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="Hardware Git Manager", style="Title.TLabel").pack(side="left", anchor="w")
        self.account_button = ttk.Button(header, text="Profile ▼", command=self._toggle_account_menu)
        self.account_button.pack(side="right", anchor="e")
        ttk.Label(
            root,
            text="Quản lý version cho Altium bằng Git/GitHub, kiểm tra dependency và file lớn trước khi push.",
        ).pack(anchor="w", pady=(2, 12))

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True)
        manage = ttk.Frame(notebook, padding=12)
        clone = ttk.Frame(notebook, padding=12)
        notebook.add(manage, text="Quản lý project")
        notebook.add(clone, text="Clone sang máy mới")
        self._build_manage(manage)
        self._build_clone(clone)

        footer = ttk.Frame(root)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.status_text).pack(side="left")

    def _build_manage(self, parent):
        select = ttk.LabelFrame(parent, text="Project phần cứng", padding=10)
        select.pack(fill="x")
        ttk.Entry(select, textvariable=self.project_path).grid(row=0, column=0, sticky="ew")
        ttk.Button(select, text="Chọn thư mục…", command=self._browse_project).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(select, text="Quét project", command=self._scan).grid(row=0, column=2, padx=(8, 0))
        select.columnconfigure(0, weight=1)

        repo = ttk.LabelFrame(parent, text="GitHub", padding=10)
        repo.pack(fill="x", pady=(10, 0))
        ttk.Label(repo, text="Tên repository:").grid(row=0, column=0, sticky="w")
        ttk.Entry(repo, textvariable=self.repository_name, width=35).grid(row=0, column=1, sticky="ew", padx=(8, 14))
        ttk.Label(repo, text="Commit:").grid(row=0, column=2, sticky="w")
        ttk.Entry(repo, textvariable=self.commit_message, width=35).grid(row=0, column=3, sticky="ew", padx=(8, 0))
        ttk.Label(repo, text="Visibility:").grid(row=1, column=0, sticky="w", pady=(9, 0))
        visibility = ttk.Combobox(
            repo,
            textvariable=self.repo_visibility,
            values=("Private", "Public"),
            state="readonly",
            width=12,
        )
        visibility.grid(row=1, column=1, sticky="w", padx=(8, 14), pady=(9, 0))
        self.tooltips.append(Tooltip(visibility, "Private: chỉ tài khoản được cấp quyền mới xem được. Public: mọi người trên Internet có thể xem repo."))
        repo.columnconfigure(1, weight=1)
        repo.columnconfigure(3, weight=1)

        actions = ttk.Frame(parent)
        actions.pack(fill="x", pady=10)
        for text, command, help_text in (
            ("Tạo/cập nhật .gitignore", self._prepare, "Chọn file và thư mục Git sẽ bỏ qua trong các lần commit tiếp theo."),
            ("Tạo repo + Push", self._create_repo, "Tạo repository GitHub theo Visibility đã chọn, commit và push project hiện tại."),
            ("Pull", self._pull, "Tải thay đổi mới nhất bằng git pull --ff-only. Tool không tự tạo merge commit."),
            ("Commit + Push", self._commit_push, "Stage toàn bộ thay đổi không bị ignore, tạo commit rồi push lên origin."),
            ("Refresh trạng thái", self._refresh_status, "Đọc lại branch, remote và danh sách file đang thay đổi trong Git."),
        ):
            button = ttk.Button(actions, text=text, command=command)
            button.pack(side="left", padx=(0, 7))
            self.tooltips.append(Tooltip(button, help_text))

        self.output = scrolledtext.ScrolledText(parent, wrap="word", font=("Consolas", 10))
        self.output.pack(fill="both", expand=True)

    def _build_clone(self, parent):
        form = ttk.LabelFrame(parent, text="Tải project từ GitHub", padding=12)
        form.pack(fill="x")
        ttk.Label(form, text="Repository:").grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=self.clone_repository).grid(row=0, column=1, sticky="ew", pady=5)
        ttk.Label(form, text="Thư mục cha:").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(form, textvariable=self.clone_destination).grid(row=1, column=1, sticky="ew", pady=5)
        ttk.Button(form, text="Chọn…", command=self._browse_clone_destination).grid(row=1, column=2, padx=(8, 0))
        ttk.Button(form, text="Clone project", command=self._clone).grid(row=2, column=1, sticky="e", pady=(12, 0))
        form.columnconfigure(1, weight=1)
        ttk.Label(
            parent,
            text="Nhập OWNER/REPO, ví dụ minh/REPEATER_R7F100_LORA. Tool sử dụng tài khoản đã đăng nhập bằng gh.",
        ).pack(anchor="w", pady=12)

    def _browse_project(self):
        selected = filedialog.askdirectory(title="Chọn thư mục project Altium")
        if selected:
            self.project_path.set(selected)
            if not self.repository_name.get():
                self.repository_name.set(Path(selected).name)
            self._scan()

    def _browse_clone_destination(self):
        selected = filedialog.askdirectory(title="Chọn thư mục chứa project clone")
        if selected:
            self.clone_destination.set(selected)

    def _project_root(self) -> Path:
        value = self.project_path.get().strip()
        if not value:
            raise ValueError("Hãy chọn thư mục project trước.")
        return Path(value)

    def _run(self, label: str, operation):
        self.status_text.set(label)
        threading.Thread(target=self._worker, args=(label, operation), daemon=True).start()

    def _worker(self, label, operation):
        try:
            self.events.put(("ok", operation(), label, operation))
        except Exception as exc:
            self.events.put(("error", exc, label, operation))

    def _drain_events(self):
        try:
            while True:
                kind, value, label, operation = self.events.get_nowait()
                if kind == "error":
                    if isinstance(value, DubiousOwnershipError):
                        self.status_text.set("Cần xác nhận quyền sở hữu")
                        trusted = messagebox.askyesno(
                            "Tin cậy repository?",
                            f"{value}\n\nCho phép Git tin cậy đúng repository này?",
                            parent=self,
                        )
                        if trusted:
                            try:
                                manager = GitHubProjectManager(value.repository)
                                self._write(manager.trust_selected_repository() + "\n")
                                self._run(label, operation)
                            except Exception as exc:
                                self.status_text.set("Có lỗi")
                                self._write(f"LỖI: {exc}\n")
                                messagebox.showerror("Hardware Git Manager", str(exc), parent=self)
                        else:
                            self.status_text.set("Đã hủy thao tác")
                        continue
                    self.status_text.set("Có lỗi")
                    self._write(f"LỖI: {value}\n")
                    messagebox.showerror("Hardware Git Manager", str(value), parent=self)
                else:
                    self.status_text.set("Hoàn tất")
                    if isinstance(value, ProjectReport):
                        self._show_report(value)
                    else:
                        self._write(str(value) + "\n")
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _write(self, text: str):
        self.output.insert("end", text)
        self.output.see("end")

    def _show_report(self, report: ProjectReport):
        self.output.delete("1.0", "end")
        self._write(f"Project: {report.root}\n")
        self._write(f"File thiết kế Altium: {len(report.design_files)}\n")
        self._write(f"Tổng file (không tính History/.git): {report.file_count}\n")
        self._write(f"Kích thước: {report.total_size / 1024 / 1024:.2f} MiB\n\n")
        if report.external_references:
            self._write("THƯ VIỆN/TÀI LIỆU NẰM NGOÀI PROJECT:\n")
            for item in report.external_references:
                state = "OK" if item.exists else "THIẾU"
                self._write(f"  [{state}] {item.resolved_path}\n")
            self._write("Nên copy các file này vào thư mục Libraries trong project và liên kết lại trước khi push.\n\n")
        if report.large_files:
            self._write("FILE LỚN (>= 50 MiB):\n")
            for item in report.large_files:
                state = "BỊ GITHUB CHẶN" if item.blocked_by_github else "cảnh báo"
                self._write(f"  [{state}] {item.size_mib:.2f} MiB  {item.path}\n")
            self._write("\n")
        self._write(GitHubProjectManager(report.root).status() + "\n")

    def _scan(self):
        self._run("Đang quét project…", lambda: scan_project(self._project_root()))

    def _prepare(self):
        try:
            GitIgnoreManagerDialog(self, self._project_root())
        except Exception as exc:
            messagebox.showerror("Hardware Git Manager", str(exc), parent=self)

    def _toggle_account_menu(self):
        if self.account_menu is not None and self.account_menu.winfo_exists():
            self._close_account_menu()
            return
        menu = tk.Toplevel(self)
        self.account_menu = menu
        menu.overrideredirect(True)
        menu.attributes("-topmost", True)
        menu.configure(background="#ffffff", highlightbackground="#c8c8c8", highlightthickness=1)
        width = 250
        x = self.account_button.winfo_rootx() + self.account_button.winfo_width() - width
        y = self.account_button.winfo_rooty() + self.account_button.winfo_height() + 4
        menu.geometry(f"{width}x158+{max(0, x)}+{y}")

        tk.Label(menu, text="GitHub account", anchor="w", background="#ffffff", foreground="#666666", font=("Segoe UI", 9), padx=12, pady=8).pack(fill="x")
        username = self.github_username or "Chưa đăng nhập GitHub"
        profile = tk.Button(menu, text=f"{username}                                      ↗", anchor="w", relief="flat", background="#ffffff", activebackground="#f0f0f0", font=("Segoe UI", 10, "bold"), padx=12, command=self._open_github_profile)
        profile.pack(fill="x")
        if not self.github_username:
            profile.configure(state="disabled")
        tk.Button(menu, text="Đổi tài khoản…", anchor="w", relief="flat", background="#ffffff", activebackground="#f0f0f0", padx=12, command=self._change_github_account).pack(fill="x")
        tk.Button(menu, text="Sign out                                      ↗", anchor="w", relief="flat", background="#ffffff", activebackground="#f0f0f0", padx=12, command=self._sign_out_github).pack(fill="x")
        menu.bind("<FocusOut>", lambda _event: self.after(120, self._close_account_menu))
        menu.focus_force()

    def _close_account_menu(self):
        if self.account_menu is not None and self.account_menu.winfo_exists():
            self.account_menu.destroy()
        self.account_menu = None

    def _open_github_profile(self):
        username = self.github_username
        self._close_account_menu()
        if username:
            webbrowser.open(f"https://github.com/{username}")

    def _change_github_account(self):
        self._close_account_menu()
        if not messagebox.askyesno("GitHub account", "Bạn có muốn đổi tài khoản GitHub không?", parent=self):
            return
        script = self._installed_asset("Switch-GitHub-Account.cmd")
        if not script.exists():
            messagebox.showerror("Hardware Git Manager", f"Không tìm thấy:\n{script}", parent=self)
            return
        os.startfile(str(script))
        self.status_text.set("Đã mở GitHub CLI để đổi tài khoản")

    def _sign_out_github(self):
        username = self.github_username
        self._close_account_menu()
        if not username:
            messagebox.showinfo("GitHub account", "Hiện chưa có tài khoản GitHub đang hoạt động.", parent=self)
            return
        if not messagebox.askyesno("Sign out", f"Đăng xuất tài khoản GitHub '{username}'?", parent=self):
            return
        script = self._installed_asset("Sign-Out-GitHub.cmd")
        if not script.exists():
            messagebox.showerror("Hardware Git Manager", f"Không tìm thấy:\n{script}", parent=self)
            return
        subprocess.Popen(
            ["cmd.exe", "/c", str(script), username],
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        self.github_username = None
        self.status_text.set(f"Đã mở GitHub CLI để đăng xuất {username}")

    @staticmethod
    def _installed_asset(name: str) -> Path:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent / name
        return Path(__file__).resolve().parents[1] / name

    def _create_repo(self):
        visibility = self.repo_visibility.get().strip().lower()
        warning = (
            "\n\nCẢNH BÁO: repo Public có thể được mọi người trên Internet xem. "
            "Tool sẽ chặn secret, email cá nhân, đường dẫn máy và email lịch sử commit trước khi push."
            if visibility == "public"
            else ""
        )
        if not messagebox.askyesno(
            "Xác nhận",
            f"Tạo repository GitHub {visibility.upper()} và push toàn bộ file không bị ignore?{warning}",
        ):
            return
        def operation():
            root = self._project_root()
            report = scan_project(root)
            blocked = [item for item in report.large_files if item.blocked_by_github]
            if blocked:
                raise RuntimeError("Có file lớn hơn 100 MiB. Hãy xử lý file lớn trước khi tạo repo.")
            if not (root / ".gitignore").exists():
                merge_gitignore(root)
            return GitHubProjectManager(root).create_repository(
                self.repository_name.get(), self.commit_message.get(), visibility
            )
        self._run("Đang tạo repository và push…", operation)

    def _pull(self):
        self._run("Đang pull…", lambda: GitHubProjectManager(self._project_root()).pull())

    def _commit_push(self):
        self._run(
            "Đang commit và push…",
            lambda: GitHubProjectManager(self._project_root()).commit_and_push(self.commit_message.get()),
        )

    def _refresh_status(self):
        self._run("Đang đọc trạng thái…", lambda: GitHubProjectManager(self._project_root()).status())

    def _clone(self):
        self._run(
            "Đang clone…",
            lambda: GitHubProjectManager.clone(self.clone_repository.get(), Path(self.clone_destination.get())),
        )


def main():
    HardwareGitManagerApp().mainloop()


if __name__ == "__main__":
    main()
