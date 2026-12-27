# form135_builder/checkboxes.py
# The boxes a filer can mark with X on Form 135 (marital status is separate).
# Positions are in templates/layout_<year>.json under "checkboxes".
#
# "from"/"until" limit an item to the tax years whose form has it.
# "simulator_only" items have no box on the form.
# Nothing is marked automatically: these are the filer's own declarations.

from .amount_fields import offered

GROUPS = [
    {"title": "הדו\"ח הוא על", "items": [
        {"key": "income_both", "he": "הכנסותי והכנסות בן/בת זוגי", "married": True, "exclusive": "scope"},
        {"key": "income_own", "he": "הכנסותי בלבד", "exclusive": "scope"},
        {"key": "refund_request", "he": "אני מגיש/ה דוח לשנת מס זו למרות שאינני חייב/ת - בקשה להחזר מס"},
        {"key": "spouse_separate", "he": "בן/בת זוגי מגיש/ה דוח נפרד. מצ\"ב הדוח/הצהרה של בן/בת זוגי",
         "married": True, "exclusive": "spouse_report"},
        {"key": "spouse_no_income", "he": "אין הכנסה לבן/בת זוגי", "married": True, "exclusive": "spouse_report"},
        {"key": "blind_disabled", "he": "אני או בן/בת זוגי עיוור/נכה לפי סעיף 9(5) לפקודה",
         "later": {"from": 2022, "he": "אני או בן/בת זוגי עיוור/נכה לפי סעיף 9(5) לפקודה ומקבל גמלה ממשרד הביטחון/פעולות איבה"}},
        {"key": "blind_filer", "he": "הסעיף הקודם נוגע אליי", "requires": "blind_disabled", "simulator_only": True,
         "hint": "לסימולטור בלבד. בטופס יש משבצת אחת לשניכם"},
        {"key": "blind_spouse", "he": "הסעיף הקודם נוגע לבן/בת הזוג", "requires": "blind_disabled",
         "simulator_only": True, "married": True},
        {"key": "living_together", "he": "נשוי/אה וחי/ה ביחד עם בן/ת הזוג", "married": True, "from": 2022},
    ]},
    {"title": "עולה חדש או תושב חוזר (אני או בן/בת זוגי)", "items": [
        {"key": "new_immigrant", "he": "עולה חדש"},
        {"key": "veteran_returning", "he": "תושב חוזר ותיק"},
        {"key": "returning_foreign_relief", "he": "תושב חוזר וחלות על הכנסותי מחו\"ל הקלות מס"},
    ]},
    {"title": "הכנסות מיוחדות בשנת המס", "items": [
        {"key": "internet_income", "he": "הכנסות מפעילות באינטרנט (מסחר, שיווק, פרסום וכד')"},
        {"key": "renewable_energy", "he": "הכנסות בהתאם לחוק אנרגיות מתחדשות"},
        {"key": "virtual_currency", "he": "הכנסות מימוש מטבע וירטואלי, לרבות המרה למטבעות אחרים", "exclusive": "virtual"},
        {"key": "virtual_currency_no", "he": "לא היו לי הכנסות ממימוש מטבע וירטואלי", "exclusive": "virtual",
         "from": 2025},
    ]},
    {"title": "דמי לידה ותרומות", "items": [
        {"key": "maternity_yes", "he": "פריסת דמי לידה לשנה הבאה: כן, אני מבקשת", "exclusive": "maternity", "from": 2022,
         "hint": "רק למי שקיבלה דמי לידה מביטוח לאומי"},
        {"key": "maternity_no", "he": "פריסת דמי לידה לשנה הבאה: לא", "exclusive": "maternity", "from": 2022},
        {"key": "donations_view", "married": True, "from": 2024,
         "he": "קיבלתי אישור מבן/בת זוגי לצפות בפירוט התרומות. מצ\"ב הצהרת בן זוגי"},
    ]},
    {"title": "נקודות זיכוי", "items": [
        {"key": "code_020", "he": "תושב/ת ישראל", "code": "020"},
        {"key": "code_021", "code": "021", "married": True,
         "he": "נקודות זיכוי עבור בן/בת הזוג בחישוב נפרד, אם אחד מהם הגיע לגיל פרישה, או עיוור או נכה לפי סעיף 9(5)"},
        {"key": "code_026", "code": "026", "he": "הורה במשפחה חד-הורית שהילדים בחזקתו ומקבל בגינם קצבת ילדים"},
        {"key": "household_yes", "he": "ההורה מנהל משק בית משותף עם יחיד אחר: כן", "requires": "code_026",
         "exclusive": "household"},
        {"key": "household_no", "he": "ההורה מנהל משק בית משותף עם יחיד אחר: לא", "requires": "code_026",
         "exclusive": "household"},
        {"key": "code_029", "code": "029",
         "he": "השתתפות בכלכלת ילדי שטרם מלאו להם 19 שנים בשנת המס, שאינם סמוכים על שולחני"},
        {"key": "code_129", "code": "129", "he": "השתתפות בכלכלת ילדים כנ\"ל: בן/בת הזוג", "married": True},
        {"key": "code_028", "code": "028", "he": "תשלום דמי מזונות (רק למי שנישא בשנית)", "married": True},
        {"key": "code_153", "code": "153", "he": "תשלום דמי מזונות (רק למי שנישא בשנית): בן/בת הזוג",
         "married": True},
    ]},
    {"title": "פרטים שהשתנו מאז הדוח הקודם", "items": [
        {"key": "changed_mail_address", "he": "כתובת למשלוח דואר"},
        {"key": "changed_home_address", "he": "כתובת המגורים"},
        {"key": "changed_email", "he": "כתובת דואר אלקטרוני"},
    ]},
    {"title": "קבלת הודעות מרשות המסים", "items": [
        {"key": "notify_email", "he": "מייל לכתובת הדואר האלקטרוני"},
        {"key": "notify_sms", "he": "מסרון (SMS) לטלפון הנייד"},
    ]},
    {"title": "הצהרה", "items": [
        {"key": "paid_help", "he": "במילוי הדוח נעזרתי, תמורת תשלום, במסייע/ת",
         "hint": "את פרטי המסייע/ת יש להשלים בטופס ביד"},
    ]},
]

ITEMS = {item["key"]: item for group in GROUPS for item in group["items"]}


def applicable_checks(keys, married, year) -> list:
    """Marks that apply to this filer and tax year. Raises ValueError on unknown or contradictory ones."""
    unknown = [k for k in keys if k not in ITEMS]
    if unknown:
        raise ValueError(f"unknown checkbox: {', '.join(unknown)}")
    chosen = [k for k in ITEMS if k in keys and (married or not ITEMS[k].get("married")) and offered(ITEMS[k], year)]
    chosen = [k for k in chosen if ITEMS[k].get("requires", k) in chosen]
    seen = {}
    for k in chosen:
        group = ITEMS[k].get("exclusive")
        if group and seen.setdefault(group, k) != k:
            raise ValueError(f"contradictory checkboxes: {seen[group]}, {k}")
    return chosen
