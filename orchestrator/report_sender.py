# orchestrator/report_sender.py
# Sends an anonymous problem report, only when the user clicks "send" after seeing all of it.
# The mailbox is a public Google Form of the project: the sender needs no account and is not identified to
# whoever reads it. (Google, like any site, sees the address the request came from.)
import re
import urllib.parse
import urllib.request

FORM = "https://docs.google.com/forms/d/e/1FAIpQLSfon2HjndjAJbVZVU3vGuXLH0e3Z5dOuC8qWTfPZIQW31_WbQ"
TEXT, REPLY_TO = "entry.1169247812", "entry.2084866489"
MAX_TEXT = 40_000          # a cell of the answers' table holds 50,000


def clean_note(note: str) -> str:
    """The user's own words. A number long enough to be an ID, a phone or an account is hidden."""
    return re.sub(r"\d(?:[ -]?\d){6,}", "#", note.strip())


def send(text: str, reply_to: str = "") -> bool:
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n(the rest was cut)"
    data = urllib.parse.urlencode({TEXT: text, REPLY_TO: reply_to}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(FORM + "/formResponse", data, {"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            page = r.read().decode("utf-8", "replace")
    except OSError:          # no connection, or refused
        return False
    # an answer that was not accepted brings the questions back, and a closed form leads to another page
    return r.status == 200 and r.url.endswith("/formResponse") and "FB_PUBLIC_LOAD_DATA_" in page and TEXT.split(".")[1] not in page
