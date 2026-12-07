"""Settings page: the numbers payroll uses."""
import re
from contextlib import closing
from decimal import Decimal, InvalidOperation

from flask import redirect, render_template, request, url_for

import db
import seed

OT_BASES = ["Basic salary", "Total salary"]
CAP_BASES = ["Total wage", "Basic"]

# key: (label, lowest, highest)
NUMBER_SETTINGS = {
    "days_per_month": ("Days per month for daily rate", 1, 31),
    "hours_per_day": ("Working hours per day", 1, 24),
    "normal_ot_premium": ("Normal OT premium (%)", 0, 500),
    "premium_ot_premium": ("Premium OT, night / rest day (%)", 0, 500),
    "ot_alert_limit": ("OT alert limit per month (hours)", 0, 744),
}


# key: (label, pattern, error). Digits only, because they go into the WPS file and its name.
TEXT_SETTINGS = {
    "employer_id": ("WPS employer ID", r"[0-9]{1,13}", "Enter 1 to 13 digits."),
    "routing_code": ("WPS bank routing code", r"[0-9]{9}", "Enter 9 digits."),
}


def validate_settings(form):
    """Return (values to save, errors by key)."""
    values, errors = {}, {}
    for key, (label, lowest, highest) in NUMBER_SETTINGS.items():
        text = form.get(key, "").strip()
        values[key] = text
        try:
            number = Decimal(text)
            if not number.is_finite() or not lowest <= number <= highest:
                raise InvalidOperation
        except InvalidOperation:
            errors[key] = f"Enter a number from {lowest} to {highest}."
    for key, (_, pattern, message) in TEXT_SETTINGS.items():
        values[key] = form.get(key, "").strip()
        if not re.fullmatch(pattern, values[key]):
            errors[key] = message
    values["ot_base"] = form.get("ot_base", "")
    if values["ot_base"] not in OT_BASES:
        errors["ot_base"] = "Choose what OT is based on."
    values["cap_base"] = form.get("cap_base", "")
    if values["cap_base"] not in CAP_BASES:
        errors["cap_base"] = "Choose what the gratuity cap is based on."
    return values, errors


def register(app, selected_month):
    def settings():
        errors = {}
        with closing(db.connect()) as connection:
            values = db.get_settings(connection)
            if request.method == "POST":
                values, errors = validate_settings(request.form)
                if not errors:
                    with connection:
                        db.save_settings(connection, values)
                    return redirect(url_for("settings", month=selected_month(), saved=1))
        return render_template(
            "settings.html", group="Accounting", title="Settings", values=values,
            errors=errors, number_settings=NUMBER_SETTINGS, ot_bases=OT_BASES,
            text_settings=TEXT_SETTINGS, cap_bases=CAP_BASES,
            saved=request.args.get("saved"), reset=request.args.get("reset"),
        )

    def reset_demo():
        with closing(db.connect()) as connection:
            seed.run_all(connection, reset=True)
        return redirect(url_for("settings", month=selected_month(), reset=1))

    app.add_url_rule("/settings", "settings", settings, methods=["GET", "POST"])
    app.add_url_rule("/settings/reset", "reset_demo", reset_demo, methods=["POST"])
