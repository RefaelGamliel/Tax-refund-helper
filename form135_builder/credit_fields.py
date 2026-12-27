# form135_builder/credit_fields.py
# Form 135 credit-point details that take a number or a date (part 8 of the
# form, and the arrival dates in part 1). Box marks are in checkboxes.py.
# Positions are in templates/layout_<year>.json under "credit_fields".
#
# They are printed on the form and sent to the official simulator
# (simulator/details.py).
import datetime
import os

# The finest split any tax year needs. The form and each year of the simulator
# use wider columns, summed from these.
CHILD_AGES = [{"key": "born", "he": "נולדו בשנת המס"}, {"key": "1_2", "he": "1-2"}, {"key": "3", "he": "3"},
              {"key": "4_5", "he": "4-5"}, {"key": "6_12", "he": "6-12"}, {"key": "13_17", "he": "13-17"},
              {"key": "18", "he": "18"}]
# Every column of any year's form; the layout says which ones a form has ("children_columns")
FORM_COLUMNS = {**{age["key"]: [age["key"]] for age in CHILD_AGES}, "1_5": ["1_2", "3", "4_5"], "6_17": ["6_12", "13_17"]}

# who: None = everyone, "married" / "single" = only then
CHILD_ROWS = [
    {"code": "260", "who": None, "he": "ילדים בחזקתי",
     "hint": "למי שאינו נשוי: ילדים בחזקתי שבגינם אני מקבל/ת קצבת ילדים"},
    {"code": "262", "who": "married", "he": "ילדים בחזקת בן/בת הזוג"},
    {"code": "190", "who": None, "he": "ילדים שאינם בחזקתי",
     "hint": "למי שאינו נשוי: גם ילדים בחזקתי שבגינם אינני מקבל/ת קצבת ילדים"},
    {"code": "291", "who": "married", "he": "ילדים שאינם בחזקת בן/בת הזוג"},
    {"code": "022", "who": "single", "he": "הורה יחיד",
     "hint": "ילדים שאין להם הורה שני רשום במרשם האוכלוסין, או שההורה נפטר. רושמים אותם גם בשדה 260"},
]

RESIDENCY_CHECKS = ["new_immigrant", "veteran_returning", "returning_foreign_relief"]

# One row per detail; "keys" and "codes" are (filer, spouse)
ROWS = [
    {"he": "תאריך הגעה לישראל (חלק א' בטופס)", "type": "date", "keys": ["arrival_date", "spouse_arrival_date"],
     "requires_any": RESIDENCY_CHECKS},
    {"he": "עולה חדש: תאריך העלייה", "type": "date", "keys": ["aliyah_date", "spouse_aliyah_date"],
     "hint": "למי שיש תעודת עולה"},
    {"he": "תושב חוזר \"מוטב\": תאריך החזרה", "type": "date", "keys": ["return_date", "spouse_return_date"],
     "codes": ["295", "296"], "hint": "למי שיש תעודת תושב חוזר"},
    {"he": "ילדים עם מוגבלות (נטולי יכולת): מספר הילדים", "type": "number", "min": 1, "max": 20, "keys": ["code_023", "code_131"],
     "codes": ["023", "131"], "hint": "נדרשת תעודה רפואית (טופס 127)"},
    {"he": "שחרור משירות סדיר: חודש", "type": "number", "min": 1, "max": 12,
     "keys": ["discharge_month", "spouse_discharge_month"], "codes": ["224", "324"],
     "hint": "כולל שירות לאומי. יש לצרף תעודת שחרור או אישור"},
    {"he": "שחרור משירות סדיר: שנה", "type": "year", "keys": ["discharge_year", "spouse_discharge_year"],
     "codes": ["224", "324"]},
    {"he": "מספר חודשי שירות מלאים", "type": "number", "min": 1, "max": 99,
     "keys": ["service_months", "spouse_service_months"], "codes": ["024", "124"]},
    {"he": "תואר או לימודי מקצוע: שנת סיום הלימודים", "type": "year", "keys": ["study_year", "spouse_study_year"],
     "codes": ["181", "182"], "hint": "יש לצרף טופס 119"},
    {"he": "תואר או לימודי מקצוע: קוד מטופס 119", "type": "number", "min": 1, "max": 99,
     "keys": ["study_code", "spouse_study_code"], "codes": ["181", "182"]},
    {"he": "תואר או לימודי מקצוע: סוג", "type": "choice", "keys": ["study_degree", "spouse_study_degree"],
     "simulator_only": True, "hint": "לסימולטור בלבד",
     "options": [{"value": "1", "he": "תואר ראשון"}, {"value": "2", "he": "תואר שני"},
                 {"value": "3", "he": "תואר שלישי ברפואה"}, {"value": "4", "he": "תואר שלישי ישיר"},
                 {"value": "5", "he": "תעודת הוראה"}, {"value": "6", "he": "תעודת מקצוע"}]},
    {"he": "שנת סיום ההתמחות", "type": "year", "keys": ["residency_year", "spouse_residency_year"],
     "codes": ["181", "182"], "hint": "רק אם הייתה התמחות"},
    {"he": "דחיית נקודת זיכוי לשנה הבאה: מספר הילדים שנולדו בשנת המס", "type": "number", "min": 1, "max": 9,
     "keys": ["code_361", "code_362"], "codes": ["361", "362"],
     "hint": "ממלאת האם בלבד, בעמודה שלה. יש לצרף טופס 116ד"},
    {"he": "דחיית נקודת זיכוי שביקשתי בשנה הקודמת: מספר הילדים שנולדו אז", "type": "number", "min": 1, "max": 9,
     "keys": ["code_361_previous", "code_362_previous"], "codes": ["361", "362"]},
]

