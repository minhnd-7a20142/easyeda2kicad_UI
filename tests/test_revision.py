from pathlib import Path
import unittest, tempfile, sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from altium_lcsc_importer import revision as r


class Transactions(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = [Path(t.name) / k for k in ["a.SchLib", "b.PcbLib", "c.db"]]
        for x in self.p:
            x.write_bytes(b"old")

    def test_second_failure(self):
        orig = r.replace_one

        def fail(src, dst):
            if dst == self.p[1]:
                raise OSError("locked")
            orig(src, dst)

        with (
            self.assertRaises(OSError),
            r.stage(self.p) as (q, b),
            patch.object(r, "replace_one", fail),
        ):
            for x in q:
                x.write_bytes(b"new")
            r.publish(self.p, q, b, "test")
        self.assertEqual([x.read_bytes() for x in self.p], [b"old"] * 3)

    def test_external_change(self):
        with self.assertRaises(RuntimeError), r.stage(self.p) as (q, b):
            self.p[2].write_bytes(b"other")
            r.publish(self.p, q, b, "test")
        self.assertEqual(self.p[2].read_bytes(), b"other")

    def test_lock(self):
        with r.locked(self.p), self.assertRaises(RuntimeError), r.locked(self.p):
            pass

    def test_restore(self):
        with r.stage(self.p) as (q, b):
            for x in q:
                x.write_bytes(b"new")
            r.publish(self.p, q, b, "first")
        folder, _ = next(r.revisions(self.p))
        r.restore(self.p, folder, [r.digest(p) for p in self.p])
        self.assertEqual([x.read_bytes() for x in self.p], [b"old"] * 3)
