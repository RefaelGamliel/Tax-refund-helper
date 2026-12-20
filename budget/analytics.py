"""Monthly balance, per-category breakdown and month-to-month comparison."""
from __future__ import annotations

from collections import defaultdict

from .categories import CategoryBook


def _month_shift(month: str, delta: int) -> str:
    y, m = map(int, month.split("-"))
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def months_back(last: str, count: int) -> list[str]:
    return [_month_shift(last, -i) for i in range(count - 1, -1, -1)]


def _r(x):
    return round(x, 2)


def month_summary(rows, month: str, book: CategoryBook) -> dict:
    rows = [r for r in rows if r["month"] == month]
    expenses = [r for r in rows if r["kind"] != "income"]
    income = sum(r["amount"] for r in rows if r["kind"] == "income")
    spent = sum(r["amount"] for r in expenses)

    by_cat = defaultdict(float)
    for r in expenses:
        by_cat[r["category_id"]] += r["amount"]
    # roll sub-categories up into their parent as well
    groups = defaultdict(float)
    for cid, amt in by_cat.items():
        c = book.get(cid)
        groups[(c.parent if c and c.parent else cid)] += amt

    def cat_rows(d):
        out = []
        for cid, amt in sorted(d.items(), key=lambda kv: -kv[1]):
            c = book.get(cid)
            out.append({"category_id": cid, "name": c.name if c else cid, "color": c.color if c else "#999",
                        "amount": _r(amt), "share": _r(amt / spent * 100) if spent else 0})
        return out

    merchants = defaultdict(float)
    purposes = defaultdict(float)
    for r in expenses:
        merchants[r["merchant"] or "—"] += r["amount"]
        if r["purpose"]:
            purposes[r["purpose"]] += r["amount"]

    return {
        "month": month, "income": _r(income), "expenses": _r(spent), "balance": _r(income - spent),
        "receipts": len({r["receipt_id"] for r in expenses}),
        "by_category": cat_rows(by_cat), "by_group": cat_rows(groups),
        "top_merchants": [{"merchant": k, "amount": _r(v)} for k, v in
                          sorted(merchants.items(), key=lambda kv: -kv[1])[:10]],
        "by_purpose": [{"purpose": k, "amount": _r(v)} for k, v in sorted(purposes.items(), key=lambda kv: -kv[1])],
    }


def compare_months(rows, months: list[str], book: CategoryBook, group=True) -> dict:
    """Category × month table, plus change vs previous month and vs the average of the others."""
    table = defaultdict(lambda: defaultdict(float))
    totals = {m: {"income": 0.0, "expenses": 0.0} for m in months}
    for r in rows:
        if r["month"] not in totals:
            continue
        if r["kind"] == "income":
            totals[r["month"]]["income"] += r["amount"]
            continue
        totals[r["month"]]["expenses"] += r["amount"]
        cid = r["category_id"]
        if group:
            c = book.get(cid)
            cid = c.parent if c and c.parent else cid
        table[cid][r["month"]] += r["amount"]

    # months with no data at all (before you started using the tool) don't count in averages
    active = [m for m in months[:-1] if totals[m]["expenses"] or totals[m]["income"]]
    cats = []
    last, prev = months[-1], (months[-2] if len(months) > 1 else None)
    for cid, per in table.items():
        c = book.get(cid)
        values = [_r(per.get(m, 0.0)) for m in months]
        others = [per.get(m, 0.0) for m in active]
        avg = sum(others) / len(others) if others else 0.0
        cur = values[-1]
        cats.append({
            "category_id": cid, "name": c.name if c else cid, "color": c.color if c else "#999",
            "values": values,
            "change_vs_prev": _r(cur - per.get(prev, 0.0)) if prev else None,
            "change_vs_avg_pct": _r((cur - avg) / avg * 100) if avg else None,
            "average": _r(avg),
        })
    cats.sort(key=lambda x: -sum(x["values"]))
    return {
        "months": months, "categories": cats,
        "totals": [{"month": m, "income": _r(t["income"]), "expenses": _r(t["expenses"]),
                    "balance": _r(t["income"] - t["expenses"])} for m, t in totals.items()],
        "last": last,
    }
