from __future__ import annotations

from dataclasses import dataclass, field
import fnmatch
from pathlib import Path
import re
import shutil
import subprocess
from typing import Iterable

from .security import (
    SafetyError,
    redact_text,
    scan_project_safety,
    validate_github_repository,
    validate_repository_name,
)


ALTIUM_SOURCE_EXTENSIONS = {
    ".prjpcb",
    ".schdoc",
    ".pcbdoc",
    ".schlib",
    ".pcblib",
    ".intlib",
    ".libpkg",
    ".outjob",
    ".bomdoc",
    ".draftsmandoc",
}

DEFAULT_GITIGNORE = """# Hardware Git Manager - generated files
History/
__Previews/
Project Logs for */
Project Outputs for */
*.PrjPcbStructure
*.LOG
*.log
*.bak
*.autosave
import-errors.log

# Local credentials and machine-specific data
.env
.env.*
!.env.example
!.env.sample
!.env.template
*.key
*.pem
*.p12
*.pfx
credentials.json
secrets.json
"""

MANAGED_IGNORE_START = "# >>> Hardware Git Manager managed ignore >>>"
MANAGED_IGNORE_END = "# <<< Hardware Git Manager managed ignore <<<"

SKIP_DIRECTORIES = {".git", ".svn", "History", "__Previews"}
DOCUMENT_PATH_PATTERN = re.compile(r"^DocumentPath=(.+)$", re.IGNORECASE)


class CommandError(RuntimeError):
    def __init__(self, command: Iterable[str], returncode: int, output: str):
        self.command = tuple(redact_text(str(item)) for item in command)
        self.returncode = returncode
        self.output = redact_text(output)
        super().__init__(f"Lệnh thất bại ({returncode}): {' '.join(self.command)}\n{self.output}".strip())


class DubiousOwnershipError(RuntimeError):
    def __init__(self, repository: Path, output: str):
        self.repository = repository.resolve()
        self.output = redact_text(output)
        super().__init__(
            "Git từ chối repository vì chủ sở hữu Windows khác tài khoản hiện tại.\n\n"
            f"Repository: {self.repository}\n\n"
            "Chỉ tiếp tục nếu bạn tin cậy nội dung trong đúng thư mục này."
        )


@dataclass(frozen=True)
class ExternalReference:
    project_file: Path
    configured_path: str
    resolved_path: Path
    exists: bool


@dataclass(frozen=True)
class LargeFile:
    path: Path
    size: int

    @property
    def size_mib(self) -> float:
        return self.size / (1024 * 1024)

    @property
    def blocked_by_github(self) -> bool:
        return self.size > 100 * 1024 * 1024


@dataclass
class ProjectReport:
    root: Path
    project_files: list[Path] = field(default_factory=list)
    design_files: list[Path] = field(default_factory=list)
    external_references: list[ExternalReference] = field(default_factory=list)
    large_files: list[LargeFile] = field(default_factory=list)
    file_count: int = 0
    total_size: int = 0


@dataclass(frozen=True)
class IgnoreEntry:
    name: str
    relative_path: str
    is_directory: bool
    exists: bool

    @property
    def rule(self) -> str:
        suffix = "/" if self.is_directory else ""
        return "/" + self.relative_path.replace("\\", "/").strip("/") + suffix


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _walk_files(root: Path):
    for current, directories, files in __import__("os").walk(root):
        directories[:] = [name for name in directories if name not in SKIP_DIRECTORIES]
        current_path = Path(current)
        for name in files:
            yield current_path / name


def parse_altium_references(project_file: Path, project_root: Path) -> list[ExternalReference]:
    references: list[ExternalReference] = []
    text = project_file.read_text(encoding="utf-8-sig", errors="replace")
    for line in text.splitlines():
        match = DOCUMENT_PATH_PATTERN.match(line.strip())
        if not match:
            continue
        configured = match.group(1).strip()
        resolved = (project_file.parent / configured).resolve(strict=False)
        if not _is_inside(resolved, project_root):
            references.append(
                ExternalReference(
                    project_file=project_file,
                    configured_path=configured,
                    resolved_path=resolved,
                    exists=resolved.exists(),
                )
            )
    return references


