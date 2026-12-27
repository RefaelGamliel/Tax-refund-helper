# form135_builder/layouts_106.py
# Known Form 106 layouts: recognized first, then each field is read from the
# place where that layout prints it.
#
# Recognition must survive a scan, so it never depends on one detail, on the
# edge of the page, or on the payroll program's name. Two things are checked:
#   1. Structure: where the printed code stands relative to its label and amount,
#      and whether the form has one column of them or two. Moving, scaling or
#      cropping the page does not change this.
#   2. Wording: a share of the fixed words spread over the body of that form, so
#      several misread words do not matter.
# When no layout, or more than one, fits, the form is reported as unknown.
#
# To add a layout: write a subclass from an anonymized report
# (python -m orchestrator.diagnose), add it to LAYOUTS, and add a synthetic test.
import re

from .amounts import is_id_like, parse_amount
from .codes import FIELDS_106

A4_WIDTH = 595.0

# Pairs of codes printed on Form 106 (only some of them are fields we read)
CODE_PAIRS = {frozenset(f["codes"]) for f in FIELDS_106.values() if len(f["codes"]) == 2} | {
    frozenset(p) for p in (("218", "219"), ("258", "272"), ("068", "069"), ("109", "309"))}
SINGLE_CODES = {"042"}


def is_code_pair(a, b):
    if {a.zfill(3), b.zfill(3)} == {"011", "012"} and len(a + b) < 6:
        return False      # "11/12" is a date, in brackets too
    return frozenset((a.zfill(3), b.zfill(3))) in CODE_PAIRS


def is_code(word) -> bool:
    parts = word["text"].strip("()").split("/")
    return is_code_pair(*parts) if len(parts) == 2 else parts[0] in SINGLE_CODES


def is_amount(word) -> bool:
    t = word["text"]
    return "%" not in t and not is_code(word) and not is_id_like(t) and parse_amount(t) is not None


def is_label(word) -> bool:
    # a scan may turn a Hebrew word into Latin letters
    return len(re.findall(r"[א-ת]", word["text"])) >= 2 or bool(re.fullmatch(r"[A-Za-z]{3,}", word["text"]))


def center_x(w):
    return (w["bbox"][0] + w["bbox"][2]) / 2


def center_y(w):
    return (w["bbox"][1] + w["bbox"][3]) / 2


def page_scale(page):
    """1.0 for a PDF in points; larger for OCR pages measured in pixels."""
    return (page.get("width") or A4_WIDTH) / A4_WIDTH


def row_of(code, words, tolerance):
    """The other words on the code's row."""
    return [w for w in words if w is not code and abs(center_y(w) - center_y(code)) <= tolerance]


NOT_A_SUM = ("אחוז", "שיעור", "%", "כמות", "נקודות")      # titles of columns that hold no amounts


def titled(cell, words, names) -> bool:
    """Is one of these titles above the number, in the same column?"""
    return any(w["text"].strip(":()") in names and w["bbox"][3] <= cell["bbox"][1] + 1
               and w["bbox"][0] - 3 <= center_x(cell) <= w["bbox"][2] + 3 for w in words)


def is_rate(cell, words) -> bool:
    """A percentage printed without its sign: "6.00" under the title "אחוז"."""
    return abs(parse_amount(cell["text"])) <= 100 and titled(cell, words, NOT_A_SUM)


def left_of(code, row):
    """Labels, amounts and codes to the left of the code, the nearest first."""
    return sorted((w for w in row if center_x(w) < code["bbox"][0] and (is_label(w) or is_amount(w) or is_code(w))),
                  key=lambda w: -w["bbox"][2])


def right_of(code, row):
    """Labels, amounts and codes to the right of the code, the nearest first."""
    return sorted((w for w in row if center_x(w) > code["bbox"][2] and (is_label(w) or is_amount(w) or is_code(w))),
                  key=lambda w: w["bbox"][0])


# Where the code stands, reading the row from right to left
CODE_LAST = "label, amount, code"
CODE_MIDDLE = "label, code, amount"
CODE_FIRST = "code, label, amount"


