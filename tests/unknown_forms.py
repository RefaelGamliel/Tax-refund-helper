# Forms 106 of payroll programs that do not exist: the order of the columns, the way the codes are printed, the wording and the
# amounts are all drawn at random. They check that the general rules do not depend on the forms we have seen. All data is invented.
import random
from decimal import Decimal

from tests.synthetic_docs import _canvas
from bidi.algorithm import get_display

WORDING = {
    "taxable_income": ("משכורת", "שכר חייב במס", "משכורת חייבת במס", "הכנסה חייבת ממשכורת", "סך משכורת ותשלומים"),
    "tax_withheld": ("מס הכנסה", "מס הכנסה שנוכה במקור", "ניכוי מס הכנסה", "מס שנוכה"),
    "pension_employee": ("ניכוי לקופת גמל לקצבה", 'גמל לקצבה עמית שכיר', "הפקדות העובד לפנסיה", "ניכוי לקצבה"),
    "insured_income": ("הכנסה מבוטחת", 'סה"כ הכנסה מבוטחת', "שכר מבוטח לקצבה"),
    "employer_pension": ("הפקדות מעסיק לקצבה", "הפרשות המעביד לקופת גמל", 'סה"כ הפקדות מעביד לקצבה'),
    "donations_106": ("תרומות למוסדות ציבור", "תרומות"),
    "pay_cut": ("הפחתת דמי הבראה", "מחיר יום ההבראה שהופחת"),
}
CODES = {"taxable_income": ("158", "172"), "tax_withheld": ("042",), "pension_employee": ("045", "086"), "insured_income": ("244", "245"),
         "employer_pension": ("248", "249"), "donations_106": ("037", "237"), "pay_cut": ("011", "012")}
RIGHT, LEFT = ("taxable_income", "insured_income", "employer_pension"), ("tax_withheld", "pension_employee", "donations_106", "pay_cut")


def _amount(value, style):
    return {"comma": f"{value:,}", "cents": f"{value:,}.00", "plain": f"{value}.00", "bare": str(value)}[style]


