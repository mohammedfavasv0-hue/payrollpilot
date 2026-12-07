"""Advances & Loans pages: list, new advance and recovery history."""
import re
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import abort, redirect, render_template, request, url_for

import db
from payroll.advances import ZERO, balance, get_due_recoveries, total_recovered
from payroll.salary import to_aed

TYPES = ["Salary Advance", "Loan"]


def month_label(month):
    """"2026-11" -> "Nov 2026". "2026-11-FS" is a recovery in a final settlement."""
    label = date.fromisoformat(f"{month[:7]}-01").strftime("%b %Y")
    return f"{label} (final settlement)" if month.endswith("-FS") else label


def date_label(day):
    return date.fromisoformat(day).strftime("%d %b %Y")


def describe(advance, recoveries):
    """Add the values the pages show."""
    advance["recovered"] = total_recovered(recoveries)
    advance["balance"] = balance(advance, recoveries)
    advance["percent"] = min(int(advance["recovered"] * 100 / to_aed(advance["amount"])), 100)
    advance["given"] = date_label(advance["date_given"])
    advance["starts"] = month_label(advance["start_month"])
    return advance


def parse_money(text):
    """A positive AED amount, or None if the text is not one."""
    try:
        number = Decimal(text.strip().replace(",", ""))
        if not number.is_finite() or number > 10_000_000:
            return None
        amount = to_aed(number)
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


def validate_advance(form, employee_codes):
    """Return (data to save, errors by field name)."""
    fields = ("emp_code", "type", "date_given", "amount", "monthly_instalment",
              "start_month", "notes")
    data = {field: form.get(field, "").strip() for field in fields}
    errors = {}
    if data["emp_code"] not in employee_codes:
        errors["emp_code"] = "Choose an employee."
    if data["type"] not in TYPES:
        errors["type"] = "Choose a type."
    try:
        data["date_given"] = date.fromisoformat(data["date_given"]).isoformat()
    except ValueError:
        errors["date_given"] = "Enter the date given."

    amount = parse_money(data["amount"])
    instalment = parse_money(data["monthly_instalment"])
    if amount is None:
        errors["amount"] = "Amount must be more than 0."
    if instalment is None:
        errors["monthly_instalment"] = "Instalment must be more than 0."
    elif amount is not None and instalment > amount:
        errors["monthly_instalment"] = "Instalment cannot be more than the amount."

    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", data["start_month"]):
        errors["start_month"] = "Enter the start month as YYYY-MM."
    elif "date_given" not in errors and data["start_month"] < data["date_given"][:7]:
        errors["start_month"] = "Recovery cannot start before the money is given."

    if not errors:
        data["amount"], data["monthly_instalment"] = float(amount), float(instalment)
    return data, errors


def register(app, selected_month):
    def advances():
        month = selected_month()
        with closing(db.connect()) as connection:
            history = db.recoveries_by_advance(connection)
            rows = [describe(a, history.get(a["id"], [])) for a in db.all_advances(connection)]
            due = get_due_recoveries(month, connection)

        closed_this_year = sum(
            a["status"] == "Closed" and a["id"] in history
            and history[a["id"]][-1]["month"][:4] == month[:4]
            for a in rows
        )
        total_due = sum((d["instalment_due"] for items in due.values() for d in items), ZERO)
        outstanding = sum((a["balance"] for a in rows), ZERO)
        summary = [
            ("Open advances", sum(a["status"] == "Open" for a in rows), f"Of {len(rows)} in total"),
            ("Total outstanding", f"AED {outstanding:,.2f}", "Still to recover"),
            (f"Due in {month_label(month)}", f"AED {total_due:,.2f}", "Next payroll deductions"),
            (f"Closed in {month[:4]}", closed_this_year, "Fully repaid"),
        ]
        return render_template(
            "advances.html", group="Payroll", title="Advances & Loans",
            summary=summary, advances=rows,
        )

    def advance_new():
        with closing(db.connect()) as connection:
            employees = connection.execute(
                "SELECT emp_code, full_name FROM employees WHERE status = 'Active' "
                "ORDER BY full_name"
            ).fetchall()
            data = {"type": TYPES[0], "start_month": selected_month()}
            errors = {}
            if request.method == "POST":
                data, errors = validate_advance(request.form, {e["emp_code"] for e in employees})
                if not errors:
                    with connection:
                        db.insert_advance(connection, data)
                    return redirect(url_for("advances", month=selected_month()))
        return render_template(
            "advance_form.html", group="Payroll", title="New advance",
            active_page="advances", data=data, errors=errors, employees=employees, types=TYPES,
        )

    def advance_detail(advance_id):
        with closing(db.connect()) as connection:
            advance = db.get_advance(connection, advance_id)
            if advance is None:
                abort(404)
            recoveries = db.recoveries_by_advance(connection).get(advance_id, [])
        describe(advance, recoveries)
        running = to_aed(advance["amount"])
        history = []
        for recovery in recoveries:
            running -= to_aed(recovery["amount_recovered"])
            history.append((month_label(recovery["month"]),
                            to_aed(recovery["amount_recovered"]), running))
        return render_template(
            "advance_detail.html", group="Payroll",
            title=f"{advance['type']} – {advance['full_name']}",
            active_page="advances", advance=advance, history=history,
        )

    app.add_url_rule("/advances", "advances", advances)
    app.add_url_rule("/advances/new", "advance_new", advance_new, methods=["GET", "POST"])
    app.add_url_rule("/advances/<int:advance_id>", "advance_detail", advance_detail)
