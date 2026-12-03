# form135_builder/tax_calculator.py
# Internal refund estimate. This is a simplified model:
#   tax = brackets(income) + surtax - credit points - section 46 credit
#   refund = tax withheld - tax
# Not yet modelled: pension/life-insurance credits & deductions, capital
# income, spouse calculation, mid-year residency, etc. → the estimate is
# conservative when the employer already applied those credits in payroll.
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from .tax_years import RATES, RESIDENT_BASE_CREDIT_POINTS, get_year


def _r(x) -> Decimal:
    return Decimal(x).quantize(Decimal("1"), ROUND_HALF_UP)


@dataclass
class TaxEstimate:
    tax_year: int
    income: Decimal
    gross_tax: Decimal
    surtax: Decimal
    credit_points: float
    credit_points_value: Decimal
    donation_credit: Decimal
    tax_due: Decimal
    tax_withheld: Decimal
    refund: Decimal                   # positive = refund, negative = owe
    verified_params: bool
    breakdown: list = field(default_factory=list)   # [{"from", "to", "rate", "tax"}]


def bracket_tax(income, year):
    """Progressive tax on annual income (top bracket 47%, surtax computed separately)."""
    params = get_year(year)
    income = Decimal(income)
    limits = [Decimal(m * 12) for m in params["monthly_brackets"]] + [None]
    tax, lower, rows = Decimal(0), Decimal(0), []
    for upper, rate in zip(limits, RATES + [RATES[-1]]):
        if income <= lower:
            break
        top = income if upper is None or income < upper else upper
        part = (top - lower) * Decimal(str(rate))
        rows.append({"from": _r(lower), "to": _r(top), "rate": round(rate * 100), "tax": _r(part)})
        tax += part
        if upper is None:
            break
        lower = upper
    return tax, rows


def estimate_refund(year, income, tax_withheld, credit_points=RESIDENT_BASE_CREDIT_POINTS,
                    donation_credit=Decimal(0)) -> TaxEstimate:
    params = get_year(year)
    income = Decimal(income)
    tax, rows = bracket_tax(income, year)
    surtax = max(Decimal(0), income - Decimal(params["surtax_threshold"])) * Decimal("0.03")
    points_value = Decimal(str(credit_points)) * Decimal(params["credit_point_monthly"]) * 12
    due = max(Decimal(0), tax + surtax - points_value)
    due = max(Decimal(0), due - Decimal(donation_credit))
    return TaxEstimate(
        tax_year=year, income=_r(income), gross_tax=_r(tax), surtax=_r(surtax),
        credit_points=credit_points, credit_points_value=_r(points_value),
        donation_credit=_r(donation_credit), tax_due=_r(due),
        tax_withheld=_r(tax_withheld), refund=_r(Decimal(tax_withheld) - due),
        verified_params=params["verified"], breakdown=rows)
