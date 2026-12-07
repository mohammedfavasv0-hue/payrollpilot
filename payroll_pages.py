"""Payroll Run page, approval and Excel register."""
from contextlib import closing
from datetime import date
from io import BytesIO

from flask import redirect, render_template, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.styles import Font

import db
from payroll import ai, ai_text, fixes
from payroll.insights import department_issues, month_label
from payroll.run import PayrollError, approve, create_draft, load_run, previous_run, totals

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
STEPS = ["Inputs", "Incentives", "Review", "Approve", "WPS & payslips"]
TABS = {"all": "All", "flagged": "Flagged", "ready": "Ready"}


def allowances(line):
    return line["housing_allowance"] + line["transport_allowance"] + line["other_allowance"]


def overtime(line):
    return line["normal_ot_pay"] + line["premium_ot_pay"]


def deductions(line):
    return line["unpaid_deduction"] + line["advance_recovery"]


# Excel register: (heading, value from a line)
COLUMNS = [
    ("Code", lambda l: l["emp_code"]),
    ("Employee", lambda l: l["full_name"]),
    ("Department", lambda l: l["department"]),
    ("Basic", lambda l: l["basic_salary"]),
    ("Allowances", allowances),
    ("Earned gross", lambda l: l["earned_gross"]),
    ("OT", overtime),
    ("Incentive", lambda l: l["incentive"]),
    ("Unpaid leave", lambda l: l["unpaid_deduction"]),
    ("Advance recovery", lambda l: l["advance_recovery"]),
    ("Net pay", lambda l: l["net_pay"]),
    ("Check", lambda l: l["status"]),
    ("Reasons", lambda l: " ".join(i["reason"] for i in l["issues"])),
]


def month_name(month):
    return date.fromisoformat(f"{month}-01").strftime("%B")


def summary_cards(run, previous):
    """(label, amount, change text) for the four cards."""
    current = totals(run["lines"]) if run else totals([])
    before = totals(previous["lines"]) if previous else None
    cards = []
    for key, label in (("gross", "Gross pay"), ("incentives", "Incentives"),
                       ("deductions", "Deductions"), ("net", "Net payable")):
        change = ""
        if run and before:
            name = month_name(previous["month"])
            if before[key]:
                percent = (current[key] - before[key]) * 100 / before[key]
                change = f"{percent:+.1f}% vs {name}"
            else:
                change = f"No change vs {name}" if not current[key] else f"Nothing in {name}"
        cards.append((label, current[key], change))
    return cards


def current_step(run):
    """Index in STEPS of the step the user is on."""
    if not run:
        return 0
    if run["status"] != "Draft":
        return 4
    if any("not approved yet" in i["reason"] for line in run["lines"] for i in line["issues"]):
        return 1
    return 2 if any(line["status"] == "Blocked" for line in run["lines"]) else 3


