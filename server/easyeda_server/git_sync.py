from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import threading

from .config import Settings
from .jobs import ImportRequest


class GitSyncError(RuntimeError):
    """Safe, user-facing Git synchronization error."""


class LibraryGitSync:
    def __init__(self, settings: Settings, importer) -> None:
        self.settings = settings
        self.importer = importer
        self.lock = threading.Lock()

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        result = subprocess.run(
            ["git", *args],
            cwd=self.settings.library_repo,
            env=env,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        if check and result.returncode != 0:
            detail = (result.stderr or result.stdout or "Git command failed").strip()
            # Do not echo a remote URL because it may contain credentials.
            if "http" in detail or "@" in detail:
                detail = "GitHub từ chối thao tác. Kiểm tra deploy key, remote và quyền ghi."
            raise GitSyncError(detail[:1000])
        return result

    def _target_paths(self) -> list[Path]:
        return [
            self.settings.schlib_relative,
            self.settings.pcblib_relative,
            self.settings.catalog_relative,
        ]

    def _validate_checkout(self) -> None:
        branch = self._git("branch", "--show-current").stdout.strip()
        if branch != self.settings.git_branch:
            raise GitSyncError(
                f"Repo server đang ở nhánh '{branch}', cần chuyển sang '{self.settings.git_branch}'."
            )
        if self.settings.require_ssh_remote:
            remote_url = self._git("remote", "get-url", self.settings.git_remote).stdout.strip()
            if not (
                remote_url.startswith("ssh://")
                or re.match(r"^[^/@:]+@[^/:]+:", remote_url)
            ):
                raise GitSyncError(
                    "Remote phải dùng SSH deploy key; HTTPS/token remote không được chấp nhận."
                )

    def import_and_push(self, request: ImportRequest) -> tuple[str, str]:
        with self.lock:
            self._validate_checkout()
            dirty = self._git("status", "--porcelain", "--untracked-files=normal").stdout.strip()
            if dirty:
                raise GitSyncError(
                    "Repo thư viện trên server đang có thay đổi chưa commit; hãy xử lý trước khi import."
                )

            self._git("pull", "--ff-only", self.settings.git_remote, self.settings.git_branch)
            result = self.importer.import_part(
                request.lcsc,
                self.settings.library_path(self.settings.schlib_relative),
                self.settings.library_path(self.settings.pcblib_relative),
                self.settings.library_path(self.settings.catalog_relative),
                duplicate_mode=request.duplicate_mode,
                include_3d=request.include_3d,
                backup_existing=False,
            )
            if result.status != "imported":
                return result.message, ""

            path_args = [path.as_posix() for path in self._target_paths()]
            self._git("add", "--", *path_args)
            staged = self._git("diff", "--cached", "--quiet", check=False)
            if staged.returncode == 0:
                return result.message + "; không có thay đổi mới để commit", ""
            if staged.returncode != 1:
                raise GitSyncError("Không thể kiểm tra thay đổi đã stage")

            self._git(
                "-c",
                f"user.name={self.settings.git_author_name}",
                "-c",
                f"user.email={self.settings.git_author_email}",
                "commit",
                "-m",
                f"Import EasyEDA component {request.lcsc}",
            )
            commit_sha = self._git("rev-parse", "HEAD").stdout.strip()
            self._git("push", self.settings.git_remote, f"HEAD:{self.settings.git_branch}")
            return result.message + "; đã đồng bộ GitHub", commit_sha
