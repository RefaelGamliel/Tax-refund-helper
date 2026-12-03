# form135_builder/section_46_validator.py
# Sums donation receipts for a tax year and computes the section 46 credit.
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from .tax_years import DONATION_CREDIT_RATE, DONATION_MAX_INCOME_SHARE, get_year


@dataclass
class DonationSummary:
    tax_year: int
    total: Decimal = Decimal(0)
    eligible: Decimal = Decimal(0)
    credit: Decimal = Decimal(0)
    included: list = field(default_factory=list)
    excluded: list = field(default_factory=list)   # (receipt, reason)
    notes: list = field(default_factory=list)


def summarize_donations(receipts, tax_year, taxable_income=Decimal(0),
                        donations_via_employer=Decimal(0)) -> DonationSummary:
    s = DonationSummary(tax_year=tax_year)
    for r in receipts:
        if r.amount is None:
            s.excluded.append((r, "אין סכום"))
        elif r.tax_year is not None and r.tax_year != tax_year:
            s.excluded.append((r, f"שייכת לשנת {r.tax_year}"))
        else:
            s.included.append(r)
            s.total += Decimal(r.amount)

    total_all = s.total + Decimal(donations_via_employer or 0)
    params = get_year(tax_year)
    minimum = Decimal(params["donation_min"])
    if total_all < minimum:
        s.notes.append(f"סך התרומות ({total_all:,.0f} ₪) נמוך מהמינימום השנתי ({minimum:,.0f} ₪) — אין זיכוי")
        return s

    eligible = total_all
    if taxable_income:
        cap = Decimal(taxable_income) * Decimal(str(DONATION_MAX_INCOME_SHARE))
        if eligible > cap:
            s.notes.append(f"התרומות מעל 30% מההכנסה החייבת; מוכר עד {cap:,.0f} ₪ (היתרה ניתנת להעברה לשנים הבאות)")
            eligible = cap
    s.eligible = eligible
    s.credit = (eligible * Decimal(str(DONATION_CREDIT_RATE))).quantize(Decimal("1"), ROUND_HALF_UP)
    if donations_via_employer:
        s.notes.append("כולל תרומות שדווחו בטופס 106 — ודא שאותן קבלות לא הועלו פעם נוספת")
    return s
