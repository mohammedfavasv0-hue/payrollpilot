"""AI review: the new checks, offline mode, privacy and the audit log.

The API is always mocked: these tests never make a real call.
"""
import json
import unittest
from decimal import Decimal
from unittest import mock

import db
import seed
from payroll import ai, ai_checks, ai_text, fixes
from payroll.insights import dashboard_facts
from payroll.run import PayrollError, approve, build_lines, create_draft, load_run, previous_run

IBAN = "AE070330000000000000001"


def line(code="EMP001", department="Admin", net=1000, iban=IBAN, **more):
    amount = Decimal(net)
    return {"emp_code": code, "department": department, "net_pay": amount, "iban": iban,
            "earned_gross": amount, "monthly_gross": amount, "normal_ot_pay": Decimal(0),
            "premium_ot_pay": Decimal(0), "incentive": Decimal(0),
            "unpaid_deduction": Decimal(0), **more}


class CheckTests(unittest.TestCase):
    def test_net_more_than_twice_the_average(self):
        found = ai_checks.high_net_pay(line(net=2001), [900, 1100])
        self.assertEqual((found["level"], found["emp_code"]), ("Review", "EMP001"))
        self.assertIsNone(ai_checks.high_net_pay(line(net=2000), [900, 1100]))
        self.assertIsNone(ai_checks.high_net_pay(line(net=9000), []))

    def test_shared_iban_blocks_both(self):
        found = ai_checks.duplicate_ibans(
            [line("EMP001"), line("EMP002", iban="ae07 0330 0000 0000 0000 001"),
             line("EMP003", iban=""), line("EMP004", iban="")])
        self.assertEqual([(f["emp_code"], f["level"]) for f in found],
                         [("EMP001", "Blocker"), ("EMP002", "Blocker")])

    def test_ghost_employee(self):
        nothing = {"days_worked": 0, "paid_leave_days": 0}
        self.assertEqual(ai_checks.ghost_employee(line(), nothing)["level"], "Blocker")
        self.assertIsNone(ai_checks.ghost_employee(line(), {**nothing, "paid_leave_days": 30}))
        self.assertIsNone(ai_checks.ghost_employee(line(unpaid_deduction=Decimal(1000)), nothing))
        self.assertIsNone(ai_checks.ghost_employee(line(), None))

    def test_department_cost_up_more_than_20_percent(self):
        before = [line(net=1000), line("EMP002", "Sales", 1000)]
        found = ai_checks.department_cost_rise(
            [line(net=1201), line("EMP002", "Sales", 1200)], before)
        self.assertEqual([(f["department"], f["level"]) for f in found], [("Admin", "Review")])


class DemoData(unittest.TestCase):
    """The seeded demo company, with no real API key."""

    def setUp(self):
        self.connection = db.connect(":memory:")
        self.addCleanup(self.connection.close)
        seed.run_all(self.connection)
        self.key = mock.patch.object(ai, "api_key", return_value="")
        self.api_key = self.key.start()
        self.addCleanup(self.key.stop)
        self.claude = mock.patch.object(ai, "call_claude", return_value="Mocked answer.")
        self.call = self.claude.start()
        self.addCleanup(self.claude.stop)
        create_draft(self.connection, "2026-11")

    def lines(self):
        return load_run(self.connection, "2026-11")["lines"]

    def rashid(self):
        return next(l for l in self.lines() if l["full_name"] == "Rashid Khan")

    def everything(self):
        """Call every AI feature once."""
        lines, previous = self.lines(), previous_run(self.connection, "2026-11")
        issues = [{**i, "emp_code": l["emp_code"], "full_name": l["full_name"]}
                  for l in lines for i in l["issues"]]
        question = f"Is {IBAN} Ravi Menon's account? ID 10000000000001"
        return [
            ai_text.explain_issues(self.connection, issues),
            ai_text.explain_payslip(self.connection, self.rashid(), None, ""),
            ai_text.answer_question(self.connection, question, lines, previous, "Draft"),
            ai_text.monthly_summary(self.connection,
                                    dashboard_facts(self.connection, "2026-11"))]


