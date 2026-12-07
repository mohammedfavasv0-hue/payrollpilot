import unittest

from payroll.checks import check_line, status_of


def line(**changes):
    values = {"basic_salary": 8000, "net_pay": 10000, "iban": "AE" + "1" * 21,
              "normal_ot_hours": 0, "premium_ot_hours": 0, "payable_days": None,
              "unpaid_days": 0, "unpaid_deduction": 0}
    return {**values, **changes}


def check(entry, previous=8000, has_input=True):
    issues = check_line(entry, previous, has_input, 40)
    return status_of(issues), " ".join(i["reason"] for i in issues)


class CheckTests(unittest.TestCase):
    def test_ready(self):
        self.assertEqual(check(line()), ("Ready", ""))

    def test_basic_salary_jump_blocks(self):
        status, reason = check(line(basic_salary=80000))
        self.assertEqual(status, "Blocked")
        self.assertIn("+900%", reason)

    def test_30_percent_is_allowed_but_more_is_not(self):
        self.assertEqual(check(line(basic_salary=10400))[0], "Ready")
        self.assertEqual(check(line(basic_salary=10401))[0], "Blocked")
        self.assertEqual(check(line(basic_salary=5000))[0], "Blocked")

    def test_no_previous_month(self):
        self.assertEqual(check(line(basic_salary=80000), previous=None)[0], "Ready")

    def test_other_blockers(self):
        self.assertEqual(check(line(net_pay=-1))[0], "Blocked")
        self.assertEqual(check(line(iban=""))[0], "Blocked")
        self.assertEqual(check(line(iban="AE12"))[0], "Blocked")

    def test_reviews(self):
        for entry, word in ((line(normal_ot_hours=41), "Overtime"),
                            (line(payable_days=13), "Pro-rata"),
                            (line(unpaid_days=3, unpaid_deduction=700), "Unpaid leave")):
            status, reason = check(entry)
            self.assertEqual(status, "Review")
            self.assertIn(word, reason)
        self.assertEqual(check(line(), has_input=False)[0], "Review")


if __name__ == "__main__":
    unittest.main()
