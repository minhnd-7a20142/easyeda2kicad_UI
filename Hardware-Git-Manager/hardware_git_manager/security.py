from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import subprocess


MAX_TEXT_SCAN_BYTES = 2 * 1024 * 1024
MAX_FINDINGS = 100

SAFE_TEMPLATE_NAMES = {
    ".env.example",
    ".env.sample",
    ".env.template",
    "credentials.example.json",
    "secrets.example.json",
}

SENSITIVE_EXACT_NAMES = {
    ".env",
    ".npmrc",
    ".pypirc",
    "credentials",
    "credentials.json",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "id_rsa",
    "secrets.json",
}

SENSITIVE_SUFFIXES = {".key", ".kdbx", ".p12", ".pem", ".pfx"}

SECRET_PATTERNS = (
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    (
        "Secret-like assignment",
        re.compile(
            r"(?im)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|passwd|secret)"
            r"\s*[:=]\s*[\"']?([^\s\"';,]{8,})"
        ),
    ),
)

EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
WINDOWS_PROFILE_PATTERN = re.compile(r"(?i)\b[A-Z]:\\Users\\(?!<|%USERNAME%|Public\\)[^\\\r\n]+")
UNIX_PROFILE_PATTERN = re.compile(r"(?i)(?<![\w/])/(?:Users|home)/(?!<)[^/\s]+")
WINDOWS_ABSOLUTE_PATTERN = re.compile(r"(?i)\b[A-Z]:\\[^\r\n\"']+")

PLACEHOLDER_MARKERS = {
    "changeme",
    "change-me",
    "dummy",
    "example",
    "fake",
    "placeholder",
    "redacted",
    "replace_me",
    "replace-me",
    "your_",
    "your-",
    "xxxx",
}


@dataclass(frozen=True)
class SafetyFinding:
    category: str
    path: str
    message: str
    blocking: bool = True


@dataclass
class SafetyReport:
    root: Path
    public: bool
    scanned_files: int = 0
    findings: list[SafetyFinding] = field(default_factory=list)

    @property
    def blockers(self) -> list[SafetyFinding]:
        return [item for item in self.findings if item.blocking]

    @property
    def warnings(self) -> list[SafetyFinding]:
        return [item for item in self.findings if not item.blocking]

    @property
    def safe_to_commit(self) -> bool:
        return not self.blockers

    def format(self) -> str:
        visibility = "PUBLIC" if self.public else "PRIVATE/không xác định"
        lines = [
            f"Kiểm tra an toàn ({visibility}): {self.scanned_files} file.",
            f"Chặn: {len(self.blockers)} | Cảnh báo: {len(self.warnings)}",
        ]
        for item in self.findings:
            level = "CHẶN" if item.blocking else "CẢNH BÁO"
            lines.append(f"[{level}] {item.path}: {item.message}")
        return "\n".join(lines)


class SafetyError(RuntimeError):
    def __init__(self, report: SafetyReport):
        self.report = report
        super().__init__(
            report.format()
            + "\n\nHãy xóa dữ liệu nhạy cảm hoặc thêm đúng file sinh tự động vào .gitignore rồi thử lại."
        )


