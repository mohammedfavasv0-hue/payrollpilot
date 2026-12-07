"""Attendance & OT page: monthly input, Excel template and upload."""
from contextlib import closing
from io import BytesIO

from flask import redirect, render_template, request, send_file, url_for

import db
from excel_inputs import build_template, read_upload
from payroll.attendance_checks import (INPUT_FIELDS, NUMBER_FIELDS, employed_in_month,
                                       is_blank, parse_input, row_warnings)

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def employees_for_month(connection, month):
    """Everyone employed for at least part of the month."""
    rows = connection.execute("SELECT * FROM employees ORDER BY emp_code").fetchall()
    return [dict(r) for r in rows if employed_in_month(r["joining_date"], r["exit_date"], month)]


def register(app, selected_month):
    """Add the attendance pages to the app."""

    def page(connection, month, typed=None, errors=(), message=""):
        """Draw the page. typed holds unsaved values to show again after an error."""
        employees = employees_for_month(connection, month)
        saved = db.month_inputs(connection, month)
        ot_limit = float(db.get_settings(connection)["ot_alert_limit"])
        for employee in employees:
            code = employee["emp_code"]
            record = saved.get(code)
            employee["warnings"] = row_warnings(
                employee["joining_date"], record, month, ot_limit)
            values = (typed or {}).get(code) or record or {}
            employee["values"] = {
                field: f"{value:g}" if isinstance(value, float) else value
                for field, value in values.items()
            }

        records = [saved[e["emp_code"]] for e in employees if e["emp_code"] in saved]
        total_ot = sum(r["normal_ot_hours"] + r["premium_ot_hours"] for r in records)
        total_unpaid = sum(r["unpaid_leave_days"] for r in records)
        summary = [
            ("Employees with input", len(records), f"Of {len(employees)} employed"),
            ("Missing input", len(employees) - len(records), "Enter or upload",
             "warn" if len(employees) > len(records) else ""),
            ("Total OT hours", f"{total_ot:,.2f}", "Normal and premium"),
            ("Total unpaid leave days", f"{total_unpaid:,.2f}", "Deducted from pay"),
        ]
        return render_template(
            "attendance.html", group="Overview", title="Attendance & OT",
            active_page="attendance", summary=summary, employees=employees,
            number_fields=NUMBER_FIELDS, errors=errors, message=message,
        )

    def attendance():
        month = selected_month()
        with closing(db.connect()) as connection:
            if request.method == "GET":
                saved = request.args.get("saved", type=int)
                message = f"Saved input for {saved} employee(s)." if saved is not None else ""
                return page(connection, month, message=message)

            typed, to_save, to_delete, errors = {}, {}, [], []
            for employee in employees_for_month(connection, month):
                code = employee["emp_code"]
                if f"{code}-days_worked" not in request.form:
                    continue
                raw = {f: request.form.get(f"{code}-{f}", "") for f in INPUT_FIELDS}
                typed[code] = raw
                if is_blank(raw):
                    to_delete.append(code)  # a cleared row means "no input"
                    continue
                data, row_errors = parse_input(raw)
                errors.extend(f"{code} {employee['full_name']}: {m}" for m in row_errors)
                to_save[code] = data

            if errors:
                return page(connection, month, typed=typed, errors=errors)
            with connection:
                for code, data in to_save.items():
                    db.save_input(connection, code, month, data)
                for code in to_delete:
                    db.delete_input(connection, code, month)
        return redirect(url_for("attendance", month=month, saved=len(to_save)))

    def template():
        month = selected_month()
        with closing(db.connect()) as connection:
            employees = employees_for_month(connection, month)
        return send_file(
            BytesIO(build_template(month, employees)), mimetype=XLSX_TYPE,
            as_attachment=True, download_name=f"attendance-{month}.xlsx",
        )

    def upload():
        month = selected_month()
        if request.method == "GET":
            return redirect(url_for("attendance", month=month))
        file = request.files.get("file")
        with closing(db.connect()) as connection:
            if not file or not file.filename:
                return page(connection, month, errors=["Choose a file to upload."])
            codes = {e["emp_code"] for e in employees_for_month(connection, month)}
            inputs, errors = read_upload(file, month, codes)
            if errors:
                return page(connection, month, errors=errors)
            with connection:
                for code, data in inputs.items():
                    db.save_input(connection, code, month, data)
        return redirect(url_for("attendance", month=month, saved=len(inputs)))

    app.add_url_rule("/attendance", "attendance", attendance, methods=["GET", "POST"])
    app.add_url_rule("/attendance/template", "attendance_template", template)
    app.add_url_rule("/attendance/upload", "attendance_upload", upload, methods=["GET", "POST"])
