"""Budget helper: analyze receipts line by line into user-defined categories.

The package is self-contained so it can run on its own (``python -m budget``)
or be embedded in a larger system:

    from budget import BudgetService
    svc = BudgetService(data_dir="~/.budget")
    receipt = svc.analyze_text(message_text)      # parse + classify, not saved
    svc.save(receipt)
    svc.summary(month="2026-12")

Web integration: ``from budget.api import create_router`` and mount it.
"""
from .models import Category, LineItem, Receipt
from .service import BudgetService

__all__ = ["BudgetService", "Receipt", "LineItem", "Category"]
