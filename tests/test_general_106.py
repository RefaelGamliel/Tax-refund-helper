# The general rules, for a Form 106 of a program we do not know. Every rule runs on every known layout as if
# it were unknown: it may miss an amount, but must never return a wrong one.
import random
import re
from decimal import Decimal

import pytest

from form135_builder import form_106_parser, general_106
from form135_builder.amounts import parse_amount
from form135_builder.form_106_parser import normalize_words, parse_form_106
from tests.synthetic_docs import PAYROLL_AMOUNTS, make_lines, make_official_106
from tests.test_layouts_106 import BLANK
from tests.test_payroll_106 import FORMS, PAYROLL, pages_of, values  # noqa: F401  (pages_of is a fixture)
from text_extractor import extract_text_from_file

RULES = {"by_code": lambda p: general_106.by_code(p)[0], "by_line": general_106.by_line, "by_label": lambda p: general_106.by_label(p)[0]}


@pytest.fixture
def unknown(monkeypatch):
    """Read a form as if its layout were not known."""
    monkeypatch.setattr(form_106_parser, "detect_layout", lambda *a, **k: None)
    return lambda pages: parse_form_106(pages, "x")


def read(rule, pages):
    return {k: parse_amount(w["text"]) for k, w in RULES[rule]([(p, normalize_words(p["words"])) for p in pages]).items()}


def drop_codes(pages):
    for p in pages:
        for w in p["words"]:      # codes that are glued to a word
            w["text"] = re.sub(r"(?<=[א-ת])\(?(?:\d{3}/\d{3}|42)\)?$|^\(45,86\)(?=\d)", "", w["text"])
        codes = [id(w) for w in p["words"] if any(ch.isdigit() for ch in w["text"])
                 and w["text"].strip("(),").replace("/", "").replace(",", "") in
                 {"158172", "172158", "042", "42", "045086", "086045", "248249", "249248", "244245", "245244", "045", "086", "158", "244", "248",
                  "036081", "081036", "037237", "237037", "4586"}]
        p["words"] = [w for w in p["words"] if id(w) not in codes]
        p["full_text"] = ""
    return pages


@pytest.mark.parametrize("name", FORMS)
@pytest.mark.parametrize("rule", RULES)
def test_no_rule_returns_a_wrong_amount(pages_of, name, rule):  # noqa: F811
    right = values(parse_form_106(pages_of(name), "x"))
    found = read(rule, pages_of(name))
    assert {k: v for k, v in found.items() if right.get(k) != v} == {}
    if rule == "by_code":
        assert found == right


@pytest.mark.parametrize("name", FORMS)
def test_unknown_form_is_read_in_full_and_marked(pages_of, unknown, monkeypatch, name):  # noqa: F811
    emp = unknown(pages_of(name))
    monkeypatch.undo()
    known = parse_form_106(pages_of(name), "x")
    assert emp.layout == "" and any("לא מוכר" in w for w in emp.warnings)
    assert values(emp) == values(known) and emp.tax_year == known.tax_year and emp.employer_tax_file == known.employer_tax_file


@pytest.mark.parametrize("name", PAYROLL)
@pytest.mark.parametrize("row", PAYROLL_AMOUNTS)
def test_an_empty_cell_never_gets_another_amount(tmp_path, unknown, monkeypatch, name, row):
    pages = extract_text_from_file(PAYROLL[name](str(tmp_path / "f.pdf"), amounts={**PAYROLL_AMOUNTS, row: None}))
    right = {parse_amount(v) for k, v in PAYROLL_AMOUNTS.items() if k != row}
    emp = unknown(pages)
    key = form_106_parser.CODE_TO_KEY[row.split("/")[0]]
    assert not emp.amount(key)      # nothing, or the 0.00 of a row that repeats the code
    others = {k: v for k, v in values(emp).items() if k != key}
    assert len(others) == len(set(others.values())) and set(others.values()) <= right
    monkeypatch.undo()
    assert not parse_form_106(pages, "x").amount(key)      # and the same when the layout is known


