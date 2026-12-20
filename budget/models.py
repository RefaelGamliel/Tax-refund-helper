from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Category:
    id: str                       # stable key, e.g. "groceries"
    name: str                     # display name (Hebrew)
    keywords: list[str] = field(default_factory=list)   # matched against item text
    merchants: list[str] = field(default_factory=list)  # matched against merchant name
    parent: Optional[str] = None  # optional parent category id (sub-categories)
    color: str = "#667085"
    enabled: bool = True
    builtin: bool = False         # came from the defaults (user may still edit it)

    def to_dict(self):
        return asdict(self)


@dataclass
class LineItem:
    description: str
    amount: float                 # line total after discounts (₪)
    quantity: float = 1.0
    unit_price: Optional[float] = None
    discount: float = 0.0         # discount already subtracted from amount (positive number)
    category_id: str = "other"
    confidence: float = 0.0       # 0..1, how sure the classifier is
    reason: str = ""              # why this category was chosen (shown to the user)
    purpose: str = ""             # optional: what the expense was for (overrides receipt purpose)
    raw_line: str = ""
    id: Optional[int] = None

    def to_dict(self):
        return asdict(self)


@dataclass
class Receipt:
    merchant: str = ""
    business_id: str = ""         # עוסק מורשה / ח.פ
    date: str = ""                # ISO yyyy-mm-dd when known
    total: Optional[float] = None # total as printed on the receipt
    items: list[LineItem] = field(default_factory=list)
    kind: str = "expense"         # "expense" or "income" (income enables a monthly balance)
    purpose: str = ""             # what the whole purchase was for ("שבת", "עבודה", ...)
    notes: str = ""
    payment_method: str = ""
    source: str = ""              # "manual" / "text" / "message" / "file:<name>" / "url:<host>"
    raw_text: str = ""
    warnings: list[str] = field(default_factory=list)
    id: Optional[int] = None

    @property
    def items_total(self) -> float:
        return round(sum(i.amount for i in self.items), 2)

    def effective_total(self) -> float:
        return self.total if self.total is not None else self.items_total

    def to_dict(self, include_raw=False):
        d = asdict(self)
        d["items_total"] = self.items_total
        if not include_raw:
            d.pop("raw_text", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Receipt":
        d = dict(d)
        items = [LineItem(**{k: v for k, v in it.items() if k in LineItem.__dataclass_fields__})
                 for it in d.pop("items", [])]
        r = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        r.items = items
        return r
