"""Rounded, gradient Tk widgets — the "modern soft" dark look.

Tk draws no rounded corners, gradients or shadows, and ttk on Windows ignores
most colour options on buttons and comboboxes. So every control here is painted
on a Canvas: a horizontal gradient is a column of 1-px lines, and the corners
are carved by over-painting wedges in the colour of the page behind the widget.
That is why each widget must be told its `page` colour.

Palette lifted from the user's recap_depenses.html stylesheet.
"""
from __future__ import annotations

import math
import os
import random
import time
import tkinter as tk
from tkinter import font as tkfont

# ----------------------------------------------------------------- palette

PAGE = "#050507"
INK = "#0d0d12"      # card surface
INK2 = "#15151c"     # inset surface
INK3 = "#1f1f29"     # control surface
HAIR = "#1d1d26"     # 1-px border on a card
PAPER = "#f3efe8"    # warm off-white body text
PAPER2 = "#d9d4ca"
SOFT = "#9a98a3"     # secondary text
FAINT = "#6a6874"
# The accent follows the copy, like the executable's name does: red for the
# stable one, blue for the research one, so a glance at any window says which
# is running. Muted on purpose -- the previous orange-to-pink gradient was
# fully saturated and read as a warning, not as a button.
_IS_BETA = "beta" in os.path.basename(
    os.path.dirname(os.path.abspath(__file__))
).lower()

if _IS_BETA:
    ACCENT = "#5386cf"       # soft blue
    ACC1, ACC2 = "#5f90d6", "#436fb8"
    COMP = "#d6a65f"         # its complement, for secondary emphasis
else:
    ACCENT = "#cf5a53"       # soft red
    ACC1, ACC2 = "#d6665f", "#b8443e"
    COMP = "#53a8a0"         # its complement

ACC3 = COMP
POS = "#5fbf86"
NEG = "#d6665f"
WARN = "#d6b05f"

GRAD = (ACC1, ACC2)
GRAD_STOP = ("#c25a63", "#a8454e")   # the stop button: red, but not alarm red


def ui_font(size: int, weight: str = "normal") -> tuple:
    return ("Segoe UI", size, weight) if weight != "normal" else ("Segoe UI", size)


