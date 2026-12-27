# form135_builder/general_106.py
# Reading a Form 106 whose layout is not known.
#
# Three rules, from the surest to the weakest. Each may find nothing, but must not
# return another field's amount: tests/test_general_106.py runs every rule on every
# known layout as if it were unknown, and compares with what the layout itself reads.
#   by_code  - the amount beside the printed code, at the place that fits all the codes of the page
#   by_line  - a text line with one code and one amount
#   by_label - regular expressions for the wording of the row, for a form without codes
import re

from .amounts import is_id_like, parse_amount
from .codes import CODE_TO_KEY, FIELDS_106
from .layouts_106 import (NOT_A_SUM, center_x, center_y, is_amount, is_code, is_label, is_rate, left_of, page_scale, right_of,
                          row_of, titled)
from .org_names import text_lines

ROW_TOLERANCE = 5      # points
UNCLEAR = object()     # several amounts, and nothing tells which is the right one

# The title of the column with another year's amounts
OTHER_YEAR = ("קודמת", "קודמות")

_GEMEL = r"(?:לקופ\S*(?: ה?גמל)?|לקרן פנסיה|לפנסיה|לגמל)"
# The wording of each field's row, read from right to left. The first pattern that fits a row decides, and
# None marks rows that look like a field but are not one.
LABELS = [
    (None, r"השתלמות|אובדן|אבדן|פיצויים|קודמ|הפרשי|נכלל|פטור|זיכוי|תקרה|מרכיב|תגמול|הריון|חוייב|שחויב|במס בגי|מצטבר|חודשי"),
    (None, r"ביטוח לאומי|ב\.ל|בב\.ל|בריאות"),
    ("insured_income", r"^\W*(?:סה\"כ |סך )?(?:הכנס[הת](?: עבודה)?|ה?שכר|משכורת) ה?מבוטחת?(?!\S)"),
    ("employer_pension", rf"^\W*(?:סה\"כ |סך )?(?:הפרשות|הפקדות|הפרשת|הפקדת) ה?(?:מעסיק|מעביד)\S* (?:.*\s)?{_GEMEL}?\s*(?:לקצבה|קצבה)"),
    ("pension_employee", rf"^\W*(?:ניכוי(?: ה?עובד)?|(?:הפקדות|הפרשות) ה?עובד|ניכויי עובד) (?:{_GEMEL}|לקצבה)|^\W*גמל לקצבה עמית שכיר"),
    ("tax_withheld", r"^\W*(?:מס הכנסה(?: שנוכה)?(?: במקור)?|ניכויי? מס(?: הכנסה)?|ה?מס שנוכה(?: במקור)?)\W*$"),
    ("taxable_income", r"^\W*(?:שכר|משכורת|הכנסה)(?: ותשלומים)?(?: אחרים)? ה?חייב(?:ת|ים)? (?:במס(?: הכנסה)?|בשיעורי מס רגילים)\W*$"),
    ("pay_cut", r"^\W*(?:מחיר )?(?:יום )?ה?הבראה שהופחת|^\W*(?:הפחתת|הפחתה של) (?:דמי |יום )?ה?הבראה|^\W*הפחתת ה?שכר .*הוראת שעה"),
    ("donations_106", r"^\W*תרומות(?: למוסדות ציבור)?\W*$"),
]


def _is_title(word, names) -> bool:
    """One letter may be misread or missing at the end."""
    text = word["text"].strip(":()")
    return any(text == n or len(text) == len(n) and sum(a != b for a, b in zip(text, n)) == 1 or len(text) >= 4 and text == n[:-1] for n in names)


def key_of(code):
    return next((CODE_TO_KEY[c] for c in code["text"].strip("()").split("/") if c in CODE_TO_KEY), None)


def _run(words):
    """The amounts that come one after the other, until a label or a code."""
    out = []
    for w in words:
        if not is_amount(w):
            break
        out.append(w)
    return out


