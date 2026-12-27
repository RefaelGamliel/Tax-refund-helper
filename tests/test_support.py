import os
import re

import pytest
from fastapi.testclient import TestClient

from form135_builder.credit_fields import SPECS
from form135_builder.support_parser import BANKS, READERS, SIGNS, TYPES
from orchestrator.pipeline import process_file
from tests.synthetic_docs import fill_blank, make_donation_receipt, make_form_106, make_id_appendix, make_lines
from webapp.server import app

BLANK = os.path.join(os.path.dirname(__file__), "fixtures", "support", "official_{}_blank.pdf")
ID = "מספר זהות: 000000026"


def read(path):
    doc = process_file(str(path))
    return doc.doc_type, getattr(doc.parsed, "details", None), doc


def date_in_boxes(y, year):
    """Around the two slashes that are printed on Form 119."""
    return [(181, y, "15"), (198, y, "07"), (228, y, str(year))]


def test_official_1312a(tmp_path):
    path = fill_blank(tmp_path / "a.pdf", BLANK.format("1312a"), [
        (560, 215, "ישראל ישראלי"), (330, 215, "000000026"), (560, 255, "הרצל"), (230, 255, "1"), (440, 294, "ירוחם"),
        (185, 294, "01/01/2020"), (100, 294, "31/12/2020")])
    kind, details, doc = read(path)
    assert kind == "form_1312a"
    assert details == {"locality": "ירוחם", "locality_from": "2020-01-01", "locality_to": "2020-12-31"}
    assert any("1 בינואר" in w for w in doc.parsed.warnings)


@pytest.mark.parametrize("printed, name", [("קריית שמונה", "קרית שמונה"), ("שומריה", "שומרייה"), ("אילת השחר", "איילת השחר"), ("פקיעין", "פקיעין (בוקייעה)"),
                                           ("ש ו מ ר י ה", "שומרייה"), ("מ צ פ ה ר מ ו ן", "מצפה רמון"), ("כנרת", ""), ("תל אביב", "")])
def test_1312a_locality_in_another_spelling_or_in_boxes(tmp_path, printed, name):
    from form135_builder.credit_fields import localities
    path = make_lines(str(tmp_path / "a.pdf"), ["אישור תושב לשנת 2020", "מועצה אזורית, מועצה מקומית", "כתובת מגורים: ה ר צ ל 12",
                                               f"תושב/ת {printed} מתאריך 01/02/2020 עד תאריך 31/12/2020", "האישור ניתן לאחר בדיקה של הרשות"])
    kind, details, doc = read(path)
    assert kind == "form_1312a" and details["locality_from"] == "2020-02-01"
    expected = next((n for n in localities() if n in (name, name.replace("קרית", "קריית"))), "") if name else ""
    assert details.get("locality", "") == expected
    assert any("שם היישוב לא נקרא" in w for w in doc.parsed.warnings) == (not name)


def test_1312a_locality_from_the_address(tmp_path):
    """The street may be named like a locality of the list, and what counts stands after the house number."""
    path = make_lines(str(tmp_path / "a.pdf"), ["אישור תושב לשנת 2020", "כתובת מגורים: ג ל י ל 12 י ר ו ח ם", "כתובת מגורים בן/בת הזוג: ערד 3 ערד",
                                               "מתאריך 01/02/2020 עד תאריך 31/12/2020", "רשות מקומית"])
    assert read(path)[1]["locality"] == "ירוחם"


def test_every_official_locality_is_read_in_any_spelling():
    from form135_builder.support_parser import _letters, _locality, _locality_forms, _single

    def row(text):
        return {"words": [{"text": t} for t in text.split()]}
    names = list(_locality_forms())
    for change, least in ((str, len(names)), (_single, len(names)), (lambda n: " ".join(_letters(n).replace(" ", "")), len(names)),
                          (lambda n: re.sub(r"\(.*?\)", "", n), len(names) - 4), (lambda n: re.sub("(?<=[א-ת])י(?=[א-ת])", "יי", n), len(names) - 5)):
        read_as = {n: _locality([row(f"תושב/ת {change(n)} מתאריך 01/01/2020")]) for n in names}
        assert {n: r for n, r in read_as.items() if r not in ("", n)} == {}
        assert sum(r == n for n, r in read_as.items()) >= least


