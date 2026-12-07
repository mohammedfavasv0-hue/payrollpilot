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

CREATE TABLE IF NOT EXISTS advances (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    emp_code           TEXT NOT NULL REFERENCES employees (emp_code),
    type               TEXT NOT NULL CHECK (type IN ('Salary Advance', 'Loan')),
    date_given         TEXT NOT NULL,
    amount             REAL NOT NULL CHECK (amount > 0),
    monthly_instalment REAL NOT NULL CHECK (monthly_instalment > 0),
    start_month        TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Closed')),
    notes              TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS advance_recoveries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    advance_id       INTEGER NOT NULL REFERENCES advances (id),
    month            TEXT NOT NULL,
    amount_recovered REAL NOT NULL CHECK (amount_recovered > 0),
    UNIQUE (advance_id, month)
);

CREATE TABLE IF NOT EXISTS payroll_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    month       TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'Draft' CHECK (status IN ('Draft', 'Approved', 'Paid')),
    created_at  TEXT NOT NULL,
    approved_at TEXT NOT NULL DEFAULT ''
);

-- data is a JSON snapshot of the employee, every amount, the breakdown and the checks.
CREATE TABLE IF NOT EXISTS payroll_lines (
    run_id   INTEGER NOT NULL REFERENCES payroll_runs (id),
    emp_code TEXT NOT NULL,
    data     TEXT NOT NULL,
    PRIMARY KEY (run_id, emp_code)
);

CREATE TABLE IF NOT EXISTS incentive_schemes (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    department        TEXT NOT NULL,
    name              TEXT NOT NULL,
    scheme_type       TEXT NOT NULL,
    slab_method       TEXT NOT NULL DEFAULT 'Flat',
    base              TEXT NOT NULL DEFAULT '',
    cap_type          TEXT NOT NULL DEFAULT 'None',
    cap_value         REAL NOT NULL DEFAULT 0,
    min_days_worked   REAL NOT NULL DEFAULT 0,
    exclude_probation INTEGER NOT NULL DEFAULT 0,
    effective_from    TEXT NOT NULL,
    active            INTEGER NOT NULL DEFAULT 1
);

-- effective_from on slabs keeps old versions when rates change.
CREATE TABLE IF NOT EXISTS incentive_slabs (
    scheme_id      INTEGER NOT NULL REFERENCES incentive_schemes (id),
    effective_from TEXT NOT NULL,
    from_value     REAL NOT NULL,
    to_value       REAL,
    rate           REAL NOT NULL
);

-- emp_code '' holds team-wide values (team pool units).
CREATE TABLE IF NOT EXISTS incentive_inputs (
    emp_code          TEXT NOT NULL,
    month             TEXT NOT NULL,
    scheme_id         INTEGER NOT NULL REFERENCES incentive_schemes (id),
    target            REAL,
    achieved          REAL,
    units             REAL,
    kpi_met           INTEGER,
    uncollected_value REAL,
    team_days_worked  REAL,
    PRIMARY KEY (emp_code, month, scheme_id)
);

-- results is the frozen calculation of an approved month.
CREATE TABLE IF NOT EXISTS incentive_approvals (
    scheme_id   INTEGER NOT NULL REFERENCES incentive_schemes (id),
    month       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'Draft' CHECK (status IN ('Draft', 'Approved')),
    approved_at TEXT NOT NULL DEFAULT '',
    results     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (scheme_id, month)
);

CREATE TABLE IF NOT EXISTS settlements (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    emp_code            TEXT NOT NULL REFERENCES employees (emp_code),
    last_day            TEXT NOT NULL,
    reason              TEXT NOT NULL,
    leave_days          REAL NOT NULL DEFAULT 0,
    unpaid_salary_days  REAL NOT NULL DEFAULT 0,
    notice_pay          REAL NOT NULL DEFAULT 0,
    other_deductions    REAL NOT NULL DEFAULT 0,
    airfare             REAL NOT NULL DEFAULT 0,
    earlier_unpaid_days REAL NOT NULL DEFAULT 0,
    status              TEXT NOT NULL DEFAULT 'Draft' CHECK (status IN ('Draft', 'Approved', 'Paid')),
    approved_at         TEXT NOT NULL DEFAULT '',
    paid_at             TEXT NOT NULL DEFAULT '',
    provision_held      REAL NOT NULL DEFAULT 0,
    provision_month     TEXT NOT NULL DEFAULT '',
    result              TEXT NOT NULL DEFAULT ''  -- frozen calculation once approved
);

