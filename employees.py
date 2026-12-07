"""Employees pages: list, add and edit."""
import calendar
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import abort, redirect, render_template, request, url_for

import db
from payroll.salary import SALARY_FIELDS, to_aed, total_salary
from payroll.validators import clean_iban, iban_error

TEXT_FIELDS = ("full_name", "department", "designation", "project", "bank_name",
               "wps_person_id", "status")
DATE_FIELDS = {
    "joining_date": "Joining date",
    "exit_date": "Exit date",
    "probation_end_date": "Probation end date",
}
MONEY_LABELS = {
    "basic_salary": "Basic salary",
    "housing_allowance": "Housing allowance",
    "transport_allowance": "Transport allowance",
    "other_allowance": "Other allowance",
}


def validate_form(form):
    """Return (clean employee data, errors by field name)."""
    data = {field: form.get(field, "").strip() for field in (*TEXT_FIELDS, *DATE_FIELDS)}
    data["iban"] = clean_iban(form.get("iban"))
    errors = {}

    if not data["full_name"]:
        errors["full_name"] = "Full name is required."
    if data["department"] not in db.DEPARTMENTS:
        errors["department"] = "Choose a department."
    if data["status"] not in db.STATUSES:
        errors["status"] = "Choose a status."

    for field, label in DATE_FIELDS.items():
        if data[field]:
            try:
                data[field] = date.fromisoformat(data[field]).isoformat()
            except ValueError:
                errors[field] = f"{label} is not a valid date."
    if not data["joining_date"]:
        errors["joining_date"] = "Joining date is required."

    if data["status"] == "Left" and not data["exit_date"]:
        errors["exit_date"] = "Exit date is required when the employee has left."
    elif data["status"] == "Active" and data["exit_date"]:
        errors["exit_date"] = "Leave exit date blank, or set status to Left."
    elif (data["exit_date"] and "exit_date" not in errors
          and data["exit_date"] < data["joining_date"]):
        errors["exit_date"] = "Exit date cannot be before the joining date."

    for field in SALARY_FIELDS:
        label = MONEY_LABELS[field]
        text = form.get(field, "").strip().replace(",", "")
        data[field] = text
        try:
            number = Decimal(text or "0")
            if not number.is_finite() or number > 10_000_000:
                raise InvalidOperation
            amount = to_aed(number)
        except InvalidOperation:
            errors[field] = f"{label} must be a number."
            continue
        if field == "basic_salary" and amount <= 0:
            errors[field] = "Basic salary must be more than 0."
        elif amount < 0:
            errors[field] = f"{label} cannot be negative."
        else:
            data[field] = float(amount)

    # A blank IBAN can be saved (the employee shows as "Review"). A wrong one cannot.
    if data["iban"] and iban_error(data["iban"]):
        errors["iban"] = iban_error(data["iban"])

    return data, errors


def month_end(month):
    """Last day of a "YYYY-MM" month, as YYYY-MM-DD."""
    year, number = map(int, month.split("-"))
    return date(year, number, calendar.monthrange(year, number)[1]).isoformat()


def describe(row, as_of):
    """Add the values the list page shows."""
    employee = dict(row)

    employee["total"] = total_salary(employee)
    employee["joined"] = date.fromisoformat(employee["joining_date"]).strftime("%d %b %Y")
    employee["bank_problem"] = iban_error(employee["iban"])
    # On probation: employed at the month end, and probation ends after it.
    employee["on_probation"] = (
        employee["joining_date"] <= as_of < employee["probation_end_date"]
        and not (employee["exit_date"] and employee["exit_date"] <= as_of)
    )
    if employee["status"] == "Left":
        employee["label"] = "Left"
    elif employee["bank_problem"]:
        employee["label"] = "Review"
    else:
        employee["label"] = "Probation" if employee["on_probation"] else "Active"
    return employee


def register(app, selected_month):
    """Add the employee pages to the app."""

    def employees():
        with closing(db.connect()) as connection:
            rows = connection.execute("SELECT * FROM employees ORDER BY emp_code").fetchall()
        as_of = month_end(selected_month())
        everyone = [describe(row, as_of) for row in rows]

        active = sum(e["status"] == "Active" for e in everyone)
        bank = sum(bool(e["bank_problem"]) and e["status"] == "Active" for e in everyone)
        summary = [
            ("Total employees", len(everyone), "In the employee master"),
            ("Active", active, f"{len(everyone) - active} left"),
            ("On probation", sum(e["on_probation"] for e in everyone),
             f"At {date.fromisoformat(as_of):%d %b %Y}"),
            ("Bank details to fix", bank, "Missing or invalid IBAN", "warn" if bank else ""),
        ]
        # Search and filters run in the browser; ?q= from the top bar fills the box.
        return render_template(
            "employees.html", group="Overview", title="Employees", summary=summary,
            employees=everyone, departments=db.DEPARTMENTS,
            search=request.args.get("q", "").strip(),
            department=request.args.get("department", ""),
        )
    def employee_form(emp_code=None):
        with closing(db.connect()) as connection:
            if emp_code:
                row = connection.execute(
                    "SELECT * FROM employees WHERE emp_code = ?", (emp_code,)
                ).fetchone()
                if row is None:
                    abort(404)
                data = dict(row)
            else:
                data = {"status": "Active"}
            errors = {}

            if request.method == "POST":
                data, errors = validate_form(request.form)
                if not errors:
                    with connection:
                        if emp_code:
                            db.update_employee(connection, emp_code, data)
                        else:
                            data["emp_code"] = db.next_emp_code(connection)
                            db.insert_employee(connection, data)
                    return redirect(url_for("employees", month=selected_month()))
            elif emp_code:
                errors = {}
                if data["iban"] and iban_error(data["iban"]):
                    errors["iban"] = iban_error(data["iban"])

        return render_template(
            "employee_form.html", group="Overview",
            title=f"Edit {emp_code}" if emp_code else "Add employee",
            active_page="employees", data=data, errors=errors, money=MONEY_LABELS,
            departments=db.DEPARTMENTS, statuses=db.STATUSES,
        )

    app.add_url_rule("/employees", "employees", employees)
    app.add_url_rule("/employees/new", "employee_new", employee_form, methods=["GET", "POST"])
    app.add_url_rule("/employees/<emp_code>/edit", "employee_edit", employee_form,
                     methods=["GET", "POST"])