def scan_project(root: Path, warning_size_mib: int = 50) -> ProjectReport:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Không tìm thấy thư mục project: {root}")

    report = ProjectReport(root=root)
    warning_bytes = warning_size_mib * 1024 * 1024
    for path in _walk_files(root):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        report.file_count += 1
        report.total_size += size
        if path.suffix.lower() in ALTIUM_SOURCE_EXTENSIONS:
            report.design_files.append(path)
        if path.suffix.lower() == ".prjpcb":
            report.project_files.append(path)
        if size >= warning_bytes:
            report.large_files.append(LargeFile(path=path, size=size))

    for project_file in report.project_files:
        report.external_references.extend(parse_altium_references(project_file, root))

    report.project_files.sort()
    report.design_files.sort()
    unique_references = {}
    for item in report.external_references:
        unique_references.setdefault(str(item.resolved_path).lower(), item)
    report.external_references = sorted(
        unique_references.values(), key=lambda item: str(item.resolved_path).lower()
    )
    report.large_files.sort(key=lambda item: item.size, reverse=True)
    return report


def merge_gitignore(root: Path, template: str = DEFAULT_GITIGNORE) -> Path:
    ignore_path = root / ".gitignore"
    existing = ignore_path.read_text(encoding="utf-8-sig", errors="replace") if ignore_path.exists() else ""
    existing_lines = {line.strip() for line in existing.splitlines()}
    additions = [line for line in template.splitlines() if line.strip() and line.strip() not in existing_lines]
    if additions:
        separator = "" if not existing or existing.endswith("\n") else "\n"
        block = "\n".join(additions) + "\n"
        ignore_path.write_text(existing + separator + block, encoding="utf-8")
    return ignore_path


def discover_ignore_entries(root: Path) -> list[IgnoreEntry]:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Không tìm thấy thư mục project: {root}")

    entries: dict[str, IgnoreEntry] = {}
    for path in root.iterdir():
        if path.name in {".git", ".hardware-git-manager"}:
            continue
        relative = path.name
        entries[relative.lower()] = IgnoreEntry(
            name=path.name,
            relative_path=relative,
            is_directory=path.is_dir(),
            exists=True,
        )

    virtual_entries = (
        IgnoreEntry("History", "History", True, (root / "History").exists()),
        IgnoreEntry("__Previews", "__Previews", True, (root / "__Previews").exists()),
        IgnoreEntry("import-errors.log", "import-errors.log", False, (root / "import-errors.log").exists()),
    )
    for entry in virtual_entries:
        entries.setdefault(entry.relative_path.lower(), entry)

    return sorted(entries.values(), key=lambda item: (not item.is_directory, item.name.lower()))


def _active_ignore_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _basic_ignore_match(relative_path: str, is_directory: bool, rules: list[str]) -> bool:
    relative = relative_path.replace("\\", "/").strip("/")
    candidates = {relative, "/" + relative}
    if is_directory:
        candidates.update({relative + "/", "/" + relative + "/"})
    ignored = False
    for raw_rule in rules:
        negative = raw_rule.startswith("!")
        rule = raw_rule[1:] if negative else raw_rule
        normalized = rule.replace("\\", "/")
        stripped = normalized.strip("/")
        matched = any(
            fnmatch.fnmatchcase(candidate.lower(), normalized.lower())
            or fnmatch.fnmatchcase(candidate.strip("/").lower(), stripped.lower())
            for candidate in candidates
        )
        if matched:
            ignored = not negative
    return ignored