-- Gratuity liability per employee at each posted month end.
CREATE TABLE IF NOT EXISTS provision_lines (
    month      TEXT NOT NULL,
    emp_code   TEXT NOT NULL,
    full_name  TEXT NOT NULL,
    department TEXT NOT NULL,
    liability  REAL NOT NULL,
    movement   REAL NOT NULL,
    PRIMARY KEY (month, emp_code)
);

-- Every change (or "Keep as is") made from the Review panel.
CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at        TEXT NOT NULL,
    user      TEXT NOT NULL,
    month     TEXT NOT NULL,
    emp_code  TEXT NOT NULL,
    action    TEXT NOT NULL CHECK (action IN ('fix', 'keep')),
    field     TEXT NOT NULL,
    old_value TEXT NOT NULL,
    new_value TEXT NOT NULL
);

-- AI answers, so the same question is not sent twice.
CREATE TABLE IF NOT EXISTS ai_cache (
    key        TEXT PRIMARY KEY,
    answer     TEXT NOT NULL,
    created_at TEXT NOT NULL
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
    # Dummy values for the demo WPS file.
    "employer_id": "0000000123456",
    "routing_code": "000000001",
    "cap_base": "Total wage",  # what the 2-year gratuity cap is based on
}

# Columns added after the first version of a table: (table, column, definition).
ADDED_COLUMNS = [
    ("payroll_runs", "paid_at", "TEXT NOT NULL DEFAULT ''"),
    ("payroll_runs", "wps_generated_at", "TEXT NOT NULL DEFAULT ''"),
]


