"""Extra smart checks. Plain Python: no AI, no Flask, no SQL.

Every check returns {"check", "level", "emp_code", "department", "reason", "fix"}.
emp_code is "" for a department check. fix is None when nothing can be suggested.
"""
from decimal import Decimal

from payroll.checks import BLOCKER, REVIEW
from payroll.salary import to_aed
from payroll.validators import clean_iban

NET_MULTIPLE = 2          # net pay above this many times the average
DEPARTMENT_RISE = 20      # percent


def issue(check, level, reason, emp_code="", department="", fix=None):
    return {"check": check, "level": level, "emp_code": emp_code,
            "department": department, "reason": reason, "fix": fix}


def high_net_pay(line, past_nets):
    """past_nets: this employee's net pay in up to 6 earlier approved months."""
    if not past_nets:
        return None
    average = to_aed(sum(to_aed(n) for n in past_nets) / len(past_nets))
    net = to_aed(line["net_pay"])
    if average <= 0 or net <= average * NET_MULTIPLE:
        return None
    return issue("high_net", REVIEW,
                 f"Net pay AED {net:,.2f} is more than {NET_MULTIPLE}x the average of "
                 f"AED {average:,.2f} over the last {len(past_nets)} month(s).",
                 line["emp_code"], line["department"])


def duplicate_ibans(lines):
    """One blocker for every employee who shares an IBAN with another."""
    owners = {}
    for line in lines:
        iban = clean_iban(line["iban"])
        if iban:
            owners.setdefault(iban, []).append(line)
    found = []
    for group in owners.values():
        for line in group:
            others = ", ".join(l["emp_code"] for l in group if l is not line)
            if others:
                found.append(issue("duplicate_iban", BLOCKER,
                                   f"Same IBAN as {others} (possible fraud).",
                                   line["emp_code"], line["department"]))
    return found


def ghost_employee(line, record):
    """Full salary although the attendance input says no work and no paid leave.

    record is the month's attendance input. A missing input is a different
    check ("No attendance input"), because nothing is known then.
    """
    if not record or record["days_worked"] or record["paid_leave_days"]:
        return None
    gross = to_aed(line["monthly_gross"])
    if to_aed(line["earned_gross"]) - to_aed(line["unpaid_deduction"]) < gross:
        return None
    return issue("ghost", BLOCKER,
                 f"Full salary of AED {gross:,.2f} is paid but there are no days worked "
                 "and no paid leave (possible ghost employee).",
                 line["emp_code"], line["department"])


def cost(line):
    """What the employee costs the company. Advance recovery does not reduce it."""
    return to_aed(line["earned_gross"] + line["normal_ot_pay"] + line["premium_ot_pay"]
                  + line["incentive"] - line["unpaid_deduction"])


def department_costs(lines):
    totals = {}
    for line in lines:
        totals[line["department"]] = totals.get(line["department"], Decimal("0.00")) + cost(line)
    return totals


def department_cost_rise(lines, previous_lines):
    before = department_costs(previous_lines)
    found = []
    for department, total in sorted(department_costs(lines).items()):
        old = before.get(department)
        if not old or (total - old) * 100 <= old * DEPARTMENT_RISE:
            continue
        percent = (total - old) * 100 / old
        found.append(issue("department_cost", REVIEW,
                           f"{department} cost is up {percent:.0f}% on last month "
                           f"(AED {old:,.2f} to AED {total:,.2f}).",
                           department=department))
    return found
