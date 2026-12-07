"""Dashboard: the month's figures, the owner's summary, small charts and a PDF."""
from contextlib import closing
from io import BytesIO

from flask import render_template, send_file
from xhtml2pdf import pisa

import db
from payroll import ai_text
from payroll.insights import dashboard_facts, month_data
from payroll.run import previous_run
from payroll_pages import summary_cards
from payslips import COMPANY, CSS_PATH


def bars(pairs):
    """(label, value, width in %) for a bar chart."""
    highest = max((value for _, value in pairs), default=0)
    return [(label, value, float(value * 100 / highest) if highest else 0)
            for label, value in pairs]


def load(month):
    with closing(db.connect()) as connection:
        facts = dashboard_facts(connection, month)
        bullets, from_ai = ai_text.monthly_summary(connection, facts)
        previous = previous_run(connection, month)
    return facts, bullets, from_ai, previous


def register(app, selected_month):
    def dashboard():
        facts, bullets, from_ai, previous = load(selected_month())
        # summary_cards needs a "run": use the figures shown, saved or preview.
        with closing(db.connect()) as connection:
            _, lines, _ = month_data(connection, facts["month"])
        shown = {"lines": lines} if lines else None
        return render_template(
            "dashboard.html", group="Overview", title="Dashboard", facts=facts,
            bullets=bullets, from_ai=from_ai, cards=summary_cards(shown, previous),
            charts=[("Payroll cost by month", "AED", bars(facts["cost_by_month"])),
                    ("Cost by department", "AED", bars(facts["cost_by_department"])),
                    ("Overtime hours by month", "hours", bars(facts["ot_by_month"]))])

    def summary_pdf():
        facts, bullets, _, _ = load(selected_month())
        css = CSS_PATH.with_name("summary_pdf.css").read_text(encoding="utf-8")
        html = render_template("summary_pdf.html", facts=facts, bullets=bullets,
                               company=COMPANY, css=css)
        output = BytesIO()
        pisa.CreatePDF(html, dest=output)
        output.seek(0)
        return send_file(output, mimetype="application/pdf", as_attachment=True,
                         download_name=f"payroll-summary-{facts['month']}.pdf")

    app.add_url_rule("/", "dashboard", dashboard)
    app.add_url_rule("/dashboard/summary.pdf", "summary_pdf", summary_pdf)
