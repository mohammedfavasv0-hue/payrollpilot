"""Journal, WPS file and amount-in-words tests."""
import unittest
from datetime import datetime
from decimal import Decimal

import db
import seed
from payroll import journal
from payroll.incentive_run import approve_scheme
from payroll.run import approve, create_draft, load_run, mark_paid
from payroll.words import amount_in_words
from payroll.wps import build_file, total_matches


class WordsTests(unittest.TestCase):
    def test_whole_dirhams(self):
        self.assertEqual(amount_in_words("11500.00"),
                         "Eleven thousand five hundred dirhams only")

    def test_with_fils(self):
        self.assertEqual(amount_in_words("2383.33"),
                         "Two thousand three hundred eighty-three dirhams "
                         "and thirty-three fils only")

    def test_small_and_large(self):
        self.assertEqual(amount_in_words(1), "One dirham only")
        self.assertEqual(amount_in_words(1000020), "One million twenty dirhams only")


class NovemberOutputTests(unittest.TestCase):
    """The seeded November run, with all incentive schemes approved."""

    @classmethod
    def setUpClass(cls):
        cls.connection = db.connect(":memory:")
        c = cls.connection
        for step in (seed.seed, seed.seed_inputs, seed.seed_advances, seed.seed_history,
                     seed.seed_incentives):
            step(c)
        for scheme in db.all_schemes(c):
            approve_scheme(c, scheme, "2026-11", "now")
        create_draft(c, "2026-11")
        # The seed has blockers on purpose; approve anyway to test the outputs.
        approve(c, "2026-11", allow_blockers=True)
        cls.run_data = load_run(c, "2026-11")
        cls.wps = build_file(cls.run_data["lines"], "2026-11", "0000000123456", "000000001",
                             datetime(2026, 12, 1, 9, 30, 5))

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def test_accrual_balances(self):
        [entry] = journal.entries_for_run(self.run_data)
        self.assertTrue(journal.is_balanced(entry["lines"]))
        net = sum(l["net_pay"] for l in self.run_data["lines"])
        self.assertEqual(entry["lines"][-1]["credit"], net)
        departments = {l["cost_centre"] for l in entry["lines"]
                       if l["account"] == journal.SALARIES}
        self.assertEqual(departments, set(db.DEPARTMENTS))
        incentives = sum(l["debit"] for l in entry["lines"] if l["account"] == journal.INCENTIVE)
        self.assertEqual(incentives, Decimal("29400.00"))

    def test_unbalanced_entry_is_detected(self):
        lines = journal.payment_lines(self.run_data["lines"])
        lines[0]["debit"] += Decimal("0.01")
        self.assertFalse(journal.is_balanced(lines))

    def test_scr_total_equals_edr_sum(self):
        rows = [r.split(",") for r in self.wps["text"].splitlines()]
        edr = sum(Decimal(r[7]) + Decimal(r[8]) for r in rows[:-1])
        self.assertEqual(Decimal(rows[-1][7]), edr)
        self.assertEqual(rows[-1][5:7], ["112026", str(len(rows) - 1)])
        self.assertTrue(total_matches(self.wps["text"]))
        self.assertFalse(total_matches(self.wps["text"].replace(rows[-1][7], "1.00")))
        self.assertEqual(self.wps["filename"], "0000000123456_261201_093005.SIF")

    def test_missing_iban_is_excluded_and_listed(self):
        excluded = {e["full_name"]: e["reason"] for e in self.wps["excluded"]}
        self.assertEqual(excluded["Sunil Pillai"], "IBAN is missing.")
        self.assertNotIn("Sunil Pillai", [r["full_name"] for r in self.wps["records"]])
        self.assertEqual(len(self.wps["records"]) + len(excluded), len(self.run_data["lines"]))

    def test_joiner_pay_period(self):
        joseph = next(r for r in self.wps["records"] if r["full_name"] == "Joseph Thomas")
        self.assertEqual((joseph["start"], joseph["end"], joseph["days"]),
                         ("2026-11-18", "2026-11-30", 13))

    def test_z_payment_entry_after_mark_paid(self):
        mark_paid(self.connection, "2026-11")
        accrual, payment = journal.entries_for_run(load_run(self.connection, "2026-11"))
        self.assertTrue(journal.is_balanced(payment["lines"]))
        self.assertEqual([l["account"] for l in payment["lines"]],
                         [journal.PAYABLE, journal.BANK])
        self.assertIn("PAY-202611-P", journal.to_csv(payment))


if __name__ == "__main__":
    unittest.main()
