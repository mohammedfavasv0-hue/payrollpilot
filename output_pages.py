"""Payslips, WPS salary file and journal entry pages. Approved payrolls only."""
from contextlib import closing
from datetime import datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from flask import abort, redirect, render_template, request, send_file, url_for

import db
from payroll import journal as journals
from payroll.provision import provision_entries
from payroll.run import PayrollError, load_run, mark_paid
from payroll.settlement_run import settlement_entries
from payroll.wps import build_file, total_matches
from payslips import file_name, month_label, payslip_pdf


def approved_run(month):
    """The month's run if it is approved or paid, otherwise None."""
    with closing(db.connect()) as connection:
        run = load_run(connection, month)
    return run if run and run["status"] != "Draft" else None


def register(app, selected_month):
    def not_approved(title, group="Payroll"):
        return render_template("not_approved.html", group=group, title=title,
                               month_name=month_label(selected_month()))

    # Payslips

    def payslips():
        run = approved_run(selected_month())
        if not run:
            return not_approved("Payslips")
        return render_template("payslips.html", group="Payroll", title="Payslips", run=run)

    def payslip(emp_code):
        """View in the browser, or download with ?download=1."""
        month = selected_month()
        run = approved_run(month)
        if not run:
            return redirect(url_for("payslips", month=month))
        line = next((l for l in run["lines"] if l["emp_code"] == emp_code), None)
        if line is None:
            abort(404)
        return send_file(BytesIO(payslip_pdf(line, month)), mimetype="application/pdf",
                         as_attachment=bool(request.args.get("download")),
                         download_name=file_name(line, month))

    def payslips_zip():
        month = selected_month()
        run = approved_run(month)
        if not run:
            return redirect(url_for("payslips", month=month))
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for line in run["lines"]:
                archive.writestr(file_name(line, month), payslip_pdf(line, month))
        output.seek(0)
        return send_file(output, mimetype="application/zip", as_attachment=True,
                         download_name=f"payslips-{month}.zip")

    # WPS salary file

    def wps_file(connection, run, created):
        settings = db.get_settings(connection)
        return build_file(run["lines"], run["month"], settings["employer_id"],
                          settings["routing_code"], created)

    def wps():
        run = approved_run(selected_month())
        if not run:
            return not_approved("WPS Salary File")
        with closing(db.connect()) as connection:
            result = wps_file(connection, run, datetime.now())
        if run["status"] == "Paid":
            status = "Paid"
        elif run["wps_generated_at"]:
            status = "Generated"
        else:
            status = "Not generated"
        return render_template(
            "wps.html", group="Payroll", title="WPS Salary File", run=run, wps=result,
            status=status, matches=total_matches(result["text"]),
            error=request.args.get("error", ""))

    def wps_generate():
        month = selected_month()
        run = approved_run(month)
        if not run:
            return redirect(url_for("wps", month=month))
        created = datetime.now()
        with closing(db.connect()) as connection:
            result = wps_file(connection, run, created)
            if not result["records"] or not total_matches(result["text"]):
                return redirect(url_for("wps", month=month, error="No valid file to generate."))
            with connection:
                db.set_wps_generated(connection, run["id"],
                                     created.isoformat(sep=" ", timespec="seconds"))
        return send_file(BytesIO(result["text"].encode("ascii")), mimetype="text/plain",
                         as_attachment=True, download_name=result["filename"])

    def wps_paid():
        month = selected_month()
        error = None
        with closing(db.connect()) as connection:
            try:
                with connection:
                    mark_paid(connection, month)
            except PayrollError as problem:
                error = str(problem)
        return redirect(url_for("wps", month=month, error=error))

    # Journal entries

    def all_entries():
        with closing(db.connect()) as connection:
            months = db.locked_months(connection)
            entries = [entry for month in months
                       for entry in journals.entries_for_run(load_run(connection, month))]
            entries += provision_entries(connection) + settlement_entries(connection)
        for entry in entries:
            entry["debit"], entry["credit"] = journals.totals(entry["lines"])
            entry["balanced"] = journals.is_balanced(entry["lines"])
        return entries

    def journal():
        entries = all_entries()
        if not entries:
            return not_approved("Journal Entries", "Accounting")
        wanted = request.args.get("entry")
        chosen = next((e for e in entries if e["number"] == wanted), None)
        if chosen is None:  # default to the selected month's accrual
            chosen = next((e for e in entries if e["month"] == selected_month()), entries[0])
        return render_template("journal.html", group="Accounting", title="Journal Entries",
                               entries=entries, chosen=chosen)

    def journal_csv(number):
        entry = next((e for e in all_entries() if e["number"] == number), None)
        if entry is None:
            abort(404)
        if not entry["balanced"]:
            return redirect(url_for("journal", entry=number, month=selected_month()))
        return send_file(BytesIO(journals.to_csv(entry).encode("utf-8-sig")),
                         mimetype="text/csv", as_attachment=True,
                         download_name=f"{number}.csv")

    app.add_url_rule("/payslips", "payslips", payslips)
    app.add_url_rule("/payslips/all", "payslips_zip", payslips_zip)
    app.add_url_rule("/payslips/<emp_code>", "payslip", payslip)
    app.add_url_rule("/wps", "wps", wps)
    app.add_url_rule("/wps/generate", "wps_generate", wps_generate, methods=["POST"])
    app.add_url_rule("/wps/paid", "wps_paid", wps_paid, methods=["POST"])
    app.add_url_rule("/journal", "journal", journal)
    app.add_url_rule("/journal/<number>.csv", "journal_csv", journal_csv)
