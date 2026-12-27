# Forms 106 of payroll programs: recognized by structure and wording, even when the scan damages the page.
import random
import re
from decimal import Decimal

import pytest

from form135_builder.form_106_parser import normalize_words, parse_form_106
from form135_builder.layouts_106 import LAYOUTS, Structure, detect_layout
from orchestrator.diagnose import mask
from orchestrator.pipeline import process_file
from tests.synthetic_docs import (PAYROLL_AMOUNTS, make_malam_106, make_education_106, make_form_106, make_form_106_table, make_hilan_106, make_michpal_106,
                                  make_official_106, make_oketz_106, make_rivhit_106)
from tests.test_layouts_106 import AMOUNTS, BLANK
from text_extractor import extract_text_from_file
from text_extractor.hebrew import decode_old_hebrew, is_old_hebrew, looks_reversed

PAYROLL = {"oketz_106": make_oketz_106, "hilan_106": make_hilan_106, "education_106": make_education_106,
           "malam_106": make_malam_106, "rivhit_106": make_rivhit_106, "michpal_106": make_michpal_106}
FORMS = {**PAYROLL, "tax_authority_appendix": make_form_106_table,
         "official_106": lambda path: make_official_106(path, BLANK, amounts=AMOUNTS)}
EXPECTED = {"taxable_income": Decimal(91234), "employer_pension": Decimal(10517), "insured_income": Decimal(88020),
            "tax_withheld": Decimal(4321), "pension_employee": Decimal(5274)}


def values(emp):
    return {k: f.value for k, f in emp.fields.items()}


@pytest.fixture(scope="module")
def pages_of(tmp_path_factory):
    folder = tmp_path_factory.mktemp("forms")
    made = {name: extract_text_from_file(make(str(folder / f"{name}.pdf"))) for name, make in FORMS.items()}
    return lambda name: [{**p, "words": [{"text": w["text"], "bbox": list(w["bbox"])} for w in p["words"]]} for p in made[name]]


@pytest.mark.parametrize("name", PAYROLL)
def test_every_field_is_read_from_its_place(tmp_path, name):
    emp = process_file(PAYROLL[name](str(tmp_path / "f.pdf"))).parsed
    assert emp.layout == name and values(emp) == EXPECTED and emp.warnings == []
    assert emp.employer_tax_file == "912345678" and "עוקץ" not in emp.employer_name
    if name != "rivhit_106":     # it prints the employer with no label
        assert emp.employer_name.startswith("משרד החינוך" if name == "education_106" else "חברת הדוגמה")
    assert "000000018" in [emp.employee_id, *emp.id_hints]


@pytest.mark.parametrize("name", FORMS)
def test_exactly_one_layout_fits(pages_of, name):
    pages = pages_of(name)
    pairs = [(p, normalize_words(p["words"])) for p in pages]
    text = " ".join(w["text"] for _, ws in pairs for w in ws)
    fitting = [x.name for x in LAYOUTS if x.recognizes(Structure(pairs), x.wording_share(text))]
    assert fitting == [name] and detect_layout(pages).name == name


@pytest.mark.parametrize("name", PAYROLL)
def test_vendor_name_and_page_edges_are_not_needed(tmp_path, name):
    emp = process_file(PAYROLL[name](str(tmp_path / "f.pdf"), edges=False)).parsed
    assert emp.layout == name and values(emp) == EXPECTED


@pytest.mark.parametrize("name", FORMS)
def test_cropped_margins(pages_of, name):
    """The top and bottom of the page, and the empty margins at its sides, are gone."""
    pages, whole = pages_of(name), values(parse_form_106(pages_of(name), "x"))
    for p in pages:
        height = 1120 if name == "oketz_106" else 842
        top, bottom = 0.05 * height, 0.95 * height
        left = min(w["bbox"][0] for w in p["words"]) - 2
        p["width"] = max(w["bbox"][2] for w in p["words"]) + 2 - left
        p["words"] = [{"text": w["text"], "bbox": [w["bbox"][0] - left, w["bbox"][1], w["bbox"][2] - left, w["bbox"][3]]}
                      for w in p["words"] if top < w["bbox"][1] < bottom]
    emp = parse_form_106(pages, "x")
    assert emp.layout == name and values(emp) == whole


@pytest.mark.parametrize("name", FORMS)
@pytest.mark.parametrize("seed", range(5))
def test_misread_words_do_not_change_the_layout(pages_of, name, seed):
    """A quarter of the Hebrew words is misread, as in a poor scan. No amount may come from another place."""
    rnd, pages, whole = random.Random(seed), pages_of(name), values(parse_form_106(pages_of(name), "x"))
    for p in pages:
        p["ocr"] = True
        for w in p["words"]:
            if any("א" <= ch <= "ת" for ch in w["text"]) and rnd.random() < 0.25:
                i = rnd.choice([i for i, ch in enumerate(w["text"]) if "א" <= ch <= "ת"])
                w["text"] = w["text"][:i] + rnd.choice("אבגדהוזחטיכל") + w["text"][i + 1:]
    emp = parse_form_106(pages, "x")
    assert emp.layout == name
    assert values(emp) == whole


