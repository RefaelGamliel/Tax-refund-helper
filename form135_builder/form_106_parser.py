# form135_builder/form_106_parser.py
# Form 106 parsing.
#
# GenericForm106Parser recognizes the page layout (layouts_106) and reads each field from
# its place; a form with an unknown layout is read by the general rules (general_106).
#
# Issuer-specific parsers (one per payroll company) subclass it: they add a
# detection signature and can override `extract_fields` when the generic
# approach is not good enough for their layout.
import re
from collections import Counter
from decimal import Decimal

from orchestrator.base_parser import BaseParser

from text_extractor.number_cells import reread_numbers_on_page

from .amounts import is_id_like, parse_amount
from .codes import CODE_TO_KEY, FIELDS_106
from .general_106 import by_code, by_label, by_line, key_of
from .layouts_106 import CODE_PAIRS, detect_layout, is_code, is_code_pair
from .models import EmployerYear, ExtractedField
from .org_names import VENDOR_NAMES, clean_name, company_name, printed_lines, text_lines

KNOWN_CODES = {c for pair in CODE_PAIRS for c in pair}
CODE_TOKEN_RE = re.compile(r"^\(?(\d{3})(?:/(\d{3}))?\)?$")
# A code glued to its amount by the PDF generator: "158/172185,432"
GLUED_RE = re.compile(r"^\(?(\d{3}/\d{3})\)?(\d[\d,]*(?:\.\d{1,2})?-?)$")
# A pair of codes, alone or glued to a word: "(158,172)", "מעסיק248/249", "(45,86)35%". With a comma it is
# a pair only inside brackets, because "NNN,NNN" is an amount.
# "086045" and "086,045" are codes too, because an amount never starts with a zero.
# A scan may turn a bracket around or lose one, and "45,86" cannot be an amount even with none.
PAIR_RE = re.compile(r"[()\[\]{}](\d{2,3})[,/](\d{2,3})[()\[\]{}]?(?!\d)|(?<!\d)(\d{2,3})[,/](\d{2,3})[()\[\]{}]|(?<![\d,.])(\d\d),(\d\d)(?![\d,.])"
                     r"|(?<![\d,.])(\d{2,3})/(\d{2,3})(?![\d,.])|^(0\d\d),?(\d{3}),?$")
HALF_PAIR_RE = re.compile(r"[()\[\]{},/]{0,2}\d{2,3}[()\[\]{},/]{0,2}")
# Codes in a plain text line, for the line-based fallback
LINE_CODE_RE = re.compile(r"(?<![\d,.])(\d{3})(?:\s*/\s*(\d{3}))?(?![\d,.])")
LINE_AMOUNT_RE = re.compile(r"(?<![\d,.])-?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?-?(?![\d,])|(?<![\d,.])-?\d+\.\d{1,2}-?(?![\d,])|(?<![\d,./])\d{4,8}(?![\d,./])")
YEAR_RE = re.compile(r"^(20[1-3]\d)$")
# Table headers with the value printed below them
HEADER_GAP = 30   # points between a header row and its value row
EMPLOYER_WORDS = ("המעביד", "המעסיק", "מעביד", "מעסיק")
HEADER_WORDS = ("מס'", "מס", "מספר", "תיק", "כתובת")


def israeli_id_valid(num: str) -> bool:
    if not re.fullmatch(r"\d{5,9}", num):
        return False
    num = num.zfill(9)
    total = 0
    for i, ch in enumerate(num):
        d = int(ch) * (1 if i % 2 == 0 else 2)
        total += d if d < 10 else d - 9
    return total % 10 == 0


def _center_y(w):
    return (w["bbox"][1] + w["bbox"][3]) / 2


def _height(w):
    return max(1.0, w["bbox"][3] - w["bbox"][1])


def _same_line(a, b):
    return abs(_center_y(a) - _center_y(b)) <= max(_height(a), _height(b)) * 0.6


