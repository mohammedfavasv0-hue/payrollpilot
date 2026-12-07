from datetime import date

from flask import Flask, render_template, request

app = Flask(__name__)

# Sidebar menu: (group name, [(page title, URL, endpoint name), ...])
MENU = [
    ("Overview", [
        ("Dashboard", "/", "dashboard"),
        ("Employees", "/employees", "employees"),
        ("Attendance & OT", "/attendance", "attendance"),
    ]),
    ("Payroll", [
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


@app.context_processor
def layout_data():
    """Values that every page needs for the sidebar and top bar."""
    months = recent_months()
    selected = request.args.get("month")
    if selected not in [value for value, _ in months]:
        selected = months[0][0]
    return {"menu": MENU, "months": months, "selected_month": selected}


def add_page(group, title, url, endpoint):
    template = "dashboard.html" if endpoint == "dashboard" else "coming_soon.html"

    def view():
        return render_template(template, group=group, title=title)

    app.add_url_rule(url, endpoint, view)


for group_name, items in MENU:
    for page_title, page_url, page_endpoint in items:
        add_page(group_name, page_title, page_url, page_endpoint)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
