"""Salary calculations. Money is in AED, rounded to 2 decimals."""
from decimal import ROUND_HALF_UP, Decimal

SALARY_FIELDS = ("basic_salary", "housing_allowance", "transport_allowance", "other_allowance")


def to_aed(value):
    """Turn a number or text into an exact AED amount with 2 decimals."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def total_salary(employee):
    """Basic salary plus all allowances."""
    return sum((to_aed(employee[field]) for field in SALARY_FIELDS), Decimal("0.00"))
