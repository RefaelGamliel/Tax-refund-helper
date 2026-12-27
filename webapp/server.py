# webapp/server.py
# Local-only API. Stateless: uploaded files are parsed and deleted immediately;
# all user data lives in the browser and is sent back with each request.
import os
import re
import sys
import tempfile
from decimal import Decimal
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from form135_builder.amount_fields import GROUPS as AMOUNT_GROUPS
from form135_builder.checkboxes import GROUPS as CHECKBOX_GROUPS, applicable_checks
from form135_builder.codes import FIELDS_106
from form135_builder.credit_fields import applicable_credits, localities, meta as credit_meta
from form135_builder.final_report_builder import build_form135_data, render_form135
from form135_builder.official_form import render_official
from form135_builder.models import DonationReceipt, EmployerYear, ExtractedField, PersonalDetails
from form135_builder.form_106_parser import GenericForm106Parser
from form135_builder.signature import SignatureError, clean_signature, data_url, decode_png
from form135_builder.section_46_validator import summarize_donations
from form135_builder.tax_calculator import estimate_refund
from form135_builder.tax_years import RESIDENT_BASE_CREDIT_POINTS, TAX_YEARS, supported_years, within_refund_window
from orchestrator import document_classifier as dc
from orchestrator.pipeline import ProcessedDocument, process_file

STATIC = os.path.join(os.path.dirname(__file__), "static")
MAX_SIGNATURE = 20_000_000
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png"}
ISSUERS_HE = {"generic": "כללי", "hilan": "חילן", "malam_team": "מלם-תים",
              "michpal": "מיכפל", "synel": "סינאל"}

