# text_extractor/number_cells.py
# A second reading of the numbers on a scanned page.
#
# Tesseract reads a Hebrew page as words, and there digits are often misread or skipped. Here every number is cut
# out of the picture, all of them are pasted one under the other on a clean sheet, and the sheet is read as digits
# only, a few times in different ways. A reading is accepted when most of the ways agree.
import re
from collections import Counter

HEBREW = re.compile(r"[א-ת]")
# height of a row on the sheet, digits only, and the share of the letters' darkness that is kept (0: the picture as it is)
WAYS = ((36, True, 0), (44, True, 0), (56, True, 0), (56, False, 0), (64, True, 150))
AGREE = 3
# an amount, a number of any length, a code or a pair of codes, a date, a percentage
SHAPE = re.compile(r"\(?-?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?-?\)?|\(?-?\d+(?:\.\d{1,4})?-?\)?|\(?\d{2,3}[,/]\d{2,3}\)?|[(,/]?\d{2,3}[),/]?"
                   r"|\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d+(?:\.\d+)?%|\d{5,9}[-/]\d{1,2}")
MAX_CELLS = 400
_KEPT = "0123456789.,/()%-"


def _runs(strip, gap):
    """Where there is ink along a strip of the page: [(start, end)], parts closer than `gap` together."""
    from PIL import Image
    width, height = strip.size
    if width < 1 or height < 1:
        return []
    column = strip.point(lambda v: 255 if v < 165 else 0).resize((width, 1), Image.BOX).tobytes()
    runs = []
    for x, ink in enumerate(column):
        if ink < 255 / height * 0.6:
            continue
        if runs and x - runs[-1][1] <= gap:
            runs[-1][1] = x + 1
        else:
            runs.append([x, x + 1])
    return runs


def _whole_height(image, x0, x1, y, height):
    """The top and bottom of the number itself: its ink, from the middle of the row until an empty line."""
    top, bottom = max(0, int(y - height * 1.3)), min(image.size[1], int(y + height * 1.3))
    strip = image.crop((int(x0), top, int(x1), bottom))
    if min(strip.size) < 1:
        return top, bottom
    ink = [v > 0 for v in strip.point(lambda v: 255 if v < 165 else 0).resize((1, strip.size[1]), _box()).tobytes()]
    first = last = int(y) - top
    while first > 0 and (any(ink[max(0, first - 2):first]) or first > y - top - height * 0.3):
        first -= 1
    while last < len(ink) - 1 and (any(ink[last + 1:last + 3]) or last < y - top + height * 0.3):
        last += 1
    if last - first > height * 2.2:      # joined to a line of the table or to another row
        return int(y - height * 0.75), int(y + height * 0.75)
    return top + first - 1, top + last + 2


def _box():
    from PIL import Image
    return Image.BOX


def _is_word(w):
    return len(HEBREW.findall(w["text"])) >= 2 or bool(HEBREW.search(w["text"]) and re.search(r"\d{2}", w["text"]))


