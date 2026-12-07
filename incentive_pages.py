"""Incentives pages: scheme rules, slabs, achievements and approval."""
import re
from contextlib import closing
from datetime import datetime
from io import BytesIO

from flask import abort, redirect, render_template, request, send_file, url_for

import db
from incentive_excel import build_template, read_upload
from payroll.incentive_run import (IncentiveError, approve_scheme, check_editable,
                                   is_approved, reopen_scheme, results_for,
                                   slabs_for_month, team_members)
from payroll.incentives import CAP_TYPES, METHODS, TYPES, ZERO

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SLAB_ROWS = 6
MONTH_PATTERN = r"\d{4}-(0[1-9]|1[0-2])"


def number(text, highest=1_000_000_000):
    """A number from 0 to highest, or None."""
    try:
        value = float(text.strip().replace(",", ""))
    except ValueError:
        return None
    return value if 0 <= value <= highest else None


def validate_scheme(form, new):
    """Return (data, errors). Department, name and type are set only for new schemes."""
    data, errors = {}, []
    if new:
        data["department"] = form.get("department", "")
        data["name"] = form.get("name", "").strip()
        data["scheme_type"] = form.get("scheme_type", "")
        if data["department"] not in db.DEPARTMENTS:
            errors.append("Choose a department.")
        if not data["name"]:
            errors.append("Name is required.")
        if data["scheme_type"] not in TYPES:
            errors.append("Choose a scheme type.")
    data["slab_method"] = form.get("slab_method", "")
    data["base"] = form.get("base", "").strip()
    data["cap_type"] = form.get("cap_type", "")
    data["cap_value"] = number(form.get("cap_value", "") or "0")
    data["min_days_worked"] = number(form.get("min_days_worked", "") or "0", 31)
    data["exclude_probation"] = int("exclude_probation" in form)
    data["effective_from"] = form.get("effective_from", "").strip()
    data["active"] = int("active" in form)
    if data["slab_method"] not in METHODS:
        errors.append("Choose Flat or Tiered.")
    if data["cap_type"] not in CAP_TYPES:
        errors.append("Choose a cap type.")
    elif data["cap_value"] is None or (data["cap_type"] != "None" and not data["cap_value"]):
        errors.append("Cap value must be more than 0.")
    if data["min_days_worked"] is None:
        errors.append("Minimum days must be from 0 to 31.")
    if not re.fullmatch(MONTH_PATTERN, data["effective_from"]):
        errors.append("Effective from must be a month (YYYY-MM).")
    return data, errors


def validate_slabs(form, scheme_type):
    """Return (list of (from, to, rate), errors)."""
    slabs, errors = [], []
    for row in range(SLAB_ROWS):
        low, high, rate = (form.get(f"{key}{row}", "").strip() for key in ("from", "to", "rate"))
        if not (low or high or rate):
            continue
        slab = (number(low or "0"), number(high) if high else None, number(rate))
        if slab[0] is None or slab[2] is None or (high and slab[1] is None):
            errors.append(f"Row {row + 1}: enter numbers of 0 or more, including a rate.")
        elif slab[1] is not None and slab[1] <= slab[0]:
            errors.append(f"Row {row + 1}: 'to' must be more than 'from'.")
        else:
            slabs.append(slab)
    slabs.sort(key=lambda s: s[0])
    if not slabs and not errors:
        errors.append("Enter at least one row.")
    for first, second in zip(slabs, slabs[1:]):
        if first[1] is None or first[1] > second[0]:
            errors.append("Slabs must not overlap.")
            break
    if scheme_type in ("team_pool", "flat_kpi") and len(slabs) > 1:
        errors.append("This scheme type uses one row only.")
    return slabs, errors


def find_scheme(connection, scheme_id):
    scheme = next((s for s in db.all_schemes(connection) if s["id"] == scheme_id), None)
    if scheme is None:
        abort(404)
    return scheme


