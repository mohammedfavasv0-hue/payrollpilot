"""Checks for employee bank details."""
import re

# A UAE IBAN is "AE" followed by 21 digits: 23 characters in total.
UAE_IBAN_PATTERN = re.compile(r"AE[0-9]{21}")


def clean_iban(value):
    """Remove spaces and use capital letters. A blank or missing value gives ""."""
    return "".join((value or "").split()).upper()


def iban_error(value):
    """Return a message saying what is wrong with the IBAN, or None if it is fine.

    This checks the format only. It does not verify the IBAN check digits
    or that the bank account exists.
    """
    iban = clean_iban(value)
    if not iban:
        return "IBAN is missing."
    if not iban.startswith("AE"):
        return "UAE IBAN must start with AE."
    if len(iban) != 23:
        return f"UAE IBAN must be 23 characters (this one has {len(iban)})."
    if not UAE_IBAN_PATTERN.fullmatch(iban):
        return "UAE IBAN must have only digits after AE."
    return None
