# form135_builder/codes.py
# Fields read from Form 106 and the Form 135 codes they go to.
# Form 106 prints the matching Form 135 code next to each relevant amount, so
# the generic parser searches for these codes.
#
# Code pairs are "registered spouse / other spouse": the filer's employers use the
# first, the spouse's the second.
# !!! Verify against the official Form 135 instructions of each tax year. !!!

FIELDS_106 = {
    "taxable_income":    {"codes": ("158", "172"), "he": "הכנסה ממשכורת"},
    "tax_withheld":      {"codes": ("042",),       "he": "מס הכנסה שנוכה במקור"},
    "pension_employee":  {"codes": ("045", "086"), "he": "ניכוי לקופת גמל לקצבה (עובד)"},
    "life_insurance":    {"codes": ("036", "081"), "he": "ביטוח חיים"},
    "donations_106":     {"codes": ("037", "237"), "he": "תרומות (דרך המעסיק)"},
    "insured_income":    {"codes": ("244", "245"), "he": "הכנסה מבוטחת"},
    "employer_pension":  {"codes": ("248", "249"), "he": "הפקדות מעסיק לקופת גמל"},
    # Two rows of Form 106 may carry this code: the recovery day that was deducted, and a temporary cut of the wages
    "pay_cut":           {"codes": ("011", "012"), "he": "הפחתת דמי הבראה או שכר (הוראת שעה)", "from": 2024, "sum": True},
}

# code string -> internal key
CODE_TO_KEY = {c: key for key, spec in FIELDS_106.items() for c in spec["codes"]}

# Form 135 codes (filer, spouse) that receive the donations total from receipts (section 46)
DONATIONS_135_CODES = ("037", "237")
