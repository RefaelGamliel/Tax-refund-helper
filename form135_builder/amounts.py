# form135_builder/amounts.py
import re
from decimal import Decimal, InvalidOperation
from typing import Optional

# 12,345  12,345.67  12345  12345.6  -1,234  (1,234)
# Trailing minus ("1,234-") appears in RTL documents.
AMOUNT_RE = re.compile(r"^\(?-?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?-?\)?$|^\(?-?\d+(?:\.\d{1,2})?-?\)?$")


def parse_amount(token: str) -> Optional[Decimal]:
    """Parse a monetary token; returns None if it isn't one.

    Strips ₪ / ש"ח and surrounding punctuation. Supports thousands separators.
    """
    if token is None:
        return None
    t = token.strip().replace("₪", "").replace('ש"ח', "").replace("ש״ח", "").strip(" :;")
    if not t or not AMOUNT_RE.match(t):
        return None
    negative = t.startswith("(") or t.startswith("-") or t.endswith("-")
    t = t.strip("()").strip("-").replace(",", "")
    try:
        value = Decimal(t)
    except InvalidOperation:
        return None
    return -value if negative else value


def is_id_like(token: str) -> bool:
    """9-digit numbers are IDs / file numbers, not amounts."""
    return bool(re.fullmatch(r"\d{9}", token.strip()))
