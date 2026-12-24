"""Read-only CAD viewer for the selected LCSC part."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, re, secrets, threading
from urllib.parse import urlsplit, quote
import cad_preview as cad
import workspace_store as store

ROOT = Path(__file__).resolve().parent / "ui"
TOKEN = secrets.token_urlsafe(24)
server = None
reports = {}
types = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".wasm": "application/wasm",
    ".txt": "text/plain",
}


def drawings(code):
    data = dict(cad.drawings(code))
    try:
        data["symbolPins"] = cad.symbol_pins(code)
    except Exception:
        pass
    try:
        image, pads = cad.detailed_footprint_data(code)
        if image:
            data["footprint"] = image
        if pads:
            data["footprintPads"] = pads
    except Exception:
        pass
    return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        match = re.fullmatch(
            f"/{TOKEN}/measure/(C[0-9]{{3,11}}/[a-f0-9]{{64}})", self.path
        )
        if (
            not match
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError
            items = json.loads(self.rfile.read(size))
            if not isinstance(items, list) or len(items) > 200:
                raise ValueError
            clean = []
            for item in items:
                axis = item["axis"]
                if axis not in ("X", "Y", "D"):
                    raise ValueError
                row = {"axis": axis}
                for k in ("a", "b", "pos"):
                    row[k] = {c: float(item[k][c]) for c in ("x", "y")}
                    if not all(abs(v) < 1e8 for v in row[k].values()):
                        raise ValueError
                clean.append(row)
        except (ValueError, TypeError, KeyError, OverflowError):
            return self.send_error(400)
        store.put("dimensions", match[1], clean)
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        path = urlsplit(self.path).path
        if not path.startswith(f"/{TOKEN}/"):
            return self.send_error(404)
        name = path[len(TOKEN) + 2 :]
        match = re.fullmatch(r"(photos|model3d)/(C[1-9]\d{2,10})", name)
        try:
            if re.fullmatch(r"measure/C[0-9]{3,11}/[a-f0-9]{64}", name):
                payload = json.dumps(store.get("dimensions", name[8:])).encode()
                mime = "application/json"
            elif name.startswith("review/") and name[7:] in reports:
                payload = reports[name[7:]]
                mime = "application/json"
            elif match:
                action, code = match.groups()
                result = (
                    store.memo("preview", code, lambda: drawings(code), 3600)
                    if action == "photos"
                    else cad.easyeda_model(code)
                )
                payload = json.dumps(result).encode()
                mime = "application/json"
            elif (
                re.fullmatch(r"(preview3d/)?[\w.-]+", name)
                and Path(name).suffix in types
            ):
                payload = (ROOT / name).read_bytes()
                mime = types[Path(name).suffix]
            else:
                return self.send_error(404)
        except Exception:
            return self.send_error(502)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def address(code, mpn):
    global server
    if not re.fullmatch(r"C[1-9]\d{2,10}", code):
        raise ValueError("Mã LCSC không hợp lệ")
    if server is None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/{TOKEN}/index.html?code={code}&mpn={quote(mpn)}"