def get_ignore_states(root: Path, entries: list[IgnoreEntry]) -> dict[str, bool]:
    root = root.expanduser().resolve()
    ignore_path = root / ".gitignore"
    text = ignore_path.read_text(encoding="utf-8-sig", errors="replace") if ignore_path.exists() else ""
    rules = _active_ignore_lines(text)
    states: dict[str, bool] = {}
    is_repo = (root / ".git").exists() and shutil.which("git")
    for entry in entries:
        if is_repo:
            result = subprocess.run(
                ["git", "check-ignore", "--no-index", "-q", "--", entry.relative_path],
                cwd=str(root),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            states[entry.relative_path] = result.returncode == 0
        else:
            states[entry.relative_path] = _basic_ignore_match(
                entry.relative_path, entry.is_directory, rules
            )
    return states


def update_managed_gitignore(
    root: Path,
    entries: list[IgnoreEntry],
    selected_paths: set[str],
) -> Path:
    root = root.expanduser().resolve()
    ignore_path = root / ".gitignore"
    original = ignore_path.read_text(encoding="utf-8-sig", errors="replace") if ignore_path.exists() else ""
    default_rules = {
        line.strip().lower()
        for line in DEFAULT_GITIGNORE.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    entry_rules: set[str] = set()
    for entry in entries:
        entry_rules.add(entry.rule.lower())
        entry_rules.add(("!" + entry.rule).lower())
        if entry.is_directory:
            entry_rules.add(("!" + entry.rule + "**").lower())

    preserved: list[str] = []
    in_managed_block = False
    for line in original.splitlines():
        stripped = line.strip()
        if stripped == MANAGED_IGNORE_START:
            in_managed_block = True
            continue
        if stripped == MANAGED_IGNORE_END:
            in_managed_block = False
            continue
        if in_managed_block:
            continue
        lowered = stripped.lower()
        if lowered in default_rules or lowered in entry_rules:
            continue
        preserved.append(line)

    while preserved and not preserved[-1].strip():
        preserved.pop()

    base_rules = _active_ignore_lines("\n".join(preserved))
    managed_lines = [MANAGED_IGNORE_START]
    for entry in entries:
        if entry.relative_path in selected_paths:
            managed_lines.append(entry.rule)
        elif _basic_ignore_match(entry.relative_path, entry.is_directory, base_rules):
            # Override a broader user rule such as *.log without deleting it.
            managed_lines.append("!" + entry.rule)
            if entry.is_directory:
                managed_lines.append("!" + entry.rule + "**")
    managed_lines.append(MANAGED_IGNORE_END)

    output_lines = preserved
    if output_lines:
        output_lines.append("")
    output_lines.extend(managed_lines)
    ignore_path.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    return ignore_path


def run_command(
    command: list[str],
    cwd: Path | None = None,
    check: bool = True,
    timeout: float | None = None,
) -> str:
    startupinfo = None
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=startupinfo,
            shell=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Lệnh hết thời gian chờ: {redact_text(' '.join(command))}") from exc
    output = redact_text(result.stdout.strip())
    if check and result.returncode:
        raise CommandError(command, result.returncode, output)
    return output


class GitHubProjectManager:
    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()
        if not self.root.is_dir():
            raise ValueError(f"Không tìm thấy thư mục: {self.root}")
        if not shutil.which("git"):
            raise RuntimeError("Chưa cài Git hoặc git.exe không có trong PATH.")

    @property
    def is_repository(self) -> bool:
        return (self.root / ".git").exists()

    def git(self, *arguments: str, check: bool = True) -> str:
        command = ["git", *arguments]
        try:
            output = run_command(command, cwd=self.root, check=check)
            if "dubious ownership" in output.lower():
                raise DubiousOwnershipError(self.root, output)
            return output
        except CommandError as exc:
            if "dubious ownership" not in exc.output.lower():
                raise
            raise DubiousOwnershipError(self.root, exc.output) from exc

    def trust_selected_repository(self) -> str:
        """Trust only the explicitly selected repository, never a wildcard path."""
        selected = str(self.root)
        configured = run_command(
            ["git", "config", "--global", "--get-all", "safe.directory"],
            check=False,
        ).splitlines()
        normalized = {str(Path(value).resolve()).lower() for value in configured if value.strip() and value != "*"}
        if str(self.root).lower() in normalized or "*" in configured:
            return f"Repository đã được đánh dấu an toàn: {selected}"
        run_command(
            ["git", "config", "--global", "--add", "safe.directory", selected],
            check=True,
        )
        return f"Đã thêm safe.directory cho đúng project đã chọn: {selected}"

    def gh(self, *arguments: str, check: bool = True, timeout: float | None = None) -> str:
        if not shutil.which("gh"):
            raise RuntimeError("Chưa cài GitHub CLI (gh).")
        return run_command(["gh", *arguments], cwd=self.root, check=check, timeout=timeout)

    def auth_status(self) -> str:
        return self.gh("auth", "status", timeout=30)

    @staticmethod
    def active_github_account() -> str | None:
        if not shutil.which("gh"):
            return None
        try:
            output = run_command(
                ["gh", "api", "user", "--jq", ".login"],
                check=False,
                timeout=15,
            ).strip()
        except RuntimeError:
            return None
        if not output or output.lower().startswith(("error", "http", "failed", "gh:")):
            return None
        if "not logged" in output.lower() or "token" in output.lower():
            return None
        return output.splitlines()[-1].strip()

    def initialize(self) -> str:
        if self.is_repository:
            return "Repository Git đã tồn tại."
        return self.git("init")

    def status(self) -> str:
        if not self.is_repository:
            return "Chưa khởi tạo Git."
        branch = self.git("branch", "--show-current", check=False) or "(chưa có commit)"
        remote = self.git("remote", "-v", check=False) or "(chưa có remote)"
        changes = self.git("status", "--short", check=False) or "Working tree clean"
        return f"Branch: {branch}\nRemote:\n{remote}\n\nThay đổi:\n{changes}"

    def repository_visibility(self) -> str:
        if not self.is_repository or not shutil.which("gh"):
            return "UNKNOWN"
        output = self.gh(
            "repo", "view", "--json", "visibility", "--jq", ".visibility", check=False, timeout=30
        )
        value = output.strip().upper()
        return value if value in {"PRIVATE", "PUBLIC", "INTERNAL"} else "UNKNOWN"

    def _ensure_safe_for_commit(self, public: bool) -> str:
        report = scan_project_safety(self.root, public=public)
        if not report.safe_to_commit:
            raise SafetyError(report)
        return report.format()

    def commit(self, message: str, public: bool = False) -> str:
        message = message.strip()
        if not message:
            raise ValueError("Nội dung commit không được để trống.")
        self.initialize()
        safety_output = self._ensure_safe_for_commit(public=public)
        self.git("add", "-A")
        # git diff --quiet produces no output; inspect its status separately.
        probe = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=str(self.root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        if probe.returncode == 0:
            return f"{safety_output}\nKhông có thay đổi mới để commit."
        if probe.returncode not in (0, 1):
            raise RuntimeError("Không thể kiểm tra thay đổi đã stage.")
        return f"{safety_output}\n{self.git('commit', '-m', message)}"

    def create_repository(self, repository_name: str, commit_message: str, visibility: str = "private") -> str:
        repository_name = validate_repository_name(repository_name)
        visibility = visibility.strip().lower()
        if visibility not in {"private", "public"}:
            raise ValueError("Visibility chỉ được là private hoặc public.")
        self.auth_status()
        remotes = self.git("remote", check=False).splitlines()
        effective_public = visibility == "public"
        if "origin" in remotes:
            # The existing repository controls its own visibility; fail closed if
            # GitHub cannot confirm that it is private.
            effective_public = self.repository_visibility() != "PRIVATE"
        commit_output = self.commit(commit_message, public=effective_public)
        self.git("branch", "-M", "main")
        if "origin" in remotes:
            push_output = self.git("push", "-u", "origin", "HEAD")
            return f"{commit_output}\n{push_output}"
        create_output = self.gh(
            "repo", "create", repository_name, f"--{visibility}", "--source=.", "--remote=origin", "--push"
        )
        return f"{commit_output}\n{create_output}"

    def commit_and_push(self, message: str) -> str:
        visibility = self.repository_visibility()
        commit_output = self.commit(message, public=visibility != "PRIVATE")
        if "Không có thay đổi" in commit_output:
            return commit_output
        push_output = self.git("push", "-u", "origin", "HEAD")
        return f"{commit_output}\n{push_output}"

    def pull(self) -> str:
        if not self.is_repository:
            raise RuntimeError("Thư mục chưa phải repository Git.")
        return self.git("pull", "--ff-only")

    @staticmethod
    def clone(repository: str, destination_parent: Path) -> str:
        repository = validate_github_repository(repository)
        destination_parent = destination_parent.expanduser().resolve()
        destination_parent.mkdir(parents=True, exist_ok=True)
        if not shutil.which("gh"):
            raise RuntimeError("Chưa cài GitHub CLI (gh).")
        return run_command(["gh", "repo", "clone", repository], cwd=destination_parent)
