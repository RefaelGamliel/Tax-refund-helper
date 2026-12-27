# form135_builder/org_names.py
# Finds the name of an organization in a document: who received a donation, or
# who the employer is. Used where the document has no layout we know.
import re
from collections import Counter

from . import registry

HEB_WORD = re.compile(r"[א-ת][א-ת\"'׳״.-]*")

# How names of institutions begin
INSTITUTION_STARTS = (r"עמותת|קופת|קרן|ישיבת|מוסדות|אגודת|ארגון|הקרן|העמותה ל[א-ת]+|מכון|מפעל|מפעלי|תנועת|מרכז|"
                      r"בית (?:ה?כנסת|ה?מדרש|חב\"ד|חולים)|תלמוד תורה|יד|לב|חסדי|רשת")
PUBLIC_EMPLOYERS = r"עיריית|משרד(?= ה[א-ת])|מועצה (?:אזורית|מקומית)|המועצה|אוניברסיטת|מכללת|רשת|ישיבת|עמותת|בית חולים"

# Words that end a name, because they belong to the text around it
STOP = {"מספר", "מס", "מס'", "תאריך", "קבלה", "תרומה", "תרומות", "סכום", "בסך", "על", "עבור", "לפי", "סעיף", "לפקודת", "פקודת",
        "הכנסה", "אישור", "מאשרת", "מאשר", "מאושר", "מאושרת", "מאשרים", "מודה", "מודים", "תיק", "ניכויים", "כתובת", "רחוב",
        "טלפון", "טל", "פקס", "ת.ז", "ת.ז.", "ח.פ", "ח.פ.", "ע.ר", "ע.ר.", 'ע"ר', 'ח"פ', 'ש"ח', "לכבוד", "מאת", "התקבל",
        "זהות", "ציבורי", "ציבור", "לעניין", "חתימה", "בנק", "סניף", "חשבון", "עובד", "העובד", "לחודש", "לשנת", "שנת", "חודש", 'מע"מ',
        "גמל", "חולים", "השתלמות", "פנסיה"}
# Payroll programs, as printed on their forms: with quotation marks, in English, or in reverse along the edge
VENDOR_NAMES = {"hilan": r"חילן|[Hh]ilan|HILAN", "oketz": r"עוקץ",
                "malam_team": r"(?<![א-ת])מל[\"״']{0,2}[םמ](?![א-ת])|(?<![א-ת])[םמ][\"״']{0,2}למ(?![א-ת])|[Mm]alam|MALAM",
                "michpal": r"מיכפל|לפכימ|[Mm]ichpal|MICHPAL", "synel": r"סינאל|[Ss]ynel|SYNEL", "rivhit": r"ריווחית|[Rr]ivhit|RIVHIT"}
VENDORS = re.compile("|".join(VENDOR_NAMES.values()) + r"|גמל|פנסי|ביטוח|השתלמות|בנק")
MAX_WORDS = 6


def printed_lines(pages) -> list:
    """Lines rebuilt from word positions: OCR returns a page as one long line, block by block."""
    lines = []
    for page in pages:
        gap = (page.get("width") or 595) * 0.005
        last = None
        for w in sorted(page.get("words", []), key=lambda w: w["bbox"][1] + w["bbox"][3]):
            y = (w["bbox"][1] + w["bbox"][3]) / 2
            if last is None or y - last > gap:
                lines.append([])
            lines[-1].append(w)
            last = y
    return [" ".join(w["text"] for w in sorted(line, key=lambda w: -w["bbox"][2])) for line in lines]


def text_lines(pages) -> list:
    out = []
    for page in pages:
        out += printed_lines([page]) if page.get("ocr") else (page.get("full_text") or "").splitlines()
    return out


def clean_name(text) -> str:
    """The name at the start of a text, without what is printed after it."""
    words = []
    for word in text.split():
        bare = word.strip(":;,()|")
        if not bare and not words:
            continue
        if bare in STOP or not HEB_WORD.fullmatch(bare) and not re.fullmatch(r"[A-Za-z&.'-]{2,}", bare):
            break
        words.append(bare)
        if len(words) == MAX_WORDS or word[-1] in ",;|" or bare in ('בע"מ', "בע״מ"):
            break
    return " ".join(words).strip(" .-") if any(len(w) > 1 for w in words) else ""