def connect(path=None):
    """Open the database, creating any missing tables."""
    connection = sqlite3.connect(path or DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    for table, column, definition in ADDED_COLUMNS:
        existing = [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")]
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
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


def all_advances(connection):
    """Every advance with the employee's name, newest first."""
    rows = connection.execute(
        "SELECT a.*, e.full_name FROM advances a "
        "LEFT JOIN employees e ON e.emp_code = a.emp_code "
        "ORDER BY a.date_given DESC, a.id DESC"
    )
    return [dict(row) for row in rows]


def get_advance(connection, advance_id):
    row = connection.execute(
        "SELECT a.*, e.full_name FROM advances a "
        "LEFT JOIN employees e ON e.emp_code = a.emp_code WHERE a.id = ?",
        (advance_id,),
    ).fetchone()
    return dict(row) if row else None


def insert_advance(connection, advance):
    columns = ", ".join(advance)
    marks = ", ".join("?" for _ in advance)
    return connection.execute(
        f"INSERT INTO advances ({columns}) VALUES ({marks})", list(advance.values())
    ).lastrowid


def set_advance_status(connection, advance_id, status):
    connection.execute("UPDATE advances SET status = ? WHERE id = ?", (status, advance_id))


def recoveries_by_advance(connection):
    """Past recoveries, oldest first, grouped by advance id."""
    grouped = {}
    for row in connection.execute("SELECT * FROM advance_recoveries ORDER BY month"):
        grouped.setdefault(row["advance_id"], []).append(dict(row))
    return grouped


def insert_recovery(connection, advance_id, month, amount):
    connection.execute(
        "INSERT INTO advance_recoveries (advance_id, month, amount_recovered) VALUES (?, ?, ?)",
        (advance_id, month, amount),
    )


def get_run(connection, month):
    row = connection.execute("SELECT * FROM payroll_runs WHERE month = ?", (month,)).fetchone()
    return dict(row) if row else None


def last_locked_month(connection, month):
    """The latest approved or paid month before the given one, or None."""
    return connection.execute(
        "SELECT MAX(month) FROM payroll_runs WHERE month < ? AND status <> 'Draft'", (month,)
    ).fetchone()[0]


def insert_run(connection, month, created_at):
    return connection.execute(
        "INSERT INTO payroll_runs (month, created_at) VALUES (?, ?)", (month, created_at)
    ).lastrowid


def run_line_data(connection, run_id):
    rows = connection.execute(
        "SELECT data FROM payroll_lines WHERE run_id = ? ORDER BY emp_code", (run_id,)
    )
    return [row["data"] for row in rows]


def replace_run_lines(connection, run_id, lines):
    """lines is a list of (emp_code, data)."""
    connection.execute("DELETE FROM payroll_lines WHERE run_id = ?", (run_id,))
    connection.executemany(
        "INSERT INTO payroll_lines (run_id, emp_code, data) VALUES (?, ?, ?)",
        [(run_id, emp_code, data) for emp_code, data in lines],
    )


def set_run_approved(connection, run_id, approved_at):
    connection.execute(
        "UPDATE payroll_runs SET status = 'Approved', approved_at = ? WHERE id = ?",
        (approved_at, run_id),
    )


def all_schemes(connection):
    rows = connection.execute("SELECT * FROM incentive_schemes ORDER BY id")
    return [dict(row) for row in rows]


def save_scheme(connection, scheme, scheme_id=None):
    """Insert a scheme, or update it when scheme_id is given. Returns the id."""
    if scheme_id:
        changes = ", ".join(f"{column} = ?" for column in scheme)
        connection.execute(f"UPDATE incentive_schemes SET {changes} WHERE id = ?",
                           [*scheme.values(), scheme_id])
        return scheme_id
    columns = ", ".join(scheme)
    marks = ", ".join("?" for _ in scheme)
    return connection.execute(
        f"INSERT INTO incentive_schemes ({columns}) VALUES ({marks})", list(scheme.values())
    ).lastrowid


def scheme_slabs(connection, scheme_id):
    rows = connection.execute(
        "SELECT * FROM incentive_slabs WHERE scheme_id = ? ORDER BY effective_from, from_value",
        (scheme_id,))
    return [dict(row) for row in rows]


def replace_slabs(connection, scheme_id, effective_from, slabs):
    """slabs is a list of (from_value, to_value, rate) for one version."""
    connection.execute(
        "DELETE FROM incentive_slabs WHERE scheme_id = ? AND effective_from = ?",
        (scheme_id, effective_from))
    connection.executemany(
        "INSERT INTO incentive_slabs (scheme_id, effective_from, from_value, to_value, rate) "
        "VALUES (?, ?, ?, ?, ?)",
        [(scheme_id, effective_from, *slab) for slab in slabs])


def move_slabs(connection, scheme_id, old_start, new_start):
    connection.execute(
        "UPDATE incentive_slabs SET effective_from = ? WHERE scheme_id = ? AND effective_from = ?",
        (new_start, scheme_id, old_start))


def incentive_inputs(connection, scheme_id, month):
    rows = connection.execute(
        "SELECT * FROM incentive_inputs WHERE scheme_id = ? AND month = ?", (scheme_id, month))
    return {row["emp_code"]: dict(row) for row in rows}


def save_incentive_input(connection, scheme_id, month, emp_code, values):
    row = {"scheme_id": scheme_id, "month": month, "emp_code": emp_code, **values}
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    connection.execute(
        f"INSERT OR REPLACE INTO incentive_inputs ({columns}) VALUES ({marks})",
        list(row.values()))


def delete_incentive_input(connection, scheme_id, month, emp_code):
    connection.execute(
        "DELETE FROM incentive_inputs WHERE scheme_id = ? AND month = ? AND emp_code = ?",
        (scheme_id, month, emp_code))


def get_incentive_approval(connection, scheme_id, month):
    row = connection.execute(
        "SELECT * FROM incentive_approvals WHERE scheme_id = ? AND month = ?",
        (scheme_id, month)).fetchone()
    return dict(row) if row else None


def save_incentive_approval(connection, scheme_id, month, status, approved_at, results):
    connection.execute(
        "INSERT OR REPLACE INTO incentive_approvals "
        "(scheme_id, month, status, approved_at, results) VALUES (?, ?, ?, ?, ?)",
        (scheme_id, month, status, approved_at, results))


def locked_months(connection):
    """Approved and paid months, newest first."""
    rows = connection.execute(
        "SELECT month FROM payroll_runs WHERE status <> 'Draft' ORDER BY month DESC")
    return [row["month"] for row in rows]


def set_run_paid(connection, run_id, paid_at):
    connection.execute(
        "UPDATE payroll_runs SET status = 'Paid', paid_at = ? WHERE id = ?", (paid_at, run_id))


def set_wps_generated(connection, run_id, generated_at):
    connection.execute(
        "UPDATE payroll_runs SET wps_generated_at = ? WHERE id = ?", (generated_at, run_id))


def get_employee(connection, emp_code):
    row = connection.execute("SELECT * FROM employees WHERE emp_code = ?", (emp_code,)).fetchone()
    return dict(row) if row else None


def unpaid_leave_total(connection, emp_code, up_to_month):
    """Unpaid leave days recorded in the monthly inputs, up to and including a month."""
    return connection.execute(
        "SELECT COALESCE(SUM(unpaid_leave_days), 0) FROM monthly_inputs "
        "WHERE emp_code = ? AND month <= ?", (emp_code, up_to_month)).fetchone()[0]


def all_settlements(connection):
    rows = connection.execute(
        "SELECT s.*, e.full_name, e.department FROM settlements s "
        "JOIN employees e ON e.emp_code = s.emp_code ORDER BY s.id DESC")
    return [dict(row) for row in rows]


def get_settlement(connection, settlement_id):
    return next((s for s in all_settlements(connection) if s["id"] == settlement_id), None)


def save_settlement(connection, values, settlement_id=None):
    """Insert, or update when settlement_id is given. Returns the id."""
    if settlement_id:
        changes = ", ".join(f"{column} = ?" for column in values)
        connection.execute(f"UPDATE settlements SET {changes} WHERE id = ?",
                           [*values.values(), settlement_id])
        return settlement_id
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return connection.execute(
        f"INSERT INTO settlements ({columns}) VALUES ({marks})", list(values.values())
    ).lastrowid


def provision_months(connection):
    """Posted provision months, oldest first."""
    rows = connection.execute("SELECT DISTINCT month FROM provision_lines ORDER BY month")
    return [row["month"] for row in rows]


def provision_for(connection, month):
    rows = connection.execute(
        "SELECT * FROM provision_lines WHERE month = ? ORDER BY emp_code", (month,))
    return [dict(row) for row in rows]


def insert_provision(connection, rows):
    connection.executemany(
        "INSERT INTO provision_lines (month, emp_code, full_name, department, liability, movement) "
        "VALUES (:month, :emp_code, :full_name, :department, :liability, :movement)", rows)


def delete_provision(connection, month):
    connection.execute("DELETE FROM provision_lines WHERE month = ?", (month,))


def insert_audit(connection, entry):
    columns = ", ".join(entry)
    marks = ", ".join("?" for _ in entry)
    connection.execute(
        f"INSERT INTO audit_log ({columns}) VALUES ({marks})", list(entry.values()))


def audit_entries(connection, month):
    """Newest first."""
    rows = connection.execute("SELECT * FROM audit_log WHERE month = ? ORDER BY id DESC", (month,))
    return [dict(row) for row in rows]


def kept_values(connection, month):
    """{(emp_code, field, value)} confirmed with "Keep as is"."""
    return {(e["emp_code"], e["field"], e["old_value"])
            for e in audit_entries(connection, month) if e["action"] == "keep"}


def cached_answer(connection, key):
    row = connection.execute("SELECT answer FROM ai_cache WHERE key = ?", (key,)).fetchone()
    return row["answer"] if row else None


def cache_answer(connection, key, answer, created_at):
    connection.execute("INSERT OR REPLACE INTO ai_cache (key, answer, created_at) VALUES (?, ?, ?)",
                       (key, answer, created_at))


def latest_month(connection):
    """The latest month with attendance input or a payroll run, or None."""
    return connection.execute(
        "SELECT MAX(month) FROM (SELECT month FROM monthly_inputs "
        "UNION SELECT month FROM payroll_runs)").fetchone()[0]
