"""Excel template for incentive achievements: create it and read it back."""
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

# Input columns for each scheme type.
FIELDS = {
    "percent_of_value": ["target", "achieved", "uncollected_value"],
    "per_unit": ["units"],
    "team_pool": ["units", "team_days_worked"],
    "flat_kpi": ["kpi_met"],
}
TEAM = "TEAM"  # the row that holds the team pool's units


def sheet_name(scheme_id, month):
    return f"scheme {scheme_id} {month}"


def build_template(scheme, month, members, entries):
    """xlsx bytes with codes, names and any values already saved."""
    fields = FIELDS[scheme["scheme_type"]]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name(scheme["id"], month)
    sheet.append(["emp_code", "name", *fields])
    people = [(m["emp_code"], m["full_name"]) for m in members]
    if scheme["scheme_type"] == "team_pool":
        people.insert(0, (TEAM, "Whole team (enter units here)"))
    for code, name in people:
        entry = entries.get("" if code == TEAM else code, {})
        values = [entry.get(field) for field in fields]
        if "kpi_met" in fields and values[0] is not None:
            values = ["yes" if values[0] else "no"]
        sheet.append([code, name, *values])
        sheet.cell(sheet.max_row, 2).data_type = "s"  # never a formula
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDE", (12, 32, 18, 18, 18)):
        sheet.column_dimensions[letter].width = width
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def parse_value(field, value):
    """Return a number (or None if blank). Raises ValueError with a message."""
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if field == "kpi_met":
        if text.lower() in ("yes", "no"):
            return int(text.lower() == "yes")
        raise ValueError(f"kpi_met must be yes or no, not '{text}'.")
    try:
        number = float(text.replace(",", ""))
    except ValueError:
        raise ValueError(f"{field} must be a number, not '{text}'.") from None
    if not 0 <= number <= 1_000_000_000:  # also rejects nan and inf
        raise ValueError(f"{field} must be 0 or more.")
    return number


def read_upload(file, scheme, month, allowed_codes):
    """Return (values by emp_code, errors). "" is the team; None clears a row."""
    try:
        workbook = load_workbook(BytesIO(file.read()), data_only=True)
        sheet = workbook.worksheets[0]
        rows = list(sheet.iter_rows(values_only=True))
    except Exception:  # openpyxl raises many different errors for a bad file
        return {}, ["This file could not be read. Upload the .xlsx template."]
    if sheet.title != sheet_name(scheme["id"], month):
        return {}, ["This file is for another scheme or month. Download the template again."]

    fields = FIELDS[scheme["scheme_type"]]
    headers = [str(value or "").strip().lower() for value in (rows[0] if rows else [])]
    missing = [name for name in ("emp_code", *fields) if name not in headers]
    if missing:
        return {}, [f"Missing column(s): {', '.join(missing)}."]

    result, errors = {}, []
    for number, values in enumerate(rows[1:], start=2):
        raw = dict(zip(headers, values))
        code = str(raw.get("emp_code") or "").strip().upper()
        if not code and all(raw.get(f) in (None, "") for f in fields):
            continue
        is_team = code == TEAM and scheme["scheme_type"] == "team_pool"
        key = "" if is_team else code
        if not is_team and code not in allowed_codes:
            errors.append(f"Row {number}: emp_code '{code}' is not in this scheme.")
            continue
        if key in result:
            errors.append(f"Row {number}: {code} appears more than once.")
            continue
        entry = {}
        for field in fields:
            try:
                entry[field] = parse_value(field, raw.get(field))
            except ValueError as problem:
                errors.append(f"Row {number} ({code}): {problem}")
        result[key] = entry if any(v is not None for v in entry.values()) else None
    return result, errors