@pytest.mark.parametrize("name", PAYROLL)
def test_scanned_page(tmp_path, name):
    """The real path of a scan: the page becomes a slightly turned picture and goes through OCR."""
    import pypdfium2
    pdf = pypdfium2.PdfDocument(PAYROLL[name](str(tmp_path / "f.pdf")))
    image = pdf[0].render(scale=300 / 72).to_pil().convert("L").rotate(0.3, expand=True, fillcolor=255)
    pdf.close()
    image.save(str(tmp_path / "scan.png"), dpi=(300, 300))
    emp = process_file(str(tmp_path / "scan.png"), forced_type="form_106").parsed
    assert emp.layout == name
    assert all(EXPECTED[k] == v for k, v in values(emp).items()) and emp.amount("taxable_income") == EXPECTED["taxable_income"]


@pytest.mark.parametrize("name", FORMS)
@pytest.mark.parametrize("damage", ("42", "split pairs", "other years"))
def test_every_fix_works_in_every_layout(pages_of, name, damage):
    pages, whole = pages_of(name), parse_form_106(pages_of(name), "x")
    for p in pages:
        if damage == "other years":     # rows about earlier years, more of them than the title
            p["full_text"] += "\nהפרשים לשנת 2018 שכר לשנת 2018" * 4
            continue
        words = []
        for w in p["words"]:
            x0, top, x1, bottom = w["bbox"]
            if damage == "42" and w["text"].strip("()") == "042":
                words.append({"text": w["text"].replace("042", "42"), "bbox": [x0 + (x1 - x0) / 3, top, x1, bottom]})
            elif damage == "split pairs" and re.fullmatch(r"\(?\d{3}/\d{3}\)?", w["text"]):
                a, b = w["text"].split("/")
                words += [{"text": a + "/", "bbox": [x0, top, (x0 + x1) / 2, bottom]}, {"text": b, "bbox": [(x0 + x1) / 2 + 1, top, x1, bottom]}]
            else:
                words.append(w)
        p["words"] = words
    emp = parse_form_106(pages, "x")
    assert emp.layout == name and values(emp) == values(whole) and emp.tax_year == whole.tax_year


@pytest.mark.parametrize("name", sorted(set(PAYROLL) - {"education_106"}))
def test_only_the_salary_row_is_printed(pages_of, name):
    """A small income, and a program that skips rows with no amount. (The Ministry's form is told by its two columns.)"""
    pages = pages_of(name)
    for p in pages:
        p["full_text"] = p["full_text"].splitlines()[0]
        codes = [w for w in normalize_words(p["words"]) if any(c in w["text"] for c in ("042", "045", "244", "248", "109", "218", "258"))
                 and w["text"].strip("()").replace("/", "").isdigit()]
        p["words"] = [w for w in p["words"] if not any(abs(w["bbox"][1] - c["bbox"][1]) < 1 for c in codes)
                      or any(ch in w["text"] for ch in "אבגדהוזחטיכלמנסעפצקרשתםןףךץ")]
    emp = parse_form_106(pages, "x")
    assert values(emp) == {"taxable_income": Decimal(91234)}
    if name != "michpal_106":      # a single number with no other code beside it is not proof enough
        assert emp.layout == name


@pytest.mark.parametrize("name", PAYROLL)
def test_empty_tax_cell(tmp_path, name):
    path = PAYROLL[name](str(tmp_path / "f.pdf"), amounts={**PAYROLL_AMOUNTS, "042": None})
    emp = process_file(path).parsed
    assert values(emp) == {**EXPECTED, "tax_withheld": Decimal(0)} and any("042" in w for w in emp.warnings)
    pages = extract_text_from_file(path)
    for p in pages:
        p["ocr"] = True     # in a scan the amount may be there and only not read
    assert "tax_withheld" not in parse_form_106(pages, "x").fields


def test_empty_cell_is_not_filled_from_the_other_column(tmp_path):
    emp = process_file(make_education_106(str(tmp_path / "f.pdf"), amounts={**PAYROLL_AMOUNTS, "045/086": None})).parsed
    assert emp.layout == "education_106" and "pension_employee" not in emp.fields


