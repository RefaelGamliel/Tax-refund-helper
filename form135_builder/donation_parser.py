# form135_builder/donation_parser.py
# Extracts amount / date / institution from a donation receipt (section 46).
import re
from collections import Counter
from datetime import date

from orchestrator.base_parser import BaseParser

from .amounts import parse_amount
from .form_106_parser import GenericForm106Parser
from .models import DonationReceipt
from . import registry
from .org_names import find_institution, printed_lines, text_lines

DATE_RE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2}|\d{2})\b")
AMOUNT_LABEL_RE = re.compile(r"סכום|ס[הח][\"'״׳]{1,2}כ|סך|בסך")
# A plain number of seven digits or more is an ID, a phone or a receipt number, never an amount
MONEY_RE = re.compile(r"(?<![\d.,/:-])((?:\d{1,3}(?:,\d{3})+|\d{1,6})(?:\.\d{1,2})?)(?!\d|[.,/:-]\d|\s?%)")
CURRENCY = r"(?:₪|ש[\"'״׳]{1,2}ח)"
DISTORTED_RE = re.compile(r"\d{1,6}[.,]\d{3,}")     # 180.00 that a scan turned into 180.0010
INSTITUTION_NUM_RE = re.compile(r"(?:עמותה|מלכ\"ר|מלכ״ר|מוסד|ע\.ר\.?|ח\.צ\.?)\D{0,25}(5\d-?\d{3}-?\d{3}-?\d)(?!\d)")
SECTION_46_RE = re.compile(r"(?:סעיף|לסעיף|ס')\s*46")


