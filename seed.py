"""Fill payroll.db with 25 dummy employees. All names and bank details are made up.

Run:  python seed.py          (adds whatever is missing, keeps your data)
      python seed.py --reset  (delete employees and inputs, then start again)
"""
import sys
from datetime import date, timedelta

from db import (all_advances, all_schemes, all_settlements, connect, get_run, get_settings,
                insert_advance, insert_employee, insert_run, month_inputs, next_emp_code,
                provision_months, replace_run_lines, replace_slabs, save_incentive_input,
                save_input, save_scheme, save_settlement, set_run_approved)
from payroll.advances import record_recovery
from payroll.attendance_checks import days_in_month, employed_in_month
from payroll.calc import calculate_pay
from payroll.provision import post_provision
from payroll.run import (SNAPSHOT_FIELDS, approve, create_draft, load_run, month_recoveries,
                         to_json)

# name, department, designation, project, joined, basic, housing, transport, other
EMPLOYEES = [
    ("Ravi Menon", "Sales", "Senior Sales Engineer", "", "2021-03-14", 10000, 3500, 1200, 500),
    ("Faisal Rahman", "Sales", "Sales Engineer", "", "2022-06-01", 9000, 2800, 1000, 300),
    ("Neha Joshi", "Sales", "Sales Executive", "", "2023-09-10", 6000, 2200, 800, 200),
    ("Anjali Nair", "Sales", "Sales Executive", "", "2024-02-05", 5500, 2000, 800, 0),
    ("Sunil Pillai", "Projects", "Site Supervisor", "Al Quoz Rooftop PV", "2022-01-17", 6500, 2000, 800, 400),
    ("Omar Al Farsi", "Projects", "Project Manager", "Jebel Ali Solar Carport", "2019-11-03", 15000, 6000, 2000, 1000),
    ("Mark Villanueva", "Projects", "Electrical Engineer", "Al Quoz Rooftop PV", "2023-04-23", 8500, 3000, 1000, 0),
    ("Bikash Thapa", "Projects", "PV Installer", "Jebel Ali Solar Carport", "2023-07-02", 2800, 800, 400, 200),
    ("Imran Ali", "Projects", "PV Installer", "Al Quoz Rooftop PV", "2024-05-19", 2800, 800, 400, 200),
    ("Mohammed Irfan", "Service", "Service Technician", "", "2022-10-09", 4000, 1500, 500, 200),
    ("Joel Mathew", "Service", "O&M Engineer", "", "2021-08-22", 7000, 2500, 900, 0),
    ("Samir Khoury", "Service", "Service Manager", "", "2020-02-11", 12000, 4800, 1500, 500),
    ("Ahmed Hassan", "Accounts", "Accountant", "", "2020-08-01", 8000, 3000, 1000, 0),
    ("Priya Sharma", "Accounts", "Accounts Assistant", "", "2024-01-08", 4500, 1800, 600, 0),
    ("Maria Santos", "Accounts", "Accounts Officer", "", "2021-05-30", 4500, 1800, 700, 0),
    ("Arun Kumar", "Production", "Production Supervisor", "", "2021-12-12", 5800, 1800, 700, 300),
    ("Ramesh Yadav", "Production", "Assembly Technician", "", "2023-03-06", 2700, 800, 400, 150),
    ("Nuwan Perera", "Production", "Quality Inspector", "", "2022-09-18", 3800, 1200, 500, 0),
    ("Abdul Karim", "Production", "Machine Operator", "", "2026-08-16", 2600, 800, 400, 0),
    ("Joseph Thomas", "Store", "Storekeeper", "", "2026-11-18", 3500, 1400, 600, 0),
    ("Vijay Shetty", "Store", "Store Supervisor", "", "2020-06-15", 5000, 1800, 600, 200),
    ("Fatima Zahra", "Admin", "HR Officer", "", "2022-04-04", 7000, 2800, 800, 0),
    ("Grace Wanjiru", "Admin", "Receptionist", "", "2024-07-21", 3200, 1200, 500, 0),
    ("Hassan Ali", "Admin", "Driver", "", "2021-01-10", 2900, 900, 400, 300),
    ("Daniel Okafor", "Sales", "Business Development Executive", "", "2023-01-15", 6200, 2300, 900, 0),
    # Basic is changed to 80,000 after the October payroll: a deliberate typo.
    ("Rashid Khan", "Projects", "Site Engineer", "Jebel Ali Solar Carport", "2022-03-13", 8000, 3000, 1000, 0),
]