# ------------------------------------------------------------------ colour


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def mix(a: str, b: str, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def shade(color: str, amount: float) -> str:
    """Positive lightens toward white, negative darkens toward black."""
    return mix(color, "#ffffff" if amount >= 0 else "#000000", abs(amount))


# ------------------------------------------------------------------ shapes


_ROUND_CACHE: dict = {}
_MASKS: dict = {}
_FILLS: dict = {}
_SS = 4  # supersampling factor for the shape's edge


def _pil():
    """(Image, ImageDraw, ImageTk), or None when Pillow is missing."""
    try:
        from PIL import Image, ImageDraw, ImageTk
    except Exception:
        return None
    return Image, ImageDraw, ImageTk


_CACHE_ROOT: list = [None]


def _same_tk() -> None:
    """Forget cached Tk images when the Tk root has changed.

    A PhotoImage belongs to the interpreter that made it. Once that window is
    destroyed and another one built in the same process -- which the tests
    do -- the cache would hand out images the new interpreter has never
    heard of, and the first button fails with `image "pyimage2" doesn't exist`.
    """
    root = getattr(tk, "_default_root", None)
    if root is not _CACHE_ROOT[0]:
        _ROUND_CACHE.clear()
        _ICON_PHOTOS.clear()
        _CACHE_ROOT[0] = root


def _bounded(cache: dict, limit: int) -> None:
    # A speed aid, not a store: dropping it wholesale is the cheap bound.
    if len(cache) > limit:
        cache.clear()


def _mask(width: int, height: int, radius: int, inset: int = 0):
    """Coverage of a rounded rectangle, antialiased.

    Drawn at four times the size and reduced with a BOX filter, which is an
    exact area average: each pixel gets the fraction of it the shape covers.
    The previous Lanczos reduction overshoots at a hard edge, and on the
    colour image that overshoot was a bright rim around every button -- the
    "rupture" in the red.
    """
    key = (width, height, radius, inset)
    hit = _MASKS.get(key)
    if hit is not None:
        return hit
    Image, ImageDraw, _ = _pil()
    ss = _SS
    big = Image.new("L", (width * ss, height * ss), 0)
    o = inset * ss
    ImageDraw.Draw(big).rounded_rectangle(
        [o, o, width * ss - 1 - o, height * ss - 1 - o],
        radius=max(0, radius - inset) * ss, fill=255,
    )
    mask = big.resize((width, height), Image.BOX)
    _bounded(_MASKS, 400)
    _MASKS[key] = mask
    return mask


def _fill(width: int, height: int, colors: tuple[str, str]):
    """The left-to-right gradient, at its final size: nothing to resample."""
    key = (width, height, colors)
    hit = _FILLS.get(key)
    if hit is not None:
        return hit
    Image, _, _ = _pil()
    c0, c1 = colors
    if c0 == c1:
        img = Image.new("RGB", (width, height), c0)
    else:
        ramp = Image.new("RGB", (width, 1))
        ramp.putdata([_rgb(mix(c0, c1, x / max(1, width - 1))) for x in range(width)])
        img = ramp.resize((width, height), Image.NEAREST)
    _bounded(_FILLS, 400)
    _FILLS[key] = img
    return img


def compose_round(width: int, height: int, radius: int, colors: tuple[str, str],
                  under, border: str | None = None):
    """A rounded shape laid over `under` -- a colour, or an image of what is
    really behind the widget. Returns a PIL image."""
    Image, _, _ = _pil()
    if isinstance(under, str):
        base = Image.new("RGB", (width, height), under)
    else:
        base = under
    if border:
        ring = Image.new("RGB", (width, height), border)
        base = Image.composite(ring, base, _mask(width, height, radius))
        return Image.composite(_fill(width, height, colors), base,
                               _mask(width, height, radius, inset=1))
    return Image.composite(_fill(width, height, colors), base,
                           _mask(width, height, radius))


def rounded_photo(width: int, height: int, radius: int,
                  colors: tuple[str, str], page: str,
                  border: str | None = None):
    """A rounded rectangle on a flat `page`, as a Tk image, cached by its look.

    Tk's canvas has no antialiasing, so the old approach -- paint the corners
    out with page-coloured polygons -- produced visibly stepped edges.

    Returns None when Pillow is unavailable, so callers keep their old path.
    """
    if _pil() is None or width < 1 or height < 1:
        return None
    _same_tk()
    key = (width, height, radius, colors, page, border)
    hit = _ROUND_CACHE.get(key)
    if hit is not None:
        return hit
    _, _, ImageTk = _pil()
    photo = ImageTk.PhotoImage(compose_round(width, height, radius, colors, page, border))
    _bounded(_ROUND_CACHE, 1500)
    _ROUND_CACHE[key] = photo
    return photo


def backdrop_under(widget, width: int, height: int):
    """What the window's backdrop shows behind `widget`, or None.

    A widget is an opaque rectangle: Tk cannot see through it. On a flat page
    that is invisible, but on the grid -- and above all under the halo that
    trails the pointer -- each button punched a dark rectangle out of the
    backdrop, worst exactly when hovering it. So a widget sitting directly on
    the backdrop asks it for a picture of the spot it covers, and lays its
    rounded shape over that picture instead of over a flat colour.
    """
    host = getattr(widget, "master", None)
    patch = getattr(host, "patch", None)
    if patch is None or _pil() is None:
        return None
    try:
        if not widget.winfo_ismapped():
            return None
        return patch(widget.winfo_x(), widget.winfo_y(), width, height)
    except tk.TclError:
        return None


def surface_photo(widget, width: int, height: int, radius: int,
                  colors: tuple[str, str], page: str, border: str | None = None):
    """`rounded_photo`, but laid over the real backdrop when there is one."""
    if width < 1 or height < 1:
        return None
    under = backdrop_under(widget, width, height)
    if under is None:
        return rounded_photo(width, height, radius, colors, page, border)
    _, _, ImageTk = _pil()
    return ImageTk.PhotoImage(compose_round(width, height, radius, colors, under, border))


def disc_photo(widget, width: int, height: int, cx: float, cy: float,
               discs: list, page: str):
    """Antialiased circles over the backdrop: each disc is (radius, colour,
    stroke), stroke 0 for a filled disc, else the ring's width in pixels.
    Tk's own ovals are aliased, which made every knob and dot look stepped."""
    pil = _pil()
    if pil is None or width < 1 or height < 1:
        return None
    Image, ImageDraw, ImageTk = pil
    base = backdrop_under(widget, width, height)
    if base is None:
        base = Image.new("RGB", (width, height), page)
    ss = _SS
    for radius, color, stroke in discs:
        big = Image.new("L", (width * ss, height * ss), 0)
        R = radius * ss
        box = [cx * ss - R, cy * ss - R, cx * ss + R, cy * ss + R]
        if stroke:
            ImageDraw.Draw(big).ellipse(box, outline=255, width=int(stroke * ss))
        else:
            ImageDraw.Draw(big).ellipse(box, fill=255)
        base = Image.composite(Image.new("RGB", (width, height), color), base,
                               big.resize((width, height), Image.BOX))
    return ImageTk.PhotoImage(base)


_ICON_PHOTOS: dict = {}


def icon_photo(name: str, size: int, color: str):
    """An SVG icon from assets/icons as a Tk image, or None."""
    _same_tk()
    key = (name, size, color)
    hit = _ICON_PHOTOS.get(key)
    if hit is not None:
        return hit
    pil = _pil()
    if pil is None:
        return None
    import icons
    img = icons.image(name, size, color)
    if img is None:
        return None
    photo = pil[2].PhotoImage(img)
    _bounded(_ICON_PHOTOS, 300)
    _ICON_PHOTOS[key] = photo
    return photo


def carve_corners(cv: tk.Canvas, w: int, h: int, r: int, page: str) -> None:
    """Round a filled rectangle by painting its corners out in the page colour.

    Cheaper and crisper than compositing, and it is the only way to round a
    gradient that was drawn as plain lines.
    """
    r = max(0, min(r, w // 2, h // 2))
    if r == 0:
        return
    steps = 14
    corners = (
        ((0, 0), (r, r), 180),
        ((w, 0), (w - r, r), 270),
        ((w, h), (w - r, h - r), 0),
        ((0, h), (r, h - r), 90),
    )
    for corner, (cx, cy), a0 in corners:
        pts = [corner]
        for i in range(steps + 1):
            a = math.radians(a0 + 90 * i / steps)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        cv.create_polygon(
            [c for p in pts for c in p], fill=page, outline=page, width=1
        )


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def apply_icon(win) -> None:
    """Dress a window in the app's icon.

    Tk's `iconbitmap(default=...)` does not reach a Toplevel on Windows --
    asked with WM_GETICON, a child window answered 0 even with the default
    registered -- so any window with a title bar has to be named explicitly.
    """
    ico = os.path.join(ASSETS, "logo.ico")
    try:
        if os.path.exists(ico):
            win.iconbitmap(ico)
    except Exception:
        pass


def dress_titlebar(win, page: str = None) -> None:
    """Paint Windows' own title bar in the app's colour.

    The white caption was the loudest thing on screen. The alternative --
    `overrideredirect` plus hand-drawn buttons -- costs snapping, resizing,
    and the taskbar preview; DWM lets the real caption be recoloured, which
    gives the integrated look while Windows keeps doing its job.

    DWMWA_CAPTION_COLOR needs Windows 11 (build 22000+); on anything older
    only the dark-mode flag applies, which is still better than white.
    """
    import ctypes

    page = page or PAGE
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        r, g, b = _rgb(page)
        colorref = ctypes.c_int(b << 16 | g << 8 | r)  # DWM wants 0x00BBGGRR
        for attr, value in (
            (20, ctypes.c_int(1)),                 # immersive dark mode
            (35, colorref),                        # caption colour
            (34, colorref),                        # border colour
            (36, ctypes.c_int(0x00EFEFEF)),        # caption text
        ):
            dwm(ctypes.c_void_p(hwnd), ctypes.c_int(attr),
                ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass  # not Windows, or an older build: leave the caption alone


def round_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    """Point list for a smooth=True polygon shaped like a rounded rectangle."""
    return [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]


def paint_gradient(cv: tk.Canvas, w: int, h: int, colors: tuple[str, str]) -> None:
    c0, c1 = colors
    if c0 == c1:
        cv.create_rectangle(0, 0, w, h, fill=c0, outline=c0)
        return
    span = max(1, w - 1)
    for x in range(w):
        cv.create_line(x, 0, x, h, fill=mix(c0, c1, x / span))


# ------------------------------------------------------------------ panel


class Panel(tk.Canvas):
    """A rounded card that hosts ordinary widgets inside `self.inner`."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        page: str = PAGE,
        fill: str = INK,
        border: str | None = HAIR,
        radius: int = 18,
        pad: int = 0,
    ) -> None:
        super().__init__(parent, bg=page, highlightthickness=0, bd=0)
        self.page, self.fill, self.border, self.radius = page, fill, border, radius
        self._pad = pad if pad else int(radius * 0.5)
        self.inner = tk.Frame(self, bg=fill)
        self._win = self.create_window(0, 0, anchor="nw", window=self.inner)
        self.bind("<Configure>", self._redraw)

    def on_backdrop(self) -> None:
        self._redraw()

    def _redraw(self, ev: tk.Event | None = None) -> None:
        w = ev.width if ev is not None else self.winfo_width()
        h = ev.height if ev is not None else self.winfo_height()
        if w < 2 or h < 2:
            return
        self.delete("shape")
        self._img = surface_photo(self, w, h, self.radius, (self.fill, self.fill),
                                  self.page, border=self.border)
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw", tags="shape")
        else:
            self.create_polygon(
                round_points(1, 1, w - 1, h - 1, self.radius),
                fill=self.fill,
                outline=self.border or self.fill,
                smooth=True,
                splinesteps=16,
                tags="shape",
            )
        self.tag_lower("shape")
        p = self._pad
        self.coords(self._win, p, p)
        self.itemconfigure(self._win, width=max(1, w - 2 * p), height=max(1, h - 2 * p))


# ------------------------------------------------------------------- pill


class Pill(tk.Canvas):
    """Flat rounded button, optionally gradient-filled, with a hover state."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str = "",
        command=None,
        *,
        page: str = PAGE,
        fill: str = INK3,
        grad: tuple[str, str] | None = None,
        fg: str = PAPER,
        font: tuple = ("Segoe UI", 10, "bold"),
        height: int = 34,
        width: int | None = None,
        pad: int = 18,
        radius: int | None = None,
        align: str = "center",
        suffix: str = "",
        icon: str | None = None,
        suffix_icon: str | None = None,
    ) -> None:
        super().__init__(parent, bg=page, highlightthickness=0, bd=0, takefocus=0)
        self.page, self._fill, self._grad, self._fg = page, fill, grad, fg
        self.command = command
        self._font = tkfont.Font(font=font)
        self._text = text
        self._suffix = suffix
        # An SVG from assets/icons, drawn before the text (see icons.py).
        self._icon = icon
        self._suffix_icon = suffix_icon
        self._isz = max(12, min(18, height - 18))
        self._pad = pad
        self._align = align
        self._ph = height
        self._radius = radius if radius is not None else height // 2
        self._fixed_w = width
        self._hover = False
        self._down = False
        self._enabled = True
        self._apply_size()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self._draw())

    # -- geometry

    def _apply_size(self) -> None:
        w = self._fixed_w
        if w is None:
            extra = self._font.measure(self._suffix) + 8 if self._suffix else 0
            if self._suffix_icon:
                extra = self._isz + 8
            w = self._font.measure(self._text) + 2 * self._pad + extra
            if self._icon:
                w += self._isz + (self.GAP if self._text else 0)
        self._pw = max(24, int(w))
        self.configure(width=self._pw, height=self._ph, cursor="hand2" if self._enabled else "arrow")
        self._draw()

    # -- painting

    def _colors(self) -> tuple[str, str]:
        grad = self._grad or (self._fill, self._fill)
        if not self._enabled:
            return tuple(mix(c, INK2, 0.62) for c in grad)  # type: ignore[return-value]
        # Gentle: +13 % on a fully saturated gradient flashed. These values
        # were chosen by looking at them, on the muted palette above.
        if self._down:
            return tuple(shade(c, -0.07) for c in grad)  # type: ignore[return-value]
        if self._hover:
            return tuple(shade(c, 0.07) for c in grad)  # type: ignore[return-value]
        return grad  # type: ignore[return-value]

    def _draw(self) -> None:
        self.delete("all")
        w, h = self._pw, self._ph
        self._img = surface_photo(self, w, h, self._radius, self._colors(), self.page)
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw")
        else:  # no Pillow: the old, stepped path still works
            paint_gradient(self, w, h, self._colors())
            carve_corners(self, w, h, self._radius, self.page)
        fg = self._fg if self._enabled else FAINT
        isz = self._isz
        if self._align == "left":
            x = self._pad
            if self._icon:
                self._glyph(self._icon, x, (h - isz) // 2, fg)
                x += isz + self.GAP
            self.create_text(x, h // 2, text=self._text, fill=fg, font=self._font, anchor="w")
            if self._suffix_icon:
                self._glyph(self._suffix_icon, w - 10 - isz, (h - isz) // 2, fg, tag="sfx")
            elif self._suffix:
                self.create_text(
                    w - 12, h // 2, text=self._suffix, fill=fg, font=self._font, anchor="e"
                )
        else:
            label = f"{self._text} {self._suffix}".strip() if self._suffix else self._text
            if not self._icon:
                self.create_text(w // 2, h // 2, text=label, fill=fg, font=self._font)
                return
            tw = self._font.measure(label) if label else 0
            group = isz + (self.GAP + tw if label else 0)
            x = (w - group) // 2
            self._glyph(self._icon, x, (h - isz) // 2, fg)
            if label:
                self.create_text(x + isz + self.GAP, h // 2, text=label, fill=fg,
                                 font=self._font, anchor="w")

    GAP = 8

    def _glyph(self, name: str, x: int, y: int, color: str, tag: str = "icon") -> None:
        """Lay an SVG icon on the button. RGBA, so Tk blends its edge over
        the button's own image underneath."""
        img = icon_photo(name, self._isz, color)
        if img is None:
            return
        if not hasattr(self, "_glyphs"):
            self._glyphs = {}
        self._glyphs[tag] = img
        self.create_image(x, y, image=img, anchor="nw")

    def on_backdrop(self) -> None:
        self._draw()

    # -- events

    def _on_enter(self, _ev=None) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _ev=None) -> None:
        self._hover = self._down = False
        self._draw()

    def _on_press(self, _ev=None) -> None:
        if self._enabled:
            self._down = True
            self._draw()

    def _on_release(self, ev=None) -> None:
        was = self._down
        self._down = False
        self._draw()
        if was and self._enabled and self.command is not None:
            if ev is None or (0 <= ev.x <= self._pw and 0 <= ev.y <= self._ph):
                self.command()

    # -- api

    def set_text(self, text: str) -> None:
        self._text = text
        self._apply_size()

    def set_icon(self, name: str | None) -> None:
        self._icon = name
        self._apply_size()

    def set_style(self, *, fill: str | None = None, grad: tuple[str, str] | None = ...,
                  fg: str | None = None) -> None:
        if fill is not None:
            self._fill = fill
        if grad is not ...:
            self._grad = grad
        if fg is not None:
            self._fg = fg
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()


# ----------------------------------------------------------------- select


class Select(Pill):
    """Pill dropdown backed by a popup menu.

    Keeps ttk.Combobox's small API (`["values"]`, `current()`, `get()`,
    `configure(state=…)`) so the app code does not care which one it holds.
    """

    def __init__(
        self,
        parent: tk.Misc,
        *,
        page: str = PAGE,
        width: int = 200,
        values: list[str] | None = None,
        on_change=None,
        height: int = 34,
    ) -> None:
        self._values: list[str] = list(values or [])
        self._index = 0 if self._values else -1
        self.on_change = on_change
        super().__init__(
            parent,
            text="",
            command=self._open,
            page=page,
            fill=INK2,
            fg=PAPER2,
            font=("Segoe UI", 10),
            height=height,
            width=width,
            pad=14,
            radius=14,
            align="left",
            suffix_icon="chevron",
        )
        self._sync()

    # -- display

    def _ellipsize(self, text: str) -> str:
        budget = self._pw - 2 * self._pad - (self._isz + 12)
        if self._font.measure(text) <= budget:
            return text
        while text and self._font.measure(text + "…") > budget:
            text = text[:-1]
        return text + "…"

    def _sync(self) -> None:
        label = self._values[self._index] if 0 <= self._index < len(self._values) else "—"
        self._text = self._ellipsize(label)
        self._draw()

    # -- menu

    def _open(self) -> None:
        if not self._values:
            return
        # A click on the box while its list is open first takes the focus
        # away from the list, which closes it; without this guard the same
        # click would then open it again at once.
        if time.monotonic() - getattr(self, "_shut_at", 0.0) < 0.25:
            return
        items = [(v, (lambda i=i: self._pick(i))) for i, v in enumerate(self._values)]
        menu = PopupMenu(self, items, checked=self._index, width=self._pw,
                         page=self.page, on_close=self._menu_closed)
        menu.place_under(self)

    def _menu_closed(self) -> None:
        self._shut_at = time.monotonic()

    def _pick(self, index: int) -> None:
        self._index = index
        self._sync()
        if self.on_change is not None:
            self.on_change(index)

    # -- combobox-ish api

    def __setitem__(self, key: str, value) -> None:
        if key == "values":
            self._values = list(value)
            if self._index >= len(self._values):
                self._index = len(self._values) - 1
            self._sync()
        else:
            super().configure(**{key: value})

    def __getitem__(self, key: str):
        if key == "values":
            return list(self._values)
        return super().__getitem__(key)

    def current(self, index: int | None = None):
        if index is None:
            return self._index
        self._index = max(-1, min(int(index), len(self._values) - 1))
        self._sync()
        return None

    def get(self) -> str:
        return self._values[self._index] if 0 <= self._index < len(self._values) else ""

    def configure(self, **kw):  # type: ignore[override]
        state = kw.pop("state", None)
        if state is not None:
            self.set_enabled(state not in ("disabled", tk.DISABLED))
        if kw:
            return super().configure(**kw)
        return None

    config = configure


# ----------------------------------------------------------------- toggle


class Toggle(Pill):
    """Chip that reads as on/off: gradient when on, inset grey when off."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        variable: tk.BooleanVar,
        *,
        page: str = PAGE,
        command=None,
        height: int = 32,
    ) -> None:
        self.var = variable
        self._cmd = command
        super().__init__(
            parent,
            text=text,
            command=self._flip,
            page=page,
            fill=INK2,
            fg=SOFT,
            font=("Segoe UI", 9, "bold"),
            height=height,
            pad=15,
        )
        self._restyle()

    def _restyle(self) -> None:
        if self.var.get():
            self._grad, self._fg = GRAD, "#ffffff"
        else:
            self._grad, self._fg = None, SOFT
        self._draw()

    def _flip(self) -> None:
        self.var.set(not self.var.get())
        self._restyle()
        if self._cmd is not None:
            self._cmd()

    def refresh(self) -> None:
        self._restyle()


# ------------------------------------------------------------- segmented


class Segmented(tk.Frame):
    """Row of pills where exactly one is active — a radio group that reads as
    a modern segmented control rather than three Tk radio dots."""

    def __init__(
        self,
        parent: tk.Misc,
        options: list[tuple[str, str]],
        value: str,
        *,
        page: str = PAGE,
        command=None,
        height: int = 30,
    ) -> None:
        super().__init__(parent, bg=page)
        self.page = page
        self.command = command
        self._value = value
        self._pills: dict[str, Pill] = {}
        for i, (label, val) in enumerate(options):
            pill = Pill(
                self,
                label,
                lambda v=val: self.set(v, notify=True),
                page=page,
                fill=INK2,
                fg=SOFT,
                font=("Segoe UI", 9, "bold"),
                height=height,
                pad=14,
            )
            pill.pack(side="left", padx=(0 if i == 0 else 5, 0))
            self._pills[val] = pill
        self._restyle()

    def _restyle(self) -> None:
        for val, pill in self._pills.items():
            if val == self._value:
                pill.set_style(grad=GRAD, fg="#ffffff")
            else:
                pill.set_style(grad=None, fill=INK2, fg=SOFT)

    def get(self) -> str:
        return self._value

    def set(self, value: str, notify: bool = False) -> None:
        if value not in self._pills:
            return
        self._value = value
        self._restyle()
        if notify and self.command is not None:
            self.command(value)

    def set_enabled(self, enabled: bool) -> None:
        for pill in self._pills.values():
            pill.set_enabled(enabled)
        if enabled:
            self._restyle()


class Slider(tk.Canvas):
    """Integer slider drawn by hand.

    tk.Scale colours its handle with the widget background, so on a dark panel
    the handle vanishes into it; ttk.Scale ignores colours on Windows entirely.
    """

    KNOB = 8
    VALUE_W = 46

    def __init__(
        self,
        parent: tk.Misc,
        *,
        page: str = PAGE,
        from_: int,
        to: int,
        value: int,
        command=None,
        width: int = 230,
        height: int = 26,
        suffix: str = "",
    ) -> None:
        super().__init__(
            parent, bg=page, highlightthickness=0, bd=0, width=width, height=height
        )
        self.page, self.lo, self.hi = page, int(from_), int(to)
        self.command, self.suffix = command, suffix
        self._value = int(value)
        self._sw, self._sh = width, height
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._on_drag)
        self.bind("<B1-Motion>", self._on_drag)
        self._draw()

    def _span(self) -> tuple[int, int]:
        pad = self.KNOB + 2
        return pad, self._sw - self.VALUE_W - pad

    def _draw(self) -> None:
        self.delete("all")
        x0, x1 = self._span()
        cy = self._sh // 2
        t = (self._value - self.lo) / max(1, self.hi - self.lo)
        kx = x0 + (x1 - x0) * t
        img = self._photo(x0, x1, cy, kx, mix(ACC1, ACC2, t))
        if img is not None:
            self._img = img
            self.create_image(0, 0, image=img, anchor="nw")
            self.create_text(
                self._sw - 2, cy, anchor="e", fill=SOFT, font=("Consolas", 9),
                text=f"{self._value}{self.suffix}",
            )
            return
        self.create_polygon(
            round_points(x0 - 4, cy - 3, x1 + 4, cy + 3, 3),
            fill=INK3, outline=INK3, smooth=True,
        )
        if kx > x0:
            col = mix(ACC1, ACC2, t)
            self.create_polygon(
                round_points(x0 - 4, cy - 3, kx, cy + 3, 3),
                fill=col, outline=col, smooth=True,
            )
        self.create_oval(
            kx - self.KNOB, cy - self.KNOB, kx + self.KNOB, cy + self.KNOB,
            fill=PAPER, outline=mix(ACC1, ACC2, t), width=2,
        )
        self.create_text(
            self._sw - 2, cy, anchor="e", fill=SOFT, font=("Consolas", 9),
            text=f"{self._value}{self.suffix}",
        )

    def _photo(self, x0: float, x1: float, cy: int, kx: float, col: str):
        """Track, fill and knob in one antialiased image (Tk's are aliased)."""
        pil = _pil()
        if pil is None:
            return None
        Image, ImageDraw, ImageTk = pil
        w, h, ss = self._sw, self._sh, _SS
        img = Image.new("RGB", (w, h), self.page)

        def lay(color: str, draw) -> None:
            nonlocal img
            big = Image.new("L", (w * ss, h * ss), 0)
            draw(ImageDraw.Draw(big))
            img = Image.composite(Image.new("RGB", (w, h), color), img,
                                  big.resize((w, h), Image.BOX))

        bar = [(x0 - 4) * ss, (cy - 3) * ss]
        lay(INK3, lambda d: d.rounded_rectangle(
            bar + [(x1 + 4) * ss, (cy + 3) * ss], radius=3 * ss, fill=255))
        if kx > x0:
            lay(col, lambda d: d.rounded_rectangle(
                bar + [kx * ss, (cy + 3) * ss], radius=3 * ss, fill=255))
        k = self.KNOB * ss
        lay(col, lambda d: d.ellipse(
            [kx * ss - k, cy * ss - k, kx * ss + k, cy * ss + k], fill=255))
        k -= 2 * ss
        lay(PAPER, lambda d: d.ellipse(
            [kx * ss - k, cy * ss - k, kx * ss + k, cy * ss + k], fill=255))
        return ImageTk.PhotoImage(img)

    def _on_drag(self, ev: tk.Event) -> None:
        x0, x1 = self._span()
        t = (ev.x - x0) / max(1, x1 - x0)
        value = int(round(self.lo + (self.hi - self.lo) * min(1.0, max(0.0, t))))
        changed = value != self._value
        self._value = value
        self._draw()
        if changed and self.command is not None:
            self.command(value)

    def get(self) -> int:
        return self._value

    def set(self, value: int) -> None:
        self._value = int(max(self.lo, min(self.hi, value)))
        self._draw()


# -------------------------------------------------------------------- misc


class Meter(tk.Canvas):
    """Segmented level meter, rounded caps."""

    def __init__(self, parent: tk.Misc, *, page: str = PAGE, segments: int = 14,
                 width: int = 6, gap: int = 4, height: int = 18) -> None:
        super().__init__(
            parent,
            bg=page,
            highlightthickness=0,
            bd=0,
            width=segments * (width + gap),
            height=height,
        )
        self.page, self.n, self.sw, self.gap, self.h = page, segments, width, gap, height
        self.set(0.0)

    def set(self, level: float) -> None:
        self.delete("all")
        lit = int(round(max(0.0, min(1.0, level)) * self.n))
        bar = min(16, max(8, self.h - 6))
        top = (self.h - bar) / 2
        for i in range(self.n):
            if i < lit:
                col = WARN if i >= self.n - 2 else mix(ACC1, ACC2, i / max(1, self.n - 1))
            else:
                col = INK3
            x = i * (self.sw + self.gap)
            self.create_polygon(
                round_points(x, top, x + self.sw, top + bar, 2),
                fill=col,
                outline=col,
                smooth=True,
            )


def caption(parent: tk.Misc, text: str, *, page: str = PAGE) -> tk.Label:
    """Tiny uppercase field label, the stylesheet's `.lbl`."""
    return tk.Label(
        parent, text=text.upper(), bg=page, fg=SOFT, font=("Segoe UI", 8, "bold")
    )


def hairline(parent: tk.Misc, *, page: str = HAIR) -> tk.Frame:
    return tk.Frame(parent, bg=page, height=1)


# --------------------------------------------------------------- backdrop

# Switchable from the chip row: the backdrop is the one colour the user picks.
GRID_COLORS = [
    ("Vert", "#22c55e"),
    ("Menthe", "#2dd4bf"),
    ("Cyan", "#06b6d4"),
    ("Bleu", "#3b82f6"),
    ("Violet", "#a855f7"),
    ("Rose", "#ff4f6d"),
    ("Orange", "#ff7a45"),
    ("Ambre", "#fbbf24"),
]
# The backdrop starts on the copy's own accent, so the window announces
# which build it is before a single word is read.
GRID_DEFAULT = ACCENT



class Wave(tk.Canvas):
    """The incoming sound drawn as a waveform, or as a spectrum on click.

    A single RMS number can light a bar but it cannot show the *shape* of a
    sound. Drawn from the samples themselves, silence, a voice and music tell
    themselves apart at a glance: speech is a run of bursts with gaps, music
    is a steady block, and a dead input is a flat line rather than an
    ambiguous unlit bar.

    Two bits of signal processing earn their place here. The gain is automatic,
    because speech sits around 0.02 RMS while the scale runs to 1.0 and a
    faithful drawing would be a flat line; the peak it divides by decays
    slowly, so a door slamming does not flatten the next minute of speech.
    And clicking swaps the wave for a spectrum -- the same samples through a
    Hann window and a real FFT, grouped into log-spaced bands, which is what
    tells a voice (energy low and mid) from hiss or a squeal.
    """

    COLS = 30
    # How fast the automatic gain forgets a loud peak, per frame.
    DECAY = 0.93
    # A little persistence: bars fall slower than they rise, which reads as
    # motion rather than as flicker at 20 frames a second.
    FALL = 0.55
    FLOOR = 0.02

    def __init__(
        self, parent: tk.Misc, *, page: str = PAGE, width: int = 140,
        height: int = 36,
    ) -> None:
        super().__init__(
            parent, bg=page, highlightthickness=0, bd=0,
            width=width, height=height, cursor="hand2",
        )
        self.page, self.wpx, self.h = page, width, height
        self.mode = "wave"
        self._peak = self.FLOOR
        self._bars = [0.0] * self.COLS
        self.bind("<Button-1>", self._toggle)
        self.clear()

    def _toggle(self, _ev=None) -> None:
        self.mode = "spectrum" if self.mode == "wave" else "wave"
        self._paint()

    def clear(self) -> None:
        self._bars = [0.0] * self.COLS
        self._peak = self.FLOOR
        self._paint()

    # -- feeding

    def set(self, samples=None, level: float = 0.0) -> None:
        """Hand over the newest samples; `level` is the fallback RMS."""
        want = self._shape(samples)
        if want is None:
            # No samples available: fall back to the old behaviour, one
            # level spread flat across the row.
            want = [max(0.0, min(1.0, level))] * self.COLS
        self._bars = [
            max(v, self._bars[i] * self.FALL) for i, v in enumerate(want)
        ]
        self._paint()

    def _shape(self, samples):
        if samples is None:
            return None
        try:
            import numpy as np
        except Exception:
            return None
        a = np.asarray(samples, dtype=np.float32).reshape(-1)
        if a.size < self.COLS * 2 or not np.isfinite(a).all():
            return None
        if self.mode == "spectrum":
            win = a * np.hanning(a.size).astype(np.float32)
            mag = np.abs(np.fft.rfft(win))[1:]
            if mag.size < self.COLS:
                return None
            # Log-spaced bands: linear ones would give almost every bar to
            # frequencies a voice never reaches.
            edges = np.unique(
                np.geomspace(1, mag.size, self.COLS + 1).astype(int)
            )
            if edges.size < self.COLS + 1:
                edges = np.linspace(0, mag.size, self.COLS + 1).astype(int)
            raw = np.array([
                mag[edges[i]:max(edges[i] + 1, edges[i + 1])].mean()
                for i in range(self.COLS)
            ], dtype=np.float32) / max(1.0, a.size / 8.0)
        else:
            cut = (a.size // self.COLS) * self.COLS
            raw = np.abs(a[:cut].reshape(self.COLS, -1)).max(axis=1)
        top = float(raw.max()) if raw.size else 0.0
        self._peak = max(self.FLOOR, max(top, self._peak * self.DECAY))
        return list(np.clip(raw / self._peak, 0.0, 1.0))

    # -- drawing

    def _paint(self) -> None:
        self.delete("all")
        mid = self.h / 2
        step = self.wpx / self.COLS
        bw = max(2.0, step - 2.0)
        room = mid - 2
        for i, v in enumerate(self._bars):
            x = i * step + (step - bw) / 2
            half = max(0.6, v * room)
            if v >= 0.92:
                col = WARN
            elif v <= 0.02:
                col = INK3
            else:
                col = mix(ACC1, ACC2, i / max(1, self.COLS - 1))
            self.create_polygon(
                round_points(x, mid - half, x + bw, mid + half, min(bw / 2, 2)),
                fill=col, outline=col, smooth=True,
            )

class SquareBg(tk.Canvas):
    """Pointer-reactive grid backdrop. Everything else is laid out on top of it.

    A 48 px grid in a barely-there tint of the accent, the cell under the
    pointer outlined brightly, half of its eight neighbours flaring and fading
    over about half a second, and a soft halo trailing the cursor.

    Tk has no alpha channel, so every "opacity" here is a colour mixed against
    the page, and the halo is a stack of concentric filled ovals kept *below*
    the grid lines: painted above them it would wipe the grid out instead of
    glowing through it.

    Motion is bound on the toplevel rather than on this canvas. A canvas only
    sees the pointer where no child covers it, which would make the halo die
    the moment it touched a card; a toplevel is in every descendant's bindtags,
    so a binding there sees the pointer wherever it goes.
    """

    CELL = 48
    HALO = 400          # diameter, as in the reference
    RINGS = 9
    FADE_STEPS = 11
    FADE_MS = 45        # 11 x 45 ms, about the half second of the reference

    def __init__(
        self,
        parent: tk.Misc,
        *,
        page: str = PAGE,
        color: str = GRID_DEFAULT,
        cell: int = CELL,
    ) -> None:
        super().__init__(parent, bg=page, highlightthickness=0, bd=0)
        self.page = page
        self.cell = cell
        self.color = color
        self._halo: list[int] = []
        self._flares: list[list] = []
        self._cell_item: int | None = None
        self._at: tuple[int, int] | None = None
        self._pointer: tuple[int, int] | None = None
        self._ring_cols: list[str] = []
        self._dirty: list[float] | None = None
        self._flush_id = None
        self._alive = True
        self._tones()
        self.bind("<Configure>", lambda _e: self._rebuild())
        self.winfo_toplevel().bind("<Motion>", self._on_motion, add="+")
        self.after(self.FADE_MS, self._tick)

    # -- colours

    def _tones(self) -> None:
        self.line = mix(self.page, self.color, 0.10)
        self.hot = mix(self.page, self.color, 0.42)
        self.flare = mix(self.page, self.color, 1.0)

    def _below_content(self, what) -> None:
        """Keep a backdrop layer under the app's own canvas items.

        The host tags its text items "fg". They are created before the grid is,
        so without this the grid and the flares would be painted over them.
        """
        try:
            self.tag_lower(what, "fg")
        except tk.TclError:
            pass  # nothing tagged "fg" yet

    def set_color(self, color: str) -> None:
        if color == self.color:
            return
        self.color = color
        self._tones()
        self._rebuild()

    # -- painting

    def _rebuild(self) -> None:
        if not self._alive or not self.winfo_exists():
            return
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        self.delete("grid", "halo", "cell", "flare")
        self._flares.clear()
        self._halo.clear()
        self._ring_cols.clear()
        radius = self.HALO / 2
        for i in range(self.RINGS):
            r = radius * (1 - i / self.RINGS)
            # radial-gradient(.15 -> transparent at 70%), lifted a little:
            # the reference paints its canvas at 0.3 opacity over a lighter
            # page, and at 0.15 on this near-black one the halo disappears.
            k = max(0.0, 1 - (r / radius) / 0.7)
            col = mix(self.page, self.color, 0.21 * k)
            self._ring_cols.append(col)
            self._halo.append(
                self.create_oval(
                    -9e3, -9e3, -9e3, -9e3, fill=col, outline=col, tags="halo"
                )
            )
        for x in range(0, width + self.cell, self.cell):
            self.create_line(x, 0, x, height, fill=self.line, tags="grid")
        for y in range(0, height + self.cell, self.cell):
            self.create_line(0, y, width, y, fill=self.line, tags="grid")
        self._cell_item = self.create_rectangle(
            -99, -99, -99, -99, outline=self.hot, tags="cell"
        )
        # Bottom to top: halo, grid, hovered cell — all under the content.
        for layer in ("halo", "grid", "cell"):
            self.tag_lower(layer)
            self._below_content(layer)
        self._at = None
        self._pointer = None
        self._mark_dirty([-1e9, -1e9, 1e9, 1e9])

    # -- pointer

    def _on_motion(self, ev: tk.Event) -> None:
        if not self._alive or not self.winfo_exists() or not self._halo:
            return
        x = ev.x_root - self.winfo_rootx()
        y = ev.y_root - self.winfo_rooty()
        if not (0 <= x <= self.winfo_width() and 0 <= y <= self.winfo_height()):
            return
        radius = self.HALO / 2
        for i, item in enumerate(self._halo):
            r = radius * (1 - i / self.RINGS)
            self.coords(item, x - r, y - r, x + r, y + r)
        # The rings beyond ~70 % of the radius are page-coloured: only the
        # inner part can change what a widget sits on.
        reach = radius * 0.7 + 2
        for px, py in filter(None, (self._pointer, (x, y))):
            self._mark_dirty([px - reach, py - reach, px + reach, py + reach])
        self._pointer = (x, y)
        cell = (x // self.cell, y // self.cell)
        if cell == self._at:
            return
        for c in filter(None, (self._at, cell)):
            cx, cy = c[0] * self.cell, c[1] * self.cell
            self._mark_dirty([cx - 1, cy - 1, cx + self.cell + 1, cy + self.cell + 1])
        self._at = cell
        cx, cy = cell[0] * self.cell, cell[1] * self.cell
        self.coords(self._cell_item, cx, cy, cx + self.cell, cy + self.cell)
        self._flash_around(int(cell[0]), int(cell[1]))

    # -- what lies behind a widget

    def patch(self, x: int, y: int, width: int, height: int):
        """The backdrop under the rectangle (x, y, width, height), as a PIL
        image: page, halo, grid and the hovered cell, in canvas order. The
        fading flares are left out -- thin, and gone within half a second."""
        pil = _pil()
        if pil is None:
            return None
        Image, ImageDraw, _ = pil
        img = Image.new("RGB", (width, height), self.page)
        d = ImageDraw.Draw(img)
        if self._pointer is not None and self._ring_cols:
            px, py = self._pointer[0] - x, self._pointer[1] - y
            radius = self.HALO / 2
            for i, col in enumerate(self._ring_cols):
                r = radius * (1 - i / self.RINGS)
                if px + r < 0 or py + r < 0 or px - r > width or py - r > height:
                    continue
                d.ellipse([px - r, py - r, px + r, py + r], fill=col, outline=col)
        c = self.cell
        for gx in range((x // c) * c, x + width + 1, c):
            if 0 <= gx - x < width:
                d.line([(gx - x, 0), (gx - x, height)], fill=self.line)
        for gy in range((y // c) * c, y + height + 1, c):
            if 0 <= gy - y < height:
                d.line([(0, gy - y), (width, gy - y)], fill=self.line)
        if self._at is not None:
            cx, cy = self._at[0] * c - x, self._at[1] * c - y
            d.rectangle([cx, cy, cx + c, cy + c], outline=self.hot)
        return img

    def _mark_dirty(self, box: list[float]) -> None:
        if self._dirty is None:
            self._dirty = list(box)
        else:
            d = self._dirty
            self._dirty = [min(d[0], box[0]), min(d[1], box[1]),
                           max(d[2], box[2]), max(d[3], box[3])]
        if self._flush_id is None and self._alive:
            # Coalesced: a burst of motion events repaints the widgets once.
            self._flush_id = self.after(16, self._flush)

    def _flush(self) -> None:
        self._flush_id = None
        box, self._dirty = self._dirty, None
        if box is None or not self._alive or not self.winfo_exists():
            return
        for child in self.winfo_children():
            redraw = getattr(child, "on_backdrop", None)
            if redraw is None:
                continue
            try:
                if not child.winfo_ismapped():
                    continue
                x0, y0 = child.winfo_x(), child.winfo_y()
                x1, y1 = x0 + child.winfo_width(), y0 + child.winfo_height()
            except tk.TclError:
                continue
            if x1 < box[0] or x0 > box[2] or y1 < box[1] or y0 > box[3]:
                continue
            redraw()

    def _flash_around(self, col: int, row: int) -> None:
        """Each of the eight neighbours lights up with one chance in two."""
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if (dx or dy) and random.random() < 0.5:
                    x, y = (col + dx) * self.cell, (row + dy) * self.cell
                    item = self.create_rectangle(
                        x, y, x + self.cell, y + self.cell,
                        outline=self.flare, tags="flare",
                    )
                    self._flares.append([item, self.FADE_STEPS])
        self._below_content("flare")
        # A fast sweep across the window would otherwise pile up hundreds.
        while len(self._flares) > 48:
            self.delete(self._flares.pop(0)[0])

    def _tick(self) -> None:
        if not self._alive or not self.winfo_exists():
            return
        if self._flares:
            alive = []
            for entry in self._flares:
                entry[1] -= 1
                if entry[1] <= 0:
                    self.delete(entry[0])
                    continue
                t = entry[1] / self.FADE_STEPS
                self.itemconfigure(entry[0], outline=mix(self.line, self.flare, t))
                alive.append(entry)
            self._flares = alive
        self.after(self.FADE_MS, self._tick)

    def destroy(self) -> None:
        self._alive = False
        super().destroy()


class Swatches(tk.Canvas):
    """Row of colour dots: the palette for the backdrop."""

    DOT = 13
    GAP = 7

    def __init__(
        self,
        parent: tk.Misc,
        colors: list[tuple[str, str]],
        value: str,
        *,
        page: str = PAGE,
        command=None,
        height: int = 32,
    ) -> None:
        self.colors = colors
        self.command = command
        self._value = value
        self._h = height
        super().__init__(
            parent,
            bg=page,
            highlightthickness=0,
            bd=0,
            width=len(colors) * (self.DOT + self.GAP) + 4,
            height=height,
            cursor="hand2",
        )
        self.page = page
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        cy = self._h // 2
        for i, (_name, col) in enumerate(self.colors):
            cx = 2 + self.GAP // 2 + i * (self.DOT + self.GAP) + self.DOT // 2
            r = self.DOT / 2
            if col == self._value:
                self.create_oval(
                    cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3,
                    outline=mix(self.page, col, 0.8),
                )
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline=col)

    def _click(self, ev: tk.Event) -> None:
        i = int((ev.x - 2) // (self.DOT + self.GAP))
        if not (0 <= i < len(self.colors)):
            return
        self._value = self.colors[i][1]
        self._draw()
        if self.command is not None:
            self.command(self._value)

    def get(self) -> str:
        return self._value

    def set(self, value: str) -> None:
        self._value = value
        self._draw()


_WHEEL_CACHE: dict = {}


def wheel_image(size: int, value: float = 0.92):
    """An HSV colour wheel: angle is hue, distance from centre is saturation.

    Drawn at twice the size and shrunk, so the rim is smooth rather than
    stepped. Built once per size and kept, since it never changes.
    """
    key = (size, round(value, 3))
    hit = _WHEEL_CACHE.get(key)
    if hit is not None:
        return hit
    try:
        import colorsys

        from PIL import Image, ImageTk
    except Exception:
        return None
    ss = 2
    n = size * ss
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    px = img.load()
    c = n / 2.0
    for y in range(n):
        dy = y - c + 0.5
        for x in range(n):
            dx = x - c + 0.5
            r = math.hypot(dx, dy) / c
            if r > 1.0:
                continue
            h = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
            rr, gg, bb = colorsys.hsv_to_rgb(h, min(1.0, r), value)
            px[x, y] = (int(rr * 255), int(gg * 255), int(bb * 255), 255)
    photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
    _WHEEL_CACHE[key] = photo
    return photo


def wheel_color(size: int, x: float, y: float, value: float = 0.92) -> str | None:
    """The colour the wheel shows at a point, or None outside the disc."""
    import colorsys

    c = size / 2.0
    dx, dy = x - c, y - c
    r = math.hypot(dx, dy) / c
    if r > 1.0:
        return None
    h = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
    rr, gg, bb = colorsys.hsv_to_rgb(h, min(1.0, r), value)
    return _hex((rr * 255, gg * 255, bb * 255))


class ColorPopup(tk.Toplevel):
    """A bare panel holding a colour wheel and a row of presets.

    Not a settings window: no caption, no taskbar entry, no title. It opens
    under the dot that summoned it and leaves on Escape, on a click outside,
    or as soon as a colour is chosen -- the whole point is to cost no screen
    space, which a row of eight permanent swatches did.
    """

    SIZE = 150
    PAD = 12

    def __init__(self, parent, value: str, command, presets, page: str = PAGE):
        super().__init__(parent)
        self.command = command
        self.presets = presets
        self._value = value
        self.overrideredirect(True)
        self.configure(bg=page)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass

        size, pad = self.SIZE, self.PAD
        dot, gap = 13, 7
        rowh = dot + 14
        wide = size + 2 * pad
        high = size + 2 * pad + rowh

        self.cv = tk.Canvas(self, bg=page, highlightthickness=0, bd=0,
                            width=wide, height=high, cursor="crosshair")
        self.cv.pack()
        self._card = rounded_photo(wide, high, 14, (INK, INK), page, border=HAIR)
        if self._card is not None:
            self.cv.create_image(0, 0, image=self._card, anchor="nw")
        self._wheel = wheel_image(size)
        if self._wheel is not None:
            self.cv.create_image(pad, pad, image=self._wheel, anchor="nw")

        y = pad + size + rowh // 2
        self._spots = []
        total = len(presets) * (dot + gap) - gap
        x0 = (wide - total) / 2 + dot / 2
        for i, (_name, col) in enumerate(presets):
            cx = x0 + i * (dot + gap)
            self.cv.create_oval(cx - dot / 2, y - dot / 2, cx + dot / 2, y + dot / 2,
                                fill=col, outline=col)
            self._spots.append((cx, y, col))

        self.cv.bind("<Button-1>", self._pick)
        self.cv.bind("<B1-Motion>", self._drag)
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<FocusOut>", lambda _e: self.close())
        self.after(10, self._take_focus)

    def _take_focus(self) -> None:
        try:
            self.focus_force()
        except tk.TclError:
            pass

    def place_under(self, widget) -> None:
        widget.update_idletasks()
        x = widget.winfo_rootx()
        y = widget.winfo_rooty() + widget.winfo_height() + 6
        self.geometry("+%d+%d" % (int(x), int(y)))

    def _hit(self, ev) -> str | None:
        for cx, cy, col in self._spots:
            if abs(ev.x - cx) <= 9 and abs(ev.y - cy) <= 9:
                return col
        return wheel_color(self.SIZE, ev.x - self.PAD, ev.y - self.PAD)

    def _drag(self, ev) -> None:
        col = wheel_color(self.SIZE, ev.x - self.PAD, ev.y - self.PAD)
        if col and self.command is not None:
            self.command(col)   # live preview while the finger moves

    def _pick(self, ev) -> None:
        col = self._hit(ev)
        if col is None:
            self.close()
            return
        if self.command is not None:
            self.command(col)
        self.close()

    def close(self) -> None:
        try:
            self.destroy()
        except tk.TclError:
            pass


class PopupMenu(tk.Toplevel):
    """A dropdown in the app's own skin, in place of a native menu.

    `tk.Menu` is a Windows menu: whatever colours it is given, Windows frames
    it in a white border. Measured: DWM accepts a border colour for the menu
    window, returns S_OK, and the frame stays white -- Tk draws it the
    classic way, outside DWM's reach. So the list is drawn instead, on the
    same captionless panel as the confirmation card and the colour wheel.

    `items` holds (label, command) pairs; None is a separator, and a command
    of None makes a greyed, informative line. `checked` is the index to tick.
    It leaves on a pick, on Escape, or when focus goes elsewhere.
    """

    ROW = 30
    SEP = 9
    PAD = 6

    def __init__(self, parent, items: list, *, checked: int | None = None,
                 width: int = 0, page: str = PAGE, on_close=None) -> None:
        super().__init__(parent)
        self.overrideredirect(True)
        self.attributes("-topmost", True)  # before placing: see `ask`
        self.configure(bg=page)
        self.items = items
        self.checked = checked
        self.on_close = on_close
        self._font = tkfont.Font(font=("Segoe UI", 10))
        self._hover: int | None = None
        self._closed = False

        text_w = max((self._font.measure(it[0]) for it in items if it), default=60)
        self.wide = max(int(width), text_w + 2 * self.PAD + 46)
        self._spans: list[tuple[int, int, int]] = []  # (y0, y1, index)
        y = self.PAD
        for i, it in enumerate(items):
            h = self.SEP if it is None else self.ROW
            self._spans.append((y, y + h, i))
            y += h
        self.high = y + self.PAD

        self.cv = tk.Canvas(self, bg=page, highlightthickness=0, bd=0,
                            width=self.wide, height=self.high, cursor="hand2")
        self.cv.pack()
        self._card = rounded_photo(self.wide, self.high, 10, (INK2, INK2), page,
                                   border=HAIR)
        self._draw()

        self.cv.bind("<Motion>", self._on_motion)
        self.cv.bind("<Leave>", lambda _e: self._set_hover(None))
        self.cv.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<Up>", lambda _e: self._step(-1))
        self.bind("<Down>", lambda _e: self._step(1))
        self.bind("<Return>", lambda _e: self._choose(self._hover))
        self.bind("<FocusOut>", lambda _e: self.close())
        self.after(10, self._take_focus)

    def _enabled(self, i: int | None) -> bool:
        return i is not None and self.items[i] is not None and self.items[i][1] is not None

    def _take_focus(self) -> None:
        try:
            self.focus_force()
        except tk.TclError:
            pass

    def place_at(self, x: int, y: int, above: int = 0) -> None:
        """Open at (x, y); flip above `y - above` when it would leave the
        screen at the bottom."""
        screen_h = self.winfo_screenheight()
        if y + self.high > screen_h - 8 and y - above - self.high > 0:
            y = y - above - self.high - 8
        self.geometry("+%d+%d" % (int(x), int(y)))
        self.update_idletasks()
        self.geometry("+%d+%d" % (int(x), int(y)))

    def place_under(self, widget) -> None:
        widget.update_idletasks()
        self.place_at(widget.winfo_rootx(),
                      widget.winfo_rooty() + widget.winfo_height() + 6,
                      above=widget.winfo_height() + 6)

    # -- painting

    def _draw(self) -> None:
        cv = self.cv
        cv.delete("all")
        if self._card is not None:
            cv.create_image(0, 0, image=self._card, anchor="nw")
        p = self.PAD
        self._lit = None
        for y0, y1, i in self._spans:
            it = self.items[i]
            if it is None:
                mid = (y0 + y1) // 2
                cv.create_line(p + 8, mid, self.wide - p - 8, mid, fill=HAIR)
                continue
            if i == self._hover and self._enabled(i):
                self._lit = rounded_photo(self.wide - 2 * p, y1 - y0 - 2, 7,
                                          (INK3, INK3), INK2)
                if self._lit is not None:
                    cv.create_image(p, y0 + 1, image=self._lit, anchor="nw")
            if i == self.checked:
                self._tick = icon_photo("check", 14, ACCENT)
                if self._tick is not None:
                    cv.create_image(p + 9, (y0 + y1) // 2, image=self._tick, anchor="w")
            ink = PAPER if self._enabled(i) else FAINT
            if i == self.checked:
                ink = PAPER
            cv.create_text(p + 30, (y0 + y1) // 2, text=it[0], fill=ink,
                           font=self._font, anchor="w")

    # -- events

    def _row_at(self, y: int) -> int | None:
        for y0, y1, i in self._spans:
            if y0 <= y < y1:
                return i
        return None

    def _set_hover(self, i: int | None) -> None:
        if i != self._hover:
            self._hover = i
            self._draw()

    def _on_motion(self, ev) -> None:
        i = self._row_at(ev.y)
        self._set_hover(i if self._enabled(i) else None)

    def _step(self, delta: int) -> None:
        live = [i for i in range(len(self.items)) if self._enabled(i)]
        if not live:
            return
        if self._hover not in live:
            start = self.checked if self.checked in live else (live[0] if delta > 0 else live[-1])
            self._set_hover(start)
            return
        k = live.index(self._hover)
        self._set_hover(live[(k + delta) % len(live)])

    def _on_click(self, ev) -> None:
        if 0 <= ev.x <= self.wide:
            self._choose(self._row_at(ev.y))

    def _choose(self, i: int | None) -> None:
        if not self._enabled(i):
            return
        command = self.items[i][1]
        # Closed first: the command may open a window that should get focus.
        self.close()
        command()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except tk.TclError:
            pass
        if self.on_close is not None:
            self.on_close()


class ColorDot(tk.Canvas):
    """One dot showing the current colour; opens the wheel when clicked."""

    def __init__(self, parent, value: str, *, page: str = PAGE, command=None,
                 presets=None, height: int = 32, label: str = "") -> None:
        self._value = value
        self.command = command
        self.presets = presets if presets is not None else GRID_COLORS
        self._h = height
        self._hover = False
        self._popup = None
        self._label = label
        self._font = tkfont.Font(font=("Segoe UI", 9))
        width = 30 + (self._font.measure(label) + 8 if label else 0)
        super().__init__(parent, bg=page, highlightthickness=0, bd=0,
                         width=width, height=height, cursor="hand2")
        self.page = page
        # Not `self._w`: tkinter's Misc keeps the widget's Tk pathname there,
        # and overwriting it makes every later canvas call fail with
        # "invalid command name".
        self._width = width
        self.bind("<Button-1>", lambda _e: self.open())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self._draw()

    def _set_hover(self, on: bool) -> None:
        self._hover = on
        self._draw()

    def on_backdrop(self) -> None:
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        cy = self._h // 2
        cx = 15
        r = 8.0 if self._hover else 7.0
        ring = mix(self.page, self._value, 0.55 if self._hover else 0.35)
        self._img = disc_photo(self, self._width, self._h, cx, cy,
                               [(r + 4, ring, 1), (r, self._value, 0)], self.page)
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw")
        else:
            self.create_oval(cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4, outline=ring)
            self.create_oval(cx - r, cy - r, cx + r, cy + r,
                             fill=self._value, outline=self._value)
        if self._label:
            self.create_text(30, cy, text=self._label, fill=SOFT,
                             font=self._font, anchor="w")

    def open(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.close()
            self._popup = None
            return
        self._popup = ColorPopup(self.winfo_toplevel(), self._value,
                                 self._chosen, self.presets, page=self.page)
        self._popup.place_under(self)

    def _chosen(self, color: str) -> None:
        self._value = color
        self._draw()
        if self.command is not None:
            self.command(color)

    def get(self) -> str:
        return self._value

    def set(self, value: str) -> None:
        self._value = value
        self._draw()


class SessionList(tk.Canvas):
    """A scrolling list of past lectures, drawn rather than listed.

    A `tk.Listbox` cannot round a selection, cannot show a hover state and
    cannot put a second, quieter column on the same row -- it paints a flat
    blue-grey slab and nothing else. Rows here are canvas items, which costs
    a redraw per change and buys the look of a conversation list.
    """

    ROW = 32
    PAD = 10

    def __init__(self, parent: tk.Misc, *, page: str = PAGE, command=None,
                 width: int = 240) -> None:
        super().__init__(parent, bg=page, highlightthickness=0, bd=0,
                         width=width, takefocus=0)
        self.page = page
        self.command = command
        self._items: list[tuple[str, str]] = []
        self._sel: int | None = None
        self._hover: int | None = None
        self._font = tkfont.Font(font=("Segoe UI", 10))
        self._meta = tkfont.Font(font=("Segoe UI", 8))
        self._top = 0.0
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self._leave())
        self.bind("<Button-1>", self._on_click)
        self.bind("<MouseWheel>", self._on_wheel)

    # -- data

    def set_items(self, items: list[tuple[str, str]]) -> None:
        self._items = list(items)
        if self._sel is not None and self._sel >= len(self._items):
            self._sel = None
        self._draw()

    def select(self, index: int | None, notify: bool = False) -> None:
        if index is not None and not (0 <= index < len(self._items)):
            index = None
        self._sel = index
        self._scroll_into_view()
        self._draw()
        if notify and index is not None and self.command is not None:
            self.command(index)

    def index(self) -> int | None:
        return self._sel

    # -- geometry

    def _row_at(self, y: float) -> int | None:
        i = int((y + self._top) // self.ROW)
        return i if 0 <= i < len(self._items) else None

    def _max_top(self) -> float:
        return max(0.0, len(self._items) * self.ROW - self.winfo_height())

    def _scroll_into_view(self) -> None:
        if self._sel is None:
            return
        top, bottom = self._sel * self.ROW, (self._sel + 1) * self.ROW
        if top < self._top:
            self._top = float(top)
        elif bottom > self._top + self.winfo_height():
            self._top = float(bottom - self.winfo_height())

    # -- painting

    def _draw(self) -> None:
        self.delete("all")
        width = max(1, self.winfo_width())
        self._top = max(0.0, min(self._top, self._max_top()))
        first = max(0, int(self._top // self.ROW))
        last = min(len(self._items), first + int(self.winfo_height() // self.ROW) + 2)
        for i in range(first, last):
            label, meta = self._items[i]
            y = i * self.ROW - self._top
            chosen, lit = i == self._sel, i == self._hover
            if chosen or lit:
                back = INK3 if chosen else INK2
                img = rounded_photo(width - 4, self.ROW - 4, 8, (back, back), self.page)
                if img is not None:
                    self._keep(img)
                    self.create_image(2, y + 2, image=img, anchor="nw")
                else:
                    self.create_rectangle(2, y + 2, width - 2, y + self.ROW - 2,
                                          fill=back, outline=back)
            if chosen:
                self.create_rectangle(4, y + 9, 6, y + self.ROW - 9,
                                      fill=ACCENT, outline=ACCENT)
            ink = PAPER if chosen else PAPER2
            room = width - 24 - self._meta.measure(meta) - 10
            self.create_text(12, y + self.ROW / 2, text=self._elide(label, room),
                             fill=ink, font=self._font, anchor="w")
            if meta:
                self.create_text(width - 12, y + self.ROW / 2, text=meta,
                                 fill=FAINT if not chosen else SOFT,
                                 font=self._meta, anchor="e")

    def _keep(self, img) -> None:
        # Canvas images are weakly held; the row cache keeps them alive.
        if not hasattr(self, "_imgs"):
            self._imgs = []
        self._imgs = (self._imgs + [img])[-80:]

    def _elide(self, text: str, room: int) -> str:
        if room <= 0 or self._font.measure(text) <= room:
            return text
        while text and self._font.measure(text + "…") > room:
            text = text[:-1]
        return text + "…"

    # -- events

    def _on_motion(self, ev) -> None:
        i = self._row_at(ev.y)
        if i != self._hover:
            self._hover = i
            self.configure(cursor="hand2" if i is not None else "arrow")
            self._draw()

    def _leave(self) -> None:
        if self._hover is not None:
            self._hover = None
            self._draw()

    def _on_click(self, ev) -> None:
        i = self._row_at(ev.y)
        if i is None:
            return
        self._sel = i
        self._draw()
        if self.command is not None:
            self.command(i)

    def _on_wheel(self, ev) -> None:
        self._top = max(0.0, min(self._top - ev.delta / 3.0, self._max_top()))
        self._draw()


def ask(parent, title: str, body: str, *, ok: str = "Confirmer",
        cancel: str | None = "Annuler", danger: bool = False,
        page: str = PAGE) -> bool:
    """A confirmation drawn in the app's own skin, not Windows'.

    `messagebox` opens a system dialog: white, square, another typeface, and
    its own icon -- it reads as if a different programme had spoken. This is
    the same card as everywhere else, modal over the parent, returning True
    only when the confirming button is pressed.

    Pass cancel=None for a plain notice with a single button.
    """
    win = tk.Toplevel(parent)
    win.overrideredirect(True)
    # The card has no caption, so Windows does not stack it as the main
    # window's child: with "Au premier plan" on, the main window sat above it
    # while the grab below kept every click away from the main window -- an
    # invisible modal, and an app that looked dead. Keep it on top. Set
    # before the geometry: applied after, it sends the card to the corner.
    # No `transient` either: on a captionless window it does nothing useful
    # and, measured, races the placement back to (0, 0) about half the time.
    win.attributes("-topmost", True)
    win.configure(bg=page)
    result = {"ok": False}

    wide, pad = 380, 20
    head = tkfont.Font(font=("Segoe UI Semibold", 11))
    text = tkfont.Font(font=("Segoe UI", 10))
    lines, line = [], ""
    for word in body.split():
        trial = (line + " " + word).strip()
        if text.measure(trial) > wide - 2 * pad:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    high = pad + 22 + 8 + len(lines) * (text.metrics("linespace") + 3) + 16 + 36 + pad

    cv = tk.Canvas(win, bg=page, highlightthickness=0, bd=0, width=wide, height=high)
    cv.pack()
    card = rounded_photo(wide, high, 14, (INK, INK), page, border=HAIR)
    if card is not None:
        cv.create_image(0, 0, image=card, anchor="nw")
        cv._card = card  # keep it alive
    cv.create_text(pad, pad + 4, text=title, fill=PAPER, font=head, anchor="nw")
    y = pad + 22 + 8
    for ln in lines:
        cv.create_text(pad, y, text=ln, fill=SOFT, font=text, anchor="nw")
        y += text.metrics("linespace") + 3

    def close(value: bool) -> None:
        result["ok"] = value
        try:
            win.grab_release()
        except tk.TclError:
            pass
        win.destroy()

    row = tk.Frame(win, bg=INK)
    cv.create_window(wide - pad, high - pad - 18, window=row, anchor="e")
    if cancel:
        Pill(row, cancel, lambda: close(False), page=INK, fill=INK3, fg=SOFT,
             height=32, pad=16, font=("Segoe UI", 9, "bold")).pack(side="left",
                                                                   padx=(0, 8))
    Pill(row, ok, lambda: close(True), page=INK,
         grad=GRAD_STOP if danger else GRAD, fg="#ffffff", height=32, pad=18,
         font=("Segoe UI", 9, "bold")).pack(side="left")

    win.bind("<Escape>", lambda _e: close(False))
    win.bind("<Return>", lambda _e: close(True))
    win.update_idletasks()
    root = parent.winfo_toplevel()
    x = root.winfo_rootx() + (root.winfo_width() - wide) // 2
    y = root.winfo_rooty() + (root.winfo_height() - high) // 3
    spot = "+%d+%d" % (max(0, x), max(0, y))
    win.geometry(spot)
    # Mapping a captionless topmost window can drop a position set before
    # it was shown; setting it again once mapped holds (20 out of 20).
    win.update()
    win.geometry(spot)
    win.lift()
    # A click on the main window's caption escapes the grab and raises it:
    # put the card back above it. A loop that dies with the card, rather
    # than a binding on the main window that every call would add to.
    def keep_above() -> None:
        if win.winfo_exists():
            win.lift()
            win.after(400, keep_above)

    win.after(400, keep_above)
    try:
        win.grab_set()
        win.focus_force()
    except tk.TclError:
        pass
    parent.wait_window(win)
    return result["ok"]


# ----------------------------------------------------------------- typing


class Typewriter:
    """Reveals the live line the way a hand writes it, a few letters a frame.

    Whisper hands over a burst of several words at once every ~650 ms. Painting
    each burst in one go makes the line jump and leaves the eye no time;
    revealing the same characters at a steady pace reads as writing, and buys
    the viewer the few hundred milliseconds that make a subtitle followable.

    The target keeps being rewritten, since the provisional tail is what
    Whisper is still revising. So the reveal is anchored on the common prefix
    of the old and the new target: a revision rewinds only as far as the words
    that actually changed, never back to the start of the sentence.
    """

    TICK_MS = 33          # ~30 fps; Tk cannot usefully repaint text faster
    SPEEDS = [900, 760, 620, 510, 420, 340, 270, 210, 160, 110]
    # How long freshly revealed text takes to reach full brightness. Whisper
    # hands over a burst of words at once, and revealing them instantly makes
    # the line flash; letting them rise out of the background over a sixth of a
    # second absorbs the burst without holding the words back, which a slower
    # reveal would do.
    FADE_MS = 170

    def __init__(self, widget: tk.Misc, on_frame, *, speed: int = 5) -> None:
        self.widget = widget
        self.on_frame = on_frame
        self.enabled = True
        self.catch_up_ms = self.SPEEDS[max(0, min(9, speed - 1))]
        self._target = ""
        self._split = 0
        self._shown = 0
        self._job = None
        # The stretch of text revealed most recently, and when: (start, end,
        # monotonic seconds). The painter asks for it through `fade_span`.
        self._fade: tuple[int, int, float] | None = None

    # -- settings

    def set_speed(self, level: int) -> None:
        """1 is a slow hand, 10 is nearly instant."""
        self.catch_up_ms = self.SPEEDS[max(0, min(9, int(level) - 1))]

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not self.enabled:
            self.flush()

    # -- feeding

    def set_target(self, committed: str, pending: str, glue: str = "") -> None:
        target = committed + ((glue + pending) if pending else "")
        if target == self._target and len(committed) == self._split:
            return
        keep = 0
        for a, b in zip(self._target, target):
            if a != b:
                break
            keep += 1
        self._target = target
        self._split = len(committed)
        was = self._shown
        self._shown = min(self._shown, keep)
        if not self.enabled:
            self._shown = len(target)
        self._mark_fresh(was, self._shown)
        self._emit()
        self._schedule()

    def flush(self) -> None:
        if self._shown < len(self._target):
            self._shown = len(self._target)
            self._emit()

    def clear(self) -> None:
        self._cancel()
        self._target = ""
        self._split = 0
        self._shown = 0

    # -- animation

    def _cancel(self) -> None:
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def fade_span(self) -> tuple[int, int, float] | None:
        """(start, end, 0..1) for text still rising out of the background."""
        if self._fade is None:
            return None
        start, end, t0 = self._fade
        alpha = (time.monotonic() - t0) * 1000.0 / max(1.0, self.FADE_MS)
        if alpha >= 1.0:
            self._fade = None
            return None
        return start, end, max(0.0, alpha)

    def _schedule(self) -> None:
        # Keeps ticking while a fade is still running, not only while there is
        # text left to reveal: the last burst has to finish brightening.
        if self._job is None and (
            self._shown < len(self._target) or self._fade is not None
        ):
            self._job = self.widget.after(self.TICK_MS, self._frame)

    def _frame(self) -> None:
        self._job = None
        left = len(self._target) - self._shown
        if left > 0:
            # Clear the whole backlog within catch_up_ms, so the text is never
            # further behind the speaker than that, however big the burst was.
            per = max(1, math.ceil(left * self.TICK_MS / max(1, self.catch_up_ms)))
            was = self._shown
            self._shown += min(left, per)
            self._mark_fresh(was, self._shown)
            self._emit()
        self._schedule()

    def _mark_fresh(self, start: int, end: int) -> None:
        """Note that characters [start, end) have just appeared.

        A run still fading is extended rather than replaced, so a burst split
        over several frames brightens as one block instead of banding.
        """
        if end <= start:
            return
        now = time.monotonic()
        if self._fade is not None:
            old_start, old_end, t0 = self._fade
            if start <= old_end and (now - t0) * 1000.0 < self.FADE_MS:
                self._fade = (min(old_start, start), max(old_end, end), t0)
                return
        self._fade = (start, end, now)

    def _emit(self) -> None:
        shown = self._target[: self._shown]
        self.on_frame(shown[: self._split], shown[self._split :])
