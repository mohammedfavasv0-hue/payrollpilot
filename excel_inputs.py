"""Excel template for monthly inputs: create it and read it back."""
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from payroll.attendance_checks import INPUT_FIELDS, is_blank, parse_input

HEADERS = ["emp_code", "name", *INPUT_FIELDS]


def build_template(month, employees):
    """Return an xlsx file (bytes) with codes and names filled in."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = month  # the upload checks this, so one month cannot go into another
    sheet.append(HEADERS)
    for number, employee in enumerate(employees, start=2):
        for column, value in enumerate((employee["emp_code"], employee["full_name"]), start=1):
            cell = sheet.cell(row=number, column=column, value=value)
            cell.data_type = "s"  # plain text, never a formula
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDEFGH", (12, 26, 14, 18, 20, 18, 18, 30)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "C2"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def read_upload(file, month, allowed_codes):
    """Read a filled template. Returns (inputs by emp_code, list of errors).

    Rows with nothing filled in are skipped.
    """
    try:
        workbook = load_workbook(BytesIO(file.read()), data_only=True)
        sheet = workbook.worksheets[0]
        rows = list(sheet.iter_rows(values_only=True))
    except Exception:  # openpyxl raises many different errors for a bad file
        return {}, ["This file could not be read. Upload the .xlsx template."]

    if sheet.title != month:
        return {}, [f"This file is for '{sheet.title}', but the selected month is {month}. "
                    "Download the template for this month."]
    headers = [str(value or "").strip().lower() for value in (rows[0] if rows else [])]
    missing = [name for name in HEADERS if name not in headers]
    if missing:
        return {}, [f"Missing column(s): {', '.join(missing)}."]

    inputs, errors, seen = {}, [], set()
    for number, values in enumerate(rows[1:], start=2):
        raw = dict(zip(headers, values))
        code = str(raw.get("emp_code") or "").strip().upper()
        if not code and is_blank(raw):
            continue
        if code not in allowed_codes:
            errors.append(f"Row {number}: emp_code '{code}' is not an employee for this month.")
            continue
        if code in seen:
            errors.append(f"Row {number}: {code} appears more than once.")
            continue
        seen.add(code)
        if is_blank(raw):
            continue
        data, row_errors = parse_input(raw)
        errors.extend(f"Row {number} ({code}): {message}" for message in row_errors)
        inputs[code] = data

    if not inputs and not errors:
        errors.append("No filled-in rows were found.")
    return inputs, errors
