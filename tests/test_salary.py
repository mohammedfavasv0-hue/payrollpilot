import unittest
from decimal import Decimal

from payroll.salary import to_aed, total_salary


class SalaryTests(unittest.TestCase):
    def test_rounds_half_up_to_2_decimals(self):
        self.assertEqual(to_aed("2.675"), Decimal("2.68"))

    def test_total_salary(self):
        employee = {
            "basic_salary": 8000,
            "housing_allowance": 3000.10,
            "transport_allowance": 1000.20,
            "other_allowance": 0,
        }
        self.assertEqual(total_salary(employee), Decimal("12000.30"))


if __name__ == "__main__":
    unittest.main()
