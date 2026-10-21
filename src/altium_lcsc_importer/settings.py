from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
from pathlib import Path


@dataclass(frozen=True)
class LibraryTargets:
    schlib: str = ""
    pcblib: str = ""
    download_dir: str = ""
    updatedAt: str = ""


def load_library_targets(path: Path) -> LibraryTargets:
    if not path.exists():
        return LibraryTargets()
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return LibraryTargets()
    if not isinstance(payload, dict):
        return LibraryTargets()
    return LibraryTargets(
        schlib=str(payload.get("schlib") or ""),
        pcblib=str(payload.get("pcblib") or ""),
        download_dir=str(payload.get("download_dir") or ""),
        updatedAt=str(payload.get("updatedAt") or ""),
    )


def save_library_target(path: Path, kind: str, library_path: Path) -> LibraryTargets:
    expected_suffix = {"schlib": ".schlib", "pcblib": ".pcblib"}.get(kind)
    if expected_suffix is None:
        raise ValueError(f"Loại thư viện không hợp lệ: {kind}")
    value = str(library_path).strip()
    if not value:
        raise ValueError("Đường dẫn thư viện không được để trống")
    if Path(value).suffix.casefold() != expected_suffix:
        raise ValueError(f"Đường dẫn phải có đuôi {expected_suffix}")

    current = load_library_targets(path)
    values = {
        "schlib": current.schlib,
        "pcblib": current.pcblib,
        "download_dir": current.download_dir,
        "updatedAt": datetime.now().astimezone().isoformat(),
    }
    values[kind] = value
    saved = LibraryTargets(**values)

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(asdict(saved), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return saved


def save_download_directory(path: Path, directory: Path) -> LibraryTargets:
    value = str(directory).strip()
    if not value:
        raise ValueError("Thư mục tải về không được để trống")

    current = load_library_targets(path)
    saved = LibraryTargets(
        schlib=current.schlib,
        pcblib=current.pcblib,
        download_dir=value,
        updatedAt=datetime.now().astimezone().isoformat(),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(asdict(saved), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return saved