class Structure:
    """What the page looks like, measured from the printed codes."""
    MIN_CODES = 3

    def __init__(self, pages):
        """pages: [(page, its words after normalize_words)]"""
        codes, single = [], 0
        for page, words in pages:
            tolerance = Layout106.row_tolerance * page_scale(page)
            for code in filter(is_code, words):
                row = row_of(code, words, tolerance)
                near, before = left_of(code, row), right_of(code, row)
                if near and is_amount(near[0]):
                    kind = "amount"
                elif before and is_amount(before[0]):    # what is on the left belongs to the next column
                    kind = ""
                else:
                    kind = "label" if near and is_label(near[0]) else ""
                single += bool(code.get("single"))
                if kind == "label" and before and is_label(before[0]):
                    continue      # an empty cell between two columns tells nothing about the order
                # codes printed after labels are not aligned with each other, but their amounts are
                place = near[0]["bbox"][2] if kind == "amount" else center_x(code)
                codes.append((any(map(is_amount, row)), kind, place / (page.get("width") or A4_WIDTH)))
        # a code in a note, or beside an empty cell, counts only on a form that has no amounts at all
        codes = [c for c in codes if c[0]] or codes
        found = {k: [place for _, kind, place in codes if kind == k] for k in ("amount", "label", "")}
        total = sum(map(len, found.values()))
        self.order, place = "", []
        self.single_codes = single > 0
        # A code with an amount on its left cannot be last in the row, however many other cells are empty.
        # The Tax Authority's certificate prints only the rows that have an amount, sometimes just two.
        # With few codes (a small income, and a program that prints only rows with an amount) the wording must be clearer.
        self.few_codes = total < self.MIN_CODES
        if found["amount"] and len(found["amount"]) >= max(min(2, total - 1), len(found["label"])):
            self.order, place = CODE_MIDDLE, found["amount"]
        elif total:
            if len(found["label"]) >= 0.6 * total:
                self.order, place = CODE_FIRST, found["label"]
            elif len(found[""]) >= 0.6 * total:
                self.order, place = CODE_LAST, found[""]
        place = sorted(place)
        self.two_blocks = any(b - a >= 0.2 for a, b in zip(place, place[1:]))


class Layout106:
    name = ""
    name_he = ""
    row_tolerance = 7      # points between the code and its amount
    order = ""
    two_blocks = None      # None: does not matter
    single_codes = False   # one code beside each amount ("158"), not the pair of both spouses ("158/172")
    wording = frozenset()  # fixed words of this form that the others do not all have
    least_wording = 0.4

    def fits(self, structure) -> bool:
        return (self.order == structure.order and self.two_blocks in (None, structure.two_blocks)
                and self.single_codes == structure.single_codes)

    def wording_share(self, text) -> float:
        words = {w.strip(".,:;*()[]|/-") for w in re.split(r"[\s/]+", text)}
        return len(self.wording & words) / len(self.wording)

    def recognizes(self, structure, share) -> bool:
        return self.fits(structure) and share >= (max(self.least_wording, 0.7) if structure.few_codes else self.least_wording)

    def prepare(self, pages):
        """Called once with [(page, words)] before the amounts are read."""

    def amount(self, code, words, page):
        """The word with the code's current-year amount, or None if the cell is empty."""
        raise NotImplementedError