def test_blank_forms_are_recognized_and_give_nothing():
    for name, kind in (("1312a", "form_1312a"), ("119", "studies")):
        got, details, doc = read(BLANK.format(name))
        assert (got, details) == (kind, {}) and "ידנית" in doc.parsed.warnings[0]


@pytest.mark.parametrize("y, degree, code", [(369, "1", "1"), (391, "2", "2"), (413, "3", "3"), (435, "4", "4"), (457, "6", "5")])
def test_official_119(tmp_path, y, degree, code):
    path = fill_blank(tmp_path / "a.pdf", BLANK.format("119"), date_in_boxes(y, 2019) + [(170, 275, "000000026")])
    kind, details, doc = read(path)
    assert kind == "studies" and details == {"study_year": "2019", "study_degree": degree, "study_code": code}


def test_119_with_two_degrees_is_left_to_the_user(tmp_path):
    path = fill_blank(tmp_path / "a.pdf", BLANK.format("119"), date_in_boxes(369, 2016) + date_in_boxes(391, 2019))
    _, details, doc = read(path)
    assert details == {} and any("יותר מתואר אחד" in w for w in doc.parsed.warnings)


@pytest.mark.parametrize("lines, kind, details", [
    (["אוניברסיטת הדוגמה", "אישור זכאות לתואר בוגר אוניברסיטה", "תאריך סיום הלימודים: 30/09/2018", "הופק בתאריך 01/02/2021"],
     "studies", {"study_year": "2018", "study_degree": "1", "study_code": "1"}),
    (["צבא הגנה לישראל", "תעודת שחרור", ID, "תאריך גיוס: 04/08/2015", "תאריך שחרור: 03/04/2018"],
     "discharge", {"discharge_month": "4", "discharge_year": "2018", "service_months": "32"}),
    (["אישור על שירות לאומי", "תאריך סיום השירות: 31.08.2019", "סך הכול 24 חודשי שירות"],
     "discharge", {"discharge_month": "8", "discharge_year": "2019", "service_months": "24"}),
    (["צה\"ל", "תעודת שחרור", "תאריך גיוס: 04/08/2010", "תאריך שחרור: 03/08/2018"],       # not regular service only
     "discharge", {"discharge_month": "8", "discharge_year": "2018"}),
    (["משרד העלייה והקליטה", "תעודת עולה", "תאריך העלייה: 12/05/2019", "תאריך הנפקה 01/06/2019"], "immigrant", {"aliyah_date": "2019-05-12"}),
    (["תעודת תושב חוזר", "תאריך החזרה: 12/05/2019"], "returning", {"return_date": "2019-05-12"}),
    (["אישור על תוספת פעילות רמה א", "הכנסה: 54,321", "מספר חודשים: 7"], "activity", {"security_income": "54321", "security_months": "7"}),
    (["בנק הפועלים", "אישור ניהול חשבון", "מספר סניף: 600", "מספר חשבון: 123456", "הופק ביום 01/02/2026"],
     "bank_proof", {"bank_name": "12", "bank_branch": "600", "bank_account": "123456"}),
    (["קבוצת דיסקונט", "סניף רחוב הדוגמה 45", "מס' חשבון: 0123456789", "אישור ניהול חשבון"],
     "bank_proof", {"bank_name": "11", "bank_branch": "45", "bank_account": "0123456789"}),
    (["מרכנתיל דיסקונט", "סניף: 123", "מס' חשבון: 12345678", "אישור ניהול חשבון בבנק"],
     "bank_proof", {"bank_name": "17", "bank_branch": "123", "bank_account": "12345678"}),
    (["דיסקונט, הפועלים", "סניף: 123", "מס' חשבון: 12345678", "אישור ניהול חשבון בבנק"],
     "bank_proof", {"bank_branch": "123", "bank_account": "12345678"}),
    (["אישור על פרטי חשבון", "בנק 10 - סניף 800", "חשבון מספר 1234-56/78"],
     "bank_proof", {"bank_branch": "800", "bank_account": "12345678"}),
    (["אישור ניהול חשבון", [(560, "מספר בנק"), (400, "מספר סניף"), (240, "מספר חשבון")]],
     "bank_proof", {}),
    (["פרטי החשבון", "בנק סניף חשבון 12-600-123456"], "bank_proof", {"bank_name": "12", "bank_branch": "600", "bank_account": "123456"}),
    (["Bank account", "IBAN IL62 0108 0000 0001 2345 678"], "bank_proof", {"bank_name": "10", "bank_branch": "800", "bank_account": "12345678"}),
    (["אישור ניהול חשבון בבנק", "טלפון 03-600-123456", "סניף ראשי"], "bank_proof", None),
    (["המוסד לביטוח לאומי", "אישור שנתי על תשלום דמי אבטלה"], "btl", {}),
    (["המוסד לביטוח לאומי", "אישור שנתי למס הכנסה לשנת המס 2020", ID, "דמי אבטלה", "סכום ברוטו: 30,250.40", "מס הכנסה שנוכה: 3,025.00"],
     "btl", {"btl_year": "2020", "btl_income": "30250", "btl_tax": "3025"}),
    (["המוסד לביטוח לאומי", "אישור למס הכנסה לשנת 2020 על דמי לידה", [(560, "חודש"), (420, "ברוטו"), (300, "מס הכנסה"), (180, "נטו")],
      [(560, "01/2020"), (420, "10,000"), (300, "1,000"), (180, "9,000")], [(560, "02/2020"), (420, "12,000"), (300, "0"), (180, "12,000")],
      [(560, "סה\"כ"), (420, "22,000"), (300, "1,000"), (180, "21,000")]], "btl", {"btl_year": "2020", "btl_income": "22000", "btl_tax": "1000"}),
    (["ביטוח לאומי", "אישור על תגמולי מילואים לשנת 2020", "סכום ברוטו 4,000"], "btl", {"btl_year": "2020", "btl_income": "4000"}),
    # nothing is guessed: monthly rows without a total, a payment that is not taxed, self-employed, tax above the income
    (["ביטוח לאומי", "אישור על דמי לידה", [(420, "ברוטו"), (300, "מס הכנסה")], [(420, "10,000"), (300, "1,000")], [(420, "12,000"), (300, "900")]], "btl", {}),
    (["ביטוח לאומי", "אישור על דמי לידה ומענק לידה", "ברוטו: 40,000"], "btl", {}),
    (["ביטוח לאומי", "אישור על דמי לידה לעצמאית", "ברוטו: 40,000"], "btl", {}),
    (["ביטוח לאומי", "אישור על דמי אבטלה", "ברוטו: 400", "מס הכנסה: 4,000"], "btl", {}),
    (["טופס 867", "אישור על ניכוי מס מריבית"], "withholding", {}),
])
def test_details_next_to_clear_labels(tmp_path, lines, kind, details):
    got, found, _ = read(make_lines(str(tmp_path / "a.pdf"), lines))
    assert got == kind
    if details is not None:
        assert found == details
    else:
        assert "bank_account" not in found


