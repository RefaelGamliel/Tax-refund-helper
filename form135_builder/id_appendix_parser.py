# form135_builder/id_appendix_parser.py
# Reads the ID card appendix (ספח תעודת זהות): the holder, the spouse and the
# children's birth dates. Children's names and ID numbers are not returned:
# Form 135 only needs how many there are at each age.
#
# The appendix shows the situation on the day it was printed, not in the tax
# year, so everything it gives is a suggestion for the user to confirm.
import datetime
import re
from collections import Counter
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
        joined = re.sub(r"(?<=\d)-(?=\d)", "", text)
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


# ---- the digital appendix ------------------------------------------------------
# Two columns of label -> value pairs. On top: the holder on the right; previous
# names, marital status and the spouse on the left. Below: one card per child, two
# in a row, empty ones included. A card starts with the *holder's* ID number, and
# the child's own details come under it. ID numbers are printed in separate parts.
_OF_SPOUSE = r"\s+של\s+ב[ןת]\s*/?\s*(?:בת\s*)?ה?זוג"
# OCR may swap or spoil the words between: "הזהות בן/בת של הזוג"
_OF_SPOUSE_LOOSE = r"\s[^\d|]{0,20}?זוג"
CARD_HEADING = re.compile(r"ילד\s*/\s*ילדה")
CARD_LABELS = re.compile("|".join([
    # OCR often spoils the first, short word of a label, so it is optional
    rf"(?P<spouse_id>הזהות{_OF_SPOUSE_LOOSE})", rf"(?P<spouse_last>המשפחה{_OF_SPOUSE_LOOSE})",
    rf"(?P<spouse_first>הפרטי{_OF_SPOUSE_LOOSE})",
    r"(?P<skip>(?:המשפחה|הפרטי)\s+הקודם)", r"(?P<id>הזהות)", r"(?P<last>המשפחה)", r"(?P<first>הפרטי)",
    r"(?P<street>המען)", r"(?P<house>(?<![א-ת])בית(?![א-ת]))", r"(?P<apartment>דירה)",
    r"(?P<birth>תאריך\s+הלידה|(?<![א-ת])הלידה)"]))
_MARITAL_WORD = re.compile(r"(רווק|נשוי|גרוש|אלמן|פרוד)ה?|נשואה|אלמנה")


def _center(w):
    return (w["bbox"][1] + w["bbox"][3]) / 2


def _is_digital(pages):
    text = "\n".join(r["text"] for p in pages for r in _rows(p))
    return bool(CARD_HEADING.search(text) or re.search(rf"(?:הזהות|המשפחה|הפרטי){_OF_SPOUSE}", text))


def _card_labels(words):
    out = []
    for row in _rows({"words": words}):
        for m in CARD_LABELS.finditer(row["text"]):
            hit = [w for s, e, w in row["spans"] if s < m.end() and e > m.start()]
            out.append({"key": m.lastgroup, "x0": min(w["bbox"][0] for w in hit), "x1": max(w["bbox"][2] for w in hit),
                        "y": sum(map(_center, hit)) / len(hit), "h": max(w["bbox"][3] - w["bbox"][1] for w in hit),
                        "words": [id(w) for w in hit]})
    return out


def _beside(label, labels, words):
    """The words printed to the left of a label, up to the next label on that line."""
    near = 0.8 * label["h"]
    stop = max((o["x1"] for o in labels if o is not label and abs(o["y"] - label["y"]) < near and o["x1"] < label["x0"]),
               default=float("-inf"))
    used = {i for o in labels for i in o["words"]}
    return [w for w in words if id(w) not in used and stop < (w["bbox"][0] + w["bbox"][2]) / 2 < label["x0"]
            and abs(_center(w) - label["y"]) < near]


def _printed_id(words):
    """An ID number whose parts are separate words: they join left to right."""
    digits = "".join(re.sub(r"\D", "", w["text"]) for w in sorted(words, key=lambda w: w["bbox"][0])
                     if re.fullmatch(r"[|\d.\s-]+", w["text"]))
    return digits.zfill(9) if len(digits) in (8, 9) and israeli_id_valid(digits.zfill(9)) else ""


