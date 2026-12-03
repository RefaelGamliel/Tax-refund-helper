# ui/app.py — run with:  streamlit run ui/app.py
# Everything runs locally; uploaded files are written to a temp file only for
# the duration of text extraction and deleted right after.
import os
import sys
import tempfile
from collections import Counter
from decimal import Decimal

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from form135_builder.codes import FIELDS_106  # noqa: E402
from form135_builder.final_report_builder import build_form135_data, render_form135  # noqa: E402
from form135_builder.models import DonationReceipt, ExtractedField, PersonalDetails  # noqa: E402
from form135_builder.section_46_validator import summarize_donations  # noqa: E402
from form135_builder.tax_calculator import estimate_refund  # noqa: E402
from form135_builder.tax_years import RESIDENT_BASE_CREDIT_POINTS, get_year, supported_years  # noqa: E402
from orchestrator import document_classifier as dc  # noqa: E402
from orchestrator.pipeline import process_file  # noqa: E402

st.set_page_config(page_title="מחולל טופס 135", page_icon="📄", layout="wide")
st.markdown("""<style>
  .stApp, .stMarkdown, .stTextInput, .stNumberInput, .stSelectbox, .stDateInput,
  .stDataFrame, .stAlert, label, p, h1, h2, h3 { direction: rtl; text-align: right; }
  input { direction: rtl; }
</style>""", unsafe_allow_html=True)

st.title("מערכת אוטומטית להכנת טופס 135")
st.caption("כל הנתונים נשארים על המחשב שלך. הכלי הוא עזר בלבד ואינו ייעוץ מס.")

ss = st.session_state
ss.setdefault("docs", {})  # upload key -> ProcessedDocument

# ---- 1. tax year & uploads ---------------------------------------------------------
st.header("1. שנת מס והעלאת מסמכים")
uploaded = st.file_uploader(
    "גרור לכאן טפסי 106 וקבלות על תרומות (PDF או תמונה)",
    accept_multiple_files=True, type=["pdf", "jpg", "jpeg", "png"])

current_keys = set()
for f in uploaded or []:
    key = f"{f.name}:{f.size}"
    current_keys.add(key)
    if key in ss.docs:
        continue
    with st.spinner(f"מעבד את {f.name}..."):
        suffix = os.path.splitext(f.name)[1]
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(f.getbuffer())
            tmp_path = tmp.name
        try:
            ss.docs[key] = process_file(tmp_path, display_name=f.name)
        finally:
            os.unlink(tmp_path)
for key in list(ss.docs):
    if key not in current_keys:
        del ss.docs[key]

docs = list(ss.docs.values())
if docs:
    st.subheader("מסמכים שזוהו")
    for d in docs:
        icon = "⚠️" if d.error or d.doc_type == dc.UNKNOWN else "✅"
        st.write(f"{icon} **{d.source_file}** — {dc.LABELS_HE[d.doc_type]}"
                 + (f" ({d.error})" if d.error else ""))
        if d.parsed is not None:
            for w in getattr(d.parsed, "warnings", []):
                st.caption(f"⚠️ {w}")

employers = [d.parsed for d in docs if d.doc_type == dc.FORM_106 and d.parsed]
receipts = [d.parsed for d in docs if d.doc_type == dc.DONATION_RECEIPT and d.parsed]

# Default the tax year to the year most of the uploaded 106 forms belong to
years = supported_years()
detected = Counter(e.tax_year for e in employers if e.tax_year in years)
default_year = detected.most_common(1)[0][0] if detected else years[-1]
tax_year = st.selectbox("שנת המס", years, index=years.index(default_year),
                        help="נבחרה אוטומטית לפי טפסי 106 שהועלו")
if len(detected) > 1:
    st.info("הועלו טפסי 106 מכמה שנים. כל שנה מוגשת בטופס 135 נפרד — בחר את השנה להכנה.")
if not get_year(tax_year)["verified"]:
    st.warning(f"נתוני המס של {tax_year} (מדרגות, נקודת זיכוי, מינימום תרומות) טרם אומתו מול מקור רשמי — "
               "הערכת ההחזר עלולה להיות לא מדויקת.")