app = FastAPI(title="Tax Refund Helper")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def always_current(request, call_next):
    """Without this the browser may keep showing the page from before an update."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return response


@app.get("/")
def index():
    with open(os.path.join(STATIC, "index.html"), encoding="utf-8") as f:
        html = f.read()
    # an address of its own for every version of a script, so an old copy is never used
    return HTMLResponse(re.sub(r'/static/([\w.]+)', lambda m: f"{m.group(0)}?v={os.path.getmtime(os.path.join(STATIC, m.group(1))):.0f}", html))


# ---- serialization -------------------------------------------------------------
def _num(x):
    return None if x is None else float(x)


def employer_json(e: EmployerYear):
    return {
        "source_file": os.path.basename(e.source_file), "employer_name": e.employer_name,
        "employer_tax_file": e.employer_tax_file, "employee_id": e.employee_id,
        "employee_first_name": e.employee_first_name, "employee_last_name": e.employee_last_name,
        "id_hints": e.id_hints,      # for this computer's page only, to tell the couple's forms apart
        "tax_year": e.tax_year, "issuer": e.issuer, "layout": e.layout,
        "issuer_he": e.layout_he or ISSUERS_HE.get(e.issuer, e.issuer),
        "fields": {k: {"value": _num(f.value), "label": f.source_label, "confidence": f.confidence}
                   for k, f in e.fields.items()},
        "warnings": e.warnings,
    }


def receipt_json(r: DonationReceipt):
    return {"source_file": os.path.basename(r.source_file), "amount": _num(r.amount), "date": r.date or "",
            "tax_year": r.tax_year, "institution_number": r.institution_number, "institution_name": r.institution_name,
            "section_46": r.section_46_mentioned,
            "name_lines": r.name_lines, "id_hints": r.id_hints,   # for this computer's page only, to find the donor
            "confidence": r.confidence, "warnings": r.warnings, "pages": r.pages}


@app.get("/api/meta")
def meta():
    return {
        "years": [{"year": y, "verified": TAX_YEARS[y]["verified"], "fileable": within_refund_window(y)}
                  for y in supported_years()],
        "fields": [{"key": k, "he": v["he"], "codes": list(v["codes"])} for k, v in FIELDS_106.items()],
        "checkboxes": CHECKBOX_GROUPS,
        "credits": credit_meta(),
        "amounts": AMOUNT_GROUPS, "localities": localities(),
        "base_credit_points": RESIDENT_BASE_CREDIT_POINTS,
    }


@app.post("/api/documents")
async def documents(files: list[UploadFile] = File(...), password: str = Form(""),
                    doc_type: str = Form("")):
    results = []
    for f in files:
        name = os.path.basename(f.filename or "file")
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOWED_EXT:
            results.append({"source_file": name, "doc_type": dc.UNKNOWN, "doc_type_he": "סוג קובץ לא נתמך",
                            "error": "ניתן להעלות PDF או תמונה (JPG/PNG) בלבד"})
            continue
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(await f.read())
            path = tmp.name
        try:
            forced = doc_type if doc_type in dc.LABELS_HE and doc_type != dc.UNKNOWN else None
            try:
                doc = process_file(path, forced_type=forced, display_name=name, password=password or None)
            except Exception as e:  # parser bug: report it instead of failing the whole request
                doc = ProcessedDocument(source_file=name, doc_type=forced or dc.UNKNOWN,
                                        error=f"שגיאה בניתוח הקובץ: {e}", error_code="parse_error")
        finally:
            os.unlink(path)
        item = {"source_file": name, "doc_type": doc.doc_type,
                "doc_type_he": dc.LABELS_HE[doc.doc_type], "error": doc.error,
                "error_code": doc.error_code}
        if doc.doc_type == dc.FORM_106 and doc.parsed:
            item["employer"] = employer_json(doc.parsed)
        elif doc.doc_type == dc.DONATION_RECEIPT and doc.parsed:
            item["receipts"] = [receipt_json(r) for r in doc.receipts]
        elif doc.doc_type == dc.PAYSLIP:      # not read yet, only told apart by its holder
            tax_file, employee_id = GenericForm106Parser().extract_ids(doc.pages)
            item["payslip"] = {"employee_id": employee_id, "tax_year": GenericForm106Parser().extract_year(doc.pages),
                               "employer_name": GenericForm106Parser().extract_employer_name(doc.pages),
                               "id_hints": GenericForm106Parser.extract_id_hints(doc.pages, tax_file)}
        elif doc.doc_type == dc.ID_APPENDIX and doc.parsed:
            a = doc.parsed
            item["id_appendix"] = {"personal": a.personal, "spouse": a.spouse, "children": a.children,
                                   "warnings": a.warnings}
        results.append(item)
    return results


# ---- calculation requests --------------------------------------------------------
class EmployerIn(BaseModel):
    source_file: str = ""
    owner: Literal["filer", "spouse"] = "filer"
    employer_name: str = ""
    employer_tax_file: str = ""
    tax_year: Optional[int] = None
    fields: dict[str, float] = {}


class ReceiptIn(BaseModel):
    source_file: str = ""
    owner: Literal["filer", "spouse"] = "filer"
    amount: float = 0
    date: str = ""
    include: bool = True


class CalcIn(BaseModel):
    year: int
    employers: list[EmployerIn] = []
    receipts: list[ReceiptIn] = []
    extra_points: float = 0
    personal: dict[str, str] = {}
    checks: list[str] = []
    credits: dict[str, str] = {}
    amounts: dict[str, float] = {}


def _year_of(date_text):
    parts = (date_text or "").replace(".", "/").replace("-", "/").split("/")
    if len(parts) == 3 and parts[-1].isdigit():
        y = int(parts[-1])
        return y + 2000 if y < 100 else y
    return None


def _build(req: CalcIn):
    employers = []
    for e in req.employers:
        if e.tax_year not in (None, req.year):
            continue
        emp = EmployerYear(source_file=e.source_file or "הזנה ידנית", owner=e.owner,
                           employer_name=e.employer_name,
                           employer_tax_file=e.employer_tax_file, tax_year=req.year)
        for key, value in e.fields.items():
            if key in FIELDS_106 and value:
                emp.fields[key] = ExtractedField(key=key, value=Decimal(str(value)),
                                                 source_file=emp.source_file)
        employers.append(emp)
    receipts = [DonationReceipt(source_file=r.source_file or "הזנה ידנית", amount=Decimal(str(r.amount)),
                                date=r.date, tax_year=_year_of(r.date), owner=r.owner)
                for r in req.receipts if r.include and r.amount]
    own = [e for e in employers if e.owner == "filer"]     # the estimate covers the filer only
    income = sum((e.amount("taxable_income") for e in own), Decimal(0))
    withheld = sum((e.amount("tax_withheld") for e in own), Decimal(0))
    via_employer = sum((e.amount("donations_106") for e in own), Decimal(0))
    summary = summarize_donations([r for r in receipts if r.owner == "filer"], req.year, income, via_employer)
    spouse_donations = summarize_donations([r for r in receipts if r.owner == "spouse"], req.year)
    est = estimate_refund(req.year, income, withheld,
                          credit_points=RESIDENT_BASE_CREDIT_POINTS + req.extra_points,
                          donation_credit=summary.credit)
    return employers, summary, est, via_employer, spouse_donations


@app.post("/api/estimate")
def estimate(req: CalcIn):
    _, s, est, via_employer, theirs = _build(req)
    notes = list(s.notes)
    if theirs.total:
        if not s.total and not via_employer:
            notes = []        # "below the minimum" would be about an empty list
        notes.append(f"קבלות של בן/בת הזוג ({theirs.total:,.0f} ₪) נרשמות בקוד 237, ולא נכללות בהערכה הזו")
    return {
        "donations": {"total": _num(s.total), "via_employer": _num(via_employer), "eligible": _num(s.eligible),
                      "credit": _num(s.credit), "notes": notes, "spouse_total": _num(theirs.total),
                      "excluded": [{"source_file": r.source_file, "reason": why} for r, why in s.excluded + theirs.excluded]},
        "estimate": {"income": _num(est.income), "gross_tax": _num(est.gross_tax), "surtax": _num(est.surtax),
                     "credit_points": est.credit_points, "credit_points_value": _num(est.credit_points_value),
                     "donation_credit": _num(est.donation_credit), "tax_due": _num(est.tax_due),
                     "tax_withheld": _num(est.tax_withheld), "refund": _num(est.refund),
                     "verified": est.verified_params,
                     "brackets": [{k: _num(v) for k, v in b.items()} for b in est.breakdown]},
    }


class Form135In(CalcIn):
    """Only this request carries the signatures; the simulator's never does."""
    sign_date: str = ""
    signatures: dict[Literal["filer", "spouse"], str] = {}


