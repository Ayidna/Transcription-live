"""Drive the real window without a model: panes, overlay modes, settings.

Builds the app, feeds it fake live text, exercises the subtitle strip in all
three content modes, then grabs a screenshot of each so the layout can actually
be looked at rather than assumed.
"""
from __future__ import annotations

import io
import os
import sys
import time

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())
sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
)

import app as app_mod  # noqa: E402
import streaming  # noqa: E402
import widgets as wid  # noqa: E402

OUT = os.path.join(os.getcwd(), "_ui_check")
os.makedirs(OUT, exist_ok=True)

# The window saves its settings while it runs. A test run zooms, recolours and
# toggles everything, so it must write to its own file, never the user's.
app_mod.SETTINGS_PATH = os.path.join(OUT, "settings_test.json")
if os.path.exists(app_mod.SETTINGS_PATH):
    os.remove(app_mod.SETTINGS_PATH)

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FAIL'} {label}{(' — ' + detail) if detail else ''}")
    if not ok:
        failures.append(label)


def settle(ui, rounds: int = 3, pause: float = 0.05) -> None:
    for _ in range(rounds):
        ui.update()
        time.sleep(pause)


# ---------------------------------------------------------------- japanese

print("\n[1] jonction des mots japonais / chinois")
W = streaming.Word
ja = [W("今日", 0, 0.3), W("は", 0.3, 0.4), W("微分", 0.4, 0.8), W("を", 0.8, 0.9),
      W("勉強", 0.9, 1.3), W("します", 1.3, 1.6), W("。", 1.6, 1.7)]
joined_ja = streaming._join(ja)
check("japonais sans espaces", joined_ja == "今日は微分を勉強します。", joined_ja)

en = [W(" Today", 0, 0.3), W(" we", 0.3, 0.4), W(" study", 0.4, 0.8), W(".", 0.8, 0.9)]
check("anglais avec espaces", streaming._join(en) == "Today we study.")

check("langue ja proposée", ("Japonais", "ja") in app_mod.LANG_CHOICES)
import asr  # noqa: E402
import translate  # noqa: E402

check("ja votable en auto", "ja" in asr.SUPPORTED)
check("ja traduisible", translate.FLORES.get("ja") == "jpn_Jpan")

# ---------------------------------------------------------------------- UI

print("\n[2] fenêtre principale")
ui = app_mod.App()
settle(ui, 2)
check("case « Mode direct » retirée", not hasattr(ui, "var_live"))
check("4 langues proposées", len(ui.cb_lang["values"]) == 4)
check("source présélectionnée", ui.cb_device.current() >= 0, ui.cb_device.get())

ui.cb_lang.current(2)
settle(ui, 1)
check("Select.current/get", ui.cb_lang.get() == "Japonais")
check("code langue lu", app_mod.LANG_CHOICES[ui.cb_lang.current()][1] == "ja")
ui.cb_lang.current(0)

print("\n[3] deux volets côte à côte")
check("volet français caché sans traduction", not ui.pane_fr.winfo_ismapped())
ui.var_translate.set(True)
ui._apply_split()
settle(ui)
check("volet français affiché", ui.pane_fr.winfo_ismapped())
check(
    "volets côte à côte, largeurs proches",
    abs(ui.pane_src.winfo_width() - ui.pane_fr.winfo_width()) < 30,
    f"{ui.pane_src.winfo_width()} / {ui.pane_fr.winfo_width()}",
)
check("français à droite", ui.pane_fr.winfo_x() > ui.pane_src.winfo_x())

for committed, pending in [
    ("", "Today we"),
    ("Today we", "will study the"),
    ("Today we will study the chain", "rule"),
]:
    ui._live_update(committed, pending, 3.0)
    settle(ui, 1, 0.03)

line = app_mod.Line(
    0, 3.0, "Today we will study the chain rule.",
    "Aujourd'hui nous allons étudier la règle de dérivation en chaîne.", "en", 0.0,
)
ui.lines.append(line)
ui._live_finalize(line)
settle(ui)
left = ui.txt.get("1.0", "end")
right = ui.txt_fr.get("1.0", "end")
check("original à gauche", "chain rule" in left and "règle de" not in left)
check("traduction à droite", "règle de dérivation" in right and "chain rule" not in right)

# ------------------------------------------------------------------ overlay

print("\n[4] sous-titres : les trois modes")
ui.var_overlay.set(True)
ui.tg_overlay.refresh()
ui._toggle_overlay()
settle(ui)
strip = ui.overlay
check("overlay ouvert", strip is not None)
check("coins transparents (Windows)", strip._keyed)
strip.commit_sentence(line.original, line.translation)
strip.update_text("The second sentence", "starts here")
settle(ui)


def slot_texts():
    small, big = strip._slots()
    return "".join(t for t, _ in small), "".join(t for t, _ in big)


strip.apply(mode="orig")
small, big = slot_texts()
check("mode transcription : original en gros", "second sentence" in big and "règle" not in big)

strip.apply(mode="trad")
small, big = slot_texts()
check("mode traduction : français en gros", "règle de dérivation" in big)
check("mode traduction : pas d'anglais", "second sentence" not in small + big)

strip.apply(mode="both", primary="trad")
small, big = slot_texts()
check("les deux / français en gros", "règle de dérivation" in big and "second sentence" in small)

strip.apply(primary="orig")
small, big = slot_texts()
check("les deux / original en gros", "second sentence" in big and "règle de dérivation" in small)

print("\n[5] réglages")
h_before = strip.winfo_height()
strip.apply(font_size=44)
settle(ui)
check("taille du texte appliquée", strip.winfo_height() > h_before,
      f"{h_before} -> {strip.winfo_height()}")
strip.apply(font_size=12)

strip.apply(width_pct=80)
settle(ui)
w_before = strip.winfo_width()
strip.apply(width_pct=30)
settle(ui)
check("largeur appliquée", strip.winfo_width() < w_before,
      f"{w_before} -> {strip.winfo_width()}")
strip.apply(width_pct=76)

strip.apply(opacity=60)
check("opacité appliquée", abs(float(strip.attributes("-alpha")) - 0.6) < 0.02)
strip.apply(opacity=100)

y_bottom = strip.winfo_y()
strip.apply(anchor="top")
settle(ui)
check("position haute appliquée", strip.winfo_y() < y_bottom,
      f"{y_bottom} -> {strip.winfo_y()}")
strip.apply(anchor="bottom")

strip.apply(show_prev=False)
small, _ = slot_texts()
strip.apply(mode="orig")
small, _ = slot_texts()
check("phrase précédente masquable", small == "")
strip.apply(show_prev=True, mode="both", primary="trad")

# The strip must not shrink back while a sentence is still being spoken.
strip.commit_sentence("Court.", "Court.")
settle(ui)
h_short = strip.winfo_height()
strip.update_text("A" * 300, "")
settle(ui)
h_long = strip.winfo_height()
strip.update_text("A", "")
settle(ui)
check("pas de rétrécissement en cours de phrase", strip.winfo_height() == h_long,
      f"court {h_short}, long {h_long}, puis {strip.winfo_height()}")
strip.commit_sentence("Fin.", "Fin.")
settle(ui)
check("rétrécit après la phrase", strip.winfo_height() < h_long)

ui.open_settings()
settle(ui)
check("fenêtre de réglages ouverte", ui.settings_win is not None)
ui.settings_win.seg_mode.set("trad", notify=True)
settle(ui)
check("mode changé depuis les réglages", strip.mode == "trad")
check("segment « en gros » désactivé hors mode double",
      not ui.settings_win.seg_primary._pills["trad"]._enabled)
ui.settings_win.seg_mode.set("both", notify=True)
settle(ui)
check("segment « en gros » réactivé", ui.settings_win.seg_primary._pills["trad"]._enabled)

print("\n[6] rien de rogné en bas du bandeau")


def clipped() -> str:
    """Empty string when the last display line fits inside the strip."""
    settle(ui, 3)
    info = strip.txt.dlineinfo("end-1c")
    if info is None:
        return "dernière ligne hors champ"
    bottom = info[1] + info[3]
    avail = strip.txt.winfo_height()
    return "" if bottom <= avail else f"déborde de {bottom - avail}px"


for size in (18, 28, 40, 52):
    strip.apply(mode="both", primary="trad", font_size=size, width_pct=76)
    strip.commit_sentence(
        "Today we will study the chain rule.",
        "Aujourd'hui nous allons étudier la règle de dérivation en chaîne.",
    )
    strip.update_text("今日は微分を勉強します", "これは重要です")
    why = clipped()
    check(f"texte entier visible à {size} px", why == "", why)

strip.apply(mode="orig", font_size=28)
strip.update_text("A very long sentence " * 6, "and its provisional tail")
why = clipped()
check("phrase longue repliée sans rognure", why == "", why)


# ------------------------------------------------------------------ typing

print("\n[7] écriture animée")


class Ev:
    """Minimal stand-in for a tkinter event."""


def at(widget, x: int, y: int) -> Ev:
    ev = Ev()
    ev.x, ev.y = x, y
    ev.x_root = widget.winfo_rootx() + x
    ev.y_root = widget.winfo_rooty() + y
    return ev


def live_text() -> str:
    return ui.txt.get(ui._live_anchor, "end-1c") if ui._live_anchor else ""


ui.var_anim.set(True)
ui._apply_anim()
ui.typer.clear()
ui._live_anchor = None
ui.typer.set_speed(3)
phrase = "Today we will study the chain rule in some detail"
ui._live_update("", phrase, 1.0)
check("rien n'est écrit au premier instant", live_text() == "", repr(live_text()))
settle(ui, 4, 0.03)
mid = live_text()
check("le texte s'écrit progressivement", 0 < len(mid) < len(phrase),
      f"{len(mid)}/{len(phrase)} caractères")
settle(ui, 45, 0.03)
check("puis la phrase arrive en entier", live_text() == phrase, repr(live_text()[-22:]))

# A revision of the provisional tail must not rewind the settled head.
# `pending` never carries its own separator: `_live_update` adds it.
ui._live_update("Today we will study", "the chair", 1.0)
after = live_text()
check("une correction ne réécrit que la fin",
      after.startswith("Today we will study the cha"), repr(after))

