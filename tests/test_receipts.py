# Amounts, institution names and files that hold several receipts. All details are invented.
import re
from datetime import date
from decimal import Decimal

import pytest

from form135_builder import registry
from form135_builder.donation_parser import parse_donation, parse_donations
from form135_builder.org_names import find_institution


def native(*lines, page_num=1):
    return {"page_num": page_num, "full_text": "\n".join(lines), "words": []}


def scanned(rows, page_num=1, reread=None):
    """rows: lists of words, printed right to left, as OCR returns them"""
    words = []
    for n, row in enumerate(rows):
        x = 2300
        for text in row.split():
            width = 25 * len(text)
            words.append({"text": text, "bbox": [x - width, 100 + 80 * n, x, 140 + 80 * n]})
            x -= width + 30
    return {"page_num": page_num, "full_text": " ".join(w["text"] for w in words), "words": words, "width": 2480.0,
            "ocr": True, "reread": reread or (lambda area: [])}


@pytest.mark.parametrize("lines, amount", [
    (["תיק ניכויים ₪ 987654321", "סכום: 180.00 ₪"], "180.00"),
    (["מס' קבלה 1234567 ₪"], None),                                       # a long number is never an amount
    (['סה"כ תשלומים: 250.00'], "250.00"),
    (['סה"כ תשלומים: 3 ₪ 1,250.00'], "1250.00"),
    (['סה"כ תרומה: 500'], "500"),
    (["תרומה 100 ₪"], "100"),
    (["סכום העולה על 200,000 שקלים יזכה", "תרומה 75.00 ₪"], "75.00"),      # the text of the law
    (["סכום", "123456 לזכות התורם", 'סה"כ ₪180.00'], "180.00"),
    (["טלפון 02-5001234", "הנחה 18.00%", "תאריך 01.02.2020"], None),
])
def test_amount(lines, amount):
    assert parse_donation([native(*lines)], "r.pdf").amount == (Decimal(amount) if amount else None)


@pytest.mark.parametrize("readings, amount", [
    (["180.00", "180.00", "780.00", "190.00"], "180.00"),
    ([], "180.00"),
    (["987654321"], "180.00"),
])
def test_distorted_scan_is_read_again(readings, amount):
    page = scanned(["סך תרומה תאריך", "₪ 180.0010", "תיק ניכויים ₪ 987654321"], reread=lambda area: readings)
    r = parse_donation([page], "r.pdf")
    assert r.amount == Decimal(amount)
    assert any("לא נקרא בוודאות" in w for w in r.warnings)


def test_scan_that_lost_the_decimal_point_is_doubtful():
    r = parse_donation([scanned(["סכום 18000"])], "r.pdf")
    assert r.confidence < 0.5 and any("לא נקרא בוודאות" in w for w in r.warnings)


def test_impossible_dates_are_skipped():
    r = parse_donation([native("מס' 45/67/50", "תאריך 05/06/2050", "תאריך 07/08/2020", "סכום 100.00")], "r.pdf")
    assert r.date == "07/08/2020" and r.tax_year == 2020 <= date.today().year


@pytest.mark.parametrize("lines, name, how", [
    (["לכבוד: בית לדוגמה ולמופת", "ע.ר - 580000000"], "בית לדוגמה ולמופת", "number"),
    (['"דוגמה ומופת" 1-800 02-5000000', "קבלה"], "דוגמה ומופת", "quoted"),
    (['לפי "תקנות מס הכנסה" בלבד'], "", ""),
])
def test_name_in_the_text(lines, name, how):
    assert find_institution([native(*lines)], "580000000") == (name, how)


def test_official_name_comes_first(monkeypatch):
    monkeypatch.setattr(registry, "_names", lambda: {"580000019": "השם הרשמי לדוגמה"})
    r = parse_donation([native("קופת הדוגמה", "ת.ז. 580000001", "עמותה מס' 58-000001-9", "סכום 100.00")], "r.pdf")
    assert (r.institution_number, r.institution_name, r.name_source) == ("580000019", "השם הרשמי לדוגמה", "registry")


def test_registry_file():
    assert len(registry._names()) > 70_000
    assert registry.official_name("000000000") == ""
    assert registry.tidy("אגודת ~דוגמה~ (ע~ר)") == 'אגודת "דוגמה"'


def receipt_page(n, amount, day="01"):
    return native("קבלה על תרומה", "עמותת הדוגמה ע.ר. 580000000", f"תאריך {day}/02/2020", f"סכום: {amount} ₪", "סעיף 46", page_num=n)


def test_file_with_several_receipts():
    pages = [receipt_page(1, "100.00"), native("המשך הקבלה", page_num=2), receipt_page(3, "250.00"),
             receipt_page(4, "100.00"), receipt_page(5, "100.00", day="09")]
    receipts = parse_donations(pages, "bundle.pdf")
    assert [(r.amount, r.pages) for r in receipts] == [(Decimal("100.00"), [1, 2]), (Decimal("250.00"), [3]), (Decimal("100.00"), [5])]
    assert any("בעמוד 4" in w for w in receipts[0].warnings)


def test_handwritten_receipts_are_not_swallowed():
    pages = [scanned(["עמותה מס' 580000000", "סך ₪"], page_num=n) for n in (1, 2)]
    receipts = parse_donations(pages, "bundle.pdf")
    assert [r.pages for r in receipts] == [[1], [2]] and all(r.amount is None and r.warnings for r in receipts)


@pytest.mark.parametrize("year", range(2019, 2026))
def test_lowest_donation_is_the_one_in_the_notes_of_the_official_form(year):
    import pypdfium2
    from form135_builder.tax_years import TAX_YEARS
    form = pypdfium2.PdfDocument(f"form135_builder/templates/form135_{year}.pdf")
    text = " ".join(form[3].get_textpage().get_text_range().split())
    assert re.search(rf"המזערי המזכה לשנת המס {year} הוא (\d+)", text).group(1) == str(TAX_YEARS[year]["donation_min"])
