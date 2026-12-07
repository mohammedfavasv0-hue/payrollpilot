"""Rules for salary advances and loans. Months are "YYYY-MM"; money is AED.

"recoveries" is the list of past recoveries of ONE advance.
"""
from contextlib import closing
from decimal import Decimal

import db
from payroll.salary import to_aed

ZERO = Decimal("0.00")


def total_recovered(recoveries):
    return sum((to_aed(r["amount_recovered"]) for r in recoveries), ZERO)


def balance(advance, recoveries):
    """Amount still to be paid back (never below 0)."""
    return max(to_aed(advance["amount"]) - total_recovered(recoveries), ZERO)


def instalment_due(advance, recoveries, month):
    """What to deduct for this advance in this month."""
    if month < advance["start_month"]:
        return ZERO
    if any(r["month"] == month for r in recoveries):
        return ZERO  # never recover twice in one month
    return min(to_aed(advance["monthly_instalment"]), balance(advance, recoveries))


def status_for(advance, recoveries):
    return "Closed" if balance(advance, recoveries) == ZERO else "Open"


def get_due_recoveries(month, connection=None):
    """Deductions due in a month, by employee code.

    {"EMP013": [{"advance_id": 1, "instalment_due": ..., "balance_before": ...,
                 "balance_after": ...}]}
    This only reads. Use record_recovery to save a deduction.
    """
    if connection is None:
        with closing(db.connect()) as own_connection:
            return get_due_recoveries(month, own_connection)

    history = db.recoveries_by_advance(connection)
    result = {}
    for advance in db.all_advances(connection):
        recoveries = history.get(advance["id"], [])
        due = instalment_due(advance, recoveries, month)
        if due > ZERO:
            before = balance(advance, recoveries)
            result.setdefault(advance["emp_code"], []).append({
                "advance_id": advance["id"],
                "instalment_due": due,
                "balance_before": before,
                "balance_after": before - due,
            })
    return result


def record_recovery(connection, advance_id, month):
    """Save this month's deduction and close the advance if fully paid.

    Returns the amount saved (0 if nothing was due). The caller commits.
    """
    advance = db.get_advance(connection, advance_id)
    recoveries = db.recoveries_by_advance(connection).get(advance_id, [])
    due = instalment_due(advance, recoveries, month)
    if due > ZERO:
        db.insert_recovery(connection, advance_id, month, float(due))
        recoveries = [*recoveries, {"month": month, "amount_recovered": due}]
    db.set_advance_status(connection, advance_id, status_for(advance, recoveries))
    return due
