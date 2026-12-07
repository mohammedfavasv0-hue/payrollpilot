"""Gratuity & Settlement page: settlements, new settlement and provision."""
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO

from flask import abort, redirect, render_template, request, send_file, url_for
from xhtml2pdf import pisa

import db
from payroll.provision import (ProvisionError, calculate_provision, post_provision,
                               undo_provision)
from payroll.salary import to_aed
from payroll.settlement import REASONS, SPECIAL_CASES, days_left, explain
from payroll.settlement_run import (SettlementError, approve_settlement, calculate,
                                    check_inputs, mark_settlement_paid, result_for)
from payslips import COMPANY, CSS_PATH

# field: (label, lowest allowed)
NUMBERS = {
    "leave_days": ("Leave balance days", 0),
    "unpaid_salary_days": ("Unpaid salary days (not in payroll)", 0),
    "notice_pay": ("Notice pay (+ or −)", -10_000_000),
    "other_deductions": ("Other deductions", 0),
    "airfare": ("Airfare (optional)", 0),
    "earlier_unpaid_days": ("Unpaid leave days from before this app", 0),
}


def nice_date(day):
    return date.fromisoformat(day).strftime("%d %b %Y")


def read_form(form):
    """Return (values, list of errors). Blank numbers count as 0."""
    values = {key: form.get(key, "").strip() for key in ("emp_code", "last_day", "reason")}
    errors = []
    if not values["emp_code"]:
        errors.append("Choose an employee.")
    try:
        values["last_day"] = date.fromisoformat(values["last_day"]).isoformat()
    except ValueError:
        errors.append("Enter the last working day.")
    if values["reason"] not in REASONS:
        errors.append("Choose a reason.")
    for key, (label, lowest) in NUMBERS.items():
        try:
            number = Decimal(form.get(key, "").strip().replace(",", "") or "0")
            if not number.is_finite() or not lowest <= number <= 10_000_000:
                raise InvalidOperation
        except InvalidOperation:
            errors.append(f"{label}: enter a valid number.")
            number = Decimal(0)
        values[key] = float(to_aed(number))
    return values, errors


def countdown(settlement, today):
    """(text, chip class) for the due date."""
    if settlement["status"] == "Paid":
        return "Paid", "active-chip"
    left = days_left(settlement["last_day"], today)
    if left < 0:
        return f"Overdue by {-left} days", "blocked"
    return f"{left} days left", "review"


def view_model(connection, values, result):
    """What the calculation panel and PDF show."""
    employee = db.get_employee(connection, values["emp_code"])
    gratuity = result["gratuity"]
    lines = [
        ("Service", f"{gratuity['years']} years {gratuity['months']} months "
                    f"{gratuity['days']} days, after {float(gratuity['unpaid_days']):g} "
                    "unpaid leave days", None),
        ("Daily basic", f"{gratuity['basic']:,.2f} / 30", gratuity["daily_rate"]),
        ("Gratuity, first 5 years", f"{float(gratuity['tier1_days']):,.2f} days",
         gratuity["tier1"]),
        ("Gratuity, after 5 years", f"{float(gratuity['tier2_days']):,.2f} days",
         gratuity["tier2"]),
        ("Cap check", f"2 years of {gratuity['cap_base'].lower()} = {gratuity['cap']:,.2f}: "
                      + ("capped" if gratuity["capped"] else "within cap"), None),
        ("Gratuity", "", gratuity["total"]),
        ("Leave encashment", f"{values['leave_days']:g} days × basic / 30",
         result["leave_encashment"]),
        ("Unpaid salary", f"{values['unpaid_salary_days']:g} days × gross / 30",
         result["unpaid_salary"]),
        ("Notice pay", "", result["notice_pay"]),
        ("Airfare", "", result["airfare"]),
        ("Advance balance", "From the advances ledger", -result["advances"]),
        ("Other deductions", "", -result["other_deductions"]),
        ("Total settlement", f"Due {nice_date(result['due_date'])}", result["total"]),
    ]
    chips = [("Basic salary used, not gross", True),
             ("Capped at 2 years' wage" if gratuity["capped"] else "Within 2-year cap",
              not gratuity["capped"])]
    if gratuity["eligible"] and (gratuity["months"] or gratuity["days"]):
        chips.append(("Part-year pro-rated", True))
    chips.append(("Unpaid days excluded", True))
    return {"employee": employee, "lines": lines, "chips": chips,
            "summary": explain(employee["full_name"], result), "result": result}


