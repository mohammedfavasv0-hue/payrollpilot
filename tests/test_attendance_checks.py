import unittest

from payroll.attendance_checks import (days_in_month, employed_in_month, is_blank,
                                       joined_mid_month, parse_input, row_warnings)


def record(**changes):
    values = {"days_worked": 30, "paid_leave_days": 0, "unpaid_leave_days": 0,
              "normal_ot_hours": 0, "premium_ot_hours": 0}
    return {**values, **changes}


def warnings(entry, joining="2020-01-01"):
    return row_warnings(joining, entry, "2026-11", 40)


class MonthTests(unittest.TestCase):
    def test_days_in_month(self):
        self.assertEqual(days_in_month("2026-11"), 30)
        self.assertEqual(days_in_month("2028-02"), 29)

    def test_employed_in_month(self):
        self.assertTrue(employed_in_month("2026-11-30", "", "2026-11"))
        self.assertFalse(employed_in_month("2026-12-01", "", "2026-11"))
        self.assertTrue(employed_in_month("2020-01-01", "2026-11-01", "2026-11"))
        self.assertFalse(employed_in_month("2020-01-01", "2026-10-31", "2026-11"))

    def test_joined_mid_month(self):
        self.assertTrue(joined_mid_month("2026-11-18", "2026-11"))
        self.assertFalse(joined_mid_month("2026-11-01", "2026-11"))
        self.assertFalse(joined_mid_month("2026-11-18", "2026-12"))


class WarningTests(unittest.TestCase):
    def test_normal_row_has_no_warning(self):
        self.assertEqual(warnings(record()), [])

    def test_no_input(self):
        self.assertEqual(warnings(None), ["No input entered for this month"])

    def test_ot_limit_counts_both_types(self):
        self.assertEqual(warnings(record(normal_ot_hours=40)), [])
        self.assertIn("above the limit", warnings(record(normal_ot_hours=30, premium_ot_hours=11))[0])

    def test_too_many_days(self):
        self.assertEqual(warnings(record(days_worked=27, unpaid_leave_days=3)), [])
        self.assertIn("31 days entered", warnings(record(unpaid_leave_days=1))[0])

    def test_mid_month_joiner(self):
        self.assertEqual(warnings(record(days_worked=13), "2026-11-18"),
                         ["Pro-rata from 18 Nov 2026"])


class ParseTests(unittest.TestCase):
    def test_blank_numbers_count_as_zero(self):
        data, errors = parse_input({"days_worked": "30"})
        self.assertEqual(errors, [])
        self.assertEqual(data["normal_ot_hours"], 0)

    def test_text_in_number_field(self):
        _, errors = parse_input({"days_worked": "thirty"})
        self.assertIn("must be a number", errors[0])

    def test_bad_numbers(self):
        for value in ("-1", "32", "nan", "inf", True):
            self.assertTrue(parse_input({"days_worked": value})[1], value)

    def test_days_worked_required(self):
        self.assertIn("required", parse_input({"normal_ot_hours": 5})[1][0])

    def test_blank_row(self):
        self.assertTrue(is_blank({"days_worked": None, "notes": " "}))
        self.assertFalse(is_blank({"days_worked": 0}))


if __name__ == "__main__":
    unittest.main()
