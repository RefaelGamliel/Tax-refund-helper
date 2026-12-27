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


# ---- Form 106 as printed by payroll programs. The structure follows real forms, every value is invented. ----
# labels, codes and amounts of the fields; None is an empty cell
PAYROLL_AMOUNTS = {"158/172": "91,234", "248/249": "10,517", "244/245": "88,020", "042": "4,321", "045/086": "5,274"}


def _draw_words(path, items, size=A4, font_size=9, stretch=1.0, margin=(0, 0)):
    """items: (right edge, y from the top, text)."""
    c = _canvas(path)
    c.setPageSize((size[0] * stretch + margin[0], size[1] * stretch + margin[1]))
    c.setFont("Heb", font_size * stretch)
    for right, y, text in items:
        c.drawRightString(right * stretch + margin[0], (size[1] - y) * stretch, get_display(text) if text else "")
    c.save()
    return path


def oketz_106_items(amounts=PAYROLL_AMOUNTS, edges=True):
    a = amounts.get
    items = [(700, 37, "עובד: אלמוני פלוני"), (421, 37, "מעביד: חברת הדוגמה"), (140, 37, "תיק ניכויים: 912345678"),
             (139, 55, 'ת"ז העובד: 00000001-8'), (67, 100, "שדה / סעיף"), (183, 114, "עבור שנה"), (691, 117, "א. תשלומים"),
             (667, 178, "סכום שחוייב במס בגינו:"), (667, 192, "משכורת לקרן השתלמות"), (195, 192, "80,000"), (67, 192, "218/219"),
             (667, 312, 'סה"כ הפרשות מעביד לקופ"ג לקצבה כולל פיצויים'), (195, 312, a("248/249")), (67, 312, "248/249"),
             (667, 132, "תשלומים אחרים החייבים בשיעורי מס רגילים"), (195, 132, a("158/172")), (67, 132, "158/172"),
             (667, 327, 'סה"כ הכנסה מבוטחת'), (195, 327, a("244/245")), (67, 327, "244/245"),
             (667, 552, 'מענקים עקב פרישה ששולמו - סה"כ פיצויים פטורים ממס'), (667, 568, "פיצויים חייבים במס"), (65, 568, "258/272"),
             (667, 597, "משכורת לנכה 100% או עיוור"), (67, 597, "109/309"),
             (663, 734, "שכר מבוטח לקצבה - בתקופת שמירת הריון"), (197, 734, "0.00"), (67, 734, "244/245"),
             (609, 786, "ב. ניכויים"), (679, 800, "בהתאם לחוק ניכינו מס הכנסה(4) בסך"), (207, 800, a("042")), (61, 800, "042"),
             (539, 855, "לקצבה עמית שכיר - זיכוי 35%"), (207, 855, a("045/086")), (73, 855, "045/086"),
             (678, 955, "מס' נקודות זיכוי"), (517, 955, "2.25"), (447, 955, "זיכוי אישי בגין נקודות הזיכוי"), (208, 955, "5,900"),
             (680, 998, "חבר קיבוץ כן / לא קוד"), (510, 1026, "קוד לימודים לתואר / מקצוע")]
    if edges:
        items += [(614, 11, 'אישור עפ"י תקנות מס הכנסה וניכויים לשנת המס 2022'), (63, 11, "טופס 106"),
                  (447, 1097, 'הופק ע"י: לשכת הדוגמה באמצעות "שכר" של עוקץ מערכות בע"מ')]
    else:
        items += [(614, 11, "אישור מס הכנסה לשנת המס 2022 טופס 106")]
    return items


def make_oketz_106(path, amounts=PAYROLL_AMOUNTS, edges=True, **page):
    return _draw_words(path, oketz_106_items(amounts, edges), size=(713, 1120), **page)