class DonationParser(BaseParser):
    def parse(self, pages, source_file) -> DonationReceipt:
        text = "\n".join(p.get("full_text") or "" for p in pages)
        r = DonationReceipt(source_file=source_file)
        r.section_46_mentioned = bool(SECTION_46_RE.search(text))

        amount, confidence = self._find_amount(text, pages)
        r.amount, r.confidence = amount, confidence

        for m in DATE_RE.finditer(text):
            d, mo, y = m.groups()
            y = int(y) + 2000 if len(y) == 2 else int(y)
            if not (1 <= int(d) <= 31 and 1 <= int(mo) <= 12 and y <= date.today().year + 1):
                continue
            r.date = f"{int(d):02d}/{int(mo):02d}/{y}"
            r.tax_year = y
            break

        r.institution_number = self._find_institution_number(text)
        r.institution_name, r.name_source = find_institution(pages, r.institution_number)
        # Receipts have no common layout, so the page looks for the couple's names in every line
        lines = (re.sub(r"[\d\u200e\u200f\u202a-\u202e]+", " ", line).strip() for line in text.splitlines() + printed_lines(pages))
        r.name_lines = list(dict.fromkeys(line for line in lines if re.search(r"[^\W_]{2,}\W+[^\W_]{2,}", line)))
        r.id_hints = GenericForm106Parser.extract_id_hints(pages, r.institution_number)

        if r.amount is None:
            r.warnings.append("לא זוהה סכום התרומה — יש להזין ידנית")
        elif r.confidence < 0.5:
            r.warnings.append("הסכום לא נקרא בוודאות. כדאי לפתוח את הקבלה ולהשוות.")
        if not r.section_46_mentioned:
            r.warnings.append("לא נמצא אזכור לסעיף 46 בקבלה — הזיכוי מותנה באישור לפי סעיף 46")
        if r.date is None:
            r.warnings.append("לא זוהה תאריך")
        return r

    @staticmethod
    def _find_institution_number(text) -> str:
        labelled = [re.sub(r"\D", "", n) for n in INSTITUTION_NUM_RE.findall(text)]
        # numbers of non-profits usually start with 58
        others = [re.sub(r"\D", "", n) for n in re.findall(r"(?<![\d-])(5[1268]-?\d{3}-?\d{3}-?\d)(?![\d-])", text)]
        others.sort(key=lambda n: not n.startswith("58"))
        for number in labelled + others:
            if registry.official_name(number):
                return number
        return next(iter(labelled + [n for n in others if n.startswith("58")]), "")

    def _find_amount(self, text, pages):
        """(amount, confidence), by the way the amounts are printed. The largest one of the best kind is the total."""
        scanned = any(p.get("ocr") for p in pages)
        kinds = {}
        printed = Counter()
        for line in text_lines(pages):
            label = AMOUNT_LABEL_RE.search(line)
            for n, m in enumerate(MONEY_RE.finditer(line, label.end() if label else 0)):
                self._add(kinds, printed, line, m, bool(label), n == 0, scanned)
            for m in MONEY_RE.finditer(line[:label.start()] if label else ""):
                self._add(kinds, printed, line, m, False, False, scanned)
        for kind, confidence in (("labelled money", 0.8), ("money with currency", 0.6)):
            if kinds.get(kind):
                best = max(kinds[kind])
                return best, 0.8 if printed[best] > 1 else confidence
        repeated = [a for a in kinds.get("money", []) if printed[a] > 1]
        if repeated:
            return max(repeated), 0.6
        if scanned:
            again = self._reread_amount(pages)
            if again:
                return again, 0.4
        if scanned and kinds.get("money"):
            return max(kinds["money"]), 0.3
        for kind, confidence in (("labelled number", 0.6), ("number with currency", 0.6), ("doubtful number", 0.4), ("money", 0.3)):
            if kinds.get(kind):
                best = max(kinds[kind])
                # a scan may drop the decimal point: 180.00 becomes 18000
                return best, 0.3 if scanned and best >= 1000 and printed[best] == 1 else confidence
        return None, 0.0

    @staticmethod
    def _add(kinds, printed, line, m, labelled, first, scanned):
        amount = parse_amount(m.group(1))
        if not amount:
            return
        decimals = "." in m.group(1)
        currency = bool(re.match(rf"\s*{CURRENCY}", line[m.end():]) or re.search(rf"{CURRENCY}\s*$", line[:m.start()]))
        if labelled and (decimals or (currency and first)):
            kind = "labelled money"
        elif re.search(r"\.\d\d$", m.group(1)):
            kind = "money with currency" if currency else "money"
        elif currency and not (scanned and amount < 10):       # a stain beside the ₪ is often read as a digit
            kind = "number with currency"
        elif labelled and first and amount >= 10 and not 2000 <= amount <= 2039:
            # in a scan, a plain number beside a label other than the total may be handwriting
            kind = "doubtful number" if scanned and not re.search(r"ס[הח][\"'״׳]{1,2}כ", line[:m.start()]) else "labelled number"
        else:
            return
        printed[amount] += 1
        kinds.setdefault(kind, []).append(amount)

    @staticmethod
    def _reread_amount(pages):
        """A scanned amount that came out distorted: read that spot again, closer."""
        for page in pages:
            words = page.get("words", [])
            for w in words:
                if not DISTORTED_RE.fullmatch(w["text"].strip("₪:;()")):
                    continue
                x0, top, x1, bottom = w["bbox"]
                if not any(re.search(CURRENCY, o["text"]) and o["bbox"][1] < bottom and top < o["bbox"][3] for o in words):
                    continue
                whole = re.split(r"[.,]", w["text"].strip("₪:;()"))[0]
                pad = (bottom - top) * 0.4
                readings = page["reread"]((x0 - pad, top - pad, x1 + pad, bottom + pad)) if page.get("reread") else []
                votes = Counter(n for text in readings for n in re.findall(r"(?<![\d.])\d{1,6}\.\d\d(?!\d)", text)
                                if n.split(".")[0] == whole)
                number = votes.most_common(1)[0][0] if votes else re.match(r"\d+[.,]\d\d", w["text"].strip("₪:;()")).group(0)
                amount = parse_amount(number.replace(",", "."))
                if amount:
                    return amount
        return None


def parse_donation(pages, source_file) -> DonationReceipt:
    return DonationParser().parse(pages, source_file)


def parse_donations(pages, source_file) -> list:
    """One file may hold many receipts scanned together. Every page with an amount and a date of its own,
    or a scanned page with a letterhead, starts a receipt."""
    if len(pages) < 2:
        return [parse_donation(pages, source_file)]
    groups = []
    for page in pages:
        r = parse_donation([page], source_file)
        own = r.amount is not None and r.confidence >= 0.4 and r.date and (r.institution_number or r.section_46_mentioned)
        # a letterhead with an amount written by hand: a receipt too, whose amount the user has to type
        own = own or (page.get("ocr") and r.institution_number)
        if own or not groups:
            groups.append([page])
        else:
            groups[-1].append(page)
    receipts, copies = [], []
    for group in groups:
        r = parse_donation(group, source_file)
        r.pages = [p["page_num"] for p in group]
        same = [x for x in receipts if (x.amount, x.date, x.institution_number) == (r.amount, r.date, r.institution_number) and r.amount]
        if same:
            copies.append((same[0], r.pages[0]))
        else:
            receipts.append(r)
    for r, page in copies:
        r.warnings.append(f"גם בעמוד {page} מופיעה קבלה עם אותו סכום ותאריך, והיא נספרה פעם אחת. אם אלה שתי תרומות, הוסיפו את השנייה ידנית.")
    return receipts
