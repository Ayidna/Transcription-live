"""Past sessions, read inside the app instead of in a file explorer.

Every session writes a `transcription.md` next to its `audio.wav`. Opening the
folder meant leaving the app and reading the Markdown source, brackets and
chevrons included. This reads the same files and lays them out the way the live
panes do: the time in grey, the original in white, the translation under it,
and pinyin above a Chinese line.

The list on the left is the sessions, newest first. The box above it filters:
it searches the text of every session, not just the one being read, so a word
heard three lectures ago can be found without opening them one by one.
"""
from __future__ import annotations

import io
import os
import re
from datetime import datetime

import tkinter as tk
from tkinter import font as tkfont, messagebox

import translate
import widgets as w
from streaming import CJK

# `**[12:34:56]** *(en)*` — what the live window writes for each sentence.
HEAD = re.compile(r"^\*\*\[(?P<time>[\d:]+)\]\*\*\s*\*\((?P<lang>[^)]*)\)\*\s*$")
STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})h(\d{2})$")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
          "août", "septembre", "octobre", "novembre", "décembre")


def pretty(stamp: str) -> str:
    """`2026-11-08_14h30` as `8 novembre, 14h30`."""
    m = STAMP.match(stamp)
    if not m:
        return stamp
    year, month, day, hour, minute = (int(x) for x in m.groups())
    name = MONTHS[month - 1] if 1 <= month <= 12 else str(month)
    today = datetime.now()
    when = f"{day} {name}" if (year, month, day) != (
        today.year, today.month, today.day
    ) else "aujourd'hui"
    return f"{when}, {hour}h{minute:02d}"


class Entry:
    """One sentence read back from a transcription file."""

    __slots__ = ("time", "lang", "original", "translation")

    def __init__(self, time: str, lang: str, original: str, translation: str):
        self.time, self.lang = time, lang
        self.original, self.translation = original, translation

    def matches(self, needle: str) -> bool:
        return needle in (self.original + " " + self.translation).lower()


