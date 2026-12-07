"""Simplified WPS salary file (SIF style). DEMO FORMAT, not for a real bank.

EDR,person id,routing code,IBAN,start,end,days,fixed,variable,unpaid leave days
SCR,employer id,routing code,file date,time,salary month,EDR count,total,AED
"""
from datetime import date
from decimal import Decimal

from payroll.attendance_checks import days_in_month
from payroll.validators import clean_iban, iban_error

ZERO = Decimal("0.00")


def exclusion_reason(line):
    """Why an employee cannot go in the file, or None."""
    reasons = []
    if iban_error(line["iban"]):
        reasons.append(iban_error(line["iban"]))
    person = line["wps_person_id"].strip()
    if not person:
        reasons.append("WPS person ID is missing.")
    elif not (person.isascii() and person.isdigit()):
        reasons.append("WPS person ID must contain digits only.")
    if line["net_pay"] <= 0:
        reasons.append("Net pay is zero or negative.")
    return " ".join(reasons) or None


def pay_period(line, month):
    """First and last paid day (joiners and leavers have a shorter period)."""
    start = max(f"{month}-01", line["joining_date"])
    end = f"{month}-{days_in_month(month):02d}"
    if line["exit_date"]:
        end = min(end, line["exit_date"])
    return start, end


def edr_record(line, month, routing_code):
    start, end = pay_period(line, month)
    variable = line["normal_ot_pay"] + line["premium_ot_pay"] + line["incentive"]
    fixed = line["net_pay"] - variable  # so that fixed + variable = net pay
    if fixed < 0:
        fixed, variable = ZERO, line["net_pay"]
    return {
        "emp_code": line["emp_code"], "full_name": line["full_name"],
        "person_id": line["wps_person_id"].strip(), "routing_code": routing_code,
        "iban": clean_iban(line["iban"]), "start": start, "end": end,
        "days": (date.fromisoformat(end) - date.fromisoformat(start)).days + 1,
        "fixed": fixed, "variable": variable, "unpaid_days": line["unpaid_days"],
    }


def build_file(payroll_lines, month, employer_id, routing_code, created):
    """created is a datetime. Returns the records, exclusions, total, text and name."""
    records, excluded = [], []
    for line in payroll_lines:
        reason = exclusion_reason(line)
        if reason:
            excluded.append({"emp_code": line["emp_code"], "full_name": line["full_name"],
                             "net_pay": line["net_pay"], "reason": reason})
        else:
            records.append(edr_record(line, month, routing_code))

    total = sum((r["fixed"] + r["variable"] for r in records), ZERO)
    rows = [["EDR", r["person_id"], r["routing_code"], r["iban"], r["start"], r["end"],
             r["days"], f"{r['fixed']:.2f}", f"{r['variable']:.2f}", f"{r['unpaid_days']:g}"]
            for r in records]
    year, number = month.split("-")
    scr = ["SCR", employer_id, routing_code, created.strftime("%Y-%m-%d"),
           created.strftime("%H%M"), f"{number}{year}", len(records), f"{total:.2f}", "AED"]
    return {
        "records": records,
        "excluded": excluded,
        "total": total,
        "rows": [*rows, scr],
        "text": "".join(",".join(str(v) for v in row) + "\r\n" for row in [*rows, scr]),
        "filename": f"{employer_id}_{created.strftime('%y%m%d_%H%M%S')}.SIF",
    }


def total_matches(text):
    """True if the SCR total equals the sum of the EDR amounts in the file text."""
    rows = [row.split(",") for row in text.splitlines()]
    paid = sum((Decimal(r[7]) + Decimal(r[8]) for r in rows if r[0] == "EDR"), ZERO)
    summary = rows[-1]
    return (summary[0] == "SCR" and Decimal(summary[7]) == paid
            and int(summary[6]) == len(rows) - 1)
