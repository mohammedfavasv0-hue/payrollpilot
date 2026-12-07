from contextlib import closing
from datetime import date

from flask import Flask, g, request

import advances
import attendance
import dashboard
import db
import employees
import incentive_pages
import output_pages
import payroll_pages
import settings
import settlement_pages
from payroll import ai

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # largest upload: 2 MB

FIRST_MONTH = "2026-11"  # used only when there is no data yet

# Sidebar menu: (group name, [(page title, URL, endpoint name), ...])
MENU = [
    ("Overview", [
        ("Dashboard", "/", "dashboard"),
        ("Employees", "/employees", "employees"),
        ("Attendance & OT", "/attendance", "attendance"),
    ]),
    ("Payroll", [
        ("Advances & Loans", "/advances", "advances"),
        ("Payroll Run", "/payroll-run", "payroll_run"),
        ("Incentives", "/incentives", "incentives"),
        ("Payslips", "/payslips", "payslips"),
        ("WPS Salary File", "/wps", "wps"),
        ("Gratuity & Settlement", "/gratuity", "gratuity"),
    ]),
    ("Accounting", [
        ("Journal Entries", "/journal", "journal"),
        ("Settings", "/settings", "settings"),
    ]),
]


def latest_payroll_month():
    """The newest month in the data. Looked up once per request."""
    if "latest_month" not in g:
        with closing(db.connect()) as connection:
            g.latest_month = db.latest_month(connection) or FIRST_MONTH
    return g.latest_month


def month_choices():
    """(value, label) pairs, newest first: the month after the latest one and the 11 before."""
    year, month = map(int, latest_payroll_month().split("-"))
    newest = year * 12 + month  # one month after the latest
    months = []
    for number in range(newest, newest - 12, -1):
        first_day = date(number // 12, number % 12 + 1, 1)
        months.append((first_day.strftime("%Y-%m"), first_day.strftime("%B %Y")))
    return months


def selected_month():
    """The month picked in the top bar, or the latest payroll month."""
    chosen = request.args.get("month")
    if chosen in [value for value, _ in month_choices()]:
        return chosen
    return latest_payroll_month()


@app.template_filter("money")
def money(value):
    """1234.5 -> "1,234.50"."""
    return f"{float(value):,.2f}"

@app.context_processor
def layout_data():
    """Values that every page needs for the sidebar and top bar."""
    return {"menu": MENU, "months": month_choices(), "selected_month": selected_month(),
            "ai_on": ai.is_on()}


dashboard.register(app, selected_month)
employees.register(app, selected_month)
attendance.register(app, selected_month)
settings.register(app, selected_month)
advances.register(app, selected_month)
payroll_pages.register(app, selected_month)
incentive_pages.register(app, selected_month)
output_pages.register(app, selected_month)
settlement_pages.register(app, selected_month)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
