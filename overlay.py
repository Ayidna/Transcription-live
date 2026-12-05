"""Subtitle overlay: a frameless rounded strip pinned above every window.

A viewer who does not understand the lecture is watching the video, not this
app's window. So the live text is mirrored into a borderless always-on-top
strip sitting over the picture, the way film subtitles do.

The strip shows two slots: a small dim one on top, a large bright one below.
What goes in each depends on the mode — original only, French only, or both,
with either one promoted to the large slot.

The rounded corners are real: the window is keyed on a colour that Windows
renders fully transparent (`-transparentcolor`), so what is carved out of the
panel shows the video behind it rather than a grey square. Elsewhere the key
colour is never transparent and the strip simply stays rectangular.

Drag the middle to move it, drag its edges to resize it the way a window
resizes: the sides set the width, the top and bottom edges scale the text.
Right-click for the menu, Ctrl+wheel to resize the text.
"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont

import translate
import widgets as w
from streaming import CJK, separator

# Chroma key: a colour no subtitle will ever contain.
KEY = "#ff00fe"

MODES = [("Transcription", "orig"), ("Traduction", "trad"), ("Les deux", "both")]
PRIMARIES = [("Traduction", "trad"), ("Transcription", "orig")]


class SubtitleOverlay(tk.Toplevel):
    """Rounded subtitle strip, configurable from `SettingsWindow`."""

    # Beyond this the strip would outgrow its box, so the head is dropped: a
    # live viewer reads the end of a sentence, never its beginning. Chinese and
    # Japanese glyphs are twice as wide, hence half the budget.
    MAX_CHARS = 170
    MAX_CHARS_CJK = 80
    RADIUS = 22
    INSET = 20
    PADX = 10
    # How close to an edge the pointer must be to grab it instead of the strip.
    EDGE = 11
    MIN_WIDTH = 280

    def __init__(self, master: tk.Misc, on_close=None, **settings) -> None:
        super().__init__(master)
        self.on_close = on_close
        self.on_settings = None  # set by the app: opens the settings window
        self.on_change = None  # set by the settings window: resync its sliders

        # -- settings
        # Defaults picked by using the strip, not by taste: small type on a
        # narrow, see-through band sits over a film without covering it.
        self.font_size: int = settings.get("font_size", 12)
        self.width_pct: int = settings.get("width_pct", 42)
        self.opacity: int = settings.get("opacity", 70)
        self.mode: str = settings.get("mode", "orig")
        self.primary: str = settings.get("primary", "trad")
        self.show_prev: bool = settings.get("show_prev", True)
        self.max_lines: int = settings.get("max_lines", 2)
        self.anchor: str = settings.get("anchor", "bottom")

        # -- content
        self._committed = ""
        self._pending = ""
        self._prev_orig = ""
        self._trad = ""
        self._prev_trad = ""
        # The translation of the sentence still being spoken: what two drafts
        # agreed on, and what is still moving.
        self._trad_live = ("", "")

        self._drag = (0, 0)
        self._grip = ""  # which edge is being dragged, "" while moving
        self._origin = (0, 0, 0, 0)
        self._origin_font = self.font_size
        self._sizing = False
        # Own the width: winfo_width() lags a geometry() call by one idle
        # cycle, and writing that stale value back pins the strip to it.
        self._width = 0
        # Height may only grow while a sentence is being spoken; a strip that
        # shrinks back on every word is unreadable.
        self._floor = 0

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._keyed = True
        try:
            self.attributes("-transparentcolor", KEY)
        except tk.TclError:
            self._keyed = False  # not Windows: keep the strip rectangular
        page = KEY if self._keyed else w.INK
        self.configure(bg=page)
        self._apply_opacity()

        self.cv = tk.Canvas(self, bg=page, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)

        self.txt = tk.Text(
            self.cv,
            bg=w.INK,
            fg=w.PAPER,
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            padx=self.PADX,
            pady=0,
            state="disabled",
            cursor="fleur",
            spacing1=1,
            spacing3=4,
            takefocus=0,
        )
        self._win = self.cv.create_window(0, 0, anchor="nw", window=self.txt)

        self.menu = tk.Menu(
            self,
            tearoff=0,
            bg=w.INK2,
            fg=w.PAPER,
            bd=0,
            relief="flat",
            activeborderwidth=0,
            activebackground=w.ACCENT,
            activeforeground="#ffffff",
            font=("Segoe UI", 10),
        )
        self.menu.add_command(label="Réglages des sous-titres…", command=self._settings)
        self.menu.add_separator()
        self.menu.add_command(
            label="Bords gauche/droit : largeur · haut/bas : taille",
            state="disabled",
        )
        self.menu.add_separator()
        self.menu.add_command(label="Texte plus grand", command=lambda: self.zoom(3))
        self.menu.add_command(label="Texte plus petit", command=lambda: self.zoom(-3))
        self.menu.add_command(label="Replacer", command=self.place_default)
        self.menu.add_separator()
        self.menu.add_command(label="Fermer les sous-titres", command=self.close)

        for widget in (self, self.cv, self.txt):
            widget.bind("<Button-1>", self._grab)
            widget.bind("<B1-Motion>", self._move)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", self._popup)
            widget.bind("<Control-MouseWheel>", self._wheel)
            widget.bind("<Motion>", self._hover)
        self.cv.bind("<Configure>", self._paint)

        self._apply_font()
        self.place_default()
        self._render()

    # ------------------------------------------------------------- settings

    def settings(self) -> dict:
        return {
            "font_size": self.font_size,
            "width_pct": self.width_pct,
            "opacity": self.opacity,
            "mode": self.mode,
            "primary": self.primary,
            "show_prev": self.show_prev,
            "max_lines": self.max_lines,
            "anchor": self.anchor,
        }

    def apply(self, **changes) -> None:
        """Set any subset of the settings and redraw once."""
        resize = False
        for key, value in changes.items():
            if not hasattr(self, key) or getattr(self, key) == value:
                continue
            setattr(self, key, value)
            resize = True
            if key == "opacity":
                self._apply_opacity()
            elif key == "font_size":
                self._apply_font()
        if resize:
            self._floor = 0
            if "width_pct" in changes or "anchor" in changes:
                self.place_default()
            self._render()
            self._notify()

    def _apply_opacity(self) -> None:
        self.attributes("-alpha", max(0.25, min(1.0, self.opacity / 100)))

    def _settings(self) -> None:
        if self.on_settings is not None:
            self.on_settings()

    # ------------------------------------------------------------- geometry

    def place_default(self) -> None:
        """Centred, against the edge the user picked, clear of the taskbar."""
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self._width = max(360, int(sw * self.width_pct / 100))
        height = self._needed_height(self._width)
        y = int(sh * 0.04) if self.anchor == "top" else int(sh * 0.82) - height
        self.geometry(f"{self._width}x{height}+{(sw - self._width) // 2}+{max(0, y)}")
        self.update_idletasks()
        self._floor = 0

    # -- mouse resizing: the strip behaves like a window, not like a dialog

    CURSORS = {
        "": "fleur",
        "w": "sb_h_double_arrow",
        "e": "sb_h_double_arrow",
        "n": "sb_v_double_arrow",
        "s": "sb_v_double_arrow",
        "nw": "size_nw_se",
        "se": "size_nw_se",
        "ne": "size_ne_sw",
        "sw": "size_ne_sw",
    }

    def _zone(self, ev: tk.Event) -> str:
        """Which edge the pointer is on, as a compass string ("" = middle).

        Measured from the window's own origin, not from `ev.x`: the event may
        come from the canvas or from the text widget, which have different
        origins, and an edge must mean the same thing whichever one reports it.
        """
        x = ev.x_root - self.winfo_rootx()
        y = ev.y_root - self.winfo_rooty()
        width, height = self.winfo_width(), self.winfo_height()
        vert = "n" if y < self.EDGE else ("s" if y > height - self.EDGE else "")
        horiz = "w" if x < self.EDGE else ("e" if x > width - self.EDGE else "")
        return vert + horiz

    def _hover(self, ev: tk.Event) -> None:
        cursor = self.CURSORS.get(self._zone(ev), "fleur")
        try:
            self.txt.configure(cursor=cursor)
            self.cv.configure(cursor=cursor)
        except tk.TclError:  # a cursor name this platform does not know
            pass

    def _grab(self, ev: tk.Event) -> None:
        self._grip = self._zone(ev)
        self._drag = (ev.x_root, ev.y_root)
        self._origin = (
            self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height()
        )
        self._origin_font = self.font_size

    def _move(self, ev: tk.Event) -> None:
        x0, y0, w0, h0 = self._origin
        dx, dy = ev.x_root - self._drag[0], ev.y_root - self._drag[1]
        if not self._grip:
            self.geometry(f"+{x0 + dx}+{y0 + dy}")
            return
        x, width = x0, w0
        if "e" in self._grip:
            width = max(self.MIN_WIDTH, w0 + dx)
        elif "w" in self._grip:
            width = max(self.MIN_WIDTH, w0 - dx)
            x = x0 + (w0 - width)
        if "n" in self._grip or "s" in self._grip:
            # The height belongs to the text, so dragging it vertically scales
            # the text instead — which is what one actually wants from a
            # subtitle one is pulling bigger.
            grow = dy if "s" in self._grip else -dy
            self._set_font(round(self._origin_font * (h0 + grow) / max(1, h0)))
        self._width = int(width)
        self.width_pct = max(20, min(100, round(width * 100 / self.winfo_screenwidth())))
        self._floor = 0
        self.geometry(f"{self._width}x{self.winfo_height()}+{x}+{y0}")
        self._render()
        self._notify()

    def _release(self, _ev: tk.Event) -> None:
        self._grip = ""

    def _set_font(self, size: int) -> None:
        size = max(14, min(56, int(size)))
        if size != self.font_size:
            self.font_size = size
            self._apply_font()

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _popup(self, ev: tk.Event) -> None:
        try:
            self.menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            self.menu.grab_release()

    def _wheel(self, ev: tk.Event) -> None:
        self.zoom(3 if ev.delta > 0 else -3)

    def zoom(self, delta: int) -> None:
        self.apply(font_size=max(14, min(56, self.font_size + delta)))

    def _text_left(self) -> int:
        return 13 + 16  # accent bar, then its gap

    def _usable_width(self, window_width: int | None = None) -> int:
        width = window_width or self._width or self.winfo_width() or 900
        return max(80, width - self._text_left() - self.INSET - 2 * self.PADX)

    def _rows(self, text: str, font: tkfont.Font, usable: int) -> int:
        """Display lines a string takes. Tk cannot be asked: `count -ypixels`
        is clamped to the widget's current height, which is the very thing
        being computed, so it always answers "one line"."""
        if not text:
            return 0
        return max(1, math.ceil(font.measure(text) / usable))

    def _needed_height(self, window_width: int | None = None) -> int:
        usable = self._usable_width(window_width)
        small, big = self._slots()
        # spacing1 + spacing3 is 5, but Tk also leaves room for descenders that
        # `linespace` under-reports in bold: too tight and the last line is
        # sliced in half.
        line_small = self._f_prev.metrics("linespace") + 8
        line_big = self._f_now.metrics("linespace") + 8
        line_pin = self._f_pin.metrics("linespace") + 6
        total = 0
        text = "".join(part for part, _ in small)
        if text:
            total += min(self._rows(text, self._f_prev, usable), 2) * line_small
        sound = self._sound(big)
        if sound:
            total += min(self._rows(sound, self._f_pin, usable), 2) * line_pin
        text = "".join(part for part, _ in big)
        if text:
            total += min(self._rows(text, self._f_now, usable), self.max_lines) * line_big
        total = max(line_big, total)
        return int(total) + 2 * self.INSET + 8

    def _resize(self) -> None:
        """Shrink-wrap the strip, keeping its bottom edge put.

        A fixed box leaves a dead black band under a one-line subtitle, which is
        exactly the part of the picture the viewer wants to see. The floor keeps
        it from shrinking back mid-sentence, which would make it flicker.
        """
        if self._sizing or not self.winfo_exists():
            return
        self._sizing = True
        try:
            want = self._needed_height()
            self._floor = max(self._floor, want)
            want = self._floor
            height = self.winfo_height()
            if abs(want - height) > 3:
                bottom = self.winfo_y() + height
                width = self._width or self.winfo_width()
                top = bottom - want if self.anchor != "top" else self.winfo_y()
                self.geometry(f"{width}x{want}+{self.winfo_x()}+{max(0, top)}")
        finally:
            self._sizing = False

    # ---------------------------------------------------------------- paint

    def _paint(self, ev: tk.Event | None = None) -> None:
        """Rounded panel, plus the stylesheet's gradient accent bar."""
        width = ev.width if ev is not None else self.cv.winfo_width()
        height = ev.height if ev is not None else self.cv.winfo_height()
        self.cv.delete("panel")
        self.cv.create_polygon(
            w.round_points(0, 0, width, height, self.RADIUS),
            fill=w.INK,
            outline=w.INK,
            smooth=True,
            splinesteps=18,
            tags="panel",
        )
        bar_x, bar_top, bar_bottom = 13, self.INSET, height - self.INSET
        steps = 14
        for i in range(steps):
            y0 = bar_top + (bar_bottom - bar_top) * i / steps
            y1 = bar_top + (bar_bottom - bar_top) * (i + 1) / steps + 1
            col = w.mix(w.ACC1, w.ACC3, i / (steps - 1))
            self.cv.create_rectangle(
                bar_x, y0, bar_x + 4, y1, fill=col, outline=col, tags="panel"
            )
        self.cv.tag_lower("panel")
        left = self._text_left()
        self.cv.coords(self._win, left, self.INSET)
        self.cv.itemconfigure(
            self._win,
            width=max(50, width - left - self.INSET),
            height=max(20, height - 2 * self.INSET),
        )

    def _apply_font(self) -> None:
        size = self.font_size
        self._f_now = tkfont.Font(font=("Segoe UI", size, "bold"))
        self._f_prev = tkfont.Font(font=("Segoe UI", max(11, int(size * 0.62))))
        self._f_pin = tkfont.Font(font=("Segoe UI", max(8, int(size * 0.5))))
        self.txt.configure(font=self._f_now)
        self.txt.tag_configure("pin", foreground=w.ACCENT, font=self._f_pin)
        self.txt.tag_configure("prev", foreground=w.SOFT, font=self._f_prev)
        self.txt.tag_configure("prev_pend", foreground=w.FAINT, font=self._f_prev)
        self.txt.tag_configure("now", foreground=w.PAPER, font=self._f_now)
        self.txt.tag_configure("pend", foreground=w.SOFT, font=self._f_now)

    # --------------------------------------------------------------- content

    def _budget(self, text: str) -> int:
        return self.MAX_CHARS_CJK if CJK.search(text) else self.MAX_CHARS

    @staticmethod
    def _tail(text: str, budget: int) -> str:
        """Keep the last `budget` characters, cut at a word boundary."""
        if len(text) <= budget:
            return text
        cut = text[-budget:]
        if CJK.search(cut):
            return "… " + cut
        space = cut.find(" ")
        return "… " + (cut[space + 1 :] if 0 <= space < 40 else cut)

    def _live(self, big: bool) -> list[tuple[str, str]]:
        """The sentence being spoken, split into settled and provisional."""
        committed = self._tail(self._committed, self._budget(self._committed))
        parts = []
        if committed:
            parts.append((committed, "now" if big else "prev"))
        if self._pending:
            # The typewriter already hands over the separator with the tail;
            # adding another one here would open a double space.
            glue = (
                ""
                if self._pending[:1].isspace()
                else separator(committed, self._pending)
            )
            parts.append((glue + self._pending, "pend" if big else "prev_pend"))
        return parts

    def _plain(self, text: str, big: bool) -> list[tuple[str, str]]:
        text = self._tail(text, self._budget(text)) if text else ""
        return [(text, "now" if big else "prev")] if text else []

    def _trad_parts(self, big: bool) -> list[tuple[str, str]]:
        """The translation slot.

        While the sentence is being spoken this is the draft, settled part
        bright and moving tail dimmed; once the sentence has landed it is the
        definitive translation.
        """
        stable, tail = self._trad_live
        if not (stable or tail):
            return self._plain(self._trad, big)
        parts = []
        cut = self._tail(stable, self._budget(stable)) if stable else ""
        if cut:
            parts.append((cut, "now" if big else "prev"))
        if tail:
            glue = "" if (not cut or tail[:1].isspace()) else " "
            parts.append((glue + tail, "pend" if big else "prev_pend"))
        return parts

    @staticmethod
    def _sound(parts: list[tuple[str, str]]) -> str:
        """Pinyin for a slot, on its own small line above it.

        True ruby — one syllable over each character — is out of reach here:
        a Tk text widget has no such layout, and the line wraps anyway.
        """
        return translate.pinyin("".join(text for text, _tag in parts))

    def _slots(self) -> tuple[list, list]:
        """(small upper slot, large lower slot), each a list of (text, tag)."""
        if self.mode == "trad":
            small = self._plain(self._prev_trad, False) if self.show_prev else []
            return small, self._trad_parts(True)
        if self.mode == "both":
            if self.primary == "orig":
                return self._trad_parts(False), self._live(True)
            return self._live(False), self._trad_parts(True)
        small = self._plain(self._prev_orig, False) if self.show_prev else []
        return small, self._live(True)

    # ------------------------------------------------------------ feeding

    def update_text(self, committed: str, pending: str) -> None:
        self._committed = committed
        self._pending = pending
        self._render()

    def update_translation(self, stable: str, tail: str) -> None:
        """The translation in progress, from the live translator."""
        self._trad_live = (stable, tail)
        self._render()

    def commit_sentence(self, original: str, translation: str = "") -> None:
        """Sentence over: it moves to the faint slot and the strip clears."""
        self._prev_orig = original.strip()
        self._committed = ""
        self._pending = ""
        self._trad_live = ("", "")
        if translation:
            self._prev_trad = self._trad
            self._trad = translation.strip()
        self._floor = 0  # the strip may shrink again now
        self._render()

    # Kept so the live test can freeze a line without a translation.
    def freeze(self, text: str) -> None:
        self.commit_sentence(text)

    def _render(self) -> None:
        small, big = self._slots()
        whole = "".join(p for p, _ in small) + "".join(p for p, _ in big)
        # Tk's word wrap only breaks at spaces, and Chinese and Japanese have
        # none: without char wrapping the line runs straight off the strip.
        self.txt.configure(wrap="char" if CJK.search(whole) else "word")
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if small:
            for text, tag in small:
                self.txt.insert("end", text, tag)
            self.txt.insert("end", "\n")
        if big:
            sound = self._sound(big)
            if sound:
                self.txt.insert("end", sound + "\n", "pin")
            for text, tag in big:
                self.txt.insert("end", text, tag)
        if not whole:
            self.txt.insert("end", "en écoute…", "prev")
        self.txt.configure(state="disabled")
        self._resize()
        self.txt.yview_moveto(0.0)

    # ----------------------------------------------------------------- close

    def close(self) -> None:
        callback, self.on_close = self.on_close, None
        self.on_change = None
        try:
            self.destroy()
        finally:
            if callback is not None:
                callback()


