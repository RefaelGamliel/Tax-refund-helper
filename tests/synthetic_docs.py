# Generates fake (synthetic) documents for tests. No real data.
# Hebrew is written in *visual* order (like many real payroll PDFs) to exercise
# the reversed-text handling.
import os

from bidi.algorithm import get_display
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from form135_builder.final_report_builder import FONT_CANDIDATES

FONT = next((f for f in FONT_CANDIDATES if os.path.exists(f)), FONT_CANDIDATES[-1])


def _canvas(path):
    if "Heb" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Heb", FONT))
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont("Heb", 10)
    return c


def _row(c, y, label, code, amount):
    c.drawRightString(560, y, get_display(label))
    c.drawString(330, y, code)
    c.drawString(150, y, amount)
    c.drawString(60, y, "0")   # a second column, farther away (e.g. spouse column)


def make_form_106(path, year=2024, income="185,432", tax="21,560", issuer_line="הופק ע\"י מערכת חילן",
                  id_line="מספר זהות: 000000018"):
    c = _canvas(path)
    c.drawRightString(560, 800, get_display(f"טופס 106 לשנת המס {year}"))
    c.drawRightString(560, 780, get_display("שם המעביד: חברת הדוגמה בע\"מ"))
    c.drawRightString(560, 765, get_display("תיק ניכויים: 912345678"))
    c.drawRightString(560, 750, get_display(id_line))
    _row(c, 700, "הכנסה חייבת ממשכורת", "158/172", income)
    _row(c, 680, "מס הכנסה שנוכה", "042", tax)
    _row(c, 660, "ניכוי לקופת גמל לקצבה", "045/086", "4,120")
    _row(c, 640, "תרומות", "037/237", "600")
    c.drawRightString(560, 600, get_display(issuer_line))
    c.save()
    return path


def make_official_106(path, blank, year=2024, amounts=None):
    """Fill the Tax Authority's blank Form 106 with invented amounts.

    amounts: printed code -> (current year, previous year); None = empty cell."""
    import io

    import pdfplumber
    from pypdf import PdfReader, PdfWriter

    with pdfplumber.open(blank) as pdf:
        height = float(pdf.pages[0].height)
        codes = [{w["text"]: w for w in p.extract_words() if w["x1"] < 75} for p in pdf.pages]
    writer = PdfWriter()
    for n, page in enumerate(PdfReader(blank).pages):
        buf = io.BytesIO()
        c = _canvas(buf)
        c.drawString(270, height - 63, str(year) if n == 0 else "")
        if n == 0:
            c.drawRightString(530, height - 104, get_display("חברת הדוגמה"))
            c.drawRightString(120, height - 104, "912345678")
            c.drawRightString(530, height - 131, get_display("פלוני אלמוני"))
            c.drawRightString(120, height - 131, "000000018")
        for code, values in (amounts or {}).items():
            w = codes[n].get(code)
            for x, value in zip((215, 135), values if w else ()):
                if value:
                    c.drawRightString(x, height - w["bottom"] + 1, value)
        c.save()
        page = writer.add_page(page)
        page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    writer.write(path)
    return path


def make_form_106_table(path, year=2019, id_number="00000018", first="פלוני", last="אלמוני"):
    """Income appendix style: details in tables (header row, values below it) and
    codes in parentheses. The ID has 8 digits (no leading zero)."""
    c = _canvas(path)

    def right(x, y, text):
        c.drawRightString(x, y, get_display(text))

    right(520, 800, "רשות המסים בישראל")
    right(409, 750, f"אישור על הכנסות לשנת המס {year}")
    right(439, 726, "שם פרטי")
    right(317, 726, "שם משפחה")
    right(215, 726, "מספר דרכון / זהות")
    right(104, 726, "חבר קיבוץ")
    right(427, 707, first)
    right(292, 707, last)
    right(555, 716, "פרטי/העובד")        # a side title between the two rows
    c.drawRightString(199, 707, id_number)
    right(87, 707, "לא")
    right(554, 675, "פרטי המעביד")
    right(306, 675, "תקופת עבודה בשנת המס")
    right(549, 656, "שם המעביד")
    right(413, 656, "מס' תיק ניכויים")
    right(304, 656, 'סה"כ')
    right(509, 637, "חברת הדוגמה")
    c.drawRightString(411, 637, "912345678")
    c.drawRightString(296, 633, "6")
    for y, label, code, amount in (
            (570, "משכורת", "(158/172)", "43,210"), (553, "ניכויי מס", "(042)", "321"),
            (535, "הכנסה מבוטחת", "(244/245)", "40,100"),
            (500, "הפקדות העובד לקצבה", "(086/045)", "2,406"),
            (483, "הפרשות המעביד לקופות גמל לקצבה", "(248/249)", "2,606")):
        right(558, y, label)
        c.drawRightString(330, y, code)
        c.drawRightString(155, y, amount)
        right(66, y, 'ש"ח')
    c.save()
    return path


