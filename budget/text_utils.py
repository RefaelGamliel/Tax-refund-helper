import re

_NIQQUD = re.compile(r"[\u0591-\u05C7]")
_FINAL = str.maketrans("ךםןףץ", "כמנפצ")
_PUNCT = re.compile(r"[\"'`׳״.,:;!?()\[\]{}<>|/\\*_+=~-]+")

# 12.90 / 1,234.50 / 12,90 / ₪12.90 / -3.00 / 3.00-
AMOUNT_RE = re.compile(r"(?<![\d.,])(-?)(\d{1,3}(?:,\d{3})+|\d+)[.,](\d{2})(-?)(?![\d])")
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)")
ISO_DATE_RE = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")


def normalize(text: str) -> str:
    """Lowercase, strip niqqud/punctuation, unify final letters → for matching only."""
    t = _NIQQUD.sub("", text or "").lower().translate(_FINAL)
    t = _PUNCT.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def find_amounts(line: str):
    """Return [(value, start, end)] of money-looking numbers (must have 2 decimals)."""
    out = []
    for m in AMOUNT_RE.finditer(line):
        value = float(m.group(2).replace(",", "") + "." + m.group(3))
        if m.group(1) or m.group(4):
            value = -value
        out.append((value, m.start(), m.end()))
    return out


def find_date(text: str) -> str:
    m = ISO_DATE_RE.search(text)
    if m:
        return m.group(0)
    for m in DATE_RE.finditer(text):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        y = int(y) + (2000 if len(y) == 2 else 0)
        if 1 <= d <= 31 and 1 <= mo <= 12 and 2000 <= y <= 2100:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return ""
