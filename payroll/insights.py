"""All the figures the AI is allowed to talk about. Everything is calculated here."""
from datetime import date
from decimal import Decimal

import db
from payroll import ai_checks
from payroll.provision import calculate_provision
from payroll.run import build_lines, load_run, previous_run, totals
from payroll.salary import to_aed
from payroll.settlement import days_left, due_date
from payroll.settlement_run import result_for

ZERO = Decimal("0.00")

# (label, value from a line). Deductions are negative, so the parts add up to net pay.
PARTS = [
    ("salary", lambda l: l["earned_gross"]),
    ("overtime", lambda l: l["normal_ot_pay"] + l["premium_ot_pay"]),
    ("incentive", lambda l: l["incentive"]),
    ("unpaid leave", lambda l: -l["unpaid_deduction"]),
    ("advance recovery", lambda l: -l["advance_recovery"]),
]


def month_label(month):
    return date.fromisoformat(f"{month}-01").strftime("%B %Y")


def ot_hours(lines):
    return sum(l["normal_ot_hours"] + l["premium_ot_hours"] for l in lines)


def net_changes(line, before):
    """Which parts of net pay changed, biggest first: [(label, difference)]."""
    changes = [(label, to_aed(value(line) - (value(before) if before else ZERO)))
               for label, value in PARTS]
    return sorted([c for c in changes if c[1]], key=lambda c: abs(c[1]), reverse=True)


def top_reasons(lines, previous_lines, count=3):
    """The employees behind the biggest changes in total cost."""
    now = {l["emp_code"]: l for l in lines}
    before = {l["emp_code"]: l for l in previous_lines}
    reasons = []
    for code in sorted({*now, *before}):
        line, old = now.get(code), before.get(code)
        change = (ai_checks.cost(line) if line else ZERO) - (ai_checks.cost(old) if old else ZERO)
        if not change:
            continue
        if not old:
            why = "new on the payroll"
        elif not line:
            why = "no longer on the payroll"
        else:
            # Advance recovery changes net pay but not cost.
            why = next((label for label, _ in net_changes(line, old)
                        if label != "advance recovery"), "salary")
        reasons.append({"emp_code": code, "full_name": (line or old)["full_name"],
                        "change": change, "why": why})
    return sorted(reasons, key=lambda r: abs(r["change"]), reverse=True)[:count]


def month_data(connection, month):
    """(run or None, lines, status text). An unrun month after the last approved one
    is shown as a preview; nothing is saved."""
    run = load_run(connection, month)
    if run:
        return run, run["lines"], run["status"]
    locked = db.locked_months(connection)
    if locked and month < locked[0]:
        return None, [], "No payroll"
    return None, build_lines(connection, month), "Preview, not run yet"


def department_issues(lines, previous):
    return ai_checks.department_cost_rise(lines, previous["lines"]) if previous else []


def provision_movement(connection, month):
    """(total liability, movement, posted?)"""
    posted = month in db.provision_months(connection)
    rows = db.provision_for(connection, month) if posted else calculate_provision(connection, month)
    return (sum((to_aed(r["liability"]) for r in rows), ZERO),
            sum((to_aed(r["movement"]) for r in rows), ZERO), posted)


def settlements_due(connection, today):
    due = []
    for settlement in db.all_settlements(connection):
        if settlement["status"] == "Paid":
            continue
        due.append({"emp_code": settlement["emp_code"], "full_name": settlement["full_name"],
                    "status": settlement["status"],
                    "amount": result_for(connection, settlement)["total"],
                    "due_date": due_date(settlement["last_day"]),
                    "days_left": days_left(settlement["last_day"], today)})
    return sorted(due, key=lambda s: s["due_date"])


def dashboard_facts(connection, month, today=None):
    run, lines, status = month_data(connection, month)
    previous = previous_run(connection, month)
    sums = totals(lines)
    total_cost = sum((ai_checks.cost(l) for l in lines), ZERO)
    before_cost = sum((ai_checks.cost(l) for l in previous["lines"]), ZERO) if previous else None
    issues = [i for l in lines for i in l["issues"]] + department_issues(lines, previous)

    months = [m for m in db.locked_months(connection) if m < month][:5][::-1]
    history = [(m, load_run(connection, m)["lines"]) for m in months]
    if lines:
        history.append((month, lines))

    liability, movement, posted = provision_movement(connection, month)
    return {
        "month": month, "month_label": month_label(month), "status": status,
        "employees": len(lines), "totals": sums, "total_cost": total_cost,
        "previous_label": month_label(previous["month"]) if previous else "",
        "previous_cost": before_cost,
        "cost_change": total_cost - before_cost if previous and lines else None,
        "reasons": top_reasons(lines, previous["lines"]) if previous and lines else [],
        "blockers": sum(i["level"] == "Blocker" for i in issues),
        "reviews": sum(i["level"] == "Review" for i in issues),
        "blocked_employees": sum(l["status"] == "Blocked" for l in lines),
        "provision_total": liability, "provision_movement": movement,
        "provision_posted": posted,
        "settlements": settlements_due(connection, today or date.today()),
        "cost_by_month": [(month_label(m), sum((ai_checks.cost(l) for l in ls), ZERO))
                          for m, ls in history],
        "ot_by_month": [(month_label(m), ot_hours(ls)) for m, ls in history],
        "cost_by_department": sorted(ai_checks.department_costs(lines).items(),
                                     key=lambda item: item[1], reverse=True),
    }