ui.var_anim.set(False)
ui._apply_anim()
ui.typer.clear()
ui._live_anchor = None
ui._live_update("", "Tout d'un coup", 1.0)
check("animation coupée : tout s'affiche d'un bloc", live_text() == "Tout d'un coup",
      repr(live_text()))
ui.var_anim.set(True)
ui._apply_anim()
ui.typer.clear()
ui.typer.set_speed(10)

# ------------------------------------------------------------- mouse resize

print("\n[8] bandeau redimensionné à la souris")
strip.apply(mode="both", primary="trad", font_size=28, width_pct=60, anchor="bottom")
settle(ui)

w0 = strip.winfo_width()
strip._grab(at(strip, w0 - 3, strip.winfo_height() // 2))
check("bord droit reconnu", strip._grip == "e", repr(strip._grip))
strip._move(at(strip, w0 + 117, strip.winfo_height() // 2))
settle(ui)
check("largeur suivie à la souris", strip.winfo_width() > w0 + 80,
      f"{w0} -> {strip.winfo_width()}")
check("largeur en % mise à jour", strip.width_pct > 60, f"{strip.width_pct} %")
strip._release(at(strip, 0, 0))

f0, h0 = strip.font_size, strip.winfo_height()
strip._grab(at(strip, strip.winfo_width() // 2, h0 - 3))
check("bord bas reconnu", strip._grip == "s", repr(strip._grip))
strip._move(at(strip, strip.winfo_width() // 2, h0 + 57))
settle(ui)
check("taille du texte suivie à la souris", strip.font_size > f0,
      f"{f0} -> {strip.font_size} px")
strip._release(at(strip, 0, 0))

mid_ev = at(strip, strip.winfo_width() // 2, strip.winfo_height() // 2)
check("le milieu déplace au lieu de redimensionner", strip._zone(mid_ev) == "")
check("coin reconnu", strip._zone(at(strip, 2, 2)) == "nw")

ui.open_settings()
settle(ui)
strip._grab(at(strip, strip.winfo_width() - 3, strip.winfo_height() // 2))
strip._move(at(strip, strip.winfo_width() - 123, strip.winfo_height() // 2))
strip._release(at(strip, 0, 0))
settle(ui)
check("les réglages suivent le redimensionnement",
      ui.settings_win.sliders["width_pct"].get() == strip.width_pct,
      f"curseur {ui.settings_win.sliders['width_pct'].get()} / bandeau {strip.width_pct}")
check("curseur de vitesse d'écriture présent", hasattr(ui.settings_win, "sl_speed"))
ui.settings_win.sl_speed.set(2)
ui.set_type_speed(2)
check("vitesse d'écriture réglable", ui.typer.catch_up_ms > 700, f"{ui.typer.catch_up_ms} ms")
ui.set_type_speed(8)

# ---------------------------------------------------------------- targets

print("\n[9] langues de traduction")
check("trois cibles proposées",
      [t[1] for t in translate.TARGETS] == ["fr", "en", "zh"],
      str(translate.TARGETS))
check("NLLB les connaît toutes",
      all(translate.FLORES.get(code) for _n, code in translate.TARGETS))
ui.cb_target.current(1)
ui._target_chosen(1)
settle(ui, 1)
check("cible anglaise retenue", ui.target_lang == "en")
check("volet de droite renommé", ui.bg.itemcget(ui.cap_trad, "text") == "ANGLAIS",
      ui.bg.itemcget(ui.cap_trad, "text"))
ui.cb_target.current(0)
ui._target_chosen(0)
settle(ui, 1)
check("retour au français", ui.bg.itemcget(ui.cap_trad, "text") == "FRANÇAIS")

# ---------------------------------------------------------------- backdrop

print("\n[10] fond quadrillé réactif")
bg = ui.bg
grid = bg.find_withtag("grid")
check("quadrillage dessiné", len(grid) > 10, f"{len(grid)} lignes")
check("halo prêt", len(bg.find_withtag("halo")) == wid.SquareBg.RINGS)
order = list(bg.find_all())
front = bg.find_withtag("fg")
check("le texte reste au-dessus du fond",
      min(order.index(i) for i in front) > max(order.index(i) for i in grid))

before = bg.itemcget(grid[0], "fill")
ui._pick_grid_color("#3b82f6")
settle(ui, 2)
after = bg.itemcget(bg.find_withtag("grid")[0], "fill")
check("palette appliquée", after != before, f"{before} -> {after}")

# The swatch row became one dot plus a wheel; the preset ring inside the
# popup is what replaces the old row, so that is what gets clicked.
ui.sw_grid._chosen(wid.GRID_COLORS[4][1])
check("choisir une couleur dans la roue",
      ui.grid_color == wid.GRID_COLORS[4][1], ui.grid_color)
check("la roue rend une couleur au centre du disque",
      wid.wheel_color(150, 75, 40) is not None)
check("et rien en dehors du disque",
      wid.wheel_color(150, 2, 2) is None)
ui._pick_grid_color(wid.GRID_DEFAULT)
ui.sw_grid.set(wid.GRID_DEFAULT)
# The backdrop starts on the copy's own accent -- red for the stable build,
# blue for the research one -- so a window says which it is at a glance.
check("le fond part sur l-accent de la copie",
      wid.GRID_DEFAULT == wid.ACCENT, wid.GRID_DEFAULT)
check("et cet accent depend du dossier",
      (wid.ACCENT == "#5386cf") if wid._IS_BETA else (wid.ACCENT == "#cf5a53"),
      "beta" if wid._IS_BETA else "stable")

bg._on_motion(at(bg, 320, 24))
check("les voisines s'allument au passage", len(bg._flares) > 0, str(len(bg._flares)))
settle(ui, 26, 0.03)
check("et s'éteignent toutes seules", not bg._flares, str(len(bg._flares)))


# ------------------------------------------------------- live translation

print("\n[11] traduction en cours de phrase")


class FakeTr:
    """Stands in for NLLB: slow enough to be overtaken, loud about its calls."""

    def __init__(self, delay=0.12):
        self.delay = delay
        self.calls = []

    def translate(self, text, src, beams=4, prefix="", leash=0):
        self.calls.append((text, beams, prefix))
        time.sleep(self.delay)
        return (prefix + " " if prefix else "") + text.upper()


LT = translate.LiveTranslator
SRC = "one two three four five six seven eight nine ten"

pol = LT(FakeTr(), lambda *a: None, lambda *a: None)
first = pol._advance("Aujourd'hui nous allons etudier la chimie.", SRC, "en")
check("le premier brouillon s'affiche tout de suite",
      first[1] == "Aujourd'hui nous allons etudier la", str(first))
check("la fin inventee est retiree", "chimie" not in "".join(first), str(first))
grown = pol._advance("Aujourd'hui nous allons etudier la chimie des solutions.",
                     SRC, "en")
check("ce qui etait a l'ecran est tenu pour acquis",
      grown[0] == "Aujourd'hui nous allons etudier la", str(grown))
check("seule la suite est nouvelle", grown[1] == "chimie des", str(grown))
check("rien n'est jamais retire",
      pol._advance("Aujourd'hui nous", SRC, "en")[0].startswith(
          "Aujourd'hui nous allons etudier la chimie des"), str(pol._shown))

short = LT(FakeTr(), lambda *a: None, lambda *a: None)
short._advance("un deux trois quatre cinq six sept huit neuf dix onze douze",
               "one two three", "en")
check("l'affichage ne depasse pas ce qui a ete dit",
      len(short._shown.split()) <= 4, short._shown)
cjk = LT(FakeTr(), lambda *a: None, lambda *a: None)
cjk._advance("un deux trois quatre cinq six sept huit", "今天我们学习链式法则", "zh")
check("le rythme du chinois est compte en caracteres",
      len(cjk._shown.split()) <= 6, cjk._shown)

pol.reset()
check("une nouvelle phrase repart de zero", pol._shown == "", repr(pol._shown))
check("et change de numero de phrase", pol._epoch > 0, str(pol._epoch))

check("un fragment trop court n'est pas traduit",
      (lambda w: (w.draft("Today we", "en"), w._draft)[1])(
          LT(FakeTr(), lambda *a: None, lambda *a: None)
      ) is None)
check("un fragment chinois trop court non plus",
      (lambda w: (w.draft("今天", "zh"), w._draft)[1])(
          LT(FakeTr(), lambda *a: None, lambda *a: None)
      ) is None)

# The translation already shown must be handed to the decoder to continue.
told: list = []
cont = LT(FakeTr(delay=0.0), lambda s, t: told.append((s, t)), lambda *a: None)
cont.start()
cont.draft("one two three four", "en")
time.sleep(0.4)
cont.draft("one two three four five six", "en")
time.sleep(0.4)
check("le decodeur recoit le texte deja affiche a continuer",
      any(p for _t, _b, p in cont.tr.calls), str(cont.tr.calls))
check("et il n'a que la suite a ecrire", len(told) >= 2 and told[-1][0] != "",
      str(told[-1:]))

# A draft of a sentence that has ended must not reach the screen.
late: list = []
racer = LT(FakeTr(delay=0.45), lambda s, t: late.append((s, t)), lambda *a: None)
racer.start()
racer.draft("one two three four", "en")
time.sleep(0.05)
racer.reset()
time.sleep(0.7)
check("un brouillon en retard d'une phrase est jete", late == [], str(late))
racer.stop()
cont.stop()

seen: list = []
fake = FakeTr()
worker = translate.LiveTranslator(
    fake,
    lambda stable, tail: seen.append(("d", stable, tail)),
    lambda seq, text: seen.append(("f", seq, text)),
    lambda msg: seen.append(("e", msg)),
)
worker.start()
for i in range(6):
    worker.draft("mot " * (i + 1), "en")
    time.sleep(0.02)
time.sleep(0.5)
drafts = [x for x in seen if x[0] == "d"]
check("les brouillons dépassés sont abandonnés", 0 < len(drafts) < 6,
      f"{len(drafts)} traduits sur 6 demandés")
check("c'est le dernier état qui est traduit",
      fake.calls[-1][0] == ("mot " * 6).strip(), fake.calls[-1][0])
check("un brouillon a deux faisceaux, abordable car il continue",
      fake.calls[-1][1] == translate.LiveTranslator.DRAFT_BEAMS,
      str(fake.calls[-1][1]))

for i in range(3):
    worker.final(i, f"phrase {i}", "en")
time.sleep(0.8)
finals = [x for x in seen if x[0] == "f"]
check("aucune phrase finale n'est perdue", len(finals) == 3, str(len(finals)))
check("une phrase finale passe en faisceau", fake.calls[-1][1] == 4)
worker.stop()


class BadTr:
    def translate(self, *a, **k):
        raise RuntimeError("boum")


answers: list = []
errors: list = []
broken = translate.LiveTranslator(
    BadTr(), lambda *a: None, lambda seq, text: answers.append((seq, text)),
    errors.append,
)
broken.start()
broken.final(7, "quelque chose", "en")
time.sleep(0.3)
check("une traduction qui échoue répond quand même", answers == [(7, "")], str(answers))
check("et l'erreur remonte à l'écran", bool(errors), str(errors))
broken.stop()

# ------------------------------------------------------------------ pinyin

print("\n[12] pinyin")
sound = translate.pinyin("今天我们学习")
check("pinyin du chinois", sound.startswith("jīn tiān wǒ men"), sound)
check("un syllabe par caractère", len(sound.split()) == 6, sound)
check("pas de pinyin sur du japonais", translate.pinyin("今日は微分を勉強します") == "",
      translate.pinyin("今日は微分を勉強します"))
check("pas de pinyin sur de l'alphabet latin", translate.pinyin("Today we study") == "")
check("les kana distinguent le japonais du chinois",
      translate.is_chinese("学习") and not translate.is_chinese("勉強します"))

# ------------------------------------------------------------ lyrics view

print("\n[13] vue paroles")
ui.var_lyrics.set(True)
ui.tg_lyrics.refresh()
ui._apply_view()
settle(ui, 3)
check("les volets disparaissent", not ui.pane_src.winfo_ismapped())
check("la colonne paroles apparaît", ui.lyrics.winfo_ismapped())
check("texte centré", ui.lyrics.txt.tag_cget("now", "justify") == "center")

ui.lyrics.clear()
ui.lyrics.live("今天我们学习链式法则", "", "Aujourd'hui nous étudions", " la règle")
settle(ui, 2)
rows = [r for r in ui.lyrics.txt.get("1.0", "end").split("\n") if r.strip()]
check("trois lignes : pinyin, chinois, traduction", len(rows) == 3, str(rows))
check("le pinyin est au-dessus", rows[0].startswith("jīn tiān"), rows[0])
check("puis les caractères", rows[1] == "今天我们学习链式法则", rows[1])
check("puis la traduction", rows[2] == "Aujourd'hui nous étudions la règle", rows[2])
pend = ui.lyrics.txt.tag_ranges("tr_pend")
check("la fin de traduction reste provisoire",
      bool(pend) and ui.lyrics.txt.get(*pend[:2]).strip() == "la règle",
      ui.lyrics.txt.get(*pend[:2]) if pend else "aucune")

ui.lyrics.commit("今天我们学习链式法则", "Aujourd'hui nous étudions la règle")
ui.lyrics.live("The next sentence", " starts")
settle(ui, 2)
gone = ui.lyrics.txt.tag_ranges("past")
check("la phrase précédente passe en estompé",
      bool(gone) and ui.lyrics.txt.get(*gone[:2]) == "今天我们学习链式法则",
      ui.lyrics.txt.get(*gone[:2]) if gone else "aucune")
fresh = ui.lyrics.txt.tag_ranges("now")
check("et la nouvelle est en clair",
      bool(fresh) and ui.lyrics.txt.get(*fresh[:2]) == "The next sentence",
      ui.lyrics.txt.get(*fresh[:2]) if fresh else "aucune")

ui._font_size = 26
ui.lyrics.set_size(26)
settle(ui, 2)
check("la taille suit A+ / A−",
      ui.lyrics.txt.tag_cget("now", "font") != ui.lyrics.txt.tag_cget("tr", "font"))
ui._font_size = 18
ui.lyrics.set_size(18)

# -------------------------------------------------------- small window

print("\n[14] petite fenêtre")


def overflowing() -> list:
    """Widgets that stick out of the window."""
    out = []
    width, height = ui.winfo_width(), ui.winfo_height()
    for child in ui.bg.place_slaves():
        if not child.winfo_ismapped():
            continue
        if (child.winfo_x() + child.winfo_width() > width + 1
                or child.winfo_y() + child.winfo_height() > height + 1):
            out.append(f"{child.winfo_class()}@{child.winfo_x()},{child.winfo_y()}")
    return out


check("la limite descend sous 400 px", ui.minsize()[0] <= 400, str(ui.minsize()))
ui.var_lyrics.set(False)
ui.tg_lyrics.refresh()
ui._apply_view()
ui.geometry("420x300")
settle(ui, 5, 0.05)
check("la carte de réglages s'efface", not ui.card.winfo_ismapped())
check("un bouton démarrer compact la remplace", ui.btn_mini.winfo_ismapped())
check("le texte occupe toute la place", ui.pane_src.winfo_ismapped())
check("rien ne déborde à 420x300", not overflowing(), str(overflowing()))

ui.geometry("600x430")
settle(ui, 5, 0.05)
check("volets empilés quand c'est étroit",
      ui.pane_fr.winfo_y() > ui.pane_src.winfo_y() + 10
      and abs(ui.pane_fr.winfo_x() - ui.pane_src.winfo_x()) < 3,
      f"src {ui.pane_src.winfo_x()},{ui.pane_src.winfo_y()}  "
      f"fr {ui.pane_fr.winfo_x()},{ui.pane_fr.winfo_y()}")
check("rien ne déborde à 600x430", not overflowing(), str(overflowing()))

ui.geometry("1140x760")
settle(ui, 5, 0.05)
check("la carte revient en grand", ui.card.winfo_ismapped())
check("volets côte à côte de nouveau",
      abs(ui.pane_fr.winfo_y() - ui.pane_src.winfo_y()) < 3)
check("rien ne déborde à 1140x760", not overflowing(), str(overflowing()))


# ------------------------------------------- strip: live translation, pinyin

print("\n[15] bandeau : traduction en cours et pinyin")
strip.apply(mode="both", primary="trad", font_size=28, width_pct=76, show_prev=True)
strip.commit_sentence("今天我们学习链式法则", "Aujourd'hui nous etudions.")
strip.update_text("它告诉我们", "如何求导")
strip.update_translation("Elle nous dit", "comment deriver")
settle(ui, 2)
small, big = strip._slots()
low = "".join(t for t, _tag in big)
check("le brouillon de traduction passe dans le bandeau",
      "Elle nous dit" in low, low[:60])
check("sa fin reste provisoire",
      any(tag == "pend" for _t, tag in big), str([tag for _t, tag in big]))
check("pas de pinyin au-dessus du français", strip._sound(big) == "",
      strip._sound(big))

strip.apply(primary="orig")
settle(ui, 2)
small, big = strip._slots()
check("pinyin au-dessus du chinois", strip._sound(big).startswith("tā gào sù"),
      strip._sound(big))
check("et il est bien à l'écran", "tā gào sù" in strip.txt.get("1.0", "end"),
      strip.txt.get("1.0", "end")[:50])

h_with, need_with = strip.winfo_height(), strip._needed_height()
strip.update_text("It tells us", " how to differentiate")
settle(ui, 3)
check("la ligne de pinyin disparaît avec le chinois",
      strip._needed_height() < need_with,
      f"{need_with} -> {strip._needed_height()} px nécessaires")
check("mais le bandeau ne rétrécit pas en cours de phrase",
      strip.winfo_height() == h_with, f"{h_with} -> {strip.winfo_height()}")

strip.apply(primary="trad")
strip.commit_sentence("Fin de phrase.", "Fin de phrase.")
settle(ui, 2)
check("le brouillon est oublié à la fin de la phrase",
      strip._trad_live == ("", ""), str(strip._trad_live))
check("la traduction définitive prend sa place",
      "".join(t for t, _tag in strip._slots()[1]) == "Fin de phrase.",
      "".join(t for t, _tag in strip._slots()[1]))
strip.apply(mode="both", primary="trad", font_size=28)

# ------------------------------------------------------------------ captures

strip.apply(mode="both", primary="trad", font_size=28, width_pct=76)
strip.commit_sentence(
    "Today we will study the chain rule.",
    "Aujourd'hui nous allons étudier la règle de dérivation en chaîne.",
)
strip.update_text("今日は微分を勉強します", "これは重要です")
settle(ui, 4)

try:
    from PIL import ImageGrab

    # ImageGrab captures the screen, so the window has to actually be on top.
    ui.attributes("-topmost", True)
    ui.lift()
    ui.focus_force()
    settle(ui, 12, 0.08)
    # Walk the pointer across the backdrop so the halo and a few lit cells are
    # in the picture: a still of an idle grid shows none of the effect.
    for step in range(7):
        ui.bg._on_motion(at(ui.bg, 300 + step * 26, 150 + step * 9))
        settle(ui, 1, 0.012)
    # Include the window frame: the title bar is part of what is being
    # judged now that it is painted in the app's colour instead of white.
    box = (ui.winfo_rootx() - 10, ui.winfo_rooty() - 40,
           ui.winfo_rootx() + ui.winfo_width() + 10,
           ui.winfo_rooty() + ui.winfo_height() + 10)
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "fenetre.png"))

    ui.settings_win.lift()
    settle(ui, 6, 0.08)
    box = (ui.settings_win.winfo_rootx() - 2, ui.settings_win.winfo_rooty() - 28,
           ui.settings_win.winfo_rootx() + ui.settings_win.winfo_width() + 2,
           ui.settings_win.winfo_rooty() + ui.settings_win.winfo_height() + 2)
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "reglages.png"))

    strip.lift()
    settle(ui, 6, 0.08)
    pad = 26
    box = (max(0, strip.winfo_rootx() - pad), max(0, strip.winfo_rooty() - pad),
           strip.winfo_rootx() + strip.winfo_width() + pad,
           strip.winfo_rooty() + strip.winfo_height() + pad)
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "overlay.png"))
    # The lyrics column, and the window shrunk to a corner of the screen.
    # Both float above the main window, and ImageGrab photographs the screen.
    for floater in (ui.settings_win, ui.overlay):
        if floater is not None:
            floater.withdraw()
    ui.lift()
    ui.var_lyrics.set(True)
    ui.tg_lyrics.refresh()
    ui._apply_view()
    ui.lyrics.clear()
    ui.lyrics.commit("The derivative of a composite function.",
                     "La derivee d'une fonction composee.")
    ui.lyrics.commit("今天我们学习链式法则",
                     "Aujourd'hui nous etudions la regle de derivation en chaine.")
    ui.lyrics.live("它告诉我们如何对复合函数求导", "，这很重要",
                   "Elle nous dit comment deriver", " une fonction composee")
    settle(ui, 10, 0.05)
    box = (ui.winfo_rootx(), ui.winfo_rooty(),
           ui.winfo_rootx() + ui.winfo_width(), ui.winfo_rooty() + ui.winfo_height())
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "paroles.png"))

    ui.var_lyrics.set(False)
    ui.var_archive.set(True)
    ui._apply_view()
    settle(ui, 8, 0.05)
    box = (ui.winfo_rootx(), ui.winfo_rooty(),
           ui.winfo_rootx() + ui.winfo_width(), ui.winfo_rooty() + ui.winfo_height())
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "transcriptions.png"))
    ui.var_archive.set(False)
    ui.var_lyrics.set(True)
    ui._apply_view()
    settle(ui, 4, 0.04)

    # A geometry() request is honoured by the window manager a few cycles
    # later; grabbing before that photographs the old, large rectangle.
    ui.geometry("430x330")
    ui.update_idletasks()
    settle(ui, 14, 0.06)
    ui.update_idletasks()
    box = (ui.winfo_rootx(), ui.winfo_rooty(),
           ui.winfo_rootx() + ui.winfo_width(), ui.winfo_rooty() + ui.winfo_height())
    print(f"       petit.png : {box[2]-box[0]}x{box[3]-box[1]}")
    ImageGrab.grab(bbox=box).save(os.path.join(OUT, "petit.png"))
    ui.geometry("1140x760")
    ui.var_lyrics.set(False)
    ui.tg_lyrics.refresh()
    ui._apply_view()
    for floater in (ui.settings_win, ui.overlay):
        if floater is not None:
            floater.deiconify()
    settle(ui, 3)
    print(f"       captures dans {OUT}")
except Exception as exc:
    print(f"       capture impossible : {exc}")

# Settings survive a close/reopen, and closing from the strip unticks the chip.
ui.settings_win.close()
settle(ui)
check("réglages refermés", ui.settings_win is None)
strip.apply(font_size=36, mode="trad")
ui.overlay.close()
settle(ui)
check("fermeture depuis l'overlay", ui.overlay is None and not ui.var_overlay.get())
ui.var_overlay.set(True)
ui.tg_overlay.refresh()
ui._toggle_overlay()
settle(ui)
check("réglages conservés à la réouverture",
      ui.overlay.font_size == 36 and ui.overlay.mode == "trad",
      f"{ui.overlay.font_size}px, mode {ui.overlay.mode}")

# ------------------------------------------------- the transcripts tab

print("\n[16] onglet transcriptions")
import archive  # noqa: E402

check("une date de dossier devient lisible",
      archive.pretty("2026-03-09_14h05") == "9 mars, 14h05",
      archive.pretty("2026-03-09_14h05"))
check("un nom inattendu est laissé tel quel",
      archive.pretty("brouillon") == "brouillon")

fake_root = os.path.join(OUT, "_sessions")
os.makedirs(os.path.join(fake_root, "2026-03-09_14h05"), exist_ok=True)
os.makedirs(os.path.join(fake_root, "2026-03-10_09h00"), exist_ok=True)
io.open(os.path.join(fake_root, "2026-03-09_14h05", "transcription.md"),
        "w", encoding="utf-8").write(
    "# Cours du 09/03/2026 14:05\n\n- Source : Haut-parleurs\n"
    "- Modèle : large-v3-turbo\n- Mode : transcription + traduction (français)\n"
    "\n---\n"
    "\n**[00:00:04]** *(zh)*\n\n> 今天我们学习链式法则\n\n"
    "Aujourd'hui nous étudions la règle de dérivation.\n"
    "\n**[00:00:19]** *(zh)*\n\n> 它告诉我们如何求导\n\n"
    "Elle nous dit comment dériver.\n"
)
io.open(os.path.join(fake_root, "2026-03-10_09h00", "transcription.md"),
        "w", encoding="utf-8").write(
    "# Cours du 10/03/2026 09:00\n\n- Mode : transcription seule\n\n---\n"
    "\n**[00:00:02]** *(en)*\n\nThe derivative of a composite function.\n"
)

sessions = archive.load(fake_root)
check("les cours sont listés du plus récent au plus ancien",
      [x.stamp for x in sessions]
      == ["2026-03-10_09h00", "2026-03-09_14h05"], str([x.stamp for x in sessions]))
chinese = sessions[1]
check("les phrases sont relues", len(chinese.entries) == 2,
      str(len(chinese.entries)))
check("l'heure est relue", chinese.entries[0].time == "00:00:04",
      chinese.entries[0].time)
check("l'original est relu sans son chevron",
      chinese.entries[0].original == "今天我们学习链式法则",
      chinese.entries[0].original)
check("la traduction est relue à part",
      chinese.entries[0].translation
      == "Aujourd'hui nous étudions la règle de dérivation.",
      chinese.entries[0].translation)
check("un cours sans traduction se relit aussi",
      sessions[0].entries[0].original == "The derivative of a composite function."
      and sessions[0].entries[0].translation == "",
      str(sessions[0].entries[0].original))
check("les réglages du cours sont relus",
      any("large-v3-turbo" in h for h in chinese.header), str(chinese.header))

view = archive.ArchiveView(ui, fake_root, size=14)
view.place(x=0, y=0, width=900, height=420)
view.refresh()
settle(ui, 3)
check("la liste est remplie", len(view.listing._items) == 2,
      str(len(view.listing._items)))
check("le plus récent est ouvert", view.current.stamp == "2026-03-10_09h00",
      view.current.stamp)
shown = view.txt.get("1.0", "end")
check("le cours s'affiche sans balises Markdown",
      "**" not in shown and ">" not in shown, shown[:70])
# The drawn list is driven by index, not by Listbox selection commands.
view.listing.select(1)
view._on_pick()
settle(ui, 2)
check("choisir un cours dans la liste l'ouvre",
      view.current.stamp == "2026-03-09_14h05", view.current.stamp)
check("le pinyin accompagne le chinois",
      "jīn tiān" in view.txt.get("1.0", "end"),
      view.txt.get("1.0", "end")[:80])
check("la traduction est sous l'original",
      "Aujourd'hui nous étudions la règle de dérivation." in
      view.txt.get("1.0", "end"))

check("le champ annonce ce qu'il fait", view.q.get() == view.HINT, view.q.get())
view._clear_hint()          # what focusing the box does
check("et il se vide quand on y écrit", view.q.get() == "", view.q.get())
view.q.insert(0, "dériver")
view._on_query()
settle(ui, 2)
check("la recherche traverse tous les cours",
      len(view.listing._items) == 1
      and view.current.stamp == "2026-03-09_14h05",
      f"{len(view.listing._items)} cours")
check("et ne garde que les phrases trouvées",
      "comment dériver" in view.txt.get("1.0", "end")
      and "链式法则" not in view.txt.get("1.0", "end"),
      view.txt.get("1.0", "end")[:80])
view.q.delete(0, "end")
view.q.insert(0, "introuvable")
view._on_query()
settle(ui, 2)
check("rien trouvé se dit", len(view.listing._items) == 0
      and "Aucune" in view.txt.get("1.0", "end"))
asked: list = []
view.on_open_folder = lambda p: asked.append(p)
view._open_folder()
check("le dossier reste accessible depuis l'onglet", len(asked) == 1, str(asked))
view.destroy()

import launcher  # noqa: E402

os.environ["TCL_LIBRARY"] = r"C:aux\_MEI\_tcl_data"
os.environ["PATH_ORIG"] = "C:\vrai"
clean = launcher.child_env()
check("le lanceur ne transmet pas le Tcl de son propre paquet",
      "TCL_LIBRARY" not in clean, str(clean.get("TCL_LIBRARY")))
check("et rend au PATH sa valeur d'origine",
      clean.get("PATH") == "C:\vrai" and "PATH_ORIG" not in clean,
      str(clean.get("PATH")))
del os.environ["TCL_LIBRARY"], os.environ["PATH_ORIG"]

check("l'onglet est un troisième affichage, pas un quatrième bouton",
      hasattr(ui, "tg_archive") and not hasattr(ui, "btn_folder"))
ui.var_lyrics.set(True)
ui._apply_view()
settle(ui, 2)
ui.var_archive.set(True)
ui._apply_view()
settle(ui, 3)
check("ouvrir les transcriptions referme les paroles",
      ui.transcripts.winfo_ismapped() and not ui.lyrics.winfo_ismapped()
      and not ui.var_lyrics.get())
ui.var_lyrics.set(True)
ui._apply_view()
settle(ui, 3)
check("et revenir aux paroles referme les transcriptions",
      ui.lyrics.winfo_ismapped() and not ui.transcripts.winfo_ismapped()
      and not ui.var_archive.get())
ui.var_lyrics.set(False)
ui._apply_view()
settle(ui, 2)
check("les deux volets reviennent", ui.pane_src.winfo_ismapped())

print("")
print("[17] onde sonore et fondu du texte")
import time as _time
import numpy as _np

_wv = wid.Wave(ui, height=36)
_sil = _np.zeros(1024, dtype=_np.float32)
_voice = (0.05 * _np.sin(_np.linspace(0, 120, 1024))
          * _np.hanning(1024)).astype(_np.float32)

_wv.set(_sil, 0.0)
check("le silence est une ligne plate", max(_wv._bars) < 0.02)
_wv.set(_voice, 0.05)
_shape = list(_wv._bars)
_steps = len({round(v, 2) for v in _shape})
check("la parole dessine une onde, pas une barre",
      max(_shape) > 0.9 and _steps > 8, "%d hauteurs distinctes" % _steps)
check("l-onde est bien peinte", len(_wv.find_all()) >= _wv.COLS)
_wv.mode = "spectrum"
_wv.set(_voice, 0.05)
check("le clic donne un spectre, pas la meme image",
      any(abs(a - b) > 0.05 for a, b in zip(_shape, _wv._bars)))
_wv.mode = "wave"
_wv.set((_voice * 12).astype(_np.float32), 0.6)
for _ in range(40):
    _wv.set(_voice, 0.05)
check("un pic fort ne rend pas la parole invisible ensuite",
      max(_wv._bars) > 0.5, "%.2f du plein" % max(_wv._bars))
_wv.set(None, 0.5)
check("sans echantillons, le niveau seul suffit encore", max(_wv._bars) > 0.4)
_wv.destroy()

def _pump(ms):
    _end = _time.monotonic() + ms / 1000.0
    while _time.monotonic() < _end:
        ui.update()
        _time.sleep(0.004)

import inspect as _inspect
_src = _inspect.getsource(app_mod.App.__init__)
import overlay as ov_mod
_ovsrc = _inspect.getsource(ov_mod.SubtitleOverlay.__init__)
check("la vitesse par defaut est celle demandee",
      "self.type_speed = 2" in _src)
check("l-animation n-a plus de bouton",
      ui.tg_anim not in ui._chips_l and ui.var_anim.get())
check("demarrer n-ecrit pas d-audio sur le disque",
      app_mod.RECORD_AUDIO is False)
check("le bandeau s-ouvre petit, etroit et transparent",
      (ov_mod.SubtitleOverlay.__init__.__doc__ or "") is not None
      and all(v in _ovsrc for v in ('"font_size", 12', '"width_pct", 42',
                                    '"opacity", 70')))
ui.set_type_speed(10)
check("et le reglage 10 pilote les deux typewriters",
      ui.typer.catch_up_ms == wid.Typewriter.SPEEDS[9]
      and ui.typer_tr.catch_up_ms == wid.Typewriter.SPEEDS[9]
      and ui.typer.catch_up_ms <= 120,
      "%d ms" % ui.typer.catch_up_ms)
_tp = wid.Typewriter(ui, lambda c, pz: None, speed=10)
_tp.set_target("Bonjour le", " monde")
# Long enough to outlast the reveal (110 ms at speed 10) and the 170 ms fade
# that follows it, or the last burst is still brightening when we look.
_spans = []
for _ in range(10):
    _pump(22)
    _spans.append(_tp.fade_span())
_seen = [sp for sp in _spans if sp is not None]
# Brightness must rise, but only within one run: a second burst legitimately
# starts a new one, and demanding one rising sequence over the whole sample
# failed on exactly that.
_pairs = [
    (a, b) for a, b in zip(_seen, _seen[1:])
    if a[0] == b[0] and a[1] == b[1]
]
check("le texte neuf monte depuis le fond",
      len(_seen) >= 3 and _pairs and all(b[2] > a[2] for a, b in _pairs)
      and all(0.0 <= sp[2] < 1.0 for sp in _seen),
      " ".join("%.2f" % sp[2] for sp in _seen))
# Well past the reveal and one whole fade, so "it clears" is about the fade
# ending and not about where the sampling window happened to stop.
_pump(2 * wid.Typewriter.FADE_MS)
check("et le fondu s-eteint une fois fini", _tp.fade_span() is None)
check("a la vitesse 10 tout est a l-ecran en 150 ms",
      _tp._shown >= len(_tp._target) - 2,
      "%d/%d" % (_tp._shown, len(_tp._target)))
_slow = wid.Typewriter(ui, lambda c, pz: None, speed=1)
_slow.set_target("x" * 120, "")
_pump(60)
_a = _slow.fade_span()
_pump(40)
_b = _slow.fade_span()
check("une rafale etalee s-eclaircit d-un bloc, sans bandes",
      _a is not None and _b is not None and _b[0] == _a[0] and _b[1] > _a[1])

print("")
print("[18] supprimer un cours, et le logo")
import tempfile as _tf
import shutil as _sh

_tmp = _tf.mkdtemp(prefix="cours-live-test-suppression-")


def _make(stamp, phrase):
    _d = os.path.join(_tmp, stamp)
    os.makedirs(_d, exist_ok=True)
    with io.open(os.path.join(_d, "transcription.md"), "w",
                 encoding="utf-8") as _fh:
        _fh.write("# Cours\n- Source : test\n\n---\n\n"
                  "**[00:00:01]** *(en)*\n" + phrase + "\n")
    return _d


_a = _make("2026-03-09_14h05", "Hello world")
_b = _make("2026-03-10_09h00", "Second lecture")

_busy = {"stamp": None}


class _Box:
    """Stands in for widgets.ask so the flow runs without opening a card.

    The deletion no longer goes through tkinter's messagebox: a system dialog
    is white, square and in another typeface, so it read as a different
    programme speaking. One stub now covers both shapes, told apart the way
    the real function tells them apart -- a notice has no cancel button.
    """

    def __init__(self):
        self.answer = True
        self.info = []
        self.errors = []
        self.asked = []

    def __call__(self, parent, title, body, *, ok="Confirmer", cancel="Annuler",
                 danger=False, page=None):
        if cancel is None:
            (self.errors if "impossible" in title.lower() else self.info).append(body)
            return True
        self.asked.append(body)
        return self.answer


_box = _Box()
_real_box = wid.ask
wid.ask = _box

_av = archive.ArchiveView(ui, _tmp, page=wid.PAGE, size=13,
                          busy_stamp=lambda: _busy["stamp"])
_av.refresh()
check("les deux cours de test sont la", len(_av._shown()) == 2)
check("le bouton de suppression existe", hasattr(_av, "btn_delete"))

# a lecture being transcribed must not be deletable
_busy["stamp"] = _av.current.stamp
_av._delete()
check("un cours en cours de transcription est protege",
      bool(_box.info) and len(archive.load(_tmp)) == 2)
_busy["stamp"] = None

# saying no must change nothing
_box.answer = False
_av._delete()
check("repondre non ne supprime rien",
      len(_box.asked) == 1 and len(archive.load(_tmp)) == 2)
check("la demande annonce la corbeille", "corbeille" in _box.asked[0])

# saying yes recycles it and the list follows
_box.answer = True
_gone = _av.current.stamp
_av._delete()
_left = archive.load(_tmp)
check("repondre oui met le cours a la corbeille",
      len(_left) == 1 and _left[0].stamp != _gone,
      "reste %s" % (_left[0].stamp if _left else "rien"))
check("et la vue se cale sur le voisin, sans erreur",
      _av.current is not None and _av.current.stamp == _left[0].stamp
      and not _box.errors)

wid.ask = _real_box
_av.destroy()
_sh.rmtree(_tmp, ignore_errors=True)

_ico = os.path.join(os.path.dirname(os.path.abspath(app_mod.__file__)),
                    "assets", "logo.ico")
check("le logo est livre avec le programme", os.path.exists(_ico))
_ok_ico = True
try:
    ui.iconbitmap(default=_ico)
except Exception:
    _ok_ico = False
check("Tk accepte le logo comme icone", _ok_ico)
check("le build de l-exe le reprend",
      "--icon" in _inspect.getsource(launcher.build))

# The icon has to be ON the window, not merely registered as a default:
# `iconbitmap(default=...)` alone left WM_GETICON answering 0 and the taskbar
# kept showing Tk's own feather.
if os.name == "nt":
    import ctypes as _ct

    def _icon_of(_win):
        _win.update_idletasks()
        _top = _ct.windll.user32.GetAncestor(int(_win.winfo_id()), 2)
        return _ct.windll.user32.SendMessageW(_top, 0x007F, 1, 0)

    check("la fenetre porte vraiment l-icone", _icon_of(ui) != 0)
    _sw = ov_mod.SettingsWindow(ui, strip)
    check("la fenetre de reglages aussi", _icon_of(_sw) != 0)
    _sw.destroy()
    _buf = _ct.c_wchar_p()
    _rc = _ct.windll.shell32.GetCurrentProcessExplicitAppUserModelID(
        _ct.byref(_buf)
    )
    check("le programme a son identite dans la barre des taches",
          _rc == 0 and "cours-live" in (_buf.value or ""),
          _buf.value if _rc == 0 else "non definie")


print("")
print("[19] le glossaire")
import types as _types
import tkinter as tk  # noqa: E402

check("une liste collee est pliee en une ligne",
      app_mod.as_hotwords("Naruto" + chr(10) + "Sasuke, Konoha;  Hokage  ")
      == "Naruto, Sasuke, Konoha, Hokage")
check("un glossaire vide ne donne rien", app_mod.as_hotwords("  " + chr(10)) == "")

check("la puce existe et est dans la rangee",
      ui.btn_gloss in ui._chips_l)

# The real file must not be touched by the suite.
_saved_path = app_mod.GLOSSARY_PATH
_tmpdir = _tf.mkdtemp(prefix="gloss_")
app_mod.GLOSSARY_PATH = os.path.join(_tmpdir, "glossaire.txt")
try:
    ui.transcriber = _types.SimpleNamespace(context="dejala")
    ui.open_glossary()
    _win = ui.gloss_win
    check("la fenetre s-ouvre", _win is not None and _win.winfo_exists())
    ui.open_glossary()
    check("et une seule fois", ui.gloss_win is _win)

    def _find_text(node):
        if isinstance(node, tk.Text):
            return node
        for kid in node.winfo_children():
            got = _find_text(kid)
            if got is not None:
                return got
        return None

    _box = _find_text(_win)
    check("elle contient une zone de saisie", _box is not None)

    # An empty glossary must leave the model exactly as it was.
    check("vide, aucun terme n-est impose", ui.transcriber.context == "")

    _box.insert("1.0", "Sasuke" + chr(10) + "Konoha, Hokage")

    def _pill(node, label):
        """The real button, so the real handler is what gets tested."""
        if isinstance(node, wid.Pill) and getattr(node, "_text", "") == label:
            return node
        for kid in node.winfo_children():
            got = _pill(kid, label)
            if got is not None:
                return got
        return None

    _apply = _pill(_win, "Appliquer")
    check("le bouton Appliquer existe", _apply is not None)
    _apply.command()

    check("appliquer renseigne le modele",
          ui.transcriber.context == "Sasuke, Konoha, Hokage",
          ui.transcriber.context)
    check("et ecrit le fichier",
          os.path.exists(app_mod.GLOSSARY_PATH)
          and "Konoha" in open(app_mod.GLOSSARY_PATH, encoding="utf-8").read())
    check("qui se relit a l-identique",
          app_mod.as_hotwords(app_mod.read_glossary())
          == "Sasuke, Konoha, Hokage")
    ui.gloss_win = None
    _win.destroy()
finally:
    app_mod.GLOSSARY_PATH = _saved_path
    _sh.rmtree(_tmpdir, ignore_errors=True)
    ui.transcriber = None

# The glossary is useless if it does not reach BOTH decoders: the final one
# and, above all, the live fragments where a proper noun gets mangled.
import streaming as _st_mod
check("le decodage final recoit le glossaire",
      "hotwords=self.context" in _inspect.getsource(asr.Transcriber.transcribe))
check("les brouillons en direct aussi",
      "hotwords=self.tr.context"
      in _inspect.getsource(_st_mod.StreamingTranscriber._decode))
check("un modele recharge le reprend",
      "self.transcriber.context = as_hotwords(self.glossary)"
      in _inspect.getsource(app_mod.App._run))

ui.destroy()

print("")
print("[20] la porte vocale")
import audio as au_mod  # noqa: E402

_SR, _BLK = 16000, 512
_rng = _np.random.default_rng(11)


def _feed(sig, gate=True):
    """Run the real segmenter over a signal; answer the utterances."""
    seg = au_mod.Segmenter()
    if not gate:
        seg.gate.ready = False
    out, t = [], 0.0
    for i in range(0, len(sig) - _BLK, _BLK):
        out.extend(seg.push(sig[i:i + _BLK], t) or [])
        t += _BLK / _SR
    return out


_gate = au_mod.SpeechGate()
check("Silero est charge", _gate.ready)

# One frame must cost far less than the 32 ms it covers, or the gate would
# eat the very latency it is there to protect.
_blk = _np.zeros(_BLK, dtype=_np.float32)
for _ in range(20):
    _gate.push(_blk)
_t0 = _time.perf_counter()
for _ in range(100):
    _gate.push(_blk)
_per = (_time.perf_counter() - _t0) / 100 * 1000
check("et une trame coute une misere", _per < 5.0, "%.3f ms" % _per)

# Impacts: short loud transients on a quiet floor. The energy test opened
# twelve utterances on this signal; the gate must open none.
_imp = _rng.normal(0, 0.0015, 14 * _SR).astype(_np.float32)
for _st in range(int(0.4 * _SR), 14 * _SR - 2000, int(1.1 * _SR)):
    _d = int(0.07 * _SR)
    _env = _np.exp(-_np.linspace(0, 9, _d)).astype(_np.float32)
    _imp[_st:_st + _d] += (_rng.normal(0, 0.25, _d) * _env).astype(_np.float32)
_before = _feed(_imp, gate=False)
_after = _feed(_imp, gate=True)
check("l-energie seule se fait avoir par les impacts", len(_before) >= 5,
      "%d enonces" % len(_before))
check("la porte les refuse tous", len(_after) == 0,
      "%d enonces" % len(_after))

# Real speech must still pass, in the clear and under a hiss loud enough to
# have made the energy test deaf.
_wav = "test_en.wav"  # the suite chdirs to the project
if os.path.exists(_wav):
    import wave as _wave

    with _wave.open(_wav, "rb") as _f:
        _ch, _rate = _f.getnchannels(), _f.getframerate()
        _raw = (_np.frombuffer(_f.readframes(_f.getnframes()), dtype=_np.int16)
                .astype(_np.float32) / 32768)
    _sp = _raw.reshape(-1, _ch).mean(axis=1) if _ch > 1 else _raw
    if _rate != _SR:
        # test_en.wav is a 22 050 Hz file. Feeding it as if it were 16 kHz
        # slows it by a factor 1,378 and drops every voice by six semitones,
        # which makes both the VAD and Whisper look far worse than they are.
        from math import gcd as _gcd
        from scipy.signal import resample_poly as _rp
        _g = _gcd(_rate, _SR)
        _sp = _rp(_sp, _SR // _g, _rate // _g).astype(_np.float32)
    _sp = _sp[: 13 * _SR]
    _got = _feed(_sp, gate=True)
    _secs = sum(len(u.audio) for u in _got) / _SR
    check("la parole propre passe", len(_got) >= 1 and _secs > 2.0,
          "%d enonce(s), %.1f s" % (len(_got), _secs))

    _h = _rng.normal(0, 1, _sp.size).astype(_np.float32)
    _h *= (_np.sqrt((_sp ** 2).mean()) / _np.sqrt((_h ** 2).mean())
           / (10 ** (5 / 20)))
    _noisy = (_sp + _h).astype(_np.float32)
    _deaf = _feed(_noisy, gate=False)
    _heard = _feed(_noisy, gate=True)
    check("l-energie seule devient sourde sous le souffle", len(_deaf) == 0,
          "%d enonce(s)" % len(_deaf))
    check("la porte entend quand meme", len(_heard) >= 1,
          "%d enonce(s), %.1f s"
          % (len(_heard), sum(len(u.audio) for u in _heard) / _SR))

# Without onnxruntime the app must stay usable, never go silent.
_g2 = au_mod.SpeechGate()
_g2.ready = False
check("sans Silero la porte laisse tout passer", _g2.push(_blk) is True)

print("")
print("[20b] la fin de phrase")

_det = au_mod.TurnDetector()
check("le detecteur se charge", _det.load())

if _det.ready:
    _blk = _np.zeros(_det.WINDOW, dtype=_np.float32)
    _det.done(_blk)
    _t0 = _time.perf_counter()
    for _ in range(5):
        _det.done(_blk)
    _ms = (_time.perf_counter() - _t0) / 5 * 1000
    # It runs once per silence, off the audio thread; anything under the
    # 300 ms it has to beat is fine, and it must leave the GPU alone.
    check("et il repond assez vite pour servir", _ms < 250, "%.0f ms" % _ms)

    if os.path.exists("test_en.wav"):
        import wave as _wave

        with _wave.open("test_en.wav", "rb") as _f:
            _ch = _f.getnchannels()
            _raw = (_np.frombuffer(_f.readframes(_f.getnframes()), dtype=_np.int16)
                    .astype(_np.float32) / 32768)
        _sp = (_raw.reshape(-1, _ch).mean(axis=1) if _ch > 1 else _raw)
        # Trailing silence is what the model is given in production: the
        # detector only ever runs once the gate has stopped hearing a voice.
        _end = _np.concatenate([_sp[: int(16.6 * 16000)],
                                _np.zeros(int(0.3 * 16000), dtype=_np.float32)])
        _p_end = _det.done(_end)
        check("une phrase terminee est reconnue", _p_end > 0.5, "P = %.3f" % _p_end)

# The segmenter must honour the flag, and must not honour it when unset.
def _silence_to_close(flag, ms=1400):
    """How long a silence the segmenter waits before closing."""
    seg = au_mod.Segmenter()
    seg.gate.ready = False          # drive it on energy, deterministically
    tone = (0.2 * _np.sin(2 * _np.pi * 180
            * _np.arange(16000) / 16000)).astype(_np.float32)
    t = 0.0
    for i in range(0, tone.size, 512):
        seg.push(tone[i:i + 512], t); t += 512 / 16000
    seg.turn_done = flag
    quiet = _np.zeros(512, dtype=_np.float32)
    for k in range(int(ms / 32)):
        if seg.push(quiet, t):
            return (k + 1) * 32
        t += 512 / 16000
    return None

_fast = _silence_to_close(True)
_slow = _silence_to_close(False)
check("le drapeau raccourcit l-attente", _fast is not None and _fast <= 400,
      "%s ms" % _fast)
check("sans drapeau on garde les 900 ms", _slow is not None and _slow >= 850,
      "%s ms" % _slow)
check("le raccourci gagne bien du temps",
      _fast is not None and _slow is not None and _slow - _fast >= 400,
      "%s ms gagnes" % (None if None in (_fast, _slow) else _slow - _fast))

# Closing must clear the flag, or the next sentence inherits it.
_seg = au_mod.Segmenter()
_seg.gate.ready = False
_seg.turn_done = True
_seg._close(1.0)
check("fermer remet le drapeau a zero", _seg.turn_done is False)

# And with no model at all the old behaviour must survive untouched.
_off = au_mod.TurnDetector()
_off.ready = False
check("sans modele le detecteur ne declenche jamais",
      _off.done(_np.zeros(16000, dtype=_np.float32)) == 0.0)

# tail() is read from another thread while the audio thread appends.
_s2 = au_mod.Segmenter()
_s2._buf = [_np.full(512, i, dtype=_np.float32) for i in range(5)]
_t2 = _s2.tail(1024)
check("tail rend bien les derniers echantillons",
      _t2.size == 1024 and _t2[0] == 3 and _t2[-1] == 4)


print("")
print("[21] ce que Python coute")
import gc as _gc

check("le gel du ramasse-miettes est appele au chargement",
      "_settle_gc()" in _inspect.getsource(app_mod.App._run))

_before = _gc.get_freeze_count()
app_mod._settle_gc()
check("et il gele vraiment les objets permanents",
      _gc.get_freeze_count() > _before,
      "%d objets geles" % _gc.get_freeze_count())

# A full pass must now be free. Before the freeze it was measured at 38 ms,
# a hiccup landing mid-sentence for no benefit: none of those objects is
# ever freed.
_p = []
for _ in range(15):
    _a = _time.perf_counter()
    _gc.collect(2)
    _p.append((_time.perf_counter() - _a) * 1000)
_p.sort()
check("une collecte complete ne coute plus rien", _p[len(_p) // 2] < 5.0,
      "%.2f ms" % _p[len(_p) // 2])


print("")
print("[22] chaque copie porte le nom de son dossier")
import launcher as _lnch

_folder = os.path.basename(os.path.dirname(os.path.abspath(app_mod.__file__)))
check("le programme prend le nom de son dossier",
      app_mod.APP_NAME == _folder, app_mod.APP_NAME)
check("l-exe construit portera ce nom",
      _lnch.app_name(os.path.dirname(os.path.abspath(app_mod.__file__)))
      == _folder, _folder + ".exe")
check("rien n-est code en dur dans le build",
      '"--name", app_name(root)' in _inspect.getsource(_lnch.build))
# `ui` is long destroyed by this point, so the title is read from the source.
check("la barre de titre le porte aussi",
      'self.title(f"{APP_NAME}' in _inspect.getsource(app_mod.App.__init__))

# Two copies side by side must not share one taskbar button, or the whole
# point -- telling at a glance which one is running -- is lost.
_ident = _inspect.getsource(app_mod._own_taskbar_identity)
check("et l-identite de la barre des taches en decoule",
      "APP_NAME.replace" in _ident and '"cours-live.%s"' in _ident)
print("")
print("[23] la politique d-affichage")


class _FakeTr:
    """Just enough transcriber for the policy logic."""
    locked = "en"
    context = ""
    model = None


def _words(*spans):
    return [_st_mod.Word(t, a, b) for t, a, b in spans]


check("LocalAgreement reste la politique par defaut",
      _st_mod.StreamingTranscriber.POLICY == "agreement")

# AlignAtt: commit what ended before the edge zone, hold the rest.
_st = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5)
_st._decode = lambda a: _words(("un", 0.0, 1.0), ("deux", 1.0, 2.0),
                               ("trois", 2.0, 2.9))
_st.step(_np.zeros(int(3.0 * 16000), dtype=_np.float32))
check("alignatt fige ce qui est loin du bord",
      _st.state.committed_text == "un deux", _st.state.committed_text)
check("et retient ce qui touche le bord",
      _st.state.pending_text == "trois", _st.state.pending_text)

# LocalAgreement needs the same word twice before it commits anything.
_st2 = _st_mod.StreamingTranscriber(_FakeTr())
_st2._decode = lambda a: _words(("un", 0.0, 1.0), ("deux", 1.0, 2.0))
_buf = _np.zeros(int(3.0 * 16000), dtype=_np.float32)
_st2.step(_buf)
check("agreement ne fige rien au premier decodage",
      _st2.state.committed_text == "", _st2.state.committed_text or "(rien)")
_st2.step(_buf)
check("et fige quand deux decodages concordent",
      _st2.state.committed_text == "un deux", _st2.state.committed_text)

# Measured on 25 real utterances: at every margin AlignAtt cost more WER than
# it saved in latency, so the default must not drift to it by accident.
check("la marge par defaut reste celle qui a ete mesuree",
      abs(_st_mod.StreamingTranscriber.MARGIN - 0.8) < 1e-9,
      "%.2f s" % _st_mod.StreamingTranscriber.MARGIN)



print("")
print("[24] le direct ne montre plus les hallucinations de Whisper")
import numpy as _np24
import asr as _asr24
import streaming as _st24

# No GPU here: the decoder is replaced by a stub that returns one real
# segment and one of Whisper's known filler segments. What is under test is
# the filtering, not the model.
_JUNK24 = "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目"
_REAL24 = "是当前电力系统中"


class _W24:
    def __init__(self, word, start, end):
        self.word, self.start, self.end = word, start, end


class _S24:
    def __init__(self, text, words):
        self.text, self.words = text, words


class _I24:
    language, language_probability = "zh", 0.99


class _M24:
    def transcribe(self, audio, **kw):
        return iter([_S24(_REAL24, [_W24(_REAL24, 0.0, 1.0)]),
                     _S24(_JUNK24, [_W24(_JUNK24, 1.0, 2.0)])]), _I24()


class _T24:
    context = ""
    locked = "zh"

    def __init__(self):
        self.model = _M24()


_audio24 = _np24.zeros(16000, dtype=_np24.float32)
_on24 = _st24.StreamingTranscriber(_T24())
check("le filtre est actif par defaut", _on24.drop_filler is True)

_kept24 = _on24._decode(_audio24)
check("la chaine parasite n-atteint jamais l-ecran",
      all(_JUNK24 not in w.text for w in _kept24),
      "%d mot(s) retenu(s)" % len(_kept24))
check("mais la vraie phrase passe",
      any(_REAL24 in w.text for w in _kept24))

# Without the switch the spam went through, which is what the bench caught:
# five such segments in a single ten-second replay of Chinese audio.
_off24 = _st24.StreamingTranscriber(_T24(), drop_filler=False)
_raw24 = _off24._decode(_audio24)
check("et sans le filtre, elle passait bien",
      any(_JUNK24 in w.text for w in _raw24))

check("le chemin final, lui, la filtrait deja",
      _asr24._strip_hallucination(_JUNK24, "zh") == "")


print("")
print("[25] precharger le modele au lieu d-attendre Demarrer")

# `ui` is long destroyed here, so this section reads the source -- the same
# way section [22] does. What matters is that the wiring exists and that the
# two paths able to load the weights cannot do it at the same time.
_build25 = _inspect.getsource(app_mod.App._build_ui)
check("un bouton de prechargement est construit",
      "self.btn_preload = w.Pill(" in _build25)
check("il appelle preload_model", "self.preload_model" in _build25)

_pre25 = _inspect.getsource(app_mod.App._preload_worker)
check("le prechargement mesure sa duree",
      "perf_counter()" in _pre25 and "modelready" in _pre25)

_run25 = _inspect.getsource(app_mod.App._run)
check("le demarrage prend le meme verrou que le prechargement",
      "with self.model_lock:" in _run25 and "with self.model_lock:" in _pre25)
check("et il reutilise un modele deja charge",
      "self.loaded_model != model" in _run25)

_pump25 = _inspect.getsource(app_mod.App._pump)
check("la duree de chargement est annoncee a l-ecran", "chargé en" in _pump25)
check("un echec de chargement a son propre message", "modelfailed" in _pump25)
check("demarrer desactive le bouton",
      "self.btn_preload.set_enabled(False)"
      in _inspect.getsource(app_mod.App.start))

import json as _json26  # noqa: E402
import tkinter as _tk26  # noqa: E402

print("")
print("[26] la confirmation reste devant une fenetre au premier plan")

# The crash report: with "Au premier plan" on, the delete confirmation opened
# *behind* the main window while its grab kept every click away -- the app
# looked frozen. Measured: the card was mapped, at the right spot, invisible.
ui26 = app_mod.App()
settle(ui26, 3)
check("les reglages du test vont dans _ui_check, pas chez l-utilisateur",
      app_mod.SETTINGS_PATH.startswith(OUT))
ui26.attributes("-topmost", True)
settle(ui26, 2)
_seen26: dict = {}


def _tops26(node, out):
    for kid in node.winfo_children():
        if isinstance(kid, _tk26.Toplevel):
            out.append(kid)
        _tops26(kid, out)
    return out


def _peek26():
    tops = _tops26(ui26, [])
    if not tops:
        ui26.after(100, _peek26)
        return
    card = tops[-1]
    card.update()
    _seen26.update(
        top=int(card.attributes("-topmost")), mapped=card.winfo_ismapped(),
        cx=card.winfo_rootx() + card.winfo_width() // 2,
        cy=card.winfo_rooty() + card.winfo_height() // 2,
    )
    pills = [k for k in card.winfo_children()]
    stack = list(pills)
    found = []
    while stack:
        k = stack.pop(0)
        if type(k).__name__ == "Pill":
            found.append(k)
        stack.extend(k.winfo_children())
    found[0].command()  # "Annuler"


ui26.after(300, _peek26)
_ans26 = wid.ask(ui26.transcripts, "Supprimer ce cours ?", "Corps du message.",
                 ok="Supprimer", danger=True)
check("la carte est marquee au premier plan", _seen26.get("top") == 1, str(_seen26))
check("elle est bien affichee", _seen26.get("mapped") == 1)
_rx, _ry = ui26.winfo_rootx(), ui26.winfo_rooty()
check("et posee dans la fenetre, pas au coin de l-ecran",
      _rx < _seen26.get("cx", -1) < _rx + ui26.winfo_width()
      and _ry < _seen26.get("cy", -1) < _ry + ui26.winfo_height(),
      f"centre {_seen26.get('cx')},{_seen26.get('cy')}")
check("Annuler repond non", _ans26 is False)
ui26.attributes("-topmost", False)

print("")
print("[27] les reglages survivent a la fermeture")

ui26._font_size = 18
ui26._zoom(4)
ui26.sw_grid.set("#53a8a0")
ui26._pick_grid_color("#53a8a0")
ui26.set_type_speed(5)
ui26.overlay_settings = {"font_size": 31, "opacity": 55}
_snap27 = ui26._settings_snapshot()
app_mod.write_settings(_snap27)
with open(app_mod.SETTINGS_PATH, encoding="utf-8") as _f27:
    _disk27 = _json26.load(_f27)
check("le fichier est du JSON lisible", _disk27 == _snap27)
check("il porte taille, couleur, modele, source, bandeau",
      all(k in _disk27 for k in ("font_size", "grid_color", "model", "device", "overlay")))

ui26._zoom(-10)
ui26._pick_grid_color("#cf5a53")
ui26.set_type_speed(1)
ui26.overlay_settings = {}
ui26._restore_settings(app_mod.read_settings())
check("la taille du texte revient", ui26._font_size == 22, str(ui26._font_size))
check("la couleur du fond revient",
      ui26.grid_color == "#53a8a0" and ui26.sw_grid.get() == "#53a8a0")
check("la vitesse d-ecriture revient", ui26.type_speed == 5)
check("les reglages du bandeau reviennent", ui26.overlay_settings.get("font_size") == 31)

_before27 = ui26._font_size
try:
    ui26._restore_settings({"font_size": "abc", "grid_color": "pas une couleur",
                            "geometry": "n-importe", "model": "inconnu"})
    _ok27 = True
except Exception as _e27:  # noqa: BLE001
    _ok27 = False
check("des valeurs corrompues sont ignorees sans planter",
      _ok27 and ui26._font_size == _before27)
check("une fenetre sur un ecran debranche n-est pas restauree hors de vue",
      app_mod.on_screen("800x600+100+100")
      and not app_mod.on_screen("800x600+99999+99999"))

ui26._zoom(2)
ui26._autosave()
check("la sauvegarde automatique suit un changement",
      app_mod.read_settings().get("font_size") == ui26._font_size)
check("et ne laisse pas de fichier temporaire",
      not os.path.exists(app_mod.SETTINGS_PATH + ".tmp"))

print("")
print("[28] icones SVG a la place des symboles")

import icons as _icons28  # noqa: E402

for _n28 in ("play", "stop", "refresh", "download", "settings", "trash", "folder",
             "chevron"):
    _img28 = _icons28.image(_n28, 16, "#ffffff")
    check(f"icone {_n28} dessinee",
          _img28 is not None and _img28.getchannel("A").getbbox() is not None)
_arc28 = _icons28.parse_path("M0 0A5 5 0 0 1 10 0")[0][0]
check("les arcs SVG sont suivis jusqu-au bout",
      abs(_arc28[-1][0] - 10) < 1e-6 and abs(min(p[1] for p in _arc28) + 5) < 0.2,
      f"fin {_arc28[-1]}, creux {min(p[1] for p in _arc28):.2f}")
_src28 = _inspect.getsource(app_mod.App._build_ui)
check("plus de symbole police dans les boutons",
      not any(g in _src28 for g in ("\u2699", "\u21bb", "\u2913", "\u25b6")))
check("demarrer porte l-icone lecture", ui26.btn_start._icon == "play")
check("la corbeille est une icone", ui26.transcripts.btn_delete._icon == "trash")
check("la fleche des listes est une icone", ui26.cb_lang._suffix_icon == "chevron")

print("")
print("[29] Espace demarre et arrete")


class _Ev29:
    def __init__(self, widget):
        self.widget = widget


_calls29: list = []
ui26.toggle = lambda: _calls29.append(1)
ui26._space_toggle(_Ev29(ui26))
check("Espace sur la fenetre bascule", len(_calls29) == 1)
ui26._space_toggle(_Ev29(ui26.transcripts.q))
check("mais pas dans le champ de recherche", len(_calls29) == 1)
ui26._space_toggle(_Ev29(ui26.txt))
check("ni bloque par le texte transcrit, non editable", len(_calls29) == 2)
_box29 = _tk26.Text(ui26)
ui26._space_toggle(_Ev29(_box29))
check("un champ ou l-on ecrit garde son espace", len(_calls29) == 2)
_box29.destroy()

print("")
print("[30] les boutons laissent voir le fond derriere leurs coins")

settle(ui26, 2)
_pill30 = ui26.tg_lyrics
_x30, _y30 = _pill30.winfo_x(), _pill30.winfo_y()
_w30, _h30 = _pill30.winfo_width(), _pill30.winfo_height()
ui26.bg._pointer = (_x30 + 6, _y30 + 6)
_patch30 = ui26.bg.patch(_x30, _y30, _w30, _h30)
check("le fond sait se dessiner sous un bouton", _patch30 is not None)
check("le halo y est visible", _patch30.getpixel((0, 0)) != wid._rgb(wid.PAGE),
      str(_patch30.getpixel((0, 0))))
_img30 = wid.compose_round(_w30, _h30, _h30 // 2, (wid.INK2, wid.INK2), _patch30)
check("le coin du bouton montre ce fond, pas un rectangle noir",
      _img30.getpixel((0, 0)) == _patch30.getpixel((0, 0)))
check("chaque puce du fond se redessine quand le halo passe",
      all(hasattr(c, "on_backdrop") for c in (ui26.tg_lyrics, ui26.btn_gear, ui26.sw_grid)))
_row30 = [wid.compose_round(120, 34, 17, wid.GRAD, wid.PAGE).getpixel((x, 17))
          for x in range(120)]
check("le degrade n-a plus de liseré clair au bord",
      max(c[0] for c in _row30) <= wid._rgb(wid.ACC1)[0])
ui26.bg._pointer = None

print("")
print("[31] des menus dessines, sans le cadre blanc de Windows")

_wsrc31 = open(os.path.join(os.getcwd(), "widgets.py"), encoding="utf-8").read()
_osrc31 = open(os.path.join(os.getcwd(), "overlay.py"), encoding="utf-8").read()
check("plus aucun tk.Menu natif",
      "tk.Menu(" not in _wsrc31 and "tk.Menu(" not in _osrc31)


def _menus31(node):
    out = []
    for kid in node.winfo_children():
        if isinstance(kid, wid.PopupMenu):
            out.append(kid)
        out += _menus31(kid)
    return out


ui26.cb_lang.current(0)
ui26.cb_lang._shut_at = 0.0
ui26.cb_lang._open()
settle(ui26, 2)
_m31 = _menus31(ui26)
check("la liste s-ouvre en panneau dessine", len(_m31) == 1)
if _m31:
    _m31 = _m31[0]
    check("sous la liste deroulante",
          abs(_m31.winfo_rooty() - (ui26.cb_lang.winfo_rooty()
                                    + ui26.cb_lang.winfo_height() + 6)) <= 2,
          f"{_m31.winfo_rooty()} vs {ui26.cb_lang.winfo_rooty()}")
    check("au premier plan", int(_m31.attributes("-topmost")) == 1)
    check("l-element courant est coche", _m31.checked == 0)
    _m31._step(1)
    check("la premiere fleche se pose sur l-element coche", _m31._hover == 0)
    _m31._step(1)
    check("la suivante descend d-une ligne", _m31._hover == 1)
    _m31._choose(_m31._hover)
    settle(ui26, 1)
    check("Entree choisit et ferme",
          ui26.cb_lang.current() == 1 and not _menus31(ui26))
    ui26.cb_lang._open()
    settle(ui26, 1)
    check("rouvrir aussitot apres fermeture ne la rouvre pas",
          not _menus31(ui26))
    ui26.cb_lang._shut_at = 0.0

_items31 = [("Actif", lambda: _hits31.append("a")), None, ("Info", None)]
_hits31: list = []
_pm31 = wid.PopupMenu(ui26, _items31)
_pm31._choose(2)
_pm31._choose(1)
check("une ligne d-information ou un separateur ne declenchent rien",
      not _hits31 and _pm31.winfo_exists())
# A synthetic key only reaches a window that holds the focus.
_pm31.focus_force()
settle(ui26, 2)
_pm31.event_generate("<Escape>")
settle(ui26, 1)
check("Echap ferme le menu", not _pm31.winfo_exists())

ui26.destroy()

print("")
print("[32] figer un mot sans oublier son audio")

# Both published policies treat "this word is final on screen" and "its audio
# can be dropped" as one decision. They are not, and separating them is worth
# several points of error rate here, because a decode costs only 26 ms per
# extra second of buffer. These checks pin the mechanics, not the gain.
_SPAN25 = (("un", 0.0, 1.0), ("deux", 1.0, 2.0), ("trois", 2.0, 2.9))


def _buf25(seconds):
    return _np.zeros(int(seconds * 16000), dtype=_np.float32)


# Swept from 0 to 4 s: the median error rate fell 12.8 -> 3.7 % up to 2 s and
# nothing beyond that was distinguishable from noise. Pinned so it cannot
# drift back to the published 0 by accident.
check("on garde deux secondes d-audio deja fige",
      abs(_st_mod.StreamingTranscriber.KEEP - 2.0) < 1e-9,
      "%.2f s" % _st_mod.StreamingTranscriber.KEEP)

# Published behaviour: the trim follows the commit exactly.
_k0 = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5,
                                   keep_s=0.0)
_k0._decode = lambda a: _words(*_SPAN25)
_t0 = _k0.step(_buf25(3.0))
check("sans retention, le rognage suit le figement",
      abs(_t0 - 2.0) < 1e-6, "%.2f s" % _t0)

# With retention the same commit happens, but the audio stays as context.
_k = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5,
                                  keep_s=2.0)
_k._decode = lambda a: _words(*_SPAN25)
_t1 = _k.step(_buf25(3.0))
check("avec retention, le meme mot est fige",
      _k.state.committed_text == "un deux", _k.state.committed_text)
check("mais son audio reste dans le tampon",
      abs(_t1) < 1e-9, "%.2f s rognes" % _t1)

# The retained words come back in the next hypothesis. Committing them twice
# would duplicate them on screen, which is the one thing this can break.
_k._decode = lambda a: _words(*_SPAN25, ("quatre", 2.9, 3.4))
_t2 = _k.step(_buf25(3.5))
check("ce qui revient dans l-hypothese n-est pas fige deux fois",
      _k.state.committed_text == "un deux trois", _k.state.committed_text)
check("et le rognage traine derriere le figement",
      abs(_t2 - 0.9) < 1e-6, "%.2f s" % _t2)


# A drifting boundary is what the time skip cannot catch: the trim puts the
# retention edge on a word boundary by construction, and Whisper moves its
# boundaries between decodes. Here "deux" comes back 100 ms longer, well past
# the 20 ms of slack, so only the commit-time guard can keep it off the screen
# a second time.
_kd = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5,
                                   keep_s=2.0)
_kd._decode = lambda a: _words(*_SPAN25[:2])
_kd.step(_buf25(3.0))
check("une borne qui derive passe le filtre temporel",
      2.10 > _kd._held + 0.02,
      "%.2f s > %.2f s" % (2.10, _kd._held + 0.02))
_kd._decode = lambda a: _words(("un", 0.0, 1.0), ("deux", 1.0, 2.10),
                               ("trois", 2.10, 2.40))
_kd.step(_buf25(3.0))
check("mais la garde au figement la refuse quand meme",
      _kd.state.committed_text == "un deux trois", _kd.state.committed_text)

# The guard must not eat a real repetition. Two identical words that do not
# overlap are two words.
_kr = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5,
                                   keep_s=2.0)
_kr._decode = lambda a: _words(("that", 0.0, 0.5), ("that", 0.5, 1.0),
                               ("way", 1.0, 1.4))
_kr.step(_buf25(2.0))
check("un vrai mot repete n-est pas confondu avec un double",
      _kr.state.committed_text == "that that way", _kr.state.committed_text)

# A committed word is final, so its span must be in the audio's own frame.
# While it kept the frame of the buffer it was decoded in, the timestamps fell
# back to zero at every trim -- which is what made the harness count 47
# doubles where none could exist.
_ka = _st_mod.StreamingTranscriber(_FakeTr(), policy="alignatt", margin=0.5,
                                   keep_s=0.0)
_ka._decode = lambda a: _words(*_SPAN25[:2])
_ka.step(_buf25(3.0))
_ka._decode = lambda a: _words(("trois", 0.0, 0.9))
_ka.step(_buf25(1.5))
_last25 = _ka.state.committed[-1]
check("les mots figes portent un horodatage absolu",
      abs(_last25.start - 2.0) < 1e-6 and abs(_last25.end - 2.9) < 1e-6,
      "%s [%.2f-%.2f]" % (_last25.text, _last25.start, _last25.end))

print("\nVERDICT :", "UI OK" if not failures else f"ECHECS -> {failures}")
sys.exit(1 if failures else 0)