def _choose(cells, words, page):
    """The one amount that belongs to the current year, None for an empty cell, or UNCLEAR."""
    # the "previous year" title is not always exactly above its narrow column
    reach = 30 * page_scale(page)
    earlier = [w for w in words if _is_title(w, OTHER_YEAR)]
    now = [w for w in words if _is_title(w, ("שוטפת",))]
    if earlier and now:
        cells = [c for c in cells if min(abs(center_x(c) - center_x(w)) for w in now) < min(abs(center_x(c) - center_x(w)) for w in earlier)]
    else:
        cells = [c for c in cells if not any(abs(center_x(c) - center_x(w)) <= reach and center_y(w) < center_y(c) for w in earlier)]
    cells = [c for c in cells if not is_rate(c, words)]
    if len(cells) > 1:
        cells = [c for c in cells if not titled(c, words, NOT_A_SUM)]
    if len(cells) > 1:
        cells = [c for c in cells if parse_amount(c["text"])] or cells[:1]      # "0" in the other column
    return None if not cells else cells[0] if len(cells) == 1 else UNCLEAR


# Where the amount may stand beside its code: (which side, is there a label between them)
PLACES = (("left", False), ("left", True), ("right", False), ("right", True))


def _cells(code, words, page, place):
    """The amounts at this place on the code's row."""
    side, after_label = place
    row = row_of(code, words, ROW_TOLERANCE * page_scale(page))
    row = (left_of if side == "left" else right_of)(code, row)
    if after_label:
        labels = next((i for i, w in enumerate(row) if not is_label(w)), len(row))
        if not labels:
            return []
        row = row[labels:]
        # a number inside the label ("35%", "46") has more of the label after it
        while len(row) > 1 and is_amount(row[0]) and is_label(row[1]) and _is_inside_label(row[0], row[1], page):
            row = row[1:]
            row = row[next((i for i, w in enumerate(row) if not is_label(w)), len(row)):]
    return _run(row)


def _is_inside_label(number, word, page):
    gap = max(word["bbox"][0] - number["bbox"][2], number["bbox"][0] - word["bbox"][2])
    return gap <= 6 * page_scale(page) and "," not in number["text"]


def _overlap(a, b):
    return a["bbox"][0] < b["bbox"][2] and b["bbox"][0] < a["bbox"][2]


def _read_place(pages, codes, place):
    """What is read when every amount stands at this place: [(key, code, page index, cell)]"""
    read = []
    for n, code in codes:
        page, words = pages[n]
        cell = code.get("amount") or _choose(_cells(code, words, page, place), words, page)
        read.append((key_of(code), code, n, cell))
    # two amounts one after the other, the second of a row in the next block that has no code: the other codes tell which is ours
    clear = [(n, code, c) for _, code, n, c in read if c is not None and c is not UNCLEAR]
    if sum(c is UNCLEAR for *_, c in read) <= len(clear):
        for i, (key, code, n, cell) in enumerate(read):
            if cell is UNCLEAR:
                column = [c for m, other, c in clear if m == n and _overlap(other, code)]
                others = [c for m, other, c in clear if m == n and not _overlap(other, code)]
                run = [w for w in _cells(code, pages[n][1], pages[n][0], place)]
                fits = [w for w in run if sum(_overlap(c, w) for c in column) >= max(2, 0.6 * len(column))]
                if not fits and len(others) >= 2:      # not a column of the other block
                    fits = [w for w in run if not any(_overlap(c, w) for c in others)]
                if len(fits) == 1:
                    read[i] = (key, code, n, fits[0])
    # an amount beyond a column of other amounts belongs to the next block, and this cell is empty
    cells = [(n, c) for _, _, n, c in read if c is not None and c is not UNCLEAR]
    out = []
    for key, code, n, cell in read:
        if cell is not None and cell is not UNCLEAR and "amount" not in code:
            low, high = sorted((center_x(code), center_x(cell)))
            nearer = [c for m, c in cells if m == n and c is not cell and low < center_x(c) < high and not _overlap(c, cell)]
            same_column = any(c is not cell and _overlap(c, cell) for _, other, m, c in read
                              if m == n and other is not code and _overlap(other, code) and c is not None and c is not UNCLEAR)
            if len(nearer) >= 2 or nearer and not same_column:
                cell = None
        out.append((key, code, n, cell))
    return out


