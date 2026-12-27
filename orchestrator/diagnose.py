# orchestrator/diagnose.py
# Builds an ANONYMIZED report on why a document is or isn't read correctly.
#
#   python -m orchestrator.diagnose <file> [--password PW]
#
# The report keeps the layout (lines, word positions), Form 135 codes, years and
# known form vocabulary. Every other number becomes '#' (shape kept: ###,###.##)
# and every other word becomes '▒' blocks, so names, ID numbers, addresses and
# amounts do not appear. Review the file before sharing it anyway.
import argparse
import os
import re
import sys
from functools import lru_cache

from form135_builder import registry
from form135_builder.codes import CODE_TO_KEY
from form135_builder.form_106_parser import israeli_id_valid
from orchestrator import document_classifier as dc
from orchestrator.pipeline import process_file

TEMPLATES = os.path.join(os.path.dirname(__file__), "..", "form135_builder", "templates")

EXTRA_VOCAB = """
טופס 106 לשנת המס שנת מעביד המעביד מעסיק המעסיק שם כתובת תיק ניכויים מספר זהות ת.ז עובד העובד
הכנסה חייבת ממשכורת משכורת מס הכנסה שנוכה ניכוי קופת גמל לקצבה קרן השתלמות פנסיה ביטוח חיים
תרומות תרומה סעיף 46 47 45א הפרשות המעביד הכנסה מבוטחת קצבה פיצויים נקודות זיכוי זיכוי סה"כ סך הכל
תשלומים חודשים חודשי עבודה ברוטו נטו שכר דמי הבראה מילואים לידה אבטלה פטור פטורה תושב אזור
שווי רכב טלפון ארוחות זקיפה זקיפת ביטוח לאומי בריאות מס מעסיק בן זוג בת זוג רשום הרשום
ספח תעודת זהות מרשם האוכלוסין מצב אישי משפחתי מין מען יישוב ישוב רחוב בית מיקוד לאום ילדים הילדים פרטי
פרטים אישיים האב האם לידה הלידה לועזי עברי משפחה פרטי קודם בן/בת הזוג
המשפחה הפרטי הקודם הקודמים הזהות התעודה בעל חתימת תמצית רישום שמות ילד ילדה ילד/ילדה ילדיו הבן הבת הבן/הבת בן/בת
הורה ההורה השני הסב סב אב אם כתובת הכתובת המען הרחוב היישוב הישוב הבית כניסה קומה דירה סמל הנפקה ההנפקה הנפקת
תוקף בתוקף עברי העברי הלועזי המין הלאום אזרחות האזרחות אזרח מעמד דת ארץ מדינת ישראל רשות האוכלוסין וההגירה
משרד הפנים מיום ביום מתאריך עד המחזיק המחזיקה הרשום רשומים פרטי אישיים כתובתו שינוי שם סטטוס גיל קודמים דיגיטלי
חשבון החשבון בנק הבנק סניף הסניף ניהול אישור מאשרים בזאת לכל מאן דבעי שלמו לפקודת IBAN בעל בעלי החשבונות
תושבות תושב/ת מזכה מועצה אזורית מקומית עיריה 1312 1312א שחרור השחרור תעודת גיוס הגיוס שירות השירות סדיר לאומי צה"ל צבא הגנה לישראל
תואר ראשון שני שלישי אקדמי מקצוע לימודים הלימודים סיום סיים סיימה זכאות זכאי זכאית לתואר 119 תוספת פעילות רמה א
עולה עלייה העלייה חוזר חזרה החזרה 127 116א 116ד 161 867 857 837
הפועלים פועלים דיסקונט טפחות הבינלאומי בינלאומי מרכנתיל יהב מסד פאגי פאג"י מוניציפל פפר זירו בנקאות טלפונית דיגיטלית סניפי הסניפים לקוחות שירות מוקד
עמוד מתוך תאריך הפקה הופק ע"י חילן מלם תים מיכפל סינאל שקלים ש"ח ₪ קוד שדה בטופס 135 1301
""".split()


# On the blank form these are only options, but on an ID appendix they are the holder's details
PERSONAL_WORDS = re.compile("רווק|נשוי|נשוא|גרוש|אלמן|אלמנ|פרוד|זכר|נקבה")


@lru_cache(maxsize=1)
def vocabulary():
    words = set(EXTRA_VOCAB)
    try:
        import pdfplumber
        for name in os.listdir(TEMPLATES):
            if name.endswith(".pdf"):
                with pdfplumber.open(os.path.join(TEMPLATES, name)) as pdf:
                    for page in pdf.pages:
                        words.update(w["text"] for w in page.extract_words())
    except Exception:
        pass
    from text_extractor.hebrew import fix_word
    words |= {fix_word(w) for w in words}
    return {t for t in (w.strip(":;,.()") for w in words if w) if not PERSONAL_WORDS.search(t)}