@app.post("/api/signature")
async def signature(file: UploadFile = File(...)):
    """A photo of a signature, cleaned for the form. Handled in memory and returned to the page; never saved."""
    content = await file.read(MAX_SIGNATURE + 1)
    if len(content) > MAX_SIGNATURE:
        raise HTTPException(422, "התמונה גדולה מדי")
    try:
        return {"image": data_url(clean_signature(content))}
    except SignatureError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/form135")
def form135(req: Form135In):
    employers, s, est, _, theirs = _build(req)
    known = PersonalDetails.__dataclass_fields__
    personal = PersonalDetails(**{k: v for k, v in req.personal.items() if k in known})
    try:
        data = build_form135_data(req.year, personal, employers, s, est, checks=req.checks,
                                  credits=req.credits, amounts=req.amounts, spouse_donations=theirs)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    data.sign_date = req.sign_date
    data.signatures = {who: decode_png(image) for who, image in req.signatures.items()}
    pdf, mode = render_form135(data)
    missing = getattr(render_official, "last_missing_codes", []) if mode != "summary" else []
    return Response(pdf, media_type="application/pdf",
                    headers={"X-Form-Mode": mode, "X-Missing-Codes": ", ".join(missing),
                             "Content-Disposition": f'attachment; filename="form135_{req.year}.pdf"'})


# ---- official simulator ------------------------------------------------------------
@app.post("/api/simulator")
def open_official_simulator(req: CalcIn):
    """Opens the Tax Authority simulator in a browser window on this computer, pre-filled.
    Sent to the site: amounts by code, marital status, sex, birth year/month and the credit-point
    details listed in simulator/details.py and wizards.py, the tax-benefit locality included.
    No names, ID numbers, contact, home address or bank details."""
    from simulator import official
    from simulator.details import build_details, manual_reminders
    employers, s, est, _, theirs = _build(req)
    status = req.personal.get("marital_status", "")
    try:
        data = build_form135_data(req.year, PersonalDetails(marital_status=status), employers, s,
                                  amounts=req.amounts, spouse_donations=theirs)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    codes = {k: float(v) for k, v in data.codes.items() if v}
    married = True if status == "נשוי/אה" else (False if status else None)
    try:
        checks = applicable_checks(req.checks, bool(married))
        credits = applicable_credits(req.credits, bool(married), checks, req.year)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not _playwright_available():
        return {"started": False, "error": "playwright_missing", "python": sys.executable}
    started = official.start_in_background(req.year, codes, married, official.people_from_personal(req.personal),
                                           build_details(checks, credits, bool(married), codes))
    return {"started": started, "codes": sorted(codes), "manual": manual_reminders(credits), "url": official.simulator_url(req.year)}


def _playwright_available():
    import importlib
    importlib.invalidate_caches()   # notice a package installed after the server started
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


@app.post("/api/simulator/install")
def install_playwright():
    """Installs Playwright into the same Python that runs this app (user-initiated, local only)."""
    import subprocess
    if _playwright_available():
        return {"ok": True}
    proc = subprocess.run([sys.executable, "-m", "pip", "install", "playwright"],
                          capture_output=True, text=True, timeout=600)
    ok = proc.returncode == 0 and _playwright_available()
    return {"ok": ok, "python": sys.executable, "output": (proc.stdout + proc.stderr)[-1500:]}


@app.post("/api/simulator/install-browser")
def install_browser():
    """Downloads Playwright's Chromium, for computers without Google Chrome."""
    import subprocess
    proc = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                          capture_output=True, text=True, timeout=900)
    return {"ok": proc.returncode == 0, "output": (proc.stdout + proc.stderr)[-1500:]}


@app.get("/api/simulator/status")
def simulator_status():
    from simulator import official
    return official.status()
