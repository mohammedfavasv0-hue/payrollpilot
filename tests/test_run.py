import unittest
from decimal import Decimal

import db
from payroll.run import PayrollError, approve, create_draft, load_run


class RunTests(unittest.TestCase):
    def setUp(self):
        self.connection = db.connect(":memory:")
        self.addCleanup(self.connection.close)
        db.insert_employee(self.connection, {
            "emp_code": "EMP001", "full_name": "Test Person", "department": "Admin",
            "joining_date": "2022-01-01", "basic_salary": 8000, "iban": "AE" + "1" * 21})
        self.advance_id = db.insert_advance(self.connection, {
            "emp_code": "EMP001", "type": "Loan", "date_given": "2026-09-01", "amount": 1000,
            "monthly_instalment": 500, "start_month": "2026-10"})

    def recovered(self):
        return len(db.recoveries_by_advance(self.connection).get(self.advance_id, []))

    def set_basic(self, amount):
        db.update_employee(self.connection, "EMP001", {"basic_salary": amount})

    def test_draft_records_nothing(self):
        run = create_draft(self.connection, "2026-10")
        self.assertEqual(run["lines"][0]["net_pay"], Decimal("7500.00"))
        self.assertEqual(self.recovered(), 0)

    def test_approved_month_is_locked_and_unchanged(self):
        create_draft(self.connection, "2026-10")
        approve(self.connection, "2026-10")
        self.assertEqual(self.recovered(), 1)
        self.set_basic(9000)
        self.assertEqual(load_run(self.connection, "2026-10")["lines"][0]["net_pay"], 7500)
        for action in (create_draft, approve):
            with self.assertRaises(PayrollError):
                action(self.connection, "2026-10")

    def test_cannot_approve_a_blocker(self):
        create_draft(self.connection, "2026-10")
        approve(self.connection, "2026-10")
        self.set_basic(80000)
        self.assertEqual(create_draft(self.connection, "2026-11")["lines"][0]["status"], "Blocked")
        with self.assertRaisesRegex(PayrollError, "blocker"):
            approve(self.connection, "2026-11")
        self.assertEqual(self.recovered(), 1)

    def test_cannot_approve_an_out_of_date_draft(self):
        create_draft(self.connection, "2026-10")
        self.set_basic(8500)
        with self.assertRaisesRegex(PayrollError, "changed"):
            approve(self.connection, "2026-10")


if __name__ == "__main__":
    unittest.main()
