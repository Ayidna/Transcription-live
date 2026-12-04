"""Check the translator itself: speed, cleanliness, the three targets.

Loads NLLB for real, so it needs the GPU and about half a minute. It answers
the two questions the live subtitles depend on:

  - is a half-spoken sentence translated fast enough to show while it is still
    being spoken (anything much over 600 ms and the French falls behind),
  - does a greedy decode of a fragment come out clean, with no <unk> or </s>
    leaking into the subtitle.

    python test_translate.py
"""
from __future__ import annotations

import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
)
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())

import translate  # noqa: E402

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FAIL'} {label}{(' — ' + detail) if detail else ''}")
    if not ok:
        failures.append(label)


JUNK = ("<unk>", "</s>", "<pad>", "<s>", "__")

PARTIALS = [
    ("en", "The"),
    ("en", "The derivative of"),
    ("en", "The derivative of a composite"),
    ("en", "The derivative of a composite function equals the derivative"),
    ("zh", "今天"),
    ("zh", "今天我们学习"),
    ("zh", "今天我们学习链式法则，它告诉我们"),
    ("ja", "今日は微分を"),
]

print("\n[1] chargement")
t0 = time.perf_counter()
tr = translate.Translator(target="fr")
load = time.perf_counter() - t0
print(f"       backend {tr.backend} sur {tr.device}, chargé en {load:.0f} s")
check("CTranslate2 utilisé", tr.backend == "ctranslate2",
      f"{tr.backend} (lancer ct2-transformers-converter, voir le README)")

print("\n[2] phrases en cours : vitesse et propreté")
# What the app actually does for a draft: hand the French already on screen
# back as a forced prefix and let the decoder write only the continuation.
# Re-translating a whole sentence is the final pass's path, timed after.
LT = translate.LiveTranslator
worst = whole_worst = 0.0
for lang, text in PARTIALS:
    half = text[: max(1, len(text) * 2 // 3)]
    tr.translate(half, lang, beams=1, leash=LT.LEASH)  # warm the shapes
    first = tr.translate(half, lang, beams=LT.DRAFT_BEAMS, leash=LT.LEASH)
    shown = " ".join(first.split()[:-1])
    t0 = time.perf_counter()
    out = tr.translate(text, lang, beams=LT.DRAFT_BEAMS, prefix=shown,
                       leash=LT.LEASH)
    ms = (time.perf_counter() - t0) * 1000
    worst = max(worst, ms)
    dirty = [token for token in JUNK if token in out]
    grew = out.startswith(shown) if shown else True
    check(f"{lang} · {text[:22]}", not dirty and bool(out) and grew,
          f"{ms:.0f} ms → {out[:52]}"
          + (f"  JETONS {dirty}" if dirty else "")
          + ("" if grew else "  NE CONTINUE PAS LE TEXTE AFFICHE"))
check("une continuation tient dans un cycle de transcription",
      worst < 650, f"pire cas {worst:.0f} ms")

for lang, text in PARTIALS[:4]:
    t0 = time.perf_counter()
    tr.translate(text, lang, beams=4)
    whole_worst = max(whole_worst, (time.perf_counter() - t0) * 1000)
print(f"       la passe finale refait toute la phrase : "
      f"jusqu'à {whole_worst:.0f} ms")

print("\n[3] les trois langues d'arrivée")
for name, code in translate.TARGETS:
    tr.set_target(code)
    out = tr.translate("今天我们学习链式法则", "zh" if code != "zh" else "en")
    check(f"vers le {name.lower()}", bool(out), out[:60])
tr.set_target("zh")
chinese = tr.translate("The derivative of a composite function", "en")
check("le chinois produit du pinyin", bool(translate.pinyin(chinese)),
      f"{chinese} → {translate.pinyin(chinese)}")
tr.set_target("fr")
check("même langue : rien à traduire", tr.translate("Bonjour tout le monde", "fr") == "")

print("\n[4] le fil de traduction en direct")
drafts: list = []
finals: list = []
worker = translate.LiveTranslator(
    tr, lambda s, t: drafts.append((s, t)), lambda q, t: finals.append((q, t)),
    lambda m: print("       erreur :", m),
)
worker.start()
growing = [
    "The derivative",
    "The derivative of a composite",
    "The derivative of a composite function equals",
    "The derivative of a composite function equals the derivative of the outer one",
]
t0 = time.perf_counter()
for text in growing:
    worker.draft(text, "en")
    time.sleep(0.25)
worker.final(1, growing[-1], "en")
deadline = time.time() + 10
while not finals and time.time() < deadline:
    time.sleep(0.05)
took = time.perf_counter() - t0
check("des brouillons arrivent pendant la phrase", len(drafts) >= 2, str(len(drafts)))
check("la phrase finale est traduite", len(finals) == 1 and bool(finals[0][1]),
      finals[0][1][:60] if finals else "rien")
check("le préfixe se stabilise", any(s for s, _t in drafts),
      " | ".join(s[:28] for s, _t in drafts if s)[:70])
check("tout cela en quelques secondes", took < 8, f"{took:.1f} s")
worker.stop()

print("\nVERDICT :", "TRADUCTION OK" if not failures else f"ECHECS -> {failures}")
sys.exit(1 if failures else 0)