def _text_edges(pages):
    """Left edge of the code column and right edge of the text, per document."""
    codes, right = [], []
    for page, words in pages:
        w = page.get("width") or A4_WIDTH
        codes += [c["bbox"][2] / w for c in words if is_code(c)]
        right += [x["bbox"][2] / w for x in words if is_label(x)]
    codes.sort()
    right.sort()
    return codes[len(codes) // 2], right[int(len(right) * 0.95)]


class _AmountBesideCode(Layout106):
    """Code last: the amount column is at a known part of the way from the codes to the start of the labels."""
    order = CODE_LAST
    column = (0, 0)

    def prepare(self, pages):
        self._edges = _text_edges(pages)

    def in_column(self, w, page):
        code, right = self._edges
        part = (w["bbox"][2] / (page.get("width") or A4_WIDTH) - code) / max(right - code, 0.01)
        return self.column[0] <= part <= self.column[1]

    def amount(self, code, words, page):
        cells = [w for w in row_of(code, words, self.row_tolerance * page_scale(page))
                 if is_amount(w) and self.in_column(w, page)]
        return min(cells, key=lambda w: abs(center_y(w) - center_y(code)), default=None)


class OfficialForm106(_AmountBesideCode):
    """The Tax Authority's own form: current-year amounts, then a separate
    previous-year column, then the code at the left edge."""
    name = "official_106"
    name_he = "הטופס הרשמי"
    column = (0.25, 0.42)
    wording = frozenset(("שוטפת", "קודמת", "בגינם", "שהעובד", "חוייב", "בגינה", "שהופרש", "הופרשו", "המעסיק", "ההיוון",
                         "הקצבה", "אבדן", "ניכיתי", "ושילמתי", "שניתנו", "עסקה", "בדוח", "לתושב", "אילת", "מיגיעה"))

    @staticmethod
    def _headers(page):
        """x centers of the "current year" and "previous year" column headers."""
        words, s = page.get("words", []), page_scale(page)
        for current in (w for w in words if w["text"] == "שוטפת"):
            for previous in (w for w in words if w["text"] == "קודמת"):
                if (abs(center_y(current) - center_y(previous)) <= 12 * s
                        and 40 * s <= center_x(current) - center_x(previous) <= 140 * s):
                    return center_x(current), center_x(previous)
        return None

    def in_column(self, w, page):
        headers = self._headers(page)
        if not headers:      # spoiled in the scan
            return super().in_column(w, page)
        current, previous = headers
        half = (current - previous) / 2
        return -half < center_x(w) - current < half * 1.5


class OketzForm106(_AmountBesideCode):
    """Oketz payroll: the wording of the official form's older version, one
    amount column, codes at the left edge."""
    name = "oketz_106"
    name_he = "עוקץ"
    column = (0.12, 0.30)
    wording = frozenset(("בגינו", "חייבים", "פטורים", "הריון", "לנכה", "עיוור", "פרישה", "שכיר", "לימודים", "מקצוע",
                         "קוד", "אישי", "וניכויים", "מעביד", "פיצויים"))


class TableForm106(Layout106):
    """Hilan: tables with the headers "שדה/סעיף | תאור | סכום"."""
    name = "hilan_106"
    name_he = "חילן"
    order = CODE_FIRST
    two_blocks = False
    least_wording = 0.6
    wording = frozenset(("תאור", "כלולים", "השכר", "לרבות", "המעסיק", "זיכויים", "ערך", "נקודות", "פירוט", "סכום", "שדה"))

    def amount(self, code, words, page):
        # the last word of the row; a number inside the label has words after it
        row = left_of(code, row_of(code, words, self.row_tolerance * page_scale(page) * 0.7))
        return row[-1] if row and is_amount(row[-1]) else None


class MalamForm106(TableForm106):
    """Malam: two pages; the second is one table "שדה / סעיף | תיאור | סכום", with the tax beside "42"."""
    name = "malam_106"
    name_he = "מלם"
    least_wording = 0.5
    wording = frozenset(("תיאור", "שנוכה", "במקור", "סך", "הכנסת", "החזר", "הוצאות", "לצורך", "דמי", "חבר", "חייבת"))


class _AmountRightBeforeCode(Layout106):
    order = CODE_LAST

    def amount(self, code, words, page):
        # the word before the code; a label there means that the cell is empty
        row = right_of(code, row_of(code, words, self.row_tolerance * page_scale(page) * 0.7))
        return row[0] if row and is_amount(row[0]) and not is_rate(row[0], words) else None


class MichpalForm106(_AmountRightBeforeCode):
    """Michpal: one code beside each amount, and only rows that have an amount are printed."""
    name = "michpal_106"
    name_he = "מיכפל"
    single_codes = True
    least_wording = 0.5
    wording = frozenset(("החייבים", "רגילים", "בשיעורי", "הסכום", "קוד", "נוספות", "מיוחד", "פירוט", "שווי", "נקודות",
                         "זיכויים", "פטורים", "וניכויים", "מצהיר", "הפרטים", "מלאים", "נכונים"))


class RivhitForm106(_AmountRightBeforeCode):
    """Rivhit: payments beside deductions, then a list of totals."""
    name = "rivhit_106"
    name_he = "ריווחית"
    least_wording = 0.5
    wording = frozenset(("אחוז", "הקופה", "תגמולים", "הפרשה", "הפקדה", "חייבת", "הופרש", "זיכוי", "פירוט", "משרה",
                         "הצהרת", "השומה", "בעדו", "הכל", "תאור"))


class _AmountAfterCode(Layout106):
    order = CODE_MIDDLE

    def amount(self, code, words, page):
        # the next word after the code; a label there belongs to the next column, so the cell is empty
        row = left_of(code, row_of(code, words, self.row_tolerance * page_scale(page) * 0.7))
        return row[0] if row and is_amount(row[0]) else None


class TaxAuthorityAppendix(_AmountAfterCode):
    """"Certificate of income" (appendix B) issued by the Tax Authority."""
    name = "tax_authority_appendix"
    name_he = "אישור הכנסות של רשות המסים"
    two_blocks = False
    least_wording = 0.5
    wording = frozenset(("רשות", "המסים", "הכנסות", "פרטי", "משפחה", "זהות", "חבר", "קיבוץ", "המעביד", "תיק", "ניכויים",
                         "עבודה", "ניכויי"))


class EducationMinistry106(_AmountAfterCode):
    """Ministry of Education (teachers): payments on the right half and
    deductions on the left half, codes printed as "(158,172)"."""
    name = "education_106"
    name_he = "משרד החינוך"
    two_blocks = True
    least_wording = 0.5
    wording = frozenset(("ריכוז", "נכלל", "בשדה", "לאומי", "בריאות", "מעסיק", "הפקדות", "גמל", "מבוטחת", "חייב", 'לקופ"ג'))


LAYOUTS = [OfficialForm106(), OketzForm106(), RivhitForm106(), MichpalForm106(), TableForm106(), MalamForm106(), TaxAuthorityAppendix(), EducationMinistry106()]


def detect_layout(pages, words=None):
    """The only layout that fits, or None. words: the pages' words after normalize_words."""
    if words is None:
        from .form_106_parser import normalize_words
        words = [normalize_words(p.get("words", [])) for p in pages]
    pairs = list(zip(pages, words))
    structure = Structure(pairs)
    text = " ".join(w["text"] for ws in words for w in ws)
    shares = sorted(((layout.wording_share(text), i) for i, layout in enumerate(LAYOUTS) if layout.fits(structure)),
                    reverse=True)
    if not shares or not LAYOUTS[shares[0][1]].recognizes(structure, shares[0][0]):
        return None
    if len(shares) > 1 and shares[1][0] > 0.6 * shares[0][0]:
        return None     # the same structure and no clear difference in wording: do not guess
    return LAYOUTS[shares[0][1]]


def explain(pages) -> str:
    """How the pages were compared with the known layouts (for the anonymized report)."""
    from .form_106_parser import form_106_pages, normalize_words
    pairs = [(p, normalize_words(p.get("words", []))) for p in form_106_pages(pages)]
    structure = Structure(pairs)
    text = " ".join(w["text"] for _, ws in pairs for w in ws)
    shares = ", ".join(f"{x.name} {x.wording_share(text):.2f}{' (structure fits)' if x.fits(structure) else ''}" for x in LAYOUTS)
    codes = [w for _, ws in pairs for w in ws if is_code(w)]
    short = [w for _, ws in pairs for w in ws if re.fullmatch(r"\d{1,2}", w["text"])
             and sum(abs(c["bbox"][2] - w["bbox"][2]) <= 4 for c in codes) >= 2]
    column = "".join(f"\nshort number in the code column: is 42: {w['text'] == '42'}, is 24: {w['text'] == '24'}, height {w['bbox'][3] - w['bbox'][1]:.1f}, "
                     f"distance from codes {[round(abs(c['bbox'][2] - w['bbox'][2]), 1) for c in codes]}" for w in short[:3])
    return f"structure: {structure.order or '-'}; two blocks: {structure.two_blocks}; single codes: {structure.single_codes}; wording: {shares}" + column
