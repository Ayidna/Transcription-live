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
ACC1 = "#ff8a4c"     # gradient start
ACC2 = "#ff4f6d"     # gradient end
ACC3 = "#c03dff"
ACCENT = "#ff7a45"
POS = "#4ade80"
NEG = "#ff6b81"
WARN = "#fbbf24"

GRAD = (ACC1, ACC2)
GRAD_STOP = (NEG, "#ff3d7f")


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

    def _redraw(self, ev: tk.Event) -> None:
        w, h = ev.width, ev.height
        self.delete("shape")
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
    ) -> None:
        super().__init__(parent, bg=page, highlightthickness=0, bd=0, takefocus=0)
        self.page, self._fill, self._grad, self._fg = page, fill, grad, fg
        self.command = command
        self._font = tkfont.Font(font=font)
        self._text = text
        self._suffix = suffix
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
            w = self._font.measure(self._text) + 2 * self._pad + extra
        self._pw = max(24, int(w))
        self.configure(width=self._pw, height=self._ph, cursor="hand2" if self._enabled else "arrow")
        self._draw()

    # -- painting

    def _colors(self) -> tuple[str, str]:
        grad = self._grad or (self._fill, self._fill)
        if not self._enabled:
            return tuple(mix(c, INK2, 0.62) for c in grad)  # type: ignore[return-value]
        if self._down:
            return tuple(shade(c, -0.10) for c in grad)  # type: ignore[return-value]
        if self._hover:
            return tuple(shade(c, 0.13) for c in grad)  # type: ignore[return-value]
        return grad  # type: ignore[return-value]

    def _draw(self) -> None:
        self.delete("all")
        w, h = self._pw, self._ph
        paint_gradient(self, w, h, self._colors())
        carve_corners(self, w, h, self._radius, self.page)
        fg = self._fg if self._enabled else FAINT
        if self._align == "left":
            self.create_text(
                self._pad, h // 2, text=self._text, fill=fg, font=self._font, anchor="w"
            )
            if self._suffix:
                self.create_text(
                    w - 12, h // 2, text=self._suffix, fill=fg, font=self._font, anchor="e"
                )
        else:
            label = f"{self._text} {self._suffix}".strip() if self._suffix else self._text
            self.create_text(w // 2, h // 2, text=label, fill=fg, font=self._font)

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
            suffix="▾",
        )
        self._sync()

    # -- display

    def _ellipsize(self, text: str) -> str:
        budget = self._pw - 2 * self._pad - 22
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
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=INK2,
            fg=PAPER,
            activebackground=ACCENT,
            activeforeground="#ffffff",
            bd=0,
            relief="flat",
            activeborderwidth=0,
            font=("Segoe UI", 10),
        )
        for i, value in enumerate(self._values):
            mark = "●  " if i == self._index else "    "
            menu.add_command(label=mark + value, command=lambda i=i: self._pick(i))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self._ph + 4)
        finally:
            menu.grab_release()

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
        self.create_polygon(
            round_points(x0 - 4, cy - 3, x1 + 4, cy + 3, 3),
            fill=INK3, outline=INK3, smooth=True,
        )
        t = (self._value - self.lo) / max(1, self.hi - self.lo)
        kx = x0 + (x1 - x0) * t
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
GRID_DEFAULT = GRID_COLORS[0][1]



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
        radius = self.HALO / 2
        for i in range(self.RINGS):
            r = radius * (1 - i / self.RINGS)
            # radial-gradient(.15 -> transparent at 70%), lifted a little:
            # the reference paints its canvas at 0.3 opacity over a lighter
            # page, and at 0.15 on this near-black one the halo disappears.
            k = max(0.0, 1 - (r / radius) / 0.7)
            col = mix(self.page, self.color, 0.21 * k)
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
        cell = (x // self.cell, y // self.cell)
        if cell == self._at:
            return
        self._at = cell
        cx, cy = cell[0] * self.cell, cell[1] * self.cell
        self.coords(self._cell_item, cx, cy, cx + self.cell, cy + self.cell)
        self._flash_around(int(cell[0]), int(cell[1]))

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
