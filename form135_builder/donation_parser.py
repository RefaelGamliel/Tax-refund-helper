# form135_builder/donation_parser.py
# Extracts amount / date / institution from a donation receipt (section 46).
import re
from decimal import Decimal

from orchestrator.base_parser import BaseParser

from .amounts import is_id_like, parse_amount
from .form_106_parser import GenericForm106Parser
from .models import DonationReceipt
from .org_names import institution_name, printed_lines

DATE_RE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2}|\d{2})\b")
AMOUNT_LABEL_RE = re.compile(r"(?:סכום(?: התרומה)?|סה\"?כ|סה״כ|על סך|בסך|סך)\s*:?\s*₪?\s*([\d,]+(?:\.\d{1,2})?)")
CURRENCY_RE = re.compile(r"(?:₪\s*([\d,]+(?:\.\d{1,2})?))|(?:([\d,]+(?:\.\d{1,2})?)\s*(?:₪|ש\"ח|ש״ח))")
INSTITUTION_NUM_RE = re.compile(r"(?:עמותה|מלכ\"ר|מלכ״ר|מוסד|ע\.ר\.?|ח\.צ\.?)\D{0,25}(5\d{8})")
SECTION_46_RE = re.compile(r"(?:סעיף|לסעיף|ס')\s*46")


class DonationParser(BaseParser):
    def parse(self, pages, source_file) -> DonationReceipt:
        text = "\n".join(p.get("full_text") or "" for p in pages)
        r = DonationReceipt(source_file=source_file)
        r.section_46_mentioned = bool(SECTION_46_RE.search(text))

        amount, confidence = self._find_amount(text, pages)
        r.amount, r.confidence = amount, confidence

        m = DATE_RE.search(text)
        if m:
            d, mo, y = m.groups()
            y = int(y) + 2000 if len(y) == 2 else int(y)
            r.date = f"{int(d):02d}/{int(mo):02d}/{y}"
            r.tax_year = y

        m = INSTITUTION_NUM_RE.search(text)
        if m:
            r.institution_number = m.group(1)
        else:
            m = re.search(r"\b(58\d{7})\b", text)  # amutot numbers usually start with 58
            if m:
                r.institution_number = m.group(1)

        r.institution_name = institution_name(pages, r.institution_number)
        # Receipts have no common layout, so the page looks for the couple's names in every line
        lines = (re.sub(r"[\d\u200e\u200f\u202a-\u202e]+", " ", line).strip() for line in text.splitlines() + printed_lines(pages))
        r.name_lines = list(dict.fromkeys(line for line in lines if re.search(r"[^\W_]{2,}\W+[^\W_]{2,}", line)))
        r.id_hints = GenericForm106Parser.extract_id_hints(pages, r.institution_number)

        if r.amount is None:
            r.warnings.append("לא זוהה סכום התרומה — יש להזין ידנית")
        if not r.section_46_mentioned:
            r.warnings.append("לא נמצא אזכור לסעיף 46 בקבלה — הזיכוי מותנה באישור לפי סעיף 46")
        if r.date is None:
            r.warnings.append("לא זוהה תאריך")
        return r

    def _find_amount(self, text, pages):
        labelled = [parse_amount(m.group(1)) for m in AMOUNT_LABEL_RE.finditer(text)]
        labelled = [a for a in labelled if a]
        if labelled:
            return max(labelled), 0.8
        currency = [parse_amount(a or b) for a, b in CURRENCY_RE.findall(text)]
        currency = [a for a in currency if a]
        if currency:
            return max(currency), 0.6
        # Fallback: largest number that looks like money (has decimals or thousands separator)
        loose = []
        for p in pages:
            for w in p.get("words", []):
                t = w["text"]
                if is_id_like(t) or not re.search(r"[,.]", t):
                    continue
                v = parse_amount(t)
                if v and v < Decimal(10_000_000):
                    loose.append(v)
        if loose:
            return max(loose), 0.3
        return None, 0.0


def parse_donation(pages, source_file) -> DonationReceipt:
    return DonationParser().parse(pages, source_file)