def _part(w, start, end, text):
    """A piece of a word, by its share of the letters. Hebrew runs from right to left."""
    x0, top, x1, bottom = w["bbox"]
    n = (x1 - x0) / max(len(w["text"]), 1)
    if re.search(r"[א-ת]", w["text"]):
        return {"text": text, "bbox": [x1 - end * n, top, x1 - start * n, bottom]}
    return {"text": text, "bbox": [x0 + start * n, top, x0 + end * n, bottom]}


def _join_split_pairs(words):
    """A scan splits "(158,172)" into "(158," and "172)", may turn a bracket around, and may set the two
    parts at slightly different heights."""
    halves = sorted((w for w in words if HALF_PAIR_RE.fullmatch(w["text"])), key=lambda w: w["bbox"][0])
    joined, used = [], set()
    for i, w in enumerate(halves):
        if id(w) in used:
            continue
        for after in halves[i + 1:]:
            if id(after) in used or not _same_line(w, after) or not -1 <= after["bbox"][0] - w["bbox"][2] <= _height(w):
                continue
            both = w["text"] + after["text"]
            a, b = re.findall(r"\d+", w["text"])[0], re.findall(r"\d+", after["text"])[0]
            # without brackets, only a leading zero ("086 ,045") tells codes from amounts
            outer = re.match(r"[()\[\]{}]", w["text"]) and re.search(r"[()\[\]{}]$", after["text"])      # "(172 158)": the comma was lost
            sure = outer or re.search(r"[,/]", both) and re.search(r"[()\[\]{}]", both) or re.match(r"0\d\d$", a) or re.match(r"0\d\d$", b)
            if sure and is_code_pair(a, b):
                used.update((id(w), id(after)))
                joined.append({"text": f"({a}/{b})", "bbox": [w["bbox"][0], min(w["bbox"][1], after["bbox"][1]),
                                                              after["bbox"][2], max(w["bbox"][3], after["bbox"][3])]})
                break
    return [w for w in words if id(w) not in used] + joined


def _cut_code(w, m, code):
    """The code as a word of its own, and what was glued before and after it."""
    t = w["text"]
    pieces = [(0, m.start(), t[:m.start()]), (m.start(), m.end(), code), (m.end(), len(t), t[m.end():])]
    pieces = [(start, end, text.strip("()[]{}")) for start, end, text in pieces if text.strip("()[]{}")]
    return [{**w, "text": code}] if len(pieces) == 1 else [_part(w, *p) for p in pieces]


def _short_tax_code(words):
    """A form that prints "42" with no zero: it is the code when it stands in the column of the other codes,
    or on the row "מס הכנסה" beside another number, the amount."""
    if any(w["text"].strip("()") == "042" for w in words):
        return words
    codes = [w["bbox"] for w in words if re.fullmatch(r"\d{3}/\d{3}", w["text"]) and is_code_pair(*w["text"].split("/"))]

    def is_tax_code(w):
        middle = (w["bbox"][0] + w["bbox"][2]) / 2
        if sum(x0 <= middle <= x1 for x0, _, x1, _ in codes) >= min(3, max(2, len(codes) - 1)):
            return True
        row = sorted((o for o in words if o is not w and _same_line(w, o)), key=lambda o: -o["bbox"][2])
        for i, (first, second) in enumerate(zip(row, row[1:])):
            if (first["text"], second["text"]) == ("מס", "הכנסה"):
                after = [o for o in row[i + 2:] if parse_amount(o["text"]) is not None]
                return bool(codes and after and w["bbox"][2] < after[0]["bbox"][0])
        return False
    return [{"text": "042", "bbox": w["bbox"]} if w["text"] == "42" and is_tax_code(w) else w for w in words]


