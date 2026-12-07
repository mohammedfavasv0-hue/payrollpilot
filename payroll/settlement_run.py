"""Save, approve and pay final settlements."""
import json
from decimal import Decimal

import db
from payroll.advances import balance, instalment_due, status_for
from payroll.provision import held_balances
from payroll.run import now
from payroll.salary import to_aed
from payroll.settlement import calculate_settlement, journal_lines, payment_lines


class SettlementError(Exception):
    """An action that is not allowed. The message is shown to the user."""


def salary_in_payroll(connection, emp_code, month):
    """True if an approved payroll for the month already includes the employee."""
    run = db.get_run(connection, month)
    if not run or run["status"] == "Draft":
        return False
    return any(json.loads(text)["emp_code"] == emp_code
               for text in db.run_line_data(connection, run["id"]))


def advance_balances(connection, emp_code, values):
    """What the settlement must recover, per advance.

    If the final month's salary goes through payroll (no unpaid salary days),
    that payroll takes its own instalment first.
    """
    month = values["last_day"][:7]
    payroll_will_recover = (not values["unpaid_salary_days"]
                            and not salary_in_payroll(connection, emp_code, month))
    history = db.recoveries_by_advance(connection)
    result = []
    for advance in db.all_advances(connection):
        if advance["emp_code"] != emp_code:
            continue
        recoveries = history.get(advance["id"], [])
        owed = balance(advance, recoveries)
        pending = (instalment_due(advance, recoveries, month)
                   if payroll_will_recover else Decimal("0.00"))
        if owed - pending > 0:
            result.append({"advance": advance, "amount": owed - pending, "pending": pending})
    return result


def calculate(connection, values):
    """Live calculation for a draft or a form."""
    employee = db.get_employee(connection, values["emp_code"])
    unpaid = (db.unpaid_leave_total(connection, values["emp_code"], values["last_day"][:7])
              + values["earlier_unpaid_days"])
    owed = advance_balances(connection, values["emp_code"], values)
    return calculate_settlement(
        employee, values, unpaid, sum((a["amount"] for a in owed), Decimal("0.00")),
        db.get_settings(connection)["cap_base"])


def to_decimals(value):
    """Money was saved as text; turn it back into Decimal."""
    if isinstance(value, dict):
        return {key: to_decimals(item) for key, item in value.items()}
    if isinstance(value, str) and value.lstrip("-").replace(".", "", 1).isdigit():
        return Decimal(value)
    return value


def result_for(connection, settlement):
    """Approved settlements show the frozen figures."""
    if settlement["status"] == "Draft":
        return calculate(connection, settlement)
    return to_decimals(json.loads(settlement["result"]))


def check_inputs(connection, values, settlement_id=None):
    """Rules that need the database. Returns an error message or None."""
    employee = db.get_employee(connection, values["emp_code"])
    if not employee:
        return "Choose an employee."
    if values["last_day"] < employee["joining_date"]:
        return "The last working day cannot be before the joining date."
    if any(s["emp_code"] == values["emp_code"] and s["id"] != settlement_id
           for s in db.all_settlements(connection)):
        return "This employee already has a settlement."
    if values["unpaid_salary_days"] and salary_in_payroll(
            connection, values["emp_code"], values["last_day"][:7]):
        return "This month's salary is already in an approved payroll. Set unpaid salary days to 0."
    return None


def approve_settlement(connection, settlement_id):
    """Freeze the figures, recover advances and mark the employee as Left.

    The caller commits.
    """
    settlement = db.get_settlement(connection, settlement_id)
    if not settlement or settlement["status"] != "Draft":
        raise SettlementError("Only a draft settlement can be approved.")
    problem = check_inputs(connection, settlement, settlement_id)
    if problem:
        raise SettlementError(problem)
    code, month = settlement["emp_code"], settlement["last_day"][:7]
    owed = advance_balances(connection, code, settlement)
    if any(item["pending"] for item in owed):
        raise SettlementError(
            f"Approve the {month} payroll first (it recovers this month's instalment), "
            "or enter unpaid salary days to pay the salary here.")

    result = calculate(connection, settlement)
    provision_month, held = held_balances(connection)
    for item in owed:
        advance = item["advance"]
        db.insert_recovery(connection, advance["id"], f"{month}-FS", float(item["amount"]))
        recoveries = db.recoveries_by_advance(connection)[advance["id"]]
        db.set_advance_status(connection, advance["id"], status_for(advance, recoveries))
    db.update_employee(connection, code,
                       {"status": "Left", "exit_date": settlement["last_day"]})
    db.save_settlement(connection, {
        "status": "Approved", "approved_at": now(), "provision_month": provision_month,
        "provision_held": float(to_aed(held[code]["liability"])) if code in held else 0,
        "result": json.dumps(result, default=str)}, settlement_id)


def mark_settlement_paid(connection, settlement_id):
    settlement = db.get_settlement(connection, settlement_id)
    if not settlement or settlement["status"] != "Approved":
        raise SettlementError("Only an approved settlement can be marked as paid.")
    db.save_settlement(connection, {"status": "Paid", "paid_at": now()}, settlement_id)


def settlement_entries(connection):
    """Journal entries for approved and paid settlements."""
    entries = []
    for s in db.all_settlements(connection):
        if s["status"] == "Draft":
            continue
        result = result_for(connection, s)
        month = s["last_day"][:7]
        entries.append({
            "kind": "settlement", "number": f"FS-{s['id']:04d}", "month": month,
            "date": s["approved_at"][:10], "notes": f"Final settlement for {s['full_name']}",
            "lines": journal_lines(result, s["department"], s["provision_held"])})
        if s["status"] == "Paid":
            entries.append({
                "kind": "settlement payment", "number": f"FS-{s['id']:04d}-P", "month": month,
                "date": s["paid_at"][:10], "notes": f"Settlement payment to {s['full_name']}",
                "lines": payment_lines(result["total"])})
    return entries
