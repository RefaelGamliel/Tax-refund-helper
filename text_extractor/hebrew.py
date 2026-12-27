# text_extractor/hebrew.py
# Many PDF generators store Hebrew in *visual* order, so extracted words come
# out reversed ("םולש" instead of "שלום"). These helpers detect and fix that.
import re

_HEB = re.compile(r"[֐-׿]")
_FINALS = "ךםןףץ"
# Decides when a short document has no final letters to go by
_COMMON = {"שכר", "תלוש", "משכורת", "קבלה", "תרומה", "עמותה", "תאריך", "מספר", "זהות", "הכנסה", "טופס", "שנת", "ספח", "אישור", "ביטוח", "לאומי"}
# Told apart from their mirror image even inside words that were glued together
_CLEAR = ("משכורת", "ניכוי", "הכנסה", "המס", "תשלומ", "מספר", "עובד", "סכום", "לקצבה", "השתלמות", "ביטוח", "זיכוי")
_NON_FINAL_OF = {"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"}


def has_hebrew(text: str) -> bool:
    return bool(_HEB.search(text or ""))


def _hebrew_words(words):
    return [w for w in words if len(w) >= 2 and has_hebrew(w)]


def looks_reversed(words) -> bool:
    """Heuristic: final letters (ם ן ץ ף ך) belong at the END of a word.

    In reversed text they show up at the start. Compare both counts.
    """
    heb = _hebrew_words(words)
    if not heb:
        return False
    text = " ".join(heb)
    as_is, mirrored = (sum(t.count(c) for c in _CLEAR) for t in (text, text[::-1]))
    if max(as_is, mirrored) >= 4 and max(as_is, mirrored) >= 4 * min(as_is, mirrored):
        return mirrored > as_is
    starts = sum(1 for w in heb if w[0] in _FINALS)
    ends = sum(1 for w in heb if w[-1] in _FINALS)
    if starts == ends:
        return sum(w[::-1] in _COMMON for w in heb) > sum(w in _COMMON for w in heb)
    return starts > ends


def fix_word(word: str) -> str:
    """Reverse a visually-ordered Hebrew word (digits/latin runs kept intact)."""
    if not has_hebrew(word):
        return word
    # Reverse the sequence of runs; keep each digit/latin run in its own order.
    runs = re.findall(r"[֐-׿]+|[^֐-׿]+", word)
    out = []
    for run in reversed(runs):
        out.append(run[::-1] if has_hebrew(run) else run)
    return "".join(out)


# Old payroll programs store Hebrew in the ISO-8859-8 code page, and it is read as Latin: "àéùåø" for "אישור"
_LATIN_READING = {0xE0 + i: 0x5D0 + i for i in range(27)}
_LATIN_LETTER = re.compile(r"[à-ú]")


def decode_old_hebrew(text: str) -> str:
    return text.translate(_LATIN_READING)


def is_old_hebrew(text: str) -> bool:
    """Accented letters outnumber all the others, which no European language does."""
    old = len(_LATIN_LETTER.findall(text or ""))
    return old >= 20 and old > len(re.findall(r"[A-Za-zא-ת]", text))


def normalize_pages(pages):
    """Fix word order in-place for pages that look visually ordered."""
    for page in pages:
        words = page.get("words", [])
        if looks_reversed([w["text"] for w in words]):
            for w in words:
                w["text"] = fix_word(w["text"])
            page["full_text"] = "\n".join(
                " ".join(fix_word(t) for t in reversed(line.split()))
                for line in (page.get("full_text") or "").splitlines()
            )
            page["hebrew_reversed_fixed"] = True
    return pages