def _read_id(words, page):
    """An ID number, looked at again when its check digit shows that a digit was misread."""
    number = _printed_id(words)
    parts = [w["bbox"] for w in words if re.search(r"\d", w["text"])]
    if number or not parts or not page.get("reread"):
        return number
    edge = 0.4 * max(b[3] - b[1] for b in parts)
    area = (min(b[0] for b in parts) - edge, min(b[1] for b in parts) - edge,
            max(b[2] for b in parts) + edge, max(b[3] for b in parts) + edge)
    votes = Counter(n for text in page["reread"](area) if (n := _printed_id([{"text": re.sub(r"[./]", "", text), "bbox": area}])))
    return votes.most_common(1)[0][0] if votes and votes.most_common(1)[0][1] >= 2 else ""


def _hebrew(words):
    """The Hebrew words of a value; scanning noise is mostly signs, digits and single letters."""
    words = sorted(words, key=lambda w: -w["bbox"][2])
    return _clean(" ".join(w["text"] for w in words if re.fullmatch(r"[א-ת][א-ת\"'׳״.-]*[א-ת'׳]", w["text"])))


def _digital_person(right, left, doc, ids, page):
    labels = _card_labels(right)
    house = {}
    for label in labels:
        value, key = _beside(label, labels, right), label["key"]
        if key == "id":
            ids.append(_read_id(value, page))
        elif key in ("last", "first", "street"):
            name = {"last": "last_name", "first": "first_name", "street": "address"}[key]
            if _hebrew(value):
                doc.personal.setdefault(name, _hebrew(value))
        elif key in ("house", "apartment"):
            number = next((m.group() for w in value if (m := re.fullmatch(r"\d{1,4}[א-ת]?", w["text"]))), "")
            if number:
                house.setdefault(key, number)
    # labels are easily spoiled, but the names always have the same place between the ID number and the address
    by_key = {o["key"]: o for o in reversed(labels)}
    if {"id", "street"} <= set(by_key):
        top, street = by_key["id"]["y"], by_key["street"]
        gap = street["y"] - top
        for name, place in (("last_name", 0.36), ("first_name", 0.68)):
            if name not in doc.personal and gap > 0:
                found = _hebrew([w for w in right if abs(_center(w) - top - place * gap) < 0.1 * gap
                                 and w["bbox"][2] < street["x0"] - 0.1 * gap])
                if found:
                    doc.personal[name] = found
    if doc.personal.get("address") and house.get("house"):
        doc.personal["address"] += " " + "/".join(house[k] for k in ("house", "apartment") if k in house)
    # the town and the postal code share a line; the town's own label is often unreadable
    for row in _rows({"words": right}):
        code = next((w for w in row["words"] if re.fullmatch(r"\d{7}", w["text"])), None)
        if code and not any(abs(o["y"] - row["y"]) < 0.8 * o["h"] and o["key"] == "id" for o in labels):
            town = _hebrew([w for w in row["words"] if w["bbox"][0] > code["bbox"][2]
                            and not re.search("ישוב|מיקוד", w["text"])])
            if town:
                doc.personal.update(city=town, zip_code=code["text"])
                break

    labels = _card_labels(left)
    for label in labels:
        value = _beside(label, labels, left)
        if label["key"] == "id":
            ids.append(_read_id(value, page))
        elif label["key"] == "spouse_id" and _read_id(value, page):
            doc.spouse["id_number"] = _read_id(value, page)
        elif label["key"] in ("spouse_last", "spouse_first") and _hebrew(value):
            doc.spouse[label["key"][7:] + "_name"] = _hebrew(value)
    status = {_value("marital_status", w["text"]) for w in left if _MARITAL_WORD.fullmatch(w["text"])}
    if len(status) == 1:
        doc.personal["marital_status"] = status.pop()


