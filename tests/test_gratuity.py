"""Gratuity, final settlement and provision tests."""
import unittest
from datetime import date
from decimal import Decimal

import db
import seed
from payroll import journal
from payroll.gratuity import calculate_gratuity, service_length
from payroll.provision import calculate_provision, post_provision, provision_entries
from payroll.run import approve, create_draft
from payroll.settlement import days_left, due_date
from payroll.settlement_run import (SettlementError, approve_settlement, calculate,
                                    mark_settlement_paid, settlement_entries)


def gratuity(basic, joined, left, **extra):
    return calculate_gratuity(basic, joined, left, **extra)


class GratuityTests(unittest.TestCase):
    def test_under_one_year(self):
        self.assertEqual(gratuity(8000, "2025-01-01", "2025-11-30")["total"], 0)

    def test_two_years(self):
        self.assertEqual(gratuity(8000, "2024-01-01", "2025-12-31")["total"], Decimal("11200.00"))

    def test_three_years(self):
        self.assertEqual(gratuity(5000, "2023-01-01", "2025-12-31")["total"], Decimal("10500.00"))

    def test_seven_years(self):
        result = gratuity(6000, "2019-01-01", "2025-12-31")
        self.assertEqual((result["tier1"], result["tier2"], result["total"]),
                         (21000, 12000, Decimal("33000.00")))

    def test_ahmed(self):
        self.assertEqual(service_length("2020-08-01", "2026-11-30"), (6, 4, 0))
        self.assertEqual(gratuity(8000, "2020-08-01", "2026-11-30")["total"],
                         Decimal("38666.67"))

    def test_unpaid_days_reduce_service(self):
        full = gratuity(8000, "2020-08-01", "2026-11-30")
        less = gratuity(8000, "2020-08-01", "2026-11-30", unpaid_days=10)
        self.assertEqual(service_length("2020-08-01", "2026-11-30", 10), (6, 3, 20))
        self.assertLess(less["total"], full["total"])

    def test_unpaid_days_can_take_service_below_one_year(self):
        self.assertGreater(gratuity(8000, "2025-01-01", "2025-12-31")["total"], 0)
        self.assertEqual(gratuity(8000, "2025-01-01", "2025-12-31", unpaid_days=1)["total"], 0)

    def test_two_year_cap(self):
        total = gratuity(8000, "1986-01-01", "2025-12-31", total_wage=12000)
        self.assertEqual((total["total"], total["capped"]), (Decimal("288000.00"), True))
        basic = gratuity(8000, "1986-01-01", "2025-12-31", total_wage=12000, cap_base="Basic")
        self.assertEqual(basic["total"], Decimal("192000.00"))

    def test_due_date(self):
        self.assertEqual(due_date("2026-11-30"), "2026-12-14")
        self.assertEqual(days_left("2026-11-30", date(2026, 12, 7)), 7)
        self.assertLess(days_left("2026-11-30", date(2026, 12, 15)), 0)


class SeededSettlementTests(unittest.TestCase):
    def setUp(self):
        self.connection = db.connect(":memory:")
        self.addCleanup(self.connection.close)
        for step in (seed.seed, seed.seed_inputs, seed.seed_advances, seed.seed_history,
                     seed.seed_gratuity):
            step(self.connection)
        [self.draft] = db.all_settlements(self.connection)

    def approve_november(self):
        create_draft(self.connection, "2026-11")
        approve(self.connection, "2026-11", allow_blockers=True)

    def test_ahmed_settlement(self):
        result = calculate(self.connection, self.draft)
        self.assertEqual(result["gratuity"]["total"], Decimal("38666.67"))
        self.assertEqual(result["leave_encashment"], Decimal("3200.00"))
        self.assertEqual(result["advances"], Decimal("1000.00"))
        self.assertEqual(result["total"], Decimal("40866.67"))
        self.assertEqual(result["due_date"], "2026-12-14")

    def test_payroll_must_recover_first(self):
        with self.assertRaisesRegex(SettlementError, "payroll first"):
            approve_settlement(self.connection, self.draft["id"])

    def test_approve_and_pay(self):
        self.approve_november()
        approve_settlement(self.connection, self.draft["id"])
        advance = next(a for a in db.all_advances(self.connection) if a["emp_code"] == "EMP013")
        self.assertEqual(advance["status"], "Closed")
        self.assertEqual(db.get_employee(self.connection, "EMP013")["status"], "Left")

        [entry] = settlement_entries(self.connection)
        self.assertTrue(journal.is_balanced(entry["lines"]))
        amounts = {l["account"]: (l["debit"], l["credit"]) for l in entry["lines"]}
        self.assertEqual(amounts["Provision for End of Service Benefits"], (38000, 0))
        self.assertEqual(amounts["Gratuity Expense"], (Decimal("666.67"), 0))
        self.assertEqual(amounts["Final Settlement Payable"], (0, Decimal("40866.67")))

        # November's provision must not release Ahmed's amount a second time.
        rows = calculate_provision(self.connection, "2026-11")
        self.assertNotIn("EMP013", [r["emp_code"] for r in rows if r["movement"]])

        mark_settlement_paid(self.connection, self.draft["id"])
        self.assertTrue(all(journal.is_balanced(e["lines"])
                            for e in settlement_entries(self.connection)))

    def test_provision_movement_and_journal(self):
        post_provision(self.connection, "2026-11")
        november, october = provision_entries(self.connection)
        self.assertTrue(journal.is_balanced(november["lines"]))
        self.assertTrue(journal.is_balanced(october["lines"]))
        totals = {m: sum(Decimal(str(r["liability"])) for r in db.provision_for(self.connection, m))
                  for m in ("2026-10", "2026-11")}
        self.assertEqual(journal.totals(november["lines"])[0] - journal.totals(november["lines"])[1], 0)
        movement = sum(Decimal(str(r["movement"]))
                       for r in db.provision_for(self.connection, "2026-11"))
        self.assertEqual(movement, totals["2026-11"] - totals["2026-10"])

    def test_posted_month_uses_the_approved_salary_not_a_later_typo(self):
        # The seed changes Rashid's basic to 80,000 after October is approved.
        october = {r["full_name"]: r["liability"]
                   for r in db.provision_for(self.connection, "2026-10")}
        expected = calculate_gratuity(8000, "2022-03-13", "2026-10-31",
                                      total_wage=12000)["total"]
        self.assertEqual(Decimal(str(october["Rashid Khan"])), expected)

    def test_salary_paid_in_settlement_is_not_paid_again(self):
        db.save_settlement(self.connection, {"unpaid_salary_days": 30}, self.draft["id"])
        approve_settlement(self.connection, self.draft["id"])
        codes = [l["emp_code"] for l in create_draft(self.connection, "2026-11")["lines"]]
        self.assertNotIn("EMP013", codes)


if __name__ == "__main__":
    unittest.main()
