from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "src", ROOT / "server"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from easyeda_server import create_app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=False)