def _by_code_column(words):
    """In the column of the codes, "237,037" is a pair that lost its brackets in the scan, and "(842)" is 042 with one digit misread."""
    codes = [w["bbox"] for w in words if re.fullmatch(r"\d{3}/\d{3}", w["text"]) and is_code_pair(*w["text"].split("/"))]
    has_tax = any(w["text"].strip("()[]{}") in ("042", "42") for w in words)
    out = []
    for w in words:
        middle = (w["bbox"][0] + w["bbox"][2]) / 2
        if sum(x0 <= middle <= x1 for x0, _, x1, _ in codes) >= 2:
            pair = re.fullmatch(r"[()\[\]{}]?(\d{3})[,./](\d{3})[()\[\]{}]?", w["text"])
            tax = re.fullmatch(r"[()\[\]{}]?(\d42|0\d2|04\d)[()\[\]{}]?", w["text"])
            if pair and is_code_pair(*pair.groups()):
                w = {**w, "text": "/".join(pair.groups())}
            elif tax and not has_tax and w["text"] != tax.group(1) and tax.group(1) not in KNOWN_CODES:
                w = {**w, "text": "042", "doubtful": True}
        out.append(w)
    return out


def _single_codes(words):
    """Some programs print only the filer's or the spouse's code: "<label> 91,234 158". A number is such a code
    when its label stands before it, with an amount between them, in two rows or more, and the page has no pairs."""
    if any(re.fullmatch(r"\d{3}/\d{3}", w["text"]) for w in words):
        return words
    found, with_amount = {}, 0
    for w in words:
        code = "042" if w["text"] == "42" else w["text"]
        if code not in CODE_TO_KEY:
            continue
        before = sorted((o for o in words if o is not w and _same_line(w, o) and o["bbox"][0] >= w["bbox"][2]), key=lambda o: o["bbox"][0])
        amount = len(before) >= 2 and "%" not in before[0]["text"] and parse_amount(before[0]["text"]) is not None
        label = before[1 if amount else 0:][:1]
        if label and re.search(r"[א-ת]{2}", label[0]["text"]):      # with no amount, the cell is empty
            with_amount += amount
            found[id(w)] = {"text": "/".join(FIELDS_106[CODE_TO_KEY[code]]["codes"]), "bbox": w["bbox"], "single": True}
    return [found.get(id(w), w) for w in words] if len(found) >= 2 and with_amount else words


def plain_codes(words):
    """Write every code the same way ("158/172", "042"), however the payroll program prints it."""
    out, bracketed = [], False
    for w in _join_split_pairs(words):
        m = next((m for m in PAIR_RE.finditer(w["text"]) if is_code_pair(*[c for c in m.groups() if c])), None)
        bracketed = bracketed or bool(m and re.search(r"[()\[\]{}]", m.group(0)))
        out += _cut_code(w, m, "/".join(c.zfill(3) for c in m.groups() if c)) if m else [w]
    out = _single_codes(_short_tax_code(_by_code_column(out)))
    if not bracketed:
        return out
    # only a form that prints codes in brackets writes 042 as "(42)"
    return [piece for w in out for m in [re.search(r"[()\[\]{}]0?42[()\[\]{}]", w["text"])]
            for piece in (_cut_code(w, m, "042") if m else [w])]


def normalize_words(words):
    """Rejoin codes the PDF split into pieces ("158" "/" "172", "158/" "172") and
    split codes glued to their amount."""
    words = sorted(words, key=lambda w: (round(_center_y(w)), w["bbox"][0]))
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        t = w["text"]
        m = GLUED_RE.match(t)
        if m:
            x0, top, x1, bottom = w["bbox"]
            cut = x0 + (x1 - x0) * len(m.group(1)) / len(t)
            amount = {"text": m.group(2), "bbox": [cut + 2, top, x1 + 2, bottom]}
            out += [{"text": m.group(1), "bbox": [x0, top, cut, bottom], "amount": amount}, amount]
            i += 1
            continue
        joined = None
        if i + 1 < len(words) and _same_line(w, words[i + 1]):
            n1 = words[i + 1]
            if i + 2 < len(words) and n1["text"] == "/" and _same_line(w, words[i + 2]):
                cand = t + "/" + words[i + 2]["text"]
                if CODE_TOKEN_RE.match(cand) and "/" in cand:
                    joined = (cand, [w, n1, words[i + 2]])
            if not joined:
                cand = t + n1["text"]
                if (t.endswith("/") or n1["text"].startswith("/")) and CODE_TOKEN_RE.match(cand):
                    joined = (cand, [w, n1])
        if joined:
            text, parts = joined
            out.append({"text": text, "bbox": [min(p["bbox"][0] for p in parts), min(p["bbox"][1] for p in parts),
                                               max(p["bbox"][2] for p in parts), max(p["bbox"][3] for p in parts)]})
            i += len(parts)
            continue
        out.append(w)
        i += 1
    return sorted(plain_codes(out), key=lambda w: (round(_center_y(w)), w["bbox"][0]))


