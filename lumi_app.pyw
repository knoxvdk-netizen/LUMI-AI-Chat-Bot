"""
Lumi — desktop app.   Double-click this file, or: pythonw lumi_app.pyw

* Runs 100% locally: no internet, no network port, nobody else can get in.
* Chats are saved in %APPDATA%\\Lumi\\chats (plain JSON files).
* Answers appear live, letter by letter, as the model predicts them.

Shortcuts: Ctrl+N new chat · Ctrl+F search · Ctrl+R retry answer · Esc back to the input box
"""
import ctypes
import datetime
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import files  # noqa: E402  (file analysis, see files.py)
from pixelart import tk_icon, render as render_icon  # noqa: E402  (pixel-art icons)

# ------------------------------------------------------------------ style
BG, SIDEBAR, PANEL, BORDER = "#14161c", "#0f1115", "#1c1f28", "#2c3040"
HOVER, SELECTED = "#1a1d25", "#232733"
USER_BG, BOT_BG = "#3a5bd9", "#222632"
TEXT, MUTED, DIM, ACCENT, ACCENT_HI = "#e8e8ee", "#8a8fa0", "#5c6172", "#f5c542", "#ffd666"
GREEN, RED = "#4ade80", "#ff6b6b"
FONT = ("Segoe UI", 11)
FONT_SMALL = ("Segoe UI", 9)
FONT_TINY = ("Segoe UI", 8)
FONT_SIDE = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI Semibold", 10)
FONT_TITLE = ("Segoe UI Semibold", 13)
FONT_HERO = ("Segoe UI Semibold", 20)
MAX_INPUT = 500

# ---- all texts of the app in one place
UI = {
    "new_chat": "New chat", "search": "Search chats", "ask": "Ask Lumi something...",
    "send": "Send", "copy": "Copy", "copied": "Copied", "again": "Retry",
    "hints": "Enter to send  ·  paperclip = file  ·  Ctrl+N new  ·  Ctrl+F search  ·  Ctrl+R retry",
    "private": " offline · private", "hero": "How can I help you?",
    "hero_sub": "I'm Lumi, a mini-AI that runs entirely on your computer.",
    "file_chip": "Look at a file",
    "suggestions": ["Give me a riddle", "What is 7 times 8?", "Tell a fact",
                    "How do you spell hospital?", None, "What can you do?"],
    "no_results": "No results", "no_chats": "No chats yet",
    "today": "Today", "yesterday": "Yesterday", "week": "Past week", "earlier": "Earlier",
    "delete_title": "Delete chat", "delete_q": "Delete '{t}' permanently?",
    "loading": "Loading Lumi...", "ready": "Ready · offline on your {w}\n{p:.1f}M parameters · model verified",
    "load_fail": "Model could not load.", "pick_file": "Choose a file for Lumi",
    "read_fail": "This file could not be read.", "oops": "Oops, something went wrong in my brain.",
    "stats": "{w} words · {r} lines", "copy_text": "Copy text",
    "ft_all": "Text and images", "ft_text": "Text files", "ft_img": "Images",
}


def T(key):
    return UI[key]


def filetypes():
    return [(T("ft_all"), " ".join("*" + e for e in sorted(files.TEXT_EXT | files.IMAGE_EXT))),
            (T("ft_text"), " ".join("*" + e for e in sorted(files.TEXT_EXT))),
            (T("ft_img"), " ".join("*" + e for e in sorted(files.IMAGE_EXT)))]


APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Lumi")
DATA_DIR = os.path.join(APP_DIR, "chats")
SETTINGS = os.path.join(APP_DIR, "settings.json")
ID_RE = re.compile(r"^[0-9a-f]{32}$")  # file names never come from user input
GEOM_RE = re.compile(r"^\d{3,5}x\d{3,5}[+-]-?\d{1,5}[+-]-?\d{1,5}$")


