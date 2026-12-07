"""What is asked of the AI, and the template text used in offline mode.

Each function returns (text, from_ai). Only emp_code, first name and numbers are sent.
"""
import json
import re

from payroll import ai, ai_checks
from payroll.insights import net_changes, ot_hours
from payroll.run import totals

TEMPLATES = {
    "basic_change": "A jump this large is often a typing mistake. Check it against the "
                    "contract or salary letter.",
    "negative_net": "Deductions are bigger than the pay. Reduce or postpone a deduction.",
    "iban": "The bank cannot pay without a valid IBAN. Ask for a bank letter and update it.",
    "duplicate_iban": "Two people paid into one account can mean fraud. Confirm both bank "
                      "letters before paying.",
    "ghost": "Someone is being paid with no sign of work. Confirm they are employed and "
             "check the attendance.",
    "high_net": "This pay is far above the person's usual pay. Check salary, overtime and "
                "incentive.",
    "ot": "Check the overtime was approved and entered correctly.",
    "no_input": "Without attendance, full pay is assumed. Enter this month's attendance.",
    "pro_rata": "They joined or left during the month, so only part is paid. Check the dates.",
    "unpaid_leave": "Pay is lower because of unpaid leave. Check the leave was really unpaid.",
    "scheme": "The incentive is not in this payroll until the scheme is approved.",
    "department_cost": "Look at new joiners, salary changes, overtime and incentives in this "
                       "department.",
}

EXPLANATIONS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["explanations"],
    "properties": {"explanations": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "text"],
        "properties": {"id": {"type": "integer"}, "text": {"type": "string"}}}}},
}

EXAMPLE_QUESTIONS = [
    "Why is net pay different from last month?",
    "Who has the most overtime?",
    "Which employees are blocked and why?",
]
NOT_IN_DATA = "That answer is not in this month's payroll data."


def first_name(line):
    return line["full_name"].split()[0]


def explain_issues(connection, issues):
    """One line per issue, all in one request. Returns (list of texts, from_ai)."""
    texts = [TEMPLATES.get(i.get("check"), "Check this before approving.") for i in issues]
    if not issues:
        return texts, False
    data = [{"id": number, "level": i["level"], "emp_code": i.get("emp_code", ""),
             "first_name": i["full_name"].split()[0] if i.get("full_name") else "",
             "department": i.get("department", ""), "reason": i["reason"]}
            for number, i in enumerate(issues)]
    answer = ai.ask(connection, "For each payroll issue, write one short sentence (at most 25 "
                    "words) saying why it matters and what to check.", data, EXPLANATIONS_SCHEMA)
    if answer is None:
        return texts, False
    try:
        for item in json.loads(answer)["explanations"]:
            if 0 <= item["id"] < len(texts):
                texts[item["id"]] = item["text"]
    except (ValueError, KeyError, TypeError):
        return texts, False
    return texts, True


def explain_payslip(connection, line, before, previous_label):
    """Net pay compared with last month."""
    changes = net_changes(line, before) if before else []
    data = {"emp_code": line["emp_code"], "first_name": first_name(line),
            "net_pay": line["net_pay"], "previous_month": previous_label,
            "previous_net_pay": before["net_pay"] if before else None,
            "difference": line["net_pay"] - before["net_pay"] if before else None,
            "changes_in_parts_of_net_pay": dict(changes),
            "breakdown": line["breakdown"]}
    answer = ai.ask(connection, "Explain this employee's net pay compared with last month in "
                    "2 to 4 sentences.", data)
    if answer:
        return answer, True

    name = f"{first_name(line)}'s net pay is AED {line['net_pay']:,.2f}"
    if not before:
        return f"{name}. There is no earlier approved payroll to compare with.", False
    difference = line["net_pay"] - before["net_pay"]
    if not difference:
        return f"{name}, the same as in {previous_label}.", False
    parts = ", ".join(f"{label} {'+' if amount > 0 else '-'}AED {abs(amount):,.2f}"
                      for label, amount in changes)
    return (f"{name}, AED {abs(difference):,.2f} {'more' if difference > 0 else 'less'} than "
            f"in {previous_label} (AED {before['net_pay']:,.2f}). What changed: {parts}."), False


def payroll_data(lines, previous, status):
    """The month as structured data for the question box. No bank or ID details."""
    before = {l["emp_code"]: l for l in previous["lines"]} if previous else {}
    employees = []
    for line in lines:
        old = before.get(line["emp_code"])
        employees.append({
            "emp_code": line["emp_code"], "first_name": first_name(line),
            "department": line["department"], "basic_salary": line["basic_salary"],
            "ot_hours": line["normal_ot_hours"] + line["premium_ot_hours"],
            "ot_pay": line["normal_ot_pay"] + line["premium_ot_pay"],
            "incentive": line["incentive"], "unpaid_deduction": line["unpaid_deduction"],
            "advance_recovery": line["advance_recovery"], "net_pay": line["net_pay"],
            "previous_net_pay": old["net_pay"] if old else None,
            "net_difference": line["net_pay"] - old["net_pay"] if old else None,
            "status": line["status"], "issues": [i["reason"] for i in line["issues"]]})
    return {
        "status": status, "employee_count": len(lines), "totals": totals(lines),
        "total_ot_hours": ot_hours(lines),
        "cost_by_department": ai_checks.department_costs(lines),
        "previous_month": previous["month"] if previous else None,
        "previous_totals": totals(previous["lines"]) if previous else None,
        "employees": employees}


