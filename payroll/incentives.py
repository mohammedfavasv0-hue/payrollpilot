"""Incentive calculation. Pure functions only; money is AED, 2 decimals.

Order for every employee: eligibility -> calculate -> cap.
Incentives are never part of gratuity, which uses basic salary only.

Slabs are {"from_value", "to_value" (None = no upper limit), "rate"}:
  percent_of_value  from/to are achievement %, rate is % of the amount.
                    A % exactly on a boundary gets the higher slab.
  per_unit          from/to are units, rate is AED per unit.
                    From 40 to 60 means units 41 to 60.
  team_pool         one slab: rate is AED per team unit.
  flat_kpi          one slab: rate is the fixed AED amount.
"""
from decimal import Decimal

from payroll.salary import to_aed

ZERO = Decimal("0.00")
TYPES = {
    "percent_of_value": "Percent of value",
    "per_unit": "Per unit",
    "team_pool": "Team pool",
    "flat_kpi": "Fixed KPI bonus",
}
METHODS = ["Flat", "Tiered"]
CAP_TYPES = ["None", "% of basic", "Fixed"]


def dec(value):
    return Decimal(str(value))


def money(value):
    return f"{to_aed(value):,.2f}"


def short(value):
    """1.50 -> "1.5", 40.0 -> "40"."""
    text = f"{dec(value):.2f}"
    return text.rstrip("0").rstrip(".")


def percent_of_target(target, achieved):
    if not target or achieved is None:
        return None
    return dec(achieved) * 100 / dec(target)


def percent_of_value(slabs, target, achieved, method):
    """Return (amount, rate % of the slab reached)."""
    achieved = dec(achieved)
    percent = percent_of_target(target, achieved)
    if percent is None:
        # Without a target, only a single slab that starts at 0% can apply.
        if len(slabs) == 1 and not slabs[0]["from_value"]:
            return to_aed(achieved * dec(slabs[0]["rate"]) / 100), dec(slabs[0]["rate"])
        raise ValueError("A target is needed for these slabs.")

    reached = ZERO
    for slab in slabs:
        if percent >= dec(slab["from_value"]):
            reached = dec(slab["rate"])
    if method == "Flat":
        return to_aed(achieved * reached / 100), reached

    total = Decimal(0)
    for slab in slabs:
        low = dec(target) * dec(slab["from_value"]) / 100
        high = achieved
        if slab["to_value"] is not None:
            high = min(achieved, dec(target) * dec(slab["to_value"]) / 100)
        total += max(high - low, Decimal(0)) * dec(slab["rate"]) / 100
    return to_aed(total), reached


def per_unit(slabs, units, method):
    """Return (amount, AED per unit of the highest slab reached)."""
    units = dec(units)
    reached, total = ZERO, Decimal(0)
    for slab in slabs:
        low = dec(slab["from_value"])
        if units <= low:
            continue
        reached = dec(slab["rate"])
        high = units if slab["to_value"] is None else min(units, dec(slab["to_value"]))
        total += (high - low) * dec(slab["rate"])
    if method == "Flat":
        total = units * reached
    return to_aed(total), reached


def split_pool(pool, days_by_member):
    """Share the pool by days worked. The last person gets the rounding difference."""
    pool = to_aed(pool)
    members = [(code, dec(days)) for code, days in days_by_member.items() if dec(days) > 0]
    total_days = sum(days for _, days in members)
    shares = {code: ZERO for code in days_by_member}
    remaining = pool
    for position, (code, days) in enumerate(members):
        last = position == len(members) - 1
        share = remaining if last else min(to_aed(pool * days / total_days), remaining)
        shares[code] = share
        remaining -= share
    return shares


def ineligible_reason(scheme, member, month_end):
    if scheme["exclude_probation"] and member["probation_end_date"] >= month_end:
        return "is still on probation"
    minimum = scheme["min_days_worked"]
    if minimum:
        days = member["days_worked"]
        if days is None:
            return "has no attendance input for the month"
        if days < minimum:
            return f"worked {short(days)} days, below the minimum of {short(minimum)}"
    return None


def cap_amount(scheme, basic):
    if scheme["cap_type"] == "% of basic":
        return to_aed(dec(basic) * dec(scheme["cap_value"]) / 100)
    if scheme["cap_type"] == "Fixed":
        return to_aed(scheme["cap_value"])
    return None


