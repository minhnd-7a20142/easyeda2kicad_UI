"""Read-only CAD viewer for the selected LCSC part."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, re, secrets, threading
from urllib.parse import urlsplit, quote
import cad_preview as cad

ROOT = Path(__file__).resolve().parent / "ui"
TOKEN = secrets.token_urlsafe(24)
server = None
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

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        path = urlsplit(self.path).path
        if not path.startswith(f"/{TOKEN}/"):
            return self.send_error(404)
        name = path[len(TOKEN) + 2 :]
        match = re.fullmatch(r"(photos|model3d)/(C[1-9]\d{2,10})", name)
        try:
            if match:
                action, code = match.groups()
                result = (
                    drawings(code) if action == "photos" else cad.easyeda_model(code)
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