def hilan_106_items(amounts=PAYROLL_AMOUNTS, edges=True):
    a = amounts.get
    items = [(408, 30, "תעודה על-פי תקנות מס הכנסה לשנת 2022"), (426, 41, "תשלומים וניכויים ממשכורת - טופס 106"),
             (571, 60, 'חברת הדוגמה בע"מ , רחוב האלה 1'), (571, 71, "תיק ניכויים: 912345678"), (442, 71, "זהות: 000000018"),
             (571, 257, "תשלומים"), (571, 334, "ניכויים"), (571, 411, "זיכויים"), (571, 469, "כלולים בתשלומים"),
             (515, 437, "ערך נקודות זיכוי 2.25"), (120, 437, "5,900"), (571, 481, "תאור"), (176, 481, "סכום"),
             (571, 495, "שעות נוספות"), (176, 495, "1,500"), (571, 516, "פירוט קופות"), (515, 313, "שכר חייב ביטוח לאומי"), (120, 313, "91,000")]
    for y in (270, 347, 424):
        items += [(571, y, "שדה/סעיף"), (515, y, "תאור"), (120, y, "סכום")]
    for y, code, label in ((283, "158/172", "משכורת"), (293, "248/249", 'הפרשות המעסיק לקופ"ג לקצבה, לרבות מרכיב פיצויים'),
                           (303, "244/245", 'השכר המבוטח לקופ"ג לקצבה'), (360, "042", "מס הכנסה"),
                           (370, "045/086", 'ניכוי לקופות גמל לקצבה כ"עמית שכיר"')):
        items += [(571, y, code), (515, y, label), (120, y, a(code))]
    if edges:
        items += [(478, 832, "מערכת שכר - חילן"), (315, 832, "עמוד 1 מתוך 1")]
    return items


def make_hilan_106(path, amounts=PAYROLL_AMOUNTS, edges=True, **page):
    return _draw_words(path, hilan_106_items(amounts, edges), **page)


def education_106_items(amounts=PAYROLL_AMOUNTS, edges=True):
    a = amounts.get
    items = [(516, 176, "טופס 106 - ריכוז משכורת לשנת המס 2019"), (140, 134, "משרד החינוך-מחוז הדוגמה"), (140, 167, "912345678"),
             (510, 217, "אלמוני פלונית"), (330, 217, "000000018"),
             (505, 356, "משכורת"), (469, 356, "(158,172)"), (345, 356, a("158/172")),
             (285, 356, "מס הכנסה"), (247, 356, "(42)"), (135, 356, a("042")),
             (505, 368, 'סה"כ משכורת'), (345, 368, "91,234"), (285, 368, "גמל לקצבה"), (243, 368, "(45,86)35%"), (135, 368, a("045/086")),
             (285, 380, "ביטוח לאומי"), (135, 380, "700"), (285, 391, "מס בריאות"), (135, 391, "900"),
             (285, 403, 'הפרשות מעסיק לקופ"ג'), (135, 403, "9,999"), (285, 415, "הפקדות מעסיק248/249"), (135, 415, a("248/249")),
             (285, 427, "הכנסה מבוטחת244/245"), (135, 427, a("244/245")), (285, 438, "שכר חייב ב.ל."), (135, 438, "91,000"),
             (500, 544, "*סכום זה נכלל בשדה (158,172)")]
    return items + ([(472, 810, "אוה חשבות")] if edges else [])


def make_education_106(path, amounts=PAYROLL_AMOUNTS, edges=True, **page):
    return _draw_words(path, education_106_items(amounts, edges), **page)


