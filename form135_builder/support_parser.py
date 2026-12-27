# form135_builder/support_parser.py
# Documents that are attached to Form 135 besides Form 106 and receipts: a bank
# account confirmation, Form 1312א, a discharge certificate, Form 119 and others.
# For some of them the details the form asks for are read too. Everything read is
# a suggestion: the page shows it, and the user can correct it.
#
# The titles and labels of forms 1312א and 119 come from the official blank forms.
# Banks, the army and universities have layouts of their own, so there only a value
# printed next to a clear label is taken.
import datetime
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .amounts import parse_amount
from .credit_fields import localities
from .form_106_parser import GenericForm106Parser
from .id_appendix_parser import _rows

# personal: the document belongs to one of the spouses, and so do its details
TYPES = {
    "bank_proof": {"he": "אישור על חשבון הבנק", "personal": False},
    "form_1312a": {"he": "אישור תושבות ביישוב מזכה (1312א)", "personal": False},
    "discharge": {"he": "תעודת שחרור או סיום שירות", "personal": True},
    "studies": {"he": "סיום לימודים (טופס 119 או אישור זכאות)", "personal": True},
    "activity": {"he": "אישור על תוספת פעילות רמה א", "personal": False},
    "immigrant": {"he": "תעודת עולה", "personal": True},
    "returning": {"he": "תעודת תושב חוזר", "personal": True},
    "child_disability": {"he": "אישור רפואי או בקשה בגין קרוב נטול יכולת (127, 116א)", "personal": True},
    "newborn_delay": {"he": "דחיית נקודת זיכוי לילד שנולד (116ד)", "personal": True},
    "exemption": {"he": "תעודת עיוור או אישור פקיד השומה על נכות", "personal": True},
    "divorce": {"he": "פסק דין גירושין או אסמכתאות על מזונות", "personal": True},
    "btl": {"he": "אישור מהביטוח הלאומי", "personal": True},
    "withholding": {"he": "טופס 867, 857 או 837", "personal": True},
    "severance": {"he": "טופס 161", "personal": True},
    "insurance": {"he": "אישור על קופת גמל או ביטוח חיים", "personal": True},
    "other_support": {"he": "מסמך אחר לצירוף", "personal": True},
}

# all the patterns of a set must appear; the first type that matches wins
SIGNS = [
    ("form_1312a", [r"1312\s*/?\s*א|אישור\s+תושב(?:ות)?(?![א-ת])", r"י?ישוב|רשות"]),
    ("studies", [r"תואר\s+אקדמי\s*/\s*תעודת\s+מקצוע"]),
    ("newborn_delay", [r"116\s*ד(?![א-ת])"]),
    ("child_disability", [r"116\s*א(?![א-ת])|טופס\s*127(?!\d)|נטול[ית]?\s+יכולת"]),
    ("severance", [r"טופס\s*161(?!\d)"]),
    ("withholding", [r"(?<!\d)(?:867|857|837)(?!\d)", r"ניכוי|נוכה|ריבית|תשלומים"]),
    ("returning", [r"תעודת\s+תושב\s+חוזר|תושב\s+חוזר", r"תאריך|משרד\s+העליי?ה"]),
    ("immigrant", [r"תעודת\s+עולה|עולה\s+חדש", r"תאריך|משרד\s+העליי?ה"]),
    ("activity", [r"(?:תוספת|רמת)\s+(?:ה)?פעילות"]),
    ("discharge", [r"תעודת\s+שחרור|(?:אישור|תאריך)\s+(?:ה)?שחרור|(?:סיום|תום)\s+(?:ה)?שירות|שוחרר", r"צה[\"״]?ל|צבא|שירות\s+(?:סדיר|לאומי|אזרחי)|משמר\s+הגבול"]),
    ("exemption", [r"תעודת\s+עיוור|לקוי[ית]?\s+ראי+ה|9\s*\(\s*5\s*\)"]),
    ("divorce", [r"גירושין|דמי\s+מזונות", r"בית\s+(?:ה)?(?:דין|משפט)|פסק\s+דין|הסכם|תעודת"]),
    ("studies", [r"זכא(?:ות|י|ית)\s+לתואר|תעודת\s+מקצוע|(?:סיו?ם|סיימה?|השלימה?)\s+(?:את\s+)?(?:כל\s+)?(?:ה)?(?:חובות\w*\s+)?(?:ה)?(?:לימוד|תואר)",
                 r"אוניברסיט|מכללה|מכללת|סמינר|מכון|מוסד|תואר"]),
    ("bank_proof", [r"ניהול\s+(?:ה)?חשבון|פרטי\s+(?:ה)?חשבון|אישור\s+(?:על\s+)?(?:קיום\s+|בעלות\s+)?(?:ב)?(?:ה)?חשבון|שלמו\s+לפקודת|IBAN", r"בנק|IBAN|דיסקונט", r"סניף|IBAN"]),
    ("btl", [r"(?:ה)?מוסד\s+לביטוח\s+לאומי|ביטוח\s+לאומי", r"אישור", r"דמי\s|תגמול|קצבת|גמל|אבטלה"]),
    ("insurance", [r"קופת\s+(?:ה)?גמל|קרן\s+(?:ה)?פנסיה|ביטוח\s+(?:ה)?חיים|ביטוח\s+מנהלים", r"אישור\s+(?:שנתי|למס|על|מס)|לצורכי?\s+מס|לצרכי\s+מס"]),
]