def _empty_column(read) -> bool:
    """Is there a column of two codes or more, none of which has an amount at this place?"""
    return any(sum(m == n and _overlap(other, code) for _, other, m, _ in read) >= 2
               and all(c is None for _, other, m, c in read if m == n and _overlap(other, code)) for _, code, n, _ in read)


def without_rates(pages):
    """The pages without columns of percentages or counts: three small numbers or more, one under the other, and no amount among them."""
    out = []
    for page, words in pages:
        amounts = [w for w in words if is_amount(w)]
        small = [w for w in amounts if 0 < abs(parse_amount(w["text"])) <= 100]
        rates = set()
        for w in small:
            column = [a for a in amounts if _overlap(a, w)]
            if len(column) >= 3 and all(abs(parse_amount(a["text"])) <= 100 for a in column):
                rates.add(id(w))
        out.append((page, [w for w in words if id(w) not in rates]))
    return out


def best_place(pages):
    """The place that gives an amount to most of the codes of the page, and what is read there. A form with two
    blocks side by side has an amount on both sides of some codes, but only the right place fits them all."""
    codes = [(n, w) for n, (_, words) in enumerate(pages) for w in words if is_code(w)]
    scored = []
    for place in PLACES:
        read = _read_place(pages, codes, place)
        scored.append((sum(c is not None and (c is UNCLEAR or bool(parse_amount(c["text"]))) for _, _, _, c in read), place, read))
    scored.sort(key=lambda x: -x[0])
    if not scored[0][0]:
        return None, []
    # two places that fit about as well: a column of another person or another year, so do not guess. But a place that
    # leaves a whole column of codes with no amount is only the neighbour's column.
    if (scored[1][0] >= 0.8 * scored[0][0] and scored[0][0] > 1 or scored[1][0] == scored[0][0]) and (
            _empty_column(scored[0][2]) or not _empty_column(scored[1][2])):
        return None, [(key, code, n, UNCLEAR if cell is not None else None) for key, code, n, cell in scored[0][2]]
    return scored[0][1], scored[0][2]


def by_code(pages) -> tuple:
    """({key: amount word}, keys whose amount is unclear, {key: another amount beside the same code}). pages: [(page, words after normalize_words)]"""
    found, unclear, repeated = {}, [], {}
    for key, _, _, cell in best_place(without_rates(pages))[1]:
        if not key or cell is None:
            continue
        if cell is UNCLEAR:
            unclear.append(key)
            continue
        value = parse_amount(cell["text"])
        if key in found and not parse_amount(found[key]["text"]):
            found[key] = cell      # the code is printed again beside 0
        elif value and key in found and parse_amount(found[key]["text"]) != value:
            repeated[key] = repeated.get(key, 0) + value if FIELDS_106[key].get("sum") else repeated.get(key, value)
        found.setdefault(key, cell)
    return found, [k for k in dict.fromkeys(unclear) if k not in found], repeated


def by_line(pages) -> dict:
    """For codes that were not found by position: a line with one code and one amount."""
    from .form_106_parser import LINE_AMOUNT_RE, LINE_CODE_RE
    found, twice = {}, set()
    if any(_is_title(w, OTHER_YEAR) for _, words in pages for w in words):
        return found      # the only amount on a line may be the previous year's
    if any(page.get("ocr") for page, _ in pages):
        return found      # in a scan, a code or an amount that was not read leaves the line with those of its neighbours
    for line in text_lines([page for page, _ in pages]):
        if not re.search(r"[א-ת]{2}", line):
            continue      # a code row always has a label
        codes = [m for m in LINE_CODE_RE.finditer(line) if any(c in CODE_TO_KEY for c in m.groups() if c)]
        amounts = [m for m in LINE_AMOUNT_RE.finditer(line) if not is_id_like(m.group(0)) and not re.fullmatch(r"20[0-3]\d", m.group(0))
                   and not any(m.start() < c.end() and m.end() > c.start() for c in codes)]
        if len(codes) == 1 and len(amounts) == 1:
            key = next(CODE_TO_KEY[c] for c in codes[0].groups() if c in CODE_TO_KEY)
            if FIELDS_106[key].get("sum"):
                if not codes[0].group(2):
                    continue      # "012" alone is also the beginning of a phone number
                if key in found:
                    twice.add(key)      # one row of two would be a wrong amount
            found.setdefault(key, {"text": amounts[0].group(0)})
    return {k: w for k, w in found.items() if k not in twice}