def malam_106_items(amounts=PAYROLL_AMOUNTS, edges=True):
    """The table page of the form of Malam."""
    a = amounts.get
    items = [(448, 13, "טופס 106 לשנת המס 2023"), (408, 27, 'אישור עפ"י תקנות מס הכנסה - ניכוי ממשכורת'),
             (606, 42, "שם עובד: אלמוני פלוני"), (479, 42, "מספר ת.ז. 000000018"), (366, 42, "תיק ניכויים: 912345678"),
             (247, 42, "מעסיק: חברת הדוגמה"), (597, 57, "שדה / סעיף"), (465, 57, "תיאור"), (349, 57, "סכום"),
             (533, 380, "נכלל בשדה (158/172)"), (533, 75, "הכנסה חייבת רגילה"), (365, 75, "90,000"), (533, 102, "החזר הוצאות"), (365, 102, "1,000"),
             (598, 115, "158/172"), (533, 115, "משכורת חייבת במס"), (365, 115, a("158/172")),
             (598, 128, "42"), (533, 128, "מס הכנסה שנוכה במקור"), (365, 128, a("042")),
             (598, 141, "045,"), (578, 141, "086"), (533, 141, 'ניכוי לקופת גמל לקצבה כ"עמית שכיר"'), (365, 141, a("045/086")),
             (598, 154, "218/219"), (533, 154, "משכורת לצורך הפקדות לקרן השתלמות"), (365, 154, "80,000"),
             (598, 220, "248/249"), (533, 194, "הפרשת מעסיק לקופת גמל לקצבה"), (365, 194, "6,017"),
             (533, 207, "הפרשת מעסיק לפיצויים"), (365, 207, "4,500"), (533, 220, "סך הפרשות מעסיק לקצבה"), (365, 220, a("248/249")),
             (598, 233, "244/245"), (533, 233, "הכנסת עבודה מבוטחת"), (365, 233, a("244/245")),
             (533, 246, "דמי חבר / דמי טיפול"), (365, 246, "249"), (533, 285, "נ. ביטוח לאומי"), (365, 285, "42"),
             (532, 313, "הפרשים לשנת 2022"), (533, 325, "נ. ביטוח לאומי"), (365, 325, "100"), (532, 352, "הפרשים לשנת 2022"),
             (533, 364, "הפרשי משכורת לשנת 2022"), (365, 364, "300")]
    return items + ([(575, 767, 'העתק נאמן למקור - מל"ם שכר')] if edges else [])


def make_malam_106(path, amounts=PAYROLL_AMOUNTS, edges=True, **page):
    return _draw_words(path, malam_106_items(amounts, edges), size=(612, 792), **page)


def rivhit_106_items(amounts=PAYROLL_AMOUNTS, edges=True):
    a = amounts.get
    items = [(390, 61, "תעודה על פי תקנות מס הכנסה"), (369, 74, "טופס 106 לשנת מס 2020"),
             (596, 112, "מס. עובד: 1"), (530, 112, "שם עובד: אלמוני פלוני"), (596, 127, "מס. ת.ז.: 000000018"),
             (522, 141, "תשלומים"), (201, 141, "ניכויים")]
    for right in (597, 332):
        items += [(right, 155, "קוד"), (right - 33, 155, "תאור"), (right - 130 if right > 400 else 148, 155, "סכום"), (right - 188 if right > 400 else 90, 155, "סעיף במס")]
    items += [(207, 155, "אחוז"), (596, 168, "1"), (564, 168, "משכורת חדשית"), (467, 168, "90000.00"), (304, 168, "מס הכנסה"),
              (148, 168, a("042")), (90, 168, "042"), (596, 180, "9"), (564, 180, "פרמיה"), (467, 180, "1234.00"),
              (304, 180, "ביטוח לאומי"), (148, 180, "340.00"), (596, 192, "39"), (564, 192, "שווי שי לחג"), (467, 192, "500.00"),
              (332, 192, "92"), (304, 192, "אקסלנס"), (207, 192, "6.00"), (148, 192, a("045/086")), (90, 192, "045"), (72, 192, "086"),
              (596, 234, "סך הכל תשלומים/ניכויים:"), (467, 234, "97431.00"), (148, 234, "52022.00"),
              (596, 436, "שכר חייב במס:"), (402, 436, a("158/172")), (344, 436, "(158/172)"), (139, 436, "חייב בב.ל.(17):"), (75, 436, "98002.00"),
              (596, 466, "הפקדות המעסיק לגמל,קרן השתלמות:"), (596, 480, "שם"), (596, 491, "הקופה"), (493, 480, "סוג"), (493, 491, "הקופה"),
              (451, 480, "שכר תגמולים"), (451, 491, "בגינו הופרש"), (397, 480, "אחוז"), (397, 491, "הפרשה"), (353, 480, "סכום"),
              (353, 491, "הפרשה"), (298, 480, "הפקדה"), (298, 491, "חייבת במס"), (596, 527, "שכר הפריש בעדו עובד לקצבה:"), (402, 527, "92400.00"),
              (596, 541, "הפקדות המעביד לגמל קצבה:"), (402, 541, a("248/249")), (344, 541, "(248/249)"),
              (596, 555, "הכנסה מבוטחת :"), (402, 555, a("244/245")), (344, 555, "(244/245)"), (596, 582, 'סה"כ נקודות זיכוי:'), (402, 582, "5.50"),
              (596, 617, "פירוט חודשי העבודה: 7 8 10"), (596, 631, "סוג משרה: חלקית"), (596, 784, "הצהרת המעביד:"),
              (596, 823, "והעברתי אותם לפקיד השומה")]
    if edges:
        items += [(596, 22, "חברת הדוגמה"), (596, 44, "תיק ניכויים: 912345678"), (596, 835, "חתימה וחותמת המעביד")]
    return items


