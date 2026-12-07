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
)
"""


def connect(path=None):
    """Open the database, creating the table if it is not there yet."""
    connection = sqlite3.connect(path or DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute(SCHEMA)
    return connection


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
