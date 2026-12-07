from datetime import date

from flask import Flask, render_template, request

import advances
import attendance
import dashboard
import employees
import incentive_pages
import output_pages
import payroll_pages
import settings
import settlement_pages
from payroll import ai

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # largest upload: 2 MB

DEFAULT_MONTH = "2026-11"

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


def recent_months(count=12):
    """Return (value, label) pairs, newest first, e.g. ("2026-12", "December 2026")."""
    today = date.today()
    year, month = today.year, today.month
    months = []
    for _ in range(count):
        first_day = date(year, month, 1)
        months.append((first_day.strftime("%Y-%m"), first_day.strftime("%B %Y")))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months


def month_choices():
    """The recent months, always including the default payroll month."""
    months = recent_months()
    if DEFAULT_MONTH not in [value for value, _ in months]:
        year, month = map(int, DEFAULT_MONTH.split("-"))
        months.append((DEFAULT_MONTH, date(year, month, 1).strftime("%B %Y")))
    return months


def selected_month():
    """The month picked in the top bar, or the default payroll month."""
    chosen = request.args.get("month")
    return chosen if chosen in [value for value, _ in month_choices()] else DEFAULT_MONTH


@app.context_processor
def layout_data():
    """Values that every page needs for the sidebar and top bar."""
    return {"menu": MENU, "months": month_choices(), "selected_month": selected_month(),
            "ai_on": ai.is_on()}


def add_page(group, title, url, endpoint):
    def view():
        return render_template("coming_soon.html", group=group, title=title)

    app.add_url_rule(url, endpoint, view)


dashboard.register(app, selected_month)
employees.register(app, selected_month)
attendance.register(app, selected_month)
settings.register(app, selected_month)
advances.register(app, selected_month)
payroll_pages.register(app, selected_month)
incentive_pages.register(app, selected_month)
output_pages.register(app, selected_month)
settlement_pages.register(app, selected_month)

# Pages that are not built yet.
for group_name, items in MENU:
    for page_title, page_url, page_endpoint in items:
        if page_endpoint not in app.view_functions:
            add_page(group_name, page_title, page_url, page_endpoint)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
