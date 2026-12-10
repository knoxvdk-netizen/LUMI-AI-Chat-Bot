"""
Pixel-art icons for the Lumi app, drawn by hand as grids.

Every character is one pixel:  '.' = transparent,  'a' = main color,
'b' = second color,  'c' = accent. When drawing, the pixels are scaled up
with 'nearest neighbour', so they stay sharp and blocky.
"""
from PIL import Image

ICONS = {
    "clip": """
        ...aaaa..
        ..a....a.
        ..a.aa.a.
        ..a.a..a.
        a.a.a..a.
        a.a.a..a.
        a.a.a..a.
        a.a.a..a.
        a.a.a..a.
        a.a....a.
        a..aaaa..
        a.......a
        .a.....a.
        ..aaaaa..
    """,
    "doc": """
        aaaaaaa...
        a.....aa..
        a.....aba.
        a.....abba
        a.....aaaa
        a........a
        a.bbbbbb.a
        a........a
        a.bbbbbb.a
        a........a
        a.bbbbb..a
        a........a
        aaaaaaaaaa
    """,
    "image": """
        aaaaaaaaaaaa
        a..........a
        a.......cc.a
        a.......cc.a
        a..........a
        a...b......a
        a..bbb...b.a
        a.bbbbb.bbba
        abbbbbbbbbba
        aaaaaaaaaaaa
    """,
    "lock": """
        ..aaaa..
        .a....a.
        .a....a.
        .a....a.
        bbbbbbbb
        bbbbbbbb
        bbb..bbb
        bbb..bbb
        bbbbbbbb
        bbbbbbbb
    """,
    "search": """
        ..aaaa....
        .a....a...
        a......a..
        a......a..
        a......a..
        a......a..
        .a....a...
        ..aaaaaa..
        .......aa.
        ........aa
    """,
    "pencil": """
        ........aa
        .......abb
        ......abba
        .....abba.
        ....abba..
        ...abba...
        ..abba....
        .acba.....
        .cca......
        cc........
    """,
    "refresh": """
        ...aaaa.a.
        ..a....aa.
        .a....aaa.
        a.........
        a.........
        a.........
        a........a
        .a......a.
        ..a....a..
        ...aaaa...
    """,
    "send": """
        aa........
        aaaa......
        aaaaaa....
        aaaaaaaa..
        aaaaaaaaaa
        aaaaaaaa..
        aaaaaa....
        aaaa......
        aa........
    """,
    "x": """
        aa....aa
        aaa..aaa
        .aaaaaa.
        ..aaaa..
        ..aaaa..
        .aaaaaa.
        aaa..aaa
        aa....aa
    """,
    "plus": """
        ...aa...
        ...aa...
        ...aa...
        aaaaaaaa
        aaaaaaaa
        ...aa...
        ...aa...
        ...aa...
    """,
    "copy": """
        ...aaaaaa
        ...a....a
        aaaaaa..a
        a....a..a
        a....a..a
        a....aaaa
        a....a...
        aaaaaa...
    """,
    "check": """
        ........a
        .......aa
        a.....aa.
        aa...aa..
        .aa.aa...
        ..aaa....
        ...a.....
    """,
    # Lumi itself: a glowing ball
    "lumi": """
        ....cccc....
        ..cc....cc..
        .c..aaaa..c.
        .c.abbaaa.c.
        c.abbaaaaa.c
        c.abaaaaaa.c
        c.aaaaaaaa.c
        c.aaaaaaaa.c
        .c.aaaaaa.c.
        .c..aaaa..c.
        ..cc....cc..
        ....cccc....
    """,
}


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def render(name, a, b=None, c=None, scale=2):
    """Make a PIL image of an icon in the given colors."""
    rows = [r.strip() for r in ICONS[name].strip("\n").splitlines() if r.strip()]
    w, h = max(len(r) for r in rows), len(rows)
    colors = {"a": _hex(a), "b": _hex(b or a), "c": _hex(c or a)}
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = img.load()
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in colors:
                px[x, y] = colors[ch]
    return img.resize((w * scale, h * scale), Image.NEAREST)


_cache = {}


def tk_icon(name, a, b=None, c=None, scale=2):
    """Same as render(), but as a Tk image (and kept, so it doesn't disappear)."""
    from PIL import ImageTk
    key = (name, a, b, c, scale)
    if key not in _cache:
        _cache[key] = ImageTk.PhotoImage(render(name, a, b, c, scale))
    return _cache[key]


if __name__ == "__main__":  # proefvel: python pixelart.py proef.png
    import sys
    sheet = Image.new("RGBA", (len(ICONS) * 60 + 20, 80), (20, 22, 28, 255))
    for i, n in enumerate(ICONS):
        im = render(n, "#c9ced9", "#5c6172", "#f5c542", scale=3) if n != "lumi" else \
            render(n, "#f5c542", "#fff3d2", "#7a5f1c", scale=3)
        sheet.alpha_composite(im, (20 + i * 60, 20))
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(sys.argv[1])
