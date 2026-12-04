"""Drive the real UI without a human: start, play a video's sound, stop.

Checks the two bugs that were reported:
  - audio must be captured even while the model is still loading
  - Arrêter must always return the UI to the stopped state
"""
import io
import os
import subprocess
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import app as appmod  # noqa: E402


def pump(a, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        a.update()
        time.sleep(0.02)


def main() -> int:
    a = appmod.App()
    a.update()
    print("modeles :", list(a.cb_model["values"]))
    print("choisi  :", a.cb_model.get(), "->", a._selected_model())
    print("source  :", a.cb_device.get())

    a.start()
    print("\nstart() appele, lecture du son pendant le chargement...")
    player = subprocess.Popen(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "test_en.wav"]
    )
    pump(a, 6)
    wav = a.wav_path
    size_during_load = os.path.getsize(wav) if wav and os.path.exists(wav) else 0
    print(f"audio.wav apres 6s = {size_during_load} octets "
          f"({'CAPTURE OK' if size_during_load > 50000 else 'RIEN CAPTE'})")

    # Wait for the model, replay the sound so there is speech to transcribe.
    deadline = time.time() + 180
    while time.time() < deadline and a.transcriber is None:
        pump(a, 0.5)
    print(f"modele charge apres {'(deja charge)' if a.transcriber else 'TIMEOUT'}")
    try:
        player.terminate()
    except Exception:
        pass
    subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "test_en.wav"])
    pump(a, 22)

    print(f"\nlignes transcrites : {len(a.lines)}")
    for ln in a.lines:
        print(f"  [{ln.t_start:5.1f}s] {ln.original}")

    print("\nstop() appele")
    t0 = time.time()
    a.stop()
    while a.running and time.time() - t0 < 10:
        pump(a, 0.2)
    elapsed = time.time() - t0
    print(f"running={a.running} apres {elapsed:.1f}s "
          f"({'ARRET OK' if not a.running else 'TOUJOURS BLOQUE'})")
    print("bouton  :", a.btn_start._text.strip())

    final = os.path.getsize(wav) if wav and os.path.exists(wav) else 0
    print(f"audio.wav final = {final} octets ({final/32000:.1f}s)")
    a.destroy()

    ok = (not a.running) and final > 50000 and len(a.lines) > 0
    print("\nVERDICT :", "TOUT OK" if ok else "ECHEC")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
