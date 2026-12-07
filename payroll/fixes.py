"""Apply a suggested fix, or keep the value, after a person confirms. Both are logged.

The new value always comes from the checks, never from the AI or the browser.
"""
import db
from payroll.run import PayrollError, build_lines, create_draft, now

USER = "HR Admin"  # the demo has no login


def decide(connection, month, emp_code, old_value, action, user=USER):
    """action is "fix" or "keep". old_value is what the confirm box showed.

    The caller commits.
    """
    run = db.get_run(connection, month)
    if run and run["status"] != "Draft":
        raise PayrollError(f"This month is {run['status'].lower()} and locked.")
    if action not in ("fix", "keep"):
        raise PayrollError("Unknown action.")
    fix = next((i["fix"] for line in build_lines(connection, month)
                if line["emp_code"] == emp_code
                for i in line["issues"] if i.get("fix")), None)
    if not fix or fix["old"] != old_value:
        raise PayrollError("This suggestion is out of date. Nothing was changed.")

    if action == "fix":
        db.update_employee(connection, emp_code, {fix["field"]: float(fix["new"])})
    db.insert_audit(connection, {
        "at": now(), "user": user, "month": month, "emp_code": emp_code, "action": action,
        "field": fix["field"], "old_value": fix["old"],
        "new_value": fix["new"] if action == "fix" else fix["old"]})
    if run:
        create_draft(connection, month)
