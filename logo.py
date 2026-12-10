"""
Lumi's logo: the U of LUMI is the base of a light bulb, with the bulb on top.
Flat and minimal: one gray, one yellow, no shadows.

    python logo.py      -> writes assets/logo.png (wordmark), assets/icon.png and assets/icon.ico (the bulb-U)
"""
import math
import os

from PIL import Image, ImageDraw, ImageFont

GRAY = (138, 138, 138, 255)
YELLOW = (255, 204, 0, 255)
FONT = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "ARLRDBD.TTF")


def _cap(d, a, b, w, fill):
    """Line with round ends."""
    d.line([a, b], fill=fill, width=round(w))
    for x, y in (a, b):
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=fill)


def bulb_u(img, x, top, w, h, rays=True, thread=True):
    """The bulb-U. x/top = top-left of the U, w/h = size of the U. Returns nothing; draws on img."""
    s = w * 0.24                                   # stroke width
    # the base: a clean U (drawn on its own layer, then the inside is cut out)
    u = Image.new("L", img.size, 0)
    du = ImageDraw.Draw(u)
    du.rounded_rectangle((x, top - w, x + w, top + h), radius=w / 2, fill=255)
    du.rounded_rectangle((x + s, top - w, x + w - s, top + h - s), radius=w / 2 - s, fill=0)
    du.rectangle((0, 0, img.width, top + s / 2), fill=0)
    for cx in (x + s / 2, x + w - s / 2):          # round tops, level with the other letters
        du.ellipse((cx - s / 2, top, cx + s / 2, top + s), fill=255)
    if thread:  # the screw thread: one short tab on each side
        t = s * 0.6
        _cap(du, (x + s, top + h * 0.32), (x + w * 0.5, top + h * 0.32), t, 255)
        _cap(du, (x + w - s, top + h * 0.58), (x + w * 0.5, top + h * 0.58), t, 255)

    # the bulb: a yellow circle resting in the base, with a few short rays
    d = ImageDraw.Draw(img)
    br = w * 0.5
    cx, cy = x + w / 2, top - br * 0.65
    d.ellipse((cx - br, cy - br, cx + br, cy + br), fill=YELLOW)
    for ang in ((-90, -45, -135, 0, 180) if rays else ()):
        a = math.radians(ang)
        _cap(d, (cx + br * 1.35 * math.cos(a), cy + br * 1.35 * math.sin(a)),
             (cx + br * 1.7 * math.cos(a), cy + br * 1.7 * math.sin(a)), s * 0.45, YELLOW)
    img.paste(GRAY, mask=u)                        # the base sits in front of the bulb


def bulb_height(w, rays=True):
    """How far the bulb (and rays) reach above the top of the U."""
    br = w * 0.5
    return br * 0.65 + br * (1.7 + 0.12 if rays else 1.0)


def draw_icon(size):
    """App icon: only the bulb-U, square, transparent. Tiny sizes leave out the rays and thread."""
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    detail = size >= 40
    h_per_w = 0.95
    w = S * 0.94 / (bulb_height(1, detail) + h_per_w)
    h = w * h_per_w
    above = bulb_height(w, detail)
    top = (S - (above + h)) / 2 + above
    bulb_u(img, (S - w) / 2, top, w, h, rays=detail, thread=detail)
    return img.resize((size, size), Image.LANCZOS)


def draw_wordmark(height=600):
    """L [bulb-U] M I, transparent background."""
    S = 4
    H = height * S
    cap = H * 0.44
    font = ImageFont.truetype(FONT, round(cap / 0.716))
    uw = cap * 0.8
    top = H - cap - H * 0.03
    img = Image.new("RGBA", (int(H * 2.5), H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def text(x, s):
        bb = font.getbbox(s)
        d.text((x - bb[0], top - bb[1]), s, font=font, fill=GRAY)
        return x + bb[2] - bb[0]

    gap = cap * 0.16
    x = text(H * 0.04, "L") + gap
    bulb_u(img, x, top, uw, cap)
    x = text(x + uw + gap, "M") + gap
    x = text(x, "I")
    img = img.crop((0, 0, round(x + H * 0.04), H))
    return img.resize((img.width // S, H // S), Image.LANCZOS)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(os.path.join(here, "assets"), exist_ok=True)
    draw_wordmark(600).save(os.path.join(here, "assets", "logo.png"))
    draw_icon(512).save(os.path.join(here, "assets", "icon.png"))
    sizes = [16, 24, 32, 48, 256]
    icons = [draw_icon(n) for n in sizes]
    icons[-1].save(os.path.join(here, "assets", "icon.ico"), append_images=icons[:-1],
                   sizes=[(n, n) for n in sizes])
    print("assets/logo.png, assets/icon.png and assets/icon.ico written")