# ---- 2. income from Form 106 ----------------------------------------------------------
st.header("2. הכנסות וניכויים (מטופסי 106)")
st.write("הסכומים נשלפו אוטומטית. אפשר לתקן כל ערך ידנית.")
other_year = [e for e in employers if e.tax_year not in (None, tax_year)]
if other_year:
    st.info("טפסים משנה אחרת לא נכללים: " + ", ".join(f"{e.source_file} ({e.tax_year})" for e in other_year))
employers = [e for e in employers if e.tax_year in (None, tax_year)]

if not employers:
    st.caption("לא הועלו טפסי 106 לשנה זו. אפשר להזין ידנית:")
    manual = {}
    c1, c2 = st.columns(2)
    manual["taxable_income"] = c1.number_input("הכנסה ממשכורת (קוד 158/172)", min_value=0, step=1000)
    manual["tax_withheld"] = c2.number_input("מס שנוכה במקור (קוד 042)", min_value=0, step=100)
else:
    for i, emp in enumerate(employers):
        with st.expander(f"{emp.employer_name or 'מעסיק'} — {emp.source_file}", expanded=True):
            st.caption(f"תיק ניכויים: {emp.employer_tax_file or 'לא זוהה'} | "
                       f"פורמט: {emp.issuer} | שנה: {emp.tax_year or 'לא זוהתה'}")
            cols = st.columns(3)
            for j, (key, spec) in enumerate(FIELDS_106.items()):
                current = emp.fields.get(key)
                value = cols[j % 3].number_input(
                    f"{spec['he']} ({'/'.join(spec['codes'])})",
                    value=int(current.value) if current else 0, min_value=0, step=100,
                    key=f"emp{i}_{key}",
                    help=current.source_label if current else "לא נמצא בטופס")
                if value or current:
                    emp.fields[key] = ExtractedField(
                        key=key, value=Decimal(value), source_file=emp.source_file,
                        source_label=current.source_label if current else "הוזן ידנית",
                        confidence=current.confidence if current and current.value == value else 1.0)

total_income = sum((e.amount("taxable_income") for e in employers), Decimal(0)) if employers \
    else Decimal(manual["taxable_income"])
total_tax = sum((e.amount("tax_withheld") for e in employers), Decimal(0)) if employers \
    else Decimal(manual["tax_withheld"])
donations_106 = sum((e.amount("donations_106") for e in employers), Decimal(0))
if len(employers) > 1:
    st.success(f"סה\"כ מ-{len(employers)} מעסיקים: הכנסה {total_income:,.0f} ₪, מס שנוכה {total_tax:,.0f} ₪")

# ---- 3. donations ---------------------------------------------------------------------
st.header("3. תרומות (סעיף 46)")
rows = [{"קובץ": r.source_file, "סכום": float(r.amount or 0), "תאריך": r.date or "",
         "מס' מוסד": r.institution_number, "סעיף 46": r.section_46_mentioned, "לכלול": True}
        for r in receipts]
if rows:
    edited = st.data_editor(rows, num_rows="dynamic", width="stretch", key="donations")
else:
    st.caption("לא הועלו קבלות. אפשר להוסיף שורות ידנית:")
    edited = st.data_editor([{"קובץ": "", "סכום": 0.0, "תאריך": "", "מס' מוסד": "",
                              "סעיף 46": True, "לכלול": False}],
                            num_rows="dynamic", width="stretch", key="donations_manual")
def _year_of(date_text):
    parts = (date_text or "").replace(".", "/").replace("-", "/").split("/")
    return int(parts[-1]) if len(parts) == 3 and parts[-1].isdigit() and len(parts[-1]) == 4 else None


final_receipts = [DonationReceipt(source_file=row.get("קובץ") or "ידני",
                                  amount=Decimal(str(row.get("סכום") or 0)), date=row.get("תאריך"),
                                  tax_year=_year_of(row.get("תאריך")))
                  for row in edited if row.get("לכלול") and row.get("סכום")]
summary = summarize_donations(final_receipts, tax_year, total_income, donations_106)
c1, c2, c3 = st.columns(3)
c1.metric("סה\"כ מקבלות", f"{summary.total:,.0f} ₪")
c2.metric("דרך המעסיק (106)", f"{donations_106:,.0f} ₪")
c3.metric("זיכוי משוער (35%)", f"{summary.credit:,.0f} ₪")
for n in summary.notes:
    st.caption(f"ℹ️ {n}")
