# packaging/icon.py
# Draws the app's icon, webapp/static/icon.ico, used by the shortcut, the small window and the browser tab.
# Run it again only to change the drawing:  python packaging/icon.py
import os

from PIL import Image, ImageDraw, ImageFont

TARGET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "webapp", "static", "icon.ico")
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
BLUE, WHITE = (37, 84, 214, 255), (255, 255, 255, 255)
FONT = r"C:\Windows\Fonts\arialbd.ttf"


def _text(draw, text, center, width, height):
    """The largest letters that fit in the given width and height."""
    size = 4
    while True:
        box = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=ImageFont.truetype(FONT, size + 1))
        if box[2] - box[0] > width or box[3] - box[1] > height:
            break
        size += 1
    draw.text(center, text, font=ImageFont.truetype(FONT, size), fill=BLUE if draw.page else WHITE, anchor="mm")


def draw(size):
    k = 8                                   # drawn larger and reduced, for smooth edges
    n = size * k
    image = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((0, 0, n - 1, n - 1), n * 0.18, fill=BLUE)
    d.page = size >= 48
    if d.page:                              # room for a page and for the whole name
        d.rounded_rectangle((n * 0.07, n * 0.07, n * 0.93, n * 0.93), n * 0.09, fill=WHITE)
        _text(d, "יצירת טופס"[::-1], (n * 0.5, n * 0.29), n * 0.78, n * 0.2)
        _text(d, "135", (n * 0.5, n * 0.64), n * 0.76, n * 0.42)
    else:
        _text(d, "135", (n * 0.5, n * 0.5), n * 0.92, n * 0.7)
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    images = [draw(s) for s in SIZES]
    images[-1].save(TARGET, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
