from contextlib import closing
from datetime import datetime
from pathlib import Path
import os, sqlite3, json, time, hashlib, logging, logging.handlers

HOME = Path(
    os.environ.get(
        "WORKBENCH_DATA",
        Path(os.getenv("LOCALAPPDATA", Path.home())) / "EasyEDA2Altium" / "Workbench",
    )
)
HOME.mkdir(parents=True, exist_ok=True)
log = logging.getLogger("workbench")
log.setLevel(logging.INFO)
handler = logging.handlers.RotatingFileHandler(
    HOME / "workbench.log", maxBytes=1000000, backupCount=3, encoding="utf8"
)
handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
log.addHandler(handler)


def db():
    conn = sqlite3.connect(HOME / "workspace.db", timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS items (kind TEXT, name TEXT, data TEXT, stamp REAL, PRIMARY KEY(kind,name))"
    )
    return conn


def put(kind, name, value):
    with closing(db()) as con, con:
        if value is None:
            con.execute("DELETE FROM items WHERE kind=? AND name=?", (kind, name))
        else:
            con.execute(
                "INSERT OR REPLACE INTO items VALUES(?,?,?,?)",
                (kind, name, json.dumps(value, ensure_ascii=False), time.time()),
            )
            if kind in ("query", "recent", "preview", "component", "image"):
                con.execute(
                    "DELETE FROM items WHERE kind=? AND name NOT IN (SELECT name FROM items WHERE kind=? ORDER BY stamp DESC LIMIT 100)",
                    (kind, kind),
                )


def entries(kind):
    with closing(db()) as con:
        return [
            (k, json.loads(v), datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S"))
            for k, v, t in con.execute(
                "SELECT name,data,stamp FROM items WHERE kind=? ORDER BY stamp DESC",
                (kind,),
            )
        ]


def get(kind, name, default=None, ttl=None):
    with closing(db()) as con:
        row = con.execute(
            "SELECT data,stamp FROM items WHERE kind=? AND name=?", (kind, name)
        ).fetchone()
        if not row or (ttl is not None and time.time() - row[1] > ttl):
            return default
        return json.loads(row[0])


def cache_key(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def memo(kind, name, loader, seconds):
    saved = get(kind, name, ttl=seconds)
    if saved is not None:
        return saved
    payload = loader()
    if payload:
        put(kind, name, payload)
    return payload


def load_profiles():
    from standardize import LIBS

    result = {}
    for code, payload, _ in entries("profile"):
        opt, raw = payload
        if opt.get("fpchoice") in LIBS:
            opt["library"] = opt["lib"] = str(LIBS[opt["fpchoice"]])
        result[code] = (opt, raw)
    return result


def remember(code, opt, raw):
    if opt:
        put(
            "versions",
            code + " · " + datetime.now().isoformat(timespec="milliseconds"),
            [opt, raw],
        )
    put("profile", code, [opt, raw] if opt else None)


def sync_catalog(paths, reverse=False):
    from altium_lcsc_importer import catalog as cat
    from altium_lcsc_importer.revision import stage, publish
    from altium_monkey import AltiumSchLib, AltiumPcbLib
    from altium_lcsc_importer.compat import normalize_parameter_coords

    with stage(paths) as (copies, before):
        a, b, d = copies
        if not a.is_file() or d.suffix.lower() != ".db":
            raise ValueError("Cần SchLib và Catalog .db")
        rows = (
            {row["LCSC Part #"]: row for row in cat.list_catalog_entries(d)}
            if d.exists()
            else {}
        )
        n = 0
        if reverse:
            lib = AltiumSchLib(a)
            for symbol in lib.symbols:
                code = cat._symbol_parameters(symbol).get("lcsc part #", "").upper()
                row = rows.get(code)
                if not row or row["Symbol Name"] != symbol.name:
                    continue
                for field in symbol.parameters:
                    if (
                        field.name.casefold() == "manufacturer"
                        and row["Manufacturer"]
                        and field.text != row["Manufacturer"]
                    ):
                        field.text = row["Manufacturer"]
                        n += 1
            if n:
                normalize_parameter_coords(lib)
                out = a.with_name("sync.SchLib")
                lib.save(out)
                if len(AltiumSchLib(out).symbols) != len(lib.symbols):
                    raise ValueError("Số lượng symbol thay đổi")
                copies[0] = out
        else:
            items = cat.scan_schlib_catalog_rows(
                paths[2], a, b, created_at=datetime.now().astimezone()
            )
            pcb = AltiumPcbLib(b) if b.exists() else None
            with cat._database(d) as con:
                for row in items:
                    old = rows.get(row["LCSC Part #"], {})
                    if old and old["Symbol Name"] != row["Symbol Name"]:
                        continue
                    row["SchLib Path"] = cat._portable_library_path(paths[0], paths[2])
                    row["PcbLib Path"] = cat._portable_library_path(paths[1], paths[2])
                    for k in ("Footprint UUID", "Warnings", "Imported At"):
                        if old.get(k):
                            row[k] = old[k]
                    fp = (
                        pcb.find_footprint(row["Package / Footprint"])
                        if pcb and row["Package / Footprint"]
                        else None
                    )
                    if fp:
                        row["3D Model"] = ", ".join(
                            str(x.model_name)
                            for x in fp.component_bodies
                            if x.model_is_embedded
                        )
                    cat._upsert_database_row(con, cat._public_row_to_database(row))
                    n += 1
        if n:
            publish(
                paths,
                [p if p.exists() else None for p in copies],
                before,
                "Catalog → Manufacturer" if reverse else "SchLib → Catalog",
            )
        return f"Đã đồng bộ {n} mục"
