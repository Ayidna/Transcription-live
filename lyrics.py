"""Lyrics view: one centred column, the sentence being spoken in the middle.

Built like the lyrics screen of a music player. Past sentences stay above in a
dimmer ink and drift up; the sentence in progress sits around two fifths down
the view, where the eye settles. Each sentence is a block of up to three
centred lines — pinyin, the original, the translation — so a Chinese lecture
reads as sound, characters and meaning at once.

It is a `tk.Text` with tags rather than a Canvas. Tk centres text only through
a tag, wraps a space-less language only with `wrap="char"`, and scrolls
smoothly only in pixels — all three come free here, whereas a Canvas would
have to re-implement line breaking, which for Chinese is not worth it.

The room that lets the last sentence rise to the focus line is made of blank
lines appended after it, not of the widget's `-pady`: that option is an inset
that *shrinks* the area text is drawn in, and nothing ever scrolls into it.
Setting it to two fifths of the height left a column that showed almost
nothing.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

import translate
import widgets as w
from streaming import CJK


class LyricsView(tk.Frame):
    """Centred, scrolling transcript. Feed it with `live` and `commit`."""

    # Where the active block should sit, as a fraction of the view's height.
    FOCUS = 0.38
    # Closest the active block may come to the top edge.
    TOP = 6
    GLIDE_MS = 16
    # Most the column may travel in one frame.
    STEP_MAX = 24
    # A Tk mark, not a string index: an index taken before an edit no longer
    # points where it did afterwards, and the block was ending up one line
    # below its own first line, which pushed the pinyin off the top.
    MARK = "block"
    TAIL = "blockend"
    PAD = "blockpad"

    def __init__(self, parent: tk.Misc, *, page: str = w.PAGE, size: int = 18) -> None:
        super().__init__(parent, bg=page)
        self.page = page
        self.size = size
        self._anchor: str | None = None
        self._glide: str | None = None
        self._lines: list | None = None
        self._pad_rows = 0
        self._blocks = 0
        self._top = False
        self.txt = tk.Text(
            self,
            bg=page,
            fg=w.PAPER,
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            padx=28,
            pady=10,
            state="disabled",
            cursor="arrow",
            spacing1=2,
            spacing3=6,
            takefocus=0,
            selectbackground=w.INK3,
            selectforeground=w.PAPER,
        )
        self.txt.pack(fill="both", expand=True)
        self.bind("<Configure>", self._on_resize)
        self.set_size(size)

    # ---------------------------------------------------------------- look

    def _fitted(self) -> int:
        """The asked-for size, capped by what the column can actually hold.

        A sentence is three lines tall; at the full size in a small window it
        is taller than the view, and its translation falls off the bottom.
        """
        height = self.winfo_height()
        if height <= 1:
            return self.size
        return max(7, min(self.size, int(height / 22)))

    def set_size(self, size: int) -> None:
        self.size = max(7, int(size))
        self._fonts()

    def _fonts(self) -> None:
        size = self._fitted()
        self._shown_size = size
        big = tkfont.Font(font=("Segoe UI Semibold", int(size * 1.55)))
        mid = tkfont.Font(font=("Segoe UI", int(size * 1.08)))
        pin = tkfont.Font(font=("Segoe UI", max(7, int(size * 0.74))))
        self._pad_font = tkfont.Font(font=("Segoe UI", 8))
        self.txt.configure(font=big)
        self.txt.tag_configure("pin", font=pin, foreground=w.ACCENT, justify="center")
        self.txt.tag_configure("now", font=big, foreground=w.PAPER, justify="center")
        self.txt.tag_configure("now_pend", font=big, foreground=w.SOFT, justify="center")
        self.txt.tag_configure("tr", font=mid, foreground=w.PAPER2, justify="center")
        self.txt.tag_configure("tr_pend", font=mid, foreground=w.FAINT, justify="center")
        # Past blocks keep their size and lose their light, as lyrics do.
        self.txt.tag_configure(
            "past_pin", font=pin, foreground=w.mix(w.PAGE, w.ACCENT, 0.45),
            justify="center",
        )
        self.txt.tag_configure(
            "past", font=big, foreground=w.mix(w.PAGE, w.PAPER, 0.38), justify="center",
        )
        self.txt.tag_configure(
            "past_tr", font=mid, foreground=w.mix(w.PAGE, w.PAPER, 0.26),
            justify="center", spacing3=int(size * 1.1),
        )
        self.txt.tag_configure("pad", font=self._pad_font)
        self._redraw()

    def _on_resize(self, _ev=None) -> None:
        # Both the type size and the blank space under the last sentence
        # depend on the height, so the block is written again rather than
        # merely rescrolled.
        self._fonts()

    def _redraw(self) -> None:
        if self._lines:
            self._write(self._lines)
        else:
            self._follow()

    # ------------------------------------------------------------- content

    def clear(self) -> None:
        self._anchor = None
        self._lines = None
        self._pad_rows = 0
        self._blocks = 0
        self._top = False
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")

    def _tail_rows(self) -> int:
        """Blank lines under the block, so it can rise to the focus line."""
        height = max(80, self.txt.winfo_height())
        step = max(6, self._pad_font.metrics("linespace"))
        return max(2, int(height * (1 - self.FOCUS) / step))

    def _set_pad(self, want: int) -> None:
        """Hold exactly `want` blank lines at the very end of the column.

        They are never taken away between sentences. Removing them shortened
        the document by a screenful, Tk clamped the scroll to what was left,
        and the column snapped 141 to 220 px the moment a sentence ended —
        measured, and it was the writing that did it, not the slide.
        """
        if want == self._pad_rows:
            return
        if self._pad_rows:
            self.txt.delete(self.PAD, "end")
        self.txt.mark_set(self.PAD, "end-1c")
        self.txt.mark_gravity(self.PAD, "right")
        if want:
            self.txt.insert("end", "\n" * want, "pad")
        self._pad_rows = want

    def _write(self, lines: list[list[tuple[str, str]]], pad: bool = True) -> None:
        """Replace the active block with these centred lines.

        A line is a list of (text, tag) pieces, so the provisional tail can
        continue the line it belongs to in its own, dimmer colour.
        """
        whole = "".join(t for line in lines for t, _tag in line)
        wrap = "char" if CJK.search(whole) else "word"
        if self.txt.cget("wrap") != wrap:
            self.txt.configure(wrap=wrap)
        self.txt.configure(state="normal")
        self._set_pad(self._tail_rows())
        if self._anchor is None:
            # A block opens on a line of its own, above the blank lines. Tk's
            # "end-1c" is the end of the last line and not the start of a new
            # one, so that newline is made here.
            at = self.PAD if self._pad_rows else "end"
            # Only between two blocks: the blank lines are there from the
            # start now, so "is the widget empty" no longer tells the very
            # first block apart.
            if self._blocks:
                self.txt.insert(at, "\n")
            self._blocks += 1
            # The three marks start at one spot and gravity sorts them out:
            # MARK leans left, so inserted text appears to its right and it
            # keeps the block's first line; TAIL and PAD lean right, so they
            # end up after whatever is written and the blank lines stay below.
            self.txt.mark_set(self.MARK, self.PAD if self._pad_rows else "end-1c")
            self.txt.mark_gravity(self.MARK, "left")
            self.txt.mark_set(self.TAIL, self.MARK)
            self.txt.mark_gravity(self.TAIL, "right")
            self._anchor = self.MARK
        else:
            # Only ever up to the block's own end: deleting through to "end"
            # swallows the newline that ended the line before.
            self.txt.delete(self.MARK, self.TAIL)
        for i, line in enumerate(lines):
            if i:
                self.txt.insert(self.TAIL, "\n")
            for text, tag in line:
                self.txt.insert(self.TAIL, text, tag)
        self.txt.configure(state="disabled")
        self._lines = lines if pad else None
        self._follow()

    def live(
        self,
        original: str,
        pending: str = "",
        translation: str = "",
        trad_tail: str = "",
    ) -> None:
        """The sentence in progress: settled text bright, provisional dimmed.

        `pending` and `trad_tail` arrive with their own leading separator, put
        there by whoever paces the writing.
        """
        lines: list[list[tuple[str, str]]] = []
        sound = translate.pinyin(original)
        if sound:
            lines.append([(sound, "pin")])
        row = [(original, "now")] if original else []
        if pending:
            row.append((pending, "now_pend"))
        if row:
            lines.append(row)
        row = [(translation, "tr")] if translation else []
        if trad_tail:
            # The tail may already carry its separator, from the typewriter.
            glue = "" if (not translation or trad_tail[:1].isspace()) else " "
            row.append((glue + trad_tail, "tr_pend"))
        if row:
            lines.append(row)
        if lines:
            self._write(lines)

    def commit(self, original: str, translation: str = "") -> None:
        """Freeze the active block and open a new one below it."""
        lines: list[list[tuple[str, str]]] = []
        sound = translate.pinyin(original)
        if sound:
            lines.append([(sound, "past_pin")])
        if original:
            lines.append([(original, "past")])
        if translation:
            lines.append([(translation, "past_tr")])
        if not lines:
            return
        # No separator line: the next block opens one, and the breathing room
        # between two sentences comes from the tags' spacing.
        self._write(lines, pad=False)
        self._anchor = None
        self._lines = None
        self._top = False

    # -------------------------------------------------------------- scroll

    def _follow(self, tries: int = 8) -> None:
        """Slide the active block toward the focus line, a few pixels a frame.

        `see()` would snap, and a jump between two sentences is exactly what
        makes a lyrics view feel mechanical.

        Two things have to hold at once: the block should sit at the focus
        line, and its last line must stay in view. A wrapped Chinese sentence
        in a small window cannot have both — there the end wins and the block
        is pulled up, because a translation cut off mid-word is worse than a
        block sitting high.

        `dlineinfo` answers None for a line that is off screen, the normal
        state right after a write and after a resize. Giving up there left the
        column blank: bring the line into view roughly instead, then come back
        a frame later to finish the job properly.
        """
        if self._glide is not None:
            self.after_cancel(self._glide)
            self._glide = None
        if not self.winfo_exists():
            return
        target = self._anchor or "end-1c"
        info = self.txt.dlineinfo(target)
        height = self.txt.winfo_height()
        if info is None or height <= 1:
            self.txt.see(target)
            if tries:
                self._glide = self.after(self.GLIDE_MS, lambda: self._follow(tries - 1))
            return
        # TAIL is the end of whatever block was written last, active or not;
        # "end-1c" would now land inside the trailing blank lines. It does
        # not exist before the first block is written.
        if self.TAIL not in self.txt.mark_names():
            return  # nothing written yet, nothing to follow
        last = self.txt.dlineinfo(self.TAIL)
        # The widget's own pady is an inset: text drawn into it is clipped,
        # so the usable bottom is above winfo_height().
        floor = height - int(self.txt.cget("pady")) - 4
        if last is None or last[1] + last[3] > floor:
            self._top = True
        elif last[1] + last[3] < floor - 40:
            self._top = False
        # Hysteresis, and a decision that sticks for the whole block: without
        # the 40 px of slack the view oscillated, because moving the block
        # down to the focus line is exactly what pushed its last line out
        # again, which moved it back up.
        delta = info[1] - (self.TOP if self._top else int(height * self.FOCUS))
        if delta > 0:
            delta = min(delta, info[1] - self.TOP)
        if abs(delta) < 2:
            return
        # A share of what is left, so the slide eases out, but capped: the
        # first frame after a sentence opened was moving 110 px on its own,
        # which reads as a jump and not as a slide. Capped, the same move takes
        # about fifteen frames, a quarter of a second.
        step = max(1, min(int(abs(delta) * 0.28), self.STEP_MAX))
        self.txt.yview_scroll(step if delta > 0 else -step, "pixels")
        self._glide = self.after(self.GLIDE_MS, lambda: self._follow(tries))
