# form135_builder/final_report_builder.py
# Aggregates everything into Form 135 data (code -> amount) and renders a PDF.
#
# Two output modes:
#  1. Official template: if form135_builder/templates/form135_<year>.pdf exists
#     and has fillable (AcroForm) fields, and a field map
#     form135_builder/templates/fields_<year>.json maps our keys/codes to its
#     field names, the official form is filled.
#  2. Otherwise: a summary sheet listing every Form 135 code and amount, with
#     the personal details, to copy into the official form / online filing.
import io
import json
import os
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from .amount_fields import ROWS as AMOUNT_ROWS, applicable_amounts
from .checkboxes import applicable_checks
from .codes import DONATIONS_135_CODES, FIELDS_106
from .credit_fields import applicable_credits

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\david.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


@dataclass
class Form135Data:
    tax_year: int
    personal: dict
    codes: dict = field(default_factory=dict)       # "158" -> Decimal
    code_labels: dict = field(default_factory=dict)  # "158" -> Hebrew description
    employers: list = field(default_factory=list)   # [{name, tax_file, income, tax}]
    sources: dict = field(default_factory=dict)     # "158" -> ["file: value", ...]
    estimate: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)      # boxes to mark, keys from checkboxes.py
    credits: dict = field(default_factory=dict)     # numbers and dates, keys from credit_fields.py
    sign_date: str = ""                             # yyyy-mm-dd, the date the form was filled
    signatures: dict = field(default_factory=dict)  # "filer" / "spouse" -> PNG bytes


def build_form135_data(tax_year, personal, employers, donation_summary=None, estimate=None, checks=(),
                       credits=None, amounts=None, spouse_donations=None):
    data = Form135Data(tax_year=tax_year,
                       personal=asdict(personal) if hasattr(personal, "__dataclass_fields__") else dict(personal))
    married = data.personal.get("marital_status") == "נשוי/אה"
    data.checks = applicable_checks(checks, married)
    data.credits = applicable_credits(credits, married, data.checks, tax_year)
    for emp in employers:
        if emp.tax_year not in (None, tax_year):
            continue
        spouse = emp.owner == "spouse"
        if spouse and not married:
            continue
        for key, f in emp.fields.items():
            codes = FIELDS_106[key]["codes"]
            code = codes[-1] if spouse else codes[0]
            data.codes[code] = data.codes.get(code, Decimal(0)) + Decimal(f.value)
            data.code_labels[code] = FIELDS_106[key]["he"]
            data.sources.setdefault(code, []).append(f"{f.value:,.0f} — {_ltr(os.path.basename(f.source_file))}")
        data.employers.append({
            "name": emp.employer_name, "tax_file": emp.employer_tax_file,
            "income": emp.amount("taxable_income"), "tax": emp.amount("tax_withheld"), "owner": emp.owner,
        })
    for code, summary in zip(DONATIONS_135_CODES, (donation_summary, spouse_donations if married else None)):
        if not summary or not summary.total:
            continue
        data.codes[code] = data.codes.get(code, Decimal(0)) + summary.total
        data.code_labels[code] = "תרומות לפי סעיף 46"
        data.sources.setdefault(code, []).append(f"{len(summary.included)} קבלות: {summary.total:,.0f}")
    for code, amount in applicable_amounts(amounts, married, tax_year).items():
        data.codes[code] = amount
        data.code_labels[code] = AMOUNT_ROWS[code][0]["he"]
    if estimate is not None:
        data.estimate = {"tax_due": estimate.tax_due, "withheld": estimate.tax_withheld,
                         "refund": estimate.refund}
    return data


def _ltr(text):
    """Wrap Latin text (file names) so bidi reordering keeps it intact."""
    return f"\u202a{text}\u202c"


# ---- rendering -----------------------------------------------------------------
def _find_font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("No font with Hebrew support found; set one in FONT_CANDIDATES")


def _rtl(text):
    from bidi.algorithm import get_display
    return get_display(str(text))


