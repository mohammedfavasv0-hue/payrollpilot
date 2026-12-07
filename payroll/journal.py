"""Payroll journal entries, built from the frozen lines of an approved run.

Approved lines never change, so the entries are worked out when needed
instead of being stored separately.
"""
import csv
from datetime import date
from decimal import Decimal
from io import StringIO

from payroll.attendance_checks import days_in_month

ZERO = Decimal("0.00")
SALARIES = "Salaries & Wages"
OVERTIME = "Overtime Expense"
INCENTIVE = "Incentive Expense"
ADVANCES = "Employee Advances"
PAYABLE = "Salaries Payable"
BANK = "Bank"

CSV_HEADERS = ["Journal Date", "Journal Number", "Reference Number", "Notes", "Currency",
               "Account", "Description", "Debit", "Credit", "Cost Center"]


def line(account, cost_centre="", debit=ZERO, credit=ZERO):
    # A negative amount belongs on the other side.
    if debit < 0:
        debit, credit = ZERO, -debit
    elif credit < 0:
        debit, credit = -credit, ZERO
    return {"account": account, "cost_centre": cost_centre, "debit": debit, "credit": credit}


def accrual_lines(payroll_lines):
    """Expenses by department, against advances recovered and salaries payable."""
    lines = []
    departments = sorted({p["department"] for p in payroll_lines})
    for account, amount in (
            (SALARIES, lambda p: p["earned_gross"] - p["unpaid_deduction"]),
            (OVERTIME, lambda p: p["normal_ot_pay"] + p["premium_ot_pay"]),
            (INCENTIVE, lambda p: p["incentive"])):
        for department in departments:
            total = sum((amount(p) for p in payroll_lines if p["department"] == department), ZERO)
            if total:
                lines.append(line(account, department, debit=total))
    recovered = sum((p["advance_recovery"] for p in payroll_lines), ZERO)
    if recovered:
        lines.append(line(ADVANCES, credit=recovered))
    lines.append(line(PAYABLE, credit=sum((p["net_pay"] for p in payroll_lines), ZERO)))
    return lines


def payment_lines(payroll_lines):
    net = sum((p["net_pay"] for p in payroll_lines), ZERO)
    return [line(PAYABLE, debit=net), line(BANK, credit=net)]


def totals(lines):
    return (sum((l["debit"] for l in lines), ZERO), sum((l["credit"] for l in lines), ZERO))


def is_balanced(lines):
    debit, credit = totals(lines)
    return debit == credit


def entries_for_run(run):
    """The entries of one run: none for a draft, accrual, then payment once paid."""
    if run["status"] == "Draft":
        return []
    month = run["month"]
    compact = month.replace("-", "")
    name = date.fromisoformat(f"{month}-01").strftime("%B %Y")
    entries = [{
        "kind": "accrual", "number": f"PAY-{compact}", "month": month,
        "date": f"{month}-{days_in_month(month):02d}",
        "notes": f"Payroll accrual for {name}", "lines": accrual_lines(run["lines"]),
    }]
    if run["status"] == "Paid":
        entries.append({
            "kind": "payment", "number": f"PAY-{compact}-P", "month": month,
            "date": run["paid_at"][:10], "notes": f"Salary payment for {name}",
            "lines": payment_lines(run["lines"]),
        })
    return entries


def to_csv(entry):
    """CSV for a manual journal import."""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_HEADERS)
    for item in entry["lines"]:
        writer.writerow([
            entry["date"], entry["number"], entry["number"], entry["notes"], "AED",
            item["account"], entry["notes"], item["debit"] or "", item["credit"] or "",
            item["cost_centre"]])
    return output.getvalue()
