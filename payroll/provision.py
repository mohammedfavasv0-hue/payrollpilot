"""Monthly gratuity provision: what the company would owe if everyone left at month end."""
from decimal import Decimal

import db
from payroll.attendance_checks import days_in_month
from payroll.gratuity import ZERO, calculate_gratuity
from payroll.journal import line
from payroll.run import load_run
from payroll.salary import to_aed, total_salary
from payroll.settlement import GRATUITY_EXPENSE, PROVISION


class ProvisionError(Exception):
    """An action that is not allowed. The message is shown to the user."""


def month_end(month):
    return f"{month}-{days_in_month(month):02d}"


def held_balances(connection, before_month=None):
    """Provision currently held per employee, from the last posted month.

    Returns (posted month or "", {emp_code: line}). An approved settlement that
    already released an employee's provision brings the balance to 0.
    """
    months = [m for m in db.provision_months(connection)
              if before_month is None or m < before_month]
    if not months:
        return "", {}
    last = months[-1]
    released = {s["emp_code"] for s in db.all_settlements(connection)
                if s["status"] != "Draft" and s["provision_month"] == last}
    return last, {
        row["emp_code"]: {**row, "liability": 0 if row["emp_code"] in released
                          else row["liability"]}
        for row in db.provision_for(connection, last)}


def calculate_provision(connection, month):
    """One row per employee: liability at month end and movement since last posting.

    Gratuity accrues from day one here (no 1-year minimum).
    """
    end = month_end(month)
    cap_base = db.get_settings(connection)["cap_base"]
    _, previous = held_balances(connection, month)
    # Use the salaries of the month's approved payroll, so that a later change
    # (or typo) in the employee record does not alter a past month.
    run = load_run(connection, month)
    paid = ({l["emp_code"]: l for l in run["lines"]}
            if run and run["status"] != "Draft" else {})

    rows = {}
    for employee in connection.execute("SELECT * FROM employees ORDER BY emp_code").fetchall():
        salary = paid.get(employee["emp_code"], employee)
        # Active at month end: joined, and not left on or before that day.
        if employee["joining_date"] > end or (employee["exit_date"]
                                              and employee["exit_date"] <= end):
            continue
        code = employee["emp_code"]
        result = calculate_gratuity(
            salary["basic_salary"], employee["joining_date"], end,
            db.unpaid_leave_total(connection, code, month), total_salary(salary),
            cap_base, minimum_years=0)
        rows[code] = {"month": month, "emp_code": code, "full_name": employee["full_name"],
                      "department": employee["department"], "liability": result["total"]}

    # Anyone who left without a settlement has their provision released.
    for code, old in previous.items():
        if code not in rows and old["liability"]:
            rows[code] = {**old, "month": month, "liability": ZERO}
    for code, row in rows.items():
        before = to_aed(previous[code]["liability"]) if code in previous else ZERO
        row["previous"] = before
        row["movement"] = row["liability"] - before
    return list(rows.values())


def post_provision(connection, month):
    """Save the month's provision. The caller commits."""
    months = db.provision_months(connection)
    if months and month <= months[-1]:
        raise ProvisionError(f"The provision is already posted up to {months[-1]}.")
    rows = calculate_provision(connection, month)
    if not rows:
        raise ProvisionError("There is nothing to post for this month.")
    db.insert_provision(connection, [
        {**row, "liability": float(row["liability"]), "movement": float(row["movement"])}
        for row in rows])


def undo_provision(connection, month):
    """Remove the latest posting, if no settlement has used it."""
    months = db.provision_months(connection)
    if not months or month != months[-1]:
        raise ProvisionError("Only the latest posted month can be undone.")
    if any(s["status"] != "Draft" and s["provision_month"] == month
           for s in db.all_settlements(connection)):
        raise ProvisionError("An approved settlement has used this provision.")
    db.delete_provision(connection, month)


def provision_entries(connection):
    """One journal entry per posted month, split by department."""
    entries = []
    for month in reversed(db.provision_months(connection)):
        by_department = {}
        for row in db.provision_for(connection, month):
            by_department[row["department"]] = (
                by_department.get(row["department"], Decimal("0.00")) + to_aed(row["movement"]))
        changes = [(d, amount) for d, amount in sorted(by_department.items()) if amount]
        if changes:
            entries.append({
                "kind": "provision", "number": f"GRAT-{month.replace('-', '')}",
                "month": month, "date": month_end(month),
                "notes": f"Gratuity provision for {month}",
                "lines": [line(GRATUITY_EXPENSE, d, debit=a) for d, a in changes]
                + [line(PROVISION, d, credit=a) for d, a in changes],
            })
    return entries