def render_summary_pdf(data: Form135Data) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("Heb", _find_font()))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    right = width - 40
    y = height - 50

    def line(text, size=11, dy=18, x=None):
        nonlocal y
        if y < 60:
            c.showPage()
            y = height - 50
        c.setFont("Heb", size)
        c.drawRightString(x or right, y, _rtl(text))
        y -= dy

    line(f"ריכוז נתונים לטופס 135 — שנת המס {data.tax_year}", 16, 26)
    line("דוח לשכיר לבקשת החזר מס. יש להעתיק את הנתונים לטופס הרשמי / להגשה המקוונת.", 9, 22)

    line("פרטים אישיים", 13, 20)
    p = data.personal
    labels = [("first_name", "שם פרטי"), ("last_name", "שם משפחה"), ("id_number", "מספר זהות"),
              ("birth_date", "תאריך לידה"), ("address", "כתובת"), ("city", "יישוב"),
              ("zip_code", "מיקוד"), ("phone", "טלפון"), ("marital_status", "מצב משפחתי"),
              ("bank_name", "בנק"), ("bank_branch", "סניף"), ("bank_account", "מספר חשבון")]
    for key, he in labels:
        if p.get(key):
            line(f"{he}: {p[key]}", 10, 15)
    y -= 8

    line("מעסיקים", 13, 20)
    for e in data.employers:
        line(f"{e['name'] or 'מעסיק'} | תיק ניכויים {e['tax_file'] or '-'} | "
             f"הכנסה {e['income']:,.0f} | מס {e['tax']:,.0f}", 10, 15)
    y -= 8

    line("סכומים לפי קוד", 13, 20)
    c.setFont("Heb", 10)
    for code in sorted(data.codes):
        line(f"קוד {code} — {data.code_labels.get(code, '')}", 10, 13)
        c.setFont("Heb", 10)
        c.drawString(50, y + 13, f"{data.codes[code]:,.0f}")
        for src in data.sources.get(code, []):
            line(f"מקור: {src}", 8, 12, right - 15)
        y -= 4

    if data.estimate:
        y -= 8
        line("הערכת החזר (משוערת, לא מחייבת)", 13, 20)
        e = data.estimate
        line(f"מס שנוכה: {e['withheld']:,.0f} | מס מחושב: {e['tax_due']:,.0f} | "
             f"{'החזר' if e['refund'] >= 0 else 'חוב'} משוער: {abs(e['refund']):,.0f} ₪", 10, 16)

    y -= 10
    line("הכלי הוא עזר בלבד ואינו ייעוץ מס. יש לבדוק את כל הנתונים לפני ההגשה.", 8, 12)
    c.save()
    return buf.getvalue()


def template_paths(year):
    return (os.path.join(TEMPLATES_DIR, f"form135_{year}.pdf"),
            os.path.join(TEMPLATES_DIR, f"fields_{year}.json"))


def list_template_fields(template_path):
    """Helper for building a field map: returns the official form's field names."""
    from pypdf import PdfReader
    return sorted((PdfReader(template_path).get_fields() or {}).keys())


def fill_official_template(data: Form135Data, template_path, field_map_path) -> bytes:
    """field map JSON: {"personal.first_name": "<pdf field>", "code.158": "<pdf field>", ...}"""
    from pypdf import PdfReader, PdfWriter
    with open(field_map_path, encoding="utf-8") as f:
        fmap = json.load(f)
    values = {}
    for ours, pdf_field in fmap.items():
        kind, _, name = ours.partition(".")
        if kind == "personal" and data.personal.get(name):
            values[pdf_field] = str(data.personal[name])
        elif kind == "code" and name in data.codes:
            values[pdf_field] = f"{data.codes[name]:.0f}"
    reader = PdfReader(template_path)
    writer = PdfWriter()
    writer.append(reader)
    for page in writer.pages:
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def render_form135(data: Form135Data):
    """Returns (pdf_bytes, mode).

    mode: 'official' — the official form of that year, filled
          'official_adapted' — the official form of another year, year replaced
          'summary' — no template available; a summary sheet by code
    """
    from .official_form import pick_template, render_official
    template_year = pick_template(data.tax_year)
    if template_year is not None:
        pdf = render_official(data, template_year)
        return pdf, "official" if template_year == data.tax_year else "official_adapted"
    return render_summary_pdf(data), "summary"
