"""Verify the 100,000-event experiment using an independent unit-level model."""

import json
import unittest
from collections import Counter, defaultdict
from itertools import chain, groupby
from pathlib import Path

from inventory.sample import deliveries
from inventory.store import connect
from inventory.study import count_aged, run


def unit_reference(events):
    """An intentionally slow specification. One list entry per physical unit.

    No production queue, lot-splitting code, SQL rollup or event router is reused.
    The first K units in a site's list leave together on a sale or transfer.
    """
    stock, sold = Counter(), Counter()
    for item, history in groupby(
        sorted(events, key=lambda e: (e.item, e.minute)), key=lambda e: e.item
    ):
        units = defaultdict(list)
        for move in history:
            if move.src is None:
                units[move.dst].extend([(move.event,)] * move.units)
                continue
            sent = units[move.src][: move.units]
            if len(sent) != move.units:
                raise AssertionError(f"Short inventory at {move.event}")
            del units[move.src][: move.units]
            if move.dst is None:
                sold.update((item, path[0], move.event) for path in sent)
            else:
                units[move.dst].extend(path + (move.event,) for path in sent)
        for site, paths in units.items():
            stock.update((item, site, path) for path in paths)
    return stock, sold


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)
        cls.report = run(cls.db)

    def test_all_lots_and_sales_against_an_independent_unit_reference(self):
        expected_stock, expected_sales = unit_reference(set(chain(*deliveries())))
        stock, sales = Counter(), Counter()
        for item, site, path, n in self.db.execute(
            "SELECT item,site,path,units FROM stock"
        ):
            stock[item, site, tuple(json.loads(path))] += n
        for item, origin, sale, n in self.db.execute(
            "SELECT item,receipt,sale,units FROM sold"
        ):
            sales[item, origin, sale] += n
        self.assertTrue(stock == expected_stock, "Unit provenance differs")
        self.assertTrue(sales == expected_sales, "Sale attribution differs")

    def test_full_rebuild_and_point_in_time_history(self):
        self.assertTrue(self.report["full_replay_equal"])
        self.assertTrue(self.report["original_preserved"])
        self.assertEqual(self.report["movements"], 100000)
        self.assertEqual(self.report["correction"]["rebuilt"], 25)
        self.assertEqual(self.report["first"]["duplicates"], 2000)
        self.assertEqual(self.report["retry"]["rebuilt"], 0)
        self.assertEqual(
            self.report["before"]["shop_units"], self.report["after"]["shop_units"]
        )
        self.assertNotEqual(
            self.report["before"]["receipt"], self.report["after"]["receipt"]
        )

    def test_ages_never_decrease_at_transfer(self):
        for key in ("before", "after"):
            data = self.report[key]
            self.assertEqual(count_aged(data, 0)["receipt"], data["shop_units"])
            self.assertEqual(count_aged(data, 0)["arrival"], data["shop_units"])
            for threshold in range(160):
                self.assertGreaterEqual(count_aged(data, threshold)["missed"], 0)
            with self.assertRaises(ValueError):
                count_aged(data, -1)

    def test_result_file_is_reproducible(self):
        path = Path(__file__).resolve().parents[1] / "results" / "audit.json"
        self.assertEqual(json.loads(path.read_text()), self.report)

    def test_late_delivery_checks(self):
        self.assertEqual(self.report["aged"]["missed"], 284548)
        self.assertEqual(sum(m["keys"] for m in self.report["checks"].values()), 61500)
        self.assertTrue(
            all(not m["difference"] for m in self.report["checks"].values())
        )
