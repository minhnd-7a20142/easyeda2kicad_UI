from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re


class ConfigurationError(RuntimeError):
    """Raised when server configuration is missing or unsafe."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigurationError(f"Thiếu biến môi trường bắt buộc: {name}")
    return value


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _safe_relative(name: str, default: str) -> Path:
    raw = os.environ.get(name, default).strip().replace("\\", "/")
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ConfigurationError(f"{name} phải là đường dẫn tương đối nằm trong repo thư viện")
    return path


@dataclass(frozen=True)
class Settings:
    secret_key: str
    username: str
    password_hash: str
    library_repo: Path
    schlib_relative: Path
    pcblib_relative: Path
    catalog_relative: Path
    data_dir: Path
    git_remote: str
    git_branch: str
    git_author_name: str
    git_author_email: str
    cookie_secure: bool
    source_code_url: str
    trusted_hosts: tuple[str, ...]
    require_ssh_remote: bool

    @classmethod
    def from_environment(cls) -> "Settings":
        repo = Path(_required("LIBRARY_REPO_PATH")).expanduser().resolve()
        data_dir = Path(os.environ.get("SERVER_DATA_DIR", "./server/data")).expanduser().resolve()
        return cls(
            secret_key=_required("APP_SECRET_KEY"),
            username=os.environ.get("APP_USERNAME", "admin").strip() or "admin",
            password_hash=_required("APP_PASSWORD_HASH"),
            library_repo=repo,
            schlib_relative=_safe_relative("LIBRARY_SCHLIB", "Altium/Library.SchLib"),
            pcblib_relative=_safe_relative("LIBRARY_PCBLIB", "Altium/Library.PcbLib"),
            catalog_relative=_safe_relative("LIBRARY_CATALOG", "Altium/Library_Catalog.xlsx"),
            data_dir=data_dir,
            git_remote=os.environ.get("GIT_REMOTE", "origin").strip() or "origin",
            git_branch=os.environ.get("GIT_BRANCH", "main").strip() or "main",
            git_author_name=os.environ.get("GIT_AUTHOR_NAME", "EasyEDA Loader Bot").strip(),
            git_author_email=os.environ.get(
                "GIT_AUTHOR_EMAIL", "easyeda-loader-bot@users.noreply.github.com"
            ).strip(),
            cookie_secure=_bool("COOKIE_SECURE", True),
            source_code_url=_required("SOURCE_CODE_URL"),
            trusted_hosts=tuple(
                host.strip()
                for host in _required("APP_TRUSTED_HOSTS").split(",")
                if host.strip()
            ),
            require_ssh_remote=_bool("REQUIRE_SSH_REMOTE", True),
        )

    def validate(self) -> None:
        if len(self.secret_key) < 32:
            raise ConfigurationError("APP_SECRET_KEY phải có ít nhất 32 ký tự ngẫu nhiên")
        if not self.password_hash.startswith(("scrypt:", "pbkdf2:")):
            raise ConfigurationError("APP_PASSWORD_HASH phải được tạo bằng tools/hash_password.py")
        if not self.library_repo.is_dir() or not (self.library_repo / ".git").exists():
            raise ConfigurationError("LIBRARY_REPO_PATH phải trỏ tới một Git working tree đã clone")
        expected_suffixes = {
            self.schlib_relative: ".schlib",
            self.pcblib_relative: ".pcblib",
            self.catalog_relative: ".xlsx",
        }
        if len(expected_suffixes) != 3 or any(
            path.suffix.lower() != suffix for path, suffix in expected_suffixes.items()
        ):
            raise ConfigurationError("Đường dẫn SchLib, PcbLib và catalog phải đúng loại file")
        if not self.git_remote.replace("-", "").replace("_", "").isalnum():
            raise ConfigurationError("GIT_REMOTE không hợp lệ")
        if not self.source_code_url.startswith("https://"):
            raise ConfigurationError("SOURCE_CODE_URL phải là URL HTTPS cho source đang chạy")
        if not self.trusted_hosts or any(
            host == "*" or not re.fullmatch(r"[A-Za-z0-9.*:-]+", host)
            for host in self.trusted_hosts
        ):
            raise ConfigurationError("APP_TRUSTED_HOSTS phải liệt kê hostname cụ thể")
        valid_branch = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", self.git_branch)
        if (
            not valid_branch
            or ".." in self.git_branch
            or "@{" in self.git_branch
            or self.git_branch.endswith((".", "/"))
        ):
            raise ConfigurationError("GIT_BRANCH không hợp lệ")
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def library_path(self, relative: Path) -> Path:
        candidate = (self.library_repo / relative).resolve()
        try:
            candidate.relative_to(self.library_repo)
        except ValueError as exc:
            raise ConfigurationError("Đường dẫn thư viện nằm ngoài repo") from exc
        return candidate