def make_unknown_106(path, seed, **fixed):
    """Returns {field: amount}. fixed: choices that are not drawn (order, blocks, pair, colon, lines, extra, style),
    or empty: fields with no amount, titles: False hides the titles of the columns, codes: False prints no codes."""
    r = random.Random(seed)
    o = {"order": r.choice(("code label amount", "label code amount", "label amount code", "amount label code", "amount code label")),
         "blocks": r.choice((1, 2)), "pair": r.choice(("{0}/{1}", "{1}/{0}", "({0},{1})", "({0}/{1})", "{0} / {1}")),
         "colon": r.random() < 0.3, "lines": r.random() < 0.4, "extra": r.choice(("", "", "zero", "earlier", "rate")),
         "style": r.choice(("comma", "cents", "plain", "bare")), "empty": (), "titles": True, "codes": True}
    if o["blocks"] == 2:
        o["extra"] = ""
    o.update(fixed)
    income = r.randint(20_000, 400_000)
    truth = {"taxable_income": income, "tax_withheld": int(income * r.uniform(0.005, 0.25)), "insured_income": int(income * r.uniform(0.7, 1.05))}
    truth["pension_employee"] = int(truth["insured_income"] * 0.06)
    truth["employer_pension"] = int(truth["insured_income"] * r.uniform(0.065, 0.15))
    truth["donations_106"] = r.randint(200, 5_000)
    truth["pay_cut"] = r.randint(300, 4_000)
    c = _canvas(path)
    size = r.choice((8, 9, 10)) if o["blocks"] == 1 else r.choice((7, 8))
    pitch = r.choice((14, 16, 20))

    def put(x, y, text):
        c.drawRightString(x, 842 - y, get_display(text))

    c.setFont("Heb", 12)
    put(420, 40, "טופס 106 לשנת המס 2024")
    c.setFont("Heb", size)
    put(560, 70, "שם המעביד: חברת הדוגמה בעמ")
    put(300, 70, "תיק ניכויים: 912345678")
    put(560, 90, "שם העובד: אלמוני פלוני")
    put(300, 90, "מספר זהות: 000000018")
    width = 530 if o["blocks"] == 1 else 255
    shares = {"code": 0.17 if o["blocks"] == 1 else 0.24, "amount": 0.18 if o["blocks"] == 1 else 0.22}
    shares["label"] = 1 - sum(shares.values()) - (0.18 if o["extra"] else 0)
    filler = [("ביטוח לאומי", None), ("מס בריאות", None), ("משכורת לקרן השתלמות", ("218", "219")), ("פיצויים חייבים במס", ("258", "272")),
              ("שווי רכב", None), ("דמי הבראה", None), ("החזר הוצאות", None), ("הפקדות מעסיק לקרן השתלמות", None)]
    r.shuffle(filler)
    blocks = [RIGHT + LEFT] if o["blocks"] == 1 else [RIGHT, LEFT]
    for b, keys in enumerate(blocks):
        rows = [(r.choice(WORDING[k]), CODES[k], None if k in o["empty"] else truth[k]) for k in keys]
        rows += [(label, codes, r.randint(100, 60_000)) for label, codes in filler[b::len(blocks)]]
        r.shuffle(rows)
        right, y = 560 - b * 280, 150
        at, x = {}, right
        for part in o["order"].split():
            at[part] = x
            x -= shares[part] * width
        if o["extra"]:      # another number at the far left of the row
            at["extra"] = x
            title = {"zero": "בן זוג", "earlier": "שנה קודמת", "rate": "אחוז"}[o["extra"]]
            if not o["titles"]:
                title = ""
            put(x, 132, title)
            put(at["amount"], 132, "שנה שוטפת" if o["extra"] == "earlier" and o["titles"] else "סכום" if o["titles"] else "")
        for label, codes, amount in rows:
            if o["blocks"] == 1 and len(label) > 28:
                label = label[:28]
            put(at["label"], y, label)
            if codes and o["codes"]:
                text = o["pair"].format(*codes) if len(codes) == 2 else ("(042)" if "(" in o["pair"] else "042")
                put(at["code"], y, text)
            if amount is not None:
                put(at["amount"], y, _amount(amount, o["style"]))
            if o["colon"]:
                put(at["amount"] + 4, y, ":")
            if o["extra"] and amount is not None:
                put(at["extra"], y, {"zero": "0", "earlier": _amount(int(amount * 0.8), o["style"]), "rate": "6.00"}[o["extra"]])
            if o["lines"]:
                c.line(right - width, 842 - y - pitch * 0.3, right + 4, 842 - y - pitch * 0.3)
            y += pitch
        if o["lines"]:
            for x in (right + 4, right - width):
                c.line(x, 842 - 150 + pitch * 0.7, x, 842 - y + pitch * 0.7)
    put(560, 700, "אנו מאשרים כי הפרטים לעיל נכונים. חתימה וחותמת המעביד")
    c.save()
    return {k: Decimal(v) for k, v in truth.items() if k not in o["empty"]}


def scan(pdf_path, out, dpi=300, angle=0.0, noise=0, blur=0.0, quality=85):
    """A picture of the page, as a scanner or a phone makes it."""
    import pypdfium2
    from PIL import Image, ImageChops, ImageFilter
    pdf = pypdfium2.PdfDocument(pdf_path)
    image = pdf[0].render(scale=dpi / 72).to_pil().convert("L")
    pdf.close()
    if angle:
        image = image.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    if noise:
        r, side = random.Random(0), 300
        tile = Image.frombytes("L", (side, side), bytes(min(255, max(0, round(r.gauss(128, noise)))) for _ in range(side * side)))
        grain = Image.new("L", image.size)
        for x in range(0, image.size[0], side):
            for y in range(0, image.size[1], side):
                grain.paste(tile, (x, y))
        image = ImageChops.add(image, grain, offset=-128)
    image.save(out, quality=quality)
    return out
