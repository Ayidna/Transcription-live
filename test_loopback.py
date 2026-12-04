"""Smoke test: play a WAV through the speakers, capture it back via WASAPI
loopback, and transcribe it. Validates the whole system-sound path.

    python test_loopback.py [fichier.wav] [--model small] [--lang en]
"""
import io
import os
import queue
import subprocess
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import audio  # noqa: E402
import asr  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    src = args[0] if args else "test_en.wav"
    model = "small"
    lang = "en"
    for i, a in enumerate(sys.argv):
        if a == "--model" and i + 1 < len(sys.argv):
            model = sys.argv[i + 1]
        if a == "--lang" and i + 1 < len(sys.argv):
            lang = sys.argv[i + 1]
    if not os.path.exists(src):
        print(f"fichier introuvable : {src}")
        return 2

    devices = audio.list_devices()
    dev = next((d for d in devices if d.loopback), None)
    if dev is None:
        print("aucune sortie en loopback detectee")
        return 2
    print(f"SOURCE : {dev.label}")

    tr = asr.Transcriber(model_size=model, language=lang)
    print(f"whisper {model} pret (lang={lang})")

    rec = audio.Recorder(dev, wav_path="loopback_capture.wav")
    rec.start()
    player = subprocess.Popen(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", src]
    )
    print(f"lecture de {src} ...\n")

    texts = []
    deadline = time.time() + 45
    while time.time() < deadline:
        try:
            utt = rec.utterances.get(timeout=0.3)
        except queue.Empty:
            if player.poll() is not None and not rec.segmenter.in_speech:
                break
            continue
        txt, detected, score = tr.transcribe(utt.audio)
        print(f"  [{utt.start:5.1f}s] score={score:+.2f} :: {txt}")
        if txt:
            texts.append(txt)
    rec.stop()
    while True:
        try:
            utt = rec.utterances.get_nowait()
        except queue.Empty:
            break
        txt, _, _ = tr.transcribe(utt.audio)
        if txt:
            print(f"  [fin  ] :: {txt}")
            texts.append(txt)
    try:
        player.terminate()
    except Exception:
        pass

    print(f"\nniveau final={rec.segmenter.level:.4f} bruit={rec.segmenter.noise_floor:.5f}")
    print(f"RESULTAT : {len(texts)} segment(s) transcrit(s)")
    if not texts:
        print("ECHEC : rien capte. Verifie que le son sort bien sur cette sortie.")
        return 1
    print("OK : la capture du son systeme fonctionne.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
