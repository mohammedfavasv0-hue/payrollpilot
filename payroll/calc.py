"""Pay calculation for one employee for one month. Pure functions only.

Each amount is rounded to 2 decimals once, and net pay adds up the rounded lines,
so the breakdown always totals exactly.
"""
from datetime import date
from decimal import Decimal

from payroll.attendance_checks import days_in_month
from payroll.salary import SALARY_FIELDS, to_aed, total_salary

ZERO = Decimal("0.00")


def money(value):
    """For formula text: 5,500.00"""
    return f"{to_aed(value):,.2f}"


def number(value):
    """Days and hours without needless decimals: 3, 2.5"""
    return f"{float(value):g}"


def payable_days(joining_date, exit_date, month, days_per_month=30):
    """Calendar days to pay for a joiner or leaver, or None for a full month.

    Never more than days_per_month, so pro-rata pay cannot exceed full pay.
    """
    last = days_in_month(month)
    first_day = date.fromisoformat(f"{month}-01")
    last_day = first_day.replace(day=last)
    start, end = first_day, last_day
    if joining_date:
        start = max(start, date.fromisoformat(joining_date))
    if exit_date:
        end = min(end, date.fromisoformat(exit_date))
    if start == first_day and end == last_day:
        return None
    return min(max((end - start).days + 1, 0), int(days_per_month))


def calculate_pay(employee, record, month, settings, recoveries=(), incentive=ZERO):
    """Work out one employee's pay.

    employee   - salary fields, joining_date, exit_date
    record     - the month's attendance input, or None
    settings   - values from the Settings page (text)
    recoveries - [{"advance_id", "instalment_due", "balance_before", "balance_after"}]
    """
    record = record or {}
    days = Decimal(settings["days_per_month"])
    hours = Decimal(settings["hours_per_day"])
    basic = to_aed(employee["basic_salary"])
    gross = total_salary(employee)
    lines = []

    def add(label, formula, amount):
        lines.append({"label": label, "formula": formula, "amount": amount})

    parts = " + ".join(money(employee[field]) for field in SALARY_FIELDS)
    prorata = payable_days(employee["joining_date"], employee["exit_date"], month, days)
    if prorata is None:
        earned = gross
        add("Monthly gross", f"Basic + housing + transport + other = {parts}", gross)
    else:
        earned = to_aed(gross * prorata / days)
        add("Earned gross (pro-rata)",
            f"Gross {money(gross)} × {prorata} days / {number(days)}", earned)

    ot_amount = gross if settings["ot_base"] == "Total salary" else basic
    base_name = "Gross" if settings["ot_base"] == "Total salary" else "Basic"
    overtime = {}
    for kind, label, premium_key in (
            ("normal", "Normal OT", "normal_ot_premium"),
            ("premium", "Premium OT", "premium_ot_premium")):
        worked = Decimal(str(record.get(f"{kind}_ot_hours") or 0))
        rate = 1 + Decimal(settings[premium_key]) / 100
        overtime[kind] = to_aed(ot_amount * rate * worked / (days * hours))
        if worked:
            add(label,
                f"{base_name} {money(ot_amount)} / {number(days)} / {number(hours)} "
                f"× {rate:.2f} × {number(worked)} hours",
                overtime[kind])

    incentive = to_aed(incentive)
    if incentive:
        add("Incentive", "From incentive schemes", incentive)

    unpaid_days = Decimal(str(record.get("unpaid_leave_days") or 0))
    unpaid = to_aed(gross * unpaid_days / days)
    if unpaid_days:
        add("Unpaid leave",
            f"Gross {money(gross)} / {number(days)} × {number(unpaid_days)} days", -unpaid)

    recovery = ZERO
    for item in recoveries:
        amount = to_aed(item["instalment_due"])
        recovery += amount
        add("Advance recovery",
            f"Advance #{item['advance_id']}: balance {money(item['balance_before'])} "
            f"→ {money(item['balance_after'])}", -amount)

    net = earned + overtime["normal"] + overtime["premium"] + incentive - unpaid - recovery
    add("Net pay", "Total of the lines above", net)

    return {
        "monthly_gross": gross,
        "payable_days": prorata,
        "earned_gross": earned,
        "normal_ot_hours": float(record.get("normal_ot_hours") or 0),
        "premium_ot_hours": float(record.get("premium_ot_hours") or 0),
        "normal_ot_pay": overtime["normal"],
        "premium_ot_pay": overtime["premium"],
        "incentive": incentive,
        "unpaid_days": float(unpaid_days),
        "unpaid_deduction": unpaid,
        "advance_recovery": recovery,
        "net_pay": net,
        "breakdown": lines,
    }