@pytest.mark.parametrize("withheld, tax", [([], "0"), ([(305, "1,500")], "1500")])
def test_national_insurance_yearly_confirmation(tmp_path, withheld, tax):
    """The layout of the real one: titles on four lines, and other deductions next to an often empty tax column."""
    lines = ["המוסד לביטוח לאומי", [(560, "דירה 12"), (400, "34")], "הנדון: אישור תשלומי אבטלה לשנת 2020", ID, "להלן פירוט התשלומים:",
             [(330, "פירוט ניכויים/קיזוזים")],
             [(538, "תאריך"), (414, "תשלום"), (194, "סה\"כ"), (146, "נטו")],
             [(487, "סוג"), (450, "תקופה"), (377, "ביטוח"), (341, "ביטוח"), (301, "מס")],
             [(538, "תשלום"), (412, "ברוטו"), (270, "קיזוז"), (239, "עיקול"), (197, "ניכויים"), (155, "לתשלום")],
             [(379, "בריאות"), (341, "לאומי"), (307, "הכנסה")],
             [(547, "10/05/2020"), (504, "אבטלה"), (454, "04/2020"), (419, "4,000"), (160, "4,000")],
             [(504, "אבטלה"), (454, "05/2020"), (419, "900"), (276, "394"), (204, "292")],
             [(547, "10/07/2020"), (504, "אבטלה"), (454, "06/2020"), (419, "9,100"), (383, "50"), (276, "2,000"), (204, "2,050"), (160, "7,050")],
             [(540, "סה\"כ"), (419, "14,000"), (383, "50"), *withheld, (276, "2,394"), (204, "2,342"), (160, "11,050")]]
    kind, details, _ = read(make_lines(str(tmp_path / "a.pdf"), lines))
    assert kind == "btl" and details == {"btl_year": "2020", "btl_income": "14000", "btl_tax": tax}