@pytest.mark.parametrize("name", FORMS)
def test_form_without_codes_is_read_by_its_wording(pages_of, unknown, name):  # noqa: F811
    form_106_parser_values = {k: parse_amount(v) for k, v in {
        "taxable_income": "91,234", "tax_withheld": "4,321", "pension_employee": "5,274", "employer_pension": "10,517", "insured_income": "88,020"}.items()}
    if name == "tax_authority_appendix":
        form_106_parser_values = {"taxable_income": Decimal(43210), "tax_withheld": Decimal(321), "insured_income": Decimal(40100),
                                  "pension_employee": Decimal(2406), "employer_pension": Decimal(2606)}
    if name == "official_106":
        form_106_parser_values = {}
    emp = unknown(drop_codes(pages_of(name)))
    assert {k: v for k, v in values(emp).items() if form_106_parser_values.get(k) != v} == {}
    if emp.fields:
        assert any("לפי התיאור" in w for w in emp.warnings)


@pytest.mark.parametrize("with_titles", (True, False))
def test_previous_year_is_never_taken(tmp_path, unknown, with_titles):
    path = make_official_106(str(tmp_path / "o.pdf"), BLANK, amounts={"172/158": ("100,000", "77,000"), "042": (None, "888")})
    pages = extract_text_from_file(path)
    if not with_titles:      # spoiled in the scan: two amounts, and nothing tells which year each belongs to
        for p in pages:
            p["words"] = [w for w in p["words"] if w["text"] != "שוטפת"]
    emp = unknown(pages)
    assert "tax_withheld" not in emp.fields and emp.amount("taxable_income") in (0, 100000)


def test_several_amounts_are_not_guessed(unknown):
    words = [{"text": t, "bbox": [x - 6 * len(t), y, x, y + 9]} for y, row in (
        (100, ((560, "משכורת"), (300, "158/172"), (200, "50,000"), (120, "60,000"))),
        (120, ((560, "מס"), (300, "042"), (200, "5,000"), (120, "6,000")))) for x, t in row]
    emp = unknown([{"page_num": 1, "width": 595.0, "full_text": "", "words": words}])
    assert emp.fields == {} and sum("לא ברור" in w for w in emp.warnings) == 2


@pytest.mark.parametrize("label, key", (
    ("משכורת חייבת במס", "taxable_income"), ("שכר חייב במס:", "taxable_income"), ("משכורת ותשלומים אחרים החייבים בשיעורי מס רגילים", "taxable_income"),
    ("מס הכנסה", "tax_withheld"), ("מס הכנסה שנוכה במקור", "tax_withheld"), ("ניכוי מס הכנסה", "tax_withheld"),
    ("הכנסה מבוטחת", "insured_income"), ('סה"כ הכנסה מבוטחת', "insured_income"), ("השכר המבוטח לקופ\"ג לקצבה", "insured_income"),
    ('הפרשות מעסיק לקופ"ג לקצבה', "employer_pension"), ("הפקדות המעביד לגמל קצבה", "employer_pension"),
    ('ניכוי לקופות גמל לקצבה כ"עמית שכיר"', "pension_employee"), ("תרומות", "donations_106"),
    ("שכר חייב ביטוח לאומי", None), ("מס בריאות", None), ("משכורת לקרן השתלמות", None), ("הפקדות מעסיק לקרן השתלמות", None),
    ("ניכוי לביטוח לאומי", None), ("הפקדה לקצבה חייבת במס", None), ("הפרשי משכורת לשנת", None), ("סכום פיצויים חייב במס", None),
    ("חישוב מס", None), ("מס נוסף", None), ("משכורת", None), ("הכנסה חייבת רגילה", None), ("פירוט תרומות עובד", None),
    ("מחיר יום ההבראה שהופחת ממשכורת העובד", "pay_cut"), ("הפחתת שכר שנוכתה לעובד/בעל תפקיד מכוח הוראת שעה", "pay_cut"),
    ("הפחתת דמי הבראה", "pay_cut"), ("דמי הבראה", None), ("יום הבראה", None)))
