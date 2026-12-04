"""Check live mode on real audio: does text really arrive word by word?

Plays a WAV through the speakers, captures it back, and logs every on-screen
update so the progression (and any backward jump) is visible.

With --translate, it also times the translation: how long after a sentence
starts its first French draft appears, and how long after it ends the final
version lands. That delay is the whole point of the live translator, so it is
measured rather than assumed.

    python test_live.py [--model small] [--src test_en.wav] [--translate fr]
"""
import io
import os
import subprocess
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import app as appmod  # noqa: E402


def main() -> int:
    model, src, target, want = "small", "test_en.wav", "", ""
    for i, a in enumerate(sys.argv):
        if a == "--model" and i + 1 < len(sys.argv):
            model = sys.argv[i + 1]
        if a == "--src" and i + 1 < len(sys.argv):
            src = sys.argv[i + 1]
        if a == "--translate" and i + 1 < len(sys.argv):
            target = sys.argv[i + 1]
        if a == "--lang" and i + 1 < len(sys.argv):
            want = sys.argv[i + 1]

    a = appmod.App()
    a.var_translate.set(bool(target))
    if target:
        import translate as tr_mod

        a.cb_target.current([t[1] for t in tr_mod.TARGETS].index(target))
        a._target_chosen(a.cb_target.current())
        a._translate_toggled()
    for i, choice in enumerate(appmod.LANG_CHOICES):
        if want and choice[1] == want:
            a.cb_lang.current(i)
    labels = list(a.cb_model["values"])
    pick = next((i for i, l in enumerate(labels) if l.startswith(model)), None)
    if pick is None:
        print(f"modele {model} absent de {labels}")
        return 2
    a.cb_model.current(pick)
    a.update()
    print(f"modele : {a._selected_model()}   source : {a.cb_device.get()}")

    updates, regressions = [], []
    last_committed = ""
    drafts, finals, cycles = [], [], []
    sentence_start = [time.time()]
    orig_live = a._live_update

    def spy(committed, pending, t0):
        nonlocal last_committed
        cycles.append(a._last_decode)
        if committed != last_committed:
            if last_committed and not committed.startswith(last_committed):
                regressions.append((last_committed, committed))
            updates.append(committed)
            print(f"  +{committed[len(last_committed):]!r:<38} | provisoire: {pending!r}")
            last_committed = committed
        orig_live(committed, pending, t0)

    a._live_update = spy

    orig_final = a._live_finalize

    def spy_final(line):
        nonlocal last_committed
        print(f"  == PHRASE FIGEE : {line.original}")
        last_committed = ""
        sentence_start[0] = time.time()
        orig_final(line)

    a._live_finalize = spy_final

    # Hooked where the worker answers, not where the typewriter paints: the
    # animation reveals a draft letter by letter, so painting says nothing
    # about when the translation actually arrived.
    orig_draft = a._trad_draft

    def spy_draft(stable, tail):
        whole = (stable + " " + tail).strip()
        if whole and (not drafts or drafts[-1][1] != whole):
            drafts.append((time.time() - sentence_start[0], whole))
            mark = "=" * len(stable.split()) if stable else "-"
            print(f"     ~ brouillon FR (+{drafts[-1][0]:.1f}s) [{mark}] {whole[:66]}")
        orig_draft(stable, tail)

    a._trad_draft = spy_draft

    orig_settle = a._settle

    def spy_settle(seq, text):
        if text:
            finals.append((time.time() - sentence_start[0], text))
            print(f"     = TRADUCTION (+{finals[-1][0]:.1f}s) : {text[:70]}")
        orig_settle(seq, text)

    a._settle = spy_settle

    a.start()
    deadline = time.time() + 300
    # The translator loads AFTER Whisper, and the live loop only starts once
    # both are up. Playing the sound before that lets the whole file go by
    # while nothing is listening to it.
    while time.time() < deadline:
        if a.transcriber is not None and (not target or a.live_tr is not None):
            break
        a.update()
        time.sleep(0.05)
    print("modeles charges, lecture du son\n")
    subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", src])

    end = time.time() + 30
    while time.time() < end:
        a.update()
        time.sleep(0.02)

    a.stop()
    t0 = time.time()
    while a.running and time.time() - t0 < 10:
        a.update()
        time.sleep(0.05)

    print(f"\nmises a jour du texte fige : {len(updates)}")
    print(f"phrases finalisees         : {len(a.lines)}")
    print(f"reculs du texte fige       : {len(regressions)}")
    if cycles:
        print(f"cycles de decodage         : {len(cycles)}  "
              f"(moyenne {1000*sum(cycles)/len(cycles):.0f} ms, "
              f"max {1000*max(cycles):.0f} ms)")
    if target:
        print(f"brouillons de traduction   : {len(drafts)}")
        print(f"traductions definitives    : {len(finals)}")
        if finals:
            worst = max(d for d, _t in finals)
            print(f"delai max apres la phrase  : {worst:.1f}s")
    for before, after in regressions:
        print(f"   {before!r} -> {after!r}")
    for ln in a.lines:
        print(f"  [{ln.t_start:5.1f}s] {ln.original}")
    a.destroy()

    ok = len(updates) >= 4 and not regressions and len(a.lines) > 0
    if target:
        ok = ok and len(drafts) > 0 and len(finals) > 0
    print("\nVERDICT :", "LIVE OK" if ok else "PROBLEME")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
