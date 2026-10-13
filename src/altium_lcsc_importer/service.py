from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile

from altium_monkey import AltiumPcbLib, AltiumSchLib

from .catalog import (
    create_catalog_from_schlib,
    export_catalog_to_excel,
    find_catalog_entry,
    list_catalog_entries,
    update_catalog,
)
from .converter import ConvertedPart, EasyEdaConverter
from .easyeda_api import EasyEdaApi, SearchResult


@dataclass
class ImportResult:
    part: ConvertedPart | None
    status: str
    message: str
    backups: list[Path]


class LibraryImporter:
    def __init__(self, api: EasyEdaApi | None = None) -> None:
        self.api = api or EasyEdaApi()

    def search(self, query: str) -> list[SearchResult]:
        return self.api.search(query)

    def catalog_lookup(self, catalog: Path, query: str):
        return find_catalog_entry(catalog, query)

    def catalog_entries(self, catalog: Path) -> list[dict]:
        return list_catalog_entries(catalog)

    def export_catalog(self, catalog: Path, destination: Path) -> None:
        export_catalog_to_excel(catalog, destination)

    def create_catalog(self, catalog: Path, schlib: Path, pcblib: Path) -> int:
        return create_catalog_from_schlib(catalog, schlib, pcblib)

    def import_part(
        self,
        lcsc: str,
        schlib_path: Path,
        pcblib_path: Path,
        catalog_path: Path,
        *,
        duplicate_mode: str = "skip",
        include_3d: bool = True,
        backup_existing: bool = True,
    ) -> ImportResult:
        schlib_path = schlib_path.resolve()
        pcblib_path = pcblib_path.resolve()
        catalog_path = catalog_path.resolve()
        schlib_path.parent.mkdir(parents=True, exist_ok=True)
        pcblib_path.parent.mkdir(parents=True, exist_ok=True)

        payload = self.api.get_component(lcsc)
        params = payload["result"]["dataStr"]["head"].get("c_para", {})
        mpn = params.get("Manufacturer Part") or payload["result"].get("title") or lcsc
        base_symbol = mpn
        base_footprint = params.get("package") or payload["result"].get("packageDetail", {}).get("title")

        schlib = AltiumSchLib(schlib_path) if schlib_path.exists() else AltiumSchLib(show_comments_designators=True)
        pcblib = AltiumPcbLib(pcblib_path) if pcblib_path.exists() else AltiumPcbLib()
        symbol_exists = bool(schlib.get_symbol(base_symbol))
        footprint_exists = bool(base_footprint and pcblib.find_footprint(base_footprint))
        catalog_entry = find_catalog_entry(catalog_path, lcsc)

        if duplicate_mode == "skip" and symbol_exists and footprint_exists and catalog_entry:
            return ImportResult(
                part=None,
                status="skipped",
                message=f"{lcsc} đã đầy đủ trong SchLib, PcbLib và Catalog",
                backups=[],
            )

        suffix = ""
        include_symbol = True
        include_footprint = True
        if duplicate_mode == "rename" and (symbol_exists or footprint_exists):
            index = 2
            while schlib.get_symbol(f"{base_symbol}_{index}") or (
                base_footprint and pcblib.find_footprint(f"{base_footprint}_{index}")
            ):
                index += 1
            suffix = f"_{index}"
        elif duplicate_mode == "skip":
            include_symbol = not symbol_exists
            include_footprint = not footprint_exists

        converter = EasyEdaConverter(self.api.download_step)
        part = converter.convert(
            payload,
            schlib,
            pcblib,
            str(pcblib_path),
            name_suffix=suffix,
            include_3d=include_3d,
            include_symbol=include_symbol,
            include_footprint=include_footprint,
        )

        if not include_footprint and catalog_entry:
            part.model_name = str(catalog_entry.get("3D Model") or "")
            part.has_3d = bool(part.model_name)

        backups: list[Path] = []
        changed_libraries: list[str] = []
        if include_symbol or include_footprint:
            temp_dir = Path(tempfile.mkdtemp(prefix="altium_lcsc_", dir=schlib_path.parent))
            temp_sch = temp_dir / schlib_path.name
            temp_pcb = temp_dir / pcblib_path.name
            try:
                staged_files: list[tuple[Path, Path]] = []
                if include_symbol:
                    schlib.save(temp_sch)
                    AltiumSchLib(temp_sch)
                    staged_files.append((temp_sch, schlib_path))
                    changed_libraries.append("SchLib")
                if include_footprint:
                    pcblib.save(temp_pcb)
                    AltiumPcbLib(temp_pcb)
                    staged_files.append((temp_pcb, pcblib_path))
                    changed_libraries.append("PcbLib")

                if backup_existing:
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    for _staged, destination in staged_files:
                        if destination.exists():
                            backup = destination.with_name(f"{destination.name}.{stamp}.bak")
                            shutil.copy2(destination, backup)
                            backups.append(backup)
                for staged, destination in staged_files:
                    os.replace(staged, destination)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        update_catalog(catalog_path, part, schlib_path, pcblib_path)
        if not catalog_entry:
            changed_libraries.append("Catalog")

        if duplicate_mode == "skip" and changed_libraries:
            message = f"Đã bổ sung {part.lcsc} vào {', '.join(changed_libraries)}"
        else:
            message = f"Đã import {part.lcsc} / {part.mpn}"

        return ImportResult(
            part=part,
            status="imported",
            message=message,
            backups=backups,
        )

