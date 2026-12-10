"""
Lumi's logo: the U of LUMI is the screw base of a light bulb, with the bulb on top.

    python logo.py      -> writes everything in assets/:
        logo-light.svg / .png   wordmark for light backgrounds
        logo-dark.svg  / .png   wordmark for dark backgrounds
        icon.svg / icon.png     app icon (bulb-U on a dark rounded tile)
        icon.ico                Windows icon (16-256 px)

Everything is drawn from the same simple geometry (units below), so the SVG and
the PNG versions are identical. The app uses draw_mark() for its own logos.
"""
import math
import os

from PIL import Image, ImageChops, ImageDraw

YELLOW = "#FFC400"
INK_LIGHT = "#2B2F3A"   # letters on a light background
INK_DARK = "#D6D9E0"    # letters on a dark background
TILE = "#14161C"        # app icon background

# --- geometry, in units. Letters are one even line (stroke S) with round ends.
S = 18
L = [(9, 9), (9, 91), (55, 91)]
M = [(166, 91), (166, 9), (198, 58), (230, 9), (230, 91)]
I = [(256, 9), (256, 91)]
U_LEFT, U_RIGHT, U_TOP, U_BEND, U_R = 77, 141, 9, 59, 32       # U = two arms + half circle
THREAD = [((86, 40), (132, 48)), ((86, 58), (132, 66))]        # slanted screw thread
THREAD_W = 10
GAP = 6                                                        # space between bulb and base
BULB = (109, 2, 27)                                            # x, y, radius
RAYS = (-90, -45, -135)
RAY_IN, RAY_OUT, RAY_W = 37, 47, 7
WORD_BOX = (-4, -62, 274, 160)                                 # x, y, w, h
MARK_BOX = (37, -46, 144, 144)


# ================================================================== SVG
def _u_path():
    return (f"M{U_LEFT} {U_TOP}V{U_BEND}A{U_R} {U_R} 0 0 0 {U_RIGHT} {U_BEND}V{U_TOP}")


def _svg_mark(ink, uid, rays=True, thread=True):
    cx, cy, r = BULB
    gap = f'<path d="{_u_path()}" stroke-width="{S + 2 * GAP}"/>'
    th = "".join(f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}"/>' for a, b in THREAD) if thread else ""
    thgap = th.replace("/>", f' stroke-width="{THREAD_W + 2 * GAP}"/>')
    ray = ""
    if rays:
        for ang in RAYS:
            t = math.radians(ang)
            ray += (f'<line x1="{cx + RAY_IN * math.cos(t):.2f}" y1="{cy + RAY_IN * math.sin(t):.2f}" '
                    f'x2="{cx + RAY_OUT * math.cos(t):.2f}" y2="{cy + RAY_OUT * math.sin(t):.2f}"/>')
    return (f'<mask id="{uid}"><rect x="-100" y="-100" width="500" height="300" fill="#fff"/>'
            f'<g stroke="#000" stroke-linecap="round" fill="none">{gap}{thgap}</g></mask>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{YELLOW}" mask="url(#{uid})"/>'
            f'<g stroke="{YELLOW}" stroke-width="{RAY_W}" stroke-linecap="round">{ray}</g>'
            f'<g stroke="{ink}" stroke-width="{S}" stroke-linecap="round" stroke-linejoin="round" fill="none">'
            f'<path d="{_u_path()}"/>'
            f'<g stroke-width="{THREAD_W}">{th}</g></g>')


def _pts(p):
    return "M" + "L".join(f"{x} {y}" for x, y in p)


def svg_wordmark(ink):
    x, y, w, h = WORD_BOX
    letters = "".join(f'<path d="{_pts(p)}"/>' for p in (L, M, I))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" width="{w * 3}" height="{h * 3}">'
            f'<title>Lumi</title>{_svg_mark(ink, "m")}'
            f'<g stroke="{ink}" stroke-width="{S}" stroke-linecap="round" stroke-linejoin="round" fill="none">'
            f'{letters}</g></svg>')


def svg_icon():
    x, y, w, h = MARK_BOX
    cx = BULB[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" width="512" height="512">'
            f'<title>Lumi</title><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="32" fill="{TILE}"/>'
            f'<g transform="translate({cx} 26) scale(.8) translate({-cx} -26)">{_svg_mark(INK_DARK, "i")}</g></svg>')


