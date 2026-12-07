import sqlite3
import unittest
from contextlib import closing
from decimal import Decimal

import db
from payroll.advances import (balance, get_due_recoveries, instalment_due, record_recovery,
                              status_for)

ADVANCE = {"amount": 2000, "monthly_instalment": 800, "start_month": "2026-09"}


def paid(*items):
    return [{"month": month, "amount_recovered": amount} for month, amount in items]


class RuleTests(unittest.TestCase):
    def test_normal_instalment(self):
        self.assertEqual(instalment_due(ADVANCE, [], "2026-09"), Decimal("800.00"))

    def test_nothing_before_start_month(self):
        self.assertEqual(instalment_due(ADVANCE, [], "2026-08"), 0)

    def test_never_more_than_balance(self):
        history = paid(("2026-09", 800), ("2026-10", 800))
        self.assertEqual(instalment_due(ADVANCE, history, "2026-11"), Decimal("400.00"))

    def test_never_twice_in_a_month(self):
        self.assertEqual(instalment_due(ADVANCE, paid(("2026-09", 800)), "2026-09"), 0)

    def test_balance_and_status(self):
        history = paid(("2026-09", 800), ("2026-10", 800), ("2026-11", 400))
        self.assertEqual(balance(ADVANCE, history), 0)
        self.assertEqual(status_for(ADVANCE, history), "Closed")
        self.assertEqual(status_for(ADVANCE, history[:2]), "Open")


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        manager = closing(db.connect(":memory:"))
        self.connection = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.advance_id = db.insert_advance(self.connection, {
            "emp_code": "EMP001", "type": "Loan", "date_given": "2026-08-20",
            "notes": "", **ADVANCE})

    def status(self):
        return db.get_advance(self.connection, self.advance_id)["status"]

    def test_due_list_and_closing(self):
        due = get_due_recoveries("2026-09", self.connection)["EMP001"][0]
        self.assertEqual((due["advance_id"], due["instalment_due"], due["balance_before"],
                          due["balance_after"]), (self.advance_id, 800, 2000, 1200))
        for month in ("2026-09", "2026-10"):
            record_recovery(self.connection, self.advance_id, month)
        self.assertEqual(self.status(), "Open")
        self.assertEqual(record_recovery(self.connection, self.advance_id, "2026-11"), 400)
        self.assertEqual(self.status(), "Closed")
        self.assertEqual(get_due_recoveries("2026-12", self.connection), {})

    def test_recording_twice_saves_once(self):
        record_recovery(self.connection, self.advance_id, "2026-09")
        self.assertEqual(record_recovery(self.connection, self.advance_id, "2026-09"), 0)
        self.assertEqual(len(db.recoveries_by_advance(self.connection)[self.advance_id]), 1)

    def test_database_also_blocks_duplicates(self):
        db.insert_recovery(self.connection, self.advance_id, "2026-09", 800)
        with self.assertRaises(sqlite3.IntegrityError):
            db.insert_recovery(self.connection, self.advance_id, "2026-09", 800)


if __name__ == "__main__":
    unittest.main()
