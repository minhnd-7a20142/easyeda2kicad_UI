import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "workbench"), str(root / "src")]
import market


class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(market.store, "HOME", Path(tmp.name)))
        self.api = self.enterContext(
            patch.object(
                market.EasyEdaApi,
                "search",
                return_value=[market.SearchResult("C2040", "test")],
            )
        )
        self.prices = self.enterContext(
            patch.object(market, "quotes", return_value={"C2040": (0, [])})
        )

    def query(self, **kw):
        return market.search_parts("C2040", "All", False, 0, **kw)

    def test_first_result_precedes_quotes(self):
        def first(data):
            self.prices.assert_not_called()
            self.assertEqual(data[0][0].lcsc, "C2040")

        self.query(progress=first)
        self.prices.assert_called_once()

    def test_cache_and_retry(self):
        self.query()
        self.assertEqual(self.query()[0][0].lcsc, "C2040")
        self.api.assert_called_once()
        self.prices.assert_called_once()
        self.query(refresh=True)
        self.assertEqual(self.api.call_count, 2)

    def test_stock_filter_waits(self):
        events = []
        data = market.search_parts("C2040", "All", True, 0, progress=events.append)
        self.assertFalse(events)
        self.assertFalse(data[0])

    def test_cancel_drops_old_results(self):
        events = []
        self.query(progress=events.append, cancelled=lambda: True)
        self.assertFalse(events)
        self.prices.assert_not_called()
