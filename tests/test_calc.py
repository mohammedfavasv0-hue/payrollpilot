"""Pay calculation tests, including the hand-calculated cases."""
import unittest
from decimal import Decimal

from db import DEFAULT_SETTINGS
from payroll.calc import calculate_pay, payable_days


def employee(basic, housing=0, transport=0, other=0, joined="2022-01-01", left=""):
    return {"basic_salary": basic, "housing_allowance": housing, "transport_allowance": transport,
            "other_allowance": other, "joining_date": joined, "exit_date": left}


def pay(person, record=None, month="2026-11", **extra):
    return calculate_pay(person, record, month, DEFAULT_SETTINGS, **extra)


class HandCalculatedCases(unittest.TestCase):
    def test_maria_unpaid_leave(self):
        result = pay(employee(4500, 1800, 700), {"unpaid_leave_days": 3})
        self.assertEqual(result["monthly_gross"], Decimal("7000.00"))
        self.assertEqual(result["unpaid_deduction"], Decimal("700.00"))
        self.assertEqual(result["net_pay"], Decimal("6300.00"))

    def test_joseph_joined_mid_month(self):
        result = pay(employee(3500, 1400, 600, joined="2026-11-18"))
        self.assertEqual(result["payable_days"], 13)
        self.assertEqual(result["earned_gross"], Decimal("2383.33"))

    def test_ahmed_advance(self):
        recovery = {"advance_id": 1, "instalment_due": 500, "balance_before": 1500,
                    "balance_after": 1000}
        result = pay(employee(8000, 3000, 1000), recoveries=[recovery])
        self.assertEqual(result["net_pay"], Decimal("11500.00"))

    def test_imran_overtime(self):
        result = pay(employee(2800, 800, 400, 200), {"normal_ot_hours": 62})
        self.assertEqual(result["normal_ot_pay"], Decimal("904.17"))


class OtherRules(unittest.TestCase):
    def test_premium_ot(self):
        result = pay(employee(2400), {"premium_ot_hours": 10})
        self.assertEqual(result["premium_ot_pay"], Decimal("150.00"))

    def test_full_month_is_not_pro_rata(self):
        self.assertIsNone(payable_days("2026-11-01", "", "2026-11"))
        self.assertIsNone(payable_days("2020-01-01", "2026-11-30", "2026-11"))

    def test_leaver_and_join_and_leave(self):
        self.assertEqual(payable_days("2020-01-01", "2026-11-10", "2026-11"), 10)
        self.assertEqual(payable_days("2026-11-05", "2026-11-10", "2026-11"), 6)

    def test_never_more_than_30_days(self):
        self.assertEqual(payable_days("2020-01-01", "2026-10-30", "2026-10"), 30)
        self.assertEqual(payable_days("2026-10-02", "", "2026-10"), 30)

    def test_breakdown_adds_up_to_net(self):
        result = pay(employee(3333.33, 100.01, joined="2026-11-07"),
                     {"normal_ot_hours": 7, "premium_ot_hours": 3, "unpaid_leave_days": 1.5},
                     incentive=123.45)
        *lines, net = result["breakdown"]
        self.assertEqual(sum(line["amount"] for line in lines), net["amount"])
        self.assertEqual(net["amount"], result["net_pay"])


if __name__ == "__main__":
    unittest.main()
