# form135_builder/tax_years.py
# The lowest yearly donation that gives a credit (section 46), for the years the tool supports.
# verified: read in the notes of the official Form 135 of that year (code 037/237).

TAX_YEARS = {
    2017: {"donation_min": 180, "verified": False},
    2018: {"donation_min": 180, "verified": False},
    2019: {"donation_min": 190, "verified": True},
    2020: {"donation_min": 190, "verified": True},
    2021: {"donation_min": 190, "verified": True},
    2022: {"donation_min": 190, "verified": True},
    2023: {"donation_min": 200, "verified": True},
    2024: {"donation_min": 207, "verified": True},
    2025: {"donation_min": 207, "verified": True},
}

DONATION_CREDIT_RATE = 0.35          # section 46 credit rate for individuals
DONATION_MAX_INCOME_SHARE = 0.30     # donations recognized up to 30% of taxable income


# A refund can be requested up to 6 years after the end of the tax year.
REFUND_WINDOW_YEARS = 6


def within_refund_window(year: int, today=None) -> bool:
    import datetime
    today = today or datetime.date.today()
    return today.year - REFUND_WINDOW_YEARS <= year <= today.year - 1


def last_day_to_file(year: int) -> str:
    return f"{year + REFUND_WINDOW_YEARS}-12-31"


def get_year(year: int) -> dict:
    if year not in TAX_YEARS:
        raise KeyError(f"No tax parameters for {year}. Supported: {sorted(TAX_YEARS)}")
    return TAX_YEARS[year]


def supported_years():
    return sorted(TAX_YEARS)