def mask(token):
    t = token.strip()
    m = re.fullmatch(r"\(?(\d{3})(?:/(\d{3}))?\)?", t)
    if m and any(c in CODE_TO_KEY for c in m.groups() if c):
        return t
    if re.fullmatch(r"\(\d{3}/\d{3}\)", t):   # a printed code pair, even one we don't know
        return t
    if re.fullmatch(r"20[0-3]\d", t):
        return t
    if re.fullmatch(r"\*\d{4}|\d{4}\*", t):   # the public service number of a bank or an office
        return t
    core = t.strip(":;,.()\"'")
    if core in {"106", "135", "1301", "46", "47", "45א"}:
        return t
    if core in vocabulary() and not re.search(r"\d", core):
        return t
    out = []
    for ch in t:
        if ch.isdigit():
            out.append("#")
        elif ch.isalpha():
            out.append("▒")
        else:
            out.append(ch)
    return "".join(out)


def mask_numbers(text):
    """Hide every number in one of our own messages, except Form 135 codes."""
    def repl(m):
        t = m.group(0)
        if re.fullmatch(r"\d{3}", t) and t in CODE_TO_KEY:
            return t
        return re.sub(r"\d", "#", t)
    return re.sub(r"\d(?:[\d,.]*\d)?", repl, text)


def _lines(words):
    rows = []
    for w in sorted(words, key=lambda w: (w["bbox"][1] + w["bbox"][3]) / 2):
        cy = (w["bbox"][1] + w["bbox"][3]) / 2
        if rows and abs(rows[-1][0] - cy) <= 3:
            rows[-1][1].append(w)
        else:
            rows.append([cy, [w]])
    return rows


