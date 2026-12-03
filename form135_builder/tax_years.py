# form135_builder/tax_years.py
# Per-year tax parameters.
#
# !!! IMPORTANT !!!
# These values were entered from memory and are NOT yet verified against
# official Israel Tax Authority publications. Every year is marked
# verified=False until someone checks it against the official source
# (and then flips it to True). The UI shows a warning for unverified years.
#
# Rates below apply from 2017 on (earlier years had different rates and are not included).
# Monthly bracket upper limits (NIS); rates 10/14/20/31/35/47%, plus a 3%
# surtax on annual income above `surtax_threshold`.

RATES = [0.10, 0.14, 0.20, 0.31, 0.35, 0.47]

TAX_YEARS = {
    2017: {"monthly_brackets": [6220, 8920, 14320, 19900, 41410, 53333],
           "credit_point_monthly": 215, "surtax_threshold": 640000,
           "donation_min": 180, "verified": False},
    2018: {"monthly_brackets": [6310, 9050, 14530, 20200, 42030, 53333],
           "credit_point_monthly": 216, "surtax_threshold": 640000,
           "donation_min": 180, "verified": False},
    2019: {"monthly_brackets": [6310, 9050, 14530, 20200, 42030, 54130],
           "credit_point_monthly": 218, "surtax_threshold": 649560,
           "donation_min": 190, "verified": False},
    2020: {"monthly_brackets": [6330, 9080, 14580, 20260, 42160, 54300],
           "credit_point_monthly": 219, "surtax_threshold": 651600,
           "donation_min": 200, "verified": False},
    2021: {"monthly_brackets": [6290, 9030, 14490, 20140, 41910, 53970],
           "credit_point_monthly": 218, "surtax_threshold": 647640,
           "donation_min": 200, "verified": False},
    2022: {"monthly_brackets": [6450, 9240, 14840, 20620, 42910, 55270],
           "credit_point_monthly": 223, "surtax_threshold": 663240,
           "donation_min": 200, "verified": False},
    2023: {"monthly_brackets": [6790, 9730, 15620, 21710, 45180, 58190],
           "credit_point_monthly": 235, "surtax_threshold": 698280,
           "donation_min": 207, "verified": False},
    2024: {"monthly_brackets": [7010, 10060, 16150, 22440, 46690, 60130],
           "credit_point_monthly": 242, "surtax_threshold": 721560,
           "donation_min": 207, "verified": False},
    2025: {"monthly_brackets": [7010, 10060, 16150, 22440, 46690, 60130],
           "credit_point_monthly": 242, "surtax_threshold": 721560,
           "donation_min": 207, "verified": False},
}

DONATION_CREDIT_RATE = 0.35          # section 46 credit rate for individuals
DONATION_MAX_INCOME_SHARE = 0.30     # donations recognized up to 30% of taxable income
RESIDENT_BASE_CREDIT_POINTS = 2.25


# A refund can be requested up to 6 years after the end of the tax year.
REFUND_WINDOW_YEARS = 6


def within_refund_window(year: int, today=None) -> bool:
    import datetime
    today = today or datetime.date.today()
    return today.year - REFUND_WINDOW_YEARS <= year <= today.year - 1


def get_year(year: int) -> dict:
    if year not in TAX_YEARS:
        raise KeyError(f"No tax parameters for {year}. Supported: {sorted(TAX_YEARS)}")
    return TAX_YEARS[year]


def supported_years():
    return sorted(TAX_YEARS)
