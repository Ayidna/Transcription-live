"""cours-live — transcription et traduction en direct de cours (en/zh/ja -> fr).

Lancement :  python app.py
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from tkinter import ttk
from tkinter import font as tkfont

import archive
import audio
import lyrics as lyr
import translate
import widgets as w

APP_DIR = os.path.dirname(os.path.abspath(__file__))

# The programme is named after the folder it sits in. A stable copy and a
# beta copy live side by side on this desktop, and the only reliable way to
# tell at a glance which one is running -- in the taskbar, in the title bar,
# and in the name of the .exe -- is to let the folder say it. Nothing is
# hardcoded, so the two copies never disagree and a merge never conflicts.
APP_NAME = os.path.basename(APP_DIR) or "cours-live"


def _settle_gc() -> None:
    """Take the loaded models out of the garbage collector's reach.

    Everything alive once Whisper and NLLB are in memory is permanent: the
    weights, the tokenizers, the imported modules. Python's collector still
    walks all of it on every full (generation 2) pass, and measured here that
    pass costs **38 ms** with ~192 000 objects tracked -- a hiccup landing in
    the middle of a sentence for no benefit at all, since none of those
    objects will ever be freed.

    `gc.freeze()` moves them to a permanent area the collector skips.
    Measured after the call: **0,00 ms**. Generations 0 and 1, which run far
    more often, already cost nothing either way.

    This is the only latency Python itself was costing us: the decoding is
    97 % C++ (CTranslate2), and the audio callback uses 0,9 % of its budget.
    """
    import gc

    try:
        gc.freeze()
    except Exception:
        pass


def _own_taskbar_identity() -> None:
    """Tell Windows this is its own program, not whatever launched it.

    Without an explicit AppUserModelID the shell files the window under the
    host executable and shows *its* icon in the taskbar -- here pythonw.exe,
    which is why a Python icon kept turning up next to the window whatever
    icon the window itself carried. Checked on this machine: the process had
    no identity set (hr 0x80004005) until this call.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        # One identity per copy, so Windows files the stable and the beta
        # windows under separate taskbar buttons instead of stacking them.
        ident = APP_NAME.replace(" ", "-").replace(".", "-")
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "cours-live.%s" % ident
        )
    except Exception:
        pass


_own_taskbar_identity()
SESSIONS_DIR = os.path.join(APP_DIR, "sessions")
# One term a line, read at start and written on every save. A plain text file
# rather than a settings format: the point is that a cast list can be pasted
# into it, and that it can be edited in Notepad without opening the app.
GLOSSARY_PATH = os.path.join(APP_DIR, "glossaire.txt")


