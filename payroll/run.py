"""Create, read and approve monthly payroll runs.

A run stores a snapshot of every amount, so later changes to employees,
attendance or settings never change an approved month.
"""
import json
from datetime import datetime
from decimal import Decimal

import db
from payroll import ai_checks
from payroll.advances import balance, get_due_recoveries, record_recovery
from payroll.attendance_checks import employed_in_month
from payroll.calc import calculate_pay
from payroll.checks import REVIEW, check_line, status_of
from payroll.incentive_run import for_payroll
from payroll.salary import SALARY_FIELDS, to_aed

SNAPSHOT_FIELDS = ("emp_code", "full_name", "department", "designation", "joining_date",
                   "exit_date", "bank_name", "iban", "wps_person_id", *SALARY_FIELDS)
MONEY_FIELDS = (*SALARY_FIELDS, "monthly_gross", "earned_gross", "normal_ot_pay",
                "premium_ot_pay", "incentive", "unpaid_deduction", "advance_recovery", "net_pay")


class PayrollError(Exception):
    """A payroll action that is not allowed. The message is shown to the user."""


def month_recoveries(connection, month):
    """Advance deductions for the month, by employee: already recorded plus still due."""
    result = get_due_recoveries(month, connection)
    history = db.recoveries_by_advance(connection)
    for advance in db.all_advances(connection):
        recoveries = history.get(advance["id"], [])
        for recovery in recoveries:
            if recovery["month"] == month:
                earlier = [r for r in recoveries if r["month"] < month]
                before = balance(advance, earlier)
                amount = to_aed(recovery["amount_recovered"])
                result.setdefault(advance["emp_code"], []).append({
                    "advance_id": advance["id"], "instalment_due": amount,
                    "balance_before": before, "balance_after": before - amount})
    return result


def build_lines(connection, month):
    """Calculate and check every employee for the month. Saves nothing."""
    settings = db.get_settings(connection)
    inputs = db.month_inputs(connection, month)
    recoveries = month_recoveries(connection, month)
    previous = previous_run(connection, month)
    previous_basic = {l["emp_code"]: l["basic_salary"] for l in previous["lines"]} if previous else {}
    incentives, pending = for_payroll(connection, month)  # only approved schemes are paid

    # Salary already paid in a final settlement must not be paid again.
    settled = {s["emp_code"] for s in db.all_settlements(connection)
               if s["status"] != "Draft" and s["unpaid_salary_days"]
               and s["last_day"][:7] == month}

    past_nets = net_history(connection, month)
    kept = db.kept_values(connection, month)  # values a person confirmed with "Keep as is"

    lines = []
    for row in connection.execute("SELECT * FROM employees ORDER BY emp_code").fetchall():
        employee = dict(row)
        if (not employed_in_month(employee["joining_date"], employee["exit_date"], month)
                or employee["emp_code"] in settled):
            continue
        code = employee["emp_code"]
        record = inputs.get(code)
        items = recoveries.get(code, [])
        line = {field: employee[field] for field in SNAPSHOT_FIELDS}
        line.update(calculate_pay(employee, record, month, settings, items,
                                  incentives.get(code, 0)))
        line["advances"] = [{"advance_id": i["advance_id"], "amount": i["instalment_due"]}
                            for i in items]
        line["issues"] = check_line(line, previous_basic.get(code), record is not None,
                                    float(settings["ot_alert_limit"]), pending.get(code, []))
        extra = (ai_checks.high_net_pay(line, past_nets.get(code, [])),
                 ai_checks.ghost_employee(line, record))
        line["issues"] += [found for found in extra if found]
        confirm_kept(line["issues"], kept, code)
        lines.append(line)

    shared = ai_checks.duplicate_ibans(lines)
    for line in lines:
        line["issues"] += [i for i in shared if i["emp_code"] == line["emp_code"]]
        line["issues"].sort(key=lambda i: i["level"] == REVIEW)  # blockers first
        line["status"] = status_of(line["issues"])
    return lines


def confirm_kept(issues, kept, emp_code):
    """A value that a person confirmed is no longer a blocker, only a review."""
    for found in issues:
        fix = found.get("fix")
        if fix and (emp_code, fix["field"], fix["old"]) in kept:
            found["level"] = REVIEW
            found["reason"] += " Kept as is by HR Admin."
            found["fix"] = None


def net_history(connection, month, count=6):
    """{emp_code: [net pay]} from up to `count` approved months before this one."""
    history = {}
    for earlier in [m for m in db.locked_months(connection) if m < month][:count]:
        for line in load_run(connection, earlier)["lines"]:
            history.setdefault(line["emp_code"], []).append(line["net_pay"])
    return history


def to_json(line):
    # Money (Decimal) is stored as text so that no precision is lost.
    return json.dumps(line, default=str, sort_keys=True)


def from_json(text):
    line = json.loads(text)
    for field in MONEY_FIELDS:
        line[field] = to_aed(line[field])
    for item in (*line["breakdown"], *line["advances"]):
        item["amount"] = Decimal(item["amount"])
    return line


def load_run(connection, month):
    """The saved run with its lines, or None."""
    run = db.get_run(connection, month)
    if run:
        run["lines"] = [from_json(text) for text in db.run_line_data(connection, run["id"])]
    return run


def previous_run(connection, month):
    """The latest approved or paid run before this month, or None."""
    earlier = db.last_locked_month(connection, month)
    return load_run(connection, earlier) if earlier else None


def create_draft(connection, month):
    """Create the month's draft, or recalculate it. The caller commits."""
    run = db.get_run(connection, month)
    if run and run["status"] != "Draft":
        raise PayrollError(f"This month is {run['status'].lower()} and locked.")
    lines = build_lines(connection, month)
    if not lines:
        raise PayrollError("No employees were employed in this month.")
    run_id = run["id"] if run else db.insert_run(connection, month, now())
    db.replace_run_lines(connection, run_id,
                         [(line["emp_code"], to_json(line)) for line in lines])
    return load_run(connection, month)


def approve(connection, month, allow_blockers=False):
    """Lock the draft and record its advance deductions. The caller commits.

    allow_blockers is only for creating seed history.
    """
    run = db.get_run(connection, month)
    if not run or run["status"] != "Draft":
        raise PayrollError("There is no draft to approve for this month.")
    saved = db.run_line_data(connection, run["id"])
    if saved != [to_json(line) for line in build_lines(connection, month)]:
        raise PayrollError("Data has changed since this draft was calculated. "
                           "Press Run payroll, check the figures, then approve.")
    lines = [from_json(text) for text in saved]
    if not allow_blockers and any(line["status"] == "Blocked" for line in lines):
        raise PayrollError("Fix every blocker before approving.")
    for line in lines:
        for item in line["advances"]:
            record_recovery(connection, item["advance_id"], month)
    db.set_run_approved(connection, run["id"], now())


def mark_paid(connection, month):
    """Record that an approved month has been paid. The caller commits."""
    run = db.get_run(connection, month)
    if not run or run["status"] != "Approved":
        raise PayrollError("Only an approved payroll can be marked as paid.")
    db.set_run_paid(connection, run["id"], now())


def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def totals(lines):
    """Summary figures. gross + incentives - deductions = net."""
    zero = Decimal("0.00")
    return {
        "gross": sum((l["earned_gross"] + l["normal_ot_pay"] + l["premium_ot_pay"]
                      for l in lines), zero),
        "incentives": sum((l["incentive"] for l in lines), zero),
        "deductions": sum((l["unpaid_deduction"] + l["advance_recovery"] for l in lines), zero),
        "net": sum((l["net_pay"] for l in lines), zero),
    }