def redact_text(text: str) -> str:
    """Remove common credentials from command output before it reaches the UI."""
    value = text
    value = re.sub(r"(?i)(https?://)([^/\s@]+)@", r"\1***@", value)
    value = re.sub(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b", "github_token_****", value)
    value = re.sub(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b", "github_pat_****", value)
    value = re.sub(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "AWS_KEY_****", value)
    return value


def validate_repository_name(name: str) -> str:
    value = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", value):
        raise ValueError(
            "Tên repository chỉ được chứa chữ, số, dấu chấm, gạch dưới và gạch ngang; "
            "phải bắt đầu bằng chữ hoặc số."
        )
    if value.lower().endswith(".git") or value in {".", ".."}:
        raise ValueError("Tên repository không hợp lệ.")
    return value


def validate_github_repository(value: str) -> str:
    repository = value.strip()
    owner_repo = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
    if re.fullmatch(owner_repo, repository):
        return repository
    if re.fullmatch(rf"https://github\.com/{owner_repo}(?:\.git)?", repository, re.IGNORECASE):
        return repository
    if re.fullmatch(rf"git@github\.com:{owner_repo}(?:\.git)?", repository, re.IGNORECASE):
        return repository
    raise ValueError("Repository phải có dạng OWNER/REPO hoặc URL GitHub HTTPS/SSH hợp lệ.")


def _git_candidate_files(root: Path) -> list[Path] | None:
    if not (root / ".git").exists() or not shutil.which("git"):
        return None
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode:
        return None
    paths: list[Path] = []
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        relative = raw.decode("utf-8", errors="surrogateescape")
        candidate = root / relative
        if candidate.is_file():
            paths.append(candidate)
    return paths


def _walk_candidate_files(root: Path) -> list[Path]:
    skipped = {
        ".build-venv",
        ".git",
        ".tools",
        ".venv",
        "__pycache__",
        "__Previews",
        "build",
        "dist",
        "History",
        "node_modules",
        "release",
        "venv",
    }
    paths: list[Path] = []
    for current, directories, files in os.walk(root):
        directories[:] = [name for name in directories if name not in skipped]
        current_path = Path(current)
        for name in files:
            paths.append(current_path / name)
    return paths


def _candidate_files(root: Path) -> list[Path]:
    git_files = _git_candidate_files(root)
    return git_files if git_files is not None else _walk_candidate_files(root)


def _is_sensitive_filename(path: Path) -> bool:
    name = path.name.lower()
    if name in SAFE_TEMPLATE_NAMES:
        return False
    if name in SENSITIVE_EXACT_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES:
        return True
    return name.startswith(".env.")


def _is_placeholder_secret(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def _read_text_candidate(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_TEXT_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _relative_display(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _append(report: SafetyReport, finding: SafetyFinding) -> None:
    if len(report.findings) < MAX_FINDINGS:
        report.findings.append(finding)


def _scan_commit_emails(root: Path, report: SafetyReport) -> None:
    if not report.public or not (root / ".git").exists() or not shutil.which("git"):
        return
    result = subprocess.run(
        ["git", "log", "--all", "--format=%ae"],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    history_emails = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    configured = subprocess.run(
        ["git", "config", "--get", "user.email"],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    email_sources = [(email, "Git history") for email in sorted(history_emails)]
    if configured and configured not in history_emails:
        email_sources.append((configured, "Git config"))

    for email, source in email_sources:
        if not email.lower().endswith("@users.noreply.github.com"):
            masked = re.sub(r"(^.).*(@.*$)", r"\1***\2", email)
            _append(
                report,
                SafetyFinding(
                    "commit-email",
                    source,
                    f"Email Git không phải GitHub noreply: {masked}",
                    True,
                ),
            )


def scan_project_safety(root: Path, public: bool = False) -> SafetyReport:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Không tìm thấy thư mục project: {root}")

    report = SafetyReport(root=root, public=public)
    for path in _candidate_files(root):
        if len(report.findings) >= MAX_FINDINGS:
            break
        report.scanned_files += 1
        relative = _relative_display(path, root)

        if _is_sensitive_filename(path):
            _append(
                report,
                SafetyFinding("sensitive-file", relative, "Tên hoặc phần mở rộng thường chứa credentials.", True),
            )
            continue

        text = _read_text_candidate(path)
        if text is None:
            continue

        for label, pattern in SECRET_PATTERNS:
            match = pattern.search(text)
            if not match:
                continue
            if label == "Secret-like assignment" and match.lastindex and _is_placeholder_secret(match.group(1)):
                continue
            _append(report, SafetyFinding("secret", relative, f"Phát hiện mẫu {label}.", True))
            break

        if not public:
            continue

        email_match = EMAIL_PATTERN.search(text)
        if email_match and not email_match.group(0).lower().endswith("@users.noreply.github.com"):
            masked = re.sub(r"(^.).*(@.*$)", r"\1***\2", email_match.group(0))
            _append(
                report,
                SafetyFinding("email", relative, f"Có địa chỉ email có thể là thông tin cá nhân: {masked}", True),
            )

        if WINDOWS_PROFILE_PATTERN.search(text) or UNIX_PROFILE_PATTERN.search(text):
            _append(
                report,
                SafetyFinding("personal-path", relative, "Có đường dẫn thư mục người dùng trên máy cá nhân.", True),
            )
        elif WINDOWS_ABSOLUTE_PATTERN.search(text):
            _append(
                report,
                SafetyFinding("absolute-path", relative, "Có đường dẫn tuyệt đối phụ thuộc máy; cần kiểm tra trước khi public.", True),
            )

    _scan_commit_emails(root, report)
    return report
