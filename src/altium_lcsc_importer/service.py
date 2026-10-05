from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile

from altium_monkey import AltiumPcbLib, AltiumSchLib

from .catalog import find_catalog_entry, update_catalog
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

        if duplicate_mode == "skip" and (symbol_exists or footprint_exists or catalog_entry):
            where = []
            if symbol_exists:
                where.append("SchLib")
            if footprint_exists:
                where.append("PcbLib")
            if catalog_entry:
                where.append("Excel")
            return ImportResult(
                part=None,
                status="skipped",
                message=f"{lcsc} đã tồn tại trong {', '.join(where)}",
                backups=[],
            )

        suffix = ""
        if duplicate_mode == "rename" and (symbol_exists or footprint_exists):
            index = 2
            while schlib.get_symbol(f"{base_symbol}_{index}") or (
                base_footprint and pcblib.find_footprint(f"{base_footprint}_{index}")
            ):
                index += 1
            suffix = f"_{index}"

        converter = EasyEdaConverter(self.api.download_step)
        part = converter.convert(
            payload,
            schlib,
            pcblib,
            str(pcblib_path),
            name_suffix=suffix,
            include_3d=include_3d,
        )

        temp_dir = Path(tempfile.mkdtemp(prefix="altium_lcsc_", dir=schlib_path.parent))
        temp_sch = temp_dir / schlib_path.name
        temp_pcb = temp_dir / pcblib_path.name
        backups: list[Path] = []
        try:
            schlib.save(temp_sch)
            pcblib.save(temp_pcb)
            # Re-open before replacing the user's files; this catches serializer corruption early.
            AltiumSchLib(temp_sch)
            AltiumPcbLib(temp_pcb)

            if backup_existing:
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                for destination in (schlib_path, pcblib_path):
                    if destination.exists():
                        backup = destination.with_name(f"{destination.name}.{stamp}.bak")
                        shutil.copy2(destination, backup)
                        backups.append(backup)
            os.replace(temp_sch, schlib_path)
            os.replace(temp_pcb, pcblib_path)
            update_catalog(catalog_path, part, schlib_path, pcblib_path)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        return ImportResult(
            part=part,
            status="imported",
            message=f"Đã import {part.lcsc} / {part.mpn}",
            backups=backups,
        )