def _after_label(lines, label):
    for line in lines:
        m = re.search(label + r"\s*:\s*(.+)", line)
        name = clean_name(m.group(1)) if m else ""
        if name:
            return name
    return ""


def _starting_with(lines, starts, least=1):
    """The name repeated most. Receipts print it in the header, the text and the signature."""
    found = []
    for line in lines:
        for m in re.finditer(rf"(?:^|[\s(\"])[ולב]?((?:{starts})\s.+)", line):
            words = clean_name(m.group(1)).split()
            if len(words) >= 2:
                found.append(words)
    if not found:
        return ""
    best, count = Counter(tuple(w[:2]) for w in found).most_common(1)[0]
    same = [w for w in found if tuple(w[:2]) == best]
    if count < least:
        return ""
    if count == 1:
        return " ".join(same[0][:4])
    name = list(best)
    for words in zip(*(w[2:] for w in same)):
        if len(set(words)) > 1:
            break
        name.append(words[0])
    return " ".join(name)


def _beside_number(lines, number):
    """"<name> ע.ר. 58xxxxxxx", or the name on the line above: "לכבוד: <name>"."""
    printed = r"-?".join(number)
    for i, line in enumerate(lines):
        before = re.split(r"\(?(?:ע\.?\"?ר\.?|ח\.?\"?פ\.?)?\s*[:-]?\s*" + printed, line)
        if len(before) < 2:
            continue
        if before[0].strip():
            name = clean_name(before[0])
            if len(name.split()) >= 2 and name == " ".join(before[0].split()):   # nothing was cut off
                return name
        if i and len(before[0].split()) <= 1:
            above = re.sub(r"^\s*[^\s:]+\s*:", "", lines[i - 1])
            name = clean_name(above)
            if len(name.split()) >= 2:
                return name
    return ""


def _quoted(lines):
    """A name in quotation marks beside the phone numbers, as on printed letterheads."""
    for line in lines:
        m = re.search(r"(?:^|\s)[\"״]([א-ת][^\"״\d]*\s[^\"״\d]*[א-ת])[\"״](?=\s|$)(.*)", line)
        if m and (re.search(r"\d-\d", m.group(2)) or registry.is_official(m.group(1))):
            return " ".join(m.group(1).split())
    return ""


def find_institution(pages, number="") -> tuple:
    """(name, how it was found). The official name by number comes before anything read from the page."""
    if registry.official_name(number):
        return registry.official_name(number), "registry"
    lines = text_lines(pages)
    ways = [("label", lambda: _after_label(lines, r"שם ה(?:מוסד|עמותה|ארגון)(?: הציבורי)?")),
            ("repeated", lambda: _starting_with(lines, INSTITUTION_STARTS, least=2)),
            ("number", lambda: _beside_number(lines, number) if number else ""),
            ("quoted", lambda: _quoted(lines)),
            ("start", lambda: _starting_with(lines, INSTITUTION_STARTS))]
    return next(((name, how) for how, find in ways if (name := find())), ("", ""))


def institution_name(pages, number="") -> str:
    return find_institution(pages, number)[0]


def company_name(pages) -> str:
    """An employer with no label beside it: "<words> בע"מ", or a public body."""
    lines = [line for line in text_lines(pages) if not VENDORS.search(line)]
    for line in lines:
        m = re.search(r"((?:[א-ת][א-ת\"'׳״.&-]*\s+){1,4})בע[\"״]מ", line)
        if m:
            words = m.group(1).split()
            cut = max((i + 1 for i, w in enumerate(words) if w.strip(":") in STOP or w.endswith(":")), default=0)
            if words[cut:]:
                return " ".join(words[cut:]) + ' בע"מ'
    return _starting_with(lines, PUBLIC_EMPLOYERS)