NO_IBAN = {"Sunil Pillai"}
SHORT_IBAN = {"Mohammed Irfan"}  # wrong length on purpose
LEFT = {"Daniel Okafor": "2026-09-30"}
BANKS = ["Emirates NBD", "ADCB", "Mashreq", "Dubai Islamic Bank", "RAKBANK"]


def build_employee(number, row):
    name, department, designation, project, joined, basic, housing, transport, other = row
    iban = f"AE070330000000{number:09d}"  # AE + 21 digits
    if name in NO_IBAN:
        iban = ""
    elif name in SHORT_IBAN:
        iban = iban[:-2]
    return {
        "emp_code": f"EMP{number:03d}",
        "full_name": name,
        "department": department,
        "designation": designation,
        "project": project,
        "joining_date": joined,
        "exit_date": LEFT.get(name, ""),
        # Probation is 6 months (about 182 days) from joining.
        "probation_end_date": (date.fromisoformat(joined) + timedelta(days=182)).isoformat(),
        "basic_salary": basic,
        "housing_allowance": housing,
        "transport_allowance": transport,
        "other_allowance": other,
        "bank_name": BANKS[number % len(BANKS)],
        "iban": iban,
        "wps_person_id": f"{10000000000000 + number}",
        "status": "Left" if name in LEFT else "Active",
    }


SEED_MONTH = "2026-11"
NO_INPUT = {"Nuwan Perera"}  # left without input on purpose

# Changes from a normal month (30 days worked, no leave, no OT).
INPUT_CHANGES = {
    "Imran Ali": {"normal_ot_hours": 62},
    "Maria Santos": {"days_worked": 27, "unpaid_leave_days": 3},
    "Joseph Thomas": {"days_worked": 13, "notes": "Joined 18 Nov"},
    "Bikash Thapa": {"normal_ot_hours": 18, "premium_ot_hours": 6},
    "Mohammed Irfan": {"normal_ot_hours": 12, "premium_ot_hours": 8},
    "Ramesh Yadav": {"normal_ot_hours": 22},
    "Priya Sharma": {"days_worked": 28, "paid_leave_days": 2},
}


def seed_inputs(connection):
    """Add November 2026 inputs. Returns how many, or 0 if the month has data."""
    if month_inputs(connection, SEED_MONTH):
        return 0
    employees = connection.execute("SELECT * FROM employees").fetchall()
    added = 0
    with connection:
        for employee in employees:
            name = employee["full_name"]
            if name in NO_INPUT or not employed_in_month(
                    employee["joining_date"], employee["exit_date"], SEED_MONTH):
                continue
            data = {"days_worked": 30, "paid_leave_days": 0, "unpaid_leave_days": 0,
                    "normal_ot_hours": 0, "premium_ot_hours": 0, "notes": "",
                    **INPUT_CHANGES.get(name, {})}
            save_input(connection, employee["emp_code"], SEED_MONTH, data)
            added += 1
    return added


