"""Turn receipt text (OCR, PDF, a pasted message or a web receipt) into a Receipt.

Heuristics, tuned for Israeli receipts:
  * an item line = some letters + a money amount (2 decimals)
  * lines with totals/VAT/payment words are not items (but the total is read from them)
  * "הנחה"/"מבצע" lines reduce the previous item
  * "2 X 5.90 11.80"  → quantity 2, unit 5.90, line total 11.80
"""
from __future__ import annotations

import re

from .models import LineItem, Receipt
from .text_utils import find_amounts, find_date, normalize

TOTAL_WORDS = ["סהכ לתשלום", "לתשלום", "סה כ", "סהכ", "total", "סך הכל", "סכום כולל", "סך הכול"]
SKIP_WORDS = TOTAL_WORDS + [
    "מעמ", "מע מ", "vat", "עודף", "מזומן", "אשראי", "ויזה", "visa", "מאסטרקארד", "mastercard",
    "ישראכרט", "אמריקן", "דיינרס", "כרטיס", "תשלומים", "אסמכתא", "מספר עסקה", "מסוף", "שובר",
    "יתרה", "ביט", "פייבוקס", "שולם", "חייב במעמ", "פטור ממעמ", "לפני מעמ", "עיגול", "נקודות",
    "מספר פריטים", "כמות פריטים", "סה כ פריטים", "subtotal", "ביניים", "קופה", "קופאי", "תאריך",
    "שעה", "טלפון", "טל ", "פקס", "עוסק מורשה", "ח פ", "חפ", "עמ ", "כתובת", "סניף", "קבלה מס",
    "חשבונית מס", "מספר חשבונית", "לקוח", "חבר מועדון",
]
DISCOUNT_WORDS = ["הנחה", "מבצע", "הטבה", "קופון", "discount"]
PAYMENT_WORDS = {"אשראי": "אשראי", "ויזה": "אשראי", "visa": "אשראי", "מאסטרקארד": "אשראי",
                 "ישראכרט": "אשראי", "מזומן": "מזומן", "ביט": "ביט", "פייבוקס": "פייבוקס", "צק": "צ'ק"}
HEADER_SKIP = ["חשבונית", "קבלה", "invoice", "receipt", "עוסק", "ח.פ", "ח פ", "טלפון", "טל", "כתובת",
               "תאריך", "שעה", "עותק", "מקור", "www", "http", "בע\"מ"]
BUSINESS_ID_RE = re.compile(r"(?:עוסק מורשה|ע\.?מ\.?|ח\.?פ\.?|מס'? עוסק)\D{0,5}(\d{8,9})")
QTY_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[xX×*]\s*(\d+[.,]\d{2})")
LONG_NUMBER_RE = re.compile(r"\b\d{6,}\b")      # barcodes / catalog numbers
LETTER_RE = re.compile(r"[A-Za-z\u05D0-\u05EA]")


def _has(words, line_norm):
    padded = f" {line_norm} "
    return any(f" {normalize(w)} " in padded or (len(normalize(w)) > 3 and normalize(w) in line_norm)
               for w in words)


def _clean_description(line: str, spans) -> str:
    out, last = [], 0
    for _, s, e in spans:
        out.append(line[last:s])
        last = e
    out.append(line[last:])
    text = "".join(out)
    text = QTY_RE.sub(" ", text)
    text = re.sub(r"(?<!\S)\d*(?:[.,]\d+)?\s*[xX×*](?!\S)", " ", text)   # leftover "2 X"
    text = LONG_NUMBER_RE.sub(" ", text)
    text = re.sub(r"[₪]|ש\"ח|שח\b|nis\b", " ", text, flags=re.I)
    text = re.sub(r"(?<!\S)\d+(?:[.,]\d+)?(?!\S)", " ", text)   # stray quantities/weights
    return re.sub(r"\s+", " ", text).strip(" -:*.\t")


def _merchant(lines):
    for line in lines[:8]:
        n = normalize(line)
        if len(LETTER_RE.findall(line)) < 2 or find_amounts(line):
            continue
        if any(normalize(w) and normalize(w) in n for w in HEADER_SKIP):
            # "שופרסל בע"מ" is still a merchant: strip the suffix and keep it
            m = re.sub(r"בע\"?מ|בעמ", "", line).strip(" -")
            if "בע" in line and len(LETTER_RE.findall(m)) >= 2:
                return m
            continue
        return line.strip()
    return ""