def read_glossary() -> str:
    """The saved glossary, or "" when there is none."""
    try:
        with open(GLOSSARY_PATH, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def write_glossary(text: str) -> None:
    try:
        with open(GLOSSARY_PATH, "w", encoding="utf-8") as f:
            print(text.strip(), file=f)
    except Exception:
        pass


# Everything the user tunes, so the app reopens the way it was left: window,
# text size, colour, source, languages, model, the subtitle strip. One file per
# copy of the app, like the glossary, so the stable and research copies keep
# their own.
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")


def read_settings() -> dict:
    """The saved settings, or {} when there are none or they cannot be read."""
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_settings(data: dict) -> None:
    # Written beside and renamed over it: a crash mid-write cannot leave half
    # a file that would then reset everything at the next start.
    tmp = SETTINGS_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except Exception:
        pass


def on_screen(geometry: str) -> bool:
    """Whether a saved "WxH+X+Y" still lands on a monitor.

    A window saved on a second screen that has since been unplugged would
    otherwise reopen out of reach. The test is the caption's left end, the
    part that has to be visible for the window to be dragged back.
    """
    import re

    m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", geometry or "")
    if not m:
        return False
    x, y = int(m.group(3)), int(m.group(4))
    try:
        import ctypes

        metric = ctypes.windll.user32.GetSystemMetrics
        vx, vy, vw, vh = metric(76), metric(77), metric(78), metric(79)
    except Exception:
        return True
    return vx <= x + 60 <= vx + vw and vy <= y + 10 <= vy + vh


def as_hotwords(text: str) -> str:
    """Fold the text area into the single line Whisper wants.

    Line breaks, commas and semicolons all read as separators, so a pasted
    cast list works whatever shape it arrives in.
    """
    terms = []
    for line in (text or "").splitlines():
        for part in line.replace(";", ",").split(","):
            part = part.strip()
            if part:
                terms.append(part)
    return ", ".join(terms)

# Ordered best-first: turbo decodes ~8x faster than large-v3, which is what
# makes word-by-word streaming keep up with speech.
# Starting a session no longer writes audio.wav beside the transcript:
# transcribing is not a reason to keep a recording of a lecture, a film or a
# conversation on disk. `audio.Recorder` already treats wav_path=None as "do
# not record", so flipping this back is all it takes to get the audio again.
RECORD_AUDIO = False

MODELS = ["large-v3-turbo", "distil-large-v3", "large-v3", "medium", "small"]
# Fast enough to re-decode the running sentence several times per second.
LIVE_READY = {"large-v3-turbo", "turbo", "distil-large-v3", "distil-large-v3.5", "small"}
LANG_CHOICES = [
    ("Anglais", "en"),
    ("Chinois", "zh"),
    ("Japonais", "ja"),
    ("Auto (en/zh/ja)", "auto"),
]


@dataclass
class Line:
    seq: int
    t_start: float
    original: str
    translation: str
    lang: str
    latency: float
    # Set once the translation has landed (or timed out): the line is then
    # written to the .md and never touched again.
    done: bool = False


class App(tk.Tk):
    # How often the sentence in progress is re-decoded.
    STEP_S = 0.65
    # Tk marks in the translation pane: the start of the sentence's block, and
    # the point the draft is rewritten from.
    FR_BLOCK = "frblock"
    FR_LIVE = "frlive"

    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} — transcription & traduction en direct")
        self._wear_icon()
        # Windows paints the caption white by default, which was the loudest
        # thing on screen. Recolouring the real caption keeps snapping,
        # resizing and the taskbar preview, unlike a hand-drawn one.
        w.dress_titlebar(self)
        self.geometry("1140x760")
        # Low enough to park the window in a corner next to the video.
        self.minsize(340, 220)
        self.configure(bg=w.PAGE)

        self.devices: list[audio.Device] = []
        self.recorder: audio.Recorder | None = None
        self.transcriber = None
        self.translator = None
        self.loaded_model: str | None = None
        # Loading Whisper takes seconds, and until now it happened inside the
        # first Démarrer: the user pressed start and waited, every time. The
        # model can be fetched beforehand instead; the lock keeps a preload
        # and a start from loading the same weights twice at once.
        self.model_lock = threading.Lock()
        self.model_load_s: float | None = None
        self._preloading = False
        self.running = False
        self.want_translate = False
        self.overlay = None
        self.settings_win = None
        self.gloss_win = None
        self.glossary = read_glossary()
        self.overlay_settings: dict = {}
        self._device_picked = False
        self._was_archive = False
        self._live_anchor: str | None = None
        self._live_anchor_fr: str | None = None
        self._fr_block: str | None = None
        self._live_t0 = 0.0
        self._seq = 0
        self.live_tr = None
        self._awaiting: Line | None = None
        self._live_orig = ("", "")
        self._live_trad = ("", "")
        self.grid_color = w.GRID_DEFAULT
        self.target_lang = translate.DEFAULT_TARGET
        self.translate_target = translate.DEFAULT_TARGET
        # 2 of 10: about 760 ms to clear a burst. A slow hand, chosen on
        # looking at it rather than on the clock -- the fade in `Typewriter`
        # already absorbs the burst, so the reveal is free to be unhurried.
        self.type_speed = 2
        self._last_decode = 0.0
        self.results: queue.Queue[object] = queue.Queue()
        self.lines: list[Line] = []
        self.session_dir: str | None = None
        self.md_path: str | None = None
        self.wav_path: str | None = None
        self._worker: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._font_size = 18
        # Paces the panes, the lyrics view and the subtitle strip from one
        # place — one typewriter for the original, one for the translation.
        self.typer = w.Typewriter(self, self._paint_live, speed=self.type_speed)
        self.typer_tr = w.Typewriter(self, self._paint_live_trad, speed=self.type_speed)

        self._build_ui()
        self.refresh_devices()
        self._normal_geometry = self.geometry()
        self._restore_settings(read_settings())
        self._saved_settings = self._settings_snapshot()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        # Space starts and stops, as in a media player. Bound on this window
        # only, so the glossary and the strip's settings keep their own keys.
        self.bind("<space>", self._space_toggle)
        self.after(100, self._pump)
        self.after(1500, self._autosave)

    # ---------------------------------------------------------------- UI

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        # Thin, arrow-less scrollbar: the stock one is a boxy grey slab.
        style.layout(
            "Thin.Vertical.TScrollbar",
            [
                (
                    "Vertical.Scrollbar.trough",
                    {
                        "sticky": "ns",
                        "children": [
                            ("Vertical.Scrollbar.thumb", {"expand": 1, "sticky": "nswe"})
                        ],
                    },
                )
            ],
        )
        style.configure(
            "Thin.Vertical.TScrollbar",
            troughcolor=w.INK,
            background=w.INK3,
            bordercolor=w.INK,
            arrowcolor=w.INK,
            # clam draws a bevel from these two; left at their defaults the
            # thumb reads as a white line on a dark card.
            lightcolor=w.INK3,
            darkcolor=w.INK3,
            width=7,
            relief="flat",
        )
        style.map("Thin.Vertical.TScrollbar", background=[("active", w.FAINT)])

        # The whole window is the reactive grid backdrop, and every control is
        # laid out on top of it. Nothing is packed: a packed Frame would paint
        # an opaque block over the grid, so text that should float on the grid
        # is drawn as canvas items (tagged "fg", which the backdrop keeps
        # itself under) and only the cards are real widgets.
        self.bg = w.SquareBg(self, page=w.PAGE, color=self.grid_color)
        self.bg.pack(fill="both", expand=True)
        self.bg.bind("<Configure>", lambda _e: self._layout(), add="+")

        # ---- title row
        title_font = ("Segoe UI Semibold", 15)
        # The heading was still hard-coded to the old project name, which the
        # folder rename had made wrong. It follows APP_NAME like everything
        # else that names this copy.
        self._title_w = tkfont.Font(font=title_font).measure(APP_NAME)
        self.it_title = self.bg.create_text(
            0, 0, anchor="w", text=APP_NAME, fill=w.PAPER, font=title_font,
            tags="fg",
        )
        self.it_sub = self.bg.create_text(
            0, 0, anchor="w", text="transcris ta conversation, en direct",
            fill=w.SOFT, font=("Segoe UI", 10), tags="fg",
        )
        self.it_lang = self.bg.create_text(
            0, 0, anchor="e", text="", fill=w.SOFT, font=("Segoe UI", 9), tags="fg"
        )

        # ---- controls card
        self.card = w.Panel(self.bg, page=w.PAGE, fill=w.INK, radius=18, pad=14)
        bar = self.card.inner

        col = tk.Frame(bar, bg=w.INK)
        col.pack(side="left", padx=(2, 14))
        w.caption(col, "source audio", page=w.INK).pack(anchor="w", pady=(0, 5))
        row = tk.Frame(col, bg=w.INK)
        row.pack(anchor="w")
        self.cb_device = w.Select(
            row, page=w.INK, width=320, on_change=self._device_chosen
        )
        self.cb_device.pack(side="left")
        w.Pill(
            row, "", self.refresh_devices, page=w.INK, fill=w.INK2, fg=w.SOFT,
            width=34, height=34, icon="refresh",
        ).pack(side="left", padx=(6, 0))

        col = tk.Frame(bar, bg=w.INK)
        col.pack(side="left", padx=(0, 14))
        w.caption(col, "langue parlée", page=w.INK).pack(anchor="w", pady=(0, 5))
        self.cb_lang = w.Select(
            col, page=w.INK, width=160, values=[c[0] for c in LANG_CHOICES]
        )
        self.cb_lang.current(0)
        self.cb_lang.pack(anchor="w")

        col = tk.Frame(bar, bg=w.INK)
        col.pack(side="left", padx=(0, 18))
        w.caption(col, "modèle", page=w.INK).pack(anchor="w", pady=(0, 5))
        row = tk.Frame(col, bg=w.INK)
        row.pack(anchor="w")
        self.cb_model = w.Select(row, page=w.INK, width=185,
                                 on_change=self._model_chosen)
        self.cb_model.pack(side="left")
        self.btn_preload = w.Pill(
            row, "", self.preload_model, page=w.INK, fill=w.INK2, fg=w.SOFT,
            width=34, height=34, icon="download",
        )
        self.btn_preload.pack(side="left", padx=(6, 0))
        self._fill_models()

        col = tk.Frame(bar, bg=w.INK)
        col.pack(side="left")
        tk.Label(col, text="", bg=w.INK, font=("Segoe UI", 8, "bold")).pack(
            anchor="w", pady=(0, 5)
        )
        row = tk.Frame(col, bg=w.INK)
        row.pack(anchor="w")
        self.btn_start = w.Pill(
            row, "Démarrer", self.toggle, page=w.INK, grad=w.GRAD,
            fg="#ffffff", height=36, pad=22, icon="play",
        )
        self.btn_start.pack(side="left")
        self.wave = w.Wave(row, page=w.INK, height=36)
        self.wave.pack(side="left", padx=(14, 0))

        # ---- chips, floating straight on the grid
        self.var_overlay = tk.BooleanVar(value=False)
        self.var_translate = tk.BooleanVar(value=False)
        self.var_top = tk.BooleanVar(value=False)
        self.var_anim = tk.BooleanVar(value=True)
        self.var_lyrics = tk.BooleanVar(value=False)
        self.var_archive = tk.BooleanVar(value=False)

        self.tg_overlay = w.Toggle(
            self.bg, "Sous-titres écran", self.var_overlay, page=w.PAGE,
            command=self._toggle_overlay,
        )
        self.btn_gear = w.Pill(
            self.bg, "", self.open_settings, page=w.PAGE, fill=w.INK2, fg=w.SOFT,
            width=36, height=32, icon="settings",
        )
        self.btn_gloss = w.Pill(
            self.bg, "Glossaire", self.open_glossary, page=w.PAGE, fill=w.INK2,
            fg=w.SOFT, width=86, height=32, font=("Segoe UI", 9),
        )
        self.tg_translate = w.Toggle(
            self.bg, "Traduire en", self.var_translate, page=w.PAGE,
            command=self._translate_toggled,
        )
        self.cb_target = w.Select(
            self.bg, page=w.PAGE, width=118, height=32,
            values=[t[0] for t in translate.TARGETS], on_change=self._target_chosen,
        )
        self.cb_target.current(
            next(i for i, t in enumerate(translate.TARGETS) if t[1] == self.target_lang)
        )
        # Kept, but no longer shown: the animation is permanent, so a chip
        # that is always on is a chip that only takes room. The variable is
        # still the switch the painters read.
        self.tg_anim = w.Toggle(
            self.bg, "Écriture animée", self.var_anim, page=w.PAGE,
            command=self._apply_anim,
        )
        self.tg_lyrics = w.Toggle(
            self.bg, "Vue paroles", self.var_lyrics, page=w.PAGE,
            command=self._apply_view,
        )
        self.tg_top = w.Toggle(
            self.bg, "Au premier plan", self.var_top, page=w.PAGE,
            command=self._apply_topmost,
        )
        # One dot instead of eight: the row of swatches cost a third of the
        # chip bar to offer a choice that is made once. Clicking it opens a
        # colour wheel that closes as soon as a colour is picked.
        self.sw_grid = w.ColorDot(
            self.bg, self.grid_color, page=w.PAGE,
            command=self._pick_grid_color, presets=w.GRID_COLORS,
        )
        self.btn_smaller = w.Pill(
            self.bg, "A−", lambda: self._zoom(-2), page=w.PAGE, fill=w.INK2,
            fg=w.SOFT, width=38, height=32, font=("Segoe UI", 9, "bold"),
        )
        self.btn_bigger = w.Pill(
            self.bg, "A+", lambda: self._zoom(2), page=w.PAGE, fill=w.INK2,
            fg=w.SOFT, width=38, height=32, font=("Segoe UI", 9, "bold"),
        )
        self.tg_archive = w.Toggle(
            self.bg, "Transcriptions", self.var_archive, page=w.PAGE,
            command=self._apply_view,
        )
        # Shown instead of the whole control card when the window is tiny.
        self.btn_mini = w.Pill(
            self.bg, "", self.toggle, page=w.PAGE, grad=w.GRAD, fg="#ffffff",
            width=40, height=32, icon="play",
        )
        self._chips_l = [
            self.tg_overlay, self.btn_gear, self.tg_lyrics, self.tg_archive,
            self.btn_gloss, self.tg_translate, self.cb_target, self.tg_top,
        ]
        self._chips_r = [self.sw_grid, self.btn_smaller, self.btn_bigger]
        self.cb_target.configure(state="disabled")

        # ---- transcript panes: original on the left, translation on the right
        self.cap_src = self.bg.create_text(
            0, 0, anchor="w", text="TRANSCRIPTION", fill=w.SOFT,
            font=("Segoe UI", 8, "bold"), tags="fg",
        )
        self.cap_trad = self.bg.create_text(
            0, 0, anchor="w", text="", fill=w.SOFT,
            font=("Segoe UI", 8, "bold"), tags="fg",
        )
        self.pane_src, self.txt = self._make_pane()
        self.pane_fr, self.txt_fr = self._make_pane()
        self.lyrics = lyr.LyricsView(self.bg, page=w.PAGE, size=self._font_size)
        self.transcripts = archive.ArchiveView(
            self.bg, SESSIONS_DIR, page=w.PAGE, size=self._font_size,
            on_open_folder=self.open_folder, busy_stamp=self._current_stamp,
        )
        self._apply_fonts()
        for pane in (self.txt, self.txt_fr):
            pane.tag_configure("meta", foreground=w.FAINT, font=("Consolas", 9))
            pane.tag_configure("info", foreground=w.WARN, font=("Segoe UI", 10))
            pane.tag_configure("err", foreground=w.NEG, font=("Segoe UI", 10))
        self._name_trad_pane()

        # ---- status line
        self.it_dot = self.bg.create_oval(0, 0, 0, 0, fill=w.FAINT, outline="", tags="fg")
        self.it_status = self.bg.create_text(
            0, 0, anchor="w", text="Prêt. Choisis une source, puis Démarrer (Espace).",
            fill=w.SOFT, font=("Segoe UI", 9), tags="fg",
        )
        self.it_stats = self.bg.create_text(
            0, 0, anchor="e", text="", fill=w.FAINT, font=("Consolas", 9), tags="fg"
        )

        # The A- / A+ chips are hidden in a small window, so the wheel has to
        # work too, or the text cannot be shrunk where it matters most.
        self.bind_all("<Control-MouseWheel>", self._wheel_zoom)

        self.update_idletasks()
        self._layout()

    def _make_pane(self) -> tuple[w.Panel, tk.Text]:
        """A rounded card holding one scrollable transcript."""
        panel = w.Panel(self.bg, page=w.PAGE, fill=w.INK, radius=18, pad=12)
        text = tk.Text(
            panel.inner,
            bg=w.INK,
            fg=w.PAPER,
            insertbackground=w.PAPER,
            relief="flat",
            bd=0,
            wrap="word",
            padx=14,
            pady=10,
            state="disabled",
            spacing1=3,
            spacing3=10,
            cursor="arrow",
            selectbackground=w.INK3,
            selectforeground=w.PAPER,
            highlightthickness=0,
        )
        bar = ttk.Scrollbar(
            panel.inner, command=text.yview, style="Thin.Vertical.TScrollbar"
        )
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(4, 0))
        text.pack(side="left", fill="both", expand=True)
        return panel, text

    # --------------------------------------------------------------- layout

    MARGIN = 24
    CHIP_GAP = 7

    def _row_width(self, items: list) -> int:
        if not items:
            return 0
        return sum(it.winfo_reqwidth() for it in items) + self.CHIP_GAP * (len(items) - 1)

    def _place_row(self, items: list, x: int, y: int) -> None:
        for item in items:
            item.place(x=x, y=y)
            x += item.winfo_reqwidth() + self.CHIP_GAP

    def _layout(self, _ev=None) -> None:
        """Position everything on the backdrop, at whatever size it has.

        Hand-placed rather than packed, because `place` is what leaves the grid
        showing between the cards. Below roughly 820 x 430 the window is too
        small for the control card, so it drops to a compact bar: the point of
        a small window is to park it in a corner and read it, not to configure
        a session in it.
        """
        if not self.bg.winfo_exists():
            return
        width, height = self.bg.winfo_width(), self.bg.winfo_height()
        if width <= 1 or height <= 1:
            return
        bg = self.bg
        compact = width < 820 or height < 430
        m = 10 if compact else self.MARGIN

        for item in (self.it_title, self.it_sub, self.it_lang):
            bg.itemconfigure(item, state="hidden" if compact else "normal")
        status_h = 0 if height < 340 else 26
        for item in (self.it_dot, self.it_status, self.it_stats):
            bg.itemconfigure(item, state="hidden" if not status_h else "normal")

        if compact:
            self.card.place_forget()
            row = [self.btn_mini, self.tg_overlay, self.tg_lyrics,
                   self.tg_archive, self.btn_gear]
            while len(row) > 1 and self._row_width(row) > width - 2 * m:
                row.pop(-2)  # the gear is the last thing to go
            for chip in self._chips_l + self._chips_r:
                if chip not in row:
                    chip.place_forget()
            self._place_row(row, m, 8)
            content_y = 48
        else:
            self.btn_mini.place_forget()
            bg.coords(self.it_title, m, 30)
            bg.coords(self.it_sub, m + self._title_w + 12, 34)
            bg.coords(self.it_lang, width - m, 32)
            card_y, card_h = 54, 86
            self.card.place(x=m, y=card_y, width=width - 2 * m, height=card_h)
            chips_y = card_y + card_h + 15
            right_w = self._row_width(self._chips_r)
            # Narrow window: the right-hand group drops onto its own line
            # rather than sliding under the chips on the left.
            wrapped = self._row_width(self._chips_l) + right_w + 56 > width - 2 * m
            self._place_row(self._chips_l, m, chips_y)
            if wrapped:
                self._place_row(self._chips_r, m, chips_y + 40)
                chips_h = 72
            else:
                self._place_row(self._chips_r, width - m - right_w, chips_y)
                chips_h = 32
            content_y = chips_y + chips_h + 22

        content_h = max(70, height - content_y - status_h - (12 if compact else 20))
        caps = not compact
        if self.var_archive.get():
            self.pane_src.place_forget()
            self.pane_fr.place_forget()
            self.lyrics.place_forget()
            caps = False
            self.transcripts.place(
                x=m, y=content_y, width=width - 2 * m, height=content_h
            )
        elif self.var_lyrics.get():
            self.pane_src.place_forget()
            self.pane_fr.place_forget()
            self.transcripts.place_forget()
            caps = False
            self.lyrics.place(x=m, y=content_y, width=width - 2 * m, height=content_h)
        else:
            self.lyrics.place_forget()
            self.transcripts.place_forget()
            self._place_panes(m, content_y, width, content_h, caps)
        if not caps:
            bg.itemconfigure(self.cap_src, state="hidden")
            bg.itemconfigure(self.cap_trad, state="hidden")

        status_y = content_y + content_h + (10 if compact else 21)
        bg.coords(self.it_dot, m + 1, status_y - 5, m + 10, status_y + 4)
        bg.coords(self.it_status, m + 18, status_y)
        bg.coords(self.it_stats, width - m, status_y)

    def _place_panes(self, m: int, top: int, width: int, height: int, caps: bool) -> None:
        """Side by side when there is room, stacked when the window is narrow."""
        bg = self.bg
        split = bool(self.var_translate.get())
        bg.itemconfigure(self.cap_src, state="normal" if caps else "hidden")
        bg.itemconfigure(
            self.cap_trad, state="normal" if (caps and split) else "hidden"
        )
        if not split:
            bg.coords(self.cap_src, m + 2, top - 11)
            self.pane_src.place(x=m, y=top, width=width - 2 * m, height=height)
            self.pane_fr.place_forget()
            return
        gap = 16 if width >= 680 else 10
        if width >= 680:
            pane_w = (width - 2 * m - gap) // 2
            bg.coords(self.cap_src, m + 2, top - 11)
            self.pane_src.place(x=m, y=top, width=pane_w, height=height)
            x2 = m + pane_w + gap
            bg.coords(self.cap_trad, x2 + 2, top - 11)
            self.pane_fr.place(x=x2, y=top, width=pane_w, height=height)
            return
        # Too narrow for two columns: one above the other.
        pane_h = (height - gap) // 2
        bg.coords(self.cap_src, m + 2, top - 11)
        self.pane_src.place(x=m, y=top, width=width - 2 * m, height=pane_h)
        y2 = top + pane_h + gap
        bg.coords(self.cap_trad, m + 2, y2 - 11)
        self.pane_fr.place(x=m, y=y2, width=width - 2 * m, height=height - pane_h - gap)

    def _apply_split(self) -> None:
        """The second pane only exists when there is a translation to put in it."""
        self._layout()

    def _apply_view(self) -> None:
        """Switch between the panes, the lyrics column and the transcripts.

        The three are exclusive, and the chips say so: turning one on turns the
        other off rather than leaving two looking selected.
        """
        if self.var_archive.get() and self.var_lyrics.get():
            # Both lit means one was just clicked: the view that was already
            # showing is the one that steps aside.
            self.var_lyrics.set(self._was_archive)
            self.var_archive.set(not self._was_archive)
        self._was_archive = bool(self.var_archive.get())
        self.tg_lyrics.refresh()
        self.tg_archive.refresh()
        self._layout()
        if self.var_archive.get():
            self.transcripts.refresh(keep=self._current_stamp())
        if self.var_lyrics.get():
            self.lyrics.clear()
            for line in self.lines[-14:]:
                self.lyrics.commit(line.original, line.translation)

    def _wear_icon(self) -> None:
        """Put the app's own icon on this window and on the ones it opens.

        Both calls are needed, and that was measured rather than guessed:
        `iconbitmap(default=...)` on its own registers the icon for windows
        opened *later* and leaves this one wearing Tk's class icon -- asked
        with WM_GETICON, the window answered 0 for all three slots -- which is
        exactly the feather the taskbar was showing. Naming the file without
        `default=` is what actually dresses this window; passing `default=`
        as well is what dresses the subtitle strip and the settings window.

        `iconphoto` is the third coat: it covers Alt-Tab and the window list
        on systems that read the WM hint rather than the Win32 icon. The image
        has to be kept alive on the instance or Tk collects it and the icon
        goes blank again.
        """
        ico = os.path.join(APP_DIR, "assets", "logo.ico")
        png = os.path.join(APP_DIR, "assets", "logo.png")
        try:
            if os.path.exists(ico):
                self.iconbitmap(ico)
                self.iconbitmap(default=ico)
        except Exception:
            pass
        try:
            if os.path.exists(png):
                self._icon_img = tk.PhotoImage(file=png)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _current_stamp(self) -> str | None:
        """The session being recorded, so the tab opens on it while a course
        is running rather than on whatever was read last."""
        if self.running and self.session_dir:
            return os.path.basename(self.session_dir)
        return None

    def show_transcripts(self) -> None:
        """Open the transcripts tab (what the folder button used to do)."""
        self.var_lyrics.set(False)
        self.var_archive.set(True)
        self._apply_view()

    def _name_trad_pane(self) -> None:
        name = translate.TARGET_NAMES.get(self.target_lang, "traduction")
        self.bg.itemconfigure(self.cap_trad, text=name.upper())

    def _draw_dot(self, color: str) -> None:
        self.bg.itemconfigure(self.it_dot, fill=color)

    def _fill_models(self) -> None:
        """Label each model with whether it is already downloaded.

        A model that is not cached blocks the first Démarrer for the length of a
        multi-gigabyte download, so make that visible and prefer a cached one.
        """
        import asr

        labels, cached_idx = [], None
        for i, size in enumerate(MODELS):
            if asr.is_cached(size):
                labels.append(f"{size}  ✓")
                if cached_idx is None:
                    cached_idx = i
            else:
                gb = asr.MODEL_SIZES.get(size, 1.0)
                labels.append(f"{size}  ⤓ {gb:.1f} Go")
        self.cb_model["values"] = labels
        self.cb_model.current(cached_idx if cached_idx is not None else 0)

    def _model_chosen(self, _index: int) -> None:
        """A different model means the measured load time no longer applies."""
        if self._selected_model() != self.loaded_model:
            self.model_load_s = None
            self.btn_preload.set_enabled(not self._preloading)

    def preload_model(self) -> None:
        """Load Whisper now, so the first Démarrer is immediate.

        Nothing else changes: `_run` reuses `self.transcriber` when it already
        holds the chosen model, which is the path a preload puts it on.
        """
        if self.running or self._preloading:
            return
        model = self._selected_model()
        if self.transcriber is not None and self.loaded_model == model:
            self.set_status(f"{model} est déjà chargé.", w.POS)
            return
        self._preloading = True
        self.btn_preload.set_enabled(False)
        self.set_status(f"Chargement de Whisper {model}…", w.WARN)
        threading.Thread(target=self._preload_worker, args=(model,),
                         daemon=True).start()

    def _preload_worker(self, model: str) -> None:
        import asr

        t0 = time.perf_counter()
        try:
            with self.model_lock:
                if self.transcriber is None or self.loaded_model != model:
                    self.transcriber = asr.Transcriber(model_size=model,
                                                       language="auto")
                    self.transcriber.context = as_hotwords(self.glossary)
                    self.loaded_model = model
            took = time.perf_counter() - t0
            self.results.put(("modelready", model, took))
        except Exception as exc:
            self.results.put(("modelfailed", str(exc)))

    def _selected_model(self) -> str:
        return self.cb_model.get().split()[0] if self.cb_model.get() else MODELS[0]

    def _apply_fonts(self) -> None:
        size = self._font_size
        for pane in (self.txt, self.txt_fr):
            pane.configure(font=("Segoe UI", size))
            pane.tag_configure("trad", foreground=w.PAPER, font=("Segoe UI", size))
            pane.tag_configure(
                "live", foreground=w.SOFT, font=("Segoe UI", size, "italic")
            )
            pane.tag_configure(
                "pin", foreground=w.ACCENT, font=("Segoe UI", max(7, int(size * 0.74)))
            )

    def _wheel_zoom(self, ev) -> None:
        self._zoom(2 if ev.delta > 0 else -2)

    def _zoom(self, delta: int) -> None:
        self._font_size = max(7, min(44, self._font_size + delta))
        self._apply_fonts()
        self.lyrics.set_size(self._font_size)
        self.transcripts.set_size(self._font_size)

    def _apply_topmost(self) -> None:
        self.attributes("-topmost", bool(self.var_top.get()))

    def _apply_anim(self) -> None:
        on = bool(self.var_anim.get())
        self.typer.set_enabled(on)
        self.typer_tr.set_enabled(on)

    def set_type_speed(self, level: int) -> None:
        """Called by the settings window's writing-speed slider."""
        self.type_speed = int(level)
        self.typer.set_speed(self.type_speed)
        self.typer_tr.set_speed(self.type_speed)

    def _pick_grid_color(self, color: str) -> None:
        self.grid_color = color
        self.bg.set_color(color)

    def _translate_toggled(self) -> None:
        on = bool(self.var_translate.get())
        self.cb_target.configure(state="readonly" if on else "disabled")
        self._apply_split()

    def _target_chosen(self, index: int) -> None:
        self.target_lang = translate.TARGETS[max(0, index)][1]
        self._name_trad_pane()

    def _device_chosen(self, _index: int) -> None:
        self._device_picked = True

    def refresh_devices(self) -> None:
        try:
            self.devices = audio.list_devices()
        except Exception as exc:
            self.devices = []
            self.set_status(f"Audio indisponible : {exc}", w.NEG)
            return
        self.cb_device["values"] = [d.label for d in self.devices]
        if self.devices and not self._device_picked:
            # Default to system sound: that is what a video or a video call plays.
            system = next((i for i, d in enumerate(self.devices) if d.loopback), 0)
            self.cb_device.current(system)

    def set_status(self, text: str, color: str = w.SOFT) -> None:
        self.bg.itemconfigure(self.it_status, text=text, fill=color)

    # ---------------------------------------------------------- overlay

    def _toggle_overlay(self) -> None:
        if self.var_overlay.get():
            if self.overlay is None:
                import overlay as ov

                self.overlay = ov.SubtitleOverlay(
                    self, on_close=self._overlay_closed, **self.overlay_settings
                )
                self.overlay.on_settings = self.open_settings
                if self.lines:
                    last = self.lines[-1]
                    self.overlay.commit_sentence(last.original, last.translation)
        elif self.overlay is not None:
            self._close_settings()
            strip, self.overlay = self.overlay, None
            # Remember how it was set up, so reopening it does not reset it.
            self.overlay_settings = strip.settings()
            strip.on_close = None
            strip.destroy()

    def _overlay_closed(self) -> None:
        """The strip closed itself from its own menu: keep the chip in step."""
        if self.overlay is not None:
            self.overlay_settings = self.overlay.settings()
        self._close_settings()
        self.overlay = None
        self.var_overlay.set(False)
        self.tg_overlay.refresh()

    def open_glossary(self) -> None:
        """A text area for the words Whisper should expect to hear.

        Whisper is biased toward these terms when it hesitates. Measured on
        a calculus sentence, the live fragments got "chain rule" right 5
        times out of 13 without a glossary and 11 out of 13 with one, and
        from 2,5 s of audio instead of 4,6 s, for +14 ms on a ~450 ms draft.
        """
        if self.gloss_win is not None:
            self.gloss_win.lift()
            return
        win = tk.Toplevel(self)
        win.configure(bg=w.PAGE)
        win.title("Glossaire")
        win.configure(bg=w.PAGE)
        win.geometry("420x440")
        win.minsize(300, 280)
        w.apply_icon(win)
        w.dress_titlebar(win)
        self.gloss_win = win

        tk.Label(
            win, bg=w.PAGE, fg=w.SOFT, justify="left", wraplength=380,
            font=w.ui_font(9),
            text="Un terme par ligne : noms de personnages, de lieux, jargon."
                 " Whisper penche vers ces mots quand il hesite. Applique"
                 " immediatement, meme en pleine session.",
        ).pack(anchor="w", padx=16, pady=(14, 8))

        box = tk.Text(
            win, bg=w.INK2, fg=w.PAPER, insertbackground=w.PAPER,
            relief="flat", padx=10, pady=8, font=w.ui_font(10),
            wrap="word", undo=True, borderwidth=0, highlightthickness=0,
        )
        box.pack(fill="both", expand=True, padx=16)
        box.insert("1.0", self.glossary)
        box.focus_set()

        note = tk.Label(win, bg=w.PAGE, fg=w.SOFT, font=w.ui_font(8), anchor="w")
        note.pack(fill="x", padx=16, pady=(6, 0))

        def apply_now(*_):
            self.glossary = box.get("1.0", "end").strip()
            write_glossary(self.glossary)
            hot = as_hotwords(self.glossary)
            if self.transcriber is not None:
                self.transcriber.context = hot
            n = len([t for t in hot.split(", ") if t])
            note.configure(
                text="aucun terme" if not n
                else "%d terme%s en service" % (n, "s" if n > 1 else "")
            )

        row = tk.Frame(win, bg=w.PAGE)
        row.pack(fill="x", padx=16, pady=12)
        w.Pill(row, "Appliquer", apply_now, page=w.PAGE, grad=w.GRAD,
               fg="#ffffff", width=104, height=32).pack(side="left")

        def closed():
            apply_now()
            self.gloss_win = None
            win.destroy()

        w.Pill(row, "Fermer", closed, page=w.PAGE, fill=w.INK2, fg=w.SOFT,
               width=84, height=32).pack(side="left", padx=(8, 0))
        apply_now()
        win.protocol("WM_DELETE_WINDOW", closed)

    def open_settings(self) -> None:
        """Settings panel for the strip; opens the strip first if it is closed."""
        if self.overlay is None:
            self.var_overlay.set(True)
            self.tg_overlay.refresh()
            self._toggle_overlay()
        if self.overlay is None:
            return
        if self.settings_win is not None:
            self.settings_win.lift()
            return
        import overlay as ov

        self.settings_win = ov.SettingsWindow(
            self, self.overlay, on_close=self._settings_closed
        )

    def _settings_closed(self) -> None:
        self.settings_win = None

    def _close_settings(self) -> None:
        if self.settings_win is not None:
            win, self.settings_win = self.settings_win, None
            win.on_close = None
            win.destroy()

    # ------------------------------------------------------------- render

    @staticmethod
    def _put(pane: tk.Text, text: str, *tags: str) -> None:
        at_bottom = pane.yview()[1] > 0.995
        pane.configure(state="normal")
        pane.insert("end", text, tags)
        pane.configure(state="disabled")
        if at_bottom:
            pane.see("end")

    def _append(self, text: str, *tags: str) -> None:
        """Status and error lines belong with the transcription."""
        self._put(self.txt, text, *tags)

    def _render_fr(self, line: Line) -> None:
        if not line.translation:
            return
        stamp = time.strftime("%M:%S", time.gmtime(max(0.0, line.t_start)))
        self._put(self.txt_fr, f"\n{stamp}\n", "meta")
        sound = translate.pinyin(line.translation)
        if sound:
            self._put(self.txt_fr, sound + "\n", "pin")
        self._put(self.txt_fr, line.translation + "\n", "trad")

    def _render_line(self, line: Line) -> None:
        stamp = time.strftime("%M:%S", time.gmtime(max(0.0, line.t_start)))
        self._put(self.txt, f"\n{stamp}  {line.lang}\n", "meta")
        sound = translate.pinyin(line.original)
        if sound:
            self._put(self.txt, sound + "\n", "pin")
        self._put(self.txt, line.original + "\n", "trad")
        self._render_fr(line)

    def _live_update(self, committed: str, pending: str, t0: float) -> None:
        """Hand the sentence in progress to the typewriter, which paints it.

        Whisper delivers a burst of several words at each decode; the
        typewriter spreads that burst over the next few hundred milliseconds,
        so the line is written rather than stamped.
        """
        import streaming

        self._live_t0 = t0
        self.typer.set_target(
            committed, pending, streaming.separator(committed, pending)
        )

    def _paint_fade(self, txt, typer, base: str, split: int) -> None:
        """Let the newest characters rise out of the background.

        Tk has no opacity on text, so the fade is done on the colour: the run
        the typewriter reports as fresh is drawn part way between the page and
        the colour it will end up with. The run is cut at `split` because the
        settled text and the provisional tail do not share that colour, and a
        single tag would have brightened one of them towards the wrong one.
        """
        span = typer.fade_span()
        if span is None:
            return
        start, end, alpha = span
        for tag, lo, hi in (
            ("fade_set", start, min(end, split)),
            ("fade_tail", max(start, split), end),
        ):
            if hi <= lo:
                continue
            base_tag = "trad" if tag == "fade_set" else "live"
            try:
                target = txt.tag_cget(base_tag, "foreground") or w.PAPER
                txt.tag_configure(tag, foreground=w.mix(w.PAGE, target, alpha))
                txt.tag_add(tag, f"{base}+{lo}c", f"{base}+{hi}c")
                txt.tag_raise(tag)
            except tk.TclError:
                return  # the line was rewritten under us; next frame will do

    def _paint_live(self, committed: str, pending: str) -> None:
        """One animation frame: rewrite the sentence in progress in place.

        Committed words are shown settled; `pending` is the provisional tail
        that Whisper may still revise, so it is dimmed. It already carries its
        own leading separator, put there by `_live_update`.
        """
        at_bottom = self.txt.yview()[1] > 0.995
        self.txt.configure(state="normal")
        if self._live_anchor is None:
            stamp = time.strftime("%M:%S", time.gmtime(max(0.0, self._live_t0)))
            self.txt.insert("end", f"\n{stamp}  ", "meta")
            self._live_anchor = self.txt.index("end-1c")
        self.txt.delete(self._live_anchor, "end")
        sound = translate.pinyin(committed + pending)
        if sound:
            self.txt.insert("end", sound + "\n", "pin")
        base = self.txt.index("end-1c")
        if committed:
            self.txt.insert("end", committed, "trad")
        if pending:
            self.txt.insert("end", pending, "live")
        self._paint_fade(self.txt, self.typer, base, len(committed))
        self.txt.configure(state="disabled")
        if at_bottom:
            self.txt.see("end")
        self._live_orig = (committed, pending)
        if self.overlay is not None:
            self.overlay.update_text(committed, pending)
        if self.var_lyrics.get():
            self.lyrics.live(committed, pending, *self._live_trad)

    def _paint_live_trad(self, stable: str, tail: str) -> None:
        """Same, for the translation of the sentence still being spoken.

        `stable` is what two successive drafts agreed on, `tail` what is still
        moving as the sentence completes.
        """
        at_bottom = self.txt_fr.yview()[1] > 0.995
        self.txt_fr.configure(state="normal")
        if self._live_anchor_fr is None:
            # Marks, not index strings. An index string is frozen: the first
            # delete through to "end" swallows the newline that ended the line
            # before it, the line the index named stops existing, Tk clamps the
            # stale index to the end of the text — and from then on the delete
            # removes nothing while the insert appends, so every frame of the
            # animation piled up on the one before it.
            self.txt_fr.mark_set(self.FR_BLOCK, "end-1c")
            self.txt_fr.mark_gravity(self.FR_BLOCK, "left")
            self._fr_block = self.FR_BLOCK
            stamp = time.strftime("%M:%S", time.gmtime(max(0.0, self._live_t0)))
            self.txt_fr.insert("end", f"\n{stamp}", "meta")
            self.txt_fr.mark_set(self.FR_LIVE, "end-1c")
            self.txt_fr.mark_gravity(self.FR_LIVE, "left")
            self._live_anchor_fr = self.FR_LIVE
        self.txt_fr.delete(self._live_anchor_fr, "end")
        # The text opens on its own line under the stamp, and that newline is
        # re-made on every pass because the delete above takes it away.
        self.txt_fr.insert("end", "\n")
        sound = translate.pinyin(stable + tail)
        if sound:
            self.txt_fr.insert("end", sound + "\n", "pin")
        base = self.txt_fr.index("end-1c")
        if stable:
            self.txt_fr.insert("end", stable, "trad")
        if tail:
            self.txt_fr.insert("end", tail, "live")
        self._paint_fade(self.txt_fr, self.typer_tr, base, len(stable))
        self.txt_fr.configure(state="disabled")
        if at_bottom:
            self.txt_fr.see("end")
        self._live_trad = (stable, tail)
        if self.overlay is not None:
            self.overlay.update_translation(stable, tail)
        if self.var_lyrics.get():
            self.lyrics.live(*self._live_orig, stable, tail)

    def _clear_live_trad(self) -> None:
        """Wipe the draft block from the translation pane."""
        self.typer_tr.clear()
        if self._fr_block is not None:
            self.txt_fr.configure(state="normal")
            self.txt_fr.delete(self._fr_block, "end")
            self.txt_fr.configure(state="disabled")
        self._fr_block = None
        self._live_anchor_fr = None
        self._live_trad = ("", "")

    def _live_finalize(self, line: Line) -> None:
        """Freeze the original. The translation lands a moment later.

        The transcription pane can settle at once — the sentence is known. The
        strip and the lyrics view cannot: their block holds both languages, and
        closing it before the translation arrives would leave the sentence
        without it for good. So they stay open until `_settle` is called.
        """
        self.typer.clear()
        self.txt.configure(state="normal")
        if self._live_anchor is not None:
            self.txt.delete(self._live_anchor, "end")
            sound = translate.pinyin(line.original)
            if sound:
                self.txt.insert("end", sound + "\n", "pin")
            self.txt.insert("end", line.original, "trad")
        self.txt.insert("end", "\n")
        self.txt.configure(state="disabled")
        self._live_anchor = None
        self.txt.see("end")
        self._live_orig = (line.original, "")
        if self.want_translate and self.live_tr is not None:
            self._awaiting = line
            if self.overlay is not None:
                self.overlay.update_text(line.original, "")
            if self.var_lyrics.get():
                self.lyrics.live(line.original, "", *self._live_trad)
            # If the translator never answers, the sentence still has to close.
            self.after(6000, lambda seq=line.seq: self._settle(seq, None))
        else:
            self._settle(line.seq, "")

    def _settle(self, seq: int, translation: str | None) -> None:
        """The sentence is complete in both languages: close its block.

        `translation=None` means the translator timed out; whatever draft is on
        screen is kept rather than blanked.
        """
        line = self._awaiting if self._awaiting is not None else None
        if line is None or line.seq != seq:
            line = next((ln for ln in reversed(self.lines) if ln.seq == seq), None)
        if line is None or line.done:
            return
        if translation is None:
            translation = " ".join(t for t in self._live_trad if t).strip()
        # An empty answer means "nothing to translate", never "throw away the
        # translation this line already has".
        line.translation = translation or line.translation
        line.done = True
        self._awaiting = None
        self._clear_live_trad()
        self._render_fr(line)
        if self.overlay is not None:
            self.overlay.commit_sentence(line.original, line.translation)
        if self.var_lyrics.get():
            self.lyrics.commit(line.original, line.translation)
        self._write_md(line)

    def _rerender(self) -> None:
        for pane in (self.txt, self.txt_fr):
            pane.configure(state="normal")
            pane.delete("1.0", "end")
            pane.configure(state="disabled")
        for line in self.lines:
            self._render_line(line)
        self.txt.see("end")
        self.txt_fr.see("end")

    # -------------------------------------------------------------- run

    def toggle(self) -> None:
        if self.running:
            self.stop()
        else:
            self.start()

    def _space_toggle(self, ev) -> str | None:
        """Space bar: start or stop, unless the space is being typed.

        The window's own binding runs after the widget's, so in the search
        box a space is inserted first and would then also stop the session.
        A field the user can type in keeps its space to itself.
        """
        widget = ev.widget
        if isinstance(widget, (tk.Entry, ttk.Entry)):
            return None
        if isinstance(widget, tk.Text) and str(widget.cget("state")) == "normal":
            return None
        self.toggle()
        return "break"

    def _selected_device(self) -> audio.Device | None:
        idx = self.cb_device.current()
        if idx < 0 or idx >= len(self.devices):
            return None
        return self.devices[idx]

    def start(self) -> None:
        dev = self._selected_device()
        if dev is None:
            w.ask(self, "Aucune source choisie",
                  "Choisis d’abord une source audio dans la liste, "
                  "puis relance.", ok="Compris", cancel=None)
            return
        stamp = datetime.now().strftime("%Y-%m-%d_%Hh%M")
        self.session_dir = os.path.join(SESSIONS_DIR, stamp)
        os.makedirs(self.session_dir, exist_ok=True)
        self.wav_path = (
            os.path.join(self.session_dir, "audio.wav") if RECORD_AUDIO else None
        )
        self.md_path = os.path.join(self.session_dir, "transcription.md")
        lang = LANG_CHOICES[max(0, self.cb_lang.current())][1]
        model = self._selected_model()
        # Read Tk variables on the main thread, then hand plain values to the worker.
        self.want_translate = bool(self.var_translate.get())
        self.translate_target = self.target_lang
        target_name = translate.TARGET_NAMES.get(self.translate_target, "?")

        with open(self.md_path, "w", encoding="utf-8") as fh:
            fh.write(f"# Cours du {datetime.now():%d/%m/%Y %H:%M}\n\n")
            fh.write(f"- Source : {dev.label}\n- Modèle : {model}\n")
            mode = (
                f"transcription + traduction ({target_name})"
                if self.want_translate
                else "transcription seule"
            )
            fh.write(f"- Mode : {mode}\n\n---\n")

        self.running = True
        self._stop_evt.clear()
        self.btn_start.set_style(grad=w.GRAD_STOP)
        self.btn_start.set_text("Arrêter")
        self.btn_start.set_icon("stop")
        # The small button stands in for the big one in a tiny window:
        # it has to say "stop" too, or a running session looks idle.
        self.btn_mini.set_style(grad=w.GRAD_STOP)
        self.btn_mini.set_icon("stop")
        for sel in (self.cb_device, self.cb_model, self.cb_lang, self.cb_target):
            sel.configure(state="disabled")
        self.btn_preload.set_enabled(False)
        # The translator is loaded once at start, so neither the chip nor the
        # target language can move now.
        self.tg_translate.set_enabled(False)
        self._append(f"\n— Session démarrée · {dev.label} —\n", "info")
        # Measured on a RTX 3070 Ti: turbo decodes a buffer in ~250 ms, large-v3
        # in ~6 s. Only the fast models can keep up with a 650 ms live cycle.
        if model not in LIVE_READY:
            self._append(
                f"⚠ « {model} » est trop lent pour le direct : le texte arrivera en "
                "retard. Choisis large-v3-turbo.\n",
                "info",
            )
        # Translating a language into itself leaves nothing to show.
        if self.want_translate and lang == self.translate_target:
            self._append(
                "⚠ Langue parlée et langue cible sont toutes deux "
                f"« {target_name} » : le volet de traduction restera vide.\n",
                "info",
            )

        self._worker = threading.Thread(
            target=self._run,
            args=(dev, model, lang, self.translate_target),
            daemon=True,
        )
        self._worker.start()

    def _run(
        self, dev: audio.Device, model: str, lang: str, target: str
    ) -> None:
        """Worker thread: capture first, then load models, then transcribe.

        The recorder is opened BEFORE the models: loading (or downloading) a
        model takes seconds to minutes, and audio captured meanwhile piles up in
        the queue instead of being lost. It also means Arrêter always works,
        since the recorder exists from the start.
        """
        try:
            rec = audio.Recorder(dev, wav_path=self.wav_path)
            rec.start()
        except Exception as exc:
            self.results.put(("fatal", f"Capture audio impossible : {exc}"))
            return
        self.recorder = rec
        self.results.put(("status", "Enregistrement en cours…", w.POS))

        try:
            if self.transcriber is None or self.loaded_model != model:
                self.results.put(
                    ("status", f"Enregistrement · chargement de Whisper {model}…", w.WARN)
                )
                import asr

                t0 = time.perf_counter()
                with self.model_lock:
                    if self.transcriber is None or self.loaded_model != model:
                        self.transcriber = asr.Transcriber(model_size=model,
                                                           language=lang)
                        self.transcriber.context = as_hotwords(self.glossary)
                        self.loaded_model = model
                self.results.put(("modelready", model, time.perf_counter() - t0))
                self.transcriber.requested = lang
                self.transcriber.locked = None if lang == "auto" else lang
            else:
                self.transcriber.requested = lang
                self.transcriber.locked = None if lang == "auto" else lang
            if self._stop_evt.is_set():
                self.results.put(("done", None))
                return
            if self.want_translate:
                if self.translator is None:
                    self.results.put(
                        ("status", "Enregistrement · chargement du traducteur…", w.WARN)
                    )
                    self.translator = translate.Translator(target=target)
                elif self.translator.target != target:
                    # One multilingual model: changing target only changes the
                    # token it is forced to start with.
                    self.translator.set_target(target)
                # Its own thread: a translation takes 0,2 to 0,7 s, which on
                # the ASR thread would be a decode cycle lost every time.
                self.live_tr = translate.LiveTranslator(
                    self.translator,
                    self._trad_draft,
                    self._trad_final,
                    self._trad_error,
                )
                self.live_tr.start()
            _settle_gc()
        except Exception as exc:
            self.results.put(("fatal", f"Chargement impossible : {exc}"))
            return
        if self._stop_evt.is_set():
            self.results.put(("done", None))
            return
        self.results.put(("status", "En écoute…", w.POS))

        self._loop_live(rec)
        self.results.put(("done", None))

    # -- the translation thread answers here, off the main thread

    def _trad_draft(self, stable: str, tail: str) -> None:
        self.results.put(("trad_draft", stable, tail))

    def _trad_final(self, seq: int, text: str) -> None:
        self.results.put(("trad_final", seq, text))

    def _trad_error(self, message: str) -> None:
        self.results.put(("error", f"Traduction : {message}"))

    def _loop_live(self, rec: audio.Recorder) -> None:
        """Re-decode the sentence in progress every STEP_S and stream the words."""
        import streaming

        st = streaming.StreamingTranscriber(self.transcriber)
        next_step = 0.0
        while not self._stop_evt.is_set():
            # A finished utterance means the sentence is over: freeze the line.
            try:
                utt = rec.utterances.get_nowait()
            except queue.Empty:
                utt = None
            if utt is not None:
                streamed = st.text_so_far()
                st.reset()
                rec.stream.reset(utt.end)
                # The streamed text came from greedy decoding of fragments. Now
                # that the whole sentence is available, decode it once properly
                # (beam search, full context) and keep THAT as the final line.
                text = ""
                if audio.has_speech(utt.audio, rec.segmenter.noise_floor):
                    try:
                        text, _lang, _score = self.transcriber.transcribe(utt.audio)
                    except Exception as exc:
                        self.results.put(("error", f"ASR : {exc}"))
                if not text:
                    text = streamed
                if text:
                    self._emit_line(text, utt.start)
                if self.live_tr is not None:
                    self.live_tr.reset()
                next_step = 0.0
                continue

            now = time.perf_counter()
            if now < next_step:
                time.sleep(0.03)
                continue
            audio_buf, t0 = rec.stream.get()
            if (
                len(audio_buf) < 4000
                or not rec.segmenter.in_speech
                or not audio.has_speech(audio_buf, rec.segmenter.noise_floor)
            ):
                next_step = now + 0.1
                continue
            t_dec = time.perf_counter()
            try:
                trim = st.step(audio_buf)
            except Exception as exc:
                self.results.put(("error", f"ASR direct : {exc}"))
                next_step = now + 1.0
                continue
            took = time.perf_counter() - t_dec
            if trim > 0:
                # Committed audio is dropped, so those words are never re-decoded.
                rec.stream.trim(trim)
            self.results.put(
                ("live", st.state.committed_text, st.state.pending_text, t0, took)
            )
            if self.want_translate and self.live_tr is not None:
                # The worker keeps only the newest draft, so asking on every
                # cycle costs nothing when it is still busy on the last one.
                self.live_tr.draft(
                    st.text_so_far(), self.transcriber.language or "en"
                )
            # Never queue decodes faster than they complete.
            next_step = time.perf_counter() + max(self.STEP_S, took * 0.5)

        # Flush the sentence still on screen when the user stops.
        audio_buf, t0 = rec.stream.get()
        if len(audio_buf) > 8000 and audio.has_speech(
            audio_buf, rec.segmenter.noise_floor
        ):
            try:
                st.step(audio_buf)
                text = st.text_so_far()
                if text:
                    self._emit_line(text, t0)
            except Exception:
                pass
        while True:
            try:
                rec.utterances.get_nowait()
            except queue.Empty:
                break

    def _emit_line(self, text: str, t_start: float) -> None:
        """Freeze a sentence. Its translation is asked for, not waited on."""
        self._seq += 1
        lang = self.transcriber.language or "?"
        line = Line(
            seq=self._seq,
            t_start=t_start,
            original=text,
            translation="",
            lang=lang,
            latency=0.0,
        )
        self.results.put(("line_final", line))
        if self.want_translate and self.live_tr is not None:
            self.live_tr.final(line.seq, text, lang)

    def stop(self) -> None:
        if not self.running:
            return
        self.set_status("Arrêt…", w.WARN)
        self._stop_evt.set()
        if self.recorder is not None:
            self.recorder.stop()
        # The worker may be stuck in a long model load and never reach its own
        # "done": hand the UI back anyway rather than leaving the button frozen.
        self.after(1500, self._force_finish)

    def _force_finish(self) -> None:
        if self.running and self._stop_evt.is_set():
            self._append(
                "\n(arrêt forcé : le chargement du modèle était encore en cours)\n",
                "info",
            )
            self._finish()

    def _finish(self) -> None:
        self.running = False
        self.want_translate = False
        self.recorder = None
        self._live_anchor = None
        self.typer.clear()
        if self._awaiting is not None:
            # Keep whatever draft is on screen rather than losing the sentence.
            self._settle(self._awaiting.seq, None)
        self._clear_live_trad()
        if self.live_tr is not None:
            self.live_tr.stop()
            self.live_tr = None
        self.btn_start.set_style(grad=w.GRAD)
        self.btn_start.set_text("Démarrer")
        self.btn_start.set_icon("play")
        self.btn_mini.set_style(grad=w.GRAD)
        self.btn_mini.set_icon("play")
        for sel in (self.cb_device, self.cb_model, self.cb_lang):
            sel.configure(state="readonly")
        self.cb_target.configure(
            state="readonly" if self.var_translate.get() else "disabled"
        )
        self.tg_translate.set_enabled(True)
        self.btn_preload.set_enabled(not self._preloading)
        self.wave.clear()
        self._draw_dot(w.FAINT)
        n = len(self.lines)
        self._append(f"\n— Session terminée · {n} segments —\n", "info")
        self.set_status(
            f"Terminé. {n} segments enregistrés dans {os.path.basename(self.session_dir or '')}",
            w.POS,
        )

    # -------------------------------------------------------------- pump

    def _pump(self) -> None:
        """Main-thread loop: drain the worker queue and refresh the meter."""
        try:
            while True:
                kind, *payload = self.results.get_nowait()
                if kind == "live":
                    committed, pending, t0, took = payload
                    self._live_update(committed, pending, t0)
                    self._last_decode = took
                elif kind == "line_final":
                    line: Line = payload[0]
                    self.lines.append(line)
                    self._live_finalize(line)
                elif kind == "trad_draft":
                    stable, tail = payload
                    self.typer_tr.set_target(
                        stable, tail, " " if (stable and tail) else ""
                    )
                elif kind == "trad_final":
                    self._settle(payload[0], payload[1])
                elif kind == "modelready":
                    model, took = payload
                    self.model_load_s = float(took)
                    self._preloading = False
                    self.btn_preload.set_enabled(not self.running)
                    if not self.running:
                        self.set_status(
                            f"{model} prêt · chargé en {took:.1f} s. "
                            "Démarrer sera immédiat.", w.POS
                        )
                    self.bg.itemconfigure(
                        self.it_stats, text=f"modèle chargé en {took:.1f} s"
                    )
                elif kind == "modelfailed":
                    self._preloading = False
                    self.btn_preload.set_enabled(True)
                    self.set_status(f"Chargement impossible : {payload[0]}", w.NEG)
                elif kind == "status":
                    self.set_status(payload[0], payload[1])
                elif kind == "error":
                    self._append(f"⚠ {payload[0]}\n", "err")
                elif kind == "fatal":
                    self._append(f"⛔ {payload[0]}\n", "err")
                    self.set_status(payload[0], w.NEG)
                    self._stop_evt.set()
                    self._finish()
                elif kind == "done":
                    self._finish()
        except queue.Empty:
            pass

        if self.running and self.recorder is not None:
            speaking = self.recorder.segmenter.in_speech
            self.wave.set(self.recorder.recent,
                          min(1.0, self.recorder.level * 14))
            self._draw_dot(w.ACC2 if speaking else w.ACC1)
            extra = f" · {self._last_decode*1000:.0f} ms/màj" if self._last_decode else ""
            self.bg.itemconfigure(
                self.it_stats,
                text=("🎙  " if speaking else "") + f"{len(self.lines)} phrases{extra}",
            )
            lang = getattr(self.transcriber, "language", None)
            self.bg.itemconfigure(
                self.it_lang, text=f"langue · {lang or 'détection…'}"
            )
            if self.recorder.error:
                self._append(f"⚠ audio : {self.recorder.error}\n", "err")
                self.recorder.error = None
        self.after(80, self._pump)

    def _write_md(self, line: Line) -> None:
        if not self.md_path:
            return
        stamp = time.strftime("%H:%M:%S", time.gmtime(max(0.0, line.t_start)))
        try:
            with open(self.md_path, "a", encoding="utf-8") as fh:
                fh.write(f"\n**[{stamp}]** *({line.lang})*\n\n")
                if line.translation:
                    fh.write(f"> {line.original}\n\n{line.translation}\n")
                else:
                    fh.write(f"{line.original}\n")
        except OSError:
            pass

    def open_folder(self, path: str | None = None) -> None:
        target = path or self.session_dir or SESSIONS_DIR
        os.makedirs(target, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(target)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", target])
        except Exception as exc:
            w.ask(self, "Ouverture impossible", str(exc),
                  ok="Fermer", cancel=None)

    # ------------------------------------------------------------ settings

    def _settings_snapshot(self) -> dict:
        strip = self.overlay.settings() if self.overlay is not None else self.overlay_settings
        lang = LANG_CHOICES[max(0, self.cb_lang.current())][1]
        return {
            "geometry": self._normal_geometry,
            "zoomed": self.state() == "zoomed",
            "font_size": self._font_size,
            "grid_color": self.grid_color,
            "device": self.cb_device.get(),
            "language": lang,
            "model": self._selected_model(),
            "translate": bool(self.var_translate.get()),
            "target": self.target_lang,
            "topmost": bool(self.var_top.get()),
            "type_speed": self.type_speed,
            "overlay": dict(strip),
        }

    def _autosave(self) -> None:
        """Save whatever changed, every second and a half.

        One poll instead of a save call in every setter: nothing can be
        forgotten when a control is added, and a crash loses at most the last
        moment's change rather than the whole session's.
        """
        try:
            if self.state() == "normal":
                self._normal_geometry = self.geometry()
            snap = self._settings_snapshot()
            if snap != self._saved_settings:
                write_settings(snap)
                self._saved_settings = snap
        except tk.TclError:
            return  # the window is going away
        self.after(1500, self._autosave)

    def _restore_settings(self, prefs: dict) -> None:
        """Put back what `_settings_snapshot` saved. Each entry on its own:
        one unreadable value must not cost the others."""

        def step(fn) -> None:
            try:
                fn()
            except Exception:
                pass

        def font():
            size = int(prefs["font_size"])
            self._font_size = size
            self._zoom(0)

        def color():
            c = str(prefs["grid_color"])
            w._rgb(c)  # raises on anything that is not #rrggbb
            self.sw_grid.set(c)
            self._pick_grid_color(c)

        def device():
            values = list(self.cb_device["values"])
            if prefs["device"] in values:
                self.cb_device.current(values.index(prefs["device"]))
                self._device_picked = True

        def language():
            codes = [c[1] for c in LANG_CHOICES]
            self.cb_lang.current(codes.index(prefs["language"]))

        def model():
            labels = list(self.cb_model["values"])
            firsts = [v.split()[0] for v in labels]
            self.cb_model.current(firsts.index(prefs["model"]))

        def target():
            codes = [t[1] for t in translate.TARGETS]
            i = codes.index(prefs["target"])
            self.cb_target.current(i)
            self._target_chosen(i)

        def translating():
            self.var_translate.set(bool(prefs["translate"]))
            self.tg_translate.refresh()
            self._translate_toggled()

        def topmost():
            self.var_top.set(bool(prefs["topmost"]))
            self.tg_top.refresh()
            self._apply_topmost()

        def speed():
            self.set_type_speed(int(prefs["type_speed"]))

        def strip():
            saved = prefs["overlay"]
            if isinstance(saved, dict):
                self.overlay_settings = dict(saved)

        def window():
            geo = str(prefs["geometry"])
            if on_screen(geo):
                self.geometry(geo)
                self._normal_geometry = geo
            if prefs.get("zoomed"):
                self.state("zoomed")

        for fn in (font, color, device, language, model, target, translating,
                   topmost, speed, strip, window):
            step(fn)

    def on_close(self) -> None:
        try:
            if self.state() == "normal":
                self._normal_geometry = self.geometry()
            write_settings(self._settings_snapshot())
        except Exception:
            pass
        self._close_settings()
        if self.overlay is not None:
            self.overlay.on_close = None
            self.overlay.destroy()
            self.overlay = None
        if self.running:
            self.stop()
            self.after(600, self.destroy)
        else:
            self.destroy()


def main() -> None:
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    App().mainloop()


if __name__ == "__main__":
    main()
