# form135_builder/signature.py
# Turns a photo or a scan of a signature into ink on a transparent background,
# cropped to the signature. Works in memory only: nothing is saved or sent out.
import base64
import binascii
import io

MAX_SIDE = 1600


class SignatureError(ValueError):
    """The message is shown to the user."""


def clean_signature(content: bytes) -> bytes:
    """Image bytes -> PNG with a transparent background. Raises SignatureError."""
    from PIL import Image, ImageChops, ImageFilter, ImageOps
    try:
        image = Image.open(io.BytesIO(content), formats=("JPEG", "PNG"))
        image.draft("RGB", (MAX_SIDE, MAX_SIDE))
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except Exception as e:
        raise SignatureError("לא ניתן לפתוח את התמונה. צריך קובץ JPG או PNG") from e
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    paper = Image.new("RGBA", image.size, "white")
    paper.alpha_composite(image)
    rgb = paper.convert("RGB")
    # the darkest channel, so that blue ink is as strong as black
    r, g, b = rgb.split()
    gray = ImageChops.darker(ImageChops.darker(r, g), b)

    # The paper around each spot: brighter than thin strokes, and follows shadows in a photo
    small = gray.copy()
    small.thumbnail((200, 200))
    background = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(6)).resize(gray.size)
    ink = ImageChops.subtract(background, gray)
    strongest = _percentile(ink, 0.9998)
    if strongest < 40:
        raise SignatureError("לא מצאנו חתימה בתמונה. כדאי לצלם חתימה בעט כהה על דף לבן")
    low, high = strongest * 0.3, strongest * 0.65
    alpha = ink.point([min(255, max(0, round((v - low) / (high - low) * 255))) for v in range(256)])

    # crop to the strokes; single specks do not count
    solid = alpha.point(lambda v: 255 if v > 128 else 0).filter(ImageFilter.MedianFilter(3))
    box = solid.getbbox() or alpha.getbbox()      # very thin strokes disappear with the specks
    if not box or box[2] - box[0] < 10:
        raise SignatureError("לא מצאנו חתימה בתמונה. כדאי לצלם חתימה בעט כהה על דף לבן")
    share = solid.histogram()[255] / ((box[2] - box[0]) * (box[3] - box[1]))
    if share > 0.6:
        raise SignatureError("התמונה כהה מדי ואי אפשר להבחין בחתימה. כדאי לצלם רק את החתימה, על דף לבן")
    pad = max(2, (box[3] - box[1]) // 40)
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(gray.width, box[2] + pad), min(gray.height, box[3] + pad))
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    out = out.crop(box)
    buffer = io.BytesIO()
    out.save(buffer, "PNG")
    return buffer.getvalue()


def _percentile(image, share) -> int:
    counts, seen = image.histogram(), 0
    total = sum(counts)
    for value, n in enumerate(counts):
        seen += n
        if seen >= total * share:
            return value
    return 255


def decode_png(text: str) -> bytes:
    """A PNG data URL, as the page keeps it, -> bytes. Empty when it is anything else."""
    head, _, data = (text or "").partition(",")
    if head != "data:image/png;base64":
        return b""
    try:
        return base64.b64decode(data, validate=True)
    except binascii.Error:
        return b""


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()