class OfflineTests(DemoData):
    def test_everything_works_without_a_key(self):
        results = self.everything()
        self.call.assert_not_called()
        self.assertTrue(all(text and not from_ai for text, from_ai in results))
        self.assertTrue(4 <= len(results[3][0]) <= 6)

    def test_a_failed_call_falls_back_to_the_template(self):
        self.api_key.return_value = "test-key"
        self.call.side_effect = RuntimeError("no network")
        with self.assertLogs("payroll.ai", "WARNING"):
            results = self.everything()
        self.assertFalse(any(from_ai for _, from_ai in results))

    def test_example_questions_are_answered(self):
        lines, previous = self.lines(), previous_run(self.connection, "2026-11")
        for question in ai_text.EXAMPLE_QUESTIONS:
            self.assertNotIn(ai_text.NOT_IN_DATA,
                             ai_text.offline_answer(question, lines, previous))
        self.assertIn(ai_text.NOT_IN_DATA,
                      ai_text.offline_answer("What is the weather?", lines, previous))

    def test_runs_saved_before_this_module_still_open(self):
        old = [{"level": "Blocker", "reason": "IBAN is missing."}]
        self.assertTrue(ai_text.explain_issues(self.connection, old)[0][0])

    def test_history_gives_six_months(self):
        self.assertEqual(len(db.locked_months(self.connection)), 6)
        facts = dashboard_facts(self.connection, "2026-11")
        self.assertEqual(len(facts["cost_by_month"]), 6)
        self.assertIn("high_net", [i["check"] for i in self.rashid()["issues"]])


class PrivacyTests(DemoData):
    def test_no_iban_wps_id_or_full_name_in_any_prompt(self):
        self.api_key.return_value = "test-key"
        self.everything()
        self.assertEqual(self.call.call_count, 4)
        prompts = " ".join(c.args[0] for c in self.call.call_args_list)
        self.assertNotIn("AE07", prompts)
        for row in self.connection.execute("SELECT * FROM employees").fetchall():
            for secret in (row["iban"], row["wps_person_id"], row["full_name"]):
                if secret:
                    self.assertNotIn(secret, prompts)

    def test_same_question_is_asked_only_once(self):
        self.api_key.return_value = "test-key"
        for _ in range(2):
            answer = ai_text.explain_payslip(self.connection, self.rashid(), None, "")
        self.assertEqual(answer, ("Mocked answer.", True))
        self.assertEqual(self.call.call_count, 1)

    def test_explanations_are_matched_by_id(self):
        self.api_key.return_value = "test-key"
        self.call.return_value = json.dumps({"explanations": [{"id": 0, "text": "AI line"}]})
        issues = [{"check": "iban", "level": "Blocker", "reason": "IBAN is missing."}] * 2
        texts, from_ai = ai_text.explain_issues(self.connection, issues)
        self.assertEqual(texts, ["AI line", ai_text.TEMPLATES["iban"]])
        self.assertTrue(from_ai)


class FixTests(DemoData):
    def basic(self):
        return db.get_employee(self.connection, self.rashid()["emp_code"])["basic_salary"]

    def decide(self, action, old="80000.00"):
        fixes.decide(self.connection, "2026-11", self.rashid()["emp_code"], old, action)

    def test_fix_changes_the_salary_and_is_logged(self):
        self.decide("fix")
        self.assertEqual(self.basic(), 8000)
        self.assertEqual([i["check"] for i in self.rashid()["issues"]], ["scheme"])
        entry = db.audit_entries(self.connection, "2026-11")[0]
        self.assertEqual((entry["user"], entry["action"], entry["old_value"], entry["new_value"]),
                         ("HR Admin", "fix", "80000.00", "8000.00"))
        self.assertTrue(entry["at"])

    def test_keep_changes_no_number_and_is_logged(self):
        self.decide("keep")
        self.assertEqual(self.basic(), 80000)
        self.assertEqual(self.rashid()["status"], "Review")
        self.assertEqual(db.audit_entries(self.connection, "2026-11")[0]["action"], "keep")

    def test_out_of_date_or_locked_changes_nothing(self):
        with self.assertRaises(PayrollError):
            self.decide("fix", old="1.00")
        approve(self.connection, "2026-11", allow_blockers=True)
        with self.assertRaisesRegex(PayrollError, "locked"):
            self.decide("fix")
        self.assertEqual(db.audit_entries(self.connection, "2026-11"), [])


if __name__ == "__main__":
    unittest.main()
