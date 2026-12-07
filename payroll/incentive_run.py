"""Collect incentive data for a month, approve schemes and feed the payroll run."""
import json
from decimal import Decimal

import db
from payroll.attendance_checks import days_in_month, employed_in_month
from payroll.incentives import ZERO, calculate_scheme
from payroll.salary import to_aed

AMOUNTS = ("earned", "payable", "other_amount", "rate", "percent")


class IncentiveError(Exception):
    """An action that is not allowed. The message is shown to the user."""


def slabs_for_month(connection, scheme_id, month):
    """The newest slab version that starts on or before the month."""
    slabs = [s for s in db.scheme_slabs(connection, scheme_id) if s["effective_from"] <= month]
    newest = max((s["effective_from"] for s in slabs), default=None)
    return [s for s in slabs if s["effective_from"] == newest]


def team_members(connection, scheme, month):
    """Return (employees of the department with their inputs, team units)."""
    attendance = db.month_inputs(connection, month)
    entries = db.incentive_inputs(connection, scheme["id"], month)
    members = []
    for row in connection.execute(
            "SELECT * FROM employees WHERE department = ? ORDER BY emp_code",
            (scheme["department"],)).fetchall():
        if employed_in_month(row["joining_date"], row["exit_date"], month):
            record = attendance.get(row["emp_code"])
            members.append({
                **dict(row),
                "days_worked": record["days_worked"] if record else None,
                "input": entries.get(row["emp_code"], {}),
            })
    return members, entries.get("", {}).get("units")  # "" is the whole team


def calculate(connection, scheme, month):
    members, team_units = team_members(connection, scheme, month)
    return calculate_scheme(
        scheme, slabs_for_month(connection, scheme["id"], month), members,
        f"{month}-{days_in_month(month):02d}", team_units)


def is_approved(connection, scheme_id, month):
    approval = db.get_incentive_approval(connection, scheme_id, month)
    return bool(approval) and approval["status"] == "Approved"


def results_for(connection, scheme, month):
    """Approved months show the saved snapshot; others are calculated live."""
    if not is_approved(connection, scheme["id"], month):
        return calculate(connection, scheme, month)
    results = json.loads(db.get_incentive_approval(connection, scheme["id"], month)["results"])
    for result in results:
        for key in AMOUNTS:
            if result[key] is not None:
                result[key] = Decimal(result[key])
    return results


def check_payroll_open(connection, month):
    run = db.get_run(connection, month)
    if run and run["status"] != "Draft":
        raise IncentiveError("The payroll for this month is approved, so incentives are locked.")


def check_editable(connection, scheme_id, month):
    check_payroll_open(connection, month)
    if is_approved(connection, scheme_id, month):
        raise IncentiveError("This scheme is approved for the month. Reopen it to make changes.")


def approve_scheme(connection, scheme, month, approved_at):
    """Freeze the month's amounts. The caller commits."""
    check_editable(connection, scheme["id"], month)
    if not scheme["active"] or scheme["effective_from"] > month:
        raise IncentiveError("This scheme is not active for this month.")
    results = calculate(connection, scheme, month)
    if not results:
        raise IncentiveError("There are no employees to pay in this scheme.")
    db.save_incentive_approval(connection, scheme["id"], month, "Approved", approved_at,
                               json.dumps(results, default=str))


def reopen_scheme(connection, scheme, month):
    check_payroll_open(connection, month)
    db.save_incentive_approval(connection, scheme["id"], month, "Draft", "", "")


def for_payroll(connection, month):
    """Return (approved amounts, names of unapproved schemes), both by employee."""
    amounts, pending = {}, {}
    for scheme in db.all_schemes(connection):
        approved = is_approved(connection, scheme["id"], month)
        if not approved and (not scheme["active"] or scheme["effective_from"] > month):
            continue
        for result in results_for(connection, scheme, month):
            code, payable = result["emp_code"], to_aed(result["payable"])
            if not payable:
                continue
            if approved:
                amounts[code] = amounts.get(code, ZERO) + payable
            else:
                pending.setdefault(code, []).append(scheme["name"])
    return amounts, pending
