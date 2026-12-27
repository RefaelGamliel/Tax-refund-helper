# orchestrator/problem_report.py
# A report that a user can send when a document was not read well. It is stricter than diagnose.py, because it leaves
# the computer: it says where things stand on the page and what was recognized, and nothing about the person.
#
#   - words: only the fixed wording of the forms is shown, every other word is one "▒", whatever its length
#   - numbers: only form codes and the tax year are shown, every other number is one "#", so not even its size is told
#   - places are parts of the page in percent, two digits at most, so they cannot be mistaken for amounts or hide one
#   - words the user typed (names, address, employers) are hidden even when they look like form wording
#
# The report comes in parts, and the user chooses which of them to share. It is sent only when
# the user asks, by report_sender.py.
import os
import re

from form135_builder.codes import FIELDS_106
from form135_builder.general_106 import by_code, by_label, key_of, without_rates
from form135_builder.form_106_parser import CODE_PAIRS, form_106_pages, normalize_words
from form135_builder.layouts_106 import LAYOUTS, Structure, center_y, is_code, page_scale, row_of
from form135_builder.amounts import parse_amount
from orchestrator import document_classifier as dc
from orchestrator.pipeline import process_file

# Fixed wording of the forms. No word here may be a person's or a place's name: "חיים" of "ביטוח חיים" is left out.
WORDS = set("""
טופס לשנת המס שנת תעודה אישור תקנות מס הכנסה משכורת שכר ותשלומים אחרים חייב חייבת החייבים במס רגילים בשיעורי מבוטחת מבוטח הפקדות הפקדת
הפרשות הפרשת מעסיק מעביד המעסיק המעביד עובד העובד ניכוי ניכויים ניכויי גמל לגמל לקופת לקופות לקופ"ג לקצבה קצבה קצבאות קרן לקרן השתלמות פיצויים
פטור פטורים תרומות תרומה למוסדות ציבור ביטוח לאומי בריאות שנוכה במקור סכום הסכום סה"כ סך הכל קוד שדה סעיף תיאור תאור שוטפת קודמת אחוז
נקודות זיכוי זיכויים שם כתובת מספר זהות תיק חודשי עבודה תשלומים עמוד מתוך תאריך קבלה קבלות פרטי משפחה לידה חשבון בנק סניף
""".split()) | {w for layout in LAYOUTS for w in layout.wording} - {"אילת", "חבר", "קיבוץ", "אישי", "עיוור", "לנכה", "הריון"}
WORDS -= {"חיים", "אילת"}
CODES = {c for pair in CODE_PAIRS for c in pair}
PAIR = re.compile(r"(?<![\d.,/-])(\d{3})([/,])(\d{3})(?![\d.,/-])")
LETTERS = re.compile(r"[^\W\d_]+(?:[\"'׳״][^\W\d_]+)*")
PARTS = {
    "basic": "סוג המסמך, המבנה שזוהה ואילו שדות נמצאו (בלי הערכים)",
    "structure": "איפה בדף מודפסים קודי השדות, ובאיזה סדר ביחס לתיאור ולסכום",
    "scan": "איכות התמונה: גודל, רזולוציה וכמה מהמספרים נקראו",
    "map": "מפת הדף: מקום של כל מילה. מוצגות רק מילים קבועות של הטופס",
}


def hide(token, year=None, private=frozenset()) -> str:
    """The token with nothing personal in it."""
    token = token.strip()
    pair = PAIR.search(token)
    if pair and frozenset((pair.group(1), pair.group(3))) in CODE_PAIRS and (pair.group(2) == "/" or re.fullmatch(r"[(\[{]\d{3},\d{3}[)\]}]", token)):
        return hide(token[:pair.start()], year, private) + pair.group(0) + hide(token[pair.end():], year, private)
    core = token.strip(":;,.()[]{}*")
    if core in ("042", "106") or year and core == str(year):
        return token
    if core in WORDS and core not in private:
        return token
    token = LETTERS.sub("▒", token)
    return re.sub(r"\d+", "#", token)


def private_words(texts) -> frozenset:
    """Every word of what the user typed, and of the names that were read in the document."""
    return frozenset(w.strip(":;,.()[]{}*") for t in texts for w in re.split(r"[\s/-]+", str(t or "")) if re.search(r"[א-ת]{2}", w))


def _percent(part, whole) -> str:
    return str(min(99, max(0, round(100 * part / max(whole, 1)))))      # two digits at most, see _checked


def _place(w, page):
    return _percent(w["bbox"][2], page.get("width") or 595)


def _height(w, page):
    return _percent(center_y(w), max(x["bbox"][3] for x in page["words"]))


def _names(e):
    return [getattr(e, k, "") for k in ("employer_name", "employee_first_name", "employee_last_name", "institution_name")]