# two digits of the bank, as they are used in transfers
BANKS = {"לאומי": "10", "דיסקונט": "11", "הפועלים": "12", "פועלים": "12", "אוצר החייל": "14", "מרכנתיל": "17",
         "מזרחי": "20", "הבינלאומי": "31", "בינלאומי": "31", "יהב": "4", "מסד": "46", "פאגי": "52", "ירושלים": "54",
         "וואן זירו": "18", "one zero": "18"}
# names that mean only a bank. Mercantile is first: its full name includes its owner's, Discount
BANK_HEADINGS = [("מרכנתיל", "17"), ("דיסקונט", "11"), ("הפועלים", "12"), ("טפחות", "20"), ("הבינלאומי", "31"), ("יהב", "4")]
BANK_CODES = {*BANKS.values(), "9", "13", "26", "3"}
MAX_REGULAR_SERVICE = 36       # months
FORM_WORDS = {"רחוב"}          # a village, and also a word printed on every form


@dataclass
class SupportDocument:
    source_file: str
    type: str
    details: dict = field(default_factory=dict)   # credit_fields keys without "spouse_", or bank_* / btl_* keys
    employee_id: str = ""                         # whose document it is, when an ID is printed
    id_hints: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def detect(text) -> str:
    return next((key for key, signs in SIGNS if all(re.search(s, text, re.I) for s in signs)), "")


def _dates(text) -> list:
    out = []
    # a line is read from right to left, so a date typed in three separate boxes comes out year first
    backwards = [m[::-1] for m in re.findall(r"(?<![\d./-])(\d{4})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(\d{1,2})(?!\d)", text)]
    for d, m, y in backwards + re.findall(r"(?<!\d)(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?(\d{4}|\d{2})(?!\d)", text):
        year = int(y) if len(y) == 4 else 2000 + int(y) if 2000 + int(y) <= datetime.date.today().year else 1900 + int(y)
        try:
            date = datetime.date(year, int(m), int(d))
        except ValueError:
            continue
        if date.year >= 1950:
            out.append(date)
    return out


def _row_dates(row) -> list:
    """The dates of a line, also when the digits were typed around printed slashes and came out as separate words."""
    joined, end = "", None
    for w in sorted((w for w in row["words"] if re.fullmatch(r"[\d/.-]+", w["text"])), key=lambda w: w["bbox"][0]):
        joined += (" " if end is not None and w["bbox"][0] - end > 1.5 * row["h"] else "") + w["text"]
        end = w["bbox"][2]
    return _dates(row["text"]) or _dates(joined)


def _near(rows, label, find):
    """find(text) of what is printed after a label on its line, or else on the line below it."""
    for n, row in enumerate(rows):
        m = re.search(label, row["text"])
        if not m:
            continue
        for text in [row["text"][m.end():]] + [r["text"] for r in rows[n + 1:n + 2] if r["y"] - row["y"] < 4 * row["h"]]:
            found = find(text)
            if found:
                return found
    return None


def _past(dates):
    return next((d for d in dates if d <= datetime.date.today()), None)


def _date_near(rows, label):
    return _near(rows, label, lambda text: _past(_dates(text)))


def _letters(text):
    return " ".join(re.findall(r"[א-ת]+", re.sub(r"['\"׳״]", "", text)))


def _single(text):
    """A doubled yod or vav counts as one: שומרייה and שומריה."""
    return re.sub(r"([יו])\1+", r"\1", text)