# ================================================================== PNG (Pillow)
class _Pen:
    """Draws in 'units' on a big canvas (supersampling = smooth edges)."""
    def __init__(self, size, box, k):
        self.k, self.ox, self.oy = k, box[0], box[1]
        self.wk = k          # how big one unit of line width or radius is

    def p(self, x, y):
        return ((x - self.ox) * self.k, (y - self.oy) * self.k)

    def line(self, d, pts, w):
        w = w * self.wk
        q = [self.p(*pt) for pt in pts]
        for a, b in zip(q, q[1:]):
            d.line([a, b], fill=255, width=round(w))
        for x, y in q:  # round ends and joins
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)

    def u(self, d, w):
        self.line(d, [(U_LEFT, U_TOP), (U_LEFT, U_BEND)], w)
        self.line(d, [(U_RIGHT, U_TOP), (U_RIGHT, U_BEND)], w)
        cx, cy = self.p(109, U_BEND)
        r, ww = U_R * self.wk, w * self.wk
        d.arc((cx - r - ww / 2, cy - r - ww / 2, cx + r + ww / 2, cy + r + ww / 2), 0, 180, fill=255, width=round(ww))


def _draw(img, box, k, ink, letters, rays, thread, scale_mark=1.0):
    """Draws the logo on img. scale_mark shrinks the mark around (109, 12) (used for the icon)."""
    W, H = img.size
    pen = _Pen(img.size, box, k)
    if scale_mark != 1.0:  # scale around a fixed point, like the SVG transform
        cx0, cy0 = 109, 26
        pen.p = lambda x, y, _p=pen.p: _p(cx0 + (x - cx0) * scale_mark, cy0 + (y - cy0) * scale_mark)
        pen.wk = k * scale_mark
    new = lambda: Image.new("L", (W, H), 0)

    bulb, gap, ink_m, ray_m = new(), new(), new(), new()
    bx, by, br = BULB
    x, y = pen.p(bx, by)
    rr = br * pen.wk
    ImageDraw.Draw(bulb).ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    dg = ImageDraw.Draw(gap)
    pen.u(dg, S + 2 * GAP)
    di = ImageDraw.Draw(ink_m)
    pen.u(di, S)
    if thread:
        for a, b in THREAD:
            pen.line(dg, [a, b], THREAD_W + 2 * GAP)
            pen.line(di, [a, b], THREAD_W)
    if rays:
        dr = ImageDraw.Draw(ray_m)
        for ang in RAYS:
            t = math.radians(ang)
            pen.line(dr, [(bx + RAY_IN * math.cos(t), by + RAY_IN * math.sin(t)),
                          (bx + RAY_OUT * math.cos(t), by + RAY_OUT * math.sin(t))], RAY_W)
    if letters:
        for pts in (L, M, I):
            pen.line(di, pts, S)
    img.paste(YELLOW, mask=ImageChops.subtract(bulb, gap))
    img.paste(YELLOW, mask=ray_m)
    img.paste(ink, mask=ink_m)
    return img


def draw_wordmark(height, ink):
    x, y, w, h = WORD_BOX
    k = height * 4 / h
    img = Image.new("RGBA", (round(w * k), round(h * k)), (0, 0, 0, 0))
    _draw(img, WORD_BOX, k, ink, letters=True, rays=True, thread=True)
    return img.resize((round(w * height / h), height), Image.LANCZOS)


def draw_mark(size, ink=INK_DARK):
    """Just the bulb-U, transparent (for inside the app). Small sizes leave out the details."""
    k = size * 4 / MARK_BOX[2]
    img = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    _draw(img, MARK_BOX, k, ink, letters=False, rays=size >= 64, thread=size >= 32, scale_mark=0.9)
    return img.resize((size, size), Image.LANCZOS)


def draw_icon(size):
    """App icon: the bulb-U on a dark rounded tile."""
    k = size * 4 / MARK_BOX[2]
    img = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), radius=32 * k, fill=TILE)
    _draw(img, MARK_BOX, k, INK_DARK, letters=False, rays=size >= 64, thread=size >= 32, scale_mark=0.8)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
    os.makedirs(out, exist_ok=True)
    for name, ink in (("light", INK_LIGHT), ("dark", INK_DARK)):
        with open(os.path.join(out, f"logo-{name}.svg"), "w", encoding="utf-8") as f:
            f.write(svg_wordmark(ink))
        draw_wordmark(300, ink).save(os.path.join(out, f"logo-{name}.png"))
    with open(os.path.join(out, "icon.svg"), "w", encoding="utf-8") as f:
        f.write(svg_icon())
    draw_icon(512).save(os.path.join(out, "icon.png"))
    sizes = [16, 24, 32, 48, 64, 128, 256]
    icons = [draw_icon(n) for n in sizes]
    icons[-1].save(os.path.join(out, "icon.ico"), append_images=icons[:-1], sizes=[(n, n) for n in sizes])
    print("logo files written to assets/")