def _h_distance(a, b):
    ax0, _, ax1, _ = a["bbox"]
    bx0, _, bx1, _ = b["bbox"]
    if bx1 < ax0:
        return ax0 - bx1
    if bx0 > ax1:
        return bx0 - ax1
    return 0.0


class GenericForm106Parser(BaseParser):
    issuer = "generic"
    # Text patterns identifying this issuer (empty for the generic parser)
    signatures: tuple = ()

    def detect(self, pages) -> float:
        """0..1 confidence that this parser's issuer produced the document."""
        if not self.signatures:
            return 0.0
        text = "\n".join(p.get("full_text") or "" for p in pages)
        hits = sum(1 for s in self.signatures if re.search(s, text))
        return hits / len(self.signatures)

    # ---- main entry --------------------------------------------------------
    def parse(self, pages, source_file) -> EmployerYear:
        result = EmployerYear(source_file=source_file, issuer=self.issuer)
        # Recognize the layout first; a known one tells where each field is
        words = [normalize_words(p.get("words", [])) for p in pages]
        layout = detect_layout(pages, words)
        if layout:
            result.layout, result.layout_he = layout.name, layout.name_he
        result.tax_year = self.extract_year(pages)
        result.employer_tax_file, result.employee_id = self.extract_ids(pages)
        result.id_hints = self.extract_id_hints(pages, result.employer_tax_file)
        result.employee_first_name, result.employee_last_name = self.extract_employee_name(pages)
        result.employer_name = self.extract_employer_name(pages)
        if layout:
            result.fields = self.extract_by_layout(layout, list(zip(pages, words)), source_file, result)
        else:
            result.fields = self.extract_fields(list(zip(pages, words)), source_file, result)
            result.warnings.append("מבנה הטופס לא מוכר, ולכן הסכומים אותרו בחיפוש כללי. כדאי להשוות אותם לטופס")
        self.check_pay_cut(result, words, layout, pages)
        if "taxable_income" not in result.fields:
            result.warnings.append("לא נמצאה הכנסה חייבת (קוד 158/172)")
        if "tax_withheld" not in result.fields:
            result.warnings.append("לא נמצא מס שנוכה (קוד 042)")
        if result.tax_year is None:
            result.warnings.append("לא זוהתה שנת המס")
        self.warn_unread_codes(result, words, layout, pages)
        used = {t.strip(): k for k, f in result.fields.items() for t in f.source_label.split("→")[-1].split("(")[0].split(" + ")}
        doubtful = dict.fromkeys(used[w["text"]] for ws in words for w in ws if w.get("doubtful") and w["text"] in used)
        if doubtful:
            names = ", ".join(FIELDS_106[k]["he"] for k in doubtful)
            result.warnings.append(f"הספרות של הסכומים האלה לא נקראו בוודאות: {names}. חשוב להשוות אותם לטופס")
        if any(p.get("low_resolution") for p in pages):
            result.warnings.append("התמונה קטנה, וייתכן שספרות נקראו לא נכון. כדאי להשוות כל סכום לטופס, או להעלות קובץ PDF או תמונה גדולה יותר")
        self.validate(result)
        return result

    def extract_by_layout(self, layout, pages, source_file, result) -> dict:
        """Read each field from its code's row and the layout's amount column. pages: [(page, words)]"""
        fields, empty = {}, {}
        layout.prepare(pages)
        for page, words in pages:
            for w in filter(is_code, words):
                key = next((CODE_TO_KEY[c] for c in w["text"].strip("()").split("/") if c in CODE_TO_KEY), None)
                if not key:
                    continue
                cell = w.get("amount") or layout.amount(w, words, page)
                if cell is None:
                    empty.setdefault(key, page)
                    continue
                value = parse_amount(cell["text"])
                code_label = "/".join(FIELDS_106[key]["codes"])
                if key in fields and FIELDS_106[key].get("sum"):
                    self._add(fields[key], value, cell["text"])
                    continue
                if key in fields:
                    # a code printed again beside 0 (a part of the form that does not apply) adds nothing
                    if value and fields[key].value != value:
                        result.warnings.append(
                            f"קוד {code_label}: נמצאו כמה ערכים ({fields[key].value}, {value}); נלקח הראשון")
                    continue
                fields[key] = ExtractedField(key=key, value=value, source_file=source_file,
                                             source_label=f"קוד {code_label} → {cell['text']}", confidence=0.9)
        # In a scan an empty cell may be an amount that was not read, so there it stays "not found"
        page = empty.get("tax_withheld")
        if "tax_withheld" not in fields and page and not page.get("ocr") and fields:
            fields["tax_withheld"] = ExtractedField(key="tax_withheld", value=Decimal(0), source_file=source_file,
                                                    source_label="קוד 042 → ריק", confidence=0.6)
            result.warnings.append("בשורת המס (קוד 042) לא כתוב סכום, ולכן נרשם 0. כדאי לוודא בטופס שלא נוכה מס")
        return fields

    @staticmethod
    def _add(field, value, text):
        """Another row with the same code, of a field that is the sum of its rows."""
        if value and value != field.value:
            field.value += value
            field.source_label += f" + {text}"

    @staticmethod
    def check_pay_cut(result, words, layout, pages):
        field = result.fields.get("pay_cut")
        if not field:
            return
        if (result.tax_year or 9999) < FIELDS_106["pay_cut"]["from"]:
            del result.fields["pay_cut"]
            return
        rows, read = sum(key_of(w) == "pay_cut" for ws in words for w in ws if is_code(w)), field.source_label.count(" + ") + 1
        if rows > read and (not layout or any(p.get("ocr") for p in pages)):
            result.warnings.append(f"{FIELDS_106['pay_cut']['he']} (קוד 011/012): השורה מופיעה בטופס יותר מפעם אחת, ולא בכל אחת נקרא סכום. "
                                   "צריך לרשום את הסכום של כל השורות יחד")

    # ---- pieces (override per issuer as needed) -----------------------------
    def extract_fields(self, pages, source_file, result) -> dict:
        """An unknown layout: the general rules, the surest first. pages: [(page, words)]"""
        fields = {}

        def take(found, confidence, how=""):
            for key, word in found.items():
                if key not in fields:
                    code_label = "/".join(FIELDS_106[key]["codes"])
                    fields[key] = ExtractedField(key=key, value=parse_amount(word["text"]), source_file=source_file,
                                                 source_label=f"קוד {code_label} → {word['text']}{how}", confidence=confidence)

        found, unclear, repeated = by_code(pages)
        take(found, 0.7)
        for key, other in repeated.items():
            if FIELDS_106[key].get("sum"):
                self._add(fields[key], other, f"{other:,}")
                continue
            result.warnings.append(f"קוד {'/'.join(FIELDS_106[key]['codes'])}: נמצאו כמה ערכים ({fields[key].value}, {other}); נלקח הראשון")
        # a code that was found on the page with an empty or unclear cell is not looked for elsewhere
        printed = {key_of(w) for _, words in pages for w in words if is_code(w)}
        take({k: w for k, w in by_line(pages).items() if k not in printed}, 0.5, " (לפי שורת טקסט)")
        found, unclear_labels = by_label(pages)
        found = {k: w for k, w in found.items() if k not in printed and k not in fields}
        take(found, 0.4, " (לפי התיאור)")
        if found:
            names = ", ".join(FIELDS_106[k]["he"] for k in found)
            result.warnings.append(f"ליד הסכומים האלה לא נמצא קוד, והם זוהו לפי התיאור בטופס: {names}. חשוב להשוות אותם לטופס")
        for key in dict.fromkeys(unclear + [k for k in unclear_labels if k not in printed]):
            if key not in fields:
                result.warnings.append(f"{FIELDS_106[key]['he']}: בשורה הזו יש כמה סכומים ולא ברור איזה מהם נכון, ולכן לא נרשם סכום. צריך למלא אותו מהטופס")
        return fields

    def extract_year(self, pages):
        """The year in the form's title. Rows about earlier years ("הפרשים לשנת ...") do not count."""
        year = r"(?<![\d/.])(20[1-3]\d)(?![\d/])"
        # by position too: a value typed into a form may come apart from its label in the text
        lines = [line for line in printed_lines(pages) + text_lines(pages) if "הפרשי" not in line]
        titles = [re.search(year, line) for line in lines
                  if re.search(r"טופס\s*:?\s*106|תעודה על|אישור על|תקנות מס|הכנסות לשנת", line)]
        titles += [re.search(r"שנת\s+ה?מס\s*(?:\(1\))?\s*:?\s*" + year, line) for line in lines]
        found = next((m for m in titles if m), None)
        if found:
            return int(found.group(1))
        candidates = Counter()
        for page in pages:
            for m in re.finditer(r"(?:לשנת|שנת)\s*:?\s*(20[1-3]\d)", page.get("full_text") or ""):
                candidates[int(m.group(1))] += 5
            for w in page.get("words", []):
                m = YEAR_RE.match(w["text"])
                if m:
                    candidates[int(m.group(1))] += 1
        return candidates.most_common(1)[0][0] if candidates else None

    def extract_ids(self, pages):
        tax_file, employee_id = "", ""
        for page in pages:
            text = page.get("full_text") or ""
            m = re.search(r"תיק\s*(?:ה)?ניכויים\D{0,20}(9\d{8})", text)
            if m and not tax_file:
                tax_file = m.group(1)
            m = re.search(r"(?:מספר זהות|מס'? זהות|ת[.\"״]?ז\.?|זהות)\D{0,20}(\d{7,9})(?:-(\d))?(?!\d)", text)
            number = "".join(g for g in m.groups() if g) if m else ""
            if len(number) in (8, 9) and not employee_id and israeli_id_valid(number):
                employee_id = number.zfill(9)
            if not employee_id:
                employee_id = self._id_below_header(page.get("words", []))
        if not tax_file:
            for page in pages:
                for w in page.get("words", []):
                    if re.fullmatch(r"9\d{8}", w["text"]):
                        tax_file = w["text"]
                        break
        return tax_file, employee_id

    @staticmethod
    def extract_id_hints(pages, tax_file):
        """Every 8-9 digit number that could be the holder's ID. Some forms print it without a
        digit or without a label we know, so the page compares these with the couple's IDs."""
        hints = []
        for page in pages:
            text = page.get("full_text") or ""
            found = re.findall(r"(?<![\d.,/-])\d{8,9}(?![\d,/-]|\.\d)", text)
            found += ["".join(m) for m in re.findall(r"(?<![\d.,/-])(\d{7,8})-(\d)(?![\d,/-])", text)]
            found += ["".join(m.split()) for m in re.findall(r"(?<![\d.,/-])(?<!\d )\d(?: \d){7,8}(?! ?\d)", text)]
            hints += [h for h in found if h != tax_file and h not in hints]
        return hints

    def _id_below_header(self, words):
        """Table layout: the ID is printed under its "זהות" header, not beside it.
        The leading zero may be missing, so 8 digits are accepted too."""
        for header in words:
            if header["text"].strip(":") not in ("זהות", "ת.ז", "ת.ז.", 'ת"ז'):
                continue
            below = [w for w in words
                     if re.fullmatch(r"\d{8,9}", w["text"]) and israeli_id_valid(w["text"])
                     and 0 < _center_y(w) - _center_y(header) <= HEADER_GAP
                     and _h_distance(header, w) <= 60]
            if below:
                best = min(below, key=lambda w: (_center_y(w), _h_distance(header, w)))
                return best["text"].zfill(9)
        return ""

    def _name_below_header(self, words):
        """Table layout: "שם המעביד | מס' תיק ניכויים" with the values one row below."""
        for title in words:
            if title["text"] not in EMPLOYER_WORDS:
                continue
            row = sorted((w for w in words if _same_line(title, w)), key=lambda w: -w["bbox"][2])
            i = next(k for k, w in enumerate(row) if w is title)
            before = [w["text"] for w in row[:i]]
            while before and before[-1] in ("של", "מלא"):   # "שם מלא של המעסיק"
                before.pop()
            if not before or before[-1] != "שם" or i + 1 == len(row):
                continue
            next_header = row[i + 1]
            if next_header["text"].strip(":") not in HEADER_WORDS:
                continue
            below = [w for w in words if not _same_line(title, w)
                     and 0 < _center_y(w) - _center_y(title) <= HEADER_GAP
                     and w["bbox"][2] > next_header["bbox"][2] and not re.search(r"\d{6,}", w["text"])]
            if below:
                first = min(below, key=_center_y)
                line = sorted((w for w in below if _same_line(first, w)), key=lambda w: -w["bbox"][2])
                if line[0]["text"] == "שם":   # the next header row: the cell is empty
                    continue
                return " ".join(w["text"] for w in line)
        return ""

    def extract_employee_name(self, pages):
        """Table layout: "שם פרטי | שם משפחה | מספר זהות" with the values one row below."""
        for page in pages:
            words = page.get("words", [])
            for title in words:
                if title["text"].strip(":") != "פרטי":
                    continue
                row = sorted((w for w in words if _same_line(title, w)), key=lambda w: -w["bbox"][2])
                texts = [w["text"].strip(":") for w in row]
                i = next(k for k, w in enumerate(row) if w is title)
                if texts[i - 1:i + 3] != ["שם", "פרטי", "שם", "משפחה"] or i + 3 >= len(row):
                    continue
                edges = [row[i - 1]["bbox"][2] + 10, row[i + 1]["bbox"][2], row[i + 3]["bbox"][2]]
                below = sorted((w for w in words if not _same_line(title, w)
                                and 0 < _center_y(w) - _center_y(title) <= HEADER_GAP), key=_center_y)
                for first in below:      # the first line that fills both columns
                    line = sorted((w for w in below if _same_line(first, w)), key=lambda w: -w["bbox"][2])
                    cells = [" ".join(w["text"] for w in line if left < w["bbox"][2] <= right and not re.search(r"\d", w["text"]))
                             for right, left in zip(edges, edges[1:])]
                    if all(cells):
                        return tuple(cells)
        return "", ""

    def extract_employer_name(self, pages):
        for page in pages:
            name = self._name_below_header(page.get("words", []))
            if name:
                return name
        # "המעביד" alone also appears in titles and contribution rows
        # ("פרטי המעביד", "הפרשות המעביד"), so without "שם" a colon is required
        for pattern in (r"שם ה?(?:מעביד|מעסיק)\s*:?\s*(.+)", r"(?<![א-ת])ה?(?:מעביד|מעסיק)\s*:\s*(.+)"):
            for line in text_lines(pages):
                m = re.search(pattern, line)
                name = clean_name(m.group(1)) if m else ""
                if name and name.split()[0] not in HEADER_WORDS:
                    return name
        for line in text_lines(pages):      # "חברה: 123 <name> טופס 106 ..."
            m = re.match(r"\s*חברה\s*:\s*(?:\d{1,5}\s+)?(.+?)(?:\s+טופס\s.*)?$", line)
            if m and clean_name(m.group(1)):
                return clean_name(m.group(1))
        return company_name(pages)

    @staticmethod
    def warn_unread_codes(result, words, layout, pages):
        """A code with no amount is an empty cell, or an amount that was not read. Only a text PDF of a known
        layout tells which, so in all other cases the user is told what to look at."""
        if layout and not any(p.get("ocr") for p in pages):
            return
        printed = dict.fromkeys(key_of(w) for ws in words for w in ws if is_code(w))
        missing = [k for k in printed if k and k not in result.fields and k not in ("taxable_income", "tax_withheld")]
        if missing:
            names = ", ".join(f"{FIELDS_106[k]['he']} (קוד {'/'.join(FIELDS_106[k]['codes'])})" for k in missing)
            result.warnings.append(f"השורות האלה מודפסות בטופס, אבל לא נקרא בהן סכום: {names}. אם כתוב בהן סכום, צריך למלא אותו ידנית")

    def validate(self, result: EmployerYear):
        income = result.amount("taxable_income")
        tax = result.amount("tax_withheld")
        if income and result.amount("insured_income") > income * Decimal("1.5"):
            result.warnings.append("ההכנסה (קוד 158/172) נמוכה בהרבה מההכנסה המבוטחת, וייתכן שאחד מהסכומים לא נקרא נכון. כדאי להשוות אותם לטופס")
        if income and tax and tax > income * Decimal("0.5"):
            result.warnings.append("המס שנוכה גבוה מ-50% מההכנסה — כדאי לבדוק את הערכים")
        if income and income > Decimal(5_000_000):
            result.warnings.append("הכנסה גבוהה במיוחד — ייתכן שזוהה מספר שגוי")


