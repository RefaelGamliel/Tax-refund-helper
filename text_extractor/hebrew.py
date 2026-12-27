# text_extractor/hebrew.py
# Many PDF generators store Hebrew in *visual* order, so extracted words come
# out reversed ("םולש" instead of "שלום"). These helpers detect and fix that.
import re

_HEB = re.compile(r"[֐-׿]")
_FINALS = "ךםןףץ"
# Decides when a short document has no final letters to go by
_COMMON = {"שכר", "תלוש", "משכורת", "קבלה", "תרומה", "עמותה", "תאריך", "מספר", "זהות", "הכנסה", "טופס", "שנת", "ספח", "אישור", "ביטוח", "לאומי"}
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