def _birth_date(card, page, pitch):
    """(date or '', whether the readings disagree). A scanned date is read several times and compared."""
    dates = find_dates("\n".join(r["text"] for r in _rows({"words": card})))
    first = dates[0] if len(dates) == 1 else ""
    label = next((o for o in _card_labels(card) if o["key"] == "birth"), None)
    if not page.get("reread"):
        return first, False
    printed = next((w["bbox"] for w in card if find_dates(w["text"])), None) if first else None
    if printed:
        edge = 0.4 * (printed[3] - printed[1])
        area = (printed[0] - edge, printed[1] - edge, printed[2] + edge, printed[3] + edge)
    elif label:
        area = (label["x0"] - 0.30 * pitch, label["y"] - 1.1 * label["h"], label["x0"], label["y"] + 1.1 * label["h"])
    else:
        return first, True
    votes = Counter(d for text in page["reread"](area) for d in set(find_dates(text)))
    if first:
        votes[first] += 1
    best = votes.most_common(2)
    if best and best[0][1] >= 2 and (len(best) == 1 or best[0][1] > best[1][1]):
        return best[0][0], best[0][1] < 3 or best[0][0] != first or (len(best) > 1 and best[1][1] * 2 > best[0][1])
    return first, True


def _parse_digital(pages, doc):
    ids, unread, reread = [], 0, 0
    for n, page in enumerate(pages):
        width = page.get("width") or max((w["bbox"][2] for w in page["words"]), default=1)
        heads = []
        for row in _rows(page):
            for m in CARD_HEADING.finditer(row["text"]):
                hit = [w for s, e, w in row["spans"] if s < m.end() and e > m.start()]
                heads.append((max(w["bbox"][2] for w in hit), sum(map(_center, hit)) / len(hit),
                              max(w["bbox"][3] - w["bbox"][1] for w in hit)))
        middle = width * 0.536
        rights, lefts = [h for h in heads if h[0] > middle], [h for h in heads if h[0] <= middle]
        pitch = rights[0][0] - lefts[0][0] if rights and lefts else width * 0.4
        if lefts:
            middle = lefts[0][0] + 0.13 * pitch
        columns = [[w for w in page["words"] if (w["bbox"][0] + w["bbox"][2]) / 2 > middle],
                   [w for w in page["words"] if (w["bbox"][0] + w["bbox"][2]) / 2 <= middle]]
        cards_top = min((h[1] - h[2] for h in heads), default=float("inf"))
        if n == 0:
            _digital_person(*[[w for w in c if _center(w) < cards_top] for c in columns], doc, ids, page)
        for column, side in zip(columns, (rights, lefts)):
            side.sort(key=lambda h: h[1])
            for i, (_, y, h) in enumerate(side):
                bottom = side[i + 1][1] - h if i + 1 < len(side) else y + 0.5 * pitch     # then comes the page's footer
                card = [w for w in column if y - h < _center(w) < bottom]
                top_id = [w for w in card if _center(w) < y + 0.15 * pitch]
                body = [w for w in card if _center(w) >= y + 0.15 * pitch]
                ids.append(_printed_id(top_id))
                date, again = _birth_date(body, page, pitch)
                if date:
                    doc.children.append(date)
                    reread += again
                elif any(sum(ch.isdigit() for w in row["words"] for ch in w["text"]) >= 7 for row in _rows({"words": body})):
                    unread += 1       # a filled card whose date could not be read
    ids = [i for i in ids if i and i != doc.spouse.get("id_number")]
    if ids:
        doc.personal["id_number"] = Counter(ids).most_common(1)[0][0]
    doc.sections = ["digital"]
    if reread:
        doc.warnings.append(f"תאריך לידה של {reread} מהילדים לא נקרא בוודאות. בדקו אותו במיוחד.")
    return unread


def parse_id_appendix(pages, source_file) -> IdAppendix:
    doc = IdAppendix(source_file=source_file)
    if _is_digital(pages):
        return _finish(doc, pages, _parse_digital(pages, doc))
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
    return _finish(doc, pages, unread)


def _finish(doc, pages, unread):
    doc.children.sort()
    if any(p.get("ocr") for p in pages):
        doc.warnings.append("הספח נקרא מתמונה, ולכן ייתכנו טעויות בזיהוי. בדקו כל פרט.")
    if unread:
        doc.warnings.append(f"יש {unread} ילדים שתאריך הלידה שלהם לא נקרא. הוסיפו אותם ידנית.")
    if not doc.personal and not doc.spouse and not doc.children:
        doc.warnings.append("לא זוהו פרטים בספח. אפשר להזין אותם ידנית.")
    return doc