class SettingsWindow(tk.Toplevel):
    """Live controls for the strip: every change applies as you drag."""

    def __init__(self, master: tk.Misc, strip: SubtitleOverlay, on_close=None) -> None:
        super().__init__(master)
        self.strip = strip
        self.on_close = on_close
        self.title("Réglages des sous-titres")
        w.apply_icon(self)
        w.dress_titlebar(self)
        self.configure(bg=w.PAGE)
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.close)

        body = tk.Frame(self, bg=w.PAGE)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        w.caption(body, "contenu du bandeau").pack(anchor="w")
        self.seg_mode = w.Segmented(
            body, MODES, strip.mode, page=w.PAGE, command=self._set_mode
        )
        self.seg_mode.pack(anchor="w", pady=(6, 14))

        w.caption(body, "en gros, sur la ligne du bas").pack(anchor="w")
        self.seg_primary = w.Segmented(
            body, PRIMARIES, strip.primary, page=w.PAGE, command=self._set_primary
        )
        self.seg_primary.pack(anchor="w", pady=(6, 4))
        self.lbl_primary = tk.Label(
            body,
            text="",
            bg=w.PAGE,
            fg=w.FAINT,
            font=("Segoe UI", 8),
            wraplength=430,
            justify="left",
        )
        self.lbl_primary.pack(anchor="w", pady=(0, 12))

        self.sliders: dict[str, w.Slider] = {}
        grid = tk.Frame(body, bg=w.PAGE)
        grid.pack(anchor="w", pady=(0, 6))
        self._slider(grid, 0, "Taille du texte", 14, 56, strip.font_size, "font_size", " px")
        self._slider(grid, 1, "Largeur", 20, 100, strip.width_pct, "width_pct", " %")
        self._slider(grid, 2, "Opacité", 30, 100, strip.opacity, "opacity", " %")
        self._slider(grid, 3, "Lignes max", 1, 4, strip.max_lines, "max_lines")

        # Writing speed belongs to the app, not to the strip: it paces both the
        # window panes and the subtitles from the same typewriter.
        app = master
        if hasattr(app, "set_type_speed"):
            tk.Label(
                grid, text="Vitesse d'écriture", bg=w.PAGE, fg=w.SOFT,
                font=("Segoe UI", 9),
            ).grid(row=4, column=0, sticky="w", pady=3)
            self.sl_speed = w.Slider(
                grid, page=w.PAGE, from_=1, to=10,
                value=getattr(app, "type_speed", 5),
                command=app.set_type_speed,
            )
            self.sl_speed.grid(row=4, column=1, sticky="w", padx=(16, 0))

        w.caption(body, "position").pack(anchor="w", pady=(10, 0))
        self.seg_anchor = w.Segmented(
            body,
            [("En bas", "bottom"), ("En haut", "top")],
            strip.anchor,
            page=w.PAGE,
            command=lambda v: strip.apply(anchor=v),
        )
        self.seg_anchor.pack(anchor="w", pady=(6, 12))

        row = tk.Frame(body, bg=w.PAGE)
        row.pack(fill="x", pady=(4, 0))
        self.var_prev = tk.BooleanVar(value=strip.show_prev)
        w.Toggle(
            row,
            "Phrase précédente",
            self.var_prev,
            page=w.PAGE,
            command=lambda: strip.apply(show_prev=self.var_prev.get()),
        ).pack(side="left")
        w.Pill(
            row, "Replacer", strip.place_default, page=w.PAGE, fill=w.INK2,
            fg=w.SOFT, height=32, font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(8, 0))
        w.Pill(
            row, "Fermer", self.close, page=w.PAGE, grad=w.GRAD, fg="#ffffff",
            height=32, font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        self._sync()
        # Dragging the strip's edges changes the same numbers these sliders
        # show, so the strip tells us whenever it moves.
        strip.on_change = self._refresh
        self.update_idletasks()
        self.geometry(
            f"+{master.winfo_rootx() + 60}+{master.winfo_rooty() + 120}"
        )

    def _refresh(self) -> None:
        """Pull the strip's current numbers back into the controls."""
        if not self.winfo_exists():
            return
        for key, scale in self.sliders.items():
            scale.set(getattr(self.strip, key))
        self.seg_mode.set(self.strip.mode)
        self.seg_primary.set(self.strip.primary)
        self.seg_anchor.set(self.strip.anchor)
        self._sync()

    def _slider(self, parent, row, label, lo, hi, value, key, suffix="") -> None:
        tk.Label(
            parent, text=label, bg=w.PAGE, fg=w.SOFT, font=("Segoe UI", 9)
        ).grid(row=row, column=0, sticky="w", pady=3)
        scale = w.Slider(
            parent,
            page=w.PAGE,
            from_=lo,
            to=hi,
            value=value,
            suffix=suffix,
            command=lambda v, k=key: self.strip.apply(**{k: v}),
        )
        scale.grid(row=row, column=1, sticky="w", padx=(16, 0))
        self.sliders[key] = scale

    def _set_mode(self, mode: str) -> None:
        self.strip.apply(mode=mode)
        self._sync()

    def _set_primary(self, primary: str) -> None:
        self.strip.apply(primary=primary)
        self._sync()

    def _sync(self) -> None:
        both = self.strip.mode == "both"
        self.seg_primary.set_enabled(both)
        if both:
            other = "transcription" if self.strip.primary == "trad" else "traduction"
            big = "traduction" if self.strip.primary == "trad" else "transcription"
            self.lbl_primary.configure(
                text=f"{big.capitalize()} en gros en bas, {other} en petit au-dessus."
            )
        else:
            self.lbl_primary.configure(
                text="Disponible seulement en mode « Les deux »."
            )

    def close(self) -> None:
        callback, self.on_close = self.on_close, None
        if getattr(self.strip, "on_change", None) is self._refresh:
            self.strip.on_change = None
        try:
            self.destroy()
        finally:
            if callback is not None:
                callback()