def test_wording_patterns(label, key):
    assert general_106._label_key(label) == key


def test_plain_text_form(tmp_path, unknown):
    """A program with no table: each row is one line of text."""
    path = make_lines(str(tmp_path / "f.pdf"), ["טופס 106 לשנת המס 2023", "תיק ניכויים: 912345678", "מס הכנסה 4,321", "שכר חייב במס 91,234",
                                               "שכר חייב ביטוח לאומי 90,000", "מס בריאות 2,900", "הכנסה מבוטחת 88,020"])
    emp = unknown(extract_text_from_file(path))
    assert values(emp) == {"taxable_income": 91234, "tax_withheld": 4321, "insured_income": 88020} and emp.tax_year == 2023


def test_different_rows_with_the_same_wording_are_not_guessed(unknown):
    words = [{"text": t, "bbox": [x - 6 * len(t), y, x, y + 9]} for y, text, amount in (
        (100, "הפקדות מעסיק לקצבה", "3,000"), (120, "הפקדות מעסיק לקצבה", "4,000")) for x, t in
        [(560 - 90 * i, part) for i, part in enumerate(text.split())] + [(200, amount)]]
    emp = unknown([{"page_num": 1, "width": 595.0, "full_text": "", "words": words}])
    assert emp.fields == {} and any("לא ברור" in w for w in emp.warnings)


@pytest.mark.parametrize("name", FORMS)
@pytest.mark.parametrize("seed", range(6))
def test_misread_words(pages_of, unknown, monkeypatch, name, seed):  # noqa: F811
    """A quarter of the words is misread, the titles of the columns too. What is still read must be right."""
    rnd, pages = random.Random(seed), pages_of(name)
    for p in pages:
        p["ocr"] = True
        for w in p["words"]:
            letters = [i for i, ch in enumerate(w["text"]) if "א" <= ch <= "ת"]
            if letters and rnd.random() < 0.25:
                i = rnd.choice(letters)
                w["text"] = w["text"][:i] + rnd.choice("אבגדהוזחטיכל") + w["text"][i + 1:]
    emp = unknown(pages)
    monkeypatch.undo()
    right = values(parse_form_106(pages_of(name), "x"))
    assert {k: v for k, v in values(emp).items() if right.get(k) != v} == {}


@pytest.mark.parametrize("name", PAYROLL)
def test_scanned_page(tmp_path, unknown, name):
    import pypdfium2
    pdf = pypdfium2.PdfDocument(PAYROLL[name](str(tmp_path / "f.pdf")))
    pdf[0].render(scale=300 / 72).to_pil().convert("L").rotate(-0.3, expand=True, fillcolor=255).save(str(tmp_path / "scan.png"))
    pdf.close()
    right = {form_106_parser.CODE_TO_KEY[k.split("/")[0]]: parse_amount(v) for k, v in PAYROLL_AMOUNTS.items()}
    found = values(unknown(extract_text_from_file(str(tmp_path / "scan.png"))))
    assert {k: v for k, v in found.items() if right[k] != v} == {} and len(found) >= 4


def test_rows_that_were_not_read_are_named(pages_of, unknown):  # noqa: F811
    pages = pages_of("rivhit_106")
    for p in pages:
        p["words"] = [w for w in p["words"] if w["text"] != "10,517"]
        p["full_text"] = ""
    emp = unknown(pages)
    assert "employer_pension" not in emp.fields and any("248/249" in w and "לא נקרא" in w for w in emp.warnings)


def test_income_far_below_the_insured_income_is_questioned(tmp_path):
    path = make_lines(str(tmp_path / "f.pdf"), ["טופס 106 לשנת המס 2023", "משכורת 158/172 912", "הכנסה מבוטחת 244/245 88,020"])
    emp = parse_form_106(extract_text_from_file(path), "x")
    assert any("המבוטחת" in w for w in emp.warnings)
