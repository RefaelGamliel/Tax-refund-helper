# form135_builder/id_appendix_parser.py
# Reads the ID card appendix (ספח תעודת זהות): the holder, the spouse and the
# children's birth dates. Children's names and ID numbers are not returned:
# Form 135 only needs how many there are at each age.
#
# The appendix shows the situation on the day it was printed, not in the tax
# year, so everything it gives is a suggestion for the user to confirm.
import datetime
import re
from dataclasses import dataclass, field

from .form_106_parser import israeli_id_valid

_COUPLE = r"ב[ןת]\s*/?\s*(?:ב?ת\s*)?ה?זוג"
SPOUSE_HEADING = re.compile(_COUPLE)
CHILDREN_HEADING = re.compile(r"(?<![א-ת])ה?ילדים(?![א-ת])")

# printed label -> our field; None = a label we recognize only to know where the previous value ends
LABELS = [
    (r"שם\s+(?:ה)?משפחה\s+(?:ה)?(?:קודם|קודמת)", None), (r"שם\s+(?:ה)?פרטי\s+(?:ה)?קודם", None),
    (r"(?:ה)?שם\s+(?:ה)?משפחה", "last_name"), (r"(?:ה)?שם\s+(?:ה)?פרטי", "first_name"),
    (r"שם\s+(?:ה)?אב(?![א-ת])", "father_name"), (r"שם\s+(?:ה)?אם(?![א-ת])", None), (r"שם\s+(?:ה)?סב(?![א-ת])", None),
    (r"תאריך\s+(?:ה)?לידה(?:\s+(?:ה)?(?:לועזי|עברי))?", "birth_date"),
    (r"(?:מספר|מס['׳]?)\s+(?:ה)?(?:זהות|ת\.?ז\.?)", "id_number"),
    (r"(?:ה)?מצב\s+(?:ה)?(?:אישי|משפחתי)", "marital_status"),
    (r"(?<![א-ת])(?:ה)?מין(?![א-ת])", "sex"),
    (r"(?<![א-ת])(?:מען|כתובת)(?![א-ת])", "address"), (r"(?<![א-ת])רחוב(?![א-ת])", "street"),
    (r"(?:מספר|מס['׳]?)\s+(?:ה)?בית", "house"), (r"(?<![א-ת])(?:ה)?י?ישוב(?![א-ת])", "city"),
    (r"(?<![א-ת])מיקוד(?![א-ת])", "zip_code"), (r"(?<![א-ת])(?:כניסה|דירה)(?![א-ת])", None),
    (r"(?<![א-ת])(?:לאום|אזרחות|דת)(?![א-ת])", None), (r"(?:ארץ|מקום)\s+(?:ה)?לידה", None),
    (r"תאריך(?!\s+(?:ה)?לידה)(?:\s+[א-ת]+)?", None),
]
_LABEL_RE = re.compile("|".join(f"(?P<l{i}>{p})" for i, (p, _) in enumerate(LABELS)))

MARITAL = [(r"רוו?ק", "רווק/ה"), (r"נשו[יא]", "נשוי/אה"), (r"גרוש", "גרוש/ה"), (r"אלמ[ןנ]", "אלמן/ה"),
           (r"פרוד", "פרוד/ה")]
DATE = re.compile(r"(?<!\d)(\d{1,2})\s?[./-]\s?(\d{1,2})\s?[./-]\s?((?:19|20)\d{2})(?!\d)")


@dataclass
class IdAppendix:
    source_file: str
    personal: dict = field(default_factory=dict)   # PersonalDetails keys
    spouse: dict = field(default_factory=dict)     # same keys, without the "spouse_" prefix
    children: list = field(default_factory=list)   # birth dates, yyyy-mm-dd
    sections: list = field(default_factory=list)   # headings found, for the diagnosis report
    warnings: list = field(default_factory=list)


def find_dates(text) -> list:
    out = []
    for m in DATE.finditer(text):
        day, month, year = map(int, m.groups())
        try:
            date = datetime.date(year, month, day)
        except ValueError:
            continue
        if date.year >= 1900 and date <= datetime.date.today():
            out.append(date.isoformat())
    return out


def _rows(page):
    """Words grouped into lines, each ordered right to left."""
    rows = []
    for w in sorted(page.get("words", []), key=lambda w: w["bbox"][1] + w["bbox"][3]):
        x0, top, x1, bottom = w["bbox"]
        center, height = (top + bottom) / 2, max(bottom - top, 1)
        if rows and abs(rows[-1]["y"] - center) < 0.5 * max(height, rows[-1]["h"]):
            row = rows[-1]
            row["words"].append(w)
            row["y"] += (center - row["y"]) / len(row["words"])
            row["h"] = max(row["h"], height)
        else:
            rows.append({"y": center, "h": height, "words": [w]})
    for row in rows:
        row["words"].sort(key=lambda w: -w["bbox"][2])
        text, spans = "", []
        for w in row["words"]:
            start = len(text)
            text += w["text"] + " "
            spans.append((start, start + len(w["text"]), w))
        row["text"], row["spans"] = text, spans
    return rows


