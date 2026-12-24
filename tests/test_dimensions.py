import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "workbench"), str(root / "src")]
import preview


class Dimensions(unittest.TestCase):
    def test_save_load(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(preview.store, "HOME", Path(tmp)),
        ):
            base = preview.address("C2040", "").split("index.html")[0]
            self.addCleanup(preview.server.server_close)
            self.addCleanup(preview.server.shutdown)
            self.addCleanup(setattr, preview, "server", None)
            url = base + "measure/C2040/" + "a" * 64
            point = {"x": 2, "y": 1}
            items = [dict(a=point, b=point, pos=point, axis="D")]

            def send(value, origin=base.rsplit("/", 2)[0]):
                with urlopen(
                    Request(url, json.dumps(value).encode(), {"Origin": origin}),
                    timeout=3,
                ) as response:
                    return response.status

            self.assertEqual(send(items), 204)
            with urlopen(url, timeout=3) as response:
                self.assertEqual(json.load(response), items)
            with self.assertRaises(HTTPError):
                send(items, "https://example.org")
            with self.assertRaises(HTTPError):
                send([{"axis": "oops"}])
            with urlopen(url[:-1] + "b", timeout=3) as response:
                self.assertIsNone(json.load(response))


class Blocks(unittest.TestCase):
    def test_block_roundtrip(self):
        from standardize import BLOCKS, draw
        from altium_monkey import AltiumSchLib

        pins = [dict(designator=str(i), name=f"IO{i}", type=0) for i in range(1, 8)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.SchLib"
            lib = AltiumSchLib()
            for family in BLOCKS:
                sym = lib.add_symbol(family, family)
                draw(sym, dict(family=family), dict(pins=pins))
            lib.save(path)
            saved = AltiumSchLib(path)
            for family in BLOCKS:
                actual = saved.get_symbol(family).pins
                self.assertCountEqual(
                    [(p.designator, p.name) for p in actual],
                    [(p["designator"], p["name"]) for p in pins],
                )
