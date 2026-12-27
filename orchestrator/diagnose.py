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
from form135_builder.codes import CODE_TO_KEY, FIELDS_106
from form135_builder.general_106 import compare_rules, key_of
from form135_builder.layouts_106 import center_y, explain, is_amount, is_code, page_scale, row_of
from form135_builder.form_106_parser import form_106_pages, israeli_id_valid, normalize_words
from form135_builder.org_names import VENDOR_NAMES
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
קוד שדה/סעיף שדה/קוד תאור תיאור הסכום סכום המשולמים מרכיב הפקדות מעסיק עבור עבודה תשלומי תשלום מצטבר שוטף נכלל בשדה עמית שכיר הפנסיה
הערות החתימה חתימה וחותמת שובר משולבת הודעה תחנת מפעל המפעל סניף גמל/קצבה פטורים וזיכויים אובדן כושר לפנסיה לביטוח לבריאות
עוקץ מערכות עוקצ"ע ע.ל ORACLE SAP מרכבה הדפסה דף חשב השכר המוסד לביטוח ההכנסה שדות בסך חודש שנתי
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


# Pairs of codes printed on a Form 106. A comma or a two-digit code is shown only inside parentheses:
# without them "NN,NNN" is an amount and "11/12" may be a date.
CODE_PAIRS = {frozenset(spec["codes"]) for spec in FIELDS_106.values()} | {
    frozenset(p) for p in (("218", "219"), ("258", "272"), ("093", "193"), ("068", "069"), ("109", "309"))}
KNOWN_CODES = {c for pair in CODE_PAIRS for c in pair}
CODE_PAIR = re.compile(r"\((\d{2,3})[,/](\d{2,3})\)|(?<![\d,./-])(\d{3})/(\d{3})(?![\d,./-])|\((42)\)")


def mask(token):
    """Like mask_plain, but a known pair of form codes inside the token stays readable."""
    t = token.strip()
    out, last = "", 0
    for m in CODE_PAIR.finditer(t):
        if frozenset(c.zfill(3) for c in m.groups() if c) in CODE_PAIRS and not re.fullmatch(r"\((?:11.12|12.11)\)", m.group(0)):   # a date
            out += mask_plain(t[last:m.start()]) + m.group(0)
            last = m.end()
    return out + mask_plain(t[last:]) if last else mask_plain(token)


def mask_plain(token):
    t = token.strip()
    m = re.fullmatch(r"\(?(\d{3})(?:/(\d{3}))?\)?", t)
    # a lone "158" may be an amount; only a code with a leading zero cannot be one
    if m and any(c in CODE_TO_KEY for c in m.groups() if c) and (m.group(2) or t.strip("()").startswith("0")):
        return t
    if re.fullmatch(r"\(\d{3}/\d{3}\)", t):   # a printed code pair, even one we don't know
        return t
    if re.fullmatch(r"20[0-3]\d", t):
        return t
    if re.fullmatch(r"\*\d{4}|\d{4}\*", t):   # the public service number of a bank or an office
        return t
    core = t.strip(":;,.()\"'")
    if len(core) == 1 and core.isalpha():     # one letter of a name or an address that was typed in separate boxes
        return t.replace(core, "▒")
    if core in {"106", "135", "1301", "46", "47", "45א"}:
        return t
    if re.fullmatch("|".join(VENDOR_NAMES.values()), core):     # the payroll program is not a personal detail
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


def mask_row(words):
    """The words of a line. Beside single letters, a short word may be two boxes of a name that were read together."""
    def letters(n):
        return len(re.sub(r"[^א-ת]", "", words[n]["text"])) if 0 <= n < len(words) else 0
    return [re.sub(r"[^\W\d_]", "▒", re.sub(r"\d", "#", w["text"])) if 0 < letters(n) <= 3 and 1 in (letters(n - 1), letters(n + 1)) else mask(w["text"])
            for n, w in enumerate(words)]


def mask_numbers(text):
    """Hide every number in one of our own messages, except Form 135 codes."""
    def repl(m):
        t = m.group(0)
        if re.fullmatch(r"\d{3}", t) and t in CODE_TO_KEY and re.search(r"(?:קוד |\d/)$", text[:m.start()]):
            return t
        return re.sub(r"\d", "#", t)
    return re.sub(r"\d(?:[\d,.]*\d)?", repl, text)