def flags_for(schemes, results):
    """Things to look at, across every scheme in the month."""
    flags = []
    for scheme in schemes:
        for r in results[scheme["id"]]:
            who = f"{r['full_name']} ({scheme['name']})"
            if r["capped"]:
                flags.append(f"{who}: capped from AED {r['earned']:,.2f} "
                             f"to AED {r['payable']:,.2f}.")
            if r["uncollected"]:
                flags.append(f"{who}: AED {r['uncollected']:,.2f} sales not collected yet.")
            if r["status"] == "No input":
                flags.append(f"{who}: {r['explanation']}")
    return flags


def register(app, selected_month):
    def back(scheme_id, **extra):
        return redirect(url_for("incentives", month=selected_month(), scheme=scheme_id, **extra))

    def incentives(errors=(), chosen_id=None):
        month = selected_month()
        with closing(db.connect()) as connection:
            schemes, results, approved_ids = [], {}, set()
            for s in db.all_schemes(connection):
                approved = is_approved(connection, s["id"], month)
                if not approved and s["effective_from"] > month:
                    continue
                schemes.append(s)
                # A switched-off scheme pays nothing, unless it was already approved.
                results[s["id"]] = (results_for(connection, s, month)
                                    if approved or s["active"] else [])
                if approved:
                    approved_ids.add(s["id"])
            wanted = chosen_id or request.args.get("scheme", type=int)
            scheme = next((s for s in schemes if s["id"] == wanted),
                          schemes[0] if schemes else None)
            slabs, team_units = [], None
            if scheme:
                slabs = slabs_for_month(connection, scheme["id"], month)
                team_units = team_members(connection, scheme, month)[1]
            run = db.get_run(connection, month)

        cards = [{**s, "total": sum((r["payable"] for r in results[s["id"]]), ZERO),
                  "approved": s["id"] in approved_ids} for s in schemes]
        rows = results[scheme["id"]] if scheme else []
        selected = next((r for r in rows if r["emp_code"] == request.args.get("emp")),
                        rows[0] if rows else None)
        return render_template(
            "incentives.html", group="Payroll", title="Incentives", active_page="incentives",
            cards=cards, scheme=scheme, slabs=slabs, rows=rows, selected=selected,
            approved=bool(scheme) and scheme["id"] in approved_ids,
            locked=bool(run) and run["status"] != "Draft",
            team_units=team_units, flags=flags_for(schemes, results),
            types=TYPES, methods=METHODS, cap_types=CAP_TYPES,
            errors=errors or request.args.getlist("error"),
        )

    def act(scheme_id, action):
        """Run an action on a scheme and show any problem on the page."""
        month = selected_month()
        with closing(db.connect()) as connection:
            scheme = find_scheme(connection, scheme_id)
            try:
                with connection:
                    action(connection, scheme, month)
            except IncentiveError as problem:
                return back(scheme_id, error=str(problem))
        return back(scheme_id)

    def incentive_approve(scheme_id):
        now = datetime.now().isoformat(sep=" ", timespec="seconds")
        return act(scheme_id, lambda c, s, m: approve_scheme(c, s, m, now))

    def incentive_reopen(scheme_id):
        return act(scheme_id, reopen_scheme)

    def incentive_rules(scheme_id):
        data, errors = validate_scheme(request.form, new=False)
        if errors:
            return back(scheme_id, error=errors)

        def save(connection, scheme, month):
            check_editable(connection, scheme_id, month)
            old_start = scheme["effective_from"]
            db.save_scheme(connection, data, scheme_id)
            # An earlier start date also applies to the first slab version.
            if data["effective_from"] < old_start:
                db.move_slabs(connection, scheme_id, old_start, data["effective_from"])

        return act(scheme_id, save)

    def incentive_new():
        data = {"slab_method": "Flat", "cap_type": "None", "effective_from": selected_month(),
                "scheme_type": "percent_of_value"}
        errors = []
        if request.method == "POST":
            data, errors = validate_scheme({**request.form.to_dict(), "active": "1"}, new=True)
            if not errors:
                with closing(db.connect()) as connection, connection:
                    scheme_id = db.save_scheme(connection, data)
                return redirect(url_for("incentive_slabs", scheme_id=scheme_id,
                                        month=selected_month()))
        return render_template(
            "incentive_form.html", group="Payroll", title="New scheme", active_page="incentives",
            data=data, errors=errors, types=TYPES, methods=METHODS, cap_types=CAP_TYPES,
            departments=db.DEPARTMENTS,
        )

    def incentive_slabs(scheme_id):
        month = selected_month()
        errors = []
        with closing(db.connect()) as connection:
            scheme = find_scheme(connection, scheme_id)
            current = slabs_for_month(connection, scheme_id, month)
            starts = max(month, scheme["effective_from"])
            values = {}
            for row, slab in enumerate(current):
                starts = slab["effective_from"]
                values[f"from{row}"] = f"{slab['from_value']:.12g}"
                values[f"to{row}"] = ("" if slab["to_value"] is None
                                      else f"{slab['to_value']:.12g}")
                values[f"rate{row}"] = f"{slab['rate']:.12g}"
            if request.method == "POST":
                values = request.form
                starts = request.form.get("effective_from", "")
                slabs, errors = validate_slabs(request.form, scheme["scheme_type"])
                if not re.fullmatch(MONTH_PATTERN, starts) or starts < scheme["effective_from"]:
                    errors.append(f"Effective from must be {scheme['effective_from']} or later.")
                if not errors:
                    # New rates must not change the current month if it is approved.
                    try:
                        with connection:
                            if starts <= month:
                                check_editable(connection, scheme_id, month)
                            db.replace_slabs(connection, scheme_id, starts, slabs)
                        return back(scheme_id)
                    except IncentiveError as problem:
                        errors = [str(problem)]
        return render_template(
            "incentive_slabs.html", group="Payroll", title=f"Slabs – {scheme['name']}",
            active_page="incentives", scheme=scheme, values=values, starts=starts,
            errors=errors, rows=range(SLAB_ROWS),
        )

    def incentive_template(scheme_id):
        month = selected_month()
        with closing(db.connect()) as connection:
            scheme = find_scheme(connection, scheme_id)
            members, _ = team_members(connection, scheme, month)
            entries = db.incentive_inputs(connection, scheme_id, month)
        return send_file(
            BytesIO(build_template(scheme, month, members, entries)), mimetype=XLSX_TYPE,
            as_attachment=True, download_name=f"incentive-{scheme_id}-{month}.xlsx")

    def incentive_upload(scheme_id):
        month = selected_month()
        file = request.files.get("file")
        if not file or not file.filename:
            return back(scheme_id, error="Choose a file to upload.")
        with closing(db.connect()) as connection:
            scheme = find_scheme(connection, scheme_id)
            members, _ = team_members(connection, scheme, month)
            values, errors = read_upload(file, scheme, month, {m["emp_code"] for m in members})
            if not errors:
                try:
                    with connection:
                        check_editable(connection, scheme_id, month)
                        for code, entry in values.items():
                            if entry is None:
                                db.delete_incentive_input(connection, scheme_id, month, code)
                            else:
                                db.save_incentive_input(connection, scheme_id, month, code, entry)
                except IncentiveError as problem:
                    errors = [str(problem)]
        if errors:
            return incentives(errors=errors, chosen_id=scheme_id)
        return back(scheme_id)

    app.add_url_rule("/incentives", "incentives", incentives)
    app.add_url_rule("/incentives/new", "incentive_new", incentive_new, methods=["GET", "POST"])
    base = "/incentives/<int:scheme_id>"
    app.add_url_rule(f"{base}/slabs", "incentive_slabs", incentive_slabs,
                     methods=["GET", "POST"])
    app.add_url_rule(f"{base}/template", "incentive_template", incentive_template)
    for name, view in (("rules", incentive_rules), ("upload", incentive_upload),
                       ("approve", incentive_approve), ("reopen", incentive_reopen)):
        app.add_url_rule(f"{base}/{name}", f"incentive_{name}", view, methods=["POST"])