# ------------------------------------------------------------- storage
class Store:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)

    def _path(self, cid):
        if not ID_RE.match(cid):
            raise ValueError("invalid chat id")
        return os.path.join(DATA_DIR, cid + ".json")

    def list(self):
        convs = []
        for name in os.listdir(DATA_DIR):
            cid = name[:-5]
            if name.endswith(".json") and ID_RE.match(cid):
                try:
                    convs.append(self.load(cid))
                except (OSError, ValueError, KeyError):
                    pass  # skip a broken file instead of crashing
        return sorted(convs, key=lambda c: c["updated"], reverse=True)

    def load(self, cid):
        with open(self._path(cid), encoding="utf-8") as f:
            c = json.load(f)
        if not isinstance(c.get("messages"), list) or not isinstance(c.get("history"), str):
            raise ValueError("invalid file")
        return c

    def save(self, conv):
        conv["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
        tmp = self._path(conv["id"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(conv, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._path(conv["id"]))  # atomic: never a half-written file

    def delete(self, cid):
        try:
            os.remove(self._path(cid))
        except FileNotFoundError:
            pass


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(s):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(s, f)
    except OSError:
        pass


def new_conv():
    return {"id": os.urandom(16).hex(), "title": T("new_chat"), "messages": [], "history": "",
            "prev_history": "", "updated": datetime.datetime.now().isoformat(timespec="seconds")}


def now_hm():
    return datetime.datetime.now().strftime("%H:%M")


def day_group(iso):
    try:
        d = datetime.datetime.fromisoformat(iso).date()
    except ValueError:
        return T("earlier")
    diff = (datetime.date.today() - d).days
    return T("today") if diff == 0 else T("yesterday") if diff == 1 else \
        T("week") if diff < 7 else T("earlier")


def short_time(iso):
    try:
        d = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return d.strftime("%H:%M") if d.date() == datetime.date.today() else d.strftime("%d-%m")


# ---------------------------------------------------------------- drawing
def round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def make_logo(size):
    """Lumi's logo: a softly glowing ball (smooth, not pixel art)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    s = size * 4  # draw big and scale down = smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((s * .1, s * .1, s * .9, s * .9), fill=(245, 197, 66, 150))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(s * .08)))
    d = ImageDraw.Draw(img)
    d.ellipse((s * .24, s * .24, s * .76, s * .76), fill=(245, 197, 66, 255))
    d.ellipse((s * .34, s * .31, s * .48, s * .45), fill=(255, 243, 210, 255))
    return ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))


def ico(name, color=MUTED, scale=2):
    return tk_icon(name, color, DIM if name == "lock" else "#5c6172", ACCENT, scale=scale)


def dark_titlebar(root):
    """Windows 10/11: dark title bar instead of the default white one."""
    if sys.platform != "win32":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), 4)   # dark mode
        r, g, b = (int(SIDEBAR[i:i + 2], 16) for i in (1, 3, 5))
        color = ctypes.c_int(r | (g << 8) | (b << 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), 4)  # color (Win11)
    except Exception:
        pass


class RoundButton(tk.Canvas):
    """Button with rounded corners and a hover effect."""

    def __init__(self, parent, text, cmd, bg, fg, hover, font=FONT_BOLD, padx=16, pady=9,
                 radius=10, stretch=False, border=None, icon=None, icon_right=False):
        f = tkfont.Font(font=font)
        self.icon, self.icon_right, self.gap = icon, icon_right, (8 if text and icon else 0)
        iw = icon.width() + self.gap if icon else 0
        ih = icon.height() if icon else 0
        w = f.measure(text) + iw + 2 * padx
        h = max(f.metrics("linespace") if text else 0, ih) + 2 * pady
        super().__init__(parent, width=w, height=h, bg=parent["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.cmd, self.font, self.radius = text, cmd, font, radius
        self.text_w = f.measure(text) if text else 0
        self.bg, self.fg, self.hover, self.border = bg, fg, hover, border
        self.stretch, self.cur, self.enabled = stretch, bg, True
        self.bind("<Enter>", lambda e: self._paint(self.hover if self.enabled else self.bg))
        self.bind("<Leave>", lambda e: self._paint(self.bg))
        self.bind("<Button-1>", lambda e: self.enabled and self.cmd())
        if stretch:
            self.bind("<Configure>", lambda e: self.draw())
        self.draw()

    def _paint(self, color):
        self.cur = color
        self.draw()

    def draw(self):
        self.delete("all")
        w = self.winfo_width() if self.stretch and self.winfo_width() > 1 else int(self["width"])
        h = int(self["height"])
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=self.cur, outline=self.border or self.cur)
        iw = self.icon.width() if self.icon else 0
        total = self.text_w + iw + self.gap
        x = (w - total) / 2
        if self.icon:  # pixel-art icon left or right of the text
            ix = x + self.text_w + self.gap if self.icon_right else x
            self.create_image(int(ix), int(h / 2), image=self.icon, anchor="w")
        if self.text:
            tx = x if self.icon_right else x + iw + self.gap
            self.create_text(tx, h / 2, text=self.text, fill=self.fg if self.enabled else DIM,
                             font=self.font, anchor="w")

    def set_enabled(self, on):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self.draw()


class RoundEntry(tk.Canvas):
    """Input box with rounded corners, placeholder text and a counter on the right."""

    def __init__(self, parent, placeholder, fill=PANEL, height=48, font=FONT, maxlen=None, icon=None):
        super().__init__(parent, height=height, bg=parent["bg"], highlightthickness=0, bd=0)
        self.fill, self.placeholder, self.border, self.counter = fill, placeholder, BORDER, ""
        kw = {}
        if maxlen:
            kw = dict(validate="key", validatecommand=(self.register(lambda p: len(p) <= maxlen), "%P"))
        self.validate_kw = kw
        self.entry = tk.Entry(self, bg=fill, fg=TEXT, insertbackground=ACCENT, font=font, bd=0,
                              relief="flat", **kw)
        self.left = 16
        if icon:
            self.create_image(14, height / 2, image=icon, anchor="w")
            self.left = 14 + icon.width() + 8
        self.win = self.create_window(self.left, height / 2, window=self.entry, anchor="w")
        self.ph_on = False
        self.bind("<Configure>", lambda e: self.draw())
        self.entry.bind("<FocusIn>", lambda e: self._focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._focus(False), add="+")
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self._show_placeholder()

    def draw(self):
        self.delete("deco")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        round_rect(self, 1, 1, w - 1, h - 1, min(14, h // 2), fill=self.fill, outline=self.border, tags="deco")
        self.tag_lower("deco")
        self.create_text(w - 16, h / 2, text=self.counter, fill=DIM, font=FONT_SMALL, anchor="e", tags="deco")
        self.itemconfigure(self.win, width=max(20, w - self.left - 16 - (60 if self.counter else 0)))

    def _focus(self, on):
        self.border = ACCENT if on else BORDER
        if on and self.ph_on:
            self.entry.delete(0, "end")
            self.entry.configure(fg=TEXT, **self.validate_kw)
            self.ph_on = False
        elif not on:
            self._show_placeholder()
        self.draw()

    def _show_placeholder(self):
        if not self.entry.get():
            self.entry.configure(fg=DIM, validate="none")
            self.entry.insert(0, self.placeholder)
            self.ph_on = True

    def get(self):
        return "" if self.ph_on else self.entry.get()

    def clear(self):
        if not self.ph_on:
            self.entry.delete(0, "end")

    def set_counter(self, text):
        if text != self.counter:
            self.counter = text
            self.draw()


class SlimScrollbar(tk.Canvas):
    """Thin, dark scrollbar that only appears when there is something to scroll."""

    def __init__(self, parent, command):
        super().__init__(parent, width=10, bg=parent["bg"], highlightthickness=0, bd=0)
        self.command, self.first, self.last, self.color = command, 0.0, 1.0, "#2f3444"
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._click)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Enter>", lambda e: self._set_color("#454b5e"))
        self.bind("<Leave>", lambda e: self._set_color("#2f3444"))

    def _set_color(self, c):
        self.color = c
        self.draw()

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.draw()

    def draw(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        h = self.winfo_height()
        y1, y2 = self.first * h, max(self.first * h + 30, self.last * h)
        round_rect(self, 2, y1 + 2, 8, y2 - 2, 3, fill=self.color, outline=self.color)

    def _click(self, e):
        h = max(1, self.winfo_height())
        size = self.last - self.first
        if not (self.first * h <= e.y <= self.last * h):  # next to the thumb: jump there
            self.command("moveto", e.y / h - size / 2)
        self._grab, self._start = e.y, self.first if self.first * h <= e.y <= self.last * h else e.y / h - size / 2

    def _drag(self, e):
        self.command("moveto", self._start + (e.y - self._grab) / max(1, self.winfo_height()))


class Bubble(tk.Canvas):
    """A speech bubble with rounded corners."""
    PADX, PADY, RADIUS = 15, 10, 16

    def __init__(self, parent, text, bg, maxw):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0)
        self.fill, self.maxw, self.text = bg, maxw, text
        self.draw()
        self.bind("<Button-3>", self._menu)

    def draw(self):
        self.delete("all")
        t = self.create_text(self.PADX, self.PADY, text=self.text, anchor="nw", fill=TEXT, font=FONT,
                             width=self.maxw - 2 * self.PADX)
        x1, y1, x2, y2 = self.bbox(t)
        w, h = x2 + self.PADX, y2 + self.PADY
        r = round_rect(self, 1, 1, w - 1, h - 1, self.RADIUS, fill=self.fill, outline=self.fill)
        self.tag_lower(r)
        self.configure(width=w, height=h)

    def set_text(self, text):
        self.text = text
        self.draw()

    def set_width(self, maxw):
        if maxw != self.maxw:
            self.maxw = maxw
            self.draw()

    def _menu(self, e):
        m = tk.Menu(self, tearoff=0, bg=PANEL, fg=TEXT, activebackground=SELECTED, bd=0)
        m.add_command(label=T("copy_text"), command=self.copy)
        m.tk_popup(e.x_root, e.y_root)

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.text)


class FileCard(tk.Canvas):
    """Bubble for an uploaded file: a preview of an image, or a card for text."""
    PAD = 8

    def __init__(self, parent, meta):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0)
        self.text = meta.get("name", "file")
        self.img = None
        p = self.PAD
        if meta.get("kind") == "image" and meta.get("thumb"):
            try:
                self.img = tk.PhotoImage(data=meta["thumb"])  # PNG in base64, made by ourselves
            except tk.TclError:
                self.img = None
        if self.img:
            iw, ih = self.img.width(), self.img.height()
            w, h = iw + 2 * p, ih + 2 * p + 24
            round_rect(self, 1, 1, w - 1, h - 1, 14, fill=USER_BG, outline=USER_BG)
            self.create_image(p, p, image=self.img, anchor="nw")
            self.create_image(p + 2, ih + p + 12, image=ico("image", "#c9d3ff", 1), anchor="w")
            self.create_text(p + 20, ih + p + 12, text=self.text, fill=TEXT, font=FONT_SMALL, anchor="w")
        else:
            line2 = meta.get("stats", "")
            f = tkfont.Font(font=FONT_BOLD)
            tw = max(f.measure(self.text), tkfont.Font(font=FONT_SMALL).measure(line2))
            w, h = tw + 80, 62
            round_rect(self, 1, 1, w - 1, h - 1, 14, fill=USER_BG, outline=USER_BG)
            round_rect(self, 12, 12, 50, 50, 8, fill="#2c48b8", outline="#2c48b8")
            self.create_image(31, 31, image=tk_icon("doc", "#e8ecff", "#8ea2f0", scale=2))
            self.create_text(62, 22, text=self.text, fill=TEXT, font=FONT_BOLD, anchor="w")
            self.create_text(62, 42, text=line2, fill="#c9d3ff", font=FONT_SMALL, anchor="w")
        self.configure(width=w, height=h)

    def set_width(self, _):
        pass

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.text)


class ScrollFrame(tk.Frame):
    """A frame with a slim scrollbar."""

    def __init__(self, parent, bg, scrollbar=True):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        if scrollbar:
            sb = SlimScrollbar(self, self.canvas.yview)
            self.canvas.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))

    def wheel(self, e):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def to_bottom(self):
        self.update_idletasks()
        self.canvas.yview_moveto(1.0)


def link(parent, text, cmd, fg=DIM, hover=TEXT, icon=None, scale=1):
    """Small clickable text with a pixel icon (like 'Copy' under a message).
    On hover both the text and the icon get the hover color."""
    img = ico(icon, fg, scale) if icon else ""
    img_hover = ico(icon, hover, scale) if icon else ""
    l = tk.Label(parent, text=(" " + text) if text and icon else text, image=img, compound="left",
                 font=FONT_TINY, bg=parent["bg"], fg=fg, cursor="hand2")
    l.bind("<Button-1>", lambda e: cmd())
    l.bind("<Enter>", lambda e: l.configure(fg=hover, image=img_hover))
    l.bind("<Leave>", lambda e: l.configure(fg=fg, image=img))
    return l


# ----------------------------------------------------------------- app
class LumiApp:
    def __init__(self, root):
        self.root = root
        self.lumi = None
        self.store = Store()
        self.conv = new_conv()
        self.busy = False
        self.q = queue.Queue()
        self.bubbles = []
        self.current = None
        self.regen_lbl = None
        self.settings = load_settings()
        self.conv = new_conv()

        root.title("Lumi")
        geom = self.settings.get("geometry", "")
        root.geometry(geom if isinstance(geom, str) and GEOM_RE.match(geom) else "1080x740")
        if self.settings.get("zoomed") is True:
            root.state("zoomed")
        root.minsize(760, 500)
        root.configure(bg=BG)
        try:
            self.logo_small = make_logo(22)
            self.logo_big = make_logo(96)
            self.logo_avatar = make_logo(28)
            root.iconphoto(True, make_logo(64))
        except Exception:
            self.logo_small = self.logo_big = self.logo_avatar = None
        dark_titlebar(root)
        self._build()
        self._refresh_sidebar()
        self._show_conv()
        self._set_status("loading")
        threading.Thread(target=self._load_model, daemon=True).start()
        root.bind_all("<Control-n>", lambda e: self.new_chat())
        root.bind_all("<Control-f>", lambda e: self.search.entry.focus_set())
        root.bind_all("<Control-r>", lambda e: self.regenerate())
        root.bind_all("<Escape>", lambda e: self.input.entry.focus_set())
        root.bind_all("<MouseWheel>", self._wheel)
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.after(30, self._poll)

    def _close(self):
        zoomed = self.root.state() == "zoomed"
        s = {"zoomed": zoomed}
        if not zoomed:
            s["geometry"] = self.root.geometry()
        else:
            s["geometry"] = self.settings.get("geometry", "")
        save_settings(s)
        self.root.destroy()

    def _wheel(self, e):
        """Scroll the part (chat or sidebar) the mouse is over."""
        w = self.root.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            if w in (self.chat, self.side_list):
                return w.wheel(e)
            w = w.master

    # ---------- layout
    def _build(self):
        # ---- sidebar
        side = tk.Frame(self.root, bg=SIDEBAR, width=260)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        head = tk.Frame(side, bg=SIDEBAR)
        head.pack(fill="x", padx=16, pady=(16, 14))
        tk.Label(head, image=self.logo_small, bg=SIDEBAR).pack(side="left")
        tk.Label(head, text="Lumi", font=FONT_TITLE, bg=SIDEBAR, fg=TEXT).pack(side="left", padx=8)
        RoundButton(side, T("new_chat"), self.new_chat, ACCENT, BG, ACCENT_HI, icon=ico("plus", BG, 1),
                    stretch=True, pady=10).pack(fill="x", padx=14, pady=(0, 10))
        self.search = RoundEntry(side, T("search"), fill=PANEL, height=36, font=FONT_SIDE,
                                 icon=ico("search", MUTED, 1))
        self.search.pack(fill="x", padx=14, pady=(0, 8))
        self.search.entry.bind("<KeyRelease>", lambda e: self._refresh_sidebar())
        self.side_list = ScrollFrame(side, SIDEBAR)
        self.side_list.pack(fill="both", expand=True, padx=(8, 0))

        st = tk.Frame(side, bg=SIDEBAR)
        st.pack(fill="x", side="bottom", padx=16, pady=14)
        tk.Frame(side, bg=BORDER, height=1).pack(fill="x", side="bottom", padx=14)
        self.status_dot = tk.Canvas(st, width=10, height=10, bg=SIDEBAR, highlightthickness=0)
        self.status_dot.pack(side="left", anchor="n", pady=4)
        self.status = tk.Label(st, text="", font=FONT_SMALL, bg=SIDEBAR, fg=MUTED, anchor="w",
                               justify="left", wraplength=190)
        self.status.pack(side="left", padx=8, fill="x")

        # ---- main area
        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self.top = tk.Frame(main, bg=BG)
        self.top.pack(fill="x", padx=24, pady=(14, 0))
        self.title_lbl = tk.Label(self.top, text="", font=FONT_TITLE, bg=BG, fg=TEXT, anchor="w")
        self.title_lbl.pack(side="left")
        self.title_lbl.bind("<Double-Button-1>", lambda e: self._rename_start())
        self.pencil = link(self.top, "", self._rename_start, fg=DIM, hover=ACCENT, icon="pencil", scale=2)
        tk.Label(self.top, text=T("private"), image=ico("lock", DIM, 1), compound="left",
                 font=FONT_SMALL, bg=BG, fg=DIM).pack(side="right")
        self.file_chip = tk.Label(self.top, text="", compound="left", font=FONT_SMALL, bg=PANEL, fg=MUTED,
                                  padx=10, pady=3)
        tk.Frame(main, bg=BORDER, height=1).pack(fill="x", pady=(12, 0))

        bottom = tk.Frame(main, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=24, pady=(6, 14))
        self.chat = ScrollFrame(main, BG)
        self.chat.pack(side="top", fill="both", expand=True)
        self.chat.canvas.bind("<Configure>", self._on_resize, add="+")

        bar = tk.Frame(bottom, bg=BG)
        bar.pack(fill="x")
        self.clip_btn = RoundButton(bar, "", self.attach, PANEL, TEXT, SELECTED, icon=ico("clip", "#c9ced9", 2),
                                    padx=15, pady=10, radius=14, border=BORDER)
        self.clip_btn.pack(side="left", padx=(0, 8))
        self.input = RoundEntry(bar, T("ask"), maxlen=MAX_INPUT)
        self.input.pack(side="left", fill="x", expand=True)
        self.input.entry.bind("<Return>", lambda e: self.send())
        self.input.entry.bind("<KeyRelease>", self._on_type, add="+")
        self.send_btn = RoundButton(bar, T("send"), self.send, ACCENT, BG, ACCENT_HI, padx=20, pady=13, radius=14,
                                    icon=ico("send", BG, 2), icon_right=True)
        self.send_btn.pack(side="left", padx=(10, 0))
        tk.Label(bottom, text=T("hints"),
                 font=FONT_TINY, bg=BG, fg=DIM).pack(pady=(8, 0))
        self.input.entry.focus_set()

    def _on_type(self, _=None):
        n = len(self.input.get())
        self.input.set_counter(f"{n}/{MAX_INPUT}" if n > MAX_INPUT * 0.8 else "")

    def _bubble_width(self):
        return max(260, min(640, int(self.chat.canvas.winfo_width() * 0.66)))

    def _on_resize(self, _):
        w = self._bubble_width()
        for b in self.bubbles:
            b.set_width(w)

    # ---------- messages
    def _add_message(self, text, who, t="", file=None):
        row = tk.Frame(self.chat.inner, bg=BG)
        row.pack(fill="x", padx=(24, 14), pady=(6, 2))
        col = tk.Frame(row, bg=BG)
        user = who == "user"
        if user:
            col.pack(side="right")
        else:
            tk.Label(row, image=self.logo_avatar, bg=BG).pack(side="left", anchor="n", padx=(0, 8), pady=4)
            col.pack(side="left")
        if file:
            b = FileCard(col, file)
        else:
            b = Bubble(col, text, USER_BG if user else BOT_BG, self._bubble_width())
        b.pack(anchor="e" if user else "w")
        meta = tk.Frame(col, bg=BG)
        meta.pack(anchor="e" if user else "w", padx=8, pady=(3, 0))
        tk.Label(meta, text=t, font=FONT_TINY, bg=BG, fg=DIM).pack(side="left")
        if not user:
            def copy(b=b):
                b.copy()
                c.configure(text=" " + T("copied"), fg=GREEN, image=ico("check", GREEN, 1))
                self.root.after(1300, lambda: c.winfo_exists() and c.configure(
                    text=" " + T("copy"), fg=DIM, image=ico("copy", DIM, 1)))
            c = link(meta, T("copy"), copy, icon="copy")
            c.pack(side="left", padx=(8 if t else 0, 0))
        b.row, b.meta = row, meta
        self.bubbles.append(b)
        self.chat.to_bottom()
        return b

    def _update_regen(self):
        """'Retry' button only under the last answer."""
        if self.regen_lbl is not None and self.regen_lbl.winfo_exists():
            self.regen_lbl.destroy()
        self.regen_lbl = None
        msgs = self.conv["messages"]
        if not self.busy and len(msgs) >= 2 and msgs[-1]["role"] == "bot" and self.bubbles:
            self.regen_lbl = link(self.bubbles[-1].meta, T("again"), self.regenerate, icon="refresh")
            self.regen_lbl.pack(side="left", padx=(8, 0))

    def _empty_state(self):
        box = tk.Frame(self.chat.inner, bg=BG)
        box.pack(fill="x", pady=(70, 10))
        tk.Label(box, image=self.logo_big, bg=BG).pack()
        tk.Label(box, text=T("hero"), font=FONT_HERO, bg=BG, fg=TEXT).pack(pady=(10, 4))
        tk.Label(box, text=T("hero_sub"),
                 font=FONT, bg=BG, fg=MUTED).pack()
        chips = tk.Frame(box, bg=BG)
        chips.pack(pady=24)
        for i, s in enumerate(T("suggestions")):
            is_file = s is None
            s = s or T("file_chip")
            cmd = self.attach if is_file else (lambda s=s: self.send(s))
            RoundButton(chips, s, cmd, PANEL, TEXT, SELECTED, font=("Segoe UI", 10),
                        icon=ico("clip", ACCENT, 1) if is_file else None,
                        padx=16, pady=9, radius=12, border=BORDER).grid(row=i // 3, column=i % 3, padx=5, pady=5)

    def _show_conv(self):
        for w in self.chat.inner.winfo_children():
            w.destroy()
        self.bubbles = []
        self.regen_lbl = None
        self._set_title()
        if not self.conv["messages"]:
            self._empty_state()
        for m in self.conv["messages"]:
            self._add_message(m["text"], m["role"], m.get("time", ""), m.get("file"))
        self._update_regen()
        self._sync_lumi()

    def _sync_lumi(self):
        """Sync Lumi's memory (history + file) with the open chat."""
        f = self.conv.get("file")
        if f:
            self.file_chip.configure(text="  " + f.get("name", ""),
                                     image=ico("image" if f.get("kind") == "image" else "doc", MUTED, 1))
            self.file_chip.pack(side="right", padx=(0, 12))
        else:
            self.file_chip.pack_forget()
        if self.lumi:
            self.lumi.history = self.conv["history"]
            self.lumi.file = f
            self.lumi.file_turn = self.conv.get("file_turn", "")
        self.chat.update_idletasks()
        self.chat.canvas.yview_moveto(0 if not self.conv["messages"] else 1)

    def _set_title(self):
        self.title_lbl.configure(text=self.conv["title"])
        if self.conv["messages"]:
            self.pencil.pack(side="left", after=self.title_lbl)
        else:
            self.pencil.pack_forget()

    # ---------- renaming
    def _rename_start(self):
        if not self.conv["messages"] or self.busy:
            return
        ent = tk.Entry(self.top, font=FONT_TITLE, bg=PANEL, fg=TEXT, insertbackground=ACCENT, bd=0,
                       relief="flat", width=32)
        self.title_lbl.pack_forget()
        self.pencil.pack_forget()
        ent.pack(side="left", ipady=2, ipadx=6)
        ent.insert(0, self.conv["title"])
        ent.select_range(0, "end")
        ent.focus_set()
        done = [False]

        def finish(save):
            if done[0]:
                return
            done[0] = True
            if save:
                t = " ".join(ent.get().split())[:60]
                if t:
                    self.conv["title"] = t
                    self.store.save(self.conv)
                    self._refresh_sidebar()
            ent.destroy()
            self.title_lbl.pack(side="left")
            self._set_title()
            self.input.entry.focus_set()

        ent.bind("<Return>", lambda e: finish(True))
        ent.bind("<Escape>", lambda e: (finish(False), "break")[1])
        ent.bind("<FocusOut>", lambda e: finish(True))

    # ---------- sidebar
    def _refresh_sidebar(self):
        for w in self.side_list.inner.winfo_children():
            w.destroy()
        q = self.search.get().strip().lower()
        convs = self.store.list()
        if q:
            convs = [c for c in convs if q in c["title"].lower()
                     or any(q in m.get("text", "").lower() for m in c["messages"])]
        if not convs:
            tk.Label(self.side_list.inner, text=T("no_results") if q else T("no_chats"),
                     font=FONT_SMALL, bg=SIDEBAR, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=6)
        group = None
        for c in convs:
            g = day_group(c["updated"])
            if g != group:
                group = g
                tk.Label(self.side_list.inner, text=g.upper(), font=("Segoe UI Semibold", 8), bg=SIDEBAR,
                         fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(10, 3))
            self._side_row(c)

    def _side_row(self, c):
        selected = c["id"] == self.conv["id"]
        base = SELECTED if selected else SIDEBAR
        row = tk.Frame(self.side_list.inner, bg=base, cursor="hand2")
        row.pack(fill="x", pady=1, padx=(0, 6))
        if selected:
            tk.Frame(row, bg=ACCENT, width=3).pack(side="left", fill="y")
        t = c["title"] if len(c["title"]) <= 24 else c["title"][:23].rstrip() + "…"
        title = tk.Label(row, text=t, font=FONT_SIDE, bg=base, fg=TEXT if selected else "#c4c7d2",
                         anchor="w")
        title.pack(side="left", fill="x", expand=True, padx=(10, 4), pady=8)
        meta = tk.Label(row, text=short_time(c["updated"]), font=FONT_SMALL, bg=base, fg=DIM)
        meta.pack(side="right", padx=(0, 10))
        x = tk.Label(row, image=ico("x", MUTED, 1), bg=base, cursor="hand2")
        parts = (row, title, meta, x)

        def enter(_):
            if not selected:
                for w in parts:
                    w.configure(bg=HOVER)
            meta.pack_forget()
            x.pack(side="right", padx=(0, 10))

        def leave(e):
            if row.winfo_containing(e.x_root, e.y_root) in parts:
                return
            for w in parts:
                w.configure(bg=base)
            x.pack_forget()
            meta.pack(side="right", padx=(0, 10))

        for w in (row, title, meta):
            w.bind("<Button-1>", lambda e, cid=c["id"]: self.open_chat(cid))
        for w in parts:
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
        x.bind("<Button-1>", lambda e, c=c: self.delete_chat(c))
        x.bind("<Enter>", lambda e: x.configure(image=ico("x", RED, 1)), add="+")
        x.bind("<Leave>", lambda e: x.configure(image=ico("x", MUTED, 1)), add="+")

    def open_chat(self, cid):
        if self.busy:
            return
        try:
            self.conv = self.store.load(cid)
        except (OSError, ValueError):
            return
        self._refresh_sidebar()
        self._show_conv()
        self.input.entry.focus_set()

    def new_chat(self):
        if self.busy:
            return
        self.conv = new_conv()
        self._refresh_sidebar()
        self._show_conv()
        self.input.entry.focus_set()

    def delete_chat(self, c):
        if self.busy:
            return
        if messagebox.askyesno(T("delete_title"), T("delete_q").format(t=c["title"]), icon="warning"):
            self.store.delete(c["id"])
            if c["id"] == self.conv["id"]:
                self.conv = new_conv()
                self._show_conv()
            self._refresh_sidebar()

    # ---------- model
    def _load_model(self):
        try:
            from chat import Lumi
            self.q.put(("loaded", Lumi(os.path.join(HERE, "lumi.pt"))))
        except Exception as e:  # ModelError or something unexpected
            self.q.put(("load_error", str(e)))

    def _set_status(self, state, text=""):
        color = {"loading": ACCENT, "ok": GREEN, "error": RED}[state]
        self.status_dot.delete("all")
        self.status_dot.create_oval(1, 1, 9, 9, fill=color, outline="")
        self.status.configure(text=text or T("loading"))

    def send(self, text=None):
        if text is None:
            text = self.input.get().strip()
        if not text or self.busy or not self.lumi:
            return
        self.input.clear()
        self._on_type()
        if not self.conv["messages"]:
            for w in self.chat.inner.winfo_children():
                w.destroy()
        t = now_hm()
        self._add_message(text, "user", t)
        self.conv["messages"].append({"role": "user", "text": text, "time": t})
        self.conv["prev_history"] = self.conv["history"]  # for 'retry'
        if self.conv["title"] == T("new_chat"):
            self.conv["title"] = text[:30] + ("..." if len(text) > 30 else "")
            self._set_title()
        self._start_reply(text)

    def attach(self):
        """Paperclip: pick a file, let files.py examine it and give the result to Lumi."""
        if self.busy or not self.lumi:
            return
        path = filedialog.askopenfilename(title=T("pick_file"), filetypes=filetypes())
        if not path:
            return
        try:
            info = files.analyse(path)
        except files.FileError as e:
            messagebox.showwarning("Lumi", str(e))
            return
        except Exception:
            messagebox.showwarning("Lumi", T("read_fail"))
            return
        self.send_file(info)

    def send_file(self, info):
        if self.busy or not self.lumi:
            return
        if not self.conv["messages"]:
            for w in self.chat.inner.winfo_children():
                w.destroy()
        card = {"name": info["name"], "kind": info["kind"]}
        if info["kind"] == "image":
            card["thumb"] = info["thumb"]
        else:
            card["stats"] = T("stats").format(w=info["words"], r=info["lines"])
        t = now_hm()
        self._add_message(info["name"], "user", t, card)
        self.conv["messages"].append({"role": "user", "text": info["name"], "time": t, "file": card})
        self.conv["prev_history"] = self.conv["history"]
        self.conv["file"] = {k: v for k, v in info.items() if k != "thumb"}  # no copy of the file
        if self.conv["title"] == T("new_chat"):
            self.conv["title"] = info["name"]
            self._set_title()
        self._sync_lumi()
        self._start_reply(None, upload=self.conv["file"])

    def regenerate(self):
        """Let Lumi rewrite the last answer (answers vary because of sampling)."""
        msgs = self.conv["messages"]
        if self.busy or not self.lumi or len(msgs) < 2 or msgs[-1]["role"] != "bot":
            return
        msgs.pop()
        self.bubbles.pop().row.destroy()
        self.lumi.history = self.conv.get("prev_history", "")
        if msgs[-1].get("file") and self.conv.get("file"):
            self._start_reply(None, upload=self.conv["file"])
        else:
            self._start_reply(msgs[-1]["text"])

    def _start_reply(self, text, upload=None):
        self.busy = True
        self.send_btn.set_enabled(False)
        self.clip_btn.set_enabled(False)
        self._update_regen()
        self.current = self._add_message("●", "bot", now_hm())
        self.current_text = ""
        self._typing(1)
        threading.Thread(target=self._generate, args=(text, upload), daemon=True).start()

    def _typing(self, n):
        """Animation of three dots until the first character arrives."""
        if self.current_text or not self.busy:
            return
        self.current.set_text(" ".join(["●"] * n))
        self.root.after(280, self._typing, n % 3 + 1)

    def _generate(self, text, upload=None):
        try:
            parts = self.lumi.upload(upload) if upload else self.lumi.stream_reply(text)
            for part in parts:
                self.q.put(("token", part))
        except Exception:
            self.q.put(("token", T("oops")))
        self.q.put(("done", None))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "loaded":
                    self.lumi = val
                    self._sync_lumi()
                    where = "GPU" if val.device == "cuda" else "CPU"
                    self._set_status("ok", T("ready").format(w=where, p=val.n_params / 1e6))
                elif kind == "load_error":
                    self._set_status("error", T("load_fail"))
                    messagebox.showerror("Lumi", val)
                elif kind == "token":
                    self.current_text += val
                    self.current.set_text(self.current_text)
                    self.chat.to_bottom()
                elif kind == "done":
                    answer = self.current_text.strip() or "..."
                    self.current.set_text(answer)
                    self.conv["messages"].append({"role": "bot", "text": answer, "time": now_hm()})
                    self.conv["history"] = self.lumi.history
                    self.conv["file_turn"] = self.lumi.file_turn
                    self.store.save(self.conv)
                    self.busy = False
                    self.send_btn.set_enabled(True)
                    self.clip_btn.set_enabled(True)
                    self._refresh_sidebar()
                    self._set_title()
                    self._update_regen()
                    self.chat.to_bottom()
        except queue.Empty:
            pass
        self.root.after(30, self._poll)


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-DPI screens
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lumi.MiniAI")  # own taskbar icon
        except Exception:
            pass
    root = tk.Tk()
    LumiApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
