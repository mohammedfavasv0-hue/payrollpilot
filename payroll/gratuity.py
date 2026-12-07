"""UAE gratuity. Pure functions only. Uses the LAST BASIC salary only.

Service is counted in calendar years and months, plus left-over days / 365,
after removing unpaid leave days. 01 Aug 2020 to 30 Nov 2026 = 6 years 4 months.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from payroll.salary import to_aed

ZERO = Decimal("0.00")
TIER_1_DAYS = 21  # per year, first 5 years
TIER_2_DAYS = 30  # per year, after 5 years
TIER_1_YEARS = Decimal(5)
CAP_MONTHS = 24   # 2 years' wage


def add_months(day, months):
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return day.replace(year=year, month=month,
                       day=min(day.day, calendar.monthrange(year, month)[1]))


def service_length(joining_date, last_day, unpaid_days=0):
    """Return (years, months, days) of service, both dates included."""
    start = date.fromisoformat(joining_date)
    end = date.fromisoformat(last_day) + timedelta(days=1 - float(unpaid_days))
    if end <= start:
        return 0, 0, 0
    months = (end.year - start.year) * 12 + end.month - start.month
    if add_months(start, months) > end:
        months -= 1
    return months // 12, months % 12, (end - add_months(start, months)).days


def service_in_years(years, months, days):
    return years + Decimal(months) / 12 + Decimal(days) / 365


def calculate_gratuity(basic, joining_date, last_day, unpaid_days=0, total_wage=None,
                       cap_base="Total wage", minimum_years=1):
    """Return the breakdown and total. minimum_years=0 is used for the monthly provision.

    The 2-year cap uses total wage or basic, as chosen in Settings.
    """
    basic = to_aed(basic)
    years, months, days = service_length(joining_date, last_day, unpaid_days)
    service = service_in_years(years, months, days)
    eligible = service >= minimum_years

    tier1_years = min(service, TIER_1_YEARS) if eligible else Decimal(0)
    tier2_years = max(service - TIER_1_YEARS, Decimal(0)) if eligible else Decimal(0)
    tier1 = to_aed(basic * tier1_years * TIER_1_DAYS / 30)
    tier2 = to_aed(basic * tier2_years * TIER_2_DAYS / 30)

    wage = basic if cap_base == "Basic" or total_wage is None else to_aed(total_wage)
    cap = to_aed(wage * CAP_MONTHS)
    total = min(tier1 + tier2, cap)
    return {
        "years": years, "months": months, "days": days,
        "service_years": service, "unpaid_days": float(unpaid_days),
        "eligible": eligible, "basic": basic, "daily_rate": to_aed(basic / 30),
        "tier1_days": tier1_years * TIER_1_DAYS, "tier1": tier1,
        "tier2_days": tier2_years * TIER_2_DAYS, "tier2": tier2,
        "cap": cap, "cap_base": cap_base, "capped": tier1 + tier2 > cap, "total": total,
    }