def scan_details(path, password=None):
    """The size and kind of the pictures in a scanned PDF, not what they show."""
    out = []
    try:
        import pypdfium2 as pdfium
        from pypdfium2 import raw
        pdf = pdfium.PdfDocument(path, password=password or None)
        for n, page in enumerate(pdf, 1):
            images = [o for o in page.get_objects(max_depth=3) if o.type == raw.FPDF_PAGEOBJ_IMAGE]
            for o in images[:3]:
                m = o.get_metadata()
                out.append(f"page {n} ({page.get_width():.0f}x{page.get_height():.0f} points): picture {m.width}x{m.height} pixels, "
                           f"{m.bits_per_pixel} bits, {m.horizontal_dpi:.0f} dpi, {'/'.join(o.get_filters())}, of {len(images)}")
        pdf.close()
    except Exception as e:
        out.append(f"pictures: ERROR {type(e).__name__}")
    return out


def code_rows(pages):
    """What stands on the row of every code that was found, and which halves of codes stayed alone. Amounts stay hidden."""
    out = []
    for page in form_106_pages(pages):
        words = normalize_words(page.get("words", []))
        for code in filter(is_code, words):
            row = sorted(row_of(code, words, 7 * page_scale(page)), key=lambda w: -w["bbox"][2])
            if key_of(code):
                out.append(f"code {code['text']} at {code['bbox'][2]:.0f}, y={center_y(code):.0f}: " + "  ".join(
                    f"{w['bbox'][2]:.0f}:{mask(w['text'])}" + (f" ({w['conf']:.0f}%)" if is_amount(w) and "conf" in w else "") for w in row))
        # the closer look at the numbers of a scan: the size of each place and the shape of its readings
        for box, readings, accepted in page.get("cells") or []:
            if box[2] - box[0] >= 8 and any(re.search(r"\d", r) for r in readings):
                out.append(f"cell {box[0]:.0f}-{box[2]:.0f}, y={(box[1] + box[3]) / 2:.0f}, height {box[3] - box[1]:.0f}: "
                           f"{'read' if accepted else 'NOT READ'} " + " | ".join(mask(r) or "-" for r in readings))
        for w in words:      # only a number beside a bracket, so an amount is never shown
            m = re.fullmatch(r"[()\[\]{},]*(\d{3})[()\[\]{},]*", w["text"])
            if m and re.search(r"[()\[\]{}]", w["text"]):
                shown = w["text"] if m.group(1) in KNOWN_CODES else mask_plain(w["text"])
                out.append(f"half of a code at {w['bbox'][2]:.0f}, y={center_y(w):.0f}: {shown}")
    return "\n".join(out)


def locality_details(pages):
    """Where names from the official list of localities stand, and how close the other words are. Never the names."""
    from difflib import SequenceMatcher

    from form135_builder.credit_fields import localities
    from form135_builder.id_appendix_parser import _rows
    from form135_builder.support_parser import _letters
    names = [n for n in (_letters(x) for x in localities()) if n]
    out = []
    for row in _rows(pages[0]):
        line = f" {_letters(row['text'])} "
        hits = [n for n in names if f" {n} " in line]
        if hits:
            out.append(f"locality names in line y={row['y']:.0f}: {len(hits)}, at " + ", ".join(
                str(round(w["bbox"][2])) for w in row["words"] if any(_letters(w["text"]) and _letters(w["text"]) in n.split() for n in hits)))
        if re.search("מתאריך|כתובת", row["text"]):
            joined = "".join(w["text"] if len(w["text"]) == 1 else " " for w in row["words"])
            for word in [_letters(w["text"]) for w in row["words"]] + _letters(joined).split():
                if len(word) > 2 and word not in vocabulary():
                    best = max(SequenceMatcher(None, word, n.replace(" ", "")).ratio() for n in names)
                    out.append(f"  line y={row['y']:.0f}: a word of {len(word)} letters, closest name in the list {best:.2f}, "
                               f"part of {sum(word in n.split() for n in names)} names")
    return out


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

    if path.lower().endswith(".pdf"):
        out += scan_details(path, password)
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
        if doc.doc_type == dc.FORM_106:
            p(explain(doc.pages))
            p(compare_rules(doc.pages, e.fields))
            p(code_rows(doc.pages))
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
        if doc.doc_type == "form_1312a":
            out += locality_details(doc.pages)

    for pg in doc.pages:
        for w in pg.get("words", []):
            if re.fullmatch(r"\d{8,9}", w["text"]):   # says only whether it could be an ID
                p(f"ID-length number: page {pg['page_num']} y={(w['bbox'][1] + w['bbox'][3]) / 2:.1f} "
                  f"digits={len(w['text'])} checksum ok: {israeli_id_valid(w['text'])}")

    for pg in doc.pages:
        p(f"\n===== page {pg['page_num']}, width {pg.get('width') or 0:.0f} (words with x position, right to left) =====")
        for cy, ws in _lines(pg.get("words", [])):
            ws.sort(key=lambda w: -w["bbox"][2])
            p(f"y={cy:6.1f} | " + "  ".join(f"{w['bbox'][2]:.0f}:{t}" for w, t in zip(ws, mask_row(ws))))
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