def offline_answer(question, lines, previous):
    """Answers a few common questions from the figures."""
    text = question.lower()
    sums = totals(lines)

    def describe(line):
        return f"{first_name(line)} ({line['emp_code']})"

    if "blocked" in text or "blocker" in text:
        found = [f"{describe(l)}: " + " ".join(i["reason"] for i in l["issues"]
                                              if i["level"] == "Blocker")
                 for l in lines if l["status"] == "Blocked"]
        return " | ".join(found) or "No employee is blocked."
    if "overtime" in text or re.search(r"\bot\b", text):
        top = max(lines, key=lambda l: l["normal_ot_hours"] + l["premium_ot_hours"])
        hours = top["normal_ot_hours"] + top["premium_ot_hours"]
        return (f"{describe(top)} has the most overtime: {hours:g} hours. "
                f"The total is {ot_hours(lines):g} hours.")
    if previous and any(w in text for w in ("different", "change", "last month", "higher")):
        old = totals(previous["lines"])["net"]
        before = {l["emp_code"]: l for l in previous["lines"]}
        moves = sorted(((l["net_pay"] - before[l["emp_code"]]["net_pay"], l) for l in lines
                        if l["emp_code"] in before), key=lambda m: abs(m[0]), reverse=True)[:3]
        details = ", ".join(f"{describe(l)} {amount:+,.2f}" for amount, l in moves if amount)
        return (f"Net pay is AED {sums['net']:,.2f}, compared with AED {old:,.2f} last month. "
                f"Biggest changes: {details or 'none'}.")
    for line in lines:
        if line["emp_code"].lower() in text or first_name(line).lower() in text.split():
            return (f"{describe(line)}: net pay AED {line['net_pay']:,.2f}, "
                    f"status {line['status']}.")
    if "total" in text or "net pay" in text:
        return (f"Gross AED {sums['gross']:,.2f}, incentives AED {sums['incentives']:,.2f}, "
                f"deductions AED {sums['deductions']:,.2f}, net AED {sums['net']:,.2f}.")
    return f"{NOT_IN_DATA} (Offline mode answers only simple questions.)"


def answer_question(connection, question, lines, previous, status):
    data = {**payroll_data(lines, previous, status), "question": question}
    answer = ai.ask(connection, "Answer the question in the \"question\" field using only this "
                    "payroll data, in at most 4 sentences. If the data does not contain the "
                    f"answer, reply: {NOT_IN_DATA}", data)
    if answer:
        return answer, True
    return offline_answer(question, lines, previous), False


def summary_bullets(facts):
    """The template version of the owner's summary."""
    bullets = [f"Total payroll cost for {facts['month_label']} is AED {facts['total_cost']:,.2f} "
               f"for {facts['employees']} employees ({facts['status'].lower()})."]
    if facts["cost_change"] is not None:
        reasons = "; ".join(f"{r['full_name'].split()[0]} ({r['emp_code']}) {r['change']:+,.2f}, "
                            f"{r['why']}" for r in facts["reasons"])
        direction = "up" if facts["cost_change"] >= 0 else "down"
        bullets.append(f"Cost is {direction} AED {abs(facts['cost_change']):,.2f} on "
                       f"{facts['previous_label']}.")
        if reasons:
            bullets.append(f"Top reasons: {reasons}.")
    bullets.append(f"Open issues: {facts['blockers']} blockers and {facts['reviews']} items "
                   "to review.")
    kind = "posted" if facts["provision_posted"] else "estimate, not posted"
    bullets.append(f"Gratuity provision is AED {facts['provision_total']:,.2f}, movement "
                   f"AED {facts['provision_movement']:+,.2f} ({kind}).")
    if facts["settlements"]:
        due = "; ".join(f"{s['full_name'].split()[0]} ({s['emp_code']}) AED {s['amount']:,.2f} "
                        f"due {s['due_date']}" for s in facts["settlements"])
        bullets.append(f"Settlements to pay: {due}.")
    else:
        bullets.append("No final settlements are due.")
    return bullets


def monthly_summary(connection, facts):
    """Returns (list of bullets, from_ai)."""
    def person(item):
        return {**{k: v for k, v in item.items() if k != "full_name"},
                "first_name": item["full_name"].split()[0]}

    keys = ("month_label", "status", "employees", "total_cost", "previous_label",
            "previous_cost", "cost_change", "blockers", "reviews", "provision_total",
            "provision_movement", "provision_posted")
    data = {**{k: facts[k] for k in keys},
            "top_reasons_for_change": [person(r) for r in facts["reasons"]],
            "settlements_due": [person(s) for s in facts["settlements"]]}
    answer = ai.ask(connection, "Write a monthly payroll summary for the company owner as 4 to 6 "
                    "short bullet points, one per line, each starting with \"- \". Cover total "
                    "cost, the change from last month and the top 3 reasons, open issues, the "
                    "gratuity provision movement and settlements due. All amounts are AED.", data)
    if answer:
        bullets = [line.strip().lstrip("-*• ").strip() for line in answer.splitlines()]
        return [b for b in bullets if b][:6], True
    return summary_bullets(facts), False