def _label_key(label):
    for key, pattern in LABELS:
        if re.search(pattern, label):
            return key
    return None


def _label_rows(pages):
    """Every label with the amounts beside it: [(text, page, words, amounts)]. The amounts of a form are all on the same side of
    their labels: the side that has amounts for more of them (with two blocks, some labels have amounts on both sides)."""
    left, right = [], []
    for page, words in pages:
        done = set()
        for start in words:
            if id(start) in done:
                continue
            row = [w for w in words if abs(center_y(w) - center_y(start)) <= ROW_TOLERANCE * page_scale(page) * 0.7]
            done.update(map(id, row))
            parts = []      # labels and runs of amounts, one after the other
            for w in sorted(row, key=lambda w: -w["bbox"][2]):
                if is_code(w):
                    continue
                kind = "amount" if is_amount(w) else "label"
                if parts and parts[-1][0] == kind:
                    parts[-1][1].append(w)
                elif kind == "amount" or is_label(w) or re.search(r"\w", w["text"]):
                    parts.append((kind, [w]))
            for i, (kind, ws) in enumerate(parts):
                if kind == "label":
                    text = " ".join(w["text"] for w in ws)
                    if i + 1 < len(parts):
                        left.append((text, page, words, parts[i + 1][1]))
                    if i:      # the nearest amount first
                        right.append((text, page, words, parts[i - 1][1][::-1]))
    # a column of zeros (another person) tells nothing
    sums = [sum(any(parse_amount(c["text"]) for c in cells) for *_, cells in side) for side in (left, right)]
    return [] if sums[0] == sums[1] else left if sums[0] > sums[1] else right


def by_label(pages) -> tuple:
    """({key: amount word}, unclear keys): from the wording, for rows printed without a code.
    When rows with different amounts fit, only a row of the total ("סך", 'סה"כ') decides."""
    pages = without_rates(pages)
    rows, unclear = {}, []
    for text, page, words, cells in _label_rows(pages):
        key = _label_key(text)
        # a single code beside the amount ("91,234 158") is not another amount
        cells = [c for c in cells if CODE_TO_KEY.get(c["text"]) != key] or cells
        if key and cells:
            cell = _choose(cells, words, page)
            if cell is UNCLEAR:
                unclear.append(key)
            elif cell is not None:
                rows.setdefault(key, []).append((bool(re.match(r"\W*(?:סך|סה\"כ)", text)), cell))
    found = {}
    for key, cells in rows.items():
        cells = [c for total, c in cells if total] or [c for _, c in cells]
        if len({parse_amount(c["text"]) for c in cells}) == 1:
            found[key] = cells[0]
        else:
            unclear.append(key)
    return found, [k for k in dict.fromkeys(unclear) if k not in found]


def compare_rules(pages, fields) -> str:
    """For the anonymized report: what each rule reads, compared with the fields that were read. No values."""
    from .form_106_parser import form_106_pages, normalize_words
    pairs = [(p, normalize_words(p.get("words", []))) for p in form_106_pages(pages)]
    out = []
    for name, found in (("by_code", by_code(pairs)[0]), ("by_line", by_line(pairs)), ("by_label", by_label(pairs)[0])):
        result = {k: "-" if k not in found else "same" if k in fields and fields[k].value == parse_amount(found[k]["text"]) else "DIFFERENT"
                  for k in {**fields, **found}}
        out.append(f"general rule {name}: " + ", ".join(f"{k} {v}" for k, v in result.items()))
    return "\n".join(out)