def build_register(run):
    """The payroll register as xlsx bytes."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = run["month"]
    sheet.append([f"Payroll register {run['month']} ({run['status']})"])
    sheet.append([heading for heading, _ in COLUMNS])
    for line in run["lines"]:
        sheet.append([value(line) for _, value in COLUMNS])
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text, never a formula
            else:
                cell.number_format = "#,##0.00"
    for cell in (*sheet[1], *sheet[2]):
        cell.font = Font(bold=True)
    for number, (heading, _) in enumerate(COLUMNS):
        sheet.column_dimensions["ABCDEFGHIJKLM"[number]].width = 24 if number in (1, 12) else 15
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def register(app, selected_month):
    def payroll_run(error="", question=""):
        month = selected_month()
        with closing(db.connect()) as connection:
            run = load_run(connection, month)
            previous = previous_run(connection, month)

        lines = run["lines"] if run else []
        for line in lines:
            line["allowances"] = allowances(line)
            line["ot"] = overtime(line)
            line["deductions"] = deductions(line)

        tab = request.args.get("tab", "all")
        tab = tab if tab in TABS else "all"
        groups = {
            "all": lines,
            "flagged": [l for l in lines if l["status"] != "Ready"],
            "ready": [l for l in lines if l["status"] == "Ready"],
        }
        issues = [{**issue, "emp_code": l["emp_code"], "full_name": l["full_name"]}
                  for l in lines for issue in l["issues"]]
        issues += department_issues(lines, previous) if run else []
        issues.sort(key=lambda i: i["level"] != "Blocker")
        selected = next((l for l in lines if l["emp_code"] == request.args.get("emp")), None)

        # The AI (or the offline templates) only writes text about these figures.
        explanation, answer, log, from_ai = "", "", [], False
        with closing(db.connect()) as connection:
            if run:
                texts, from_ai = ai_text.explain_issues(connection, issues)
                for issue, text in zip(issues, texts):
                    issue["explanation"] = text
                log = db.audit_entries(connection, month)
            if selected:
                before = next((l for l in previous["lines"]
                               if l["emp_code"] == selected["emp_code"]), None) if previous else None
                explanation, used = ai_text.explain_payslip(
                    connection, selected, before,
                    month_label(previous["month"]) if previous else "")
                from_ai = from_ai or used
            if run and question:
                answer, used = ai_text.answer_question(
                    connection, question, lines, previous, run["status"])
                from_ai = from_ai or used

        return render_template(
            "payroll_run.html", group="Payroll", title="Payroll Run", active_page="payroll_run",
            run=run, rows=groups[tab], tab=tab,
            tabs=[(key, label, len(groups[key])) for key, label in TABS.items()],
            cards=summary_cards(run, previous), steps=STEPS, step=current_step(run),
            issues=issues, blockers=sum(l["status"] == "Blocked" for l in lines),
            readiness=len(groups["ready"]) * 100 // len(lines) if lines else 0,
            ready_count=len(groups["ready"]), total=len(lines),
            selected=selected, explanation=explanation, question=question, answer=answer,
            examples=ai_text.EXAMPLE_QUESTIONS, audit_log=log,
            ai_failed=bool(run) and ai.is_on() and bool(issues or answer) and not from_ai,
            error=error or request.args.get("error", ""),
        )

    def change(action):
        """Run a payroll action, then go back to the page with any error."""
        month = selected_month()
        error = None
        with closing(db.connect()) as connection:
            try:
                with connection:
                    action(connection, month)
            except PayrollError as problem:
                error = str(problem)
        return redirect(url_for("payroll_run", month=month, error=error))

    def payroll_calculate():
        return change(create_draft)

    def payroll_approve():
        return change(approve)

    def payroll_export():
        month = selected_month()
        with closing(db.connect()) as connection:
            run = load_run(connection, month)
        if not run:
            return redirect(url_for("payroll_run", month=month, error="Run payroll first."))
        return send_file(BytesIO(build_register(run)), mimetype=XLSX_TYPE, as_attachment=True,
                         download_name=f"payroll-register-{month}.xlsx")

    def payroll_ask():
        return payroll_run(question=request.form.get("question", "").strip()[:300])

    def payroll_decide():
        return change(lambda connection, month: fixes.decide(
            connection, month, request.form.get("emp", ""), request.form.get("old", ""),
            request.form.get("action", "")))

    app.add_url_rule("/payroll-run", "payroll_run", payroll_run)
    app.add_url_rule("/payroll-run/ask", "payroll_ask", payroll_ask, methods=["POST"])
    app.add_url_rule("/payroll-run/decide", "payroll_decide", payroll_decide, methods=["POST"])
    app.add_url_rule("/payroll-run/calculate", "payroll_calculate", payroll_calculate,
                     methods=["POST"])
    app.add_url_rule("/payroll-run/approve", "payroll_approve", payroll_approve,
                     methods=["POST"])
    app.add_url_rule("/payroll-run/export", "payroll_export", payroll_export)
