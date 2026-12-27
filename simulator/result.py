# simulator/result.py
# Clicks the simulator's "חישוב" button and reads the result page back, so that the
# user can see the Tax Authority's own calculation inside this app. Read-only
# otherwise: nothing beyond the already filled form is sent.
import re

CALCULATE = "[id$=btnHishuv]"
COLUMNS = {"מרכיבי החישוב": "label", "סך הכל": "total", "בן זוג רשום": "filer", "בן/בת זוג": "spouse"}
LAST_ROW = "מס לאחר ניכוי במקור"      # negative: a refund, positive: a debt

_READ = """() => {
    const table = document.querySelector('[id$=dgResult]');
    if (!table) return null;
    const title = (document.body.innerText.match(/.*תוצאות חישוב.*/) || [''])[0];
    return {title, rows: [...table.rows].map(r => [...r.cells].map(c => c.innerText))};
}"""


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_amount(text):
    """'-16,450' -> -16450. None for an empty cell; ValueError for anything that is not a whole amount."""
    text = _clean(text).replace(",", "").replace("₪", "").strip()
    return int(round(float(text))) if text else None


def parse_result(raw) -> dict | None:
    """The page's table -> {"year", "kind", "refund", "rows"}. None when it is not the table we know,
    so that a change in the site never shows as a wrong amount."""
    if not raw or len(raw.get("rows") or []) < 2:
        return None
    header, *body = raw["rows"]
    names = [COLUMNS.get(_clean(h)) for h in header]
    if "label" not in names or "total" not in names or None in names or len(set(names)) != len(names):
        return None
    rows = []
    try:
        for cells in body:
            if len(cells) != len(names):
                return None
            row = dict(zip(names, cells))
            row = {"label": _clean(row["label"]).replace("''", '"'),
                   **{k: parse_amount(row.get(k)) for k in ("total", "filer", "spouse")}}
            rows.append(row)
    except ValueError:
        return None
    last = [r for r in rows if r["label"] == LAST_ROW]
    if len(last) != 1 or last[0]["total"] is None:
        return None
    title = _clean(raw.get("title"))
    year = re.search(r"\b(20\d\d)\b", title)
    kind = re.search(r"סוג חישוב (\S+)", title)
    return {"year": int(year.group(1)) if year else None, "kind": kind.group(1) if kind else "",
            "refund": -last[0]["total"],
            # rows without any amount say nothing
            "rows": [r for r in rows if any(r[k] is not None for k in ("total", "filer", "spouse"))]}


def on_result_page(page) -> bool:
    return page.locator("[id$=dgResult]").count() > 0


def read_result(page) -> dict | None:
    return parse_result(page.evaluate(_READ))


def site_message(page) -> str:
    """What the site says when it refuses to calculate, e.g. a missing detail."""
    box = page.locator("#errMsg")
    return _clean(box.first.input_value(timeout=2000)) if box.count() else ""


def click_calculate(page) -> bool:
    button = page.locator(CALCULATE)
    if not button.count():
        return False
    button.first.click(timeout=10_000)
    return True
