"""Pre-approval checks on one payroll line. Pure functions only."""
from decimal import Decimal

from payroll.salary import to_aed
from payroll.validators import iban_error

BLOCKER = "Blocker"
REVIEW = "Review"
BASIC_CHANGE_LIMIT = Decimal("30")  # percent


def check_line(line, previous_basic, has_input, ot_limit, pending_schemes=()):
    """Return [{"level", "reason"}], blockers first.

    previous_basic is the basic salary in the last approved month, or None.
    """
    issues = []

    def add(level, reason):
        issues.append({"level": level, "reason": reason})

    basic = to_aed(line["basic_salary"])
    if previous_basic is not None and to_aed(previous_basic) > 0:
        before = to_aed(previous_basic)
        change = (basic - before) * 100 / before
        if abs(change) > BASIC_CHANGE_LIMIT:
            add(BLOCKER, f"Basic salary changed from AED {before:,.2f} to AED {basic:,.2f} "
                         f"({change:+.0f}%) since the last approved month.")
    if to_aed(line["net_pay"]) < 0:
        add(BLOCKER, f"Net pay is negative (AED {to_aed(line['net_pay']):,.2f}).")
    if iban_error(line["iban"]):
        add(BLOCKER, iban_error(line["iban"]))

    overtime = line["normal_ot_hours"] + line["premium_ot_hours"]
    if overtime > ot_limit:
        add(REVIEW, f"Overtime of {overtime:g} hours is above the limit of {ot_limit:g}.")
    if not has_input:
        add(REVIEW, "No attendance input for this month.")
    if line["payable_days"] is not None:
        add(REVIEW, f"Pro-rata applied: paid for {line['payable_days']} days (joiner or leaver).")
    if to_aed(line["unpaid_deduction"]) > 0:
        add(REVIEW, f"Unpaid leave deducted: {line['unpaid_days']:g} days, "
                    f"AED {to_aed(line['unpaid_deduction']):,.2f}.")
    for name in pending_schemes:
        add(REVIEW, f"Incentive scheme {name} not approved yet.")
    return issues


def status_of(issues):
    if any(issue["level"] == BLOCKER for issue in issues):
        return "Blocked"
    return "Review" if issues else "Ready"
