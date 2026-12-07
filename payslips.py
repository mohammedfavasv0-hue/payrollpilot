"""Turn an approved payroll line into an A4 payslip PDF."""
from datetime import date
from io import BytesIO
from pathlib import Path

from flask import render_template
from xhtml2pdf import pisa

from payroll.words import amount_in_words

COMPANY = "Demo Solar LLC"
CSS_PATH = Path(__file__).with_name("static") / "payslip.css"


def month_label(month):
    return date.fromisoformat(f"{month}-01").strftime("%B %Y")


def payslip_data(line):
    """The earnings and deductions tables, and the totals."""
    earnings = [
        ("Basic salary", line["basic_salary"]),
        ("Housing allowance", line["housing_allowance"]),
        ("Transport allowance", line["transport_allowance"]),
        ("Other allowance", line["other_allowance"]),
    ]
    adjustment = line["earned_gross"] - line["monthly_gross"]
    if adjustment:
        earnings.append((f"Pro-rata adjustment ({line['payable_days']} days)", adjustment))
    earnings += [
        ("Overtime", line["normal_ot_pay"] + line["premium_ot_pay"]),
        ("Incentive", line["incentive"]),
    ]
    deductions = [
        ("Unpaid leave", line["unpaid_deduction"]),
        ("Advance recovery", line["advance_recovery"]),
    ]
    digits = "".join(line["iban"].split())[-4:]
    return {
        "earnings": earnings,
        "deductions": deductions,
        "total_earnings": sum(amount for _, amount in earnings),
        "total_deductions": sum(amount for _, amount in deductions),
        "bank": f"{line['bank_name'] or 'Bank'}, IBAN ending {digits}" if digits
                else "No IBAN on file",
        "joined": date.fromisoformat(line["joining_date"]).strftime("%d %b %Y"),
        # The PDF font has no arrow character.
        "breakdown": [{**item, "formula": item["formula"].replace("→", "to")}
                      for item in line["breakdown"]],
        "words": amount_in_words(line["net_pay"]),
    }


def payslip_pdf(line, month):
    """Return the PDF as bytes."""
    html = render_template(
        "payslip_pdf.html", line=line, slip=payslip_data(line), company=COMPANY,
        month_name=month_label(month), css=CSS_PATH.read_text(encoding="utf-8"))
    output = BytesIO()
    if pisa.CreatePDF(html, dest=output, encoding="utf-8").err:
        raise RuntimeError(f"Could not create the payslip for {line['emp_code']}.")
    return output.getvalue()


def file_name(line, month):
    return f"payslip-{month}-{line['emp_code']}.pdf"