class Session:
    """One folder under `sessions/`."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.stamp = os.path.basename(path)
        self.title = pretty(self.stamp)
        self.header: list[str] = []
        self.entries: list[Entry] = []
        self._read()

    @property
    def md(self) -> str:
        return os.path.join(self.path, "transcription.md")

    def _read(self) -> None:
        try:
            raw = io.open(self.md, encoding="utf-8", errors="replace").read()
        except OSError:
            return
        head, _, body = raw.partition("\n---\n")
        self.header = [
            line.lstrip("-# ").strip()
            for line in head.splitlines()
            if line.strip() and not line.startswith("#")
        ]
        # Blocks are separated by the blank line before each timestamp.
        current: Entry | None = None
        waiting_translation = False
        for line in body.splitlines():
            line = line.rstrip()
            found = HEAD.match(line)
            if found:
                current = Entry(found["time"], found["lang"], "", "")
                self.entries.append(current)
                waiting_translation = False
            elif current is None or not line:
                continue
            elif line.startswith(">"):
                # A quoted original means a translation follows.
                current.original = (current.original + " " + line[1:].strip()).strip()
                waiting_translation = True
            elif waiting_translation:
                current.translation = (
                    current.translation + " " + line.strip()
                ).strip()
            else:
                current.original = (current.original + " " + line).strip()

    def text(self) -> str:
        return "\n".join(e.original + " " + e.translation for e in self.entries)


def load(root: str) -> list[Session]:
    """Every session under `root`, newest first."""
    try:
        names = sorted(os.listdir(root), reverse=True)
    except OSError:
        return []
    out = []
    for name in names:
        path = os.path.join(root, name)
        if os.path.isdir(path) and os.path.exists(
            os.path.join(path, "transcription.md")
        ):
            out.append(Session(path))
    return out


def to_trash(path: str) -> bool:
    """Send a folder to the Windows recycle bin. True when it is gone.

    Deleting a lecture outright would make a mis-click final, so the shell is
    asked to recycle it instead and the entry stays restorable from the bin.

    The struct must NOT be packed: with `_pack_ = 1` the fields line up wrongly
    on 64-bit and SHFileOperationW walks off the end of it. Measured here, that
    raises an access violation, while the plain layout returns 0 and the folder
    really goes to the bin.
    """
    if os.name != "nt" or not os.path.isdir(path):
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_uint),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    # ALLOWUNDO is the whole point of this; the rest keeps the shell's own
    # dialogs out of the way, the app having already asked.
    FLAGS = 0x0040 | 0x0010 | 0x0004 | 0x0400
    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    # The API takes a list of paths ended by two NULs, not one path.
    op.pFrom = os.path.abspath(path) + chr(0) * 2
    op.pTo = None
    op.fFlags = FLAGS
    try:
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except OSError:
        return False
    return rc == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)


class ArchiveView(tk.Frame):
    """The transcripts tab: sessions on the left, the chosen one on the right."""

    LIST_W = 268
    HINT = "Rechercher dans les cours…"

    def __init__(
        self, parent: tk.Misc, root: str, *, page: str = w.PAGE, size: int = 15,
        on_open_folder=None, busy_stamp=None,
    ) -> None:
        super().__init__(parent, bg=page)
        self.page = page
        self.root_dir = root
        self.size = size
        self.on_open_folder = on_open_folder
        # Gives the stamp of the lecture being transcribed right now, so it
        # cannot be deleted from under the session still writing to it.
        self.busy_stamp = busy_stamp
        self.sessions: list[Session] = []
        self.current: Session | None = None
        self._needle = ""

        self.side = tk.Frame(self, bg=page, width=self.LIST_W)
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)

        self.q = tk.Entry(
            self.side, bg=w.INK2, fg=w.PAPER, insertbackground=w.PAPER,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=w.INK3, highlightcolor=w.ACCENT,
        )
        self.q.pack(fill="x", padx=(0, 12), pady=(0, 8), ipady=6)
        # Tk has no placeholder: it is a grey hint the box clears when used.
        self._hinted = False
        self._show_hint()
        self.q.bind("<KeyRelease>", self._on_query)
        self.q.bind("<FocusIn>", self._clear_hint)
        self.q.bind("<FocusOut>", lambda _e: self._show_hint())

        self.listing = tk.Listbox(
            self.side, bg=page, fg=w.PAPER2, relief="flat", bd=0,
            highlightthickness=0, activestyle="none",
            selectbackground=w.INK3, selectforeground=w.PAPER,
            exportselection=False, takefocus=0,
        )
        self.listing.pack(fill="both", expand=True, padx=(0, 12))
        self.listing.bind("<<ListboxSelect>>", self._on_pick)

        tools = tk.Frame(self.side, bg=page)
        tools.pack(fill="x", padx=(0, 12), pady=(10, 0))
        self.btn_folder = w.Pill(
            tools, "📂  Dossier", self._open_folder, page=page,
            fill=w.INK2, fg=w.SOFT, height=30,
        )
        self.btn_folder.pack(side="left", fill="x", expand=True)
        self.btn_delete = w.Pill(
            tools, "🗑", self._delete, page=page,
            fill=w.INK2, fg=w.SOFT, height=30, width=44, pad=0,
        )
        self.btn_delete.pack(side="left", padx=(8, 0))

        self.txt = tk.Text(
            self, bg=page, fg=w.PAPER, relief="flat", bd=0, highlightthickness=0,
            wrap="word", padx=22, pady=14, state="disabled", cursor="arrow",
            spacing1=2, spacing3=4, takefocus=0,
            selectbackground=w.INK3, selectforeground=w.PAPER,
        )
        self.txt.pack(side="left", fill="both", expand=True)
        self.set_size(size)

    # ------------------------------------------------------------------ look

    def set_size(self, size: int) -> None:
        self.size = max(9, int(size))
        body = tkfont.Font(font=("Segoe UI", self.size))
        small = tkfont.Font(font=("Segoe UI", max(8, int(self.size * 0.72))))
        head = tkfont.Font(font=("Segoe UI Semibold", max(10, int(self.size * 1.5))))
        self.txt.configure(font=body)
        self.txt.tag_configure("title", font=head, foreground=w.PAPER,
                               spacing1=6, spacing3=10)
        self.txt.tag_configure("note", font=small, foreground=w.SOFT, spacing3=3)
        self.txt.tag_configure("meta", font=small, foreground=w.FAINT, spacing1=12)
        self.txt.tag_configure("pin", font=small, foreground=w.ACCENT)
        self.txt.tag_configure("orig", font=body, foreground=w.PAPER)
        self.txt.tag_configure(
            "trad", font=body, foreground=w.mix(w.PAGE, w.PAPER, 0.74), spacing3=8
        )
        self.txt.tag_configure("empty", font=small, foreground=w.SOFT)
        self.listing.configure(font=tkfont.Font(font=("Segoe UI", max(9, self.size - 2))))
        self.q.configure(font=tkfont.Font(font=("Segoe UI", max(9, self.size - 2))))
        if self.current is not None:
            self._render()

    # --------------------------------------------------------------- loading

    def refresh(self, keep: str | None = None) -> None:
        """Re-read the folder. `keep` is the stamp to select again if it is
        still there, so refreshing while a session is open does not jump away.
        """
        if keep is None and self.current is not None:
            keep = self.current.stamp
        self.sessions = load(self.root_dir)
        self._fill_list()
        pick = next(
            (i for i, s in enumerate(self._shown()) if s.stamp == keep), 0
        )
        if self._shown():
            self.listing.selection_clear(0, "end")
            self.listing.selection_set(pick)
            self.current = self._shown()[pick]
        else:
            self.current = None
        self._render()

    def _shown(self) -> list[Session]:
        """The sessions the filter leaves, newest first."""
        if not self._needle:
            return self.sessions
        return [
            s for s in self.sessions
            if self._needle in s.title.lower()
            or any(e.matches(self._needle) for e in s.entries)
        ]

    def _fill_list(self) -> None:
        self.listing.delete(0, "end")
        for s in self._shown():
            hits = (
                sum(1 for e in s.entries if e.matches(self._needle))
                if self._needle else len(s.entries)
            )
            self.listing.insert("end", f" {s.title} · {hits}")

    # --------------------------------------------------------------- events

    def _show_hint(self) -> None:
        if not self.q.get():
            self._hinted = True
            self.q.insert(0, self.HINT)
            self.q.configure(fg=w.FAINT)

    def _clear_hint(self, _ev=None) -> None:
        if self._hinted:
            self._hinted = False
            self.q.delete(0, "end")
            self.q.configure(fg=w.PAPER)

    def _on_query(self, _ev=None) -> None:
        self._hinted = False
        self.q.configure(fg=w.PAPER)
        self._needle = self.q.get().strip().lower()
        self._fill_list()
        shown = self._shown()
        if shown:
            self.listing.selection_clear(0, "end")
            self.listing.selection_set(0)
            self.current = shown[0]
        else:
            self.current = None
        self._render()

    def _on_pick(self, _ev=None) -> None:
        sel = self.listing.curselection()
        shown = self._shown()
        if sel and sel[0] < len(shown):
            self.current = shown[sel[0]]
            self._render()

    def _delete(self) -> None:
        """Recycle the lecture on screen, once the user has said so."""
        s = self.current
        if s is None:
            return
        if self.busy_stamp is not None and self.busy_stamp() == s.stamp:
            messagebox.showinfo(
                "Cours en cours",
                "Ce cours est en train d’être transcrit. Arrête la session "
                "avant de le supprimer.",
                parent=self,
            )
            return
        n = len(s.entries)
        phrases = "une phrase" if n == 1 else "%d phrases" % n
        if not messagebox.askyesno(
            "Supprimer ce cours ?",
            "« %s » et ses %s partiront à la corbeille.\n\n"
            "Tu pourras les restaurer depuis la corbeille de Windows."
            % (s.title, phrases),
            parent=self, icon="warning", default="no",
        ):
            return
        if not to_trash(s.path):
            messagebox.showerror(
                "Suppression impossible",
                "Le dossier n’a pas pu être mis à la corbeille. "
                "Il est peut-être ouvert ailleurs.",
                parent=self,
            )
            return
        # Land on the neighbour rather than jumping back to the newest.
        order = self._shown()
        try:
            after = order[order.index(s) + 1].stamp
        except (ValueError, IndexError):
            after = order[0].stamp if order and order[0] is not s else None
        self.refresh(keep=after)

    def _open_folder(self) -> None:
        if self.on_open_folder is not None:
            self.on_open_folder(self.current.path if self.current else None)

    # -------------------------------------------------------------- drawing

    def _render(self) -> None:
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        s = self.current
        if s is None:
            self.txt.insert(
                "end",
                "Aucune transcription ne correspond.\n\n"
                "Les cours enregistrés apparaissent ici dès la première phrase."
                if self._needle else
                "Aucun cours enregistré pour l'instant.\n\n"
                "Lance une transcription : elle s'écrira ici au fil des phrases.",
                "empty",
            )
            self.txt.configure(state="disabled")
            return
        # A space-less language only wraps on "char".
        self.txt.configure(wrap="char" if CJK.search(s.text()) else "word")
        self.txt.insert("end", s.title + "\n", "title")
        if s.header:
            self.txt.insert("end", "  ·  ".join(s.header) + "\n", "note")
        entries = [
            e for e in s.entries
            if not self._needle or e.matches(self._needle)
        ]
        if not entries:
            self.txt.insert("end", "\nRien de trouvé dans ce cours.", "empty")
        for e in entries:
            self.txt.insert("end", f"\n{e.time}\n", "meta")
            sound = translate.pinyin(e.original)
            if sound:
                self.txt.insert("end", sound + "\n", "pin")
            self.txt.insert("end", e.original + "\n", "orig")
            if e.translation:
                self.txt.insert("end", e.translation + "\n", "trad")
        self.txt.configure(state="disabled")
        self.txt.yview_moveto(0.0)
