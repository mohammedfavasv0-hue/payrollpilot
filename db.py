"""SQLite database: connection and table setup."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("payroll.db")

DEPARTMENTS = ["Sales", "Projects", "Service", "Accounts", "Production", "Store", "Admin"]
STATUSES = ["Active", "Left"]

# Dates are stored as text, YYYY-MM-DD. A blank value is "".
SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    emp_code            TEXT PRIMARY KEY,
    full_name           TEXT NOT NULL,
    department          TEXT NOT NULL,
    designation         TEXT NOT NULL DEFAULT '',
    project             TEXT NOT NULL DEFAULT '',
    joining_date        TEXT NOT NULL,
    exit_date           TEXT NOT NULL DEFAULT '',
    probation_end_date  TEXT NOT NULL DEFAULT '',
    basic_salary        REAL NOT NULL CHECK (basic_salary > 0),
    housing_allowance   REAL NOT NULL DEFAULT 0,
    transport_allowance REAL NOT NULL DEFAULT 0,
    other_allowance     REAL NOT NULL DEFAULT 0,
    bank_name           TEXT NOT NULL DEFAULT '',
    iban                TEXT NOT NULL DEFAULT '',
    wps_person_id       TEXT NOT NULL DEFAULT '',
    status              TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Left'))
);

CREATE TABLE IF NOT EXISTS monthly_inputs (
    emp_code          TEXT NOT NULL REFERENCES employees (emp_code),
    month             TEXT NOT NULL,
    days_worked       REAL NOT NULL DEFAULT 0,
    paid_leave_days   REAL NOT NULL DEFAULT 0,
    unpaid_leave_days REAL NOT NULL DEFAULT 0,
    normal_ot_hours   REAL NOT NULL DEFAULT 0,
    premium_ot_hours  REAL NOT NULL DEFAULT 0,
    notes             TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (emp_code, month)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "days_per_month": "30",
    "hours_per_day": "8",
    "normal_ot_premium": "25",
    "premium_ot_premium": "50",
    "ot_base": "Basic salary",
    "ot_alert_limit": "40",
}


def connect(path=None):
    """Open the database, creating any missing tables."""
    connection = sqlite3.connect(path or DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def get_settings(connection):
    """Saved settings, with defaults for anything never changed."""
    saved = dict(connection.execute("SELECT key, value FROM settings").fetchall())
    return {**DEFAULT_SETTINGS, **saved}


def save_settings(connection, values):
    connection.executemany(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", values.items()
    )


def month_inputs(connection, month):
    """Saved inputs for a month, by employee code."""
    rows = connection.execute("SELECT * FROM monthly_inputs WHERE month = ?", (month,))
    return {row["emp_code"]: dict(row) for row in rows}


def save_input(connection, emp_code, month, data):
    row = {"emp_code": emp_code, "month": month, **data}
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    connection.execute(
        f"INSERT OR REPLACE INTO monthly_inputs ({columns}) VALUES ({marks})", list(row.values())
    )


def delete_input(connection, emp_code, month):
    connection.execute(
        "DELETE FROM monthly_inputs WHERE emp_code = ? AND month = ?", (emp_code, month)
    )


def next_emp_code(connection):
    """EMP001, EMP002, ..."""
    highest = connection.execute(
        "SELECT MAX(CAST(SUBSTR(emp_code, 4) AS INTEGER)) FROM employees"
    ).fetchone()[0]
    return f"EMP{(highest or 0) + 1:03d}"


def insert_employee(connection, employee):
    columns = ", ".join(employee)
    marks = ", ".join("?" for _ in employee)
    connection.execute(
        f"INSERT INTO employees ({columns}) VALUES ({marks})", list(employee.values())
    )


def update_employee(connection, emp_code, employee):
    changes = ", ".join(f"{column} = ?" for column in employee)
    connection.execute(
        f"UPDATE employees SET {changes} WHERE emp_code = ?",
        [*employee.values(), emp_code],
    )