# The tax-benefit locality is one answer for the filer and the spouse together
LOCALITY_ROWS = [
    {"he": "יישוב מזכה שגרתי בו (אני ובן/בת זוגי)", "type": "text", "max": 40, "keys": ["locality"],
     "hint": "יש לצרף טופס 1312א מהרשות המקומית. אין זיכוי חייל משוחרר נוסף על זיכוי יישוב באותה תקופה"},
    {"he": "גרתי ביישוב מתאריך", "type": "date", "keys": ["locality_from"]},
    {"he": "גרתי ביישוב עד תאריך", "type": "date", "keys": ["locality_to"],
     "hint": "אם אתם עדיין גרים שם, השאירו ריק"},
    {"he": "יישוב מזכה אחר שעברתי אליו במהלך השנה", "type": "text", "max": 40, "keys": ["locality_2"]},
    {"he": "ביישוב האחר מתאריך", "type": "date", "keys": ["locality_from_2"]},
    {"he": "ביישוב האחר עד תאריך", "type": "date", "keys": ["locality_to_2"]},
    {"he": "תוספת פעילות רמה א של כוחות הביטחון: ההכנסה בש\"ח", "type": "number", "min": 1, "max": 9_999_999,
     "keys": ["security_income"]},
    {"he": "מספר החודשים בתוספת פעילות רמה א", "type": "number", "min": 1, "max": 12, "keys": ["security_months"],
     "simulator_only": True, "hint": "לסימולטור בלבד"},
]
# Residence may start before the tax year and end after it, but must touch it
PERIODS = [("locality_from", "locality_to"), ("locality_from_2", "locality_to_2")]

# Details that are meaningless without each other
TOGETHER = [("locality", "locality_from"), ("locality_2", "locality_from_2"),
            ("discharge_month", "discharge_year", "service_months"), ("study_year", "study_code")]

FIRST_YEAR = 1950


def _specs():
    specs = {}
    for row in CHILD_ROWS:
        for age in CHILD_AGES:
            specs[f"children_{row['code']}_{age['key']}"] = {"type": "number", "min": 1, "max": 20, "who": row["who"]}
    for row in ROWS + LOCALITY_ROWS:
        for key, who in zip(row["keys"], (None, "married")):
            specs[key] = {**row, "who": who}
    return specs


SPECS = _specs()


def _check(key, value, spec):
    try:
        if spec["type"] == "text":
            ok = len(value) <= spec["max"] and value.isprintable()
        elif spec["type"] == "choice":
            ok = value in {o["value"] for o in spec["options"]}
        elif spec["type"] == "date":
            ok = FIRST_YEAR <= datetime.date.fromisoformat(value).year <= datetime.date.today().year
        elif spec["type"] == "year":
            ok = FIRST_YEAR <= int(value) <= datetime.date.today().year
        else:
            ok = spec["min"] <= int(value) <= spec["max"]
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(f"invalid value for {key}")


def applicable_credits(values, married, checks=(), tax_year=None) -> dict:
    """Filled details that apply to this filer. Raises ValueError on invalid ones."""
    out = {}
    for key, value in (values or {}).items():
        if key not in SPECS:
            raise ValueError(f"unknown credit field: {key}")
        spec, value = SPECS[key], str(value).strip()
        if not value or (spec["type"] == "number" and value == "0"):
            continue
        if spec["who"] and (spec["who"] == "married") != married:
            continue
        if "requires_any" in spec and not set(spec["requires_any"]) & set(checks):
            continue
        _check(key, value, spec)
        out[key] = value
    for group in TOGETHER:
        for prefix in ("", "spouse_"):
            present = [prefix + k in out for k in group]
            if any(present) and not all(present):
                raise ValueError(f"incomplete details: {', '.join(prefix + k for k in group)}")
    for start, end in PERIODS:
        if end in out and start not in out:
            raise ValueError(f"incomplete details: {start}")
        if start not in out:
            continue
        last = out.get(end, "9999")          # empty: still living there
        if out[start] > last:
            raise ValueError(f"{start} is after {end}")
        if tax_year and not int(out[start][:4]) <= tax_year <= int(last[:4]):
            raise ValueError(f"{start} to {end} is outside {tax_year}")
    return out


def sum_ages(credits, code, ages) -> int:
    return sum(int(credits.get(f"children_{code}_{age}", 0)) for age in ages)


def form_values(credits, columns) -> dict:
    """The details as Form 135 prints them: children summed into the columns of that year's form."""
    out = {k: v for k, v in credits.items() if not k.startswith("children_") and not SPECS[k].get("simulator_only")}
    for row in CHILD_ROWS:
        for column in columns:
            total = sum_ages(credits, row["code"], FORM_COLUMNS[column])
            if total:
                out[f"children_{row['code']}_{column}"] = str(total)
    return out


def localities() -> list:
    """Names on the simulator's list for 2019 on. Whether one gives a credit in a given year is decided there."""
    with open(os.path.join(os.path.dirname(__file__), "localities.txt"), encoding="utf-8") as f:
        return f.read().split("\n")[:-1]


def meta():
    return {"ages": CHILD_AGES, "children": CHILD_ROWS, "rows": ROWS, "locality": LOCALITY_ROWS, "periods": PERIODS,
            "together": TOGETHER,
            "first_year": FIRST_YEAR, "last_year": datetime.date.today().year}