def typical_height(words):
    heights = sorted(w["bbox"][3] - w["bbox"][1] for w in words if _is_word(w) or re.fullmatch(r"[\d,.]{3,}", w["text"]))
    return heights[len(heights) // 2] if heights else 0


def find_cells(image, words):
    """[(box, the words it replaces)]: every place on the rows of the page with ink that was not read as a Hebrew word."""
    height = typical_height(words)
    if not height:
        return []
    rows = []
    for w in sorted(words, key=lambda w: w["bbox"][1] + w["bbox"][3]):
        y = (w["bbox"][1] + w["bbox"][3]) / 2
        if not height * 0.5 <= w["bbox"][3] - w["bbox"][1] <= height * 2:
            continue
        if rows and y - rows[-1][-1][0] <= height * 0.35 and y - rows[-1][0][0] <= height * 0.7:
            rows[-1].append((y, w))
        else:
            rows.append([(y, w)])
    cells, taken = [], set()
    for row in rows:
        y = sorted(y for y, _ in row)[len(row) // 2]
        near = [w for w in words if abs((w["bbox"][1] + w["bbox"][3]) / 2 - y) <= height * 0.7]
        labels = [w["bbox"] for w in near if _is_word(w)]
        core = image.crop((0, int(y - height * 0.45), image.size[0], int(y + height * 0.65)))      # with the commas
        for x0, x1 in _runs(core, height * 0.6):
            # the part of the ink that no Hebrew word covers
            parts = [(x0, x1)]
            for b in labels:
                parts = [p for a, z in parts for p in ((a, min(z, b[0] - 1)), (max(a, b[2] + 1), z)) if p[1] - p[0] > 0] if b[0] < x1 and b[2] > x0 else parts
            for a, z in parts:
                if not height * 0.25 <= z - a <= height * 14:
                    continue
                old = [w for w in near if not _is_word(w) and w["bbox"][0] < z and w["bbox"][2] > a and id(w) not in taken]
                taken.update(map(id, old))
                top, bottom = _whole_height(image, a, z, y, height)
                cells.append(([a, top, z, bottom], old))
    return _merge(cells)[:MAX_CELLS]


def _merge(cells):
    """A label and its amount may stand at slightly different heights, and then the same number is found from both rows."""
    out = []
    for box, old in sorted(cells, key=lambda c: -(c[0][2] - c[0][0])):
        for other, words in out:
            wide = min(box[2], other[2]) - max(box[0], other[0])
            high = min(box[3], other[3]) - max(box[1], other[1])
            if wide > 0.5 * (box[2] - box[0]) and high > 0.5 * min(box[3] - box[1], other[3] - other[1]):
                words += old
                break
        else:
            out.append((box, list(old)))
    return sorted(out, key=lambda c: (c[0][1], c[0][0]))


def _part_of_label(box, text, words, height):
    """A digit or two touching a Hebrew word ("סך" read as 0), or a line of the table read as 1."""
    if re.search(r"[()%.,/]", text) or text in ("42", "042") or len(text) > 2:
        return False
    if text == "1" and box[2] - box[0] < 0.35 * height:
        return True
    y = (box[1] + box[3]) / 2
    return any(_is_word(w) and abs((w["bbox"][1] + w["bbox"][3]) / 2 - y) <= height * 0.6
               and -height < max(w["bbox"][0] - box[2], box[0] - w["bbox"][2]) <= height * 0.8 for w in words)


def _sheet(image, cells, height, dark=0):
    from PIL import Image
    rows = []
    for box, _ in cells:
        margin = max(2, int((box[3] - box[1]) * 0.12))
        inside = image.crop((max(0, int(box[0]) - 1), int(box[1]), min(image.size[0], int(box[2]) + 1), int(box[3])))
        crop = Image.new("L", (inside.size[0] + 2 * margin, inside.size[1] + 2 * margin), 255)
        crop.paste(inside, (margin, margin))
        rows.append(crop.resize((max(1, round(crop.size[0] * height / max(crop.size[1], 1))), height), Image.LANCZOS))
    gap = height // 4
    sheet = Image.new("L", (max(r.size[0] for r in rows) + 40, (height + gap) * len(rows) + 40), 255)
    centers = []
    for i, r in enumerate(rows):
        sheet.paste(r, (20, 20 + i * (height + gap)))
        centers.append(20 + i * (height + gap) + height / 2)
    return sheet.point(lambda v: 0 if v < dark else 255) if dark else sheet, centers


def _tidy(text):
    text = re.sub(r"^[^\d(]+|[^\d)%]+$", "", text)
    text = re.sub(r"(?<=\d)\.(?=\d{3}(?:\D|$))", ",", text)      # "91.234" is 91,234
    return text


def _fills(text, box, height):
    """Is the text about as wide as its cell? If not, a part of the number was not read."""
    wide = sum(0.35 if ch in ".,/()-" else 0.8 for ch in text) * height
    # a colon may stand beside the only digit
    return (0.4 if len(text) == 1 else 0.6) * (box[2] - box[0]) <= wide <= 1.9 * (box[2] - box[0])


def _digits(text):
    return re.sub(r"\D", "", text)


def read_cells(image, cells, pytesseract) -> list:
    """For each cell: (the text most readings agree on or "", how many agree, all the readings)."""
    from concurrent.futures import ThreadPoolExecutor

    def read(way):
        height, digits, dark = way
        sheet, centers = _sheet(image, cells, height, dark)
        config = "--psm 6" + (f" -c tessedit_char_whitelist={_KEPT}" if digits else "")
        data = pytesseract.image_to_data(sheet, lang="eng", config=config, output_type=pytesseract.Output.DICT)
        out = [""] * len(cells)
        for i, text in enumerate(data["text"]):
            if text.strip():
                y = data["top"][i] + data["height"][i] / 2
                out[min(range(len(centers)), key=lambda j: abs(centers[j] - y))] += text.strip()
        return [_tidy(t) for t in out]

    with ThreadPoolExecutor(len(WAYS)) as pool:
        readings = list(pool.map(read, WAYS))
    result = []
    for (_, old), every in zip(cells, zip(*readings)):
        # the first reading of the page votes too, when it was sure
        first = [w["text"] for w in old if w.get("conf", 0) >= 90] if len(old) == 1 else []
        votes = [v for v in (*every, *first) if SHAPE.fullmatch(v)]
        # the same digits count as the same reading, whatever was read between them
        ranked = Counter(map(_digits, votes)).most_common(2) + [("", 0)] * 2
        (digits, count), (_, second) = ranked[:2]
        same = Counter(v for v in votes if _digits(v) == digits)
        result.append((same.most_common(1)[0][0] if count >= AGREE and count > second else "", min(count, len(WAYS)), every))
    return result


def reread_numbers_on_page(page):
    """Corrects page["words"] of a scanned page: numbers are read again, and numbers that were skipped are added."""
    image, pytesseract = page["picture"]()
    words = page["words"]
    cells = find_cells(image, words)
    if not cells:
        return
    height = typical_height(words)
    replaced, added, page["cells"] = {}, [], []
    for (box, old), (text, votes, every) in zip(cells, read_cells(image, cells, pytesseract)):
        if text and not _fills(text, box, height) or not old and votes < len(WAYS) - 1:
            text = ""
        if text and _part_of_label(box, text, words, height):
            text = ""
        page["cells"].append((box, every, bool(text)))      # for the anonymized report
        if not text:
            for w in old:
                # a number that the closer look does not confirm is not used, unless the first reading was sure of it
                if re.search(r"\d", w["text"]):
                    w["doubtful"] = True
                    if w.get("conf", 0) < 90 or not SHAPE.fullmatch(w["text"]):
                        w["text"] = "?" + w["text"]
            continue
        new = {"text": text, "bbox": [float(v) for v in box], "conf": 100.0 * votes / len(WAYS), "reread": True}
        first = [w for w in old if w.get("conf", 0) >= 90 and SHAPE.fullmatch(w["text"])]
        # most ways must agree, and the first reading must not say something else
        if votes < len(WAYS) - 1 or len(old) == 1 and first and _digits(first[0]["text"]) != _digits(text):
            new["doubtful"] = True
        if old:
            replaced[id(old[0])] = new
            replaced.update({id(w): None for w in old[1:]})
        else:
            added.append(new)
    page["words"] = [w for w in (replaced.get(id(w), w) for w in words) if w] + added
    page["full_text"] = " ".join(w["text"] for w in page["words"])
