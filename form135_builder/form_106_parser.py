# form135_builder/form_106_parser.py
# Form 106 parsing.
#
# GenericForm106Parser finds Form 135 codes printed on the form (e.g. "158/172",
# "042") and takes the amount nearest to each code on the same text line.
#
# Issuer-specific parsers (one per payroll company) subclass it: they add a
# detection signature and can override `extract_fields` when the generic
# approach is not good enough for their layout.
import re
from collections import Counter
from decimal import Decimal

from orchestrator.base_parser import BaseParser

from .amounts import is_id_like, parse_amount
from .codes import CODE_TO_KEY, FIELDS_106
from .layouts_106 import detect_layout, page_scale
from .models import EmployerYear, ExtractedField
from .org_names import clean_name, company_name, text_lines

CODE_TOKEN_RE = re.compile(r"^\(?(\d{3})(?:/(\d{3}))?\)?$")
# A code glued to its amount by the PDF generator: "158/172185,432"
GLUED_RE = re.compile(r"^\(?(\d{3}/\d{3})\)?(\d[\d,]*(?:\.\d{1,2})?-?)$")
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
            out.append({"text": m.group(1), "bbox": [x0, top, cut, bottom]})
            out.append({"text": m.group(2), "bbox": [cut + 2, top, x1 + 2, bottom]})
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
    return out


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
        layout = detect_layout(pages)
        if layout:
            result.layout, result.layout_he = layout.name, layout.name_he
        result.tax_year = self.extract_year(pages)
        result.employer_tax_file, result.employee_id = self.extract_ids(pages)
        result.id_hints = self.extract_id_hints(pages, result.employer_tax_file)
        result.employee_first_name, result.employee_last_name = self.extract_employee_name(pages)
        result.employer_name = self.extract_employer_name(pages)
        if layout:
            result.fields = self.extract_by_layout(layout, pages, source_file, result)
        else:
            result.fields = self.extract_fields(pages, source_file, result)
            result.warnings.append("מבנה הטופס לא מוכר, ולכן הסכומים אותרו בחיפוש כללי. כדאי להשוות אותם לטופס")
        if "taxable_income" not in result.fields:
            result.warnings.append("לא נמצאה הכנסה חייבת (קוד 158/172)")
        if "tax_withheld" not in result.fields:
            result.warnings.append("לא נמצא מס שנוכה (קוד 042)")
        if result.tax_year is None:
            result.warnings.append("לא זוהתה שנת המס")
        self.validate(result)
        return result

    def extract_by_layout(self, layout, pages, source_file, result) -> dict:
        """Read each field from its code's row and the layout's amount column."""
        fields = {}
        for page, in_column in zip(pages, layout.amount_columns(pages)):
            words = normalize_words(page.get("words", []))
            tolerance = layout.row_tolerance * page_scale(page)
            for w in words:
                m = CODE_TOKEN_RE.match(w["text"])
                if not m or in_column(w):
                    continue
                key = next((CODE_TO_KEY[c] for c in m.groups() if c in CODE_TO_KEY), None)
                if not key:
                    continue
                cells = [(abs(_center_y(o) - _center_y(w)), o["text"]) for o in words
                         if in_column(o) and not is_id_like(o["text"]) and parse_amount(o["text"]) is not None]
                cells = [c for c in cells if c[0] <= tolerance]
                if not cells:
                    continue
                text = min(cells)[1]
                value = parse_amount(text)
                code_label = "/".join(FIELDS_106[key]["codes"])
                if key in fields:
                    if fields[key].value != value:
                        result.warnings.append(
                            f"קוד {code_label}: נמצאו כמה ערכים ({fields[key].value}, {value}); נלקח הראשון")
                    continue
                fields[key] = ExtractedField(key=key, value=value, source_file=source_file,
                                             source_label=f"קוד {code_label} → {text}", confidence=0.9)
        return fields

    # ---- pieces (override per issuer as needed) -----------------------------
    def extract_fields(self, pages, source_file, result) -> dict:
        fields = {}
        exclude = {str(result.tax_year)} if result.tax_year else set()
        for page in pages:
            words = normalize_words(page.get("words", []))
            for w in words:
                m = CODE_TOKEN_RE.match(w["text"])
                if not m:
                    continue
                codes = [c for c in m.groups() if c]
                key = next((CODE_TO_KEY[c] for c in codes if c in CODE_TO_KEY), None)
                if not key:
                    continue
                value, label = self._nearest_amount(w, words, exclude)
                if value is None:
                    continue
                code_label = "/".join(FIELDS_106[key]["codes"])
                if key in fields and fields[key].value != value:
                    result.warnings.append(
                        f"קוד {code_label}: נמצאו כמה ערכים ({fields[key].value}, {value}); נלקח הראשון")
                    continue
                fields.setdefault(key, ExtractedField(
                    key=key, value=value, source_file=source_file,
                    source_label=f"קוד {code_label} → {label}",
                    confidence=0.7))
        self._line_fallback(pages, source_file, fields, exclude)
        return fields

    def _line_fallback(self, pages, source_file, fields, exclude):
        """For codes not found via word positions, scan the plain text lines."""
        for page in pages:
            for line in (page.get("full_text") or "").splitlines():
                if not re.search(r"[\u0590-\u05ff]", line):
                    continue   # a code row always carries a Hebrew label
                for m in LINE_CODE_RE.finditer(line):
                    codes = [c for c in m.groups() if c]
                    key = next((CODE_TO_KEY[c] for c in codes if c in CODE_TO_KEY), None)
                    if not key or key in fields:
                        continue
                    # a lone 3-digit number is only a code if the line has no "/" pair
                    # elsewhere and a real amount next to it
                    best = None
                    for a in LINE_AMOUNT_RE.finditer(line):
                        if a.start() < m.end() and a.end() > m.start():
                            continue
                        tok = a.group(0)
                        if tok in exclude or is_id_like(tok):
                            continue
                        value = parse_amount(tok)
                        if value is None:
                            continue
                        d = a.start() - m.end() if a.start() >= m.end() else m.start() - a.end()
                        if best is None or d < best[0]:
                            best = (d, value, tok)
                    if best:
                        code_label = "/".join(FIELDS_106[key]["codes"])
                        fields[key] = ExtractedField(
                            key=key, value=best[1], source_file=source_file,
                            source_label=f"קוד {code_label} → {best[2]} (לפי שורת טקסט)",
                            confidence=0.5)

    def _nearest_amount(self, code_word, words, exclude):
        best = None
        for other in words:
            if other is code_word or not _same_line(code_word, other):
                continue
            t = other["text"]
            if CODE_TOKEN_RE.match(t) and t.strip("()").split("/")[0] in CODE_TO_KEY:
                continue
            if is_id_like(t) or t in exclude:
                continue
            value = parse_amount(t)
            if value is None:
                continue
            d = _h_distance(code_word, other)
            if best is None or d < best[0]:
                best = (d, value, t)
        return (best[1], best[2]) if best else (None, "")

    def extract_year(self, pages):
        candidates = Counter()
        for page in pages:
            text = page.get("full_text") or ""
            for m in re.finditer(r"(?:לשנת המס|שנת המס|שנת מס(?:\s*\(1\))?|לשנת|שנת)\s*:?\s*(20[1-3]\d)", text):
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
            m = re.search(r"(?:מספר זהות|מס'? זהות|ת\.?ז\.?|זהות)\D{0,20}(\d{8,9})(?!\d)", text)
            if m and not employee_id and israeli_id_valid(m.group(1)):
                employee_id = m.group(1).zfill(9)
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
        for pattern in (r"שם ה?(?:מעביד|מעסיק)\s*:?\s*(.+)", r"(?:המעביד|המעסיק)\s*:\s*(.+)"):
            for line in text_lines(pages):
                m = re.search(pattern, line)
                name = clean_name(m.group(1)) if m else ""
                if name and name.split()[0] not in HEADER_WORDS:
                    return name
        return company_name(pages)

    def validate(self, result: EmployerYear):
        income = result.amount("taxable_income")
        tax = result.amount("tax_withheld")
        if income and tax and tax > income * Decimal("0.5"):
            result.warnings.append("המס שנוכה גבוה מ-50% מההכנסה — כדאי לבדוק את הערכים")
        if income and income > Decimal(5_000_000):
            result.warnings.append("הכנסה גבוהה במיוחד — ייתכן שזוהה מספר שגוי")


