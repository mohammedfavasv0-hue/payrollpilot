"""Final settlement calculation and its journal lines. Pure functions only."""
from datetime import date, timedelta

from payroll.gratuity import ZERO, calculate_gratuity
from payroll.journal import ADVANCES, BANK, SALARIES, line
from payroll.salary import to_aed, total_salary

REASONS = ["Resignation", "Termination", "Contract end"]
SPECIAL_CASES = "Special cases (dismissal, free zone, UAE nationals) – check with HR/legal"
DUE_DAYS = 14

GRATUITY_EXPENSE = "Gratuity Expense"
PROVISION = "Provision for End of Service Benefits"
SETTLEMENT_PAYABLE = "Final Settlement Payable"


def due_date(last_day):
    return (date.fromisoformat(last_day) + timedelta(days=DUE_DAYS)).isoformat()


def days_left(last_day, today):
    """Days until the due date; negative means overdue."""
    return (date.fromisoformat(due_date(last_day)) - today).days


def calculate_settlement(employee, values, unpaid_leave_days, advance_balance, cap_base):
    """values holds the form inputs: last_day, leave_days, unpaid_salary_days,
    notice_pay (+ or -), other_deductions and airfare."""
    gratuity = calculate_gratuity(
        employee["basic_salary"], employee["joining_date"], values["last_day"],
        unpaid_leave_days, total_salary(employee), cap_base)
    basic = gratuity["basic"]
    leave = to_aed(basic * to_aed(values["leave_days"]) / 30)
    salary = to_aed(total_salary(employee) * to_aed(values["unpaid_salary_days"]) / 30)
    notice = to_aed(values["notice_pay"])
    airfare = to_aed(values["airfare"])
    advances = to_aed(advance_balance)
    other = to_aed(values["other_deductions"])
    total = gratuity["total"] + leave + salary + notice + airfare - advances - other
    return {
        "gratuity": gratuity, "leave_encashment": leave, "unpaid_salary": salary,
        "notice_pay": notice, "airfare": airfare, "advances": advances,
        "other_deductions": other, "total": total, "due_date": due_date(values["last_day"]),
    }


def journal_lines(result, department, provision_held):
    """Release the provision; any difference to the gratuity goes to expense."""
    gratuity = to_aed(result["gratuity"]["total"])
    held = to_aed(provision_held)
    lines = [
        line(PROVISION, department, debit=held),
        line(GRATUITY_EXPENSE, department, debit=gratuity - held),
        line("Leave Encashment Expense", department, debit=to_aed(result["leave_encashment"])),
        line(SALARIES, department, debit=to_aed(result["unpaid_salary"])),
        line("Notice Pay Expense", department, debit=to_aed(result["notice_pay"])),
        line("Airfare Expense", department, debit=to_aed(result["airfare"])),
        line(ADVANCES, credit=to_aed(result["advances"])),
        line("Other Recoveries", credit=to_aed(result["other_deductions"])),
        line(SETTLEMENT_PAYABLE, credit=to_aed(result["total"])),
    ]
    return [item for item in lines if item["debit"] or item["credit"]]


def payment_lines(total):
    total = to_aed(total)
    return [line(SETTLEMENT_PAYABLE, debit=total), line(BANK, credit=total)]


def explain(name, result):
    """Plain-English summary."""
    gratuity = result["gratuity"]
    service = (f"{gratuity['years']} years, {gratuity['months']} months and "
               f"{gratuity['days']} days")
    if not gratuity["eligible"]:
        text = f"{name} has {service} of service, which is less than 1 year, so no gratuity is due."
    else:
        text = (f"{name} has {service} of service. Gratuity is based on basic salary only "
                f"(AED {gratuity['basic']:,.2f}): 21 days' pay for each of the first 5 years "
                f"and 30 days' pay for each year after that, giving AED {gratuity['total']:,.2f}.")
        if gratuity["capped"]:
            text += f" It is limited to the 2-year cap of AED {gratuity['cap']:,.2f}."
    extra = result["leave_encashment"] + result["unpaid_salary"] + result["airfare"] + max(
        result["notice_pay"], ZERO)
    taken = result["advances"] + result["other_deductions"] - min(result["notice_pay"], ZERO)
    due = date.fromisoformat(result["due_date"]).strftime("%d %b %Y")
    return (f"{text} Other payments add AED {extra:,.2f} and deductions take off "
            f"AED {taken:,.2f}. The amount to pay is AED {result['total']:,.2f}, due by {due}.")