def report(path, password=None, forced_type=None):
    out = []
    p = out.append
    p(f"file type: {os.path.splitext(path)[1].lower()}  size: {os.path.getsize(path)} bytes")
    try:
        from text_extractor.native_pdf_engine import extract_text_from_native_pdf, garbled_ratio, scrambled_ratio
        if path.lower().endswith(".pdf"):
            native = extract_text_from_native_pdf(path, password)
            text = "\n".join(pg["full_text"] for pg in native)
            p(f"native text layer: {len(native)} pages, {len(text.strip())} chars, "
              f"{sum(len(pg['words']) for pg in native)} words, garbled ratio {garbled_ratio(text):.2f}, "
              f"scrambled ratio {scrambled_ratio(text):.2f}")
    except Exception as e:
        p(f"native text layer: ERROR {type(e).__name__}")   # the message may contain the path

    doc = process_file(path, forced_type=forced_type, password=password, display_name=os.path.basename(path))
    p(f"classified as: {doc.doc_type}  error_code: {doc.error_code or '-'}")
    if doc.error and doc.error_code != "unreadable":   # that one embeds the raw exception
        p(f"error: {doc.error}")
    if doc.pages:
        text = "\n".join(pg.get("full_text") or "" for pg in doc.pages)
        scores = {k: v for k, v in dc.scores(text).items()}
        p(f"classifier scores: {scores}")
        p(f"OCR used: {any(pg.get('ocr') for pg in doc.pages)}  "
          f"hebrew reversed fixed: {[pg.get('hebrew_reversed_fixed', False) for pg in doc.pages]}")
    if doc.parsed is not None and hasattr(doc.parsed, "fields"):
        e = doc.parsed
        p(f"layout: {e.layout or 'unknown'}  vendor: {e.issuer}  year: {e.tax_year}  tax file found: {bool(e.employer_tax_file)}  "
          f"employee id found: {bool(e.employee_id)}  possible ids: {len(e.id_hints)}  employer name: {mask_label(e.employer_name) or '-'}")
        for k, f in e.fields.items():
            p(f"  field {k}: {mask(str(f.value))}  via {mask_label(f.source_label)}")
        for w in e.warnings:
            p(f"  warning: {mask_numbers(w)}")

    if doc.doc_type == dc.DONATION_RECEIPT and doc.parsed is not None:   # shapes and counts, never the values
        from form135_builder.amounts import parse_amount
        if len(doc.receipts) > 1:
            p(f"receipts in this file: {len(doc.receipts)}")
        for r in doc.receipts or [doc.parsed]:
            pages = [pg for pg in doc.pages if not r.pages or pg["page_num"] in r.pages]
            texts = [w["text"].strip(":;()") for pg in pages for w in pg.get("words", [])]
            money = [parse_amount(t) for t in texts if re.fullmatch(r"₪?[\d,]+\.\d\d", t)]
            dates = [t for t in texts if re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", t)]
            if r.pages:
                p(f" receipt on pages {r.pages}")
            p(f"receipt: amount {mask(str(r.amount))} (confidence {r.confidence}), printed as money {money.count(r.amount)} "
              f"of {len(money)} times, larger ones: {sum(bool(m and r.amount and m > r.amount) for m in money)}")
            p(f"  year {r.tax_year}, dates printed: {len(dates)}, different: {len(set(dates))}, years: {sorted({t[-4:] for t in dates})}")
            p(f"  institution number found: {bool(r.institution_number)}, starts with 58: {r.institution_number.startswith('58')}, "
              f"section 46: {r.section_46_mentioned}, other possible ids: {len(r.id_hints)}, "
              f"institution name: {mask_label(r.institution_name) or '-'}")
            p(f"  name source: {r.name_source or '-'}, in the official registry: {registry.is_official(r.institution_name)}")
            for w in r.warnings:
                p(f"  warning: {mask_numbers(w)}")

    if doc.doc_type == dc.ID_APPENDIX and doc.parsed is not None:   # which details were found, never their values
        a = doc.parsed
        p(f"headings: {a.sections}  holder: {sorted(a.personal)}  spouse: {sorted(a.spouse)}  "
          f"children with a birth date: {len(a.children)}")
        for w in a.warnings:
            p(f"  warning: {w}")

    if doc.doc_type in dc.SUPPORT and doc.parsed is not None:   # which details were found, never their values
        s = doc.parsed
        p(f"supporting document: details {sorted(s.details)}  id found: {bool(s.employee_id)}  possible ids: {len(s.id_hints)}")
        if "btl_income" in s.details:
            p(f"  tax withheld: {'not read' if 'btl_tax' not in s.details else 'none' if s.details['btl_tax'] == '0' else 'found'}")
        for w in s.warnings:
            p(f"  warning: {w}")

    for pg in doc.pages:
        for w in pg.get("words", []):
            if re.fullmatch(r"\d{8,9}", w["text"]):   # says only whether it could be an ID
                p(f"ID-length number: page {pg['page_num']} y={(w['bbox'][1] + w['bbox'][3]) / 2:.1f} "
                  f"digits={len(w['text'])} checksum ok: {israeli_id_valid(w['text'])}")

    for pg in doc.pages:
        p(f"\n===== page {pg['page_num']} (words with x position, right to left) =====")
        for cy, ws in _lines(pg.get("words", [])):
            ws.sort(key=lambda w: -w["bbox"][2])
            p(f"y={cy:6.1f} | " + "  ".join(f"{w['bbox'][2]:.0f}:{mask(w['text'])}" for w in ws))
    return "\n".join(out)


def compare(paths) -> str:
    """Whose documents are these? Every ID and name becomes a letter, the same letter for the same value."""
    seen = {"id": {}, "name": {}}

    def letter(kind, value):
        value = str(value or "").strip()
        return seen[kind].setdefault(value, chr(ord("A") + len(seen[kind]))) if value else "-"

    out = []
    for n, path in enumerate(paths, 1):
        doc = process_file(path, display_name="")
        e = doc.parsed
        line = f"{n}. {doc.doc_type}"
        if doc.doc_type == dc.FORM_106 and e:
            others = [letter("id", h.zfill(9)) for h in e.id_hints if h.zfill(9) != e.employee_id]
            line += (f": holder id {letter('id', e.employee_id)}, first name {letter('name', e.employee_first_name)}, "
                     f"last name {letter('name', e.employee_last_name)}, other id-like numbers {others}")
        elif doc.doc_type == dc.ID_APPENDIX and e:
            for who, p in (("holder", e.personal), ("spouse", e.spouse)):
                line += (f"; {who}: id {letter('id', p.get('id_number'))} (checksum {israeli_id_valid(p.get('id_number', ''))}), "
                         f"first name {letter('name', p.get('first_name'))}, last name {letter('name', p.get('last_name'))}")
        out.append(line)
    return "\n".join(out)


def mask_label(label):
    return " ".join(mask(t) for t in label.split())


def main(argv=None):
    ap = argparse.ArgumentParser(description="Anonymized diagnostics for a document")
    ap.add_argument("file", nargs="+", help="several files: only compare whose they are")
    ap.add_argument("--password", default=None)
    ap.add_argument("--out", default=None, help="output file (default: diagnose_<name>.txt)")
    args = ap.parse_args(argv)
    several = len(args.file) > 1
    text = compare(args.file) if several else report(args.file[0], args.password)
    name = "compare" if several else os.path.splitext(os.path.basename(args.file[0]))[0]
    out = args.out or f"diagnose_{name}.txt"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"Saved anonymized report to {out} — review it before sharing.")


if __name__ == "__main__":
    sys.exit(main())