def test_certificate_with_two_rows_only(tmp_path):
    pages = extract_text_from_file(make_form_106_table(str(tmp_path / "t.pdf")))
    for p in pages:
        p["words"] = [w for w in p["words"] if w["bbox"][1] < 290]
    emp = parse_form_106(pages, "x")
    assert emp.layout == "tax_authority_appendix" and set(emp.fields) == {"taxable_income", "tax_withheld"}


def test_unknown_program_is_not_forced_into_a_layout(tmp_path):
    assert detect_layout(extract_text_from_file(make_form_106(str(tmp_path / "g.pdf")))) is None


def test_codes_in_every_writing():
    def read(*texts):
        x, words = 0, []
        for t in texts:
            words.append({"text": t, "bbox": [x, 0, x + 6 * len(t), 10]})
            x += 6 * len(t) + 3
        return [w["text"] for w in normalize_words(words)]
    assert read("(158,172)") == ["158/172"] and read("(172,158)", "(42)") == ["172/158", "042"]
    assert set(read("(45,86)35%")) == {"045/086", "35%"} and set(read("מעסיק248/249")) == {"מעסיק", "248/249"}
    assert set(read("(158,172)", "הכנסה(42)")) == {"158/172", "הכנסה", "042"}
    assert read("(158,", "172)") == ["158/172"] and read(",172]", "[158") == ["172/158"]
    assert read(")158,172(", ")42(") == ["158/172", "042"] and read("(158,172") == ["158/172"]
    assert set(read("45,86(35%)")) == {"045/086", "35%"}
    assert read("086", "045,") == ["086/045"] and read("086045") == ["086/045"]
    assert read("158,172") == ["158,172"]          # an amount
    assert read("(42)") == ["(42)"]                # not a form that prints codes in brackets
    assert read("11/12") == ["11/12"] and read("(11/12)") == ["(11/12)"] and read("11/12/2024") == ["11/12/2024"]      # dates
    assert read("(011,012)") == ["011/012"] and read("012", "/", "011") == ["012/011"] and read("(011,", "012)") == ["011/012"]


def test_mask_shows_codes_but_never_amounts_or_dates():
    assert mask("(158,172)") == "(158,172)" and mask("(42)") == "(42)" and mask("158/172") == "158/172"
    for secret in ("158,172", "11,172", "45,086", "11/12", "(37)", "(11,172)", "(11/12)", "(12/11)", "1158/1720", "12/158/172", "158", "249"):
        assert not any(ch.isdigit() for ch in mask(secret)), secret


def test_title_year_comes_before_rows_about_earlier_years(tmp_path):
    assert process_file(make_malam_106(str(tmp_path / "f.pdf"))).parsed.tax_year == 2023


@pytest.mark.parametrize("name", PAYROLL)
@pytest.mark.parametrize("scale", (1.2, 2))
def test_small_screenshot(tmp_path, name, scale):
    """Digits of a very small picture may be misread, so there the user is told to compare every amount."""
    import pypdfium2
    pdf = pypdfium2.PdfDocument(PAYROLL[name](str(tmp_path / "f.pdf")))
    pdf[0].render(scale=scale).to_pil().save(str(tmp_path / "small.png"))
    pdf.close()
    emp = process_file(str(tmp_path / "small.png"), forced_type="form_106").parsed
    assert any("התמונה קטנה" in w for w in emp.warnings) == (scale < 1.5)
    if scale == 2:
        assert emp.layout == name and all(EXPECTED[k] == v for k, v in values(emp).items()) and "taxable_income" in emp.fields


def test_single_codes_of_the_spouse_and_no_tax_row(tmp_path):
    amounts = {k: v for k, v in PAYROLL_AMOUNTS.items() if k != "042"}
    emp = process_file(make_michpal_106(str(tmp_path / "f.pdf"), amounts=amounts, spouse=True)).parsed
    assert emp.layout == "michpal_106" and values(emp) == {k: v for k, v in EXPECTED.items() if k != "tax_withheld"}
    assert any("042" in w for w in emp.warnings)


@pytest.mark.parametrize("spouse", (False, True))
def test_small_form_with_one_amount(tmp_path, spouse):
    """A part-time job: only the salary has an amount, and the insured income is an empty cell."""
    path = make_michpal_106(str(tmp_path / "f.pdf"), amounts={"158/172": "9,876", "244/245": None}, spouse=spouse)
    emp = process_file(path).parsed
    assert emp.layout == "michpal_106" and values(emp) == {"taxable_income": Decimal(9876)}


def test_payroll_program_names():
    from form135_builder.form_106_parser import pick_parser
    for text, issuer in (('מערכת מל"ם שכר', "malam_team"), ("מלמ", "malam_team"), ("םלמ", "malam_team"), ("תויגולונכט לפכימ", "michpal"),
                         ("חילן", "hilan"), ("עוקץ מערכות", "oketz"), ("שולם ושולמו", "generic")):
        assert pick_parser([{"full_text": text}]).issuer == issuer, text
    assert mask('מל"ם') == 'מל"ם' and mask("לפכימ") == "לפכימ" and mask("כהן") == "▒▒▒"


