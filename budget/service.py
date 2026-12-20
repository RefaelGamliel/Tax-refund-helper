"""BudgetService — the one object a UI, a chat bot or a bigger system talks to."""
from __future__ import annotations

import datetime as dt
import os

from . import analytics
from .categories import OTHER, CategoryBook
from .classifier import ASK_THRESHOLD, KeywordClassifier, classify_receipt
from .models import LineItem, Receipt
from .receipt_parser import parse_quick_message, parse_receipt_text
from .sources import find_urls, text_from_file, text_from_url
from .store import Store


def default_data_dir() -> str:
    return os.environ.get("BUDGET_DATA_DIR") or os.path.join(os.path.expanduser("~"), ".budget_helper")


class BudgetService:
    def __init__(self, data_dir: str | None = None, classifier=None, in_memory=False):
        self.data_dir = None if in_memory else os.path.expanduser(data_dir or default_data_dir())
        self.store = Store(":memory:" if in_memory else os.path.join(self.data_dir, "budget.db"))
        self.categories = CategoryBook(None if in_memory else os.path.join(self.data_dir, "categories.json"))
        self._custom_classifier = classifier

    # ---- classification ----
    @property
    def classifier(self):
        return self._custom_classifier or KeywordClassifier(self.store.rules())

    def classify(self, receipt: Receipt) -> Receipt:
        if receipt.kind == "income":
            for it in receipt.items:
                it.category_id, it.confidence, it.reason = "income", 1.0, "הכנסה"
            return receipt
        return classify_receipt(receipt, self.categories, self.classifier)

    # ---- inputs (analyze = parse + classify, NOT saved; call save() after review) ----
    def analyze_text(self, text: str, source="text") -> Receipt:
        """Receipt text, a forwarded message, or a short note like 'הוצאתי 120 על דלק'."""
        urls = find_urls(text)
        if urls:
            r = self.analyze_url(urls[0])
            if r.items:
                return r
        receipt = parse_receipt_text(text, source=source)
        if not receipt.items or (len(text.splitlines()) <= 2 and len(receipt.items) <= 1):
            quick = parse_quick_message(text, date_default=dt.date.today().isoformat())
            if quick:
                receipt = quick
        return self.classify(receipt)

    def analyze_file(self, path: str, display_name: str | None = None) -> Receipt:
        """PDF or photo of a receipt (photos go through OCR)."""
        text = text_from_file(path)
        r = parse_receipt_text(text, source=f"file:{display_name or os.path.basename(path)}")
        return self.classify(r)

    def analyze_url(self, url: str) -> Receipt:
        """Link to a digital receipt (as sent by SMS/WhatsApp/email)."""
        from urllib.parse import urlparse
        try:
            text = text_from_url(url)
        except Exception as e:
            r = Receipt(source=f"url:{urlparse(url).netloc}")
            r.warnings.append(f"לא ניתן לפתוח את הקישור ({e.__class__.__name__}). אפשר לשמור את הקבלה כ-PDF ולהעלות")
            return r
        r = parse_receipt_text(text, source=f"url:{urlparse(url).netloc}")
        if not r.items:
            r.warnings.append("הדף לא החזיר פריטים (ייתכן שהוא נטען ב-JavaScript). אפשר לשמור כ-PDF/צילום מסך ולהעלות")
        return self.classify(r)

    def manual(self, items: list[dict], merchant="", date="", purpose="", kind="expense", total=None) -> Receipt:
        """Manual entry. Items without category_id are classified automatically."""
        r = Receipt(merchant=merchant, date=date or dt.date.today().isoformat(), purpose=purpose,
                    kind=kind, total=total, source="manual")
        for d in items:
            r.items.append(LineItem(description=d.get("description", ""), amount=float(d.get("amount") or 0),
                                    quantity=float(d.get("quantity") or 1), purpose=d.get("purpose", ""),
                                    category_id=d.get("category_id") or OTHER))
        unset = [i for i in r.items if not i.category_id or i.category_id == OTHER]
        if kind == "income":
            return self.classify(r)
        for it in r.items:
            if it in unset:
                it.category_id, it.confidence, it.reason = self.classifier.classify(it, r, self.categories)
            else:
                it.confidence, it.reason = 1.0, "נבחר ידנית"
        return r

    def questions(self, receipt: Receipt) -> list[dict]:
        """What to ask the user about (low-confidence items), with the most-used categories as options."""
        usage = self.store.category_usage()
        cats = sorted(self.categories.all(), key=lambda c: -usage.get(c.id, 0))
        out = []
        for idx, it in enumerate(receipt.items):
            if receipt.kind != "income" and it.confidence < ASK_THRESHOLD:
                opts = ([it.category_id] if it.category_id != OTHER else []) + \
                       [c.id for c in cats if c.id not in (it.category_id, OTHER)][:5]
                out.append({"item_index": idx, "description": it.description, "amount": it.amount,
                            "options": [{"id": c, "name": self.categories.name(c)} for c in opts]})
        return out

    # ---- saving / editing ----
    def save(self, receipt: Receipt, learn=True) -> Receipt:
        """Store the receipt. Items whose category the user chose teach the classifier."""
        if learn and receipt.kind != "income":
            for it in receipt.items:
                if it.reason in ("נבחר ידנית", "תוקן ידנית") and it.category_id != OTHER:
                    self.store.learn(it.description, it.category_id)
        self.store.save(receipt)
        return receipt

    def set_item_category(self, receipt_id: int, item_index: int, category_id: str, learn=True) -> Receipt:
        r = self.store.get(receipt_id)
        it = r.items[item_index]
        it.category_id, it.confidence, it.reason = category_id, 1.0, "תוקן ידנית"
        if learn:
            self.store.learn(it.description, category_id)
        self.store.save(r)
        return r

    def get(self, rid: int) -> Receipt | None:
        return self.store.get(rid)

    def list(self, month=None, kind=None) -> list[Receipt]:
        return self.store.list(month=month, kind=kind)

    def delete(self, rid: int):
        self.store.delete(rid)

    def delete_category(self, cid: str, move_to=OTHER):
        self.categories.delete(cid)
        self.store.reassign_category(cid, move_to)

    # ---- analytics ----
    def summary(self, month: str | None = None) -> dict:
        month = month or dt.date.today().strftime("%Y-%m")
        return analytics.month_summary(self.store.rows(), month, self.categories)

    def compare(self, last_month: str | None = None, count=6, group=True) -> dict:
        last_month = last_month or dt.date.today().strftime("%Y-%m")
        months = analytics.months_back(last_month, count)
        return analytics.compare_months(self.store.rows(), months, self.categories, group=group)