for r, reason in summary.excluded:
    st.caption(f"⚠️ {r.source_file} לא נכללה: {reason}")

# ---- 4. personal details ------------------------------------------------------------------
st.header("4. פרטים אישיים")
detected_id = next((e.employee_id for e in employers if e.employee_id), "")
c1, c2, c3 = st.columns(3)
personal = PersonalDetails(
    first_name=c1.text_input("שם פרטי"),
    last_name=c2.text_input("שם משפחה"),
    id_number=c3.text_input("מספר ת.ז.", value=detected_id),
    birth_date=str(c1.date_input("תאריך לידה", value=None, format="DD/MM/YYYY") or ""),
    address=c2.text_input("רחוב ומספר בית"),
    city=c3.text_input("יישוב"),
    zip_code=c1.text_input("מיקוד"),
    phone=c2.text_input("טלפון"),
    marital_status=c3.selectbox("מצב משפחתי", ["", "רווק/ה", "נשוי/אה", "גרוש/ה", "אלמן/ה"]),
)
st.subheader("חשבון בנק להחזר")
c1, c2, c3 = st.columns(3)
personal.bank_name = c1.text_input("בנק")
personal.bank_branch = c2.text_input("סניף")
personal.bank_account = c3.text_input("מספר חשבון")

# ---- 5. estimate --------------------------------------------------------------------------
st.header("5. בדיקת כדאיות")
extra_points = st.number_input(
    "נקודות זיכוי נוספות (מעבר ל-2.25 של תושב/ת ישראל: ילדים, תואר, שחרור משירות וכו')",
    min_value=0.0, step=0.25, value=0.0)
estimate = estimate_refund(tax_year, total_income, total_tax,
                           credit_points=RESIDENT_BASE_CREDIT_POINTS + extra_points,
                           donation_credit=summary.credit)
c1, c2, c3 = st.columns(3)
c1.metric("מס שנוכה", f"{estimate.tax_withheld:,.0f} ₪")
c2.metric("מס מחושב", f"{estimate.tax_due:,.0f} ₪")
c3.metric("החזר משוער" if estimate.refund >= 0 else "חוב משוער", f"{abs(estimate.refund):,.0f} ₪")
with st.expander("פירוט החישוב"):
    for text, amount in estimate.breakdown:
        st.write(f"{text}: {amount:,.0f} ₪")
    st.write(f"מס יסף: {estimate.surtax:,.0f} ₪")
    st.write(f"נקודות זיכוי ({estimate.credit_points}): -{estimate.credit_points_value:,.0f} ₪")
    st.write(f"זיכוי תרומות: -{estimate.donation_credit:,.0f} ₪")
    st.caption("הערכה פשוטה: לא כולל זיכויים על פנסיה/ביטוח חיים, הכנסות הון ועוד. "
               "לבדיקה מלאה מומלץ להשוות לסימולטור של רשות המסים.")

# ---- 6. generate ---------------------------------------------------------------------------
st.header("6. הפקת טופס 135")
missing = [label for label, v in [("שם פרטי", personal.first_name), ("שם משפחה", personal.last_name),
                                  ("מספר ת.ז.", personal.id_number), ("מצב משפחתי", personal.marital_status)]
           if not v]
if missing:
    st.info("שדות חסרים: " + ", ".join(missing))
if st.button("הפק טופס 135", type="primary", width="stretch", disabled=bool(missing)):
    data = build_form135_data(tax_year, personal, employers, summary, estimate)
    if not employers:
        data.codes.update({"158": total_income, "042": total_tax})
        data.code_labels.update({"158": "הכנסה ממשכורת", "042": "מס שנוכה במקור"})
    pdf, mode = render_form135(data)
    if mode == "summary":
        st.info("אין עדיין תבנית רשמית של טופס 135 לשנה זו — הופק דף ריכוז נתונים להעתקה לטופס.")
    st.download_button("הורד PDF", pdf, file_name=f"form135_{tax_year}.pdf", mime="application/pdf")
