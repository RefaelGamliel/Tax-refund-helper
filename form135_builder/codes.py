# form135_builder/codes.py
# Fields read from Form 106 and the Form 135 codes they go to.
# Form 106 prints the matching Form 135 code next to each relevant amount, so
# the generic parser searches for these codes.
#
# Code pairs are "registered spouse / other spouse" (the second is used when
# the filer is the non-registered spouse). Only the first column is used for now.
# !!! Verify against the official Form 135 instructions of each tax year. !!!

FIELDS_106 = {
    "taxable_income":    {"codes": ("158", "172"), "he": "הכנסה ממשכורת"},
    "tax_withheld":      {"codes": ("042",),       "he": "מס הכנסה שנוכה במקור"},
    "pension_employee":  {"codes": ("045", "086"), "he": "ניכוי לקופת גמל לקצבה (עובד)"},
    "life_insurance":    {"codes": ("036", "081"), "he": "ביטוח חיים"},
    "donations_106":     {"codes": ("037", "237"), "he": "תרומות (דרך המעסיק)"},
    "insured_income":    {"codes": ("244", "245"), "he": "הכנסה מבוטחת"},
    "employer_pension":  {"codes": ("248", "249"), "he": "הפקדות מעסיק לקופת גמל"},
}

# code string -> internal key
CODE_TO_KEY = {c: key for key, spec in FIELDS_106.items() for c in spec["codes"]}

# Form 135 code that receives the donations total from receipts (section 46)
DONATIONS_135_CODE = "037"