def _bare(text):
    """Without any yod and vav inside a word, for names that are written with or without them."""
    return re.sub(r"(?<=[א-ת])[יו]+(?=[א-ת])", "", text)


SPELLINGS = (str, _single, _bare)      # from the exact name to the loosest


def _joined(row):
    """The text of a line, where a name typed one letter to a box is one word again (without its own spaces)."""
    out, spelled = [], False
    for w in row["words"]:
        single = re.fullmatch(r"[א-ת]", w["text"]) is not None
        if single and spelled:
            out[-1] += w["text"]
        else:
            out.append(w["text"])
        spelled = single
    return " ".join(out)


@lru_cache(maxsize=1)
def _locality_forms() -> dict:
    """The official name -> how it may be printed: in full, or without the addition in parentheses."""
    return {name: {f for f in (_letters(name), _letters(re.sub(r"\(.*?\)", " ", name))) if f} for name in localities() if name not in FORM_WORDS}


def _named(lines, same=str) -> str:
    """The one official name that is printed in these lines most often; empty when there is none, or no single one."""
    lines = [f" {same(_letters(line))} " for line in lines]
    found = {}
    for name, forms in _locality_forms().items():
        for form in map(same, forms):
            n = sum(f" {form} " in line or f" {form.replace(' ', '')} " in line for line in lines)
            if n and n >= found.get(name, (0, ""))[0]:
                found[name] = (n, max(form, found.get(name, (0, ""))[1], key=len))
    # a short name inside a longer one (מעלה in מעלה אדומים) is the longer one
    whole = [a for a in found if not any(found[a][1] != found[b][1] and f" {found[a][1]} " in f" {found[b][1]} " for b in found)]
    best = max((found[a][0] for a in whole), default=0)
    top = [a for a in whole if found[a][0] == best]
    return top[0] if len(top) == 1 else ""


def _printed_forms(name, lines) -> list:
    text = " ".join(f" {_bare(_letters(line))} " for line in lines)
    forms = _locality_forms()[name]
    return [f for f in forms if f" {_bare(f)} " in text or f" {_bare(f).replace(' ', '')} " in text] or [min(forms, key=len)]


def _locality(rows) -> str:
    """A name from the official list. First where the form states it: "תושב/ת ... מתאריך", and then the address,
    after the house number. There a slightly different spelling is enough. Elsewhere only the exact name counts."""
    texts = [_joined(r) for r in rows]
    stated = [m.group(1) for t in texts if (m := re.search(r"תושב(?:/?ת)?(?![א-ת])(.*?)מתאריך", t))]
    address = [re.split(r"\d", t)[-1] for t in texts if re.search(r"(?<![א-ת])(?:כתובת|מען)(?![א-ת])", t) and "זוג" not in t and re.search(r"\d", t)]
    for lines in (stated, address):
        # an exact short name (גשר) loses to a longer one in another spelling (גשר הזיו) that covers more of the line
        names = [name for same in SPELLINGS if (name := _named(lines, same))]
        if names:
            return max(names, key=lambda name: max(len(_bare(f)) for f in _printed_forms(name, lines)))
    near = [k for n, t in enumerate(texts) if re.search(r"י?ישוב|תושב", t) for k in range(n - 1, n + 2) if 0 <= k < len(rows)]
    return _named([texts[k] for k in dict.fromkeys(near)])


def _read_1312a(rows, text, doc):
    if locality := _locality(rows):
        doc.details["locality"] = locality
    for n, row in enumerate(rows):
        if "מתאריך" not in row["text"]:
            continue
        for k in (n, n + 1, n - 1):
            dates = sorted(_row_dates(rows[k])) if 0 <= k < len(rows) else []
            if dates and dates[0] <= datetime.date.today():
                doc.details["locality_from"] = dates[0].isoformat()
                if len(dates) > 1 and dates[-1] <= datetime.date.today():
                    doc.details["locality_to"] = dates[-1].isoformat()
                break
        break
    if "locality_from" in doc.details and "locality" not in doc.details:
        doc.warnings.append("שם היישוב לא נקרא מהאישור. צריך לבחור אותו ידנית מהרשימה.")
    if doc.details.get("locality_from", "")[5:] == "01-01":
        doc.warnings.append("האישור מתחיל ב-1 בינואר. אם גרתם ביישוב כבר לפני כן, כתבו את התאריך האמיתי, כי הוא משפיע על הזכאות.")