def _labels(row):
    """[(field, start, end, x_left, x_right)] of the labels printed on a line."""
    out = []
    for m in _LABEL_RE.finditer(row["text"]):
        words = [w for s, e, w in row["spans"] if s < m.end() and e > m.start()]
        out.append((LABELS[int(m.lastgroup[1:])][1], m.start(), m.end(),
                    min(w["bbox"][0] for w in words), max(w["bbox"][2] for w in words)))
    return out


def _clean(text):
    return re.sub(r"\s+", " ", text).strip(" :;,.|-_/")


def _value(key, text):
    """The value of a field out of the text printed next to its label, or ''."""
    if key == "birth_date":
        return next(iter(find_dates(text)), "")
    if key == "id_number":
        joined = re.sub(r"(?<=\d)[\s-](?=\d)", "", text)
        return next((n.zfill(9) for n in re.findall(r"(?<!\d)\d{8,9}(?!\d)", joined) if israeli_id_valid(n.zfill(9))), "")
    if key == "marital_status":
        return next((he for pattern, he in MARITAL if re.search(pattern, text)), "")
    if key == "sex":
        return "זכר" if re.search(r"(?<![א-ת])זכר(?![א-ת])", text) else "נקבה" if "נקבה" in text else ""
    if key == "zip_code":
        m = re.search(r"(?<!\d)(\d{7}|\d{5})(?!\d)", text)
        return m.group(1) if m else ""
    if key == "house":
        m = re.search(r"\d+\s?[א-ת]?(?![א-ת])", text)
        return _clean(m.group(0)) if m else ""
    text = _clean(text)
    return text if re.search(r"[א-ת]{2}", text) and not find_dates(text) else ""


def _read_person(rows) -> dict:
    found = {}
    for n, row in enumerate(rows):
        labels = _labels(row)
        for i, (key, _, end, left, right) in enumerate(labels):
            if key is None or key in found:
                continue
            stop = labels[i + 1][1] if i + 1 < len(labels) else len(row["text"])
            value = _value(key, row["text"][end:stop])
            if not value and n + 1 < len(rows) and not _clean(row["text"][end:stop]):
                # a table: the value is printed under its label
                below = rows[n + 1]
                next_right = labels[i + 1][4] if i + 1 < len(labels) else float("-inf")
                if not _labels(below) and below["y"] - row["y"] < 4 * row["h"]:
                    value = _value(key, " ".join(
                        w["text"] for w in below["words"]
                        if next_right < (w["bbox"][0] + w["bbox"][2]) / 2 <= right + 2 * row["h"]))
            if value:
                found[key] = value
    street = " ".join(x for x in (found.pop("street", ""), found.pop("house", "")) if x)
    if street:
        found["address"] = street
    return found


def parse_id_appendix(pages, source_file) -> IdAppendix:
    doc = IdAppendix(source_file=source_file)
    sections = {"personal": [], "spouse": [], "children": []}
    current = "personal"
    for page in pages:
        for row in _rows(page):
            text = row["text"]
            # a heading, not e.g. "number of children: 2" or a sentence that mentions them
            if CHILDREN_HEADING.search(text) and not DATE.search(text) and len(row["words"]) <= 8:
                current = "children"
                doc.sections.append(current)
            elif current == "personal" and SPOUSE_HEADING.search(text):
                current = "spouse"
                doc.sections.append(current)
                sections[current].append({**row, "text": SPOUSE_HEADING.sub(lambda m: " " * len(m.group()), text)})
                continue
            sections[current].append(row)

    doc.personal = _read_person(sections["personal"])
    doc.spouse = {k: v for k, v in _read_person(sections["spouse"]).items()
                  if k in ("first_name", "last_name", "father_name", "id_number", "birth_date", "sex")}
    if "spouse" in doc.sections and not doc.spouse.get("id_number"):
        ids = _value("id_number", " | ".join(r["text"] for r in sections["spouse"]))
        if ids:
            doc.spouse["id_number"] = ids
    if not doc.personal.get("id_number"):
        number = _value("id_number", " | ".join(r["text"] for r in sections["personal"]))
        if number:
            doc.personal["id_number"] = number

    seen = set()
    unread = 0
    for row in sections["children"]:
        dates = find_dates(row["text"])
        number = _value("id_number", row["text"])
        if len(dates) == 1 and number:
            if number in seen:       # the same child on two pages
                continue
            seen.add(number)
        elif number and not dates:
            unread += 1
        doc.children += dates
    doc.children.sort()

    if any(p.get("ocr") for p in pages):
        doc.warnings.append("הספח נקרא מתמונה, ולכן ייתכנו טעויות בזיהוי. בדקו כל פרט.")
    if unread:
        doc.warnings.append(f"יש {unread} ילדים שתאריך הלידה שלהם לא נקרא. הוסיפו אותם ידנית.")
    if not doc.personal and not doc.children:
        doc.warnings.append("לא זוהו פרטים בספח. אפשר להזין אותם ידנית.")
    return doc