def register(app, selected_month):
    def back(**extra):
        return redirect(url_for("gratuity", month=selected_month(), **extra))

    def gratuity(errors=(), form_values=None, settlement_id=None):
        month = selected_month()
        tab = request.args.get("tab", "settlements")
        settlement_id = settlement_id or request.args.get("id", type=int)
        if form_values is not None:
            tab = "new"
        context = {"tab": tab, "errors": errors or request.args.getlist("error"),
                   "special_cases": SPECIAL_CASES, "reasons": REASONS, "numbers": NUMBERS,
                   "nice_date": nice_date}
        with closing(db.connect()) as connection:
            if tab == "new":
                settlement = None
                if settlement_id:
                    settlement = db.get_settlement(connection, settlement_id)
                    if not settlement:
                        abort(404)
                values = form_values or settlement or {"reason": REASONS[0]}
                taken = {s["emp_code"] for s in db.all_settlements(connection)
                         if s["id"] != settlement_id}
                employees = [dict(e) for e in connection.execute(
                    "SELECT emp_code, full_name FROM employees ORDER BY full_name")
                    if e["emp_code"] not in taken]
                panel = None
                if settlement and not errors:
                    panel = view_model(connection, settlement,
                                       result_for(connection, settlement))
                context.update(settlement=settlement, values=values, employees=employees,
                               panel=panel,
                               locked=bool(settlement) and settlement["status"] != "Draft")
            elif tab == "provision":
                months = db.provision_months(connection)
                posted = month in months
                if posted:
                    rows = db.provision_for(connection, month)
                    for row in rows:
                        row["liability"] = to_aed(row["liability"])
                        row["movement"] = to_aed(row["movement"])
                        row["previous"] = row["liability"] - row["movement"]
                else:
                    rows = calculate_provision(connection, month)
                context.update(
                    rows=rows, posted=posted, latest=months[-1] if months else None,
                    can_post=not months or month > months[-1],
                    total=sum(r["liability"] for r in rows),
                    previous_total=sum(r["previous"] for r in rows),
                    movement=sum(r["movement"] for r in rows))
            else:
                context["tab"] = "settlements"
                items = db.all_settlements(connection)
                for item in items:
                    item["total"] = result_for(connection, item)["total"]
                    item["countdown"] = countdown(item, date.today())
                context["settlements"] = items
        return render_template("gratuity.html", group="Payroll", title="Gratuity & Settlement",
                               active_page="gratuity", **context)

    def preview():
        """The calculation panel, refreshed while the form is typed."""
        values, errors = read_form(request.form)
        with closing(db.connect()) as connection:
            if not errors:
                problem = check_inputs(connection, values,
                                       request.args.get("id", type=int))
                errors = [problem] if problem else []
            panel = None if errors else view_model(
                connection, values, calculate(connection, values))
        return render_template("_settlement_result.html", panel=panel, errors=errors,
                               special_cases=SPECIAL_CASES)

    def save():
        """Save the draft, and approve it too if that button was pressed."""
        settlement_id = request.args.get("id", type=int)
        values, errors = read_form(request.form)
        with closing(db.connect()) as connection:
            if settlement_id:
                existing = db.get_settlement(connection, settlement_id)
                if not existing or existing["status"] != "Draft":
                    return back(error="Only a draft settlement can be changed.")
            if not errors:
                problem = check_inputs(connection, values, settlement_id)
                errors = [problem] if problem else []
            if errors:
                return gratuity(errors=errors, form_values=values, settlement_id=settlement_id)
            with connection:
                settlement_id = db.save_settlement(connection, values, settlement_id)
            if request.form.get("action") == "approve":
                try:
                    with connection:
                        approve_settlement(connection, settlement_id)
                except SettlementError as problem:
                    return back(tab="new", id=settlement_id, error=str(problem))
        return back(tab="new", id=settlement_id)

    def paid(settlement_id):
        with closing(db.connect()) as connection:
            try:
                with connection:
                    mark_settlement_paid(connection, settlement_id)
            except SettlementError as problem:
                return back(error=str(problem))
        return back(tab="new", id=settlement_id)

    def pdf(settlement_id):
        with closing(db.connect()) as connection:
            settlement = db.get_settlement(connection, settlement_id)
            if not settlement:
                abort(404)
            panel = view_model(connection, settlement, result_for(connection, settlement))
        html = render_template(
            "settlement_pdf.html", panel=panel, settlement=settlement, company=COMPANY,
            last_day=nice_date(settlement["last_day"]), special_cases=SPECIAL_CASES,
            css=CSS_PATH.read_text(encoding="utf-8"))
        output = BytesIO()
        if pisa.CreatePDF(html, dest=output, encoding="utf-8").err:
            abort(500)
        output.seek(0)
        return send_file(output, mimetype="application/pdf", as_attachment=True,
                         download_name=f"final-settlement-{settlement['emp_code']}.pdf")

    def provision(action):
        month = selected_month()
        actions = {"post": post_provision, "undo": undo_provision}
        if action not in actions:
            abort(404)
        with closing(db.connect()) as connection:
            try:
                with connection:
                    actions[action](connection, month)
            except ProvisionError as problem:
                return back(tab="provision", error=str(problem))
        return back(tab="provision")

    app.add_url_rule("/gratuity", "gratuity", gratuity)
    app.add_url_rule("/gratuity/preview", "gratuity_preview", preview, methods=["POST"])
    app.add_url_rule("/gratuity/save", "gratuity_save", save, methods=["POST"])
    app.add_url_rule("/gratuity/<int:settlement_id>/paid", "gratuity_paid", paid,
                     methods=["POST"])
    app.add_url_rule("/gratuity/<int:settlement_id>/pdf", "gratuity_pdf", pdf)
    app.add_url_rule("/gratuity/provision/<action>", "gratuity_provision", provision,
                     methods=["POST"])