def make_donation_receipt(path, amount="1,800.00", date="15/03/2024", donor=""):
    c = _canvas(path)
    c.drawRightString(560, 800, get_display("קבלה על תרומה מס' 4512"))
    c.drawRightString(560, 780, get_display("עמותת הדוגמה ע.ר. 580000000"))
    c.drawRightString(560, 760, get_display(f"תאריך: {date}"))
    c.drawRightString(560, 740, get_display(f"סכום התרומה: {amount} ₪"))
    if donor:
        c.drawRightString(560, 700, get_display(donor))
    c.drawRightString(560, 720, get_display("המוסד מאושר לעניין סעיף 46 לפקודת מס הכנסה"))
    c.save()
    return path


def make_digital_id_appendix(path):
    """The digital appendix: two columns, one card per child, some cards empty. All details are invented."""
    c = _canvas(path)

    def put(x, y, text):      # as measured on a page scanned at 300 dpi, from the top
        c.drawRightString(x * 0.24, 841.9 - y * 0.24, get_display(text))

    def number(right, y, digits):
        for x, part in ((right, digits[8]), (right - 30, digits[1:8]), (right - 160, digits[0])):
            put(x, y, part)

    c.setFont("Heb", 7)
    for x in (2198, 1187):
        put(x, 780, "מדינת ישראל")
    put(1240, 860, "מרשם האוכלוסין")
    put(650, 790, "ספח תעודת זהות")
    put(2037, 900, "מספר הזהות")
    number(1735, 900, "000000018")
    put(1063, 900, "מספר הזהות")
    number(779, 900, "000000018")
    rows = [(2236, 965, "שם המשפחה"), (2027, 965, "ישראלי"), (1240, 965, "שם המשפחה הקודם"),
            (2236, 1027, "שם הפרטי"), (2027, 1027, "ישראל"), (1240, 1027, "שם הפרטי הקודם"),
            (2236, 1087, "המען"), (2064, 1087, "שדרות הדוגמה"), (1240, 1136, "המצב האישי"), (1000, 1136, "נשוי"),
            (2236, 1143, "מס' בית"), (2064, 1143, "10"), (1733, 1143, "מס' דירה"), (1553, 1143, "3"),
            (2236, 1200, "הישוב"), (2063, 1200, "תל אביב"), (1460, 1200, "1234567"),
            (2236, 1255, "ניתן ביום"), (2064, 1255, "01.02.2022"),
            (1240, 1195, "מס' הזהות של בן/בת הזוג"), (1240, 1252, "שם המשפחה של בן/בת הזוג"), (890, 1252, "כהן"),
            (1240, 1312, "שם הפרטי של בן/בת הזוג"), (890, 1312, "רבקה")]
    for row in rows:
        put(*row)
    number(890, 1195, "000000026")
    children = [("000000034", "דוגמא", "09.11.2020"), ("000000042", "דוגמן", "30.01.2017"),
                ("000000059", "דוגמית", "12.12.2001"), None, None, None]
    for n, child in enumerate(children):
        x, y = (2240, 1240)[n % 2], 1430 + 620 * (n // 2)
        put(x - 40, y, "ילד/ילדה")
        put(x - 420, y, "מספר זהות")
        put(x - 420, y + 28, "בעל התעודה")
        for dy, label in ((115, "שם המשפחה"), (200, "שם הפרטי"), (283, "המין"), (372, "תאריך הלידה")):
            put(x, y + dy, label)
        put(x - 455, y + 283, "מספר הזהות")
        if child:
            number(x - 640, y + 14, "000000018")
            put(x - 180, y + 115, "ישראלי")
            put(x - 180, y + 200, child[1])
            put(x - 180, y + 372, child[2])
            number(x - 655, y + 283, child[0])
    c.save()
    return path


def make_id_appendix(path, table=False):
    """An invented ID card appendix. Every name, number and date here is made up."""
    c = _canvas(path)

    def line(y, *cells):
        for x, text in cells:
            c.drawRightString(x, y, get_display(text))

    line(800, (560, "מדינת ישראל"), (380, "מרשם האוכלוסין"))
    line(780, (560, "ספח לתעודת זהות"))
    if table:
        line(740, (560, "מספר זהות"), (440, "שם משפחה"), (320, "שם פרטי"), (200, "שם האב"))
        line(726, (560, "000000018"), (440, "ישראלי"), (320, "ישראל"), (200, "אברהם"))
        line(700, (560, "תאריך לידה"), (440, "מין"), (320, "מצב אישי"), (200, "לאום"))
        line(686, (560, "17/05/1985"), (440, "זכר"), (320, "נשוי"), (200, "ישראלי"))
        line(660, (560, "רחוב"), (440, "מספר בית"), (320, "יישוב"), (200, "מיקוד"))
        line(646, (560, "הדוגמה"), (440, "10"), (320, "תל אביב"), (200, "1234567"))
    else:
        line(740, (560, "מספר זהות: 0-0000001-8"), (330, "מין: זכר"))
        line(725, (560, "שם משפחה: ישראלי"), (330, "שם פרטי: ישראל"))
        line(710, (560, "שם האב: אברהם"), (330, "שם האם: שרה"))
        line(695, (560, "תאריך לידה: 17/05/1985"), (330, "מצב אישי: נשוי"))
        line(680, (560, "מען: הדוגמה 10"), (330, "יישוב: תל אביב"), (150, "מיקוד: 1234567"))
    line(620, (560, "בן/בת הזוג"))
    line(604, (560, "מספר זהות: 000000026"), (330, "שם פרטי: רבקה"))
    line(588, (560, "שם משפחה: ישראלי"), (330, "תאריך לידה: 03.02.1987"))
    line(540, (560, "ילדים"))
    line(524, (560, "מספר זהות"), (440, "שם פרטי"), (320, "תאריך לידה"), (200, "מין"))
    for y, number, name, born, sex in ((508, "000000034", "דוגמא", "09/11/2020", "נקבה"),
                                       (492, "000000042", "דוגמן", "30/01/2017", "זכר"),
                                       (476, "000000059", "דוגמית", "12/12/2001", "נקבה")):
        line(y, (560, number), (440, name), (320, born), (200, sex))
    c.save()
    return path


def make_lines(path, lines):
    """A plain page: each item is one printed line, or a list of (x, text) for a line of columns."""
    c = _canvas(path)
    for n, line in enumerate(lines):
        for x, text in ([(560, line)] if isinstance(line, str) else line):
            c.drawRightString(x, 800 - 24 * n, get_display(text))
    c.save()
    return path


def fill_blank(path, blank, texts):
    """Writes invented details on an official blank form. texts: (x of the right edge, y from the top, text)."""
    import io

    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for n, page in enumerate(PdfReader(blank).pages):
        page = writer.add_page(page)
        if n:
            continue
        buf = io.BytesIO()
        c = _canvas(buf)
        c._code.append("0 Tc 0 Tw")       # the blank form leaves its own letter spacing behind
        for x, y, text in texts:
            c.drawRightString(x, float(page.mediabox.height) - y, get_display(text))
        c.save()
        page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    writer.write(path)
    return path