def calculate_scheme(scheme, slabs, members, month_end, team_units=None):
    """Work out one scheme for one month.

    members: emp_code, full_name, basic_salary, probation_end_date, days_worked
    (from attendance, or None) and input (the saved achievement row, or {}).
    """
    slabs = sorted(slabs, key=lambda s: s["from_value"])
    kind, method = scheme["scheme_type"], scheme["slab_method"]
    other = "Tiered" if method == "Flat" else "Flat"
    blocked = {m["emp_code"]: ineligible_reason(scheme, m, month_end) for m in members}

    shares, team_days, pool = {}, {}, ZERO
    if kind == "team_pool":
        for member in members:
            days = member["input"].get("team_days_worked")
            days = member["days_worked"] if days is None else days
            team_days[member["emp_code"]] = 0 if blocked[member["emp_code"]] else (days or 0)
        if team_units is not None and slabs:
            pool = to_aed(dec(team_units) * dec(slabs[0]["rate"]))
        shares = split_pool(pool, team_days)

    results = []
    for member in members:
        code, name, entry = member["emp_code"], member["full_name"], member["input"]
        result = {
            "emp_code": code, "full_name": name, "target": entry.get("target"),
            "achieved": entry.get("achieved"), "units": entry.get("units"),
            "uncollected": entry.get("uncollected_value"), "percent": None, "rate": None,
            "earned": ZERO, "payable": ZERO, "capped": False, "other_amount": None,
        }
        results.append(result)
        if kind == "percent_of_value":
            result["percent"] = percent_of_target(entry.get("target"), entry.get("achieved"))

        if blocked[code]:
            result["status"] = "Not eligible"
            result["explanation"] = f"{name} is not eligible: {name} {blocked[code]}."
            continue

        amount, missing, text = ZERO, None, ""
        if not slabs:
            missing = "the scheme has no slabs for this month"
        elif kind == "percent_of_value":
            if entry.get("achieved") is None:
                missing = "no achievement has been entered"
            else:
                try:
                    amount, rate = percent_of_value(
                        slabs, entry.get("target"), entry["achieved"], method)
                except ValueError:
                    missing = "no target has been entered"
                else:
                    result["other_amount"] = percent_of_value(
                        slabs, entry.get("target"), entry["achieved"], other)[0]
                    result["rate"] = rate
                    reached = (f"{name} achieved {result['percent']:.1f}% of target "
                               f"(AED {money(entry['achieved'])} of {money(entry['target'])})"
                               if result["percent"] is not None else
                               f"{name} achieved AED {money(entry['achieved'])}")
                    if method == "Flat":
                        text = (f"{reached}, so the whole amount is paid at {short(rate)}% "
                                f"= AED {money(amount)}.")
                    else:
                        text = (f"{reached}. Each band is paid at its own rate, "
                                f"giving AED {money(amount)}.")
        elif kind == "per_unit":
            if entry.get("units") is None:
                missing = "no units have been entered"
            else:
                amount, rate = per_unit(slabs, entry["units"], method)
                result["other_amount"] = per_unit(slabs, entry["units"], other)[0]
                result["rate"] = rate
                how = ("all units at the rate reached" if method == "Flat"
                       else "each band at its own rate")
                text = (f"{name} completed {short(entry['units'])} units, paid {how} "
                        f"= AED {money(amount)}.")
        elif kind == "team_pool":
            if team_units is None:
                missing = "the team's units have not been entered"
            else:
                amount, rate = shares.get(code, ZERO), dec(slabs[0]["rate"])
                result["rate"] = rate
                text = (f"Team pool is {short(team_units)} units × AED {money(rate)} = "
                        f"AED {money(pool)}. {name} worked {short(team_days[code])} of "
                        f"{short(sum(dec(d) for d in team_days.values()))} team days, "
                        f"a share of AED {money(amount)}.")
        else:  # flat_kpi
            if entry.get("kpi_met") is None:
                missing = "the KPI result has not been entered"
            else:
                amount = to_aed(slabs[0]["rate"]) if entry["kpi_met"] else ZERO
                text = (f"{name} {'met' if entry['kpi_met'] else 'did not meet'} the KPI "
                        f"= AED {money(amount)}.")

        if missing:
            result["status"] = "No input"
            result["explanation"] = f"Nothing is paid to {name} because {missing}."
            continue

        result["earned"] = result["payable"] = amount
        limit = cap_amount(scheme, member["basic_salary"])
        if limit is not None and amount > limit:
            result["payable"], result["capped"] = limit, True
            text += f" The cap limits the payment to AED {money(limit)}."
        result["explanation"] = text
        result["status"] = ("Capped" if result["capped"]
                            else "OK" if result["payable"] else "Below slab")
    return results