def test_other_documents_keep_their_kind(tmp_path):
    p = str(tmp_path / "a.pdf")
    assert read(make_form_106(p))[0] == "form_106"
    assert read(make_id_appendix(p))[0] == "id_appendix"
    assert read(make_donation_receipt(p, donor="העברה: בנק 12 סניף 600 פרטי חשבון 123456"))[0] == "donation_receipt"
    assert read(make_lines(p, ["תלוש שכר", "ימי עבודה 20", "תוספת פעילות 300", "בנק 12 סניף 600 פרטי חשבון 1234"]))[0] == "payslip"
    assert read(make_lines(p, ["שלום", "סתם מכתב"]))[0] == "unknown"


def test_the_api_gives_the_owner_and_the_details(tmp_path):
    client = TestClient(app, base_url="http://127.0.0.1")
    path = make_lines(str(tmp_path / "a.pdf"), ["צבא הגנה לישראל", "תעודת שחרור", ID, "תאריך שחרור: 03/04/2018"])
    with open(path, "rb") as f:
        item = client.post("/api/documents", files=[("files", ("a.pdf", f, "application/pdf"))]).json()[0]
    assert item["doc_type"] == "discharge" and not item["error"]
    assert item["support"]["employee_id"] == "000000026" and item["support"]["details"]["discharge_year"] == "2018"
    meta = client.get("/api/meta").json()["support"]
    assert meta == TYPES
    with open(path, "rb") as f:         # the user may say what it is
        item = client.post("/api/documents", files=[("files", ("a.pdf", f, "application/pdf"))], data={"doc_type": "divorce"}).json()[0]
    assert item["doc_type"] == "divorce" and item["support"]["details"] == {}


def test_report_shows_which_details_were_found_and_no_values(tmp_path):
    from orchestrator.diagnose import report
    text = report(make_lines(str(tmp_path / "a.pdf"), ["בנק הפועלים", "אישור ניהול חשבון", "סניף: 617", "מספר חשבון: 9876543", "בעל החשבון: פלוני"]))
    assert "bank_account" in text and not re.search(r"9876543|617|פלוני", text)


def test_keys_exist_everywhere():
    assert {k for k, _ in SIGNS} | {"other_support"} == set(TYPES) and set(READERS) <= set(TYPES)
    keys = {"locality", "locality_from", "locality_to", "security_income", "security_months"}
    personal = {"discharge_month", "discharge_year", "service_months", "study_year", "study_degree", "study_code", "aliyah_date", "return_date"}
    assert keys | personal | {"spouse_" + k for k in personal} <= set(SPECS)
    with open(os.path.join(os.path.dirname(__file__), "..", "webapp", "static", "app.js"), encoding="utf-8") as f:
        block = f.read().split("const DETAILS_HE = {")[1].split("}")[0]
    assert set(re.findall(r"(\w+):", block)) == keys | personal | {"bank_name", "bank_branch", "bank_account", "btl_year", "btl_income", "btl_tax"}
    assert all(code.isdigit() for code in BANKS.values())