def make_rivhit_106(path, amounts=PAYROLL_AMOUNTS, edges=True, **page):
    return _draw_words(path, rivhit_106_items(amounts, edges), size=(649, 842), **page)


def michpal_106_items(amounts=PAYROLL_AMOUNTS, edges=True, spouse=False):
    """One code beside each amount: the filer's or the spouse's. A row with no amount is not printed."""
    n = 1 if spouse else 0
    items = [(358, 45, "טופס 106 לשנת מס 2024"), (549, 45, "חברה: 123 חברת הדוגמה"), (549, 57, "תיק ניכויים: 912345678"),
             (270, 141, "מספר זהות: 000000018"), (159, 151, "חישוב מס: נפרד"), (217, 179, "חודשי עבודה בשנת המס 2024"),
             (476, 260, "תשלומים"), (336, 260, "הסכום"), (275, 260, "קוד"), (552, 287, 'סה"כ שכר ותשלומים'), (367, 287, "93,000"),
             (209, 318, "פירוט תשלומים"), (476, 329, "הפקדות לקצבה"), (301, 341, "שכר שעות נוספות, מאמץ מיוחד או אירוע"), (116, 341, "1,500"),
             (552, 352, "מרכיב תגמולי מעסיק"), (442, 352, "5,900"), (301, 352, "שווי שימוש ברכב"), (301, 364, "שכר חייב ביטוח לאומי"), (116, 364, "91,000"),
             (552, 394, "הפקדות מעסיק לקופות גמל, קרן השתלמות ואובדן כושר עבודה:"), (514, 452, "ניכויים"), (431, 452, "הסכום"), (382, 452, "קוד"),
             (553, 465, "ביטוח לאומי"), (449, 465, "3,100"), (553, 476, "מס בריאות"), (449, 476, "2,900"),
             (532, 509, "זיכויים, פטורים וניכויים"), (363, 512, "הסכום"), (315, 512, "קוד"), (553, 524, "נקודות זיכוי"), (425, 524, "2.25"),
             (380, 524, "6,534"), (553, 536, "הנחות ישובי ספר"), (425, 536, "7.00"), (380, 536, "1,200"), (323, 536, "323"),
             (509, 563, "אני מצהיר/ה כי הפרטים שמסרתי לעיל הנם מלאים, נכונים")]
    for code, label, y, amount_x, code_x in (("158/172", "משכורת ותשלומים החייבים בשיעורי מס רגילים", 275, 367, 281),
                                             ("244/245", "הכנסה מבוטחת", 341, 442, 371), ("248/249", "הפקדות מעסיק לקצבה", 364, 442, 371),
                                             ("042", "מס הכנסה", 499, 449, 389), ("045/086", "פנסיה", 487, 449, 389)):
        if amounts.get(code):
            items += [(552, y, label), (amount_x, y, amounts[code]), (code_x, y, (code.split("/") * 2)[n])]
        elif code in ("244/245", "042") and code in amounts:      # printed with an empty cell
            items += [(552, y, label), (code_x, y, code.split("/")[n])]
    return items + ([(163, 20, "תאריך הדפסה: 01/02/2025"), (280, 810, "חתימה וחותמת")] if edges else [])


def make_michpal_106(path, amounts=PAYROLL_AMOUNTS, edges=True, spouse=False, **page):
    return _draw_words(path, michpal_106_items(amounts, edges, spouse), **page)