# ---- issuer modules ----------------------------------------------------------
# Signatures below are placeholders until checked against real (anonymized)
# samples from each company. They only tag the issuer for now; layout-specific
# extraction is added per issuer when generic extraction is not accurate enough.

class HilanForm106Parser(GenericForm106Parser):
    issuer = "hilan"
    signatures = (r"חילן", r"[Hh]ilan")


class MalamTeamForm106Parser(GenericForm106Parser):
    issuer = "malam_team"
    signatures = (r"מלם", r"[Mm]alam")


class MichpalForm106Parser(GenericForm106Parser):
    issuer = "michpal"
    signatures = (r"מיכפל", r"[Mm]ichpal")


class SynelForm106Parser(GenericForm106Parser):
    issuer = "synel"
    signatures = (r"סינאל", r"[Ss]ynel")


ISSUER_PARSERS = [HilanForm106Parser(), MalamTeamForm106Parser(),
                  MichpalForm106Parser(), SynelForm106Parser()]
GENERIC = GenericForm106Parser()


def pick_parser(pages) -> GenericForm106Parser:
    scored = [(p.detect(pages), p) for p in ISSUER_PARSERS]
    score, parser = max(scored, key=lambda x: x[0]) if scored else (0, GENERIC)
    return parser if score >= 0.5 else GENERIC


def parse_form_106(pages, source_file) -> EmployerYear:
    return pick_parser(pages).parse(pages, source_file)
