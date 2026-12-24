from altium_monkey import AltiumSchLib


def normalize_parameter_coords(schlib: AltiumSchLib) -> None:
    """Match altium-monkey 2026.9.22 coordinate keys before serialization."""
    # Keep the original value. Dropping these keys can lose sub-grid offsets.
    for symbol in schlib.symbols:
        for param in symbol.parameters:
            for attr in ("_raw_record", "_record"):
                record = getattr(param, attr, None)
                if not record:
                    continue
                for axis in ("x", "y"):
                    key = f"Location.{axis.upper()}_Frac"
                    if key not in record:
                        continue
                    target = key.upper()
                    if target in record and record[target] != record[key]:
                        raise ValueError(
                            f"Conflicting {target} in parameter {param.name}"
                        )
                    if int(record[key]) == getattr(param.location, axis + "_frac"):
                        record[target] = record.pop(key)
