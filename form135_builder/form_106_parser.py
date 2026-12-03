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
from .models import EmployerYear, ExtractedField

CODE_TOKEN_RE = re.compile(r"^\(?(\d{3})(?:/(\d{3}))?\)?$")
YEAR_RE = re.compile(r"^(20[1-3]\d)$")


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
        result.tax_year = self.extract_year(pages)
        result.employer_tax_file, result.employee_id = self.extract_ids(pages)
        result.employer_name = self.extract_employer_name(pages)
        result.fields = self.extract_fields(pages, source_file, result)
        if "taxable_income" not in result.fields:
            result.warnings.append("לא נמצאה הכנסה חייבת (קוד 158/172)")
        if "tax_withheld" not in result.fields:
            result.warnings.append("לא נמצא מס שנוכה (קוד 042)")
        if result.tax_year is None:
            result.warnings.append("לא זוהתה שנת המס")
        self.validate(result)
        return result

    # ---- pieces (override per issuer as needed) -----------------------------
    def extract_fields(self, pages, source_file, result) -> dict:
        fields = {}
        exclude = {str(result.tax_year)} if result.tax_year else set()
        for page in pages:
            words = page.get("words", [])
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
        return fields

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
            for m in re.finditer(r"(?:לשנת המס|שנת המס|לשנת|שנת)\s*:?\s*(20[1-3]\d)", text):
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
            m = re.search(r"(?:מספר זהות|מס'? זהות|ת\.?ז\.?|זהות)\D{0,20}(\d{9})", text)
            if m and not employee_id and israeli_id_valid(m.group(1)):
                employee_id = m.group(1)
        if not tax_file:
            for page in pages:
                for w in page.get("words", []):
                    if re.fullmatch(r"9\d{8}", w["text"]):
                        tax_file = w["text"]
                        break
        return tax_file, employee_id

    def extract_employer_name(self, pages):
        for page in pages:
            for line in (page.get("full_text") or "").splitlines():
                m = re.search(r"(?:שם המעביד|שם המעסיק|שם מעביד|המעביד|המעסיק)\s*:?\s*(.+)", line)
                if m:
                    name = re.sub(r"\d{6,}", "", m.group(1)).strip(" :-")
                    if name:
                        return name
        return ""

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
