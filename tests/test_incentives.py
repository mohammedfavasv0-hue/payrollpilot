import unittest
from decimal import Decimal

import db
import seed
from payroll.incentive_run import (IncentiveError, approve_scheme, calculate, reopen_scheme,
                                   results_for)
from payroll.incentives import per_unit, percent_of_value, split_pool
from payroll.run import create_draft


def slabs(*rows):
    return [{"from_value": a, "to_value": b, "rate": c} for a, b, c in rows]


SALES = slabs((0, 80, 0), (80, 100, 1), (100, 120, 1.5), (120, None, 2))
PRODUCTION = slabs((40, 60, 10), (60, None, 20))


class FormulaTests(unittest.TestCase):
    def test_ravi_flat_and_tiered(self):
        self.assertEqual(percent_of_value(SALES, 500000, 560000, "Flat")[0], Decimal("8400.00"))
        self.assertEqual(percent_of_value(SALES, 500000, 560000, "Tiered")[0], Decimal("1900.00"))

    def test_below_80_percent(self):
        self.assertEqual(percent_of_value(SALES, 400000, 300000, "Flat")[0], 0)

    def test_boundaries_take_the_higher_slab(self):
        self.assertEqual(percent_of_value(SALES, 1000, 800, "Flat")[1], 1)
        self.assertEqual(percent_of_value(SALES, 1000, 1000, "Flat")[1], Decimal("1.5"))

    def test_production_units(self):
        self.assertEqual(per_unit(PRODUCTION, 80, "Tiered")[0], Decimal("600.00"))
        self.assertEqual(per_unit(PRODUCTION, 40, "Tiered")[0], 0)
        self.assertEqual(per_unit(PRODUCTION, 41, "Tiered")[0], 10)
        self.assertEqual(per_unit(PRODUCTION, 80, "Flat")[0], 1600)

    def test_pool_adds_up_exactly(self):
        for days in ([30] * 7, [30, 17, 13, 29, 11, 23], [1, 1, 1]):
            shares = split_pool(4800, dict(enumerate(days)))
            self.assertEqual(sum(shares.values()), Decimal("4800.00"), days)

    def test_pool_rounding_goes_to_last_person(self):
        self.assertEqual(list(split_pool(100, {"a": 1, "b": 1, "c": 1}).values()),
                         [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")])


class SeededSchemeTests(unittest.TestCase):
    """The November seed gives the expected figures."""

    def setUp(self):
        self.connection = db.connect(":memory:")
        self.addCleanup(self.connection.close)
        seed.seed(self.connection)
        seed.seed_inputs(self.connection)
        seed.seed_incentives(self.connection)
        self.schemes = {s["department"]: s for s in db.all_schemes(self.connection)}

    def results(self, department):
        rows = calculate(self.connection, self.schemes[department], "2026-11")
        return {r["full_name"]: r for r in rows}

    def total(self, department):
        return sum(r["payable"] for r in self.results(department).values())

    def test_sales(self):
        rows = self.results("Sales")
        self.assertEqual(rows["Ravi Menon"]["payable"], Decimal("8400.00"))
        self.assertEqual(rows["Ravi Menon"]["other_amount"], Decimal("1900.00"))
        self.assertEqual(rows["Faisal Rahman"]["payable"], Decimal("7050.00"))
        neha = rows["Neha Joshi"]
        self.assertEqual((neha["earned"], neha["payable"], neha["status"]),
                         (7800, 6000, "Capped"))
        self.assertEqual((rows["Anjali Nair"]["payable"], rows["Anjali Nair"]["status"]),
                         (0, "Below slab"))
        self.assertEqual(self.total("Sales"), Decimal("21450.00"))

    def test_other_departments(self):
        for department, expected in (("Projects", 4800), ("Service", 1650),
                                     ("Accounts", 900), ("Production", 600)):
            self.assertEqual(self.total(department), expected, department)

    def test_eligibility(self):
        db.save_input(self.connection, "EMP001", "2026-11", {"days_worked": 20})
        self.assertEqual(self.results("Sales")["Ravi Menon"]["status"], "Not eligible")
        db.update_employee(self.connection, "EMP002", {"probation_end_date": "2027-01-01"})
        self.assertEqual(self.results("Sales")["Faisal Rahman"]["status"], "Not eligible")

    def test_payroll_pays_only_approved_schemes(self):
        def ravi():
            return create_draft(self.connection, "2026-11")["lines"][0]

        self.assertEqual(ravi()["incentive"], 0)
        self.assertIn("Incentive scheme Sales commission not approved yet.",
                      [i["reason"] for i in ravi()["issues"]])
        approve_scheme(self.connection, self.schemes["Sales"], "2026-11", "now")
        self.assertEqual(ravi()["incentive"], Decimal("8400.00"))
        self.assertNotIn("not approved", str(ravi()["issues"]))

    def test_approved_amounts_are_frozen_until_reopened(self):
        sales = self.schemes["Sales"]
        approve_scheme(self.connection, sales, "2026-11", "now")
        db.update_employee(self.connection, "EMP003", {"basic_salary": 7000})
        self.assertEqual(results_for(self.connection, sales, "2026-11")[2]["payable"], 6000)
        with self.assertRaises(IncentiveError):
            approve_scheme(self.connection, sales, "2026-11", "now")
        reopen_scheme(self.connection, sales, "2026-11")
        self.assertEqual(results_for(self.connection, sales, "2026-11")[2]["payable"], 7000)

    def test_new_slab_version_applies_from_its_month(self):
        scheme_id = self.schemes["Service"]["id"]
        db.replace_slabs(self.connection, scheme_id, "2026-12", [(0, None, 30)])
        self.assertEqual(self.total("Service"), 1650)


if __name__ == "__main__":
    unittest.main()