def _read_discharge(rows, text, doc):
    end = _date_near(rows, r"תאריך\s+(?:ה)?שחרור|שוחרר\w*|(?:סיום|תום)\s+(?:ה)?שירות|עד\s+(?:ה)?תאריך")
    start = _date_near(rows, r"תאריך\s+(?:ה)?גיוס|התגייס\w*|גויס\w*|תחילת\s+(?:ה)?שירות|מתאריך")
    if end:
        doc.details.update(discharge_month=str(end.month), discharge_year=str(end.year))
    m = re.search(r"(?<!\d)(\d{1,2})\s*חודשי\s+שירות|חודשי\s+(?:ה)?שירות\s*:?\s*(\d{1,2})(?!\d|[./-])", text)
    months = int(m.group(1) or m.group(2)) if m else 0
    if not months and start and end and start < end:
        after = end + datetime.timedelta(days=1)          # the last day counts too
        months = (after.year - start.year) * 12 + after.month - start.month - (after.day < start.day)
    if months > MAX_REGULAR_SERVICE:
        doc.warnings.append("תקופת השירות ארוכה משירות סדיר. נספרים רק חודשי השירות הסדיר, ולכן צריך לכתוב את מספרם ידנית.")
    elif months:
        doc.details["service_months"] = str(months)


DEGREES = [("4", r"תואר\s+שלישי\s+[\"“”״]?ישיר"), ("3", r"תואר\s+שלישי"),
           ("2", r"תואר\s+(?:אקדמי\s+)?שני|מוסמך|M\.\s?A|M\.\s?Sc|MBA|M\.\s?Ed"),
           ("1", r"תואר\s+(?:אקדמי\s+)?ראשון|תואר\s+בוגר|בוגר\s+(?:אוניברסיטה|במדעי|ב)|B\.\s?A|B\.\s?Sc|B\.\s?Ed|LL\.\s?B"),
           ("5", r"תעודת\s+הוראה"), ("6", r"תעודת\s+מקצוע")]
STUDY_CODES = {"1": "1", "2": "2", "3": "3", "4": "4", "5": "5", "6": "5"}     # as printed on Form 119


def _read_studies(rows, text, doc):
    def degree_in(line):
        return next((k for k, pattern in DEGREES if re.search(pattern, line)), "")
    form = re.search(r"תואר\s+אקדמי\s*/\s*תעודת\s+מקצוע", text)
    if form:            # one line for every kind of degree; only the filled one has a date
        filled = [(degree_in(r["text"]), d) for r in rows if degree_in(r["text"]) and (d := _past(_row_dates(r)))]
    else:
        kinds = {k for r in rows if (k := degree_in(r["text"]))}
        date = _date_near(rows, r"סיו?ם|סיימה?|השלמת|השלימה?|זכא(?:ות|ית|י)|הוענק")
        filled = [(kinds.pop() if len(kinds) == 1 else "", date)] if date else []
    if len(filled) > 1:
        doc.warnings.append("יש בטופס יותר מתואר אחד. צריך לבחור ידנית את התואר ואת שנת הסיום.")
    elif filled:
        degree, date = filled[0]
        doc.details["study_year"] = str(date.year)
        if degree:
            doc.details.update(study_degree=degree, study_code=STUDY_CODES[degree])


def _read_activity(rows, text, doc):
    m = re.search(r"(?<!\d)(\d{1,2})\s*חודשים|(?:מספר\s+)?(?:ה)?חודשים\s*:?\s*(\d{1,2})(?!\d|[./-])", text)
    if m and 1 <= int(m.group(1) or m.group(2)) <= 12:
        doc.details["security_months"] = str(int(m.group(1) or m.group(2)))

    def amount(line):
        found = [parse_amount(t) for t in re.findall(r"(?<![\d./-])\d{1,3}(?:,\d{3})+(?:\.\d\d)?(?![\d/-])|(?<![\d./-])\d{3,6}\.\d\d(?!\d)", line)]
        return next((a for a in found if a), None)
    if income := _near(rows, r"סך\s+(?:ה)?הכנסה|(?:ה)?הכנסה|סה[\"״]כ|סך\s+הכו?ל", amount):
        doc.details["security_income"] = str(int(round(income)))


def _read_date(key, label):
    def read(rows, text, doc):
        if date := _date_near(rows, label):
            doc.details[key] = date.isoformat()
    return read