# ---- issuer modules ----------------------------------------------------------
# Signatures below are placeholders until checked against real (anonymized)
# samples from each company. They only tag the issuer for now; layout-specific
# extraction is added per issuer when generic extraction is not accurate enough.

class OketzForm106Parser(GenericForm106Parser):
    issuer = "oketz"
    signatures = (VENDOR_NAMES["oketz"],)


class HilanForm106Parser(GenericForm106Parser):
    issuer = "hilan"
    signatures = (VENDOR_NAMES["hilan"],)


class MalamTeamForm106Parser(GenericForm106Parser):
    issuer = "malam_team"
    signatures = (VENDOR_NAMES["malam_team"],)


class MichpalForm106Parser(GenericForm106Parser):
    issuer = "michpal"
    signatures = (VENDOR_NAMES["michpal"],)


class SynelForm106Parser(GenericForm106Parser):
    issuer = "synel"
    signatures = (VENDOR_NAMES["synel"],)


ISSUER_PARSERS = [HilanForm106Parser(), OketzForm106Parser(), MalamTeamForm106Parser(),
                  MichpalForm106Parser(), SynelForm106Parser()]
GENERIC = GenericForm106Parser()


def pick_parser(pages) -> GenericForm106Parser:
    scored = [(p.detect(pages), p) for p in ISSUER_PARSERS]
    score, parser = max(scored, key=lambda x: x[0]) if scored else (0, GENERIC)
    return parser if score >= 0.5 else GENERIC


def _is_form_135(page):
    """A file may hold Form 135 beside the Form 106; its boxes have the same codes."""
    text = page.get("full_text") or ""
    return bool(re.search(r"דין וחשבון|הצהרה על ההכנסות", text) and re.search(r"(?<!\d)135(?!\d)", text))


def form_106_pages(pages):
    return [p for p in pages if not _is_form_135(p)] or pages


def parse_form_106(pages, source_file) -> EmployerYear:
    pages = form_106_pages(pages)
    for page in pages:
        if page.get("picture"):      # a scan: digits are read again, closely
            reread_numbers_on_page(page)
            page["picture"] = None
    return pick_parser(pages).parse(pages, source_file)
