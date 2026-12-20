"""Assign a category to every line item.

Order of evidence (strongest first):
  1. rules the user taught by correcting an item (exact item text → category)
  2. keywords of the categories (user-edited or default); longest match wins
  3. the merchant (e.g. an unknown item bought at a gas station → transport)
  4. "other"
Any object with ``classify(item, receipt, book) -> (category_id, confidence, reason)``
can replace KeywordClassifier (e.g. an LLM-based one) — see BudgetService(classifier=...).
"""
from __future__ import annotations

from typing import Protocol

from .categories import OTHER, CategoryBook
from .models import LineItem, Receipt
from .text_utils import normalize

ASK_THRESHOLD = 0.5   # below this the UI / a chat bot should ask the user


class Classifier(Protocol):
    def classify(self, item: LineItem, receipt: Receipt, book: CategoryBook) -> tuple[str, float, str]: ...


def _match(text_norm: str, keyword: str) -> bool:
    k = normalize(keyword)
    if not k:
        return False
    if len(k) <= 2:            # short words: whole token only ("גז", "95")
        return k in text_norm.split()
    # allow Hebrew prefixes (ה, ו, ב, ל, מ, ש, כ) by matching inside the text
    return f" {k}" in f" {text_norm}" or any(t.endswith(k) and len(t) - len(k) <= 2 for t in text_norm.split())


def best_keyword(text: str, book: CategoryBook, field="keywords"):
    t = normalize(text)
    best = None
    for c in book.all():
        for kw in getattr(c, field):
            if _match(t, kw) and (best is None or len(normalize(kw)) > best[1]):
                best = (c, len(normalize(kw)), kw)
    return best


class KeywordClassifier:
    def __init__(self, rules: dict[str, str] | None = None):
        self.rules = rules if rules is not None else {}   # normalized description → category id

    def classify(self, item, receipt, book):
        key = normalize(item.description)
        cid = self.rules.get(key)
        if cid and book.get(cid):
            return cid, 0.98, "לפי תיקון קודם שלך"
        hit = best_keyword(item.description, book)
        if hit:
            c, length, kw = hit
            return c.id, min(0.9, 0.6 + 0.05 * length), f"מילת מפתח: {kw}"
        if receipt.merchant:
            m = best_keyword(receipt.merchant, book, "merchants")
            if m:
                return m[0].id, 0.55, f"לפי בית העסק: {receipt.merchant}"
        return OTHER, 0.1, "לא זוהה — כדאי לבחור קטגוריה"


def classify_receipt(receipt: Receipt, book: CategoryBook, classifier: Classifier, keep_existing=False):
    for item in receipt.items:
        if keep_existing and item.category_id != OTHER and item.confidence >= 0.99:
            continue
        item.category_id, item.confidence, item.reason = classifier.classify(item, receipt, book)
    return receipt


def questions(receipt: Receipt, book: CategoryBook, limit=3) -> list[dict]:
    """Items the classifier is unsure about, with suggested categories — for a chat bot or the UI."""
    out = []
    for idx, item in enumerate(receipt.items):
        if item.confidence < ASK_THRESHOLD:
            out.append({"item_index": idx, "description": item.description, "amount": item.amount,
                        "suggested": [c.id for c in book.all()][:limit] if item.category_id == OTHER
                        else [item.category_id]})
    return out
