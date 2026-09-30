#!/usr/bin/env python3
"""Read-only inventory scanner for Altium SchLib/PcbLib pairs.

The scanner intentionally does not modify the source libraries.  It combines
pyAltiumLib's high-level component parsing with a small parser for schematic
model-link records (record 45), which pyAltiumLib currently leaves opaque.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
for dependency_path in (
    REPO_ROOT / ".tools" / "pydeps",
    REPO_ROOT / ".tools" / "pyAltiumLib" / "src",
):
    if dependency_path.exists():
        sys.path.insert(0, str(dependency_path))

import olefile  # type: ignore  # noqa: E402
import pyaltiumlib  # type: ignore  # noqa: E402


LOGGER = logging.getLogger("altium-library-scan")
MODEL_ID_PATTERN = re.compile(r"^\{[0-9A-Fa-f-]{36}\}$")


def storage_name(component_name: str) -> str:
    illegal = '<>:"/\\|?*\x00'
    sanitized = "".join("_" if character in illegal else character for character in component_name)
    return sanitized[:31]


def parse_parameter_record(payload: bytes) -> dict[str, str]:
    text = payload.decode("latin-1", errors="replace").rstrip("\x00")
    parameters: dict[str, str] = {}
    for entry in text.split("|"):
        if "=" not in entry:
            continue
        key, value = entry.split("=", 1)
        if key and key not in parameters:
            parameters[key] = value
    return parameters


def read_schematic_records(ole: olefile.OleFileIO, component_name: str) -> list[dict[str, str]]:
    container = storage_name(component_name)
    if not ole.exists([container, "Data"]):
        LOGGER.warning("Missing data stream for schematic component %s", component_name)
        return []

    stream = ole.openstream([container, "Data"]).read()
    records: list[dict[str, str]] = []
    offset = 0
    while offset + 4 <= len(stream):
        record_length = int.from_bytes(stream[offset : offset + 2], "little")
        record_type = int.from_bytes(stream[offset + 2 : offset + 4], "big")
        offset += 4
        if record_length == 0:
            break
        payload = stream[offset : offset + record_length]
        offset += record_length
        if len(payload) != record_length:
            LOGGER.warning("Truncated record in schematic component %s", component_name)
            break
        if record_type == 0:
            parameters = parse_parameter_record(payload)
            if parameters:
                records.append(parameters)
    return records


def model_links_for_component(ole: olefile.OleFileIO, component_name: str) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for record in read_schematic_records(ole, component_name):
        if record.get("RECORD") != "45":
            continue
        model_name = record.get("ModelName", "")
        model_type = record.get("ModelType", "")
        links.append(
            {
                "name": model_name,
                "type": model_type,
                "is_current": record.get("IsCurrent", "").upper() in {"T", "TRUE"},
                "datafile_count": int(record.get("DatafileCount", "0") or 0),
                "datafile_entity": record.get("ModelDatafileEntity0", ""),
                "datafile_kind": record.get("ModelDatafileKind0", ""),
                "unique_id": record.get("UniqueID", ""),
            }
        )
    return links


def parse_footprint_3d_models(ole: olefile.OleFileIO, footprint_name: str) -> list[dict[str, Any]]:
    container = storage_name(footprint_name)
    if not ole.exists([container, "Data"]):
        return []
    raw = ole.openstream([container, "Data"]).read()
    text = raw.decode("latin-1", errors="replace")
    models: list[dict[str, Any]] = []
    for match in re.finditer(r"MODELID=(\{[0-9A-Fa-f-]{36}\})", text):
        terminator = text.find("\x00", match.start())
        if terminator < 0:
            terminator = min(len(text), match.start() + 4096)
        block = text[match.start() : terminator]
        parameters: dict[str, str] = {}
        for entry in block.split("|"):
            if "=" in entry:
                key, value = entry.split("=", 1)
                parameters[key] = value
        model_id = parameters.get("MODELID", "")
        if not MODEL_ID_PATTERN.match(model_id):
            continue
        models.append(
            {
                "id": model_id,
                "name": parameters.get("MODEL.NAME", ""),
                "embedded": parameters.get("MODEL.EMBED", "").upper() == "TRUE",
                "checksum": parameters.get("MODEL.CHECKSUM", ""),
                "rotation_x": parameters.get("MODEL.3D.ROTX", ""),
                "rotation_y": parameters.get("MODEL.3D.ROTY", ""),
                "rotation_z": parameters.get("MODEL.3D.ROTZ", ""),
                "offset_z": parameters.get("MODEL.3D.DZ", ""),
            }
        )
    return models


def match_footprint(name: str, footprint_names: list[str]) -> dict[str, Any]:
    if name in footprint_names:
        return {"status": "exact", "matched_name": name}
    casefold_matches = [candidate for candidate in footprint_names if candidate.casefold() == name.casefold()]
    if len(casefold_matches) == 1:
        return {"status": "case-insensitive", "matched_name": casefold_matches[0]}
    return {"status": "missing", "matched_name": ""}


def scan_library_pair(schlib_path: Path, pcblib_path: Path) -> dict[str, Any]:
    # The upstream reader logs recoverable encoding/unsupported-record errors for
    # some Altium UTF-8 fields.  The raw link parser below still reads those
    # records, so keep routine scans quiet and return structured results instead.
    with contextlib.redirect_stderr(io.StringIO()):
        logging.disable(logging.CRITICAL)
        try:
            schlib = pyaltiumlib.read(str(schlib_path))
            pcblib = pyaltiumlib.read(str(pcblib_path))
        finally:
            logging.disable(logging.NOTSET)

    footprint_names = pcblib.list_parts()
    with olefile.OleFileIO(str(schlib_path)) as sch_ole, olefile.OleFileIO(str(pcblib_path)) as pcb_ole:
        footprints: list[dict[str, Any]] = []
        for footprint in pcblib.Parts:
            record_counts = Counter(type(record).__name__ for record in footprint.Records)
            models = parse_footprint_3d_models(pcb_ole, footprint.Name)
            footprints.append(
                {
                    "name": footprint.Name,
                    "description": footprint.Description or "",
                    "record_counts": dict(sorted(record_counts.items())),
                    "pad_count": record_counts.get("PcbPad", 0),
                    "component_body_count": record_counts.get("PcbComponentBody", 0),
                    "models_3d": models,
                }
            )

        components: list[dict[str, Any]] = []
        for component in schlib.Parts:
            links = model_links_for_component(sch_ole, component.Name)
            footprint_links: list[dict[str, Any]] = []
            other_model_links: list[dict[str, Any]] = []
            for link in links:
                if link["type"].upper() == "PCBLIB":
                    footprint_links.append({**link, **match_footprint(link["name"], footprint_names)})
                else:
                    other_model_links.append(link)
            components.append(
                {
                    "name": component.Name,
                    "description": component.Description or "",
                    "designator": component.Designator,
                    "part_count": component.PartCount,
                    "parameters": component.Parameter,
                    "footprints": footprint_links,
                    "other_model_links": other_model_links,
                }
            )

        embedded_streams = [
            "/".join(path)
            for path in pcb_ole.listdir()
            if len(path) == 3
            and path[0] == "Library"
            and path[1] == "Models"
            and path[2].isdigit()
        ]

    all_links = [link for component in components for link in component["footprints"]]
    missing_links = [link for link in all_links if link["status"] == "missing"]
    duplicate_links: list[dict[str, Any]] = []
    for component in components:
        counts = Counter((link["type"].casefold(), link["name"].casefold()) for link in component["footprints"])
        for (_, normalized_name), count in counts.items():
            if count > 1:
                original_name = next(
                    link["name"]
                    for link in component["footprints"]
                    if link["name"].casefold() == normalized_name
                )
                duplicate_links.append(
                    {"component": component["name"], "footprint": original_name, "count": count}
                )
    components_without_footprint = [component["name"] for component in components if not component["footprints"]]
    footprints_without_symbol_link = sorted(
        name
        for name in footprint_names
        if not any(link["matched_name"].casefold() == name.casefold() for link in all_links if link["matched_name"])
    )

    return {
        "source": {"schlib": str(schlib_path), "pcblib": str(pcblib_path)},
        "summary": {
            "component_count": len(components),
            "footprint_count": len(footprints),
            "schematic_footprint_link_count": len(all_links),
            "matched_footprint_link_count": len(all_links) - len(missing_links),
            "missing_footprint_link_count": len(missing_links),
            "duplicate_footprint_link_group_count": len(duplicate_links),
            "components_without_footprint_count": len(components_without_footprint),
            "footprints_without_symbol_link_count": len(footprints_without_symbol_link),
            "footprints_with_3d_count": sum(bool(item["models_3d"]) for item in footprints),
            "embedded_3d_stream_count": len(embedded_streams),
        },
        "components_without_footprint": components_without_footprint,
        "duplicate_footprint_links": duplicate_links,
        "footprints_without_symbol_link": footprints_without_symbol_link,
        "embedded_3d_streams": embedded_streams,
        "components": components,
        "footprints": footprints,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schlib", type=Path)
    parser.add_argument("pcblib", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    logging.basicConfig(level=logging.ERROR, format="%(levelname)s: %(message)s")
    for path in (args.schlib, args.pcblib):
        if not path.is_file():
            parser.error(f"File not found: {path}")

    report = scan_library_pair(args.schlib.resolve(), args.pcblib.resolve())
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        print(args.output.resolve())
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