def _read_bank(rows, text, doc):
    bank = branch = account = ""
    iban = re.search(r"IL\s*\d{2}(?:\s*\d){19}(?!\d)", text)
    if iban:
        digits = re.sub(r"\D", "", iban.group(0))[2:]
        bank, branch, account = str(int(digits[:3])), str(int(digits[3:6])), digits[6:].lstrip("0")
    else:
        whole = re.search(r"(?<![\d/.-])([1-9]\d?)\s*[-/]\s*(\d{1,3})\s*[-/]\s*(\d{4,12})(?![\d/.-])", text)
        if whole and str(int(whole.group(1))) in BANK_CODES:
            bank, branch, account = str(int(whole.group(1))), *whole.groups()[1:]

        def number(pattern):
            return lambda line: (m.group(1) if (m := re.match(r"\D{0,25}?" + pattern, line)) else "")
        bank = bank or _near(rows, r"(?:מספר|מס['׳]?|קוד|סמל)\s*(?:ה)?בנק", number(r"(\d{1,2})(?![\d/-])")) or ""
        if bank and str(int(bank)) not in BANK_CODES:
            bank = ""
        branch = branch or _near(rows, r"סניף", number(r"(?<!\d)(\d{1,3})(?![\d/])")) or ""
        account = account or _near(rows, r"(?:מספר|מס['׳]?)\s*(?:ה)?חשבון|(?<![א-ת])(?:ה)?חשבון(?:\s+(?:מספר|מס['׳]?))",
                                   number(r"(?<!\d)(\d[\d/-]{2,13}\d)(?!\d)")) or ""
    if not bank:
        names = {code for name, code in BANKS.items() if re.search(rf"(?:בנק|bank)\s+(?:ה)?{name}", text, re.I)}
        bank = names.pop() if len(names) == 1 else ""
        if not names and not bank:
            # the heading is of the bank that wrote it, and may give the name alone: "קבוצת דיסקונט"
            heading = " ".join(r["text"] for r in rows[:4])
            named = [code for name, code in BANK_HEADINGS if re.search(rf"(?<![א-ת]){name}(?![א-ת])", heading)]
            bank = named[0] if len(set(named)) == 1 or "17" in named[:1] else ""
    for key, value in (("bank_name", bank and str(int(bank))), ("bank_branch", branch), ("bank_account", re.sub(r"\D", "", account))):
        if value:
            doc.details[key] = value


# National Insurance: what is taxed as an employee's income (codes 194/196), and what is not taxed at all
BTL_TAXED = r"אבטלה|(?:דמי|תשלומי|קצבת)\s+(?:ה)?(?:לידה|פגיעה)|שמירת\s+(?:ה)?הי?ריון|מילואים"
BTL_EXEMPT = r"מענק\s+(?:ה)?לידה|קצב(?:ה|ת)\s+(?:ה)?(?:ילדים|זקנה|שאי?רים|נכות|ניידות|סיעוד)|הבטחת\s+הכנסה"
BTL_GROSS = r"ברוטו|(?:סכום|תשלום|הכנסה)\s+(?:ה)?חייבת?\s+במס"
BTL_TAX = r"(?<![א-ת])(?:ה)?מס\s+(?:ה)?הכנסה|(?<![א-ת])(?:ה)?מס\s+ש(?:נוכה|נוכו)|ניכוי\s+(?:ה)?מס(?![א-ת])"
_AMOUNT = r"(?<![\d/.,-])(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?![\d/,-])"


def _amounts(text) -> list:
    """Sums of money in a text; a bare year is not one."""
    return [float(a.replace(",", "") + b) for a, b in re.findall(_AMOUNT, text) if b or not re.fullmatch(r"(?:19|20)\d\d", a)]