def _basic(path, doc, version):
    lines = [f"version {version}", f"file: {os.path.splitext(path)[1].lower().strip('.')}, pages: {len(doc.pages)}, scanned: {any(p.get('ocr') for p in doc.pages)}",
             f"document: {doc.doc_type}" + (f", problem: {doc.error_code}" if doc.error_code else "")]
    if doc.doc_type == dc.FORM_106 and doc.parsed:
        e = doc.parsed
        lines += [f"layout: {e.layout or 'unknown'}", f"tax year: {e.tax_year or 'not found'}",
                  f"found: employer name {bool(e.employer_name)}, tax file {bool(e.employer_tax_file)}, employee id {bool(e.employee_id)}"]
        for key, spec in FIELDS_106.items():
            f = e.fields.get(key)
            lines.append(f"  {key} ({'/'.join(spec['codes'])}): {'found' if f else 'not found'}")
        lines.append(f"warnings: {len(e.warnings)}")
    return lines


def _structure(doc, pages, year, private):
    pairs = [(p, normalize_words(p.get("words", []))) for p in form_106_pages(pages)]
    s = Structure(pairs)
    text = " ".join(w["text"] for _, ws in pairs for w in ws)
    lines = [f"order: {s.order or '-'}, two blocks: {s.two_blocks}, single codes: {s.single_codes}",
             "wording: " + ", ".join(f"{x.name} {_percent(x.wording_share(text), 1)}%{' fits' if x.fits(s) else ''}" for x in LAYOUTS)]
    fields = doc.parsed.fields if doc.parsed else {}
    for name, found in (("by code", by_code(pairs)[0]), ("by wording", by_label(pairs)[0])):
        same = {k: "-" if k not in found else "same" if k in fields and fields[k].value == parse_amount(found[k]["text"]) else "different" for k in {**fields, **found}}
        lines.append(f"rule {name}: " + ", ".join(f"{k} {v}" for k, v in same.items()))
    for page, words in without_rates(pairs):
        for code in filter(is_code, words):
            row = sorted(row_of(code, words, 7 * page_scale(page)), key=lambda w: -w["bbox"][2])
            if key_of(code):
                lines.append(f"code {hide(code['text'], year)} at {_place(code, page)}: " + "  ".join(f"{_place(w, page)}:{hide(w['text'], year, private)}" for w in row))
    return lines


def _scan(path, password, pages):
    from orchestrator.diagnose import scan_details
    lines = scan_details(path, password) if path.lower().endswith(".pdf") else []
    for page in pages:
        cells = [(box, every, ok) for box, every, ok in page.get("cells") or [] if any(re.search(r"\d", r) for r in every)]
        lines.append(f"page {page['page_num']}: width {page.get('width') or 0:.0f} pixels, small picture: {bool(page.get('low_resolution'))}, "
                     f"numbers read {sum(ok for *_, ok in cells)} of {len(cells)}, in full agreement {sum(len(set(every)) == 1 for _, every, _ in cells)}")
    return lines


def _map(pages, year, private):
    lines = []
    for page in pages:
        lines.append(f"page {page['page_num']}")
        rows = []
        for w in sorted(page.get("words", []), key=center_y):
            if rows and center_y(w) - center_y(rows[-1][0]) <= 3 * page_scale(page):
                rows[-1].append(w)
            else:
                rows.append([w])
        for row in rows:
            row.sort(key=lambda w: -w["bbox"][2])
            lines.append(f"{_height(row[0], page)} | " + "  ".join(f"{_place(w, page)}:{hide(w['text'], year, private)}" for w in row))
    return lines


def _checked(lines, year, private):
    """The last guard: a line with a long number that is not a code, or with one of the private words, is left out."""
    allowed = CODES | {"042", "106", str(year)}
    out = []
    for line in lines:
        # the sizes of a picture are the only other long numbers
        text = re.sub(r"\d+x\d+ (?:pixels|points)|width \d+ pixels|\d+ dpi", "", line)
        text = re.sub(r"\b(?:official|oketz|rivhit|michpal|hilan|malam|education)_106\b", "", text)
        numbers = re.findall(r"\d{3,}", text)
        words = {w.strip(":;,.()[]{}*") for w in re.split(r"[\s:/-]+", text)}
        out.append("(a line was left out)" if any(n not in allowed for n in numbers) or words & private else line)
    return out


def build(path, password=None, doc_type=None, private=(), version="") -> list:
    """[{key, title, text}] for the parts that this document has."""
    doc = process_file(path, forced_type=doc_type, password=password, display_name="document")
    e = doc.parsed
    names = list(private) + (_names(e) if e else [])
    for r in doc.receipts or []:
        names += _names(r)
    hidden = private_words(names)
    year = getattr(e, "tax_year", None) if doc.doc_type == dc.FORM_106 else None
    parts = {"basic": _basic(path, doc, version)}
    if doc.pages:
        if doc.doc_type == dc.FORM_106:
            parts["structure"] = _structure(doc, doc.pages, year, hidden)
        if any(p.get("ocr") for p in doc.pages):
            parts["scan"] = _scan(path, password, doc.pages)
        parts["map"] = _map(doc.pages, year, hidden)
    return [{"key": k, "title": PARTS[k], "text": "\n".join(_checked(lines, year, hidden))} for k, lines in parts.items()]
