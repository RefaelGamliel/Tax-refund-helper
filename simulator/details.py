# simulator/details.py
# Credit-point details for the official simulator: which of our keys go to which
# of its fields. Only what is listed here is ever sent; there are no names, ID
# numbers, addresses, contact or bank details.
#
# "bzr" on the site is the registered spouse (the filer), "bz" the other one.
from form135_builder.credit_fields import sum_ages

from .wizards import FREEZE_NOTE, build_wizards, run_wizards, security_fits

CHECKS = {   # our checkbox -> (selector, description)
    "blind_filer": ("#chk109", "עיוור/נכה"),
    "blind_spouse": ("#chk309", "עיוור/נכה (בן/בת הזוג)"),
    "code_026": ("#chk026", "026"),
    "household_no": ("#chk026_1", "026: משק בית משותף"),      # order matters: enabled by 026
    "household_yes": ("#chk026_2", "026: משק בית משותף"),
    "code_029": ("#chk029", "029"), "code_129": ("#chk129", "129"),
    "code_028": ("#chk028", "028"), "code_153": ("#chk153", "153"),
}   # 020 and 021 are set by the site itself

FIELDS = {
    "code_023": "#txt023", "code_131": "#txt131",
    "discharge_month": "#txt224mm", "discharge_year": "#txt224yyyy", "service_months": "#txt024",
    "spouse_discharge_month": "#txt324mm", "spouse_discharge_year": "#txt324yyyy", "spouse_service_months": "#txt124",
}

CHILD_CODES = ("260", "262", "190", "291", "022")
# The site's age columns, oldest first, as its hidden value stores them (two
# digits each). The split depends on the tax year; the page tells which it uses.
CHILD_COLUMNS = {"_18": ["18"], "_6_17": ["6_12", "13_17"], "_13_17": ["13_17"], "_6_12": ["6_12"],
                 "_1_5": ["1_2", "3", "4_5"], "_4_5": ["4_5"], "_3": ["3"], "_1_2": ["1_2"], "Nolad": ["born"]}

# Postponed newborn credit point: one field, tens digit = claimed from last year,
# units digit = postponed to next year (checked against the site's results).
POSTPONED = {"361": "#female", "362": "#femaleBz"}


def build_details(checks, credits, married=False, amounts=None) -> dict:
    """The part of the user's details that is sent to the site: everything that affects the calculation."""
    children = {k: v for k, v in credits.items()
                if k.startswith("children_") and k.split("_")[1] in CHILD_CODES}
    postponed = {}
    for code in POSTPONED:
        value = int(credits.get(f"code_{code}_previous", 0)) * 10 + int(credits.get(f"code_{code}", 0))
        if value:
            postponed[code] = str(value)
    return {"checks": [k for k in CHECKS if k in checks],
            "fields": {k: credits[k] for k in FIELDS if k in credits},
            "children": children, "postponed": postponed, "wizards": build_wizards(credits, married, amounts)}


def manual_reminders(credits) -> list:
    """What the user still has to complete on the site, because we don't ask about it."""
    out = []
    for prefix, who in (("", ""), ("spouse_", " (בן/בת הזוג)")):
        if credits.get(prefix + "study_year") and not credits.get(prefix + "study_degree"):
            out.append(f"סיום לימודים{who}: לא נבחר סוג התואר. אפשר לבחור אותו כאן ולפתוח שוב, או למלא באשף")
        for key, he in (("aliyah_date", "עולה חדש"), ("return_date", "תושב חוזר")):
            if credits.get(prefix + key):
                out.append(f"{he}{who}: {FREEZE_NOTE}")
    if credits.get("security_income") and not security_fits(credits):
        out.append("הכנסת כוחות הביטחון: " + ("באתר יש מקום לשני יישובים בלבד, ושניהם תפוסים" if credits.get("locality_2")
                                              else "חסר מספר החודשים"))
    return out


def _fill_children(page, children) -> list:
    missing = []
    for code in CHILD_CODES:
        if not any(k.startswith(f"children_{code}_") for k in children):
            continue
        columns = [c for c in CHILD_COLUMNS if page.locator(f"#txt{code}{c}").count()]
        counts = {c: sum_ages(children, code, CHILD_COLUMNS[c]) for c in columns}
        used = sorted(a for c in columns for a in CHILD_COLUMNS[c])
        if used != sorted(a for a in ("born", "1_2", "3", "4_5", "6_12", "13_17", "18")) \
                or not page.locator(f"#txt{code}").count():
            missing.append(f"ילדים ({code})")     # the site changed its columns: don't guess
            continue
        page.evaluate("""([code, counts, packed]) => {
            document.getElementById('txt' + code).value = packed;
            for (const [column, n] of Object.entries(counts))
                document.getElementById('txt' + code + column).value = n || '';
        }""", [code, counts, "".join(f"{counts[c]:02d}" for c in columns)])
    return missing


def _fill_postponed(page, postponed) -> list:
    missing = []
    for code, value in postponed.items():
        if page.locator(f"#txt{code}").count() and page.locator(POSTPONED[code]).is_checked():
            page.evaluate("([code, value]) => { document.getElementById('txt' + code).value = value; }", [code, value])
        else:
            missing.append(f"דחיית נקודת זיכוי ({code}): רק בעמודה של האישה")
    return missing


def fill_details(page, details, notes=None) -> list:
    """Fill the details on an open simulator page; returns descriptions of what could not be filled.
    The site's conclusions from its wizards are added to notes."""
    if not details:
        return []
    missing = []
    for key in details["checks"]:
        selector, he = CHECKS[key]
        box = page.locator(selector)
        if box.count() and box.is_enabled():
            box.check(timeout=3000)
        else:
            missing.append(he)
    for key, value in details["fields"].items():
        field = page.locator(FIELDS[key])
        if field.count() and field.is_editable():
            field.fill(value, timeout=3000)
            field.dispatch_event("blur")
        else:
            missing.append(FIELDS[key][4:])
    missing += _fill_children(page, details["children"])
    missing += _fill_postponed(page, details.get("postponed", {}))
    done, problems = run_wizards(page, details.get("wizards", []))
    if notes is not None:
        notes += done
    return missing + problems