def _btl_columns(rows):
    """(gross, tax) from the total row of the payments table, or from its only row.

    The column titles are printed on several lines, and an amount belongs to the title closest to it.
    An empty tax column means that no tax was withheld. None: no such table; (None, None): it is not clear.
    """
    def middle(w):
        return (w["bbox"][0] + w["bbox"][2]) / 2
    start = next((n for n, r in enumerate(rows) if any(w["text"] == "ברוטו" for w in r["words"]) and not _amounts(r["text"])), None)
    if start is None:
        return None
    head = [n for n in range(max(0, start - 3), min(len(rows), start + 4)) if not _amounts(rows[n]["text"])]
    tax_line = next((n for n in head if any(re.fullmatch(r"(?:ה)?מס", w["text"]) for w in rows[n]["words"])), None)
    titles = [w for n in head if n >= min(start, tax_line if tax_line is not None else start) for w in rows[n]["words"]]
    lines = [r for r in rows[start + 1:] if _amounts(r["text"])]
    total = [r for r in lines if re.match(r"\W*סה[\"״']*כ", r["text"])]
    lines = total or [r for r in lines if len(_amounts(r["text"])) > 1]
    if len(lines) != 1:
        return None, None
    found = {"gross": [], "tax": []}
    for w in lines[0]["words"]:
        if _amounts(w["text"]):
            title = min(titles, key=lambda t: abs(middle(t) - middle(w)))
            kind = ("gross" if title["text"] == "ברוטו" else
                    "tax" if re.fullmatch(r"(?:ה)?מס", title["text"]) or title["text"] == "הכנסה" else "")
            if kind:
                found[kind].append(_amounts(w["text"])[0])
    if len(found["gross"]) != 1 or len(found["tax"]) > 1:
        return None, None
    return found["gross"][0], (found["tax"] or [None if tax_line is None else 0])[0]


def _read_btl(rows, text, doc):
    year = re.search(r"שנ(?:ת|ה)(?:\s+(?:ה)?מס)?\s*:?\s*(20\d\d)(?!\d)", text)
    if year:
        doc.details["btl_year"] = year.group(1)
    if re.search(BTL_EXEMPT, text):
        doc.warnings.append("במסמך מופיע גם תשלום שאינו חייב במס, כמו מענק לידה או קצבת ילדים. רושמים רק את דמי האבטלה, דמי הלידה, המילואים או הפגיעה בעבודה.")
        return
    if not re.search(BTL_TAXED, text):
        return
    if re.search(r"עצמאי", text):
        doc.warnings.append("במסמך מופיעה המילה עצמאי. תשלום בגין הכנסה כעצמאי רושמים בשורה השנייה, ולא בשורה של שכיר.")
        return

    def after(label):
        for row in rows:
            m = re.search(rf"(?:{label})[^\d\n]{{0,25}}?(?=\d)", row["text"])
            if m and _amounts(row["text"][m.end():]):
                return _amounts(row["text"][m.end():])[0]
        return None
    gross, tax = _btl_columns(rows) or (after(BTL_GROSS), after(BTL_TAX))
    if not gross or (tax or 0) >= gross:
        return
    doc.details["btl_income"] = str(round(gross))
    if tax is None:
        doc.warnings.append("המס שביטוח לאומי ניכה לא נקרא מהמסמך. אם נוכה מס, רושמים אותו בקוד 040.")
    else:
        doc.details["btl_tax"] = str(round(tax))


READERS = {
    "btl": _read_btl,
    "form_1312a": _read_1312a, "discharge": _read_discharge, "studies": _read_studies, "activity": _read_activity,
    "bank_proof": _read_bank,
    "immigrant": _read_date("aliyah_date", r"תאריך\s+(?:ה)?(?:עליי?ה|כניסה|קבלת\s+(?:ה)?מעמד)|(?:מועד|יום)\s+(?:ה)?עליי?ה|עלת?ה\s+(?:ארצה|לישראל)"),
    "returning": _read_date("return_date", r"תאריך\s+(?:ה)?(?:חזרה|שיבה|כניסה)|(?:מועד|יום)\s+(?:ה)?(?:חזרה|שיבה)|חזרה?\s+לישראל"),
}


def parse_support(pages, source_file, kind) -> SupportDocument:
    doc = SupportDocument(source_file=source_file, type=kind)
    if TYPES[kind]["personal"]:
        tax_file, doc.employee_id = GenericForm106Parser().extract_ids(pages)
        doc.id_hints = GenericForm106Parser.extract_id_hints(pages, tax_file)
    reader = READERS.get(kind)
    if reader:
        first = pages[:3] if kind == "btl" else pages[:1]      # a long list of payments ends on the next page; elsewhere these are explanations or copies
        reader([r for p in first for r in _rows(p)], "\n".join(p.get("full_text") or "" for p in first), doc)
        if set(doc.details) - {"btl_year"}:
            doc.warnings.insert(0, "הפרטים נקראו מהמסמך. כדאי להשוות אותם אליו.")
        else:
            doc.warnings.insert(0, "המסמך זוהה, אבל הפרטים לא נקראו ממנו. צריך למלא אותם ידנית.")
    return doc
