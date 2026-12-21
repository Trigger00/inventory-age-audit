import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from inventory import store
from inventory.cli import read_csv
from inventory.model import InvalidLedger, allocate
from inventory.model import Movement as M
from inventory.store import SQL, connect, publish, reconcile
from inventory.study import canonical

FIXTURES = Path(__file__).resolve().parents[1] / "examples"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        self.a = M("r", "A", 0, None, "W", 11)

    def test_split_across_two_receipts_and_two_transfers(self):
        movements = [
            self.a,
            M("s", "A", 1, None, "W", 8),
            M("t", "A", 2, "W", "X", 15),
            M("u", "A", 3, "X", "Y", 13),
            M("sale", "A", 4, "Y", None, 10),
        ]
        publish(self.db, reversed(movements))
        self.assertEqual(
            self.db.execute(
                "SELECT site, receipt, units FROM stock ORDER BY 1,2"
            ).fetchall(),
            [("W", "s", 4), ("X", "s", 2), ("Y", "r", 1), ("Y", "s", 2)],
        )
        self.assertEqual(
            self.db.execute("SELECT receipt,units FROM sold").fetchall(), [("r", 10)]
        )

    def test_fifo_by_local_arrival_even_if_older_origin_arrives_later(self):
        publish(
            self.db,
            [
                self.a,
                M("local", "A", 1, None, "X", 4),
                M("t", "A", 2, "W", "X", 3),
                M("sale", "A", 3, "X", None, 2),
            ],
        )
        self.assertEqual(
            self.db.execute("SELECT receipt FROM sold").fetchone()[0], "local"
        )

    def test_a_return_transfer_keeps_the_first_receipt(self):
        stock, _ = allocate(
            [self.a, M("a", "A", 1, "W", "X", 3), M("b", "A", 2, "X", "W", 3)]
        )
        self.assertEqual(
            [(p.path, p.units) for _, p in stock], [(("r",), 8), (("r", "a", "b"), 3)]
        )

    def test_a_fully_sold_item_is_removed_from_current_stock(self):
        publish(self.db, [self.a])
        publish(self.db, [M("x", "A", 1, "W", None, 11)])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM stock").fetchone()[0], 0)
        self.assertEqual(
            self.db.execute("SELECT units FROM remaining").fetchone()[0], 11
        )

    def test_exact_duplicate_does_not_create_a_version(self):
        self.assertEqual(publish(self.db, [self.a] * 3)["duplicates"], 2)
        self.assertEqual(
            publish(self.db, [self.a]),
            {"version": 1, "inserted": 0, "duplicates": 1, "rebuilt": 0},
        )
        self.assertEqual(publish(self.db, [])["version"], 1)

    def test_changed_payload_rolls_back_whole_batch(self):
        publish(self.db, [self.a])
        with self.assertRaisesRegex(InvalidLedger, "Conflicting"):
            publish(
                self.db,
                [replace(self.a, event="b", minute=2), replace(self.a, units=99)],
            )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM movements").fetchone()[0], 1
        )

    def test_negative_balance_fails_even_if_later_receipt_covers_it(self):
        with self.assertRaisesRegex(InvalidLedger, "short"):
            publish(self.db, [replace(self.a, minute=2), M("s", "A", 1, "W", None, 1)])
        self.assertFalse(self.db.execute("SELECT * FROM batches").fetchall())

    def test_ambiguous_clocks_are_rejected(self):
        with self.assertRaises(InvalidLedger):
            publish(self.db, [self.a, replace(self.a, event="other")])

    def test_invalid_events(self):
        for values in (
            {"units": 0},
            {"units": -1},
            {"units": True},
            {"units": 1.2},
            {"minute": -1},
            {"minute": 1.2},
            {"src": "W"},
            {"dst": None},
            {"event": ""},
            {"item": None},
            {"src": " "},
        ):
            with self.subTest(values=values), self.assertRaises(InvalidLedger):
                replace(self.a, **values)

    def test_late_receipt_revises_only_affected_item(self):
        publish(
            self.db,
            [replace(self.a, event="other-item"), *read_csv(FIXTURES / "initial.csv")],
        )
        result = publish(self.db, read_csv(FIXTURES / "late.csv"))
        self.assertEqual(result["rebuilt"], 1)
        self.assertEqual(
            dict(self.db.execute("SELECT * FROM latest")), {"A": 1, "T01": 2}
        )
        rows = self.db.execute((SQL / "inspect.sql").read_text()).fetchall()
        self.assertEqual(
            [(r[0], r[3], r[5]) for r in rows],
            [(1, "r", 3), (2, "old", 1), (2, "r", 2)],
        )

    def test_crash_after_partial_writes_and_clean_retry(self):
        publish(self.db, [self.a])
        original = canonical(self.db)
        changes = [replace(self.a, event=i, item=i) for i in ("B", "C")]
        real_rebuild = store._rebuild

        def crash(db, item, version):
            real_rebuild(db, item, version)
            if item == "B":
                raise RuntimeError("simulated interruption")

        with (
            patch.object(store, "_rebuild", side_effect=crash),
            self.assertRaisesRegex(RuntimeError, "interruption"),
        ):
            publish(self.db, changes)
        self.assertEqual(canonical(self.db), original)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM movements").fetchone()[0], 1
        )
        self.assertEqual(publish(self.db, changes)["rebuilt"], 2)

    def test_quantity_checks_detect_corruption(self):
        publish(self.db, [self.a])
        self.db.execute("UPDATE remaining SET units=units+1")
        checks = reconcile(self.db)
        for kind in ("location", "receipt"):
            self.assertEqual(checks[kind]["mismatches"], 1)
        with self.assertRaisesRegex(InvalidLedger, "mismatch"):
            publish(self.db, [replace(self.a, event="b", item="B")])

    def test_independent_sales_check(self):
        publish(self.db, [self.a, M("x", "A", 1, "W", None, 3)])
        self.db.execute("UPDATE consumed SET units=2")
        self.assertEqual(reconcile(self.db)["sale"]["difference"], 1)

    def test_reopen_on_disk_and_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ledger.db"
            first = connect(path)
            publish(first, [self.a])
            first.close()
            second = connect(path)
            try:
                self.assertEqual(publish(second, [self.a])["rebuilt"], 0)
            finally:
                second.close()

    def test_bad_csv_row_does_not_publish_partial_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.csv"
            path.write_text("event,item,minute,src,dst,units\na,S,1,,X,3\nb,S,2,X,,x\n")
            with self.assertRaisesRegex(InvalidLedger, "Line 3"):
                publish(self.db, read_csv(path))
            self.assertFalse(self.db.execute("SELECT * FROM movements").fetchall())
