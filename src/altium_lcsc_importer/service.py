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
from .compat import normalize_parameter_coords
from .converter import ConvertedPart, EasyEdaConverter
from .easyeda_api import EasyEdaApi, SearchResult


@dataclass
class ImportResult:
    part: ConvertedPart | None
    status: str
    message: str
    backups: list[Path]


@dataclass
class AssetDownloadResult:
    part: ConvertedPart
    kind: str
    path: Path
    status: str = "downloaded"

    @property
    def message(self) -> str:
        labels = {"symbol": "Symbol", "footprint": "Footprint", "3d": "3D"}
        return f"Đã tải {labels[self.kind]} của {self.part.lcsc} tới:\n{self.path}"


class LibraryImporter:
    converter_type = EasyEdaConverter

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

    def download_part_asset(
        self,
        lcsc: str,
        kind: str,
        destination: Path,
    ) -> AssetDownloadResult:
        suffixes = {"symbol": ".schlib", "footprint": ".pcblib", "3d": ".step"}
        expected_suffix = suffixes.get(kind)
        if expected_suffix is None:
            raise ValueError(f"Loại nội dung tải về không hợp lệ: {kind}")
        if destination.suffix.casefold() != expected_suffix:
            raise ValueError(f"File {kind} phải có đuôi {expected_suffix}")

        destination = destination.resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = self.api.get_component(lcsc)
        converter = self.converter_type(self.api.download_step)
        schlib = AltiumSchLib(show_comments_designators=True)
        pcblib = AltiumPcbLib()
        part = converter.convert(
            payload,
            schlib,
            pcblib,
            str(destination.with_suffix(".PcbLib")),
            include_symbol=kind == "symbol",
            include_footprint=kind == "footprint",
            include_3d=False,
        )

        temp_dir = Path(
            tempfile.mkdtemp(prefix=".easyeda_download_", dir=destination.parent)
        )
        temporary = temp_dir / destination.name
        try:
            if kind == "symbol":
                normalize_parameter_coords(schlib)
                schlib.save(temporary)
                AltiumSchLib(temporary)
            elif kind == "footprint":
                pcblib.save(temporary)
                AltiumPcbLib(temporary)
            else:
                model_name, model_data = converter.download_3d_model(payload)
                part.has_3d = True
                part.model_name = model_name
                temporary.write_bytes(model_data)
            os.replace(temporary, destination)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        return AssetDownloadResult(part=part, kind=kind, path=destination)

    def import_part(
        self,
        lcsc: str,
        schlib_path: Path,
        pcblib_path: Path,
        catalog_path: Path,
        *,
        duplicate_mode: str = "skip",
        include_symbol: bool = True,
        include_footprint: bool = True,
        include_3d: bool = True,
        backup_existing: bool = True,
    ) -> ImportResult:
        from .revision import stage, publish, ensure_idle

        paths = [Path(x).resolve() for x in (schlib_path, pcblib_path, catalog_path)]
        with stage(paths) as (copies, before):
            result = self._prepare(
                lcsc,
                *copies,
                duplicate_mode=duplicate_mode,
                include_symbol=include_symbol,
                include_footprint=include_footprint,
                include_3d=include_3d,
                backup_existing=False,
                targets=paths,
            )
            if result.status == "imported":
                if (
                    include_symbol
                    and include_footprint
                    and all(p.exists() for p in copies[:2])
                ):
                    from .audit import validate_pair

                    validate_pair(
                        AltiumSchLib(copies[0]),
                        AltiumPcbLib(copies[1]),
                        result.part.symbol_name,
                        result.part.footprint_name,
                    )
                ensure_idle(copies[2])
                saved = publish(
                    paths,
                    [q if q.exists() else None for q in copies],
                    before,
                    lcsc + " · " + result.part.mpn,
                )
                result.backups = saved if backup_existing else []
            return result

    def _prepare(
        self,
        lcsc: str,
        schlib_path: Path,
        pcblib_path: Path,
        catalog_path: Path,
        *,
        targets,
        duplicate_mode: str = "skip",
        include_symbol: bool = True,
        include_footprint: bool = True,
        include_3d: bool = True,
        backup_existing: bool = True,
    ) -> ImportResult:
        if not (include_symbol or include_footprint or include_3d):
            raise ValueError("Hãy chọn ít nhất một mục: Symbol, Footprint hoặc 3D")

        schlib_path = schlib_path.resolve()
        pcblib_path = pcblib_path.resolve()
        catalog_path = catalog_path.resolve()
        schlib_path.parent.mkdir(parents=True, exist_ok=True)
        pcblib_path.parent.mkdir(parents=True, exist_ok=True)

        payload = self.api.get_component(lcsc)
        params = payload["result"]["dataStr"]["head"].get("c_para", {})
        mpn = params.get("Manufacturer Part") or payload["result"].get("title") or lcsc
        base_symbol = mpn
        base_footprint = params.get("package") or payload["result"].get(
            "packageDetail", {}
        ).get("title")

        schlib = (
            AltiumSchLib(schlib_path)
            if schlib_path.exists()
            else AltiumSchLib(show_comments_designators=True)
        )
        pcblib = AltiumPcbLib(pcblib_path) if pcblib_path.exists() else AltiumPcbLib()
        symbol_exists = bool(schlib.get_symbol(base_symbol))
        footprint_exists = bool(
            base_footprint and pcblib.find_footprint(base_footprint)
        )
        catalog_entry = find_catalog_entry(catalog_path, lcsc)
        model_exists = bool(
            footprint_exists and catalog_entry and catalog_entry.get("3D Model")
        )

        requested_items_present = (
            (not include_symbol or symbol_exists)
            and (not include_footprint or footprint_exists)
            and (not include_3d or model_exists)
        )
        if duplicate_mode == "skip" and requested_items_present and catalog_entry:
            return ImportResult(
                part=None,
                status="skipped",
                message=f"{lcsc} đã có đầy đủ các nội dung được chọn",
                backups=[],
            )

        suffix = ""
        convert_symbol = include_symbol
        convert_footprint = include_footprint
        convert_3d = include_3d
        add_3d_to_existing = False
        selected_item_exists = (include_symbol and symbol_exists) or (
            include_footprint and footprint_exists
        )
        if duplicate_mode == "rename" and selected_item_exists:
            index = 2
            while (include_symbol and schlib.get_symbol(f"{base_symbol}_{index}")) or (
                include_footprint
                and base_footprint
                and pcblib.find_footprint(f"{base_footprint}_{index}")
            ):
                index += 1
            suffix = f"_{index}"
        elif duplicate_mode == "skip":
            convert_symbol = include_symbol and not symbol_exists
            convert_footprint = include_footprint and not footprint_exists
            convert_3d = include_3d and not model_exists

        if convert_3d and not convert_footprint:
            if not footprint_exists or not base_footprint:
                raise ValueError(
                    "Muốn tải riêng 3D, PcbLib phải có footprint tương ứng. "
                    "Hãy chọn thêm Footprint (FOOT)."
                )
            add_3d_to_existing = True

        converter = self.converter_type(self.api.download_step)
        if (
            footprint_exists
            and not convert_footprint
            and ((convert_symbol and include_footprint) or add_3d_to_existing)
        ):
            from .audit import signature

            candidate = AltiumPcbLib()
            probe = self.converter_type(self.api.download_step).convert(
                payload,
                AltiumSchLib(),
                candidate,
                str(targets[1]),
                include_symbol=False,
                include_footprint=True,
                include_3d=False,
            )
            with tempfile.TemporaryDirectory() as scratch:
                probe_path = Path(scratch) / "candidate.PcbLib"
                candidate.save(probe_path)
                expected = AltiumPcbLib(probe_path).find_footprint(probe.footprint_name)
            if expected is None or signature(expected) != signature(
                pcblib.find_footprint(base_footprint)
            ):
                raise ValueError(
                    "Footprint trùng tên nhưng khác pad. Chọn rename và tải cả footprint."
                )
        part = converter.convert(
            payload,
            schlib,
            pcblib,
            str(targets[1]),
            name_suffix=suffix,
            symbol_name_suffix=suffix if include_symbol else "",
            footprint_name_suffix=suffix if include_footprint else "",
            include_3d=convert_3d,
            include_symbol=convert_symbol,
            include_footprint=convert_footprint,
        )
        if add_3d_to_existing:
            footprint = pcblib.find_footprint(base_footprint)
            if footprint is None:
                raise ValueError(
                    f"Không tìm thấy footprint {base_footprint} trong PcbLib"
                )
            converter.add_3d_to_existing_footprint(payload, pcblib, footprint, part)

        if not convert_3d and not convert_footprint and catalog_entry:
            part.model_name = str(catalog_entry.get("3D Model") or "")
            part.has_3d = bool(part.model_name)

        if not (symbol_exists or convert_symbol):
            part.symbol_name = str((catalog_entry or {}).get("Symbol Name") or "")
        if not (footprint_exists or convert_footprint):
            part.footprint_name = str(
                (catalog_entry or {}).get("Package / Footprint") or ""
            )

        backups: list[Path] = []
        changed_libraries: list[str] = []
        write_pcblib = convert_footprint or add_3d_to_existing
        if convert_symbol or write_pcblib:
            temp_dir = Path(
                tempfile.mkdtemp(prefix="altium_lcsc_", dir=schlib_path.parent)
            )
            temp_sch = temp_dir / schlib_path.name
            temp_pcb = temp_dir / pcblib_path.name
            try:
                staged_files: list[tuple[Path, Path]] = []
                if convert_symbol:
                    normalize_parameter_coords(schlib)
                    schlib.save(temp_sch)
                    AltiumSchLib(temp_sch)
                    staged_files.append((temp_sch, schlib_path))
                    changed_libraries.append("SchLib")
                if write_pcblib:
                    pcblib.save(temp_pcb)
                    AltiumPcbLib(temp_pcb)
                    staged_files.append((temp_pcb, pcblib_path))
                    changed_libraries.append("PcbLib")

                if backup_existing:
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    for _staged, destination in staged_files:
                        if destination.exists():
                            backup = destination.with_name(
                                f"{destination.name}.{stamp}.bak"
                            )
                            shutil.copy2(destination, backup)
                            backups.append(backup)
                for staged, destination in staged_files:
                    os.replace(staged, destination)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        update_catalog(
            catalog_path, part, targets[0], targets[1], reference_path=targets[2]
        )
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
