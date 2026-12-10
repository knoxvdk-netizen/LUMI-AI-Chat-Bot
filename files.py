"""
File tools for Lumi.

Lumi itself is too small to really read a file or really see a picture.
So this code examines the file and works everything out. Lumi has learned to
write 'tool tags' like {words} or {find:dragon}; chat.py fills in the real
values from this analysis.

Security:
  * Only known file types, checked by extension AND content.
  * Size limits (text 2 MB, image 20 MB / 40 megapixels) against huge or
    'decompression bomb' files.
  * Files are only read, never run, and not copied: we only keep the results
    of the analysis (and a small preview).
"""
import base64
import io
import os
import re
from collections import Counter

TEXT_EXT = {".txt", ".md", ".py", ".csv", ".json", ".log", ".html", ".css", ".js"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000

STOPWORDS = set("""
the a an and or of to in is it that for on with as at by this be are was were not you i
he she we they his her its our their from but if then else so do does did has have had
can will would there what which who when where how all any some no yes my your me him them
return def import self true false none
""".split())

# color names for what Lumi 'sees'
PALETTE = {
    "black": (20, 20, 20), "white": (240, 240, 240), "gray": (128, 128, 128),
    "light gray": (195, 195, 195), "dark gray": (65, 65, 65), "red": (200, 30, 30),
    "dark red": (120, 20, 20), "orange": (240, 140, 30), "yellow": (240, 220, 40),
    "green": (50, 160, 60), "dark green": (25, 80, 35), "light green": (150, 220, 120),
    "blue": (40, 90, 210), "dark blue": (20, 35, 100), "light blue": (130, 190, 240),
    "purple": (130, 50, 170), "pink": (240, 140, 190), "brown": (120, 75, 40),
    "beige": (220, 200, 160), "turquoise": (40, 190, 190),
}


class FileError(Exception):
    pass


def safe_name(path):
    """File name with only characters Lumi knows (the model has a fixed alphabet)."""
    name = os.path.basename(path)
    name = re.sub(r"[^A-Za-z0-9.\-]+", "-", name).strip("-.") or "file"
    return name[:40]


def kind_of(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXT:
        return "text"
    if ext in IMAGE_EXT:
        return "image"
    raise FileError(f"Lumi can't open this kind of file ({ext or '-'}). "
                    "Try a text file (.txt, .md, .py, .csv) or an image (.png, .jpg).")


def analyse(path):
    if not os.path.isfile(path):
        raise FileError("File not found.")
    return analyse_text(path) if kind_of(path) == "text" else analyse_image(path)


# ------------------------------------------------------------------ text
def _sentences(text):
    flat = " ".join(text.split())
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", flat) if p.strip()]


def _clip(s, n=160):
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def analyse_text(path):
    if os.path.getsize(path) > MAX_TEXT_BYTES:
        raise FileError("This text file is too big (2 MB max).")
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_BYTES + 1)
    if b"\x00" in raw[:4096]:
        raise FileError("This doesn't look like a text file (it contains binary data).")
    text = raw.decode("utf-8", errors="replace")
    words = re.findall(r"[^\W_]+", text.lower())
    freq = Counter(words)
    top = [w for w, _ in freq.most_common(60) if w not in STOPWORDS and len(w) > 2 and not w.isdigit()][:5]
    sents = _sentences(text)
    n = len(words)
    minutes = n / 200
    readtime = "less than a minute" if minutes < 1 else \
        "about 1 minute" if minutes < 1.5 else f"about {round(minutes)} minutes"
    return {
        "kind": "text", "name": safe_name(path), "words": n, "lines": text.count("\n") + 1 if text else 0,
        "chars": len(text), "topwords": ", ".join(top) if top else "(no clear words)",
        "first": _clip(sents[0]) if sents else "(empty file)",
        "last": _clip(sents[-1]) if sents else "(empty file)",
        "readtime": readtime,
        # for {find:...}: only the word counts, not the whole text
        "freq": dict(freq.most_common(20000)),
    }


# ----------------------------------------------------------------- image
def _color_name(rgb):
    return min(PALETTE, key=lambda k: sum((a - b) ** 2 for a, b in zip(PALETTE[k], rgb)))


def analyse_image(path):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # protection against 'decompression bombs'
    if os.path.getsize(path) > MAX_IMAGE_BYTES:
        raise FileError("This image is too big (20 MB max).")
    try:
        with Image.open(path) as im:
            im.verify()  # checks that it really is a valid image
        with Image.open(path) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise FileError("This image has too many pixels.")
            im.seek(0)
            rgb = im.convert("RGBA")
            bg = Image.new("RGBA", rgb.size, (255, 255, 255, 255))  # transparency on white
            rgb = Image.alpha_composite(bg, rgb).convert("RGB")
    except FileError:
        raise
    except Exception:
        raise FileError("This image couldn't be opened. Is the file broken?")

    small = rgb.copy()
    small.thumbnail((96, 96))
    # main colors: reduce the palette to 6 colors and count
    q = small.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    names = []
    for cnt, idx in sorted(q.getcolors(), reverse=True):
        name = _color_name(tuple(pal[idx * 3: idx * 3 + 3]))
        if name not in names and cnt / (small.width * small.height) > 0.05:
            names.append(name)
    names = names[:3] or ["gray"]
    lum = sum(small.convert("L").getdata()) / (small.width * small.height)
    bright = "very dark" if lum < 50 else "dark" if lum < 100 else \
        "medium bright" if lum < 160 else "bright" if lum < 215 else "very bright"
    orient = "square" if abs(w - h) <= 0.05 * max(w, h) else ("landscape" if w > h else "portrait")

    thumb = rgb.copy()
    thumb.thumbnail((240, 240))
    buf = io.BytesIO()
    thumb.save(buf, "PNG")
    return {
        "kind": "image", "name": safe_name(path), "width": w, "height": h,
        "color": names[0], "colors": " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0],
        "brightness": bright, "orientation": orient,
        "thumb": base64.b64encode(buf.getvalue()).decode("ascii"),
    }


# -------------------------------------------------------------- tool tags
TAG_RE = re.compile(r"\{(find:[^{}]{1,40}|[a-z]{3,12})\}")


def fill_file_tags(text, info):
    """Replaces {words}, {color}, {find:dragon} etc. with real values."""
    def sub(m):
        key = m.group(1)
        if info is None:
            return "?"
        if key.startswith("find:"):
            if "freq" not in info:
                return "0"
            parts = re.findall(r"[^\W_]+", key[5:].strip().lower())
            return str(info["freq"].get(parts[0], 0)) if len(parts) == 1 else "?"
        val = info.get(key)
        return str(val) if val is not None and key not in ("freq", "thumb", "kind") else m.group(0)
    return TAG_RE.sub(sub, text)


def marker(info):
    """The line Lumi sees when you send a file."""
    return f"(file: {info['name']}, {info['kind']})"
