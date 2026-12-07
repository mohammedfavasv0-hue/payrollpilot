"""Rules for the monthly attendance, overtime and leave input.

Months are "YYYY-MM" and dates are "YYYY-MM-DD".
"""
import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# field: (label, highest value that can be saved)
NUMBER_FIELDS = {
    "days_worked": ("Days worked", 31),
    "paid_leave_days": ("Paid leave days", 31),
    "unpaid_leave_days": ("Unpaid leave days", 31),
    "normal_ot_hours": ("Normal OT hours", 744),
    "premium_ot_hours": ("Premium OT hours", 744),
}
INPUT_FIELDS = (*NUMBER_FIELDS, "notes")


def days_in_month(month):
    year, number = map(int, month.split("-"))
    return calendar.monthrange(year, number)[1]


def employed_in_month(joining_date, exit_date, month):
    """True if the person was employed for at least one day of the month."""
    first_day = f"{month}-01"
    last_day = f"{month}-{days_in_month(month):02d}"
    return joining_date <= last_day and (not exit_date or exit_date >= first_day)


def joined_mid_month(joining_date, month):
    """True if the person joined in this month, after the 1st."""
    return joining_date[:7] == month and joining_date[8:] != "01"


def is_blank(raw):
    """True if nothing at all was typed for this employee."""
    return all(str(raw.get(field) if raw.get(field) is not None else "").strip() == ""
               for field in INPUT_FIELDS)


def parse_input(raw):
    """Turn typed or Excel values into numbers. Returns (data, list of errors).

    Days worked is required. Other blank numbers count as 0.
    """
    data = {"notes": str(raw.get("notes") or "").strip()}
    errors = []
    for field, (label, highest) in NUMBER_FIELDS.items():
        value = raw.get(field)
        text = "" if value is None else str(value).strip()
        if not text:
            if field == "days_worked":
                errors.append(f"{label} is required (enter 0 if none).")
            data[field] = 0.0
            continue
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = None
        if number is None or not number.is_finite():
            errors.append(f"{label} must be a number, not '{text}'.")
        elif number < 0 or number > highest:
            errors.append(f"{label} must be between 0 and {highest}.")
        else:
            data[field] = float(number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return data, errors


def row_warnings(joining_date, record, month, ot_limit):
    """Reasons to highlight an employee's row. An empty list means no problem.

    record is the saved input for the month, or None if there is none.
    """
    warnings = []
    if joined_mid_month(joining_date, month):
        joined = date.fromisoformat(joining_date).strftime("%d %b %Y")
        warnings.append(f"Pro-rata from {joined}")
    if record is None:
        warnings.append("No input entered for this month")
        return warnings

    overtime = record["normal_ot_hours"] + record["premium_ot_hours"]
    if overtime > ot_limit:
        warnings.append(f"OT {overtime:g} hours is above the limit of {ot_limit:g}")

    days = sum(record[f] for f in ("days_worked", "paid_leave_days", "unpaid_leave_days"))
    if round(days, 2) > days_in_month(month):
        warnings.append(f"{days:g} days entered, but the month has {days_in_month(month)}")
    return warnings