def test_old_hebrew_code_page():
    text = "אישור על תשלומים וניכויים ממשכורת"
    old = text.translate({0x5D0 + i: 0xE0 + i for i in range(27)})
    assert is_old_hebrew(old) and decode_old_hebrew(old) == text
    assert not is_old_hebrew(text) and not is_old_hebrew("Élève à l'école où il a été reçu, déjà très âgé, près de là")


def test_reversed_words_that_were_glued_together():
    words = ["משכורתחייבת", "ניכוילקופה", "הכנסהמבוטחת", "ביטוחלאומי"]
    assert looks_reversed([w[::-1] for w in words]) and not looks_reversed(words)


# ---- codes 011/012: the recovery day, or a temporary cut of the wages. New rows, drawn like another row of the same form ----
def with_pay_cut(pages, *amounts, year=2024):
    """The row of 045/086 again, once for each amount, below the last row."""
    for p in pages:
        code = next((w for w in p["words"] if re.search(r"(?<!\d)0?45[/,]0?86|086/045|^086045,?$|^\(?045,?\)?$", w["text"])), None)
        if not code:
            continue
        height = code["bbox"][3] - code["bbox"][1]
        row = [w for w in p["words"] if abs(w["bbox"][1] - code["bbox"][1]) < height * 0.6 and w["text"] != "999"]
        y = max(w["bbox"][3] for w in p["words"])
        for n, amount in enumerate(amounts, 1):
            for w in row:
                text = re.sub(r"\(?0?45,0?86\)?|045/086", "(011,012)" if "," in w["text"] else "011/012", w["text"]).replace("086/045", "012/011").replace("086045", "012011")
                text = re.sub(r"^(\(?)045(,?\)?)$", r"\g<1>011\2", re.sub("^086$", "012", text))
                text = re.sub(r"^(5,274|11,126|2,406)(\.00)?$", amount or "", text)
                if text:
                    x0, top, x1, bottom = w["bbox"]
                    p["words"].append({"text": text, "bbox": [x0, y + n * 2.2 * height + top - code["bbox"][1], x1, y + n * 2.2 * height + bottom - code["bbox"][1]]})
    for p in pages:      # the title
        p["full_text"] = re.sub(r"20(?:19|2[0-4])", str(year), p["full_text"])
        for w in p["words"]:
            w["text"] = re.sub(r"^20(?:19|2[0-4])$", str(year), w["text"])
    return pages


@pytest.mark.parametrize("known", (True, False))
@pytest.mark.parametrize("name", FORMS)
def test_pay_cut_is_read_in_every_layout(pages_of, monkeypatch, name, known):
    whole = values(parse_form_106(pages_of(name), "x"))
    if not known:
        from form135_builder import form_106_parser
        monkeypatch.setattr(form_106_parser, "detect_layout", lambda *a, **k: None)
    for amounts, total in ((("418",), 418), (("418", "1,250"), 1668), ((None,), None)):
        emp = parse_form_106(with_pay_cut(pages_of(name), *amounts), "x")
        assert emp.tax_year == 2024 and (emp.layout == name) is known
        assert values(emp) == {**whole, **({"pay_cut": Decimal(total)} if total else {})}, amounts
    # before 2024 there was no such deduction
    assert values(parse_form_106(with_pay_cut(pages_of(name), "418", year=2023), "x")) == whole


def test_a_pay_cut_row_that_was_not_read_is_told(pages_of):
    pages = with_pay_cut(pages_of("official_106"), "418", None)
    assert not any("011" in w for w in parse_form_106(pages, "x").warnings)       # a text PDF: the cell is empty
    for p in pages:
        p["ocr"] = True
    assert any("011/012" in w and "יותר מפעם אחת" in w for w in parse_form_106(pages, "x").warnings)


def test_pay_cut_reaches_the_form_and_the_right_spouse(pages_of):
    from form135_builder.final_report_builder import build_form135_data
    from form135_builder.models import PersonalDetails
    emp = parse_form_106(with_pay_cut(pages_of("official_106"), "418", "1,250"), "x")
    person = PersonalDetails(marital_status="נשוי/אה")
    emp.owner = "filer"
    assert build_form135_data(2024, person, [emp]).codes["011"] == 1668
    emp.owner = "spouse"
    assert build_form135_data(2024, person, [emp]).codes["012"] == 1668
    emp.tax_year = None
    assert not {"011", "012"} & set(build_form135_data(2023, person, [emp]).codes)