# name, type, date given, amount, instalment, start month, months already recovered, notes
ADVANCES = [
    ("Ahmed Hassan", "Salary Advance", "2026-07-25", 3000, 500, "2026-08",
     ["2026-08", "2026-09", "2026-10"], "School fees"),
    ("Mark Villanueva", "Loan", "2026-05-20", 12000, 1000, "2026-06",
     ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"], "Family loan"),
    ("Arun Kumar", "Loan", "2026-02-15", 4000, 1000, "2026-03",
     ["2026-03", "2026-04", "2026-05", "2026-06"], "Fully repaid"),
    # 400 is left, which is less than the 800 instalment.
    ("Bikash Thapa", "Salary Advance", "2026-08-22", 2000, 800, "2026-09",
     ["2026-09", "2026-10"], "Travel home"),
]


def seed_advances(connection):
    """Add the dummy advances. Returns how many, or 0 if any advance exists."""
    if all_advances(connection):
        return 0
    codes = dict(connection.execute("SELECT full_name, emp_code FROM employees").fetchall())
    added = 0
    with connection:
        for name, kind, given, amount, instalment, start, months, notes in ADVANCES:
            if name not in codes:
                continue
            advance_id = insert_advance(connection, {
                "emp_code": codes[name], "type": kind, "date_given": given, "amount": amount,
                "monthly_instalment": instalment, "start_month": start, "notes": notes})
            for month in months:
                record_recovery(connection, advance_id, month)
            added += 1
    return added


HISTORY_MONTH = "2026-10"
HISTORY_OT = {"Ramesh Yadav": 18, "Bikash Thapa": 10, "Imran Ali": 20}


def add_typo_employee(connection):
    """Add Rashid Khan to a database seeded before this employee existed."""
    if connection.execute("SELECT 1 FROM employees WHERE full_name = 'Rashid Khan'").fetchone():
        return
    code = next_emp_code(connection)
    with connection:
        insert_employee(connection, build_employee(int(code[3:]), EMPLOYEES[-1]))
        save_input(connection, code, SEED_MONTH, {"days_worked": 30})


def seed_history(connection):
    """Create the approved October run, then make the salary typo.

    Returns False if October already has a run.
    """
    if get_run(connection, HISTORY_MONTH):
        return False
    with connection:
        if not month_inputs(connection, HISTORY_MONTH):
            for employee in connection.execute("SELECT * FROM employees").fetchall():
                if employed_in_month(employee["joining_date"], employee["exit_date"],
                                     HISTORY_MONTH):
                    save_input(connection, employee["emp_code"], HISTORY_MONTH, {
                        "days_worked": 31,
                        "normal_ot_hours": HISTORY_OT.get(employee["full_name"], 0)})
        create_draft(connection, HISTORY_MONTH)
        # Past history, so it is approved even though some bank details are bad.
        approve(connection, HISTORY_MONTH, allow_blockers=True)
        connection.execute(
            "UPDATE employees SET basic_salary = 80000 "
            "WHERE full_name = 'Rashid Khan' AND basic_salary = 8000")
    return True


# Overtime hours in the older months, so that the trend chart has something to show.
OLDER_OT = {
    "2026-05": {"Ramesh Yadav": 10, "Imran Ali": 12},
    "2026-06": {"Ramesh Yadav": 14, "Imran Ali": 18, "Bikash Thapa": 8},
    "2026-07": {"Ramesh Yadav": 24, "Imran Ali": 26, "Bikash Thapa": 16},
    "2026-08": {"Ramesh Yadav": 20, "Imran Ali": 30, "Bikash Thapa": 12},
    "2026-09": {"Ramesh Yadav": 16, "Imran Ali": 22, "Bikash Thapa": 9},
}


def seed_older_history(connection):
    """Add approved May-September 2026 runs. Returns how many were added.

    Salaries come from the October snapshot where possible, so that changes made
    since (like the 80,000 typo) do not leak into the past.
    """
    october = load_run(connection, HISTORY_MONTH)
    snapshot = {l["emp_code"]: l for l in october["lines"]} if october else {}
    settings = get_settings(connection)
    added = 0
    with connection:
        for month, overtime in OLDER_OT.items():
            if get_run(connection, month):
                continue
            employees = [
                {**dict(row), **{f: snapshot[row["emp_code"]][f] for f in SNAPSHOT_FIELDS
                                 if row["emp_code"] in snapshot}}
                for row in connection.execute("SELECT * FROM employees ORDER BY emp_code")]
            employees = [e for e in employees
                         if employed_in_month(e["joining_date"], e["exit_date"], month)]
            if not month_inputs(connection, month):
                for e in employees:
                    save_input(connection, e["emp_code"], month, {
                        "days_worked": days_in_month(month),
                        "normal_ot_hours": overtime.get(e["full_name"], 0)})
            inputs = month_inputs(connection, month)
            recoveries = month_recoveries(connection, month)
            lines = []
            for e in employees:
                items = recoveries.get(e["emp_code"], [])
                line = {field: e[field] for field in SNAPSHOT_FIELDS}
                line.update(calculate_pay(e, inputs.get(e["emp_code"]), month, settings, items))
                line.update(issues=[], status="Ready", advances=[
                    {"advance_id": i["advance_id"], "amount": i["instalment_due"]}
                    for i in items])
                lines.append((e["emp_code"], to_json(line)))
            run_id = insert_run(connection, month, f"{month}-28 10:00:00")
            replace_run_lines(connection, run_id, lines)
            set_run_approved(connection, run_id, f"{month}-28 10:00:00")
            added += 1
    return added


# (scheme rules, slabs, inputs by employee name; "" is the whole team)
SCHEMES = [
    ({"department": "Sales", "name": "Sales commission", "scheme_type": "percent_of_value",
      "base": "Collected sales", "cap_type": "% of basic", "cap_value": 100,
      "min_days_worked": 22, "exclude_probation": 1},
     [(0, 80, 0), (80, 100, 1), (100, 120, 1.5), (120, None, 2)],
     {"Ravi Menon": {"target": 500000, "achieved": 560000},
      "Faisal Rahman": {"target": 450000, "achieved": 470000},
      "Neha Joshi": {"target": 300000, "achieved": 390000},
      "Anjali Nair": {"target": 400000, "achieved": 300000, "uncollected_value": 85000}}),
    ({"department": "Projects", "name": "On-time project pool", "scheme_type": "team_pool",
      "base": "On-time projects"},
     [(0, None, 300)],
     {"": {"units": 16}}),
    ({"department": "Service", "name": "Service response bonus", "scheme_type": "per_unit",
      "base": "Calls closed within 48 hours"},
     [(0, None, 25)],
     {"Mohammed Irfan": {"units": 38}, "Joel Mathew": {"units": 28},
      "Samir Khoury": {"units": 0}}),
    ({"department": "Accounts", "name": "Collections bonus", "scheme_type": "percent_of_value",
      "base": "90+ day dues recovered"},
     [(0, None, 0.5)],
     {"Priya Sharma": {"achieved": 180000}, "Ahmed Hassan": {"achieved": 0},
      "Maria Santos": {"achieved": 0}}),
    ({"department": "Production", "name": "Production output bonus", "scheme_type": "per_unit",
      "slab_method": "Tiered", "base": "Units above the standard of 40"},
     [(40, 60, 10), (60, None, 20)],
     {"Ramesh Yadav": {"units": 80}, "Nuwan Perera": {"units": 38},
      "Abdul Karim": {"units": 32}, "Arun Kumar": {"units": 30}}),
]


def seed_incentives(connection):
    """Add the November schemes, unapproved. Returns how many were added."""
    if all_schemes(connection):
        return 0
    codes = dict(connection.execute("SELECT full_name, emp_code FROM employees").fetchall())
    codes[""] = ""
    with connection:
        for rules, slabs, inputs in SCHEMES:
            scheme_id = save_scheme(connection, {**rules, "effective_from": SEED_MONTH})
            replace_slabs(connection, scheme_id, SEED_MONTH, slabs)
            for name, values in inputs.items():
                if name in codes:
                    save_incentive_input(connection, scheme_id, SEED_MONTH, codes[name], values)
    return len(SCHEMES)


def seed_gratuity(connection):
    """Post October's provision and add Ahmed's draft resignation. Returns True if added."""
    added = False
    with connection:
        if not provision_months(connection):
            post_provision(connection, HISTORY_MONTH)
            added = True
        row = connection.execute(
            "SELECT emp_code FROM employees WHERE full_name = 'Ahmed Hassan'").fetchone()
        if row and not all_settlements(connection):
            save_settlement(connection, {
                "emp_code": row["emp_code"], "last_day": "2026-11-30",
                "reason": "Resignation", "leave_days": 12})
            added = True
    return added


def seed(connection, reset=False):
    """Add the dummy employees. Returns False if data exists and reset is off."""
    if connection.execute("SELECT COUNT(*) FROM employees").fetchone()[0] and not reset:
        return False
    with connection:
        for table in ("audit_log", "ai_cache", "settlements", "provision_lines", "incentive_approvals","incentive_inputs", "incentive_slabs",
                      "incentive_schemes"):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM payroll_lines")
        connection.execute("DELETE FROM payroll_runs")
        connection.execute("DELETE FROM advance_recoveries")
        connection.execute("DELETE FROM advances")
        connection.execute("DELETE FROM monthly_inputs")
        connection.execute("DELETE FROM employees")
        for number, row in enumerate(EMPLOYEES, start=1):
            insert_employee(connection, build_employee(number, row))
    return True


def run_all(connection, reset=False):
    """Every seed step in order. Returns messages saying what was done."""
    messages = []
    if seed(connection, reset=reset):
        messages.append(f"Added {len(EMPLOYEES)} dummy employees.")
    else:
        messages.append("Employees already exist (kept). Use --reset to start again.")
    add_typo_employee(connection)
    messages.append(f"Added {seed_inputs(connection)} monthly inputs for {SEED_MONTH}.")
    messages.append(f"Added {seed_advances(connection)} advances.")
    if seed_history(connection):
        messages.append(f"Created the approved {HISTORY_MONTH} payroll run.")
    messages.append(f"Added {seed_older_history(connection)} older payroll months.")
    messages.append(f"Added {seed_incentives(connection)} incentive schemes.")
    if seed_gratuity(connection):
        messages.append("Added the October gratuity provision and Ahmed's draft settlement.")
    return messages


if __name__ == "__main__":
    database = connect()
    print("\n".join(run_all(database, reset="--reset" in sys.argv)))
    database.close()