def parse_receipt_text(text: str, source: str = "text") -> Receipt:
    lines = [l.strip() for l in (text or "").replace("\r", "").split("\n")]
    lines = [l for l in lines if l]
    r = Receipt(source=source, raw_text=text or "")
    r.merchant = _merchant(lines)
    r.date = find_date(text or "")
    m = BUSINESS_ID_RE.search(text or "")
    r.business_id = m.group(1) if m else ""

    totals = []   # (priority, value)
    for line in lines:
        n = normalize(line)
        amounts = find_amounts(line)
        for word, method in PAYMENT_WORDS.items():
            if f" {word} " in f" {n} " and not r.payment_method:
                r.payment_method = method
        if not amounts:
            continue
        if _has(TOTAL_WORDS, n):
            prio = 2 if "לתשלום" in n else 1
            totals.append((prio, max(a[0] for a in amounts)))
            continue
        if _has(DISCOUNT_WORDS, n):
            value = -abs(min(amounts, key=lambda a: a[0])[0]) if any(a[0] < 0 for a in amounts) else -abs(amounts[-1][0])
            if r.items:
                prev = r.items[-1]
                prev.amount = round(prev.amount + value, 2)
                prev.discount = round(prev.discount - value, 2)
            continue
        if _has(SKIP_WORDS, n) or not LETTER_RE.search(line):
            continue
        desc = _clean_description(line, amounts)
        if len(LETTER_RE.findall(desc)) < 2:
            continue
        qty, unit = 1.0, None
        q = QTY_RE.search(line)
        if q:
            qty = float(q.group(1).replace(",", "."))
            unit = float(q.group(2).replace(",", "."))
        values = [a[0] for a in amounts]
        amount = max(values, key=abs)
        if q and len(values) == 1:          # only "2 X 5.90" without a line total
            amount = round(qty * unit, 2)
        r.items.append(LineItem(description=desc, amount=round(amount, 2), quantity=qty,
                                unit_price=unit, raw_line=line))

    if totals:
        r.total = max(totals)[1]
    _check(r)
    return r


def _check(r: Receipt):
    if not r.items:
        r.warnings.append("לא זוהו פריטים — אפשר להוסיף ידנית")
    if r.total is not None and r.items and abs(r.items_total - r.total) > 1.0:
        r.warnings.append(f"סכום הפריטים ({r.items_total:.2f}) שונה מהסה\"כ בקבלה ({r.total:.2f}) — כדאי לבדוק")
    if not r.date:
        r.warnings.append("לא זוהה תאריך")


# ---- short free-text messages: "הוצאתי 120 על דלק", "50 ש"ח מתנה לאבא", "קיבלתי משכורת 9000" ----
MSG_AMOUNT_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(?:₪|ש\"?ח|שקל(?:ים)?|nis)?(?![\d])", re.I)
INCOME_WORDS = ["קיבלתי", "נכנס", "נכנסו", "הכנסה", "משכורת", "החזר", "זיכוי", "קצבה", "מענק"]
FILLER = re.compile(r"\b(הוצאתי|הוציאו|הוצאנו|שילמתי|שילמנו|קניתי|קנינו|עלה|עלתה|עלו|קיבלתי|נכנסו|נכנס|"
                    r"היום|אתמול|בערך|סך|של|ב|על|עבור|ל)\b")


def parse_quick_message(text: str, date_default: str = "") -> Receipt | None:
    """Parse a short chat-style expense note. Returns None if no amount was found."""
    t = (text or "").strip()
    m = None
    for cand in MSG_AMOUNT_RE.finditer(t):
        if find_date(cand.group(0)):
            continue
        m = cand
        break
    if not m:
        return None
    amount = float(m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else ""))
    rest = (t[:m.start()] + " " + t[m.end():])
    rest = re.sub(r"(?:^|\s)[בל]-?(?=\s|$)", " ", rest)
    desc = FILLER.sub(" ", rest)
    desc = re.sub(r"\s+", " ", desc.replace("-", " ")).strip(" ,.:")
    kind = "income" if _has(INCOME_WORDS, normalize(t)) else "expense"
    r = Receipt(source="message", raw_text=t, kind=kind, date=find_date(t) or date_default,
                total=amount, items=[LineItem(description=desc or t, amount=amount, raw_line=t)])
    return r
