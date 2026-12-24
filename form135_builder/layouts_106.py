# form135_builder/layouts_106.py
# Known Form 106 layouts: recognized first, then each field is read from the
# place where that layout prints it.
#
# A layout knows (a) how to recognize itself and (b) which column holds the
# current-year amounts. The row is found by the printed Form 135 code. An empty
# cell stays empty: a neighbouring column is never used instead.
#
# To add a layout: write a subclass from an anonymized report
# (python -m orchestrator.diagnose), add it to LAYOUTS, and add a synthetic test.
import re

A4_WIDTH = 595.0


def center_x(w):
    return (w["bbox"][0] + w["bbox"][2]) / 2


def center_y(w):
    return (w["bbox"][1] + w["bbox"][3]) / 2


def page_scale(page):
    """1.0 for a PDF in points; larger for OCR pages measured in pixels."""
    return (page.get("width") or A4_WIDTH) / A4_WIDTH


class Layout106:
    name = ""
    name_he = ""
    row_tolerance = 7      # points between the code and its amount

    def matches(self, pages) -> bool:
        raise NotImplementedError

    def amount_columns(self, pages) -> list:
        """One predicate per page: is this word inside the current-year column?"""
        raise NotImplementedError


class OfficialForm106(Layout106):
    """The Tax Authority's own form: current-year amounts, then a separate
    previous-year column, then the code at the left edge."""
    name = "official_106"
    name_he = "הטופס הרשמי"

    @staticmethod
    def _headers(page):
        """x centers of the "current year" and "previous year" column headers."""
        words, s = page.get("words", []), page_scale(page)
        for current in (w for w in words if w["text"] == "שוטפת"):
            for previous in (w for w in words if w["text"] == "קודמת"):
                if (abs(center_y(current) - center_y(previous)) <= 12 * s
                        and 40 * s <= center_x(current) - center_x(previous) <= 140 * s):
                    return center_x(current), center_x(previous)
        return None

    def matches(self, pages):
        return any(self._headers(p) for p in pages)

    def amount_columns(self, pages):
        known = next(h for h in map(self._headers, pages) if h)
        columns = []
        for page in pages:
            current, previous = known = self._headers(page) or known
            half = (current - previous) / 2
            columns.append(lambda w, c=current, h=half: -h < center_x(w) - c < h * 1.5)
        return columns


class TaxAuthorityAppendix(Layout106):
    """"Certificate of income" (appendix B) issued by the Tax Authority: one
    amount column, right-aligned at about a quarter of the page width."""
    name = "tax_authority_appendix"
    name_he = "אישור הכנסות של רשות המסים"
    right_edge = 155

    def matches(self, pages):
        text = "\n".join(p.get("full_text") or "" for p in pages)
        return bool(re.search(r"על הכנסות לשנת המס", text) and re.search(r"רשות המסים", text))

    def amount_columns(self, pages):
        return [lambda w, s=page_scale(p): abs(w["bbox"][2] - self.right_edge * s) <= 12 * s
                for p in pages]


LAYOUTS = [OfficialForm106(), TaxAuthorityAppendix()]


def detect_layout(pages):
    return next((layout for layout in LAYOUTS if layout.matches(pages)), None)
