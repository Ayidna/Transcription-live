"""Can a speaker embedding tell two voices apart well enough to cut on it?

Run it on a recording that holds a real two-person dialogue:

    python bench_speaker.py mon_extrait.wav

It reports two things. First, whether whole chunks of the file separate into
distinct voices at all. Second, where a sliding window thinks the speaker
changes -- which is what the segmenter would act on.

Why this file exists
--------------------
The idea was to cut an utterance the moment the voice changes, so that a
dialogue stops being merged into one blob and handed to the translator as if
one person had said all of it. Measured on 2026-12-05 against voices built
with Windows speech synthesis, it worked on a male/female pair (boundary
found to within 0,09 s) and **failed between two female voices**: the minimum
landed 1,06 s away from the truth, and at the real boundary the similarity
was among the HIGHEST of the scan. A control made of one voice twice produced
a false boundary of its own.

A wrong split is worse than no split: it corrupts both halves for the
translator. So nothing was shipped.

What is missing is honest material: synthetic voices are not speech. Point
this script at thirty seconds of a real two-character dialogue and it answers
the question in one command.

Needs models/speaker/campplus_zh_en.onnx (28 Mo, 3D-Speaker CAM++ zh+en,
from huggingface.co/csukuangfj/speaker-embedding-models).
"""
import os
import sys
import time
import wave

import numpy as np

SR = 16000
MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "models", "speaker", "campplus_zh_en.onnx")
WIN = 2.0      # seconds each side of a candidate cut; below this the
STEP = 0.25    # embedding is not stable enough to trust (measured)


def read_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as f:
        ch = f.getnchannels()
        sr = f.getframerate()
        raw = (np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
               .astype(np.float32) / 32768)
    mono = raw.reshape(-1, ch).mean(axis=1) if ch > 1 else raw
    if sr != SR:
        # Plain linear resampling: good enough for a measurement bench.
        n = int(len(mono) * SR / sr)
        mono = np.interp(np.linspace(0, len(mono) - 1, n),
                         np.arange(len(mono)), mono).astype(np.float32)
    return mono


def main(path: str) -> int:
    import torch
    import torchaudio.compliance.kaldi as kaldi
    import onnxruntime as ort

    if not os.path.exists(MODEL):
        print("modele absent :", MODEL)
        return 2

    # Four threads measured fastest here: the default oversubscribes against
    # torch's own pool and ran four times slower.
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(MODEL, opts, providers=["CPUExecutionProvider"])

    sig = read_wav(path)
    print("%s : %.1f s" % (os.path.basename(path), len(sig) / SR))
    if len(sig) < 3 * WIN * SR:
        print("trop court : il en faut au moins %.0f s" % (3 * WIN))
        return 2

    # Features once for the whole file, then sliced by rows: the frames are
    # aligned, so a sliding scan must never recompute them.
    wav = torch.from_numpy(np.ascontiguousarray(sig)).unsqueeze(0) * (1 << 15)
    frames = kaldi.fbank(wav, num_mel_bins=80, sample_frequency=SR,
                         dither=0.0).numpy()

    cache: dict[tuple[int, int], np.ndarray] = {}

    def emb(i: int, j: int) -> np.ndarray:
        if (i, j) not in cache:
            sl = frames[i:j]
            sl = sl - sl.mean(0, keepdims=True)
            v = sess.run(None, {"x": sl[None].astype(np.float32)})[0][0]
            cache[(i, j)] = v / (np.linalg.norm(v) + 1e-9)
        return cache[(i, j)]

    # ---- does the file hold more than one voice at all? -------------------
    n = int(WIN * 100)                      # 100 frames a second
    picks = list(range(0, len(frames) - n, max(n, 1)))
    embs = [emb(i, i + n) for i in picks]
    sims = [float(np.dot(embs[a], embs[b]))
            for a in range(len(embs)) for b in range(a + 1, len(embs))]
    if sims:
        lo, hi = min(sims), max(sims)
        print("similarite entre blocs de %.0f s : min %.3f, max %.3f, moyenne %.3f"
              % (WIN, lo, hi, float(np.mean(sims))))
        print("   %s" % ("deux voix au moins semblent presentes"
                         if lo < 0.45 < hi else
                         "rien ne suggere plus d-une voix"))

    # ---- where would a cut be made? ---------------------------------------
    print()
    print("balayage : similarite entre les %.0f s avant et apres chaque instant" % WIN)
    step = int(STEP * 100)
    t0 = time.perf_counter()
    rows = [(c / 100.0, float(np.dot(emb(c - n, c), emb(c, c + n))))
            for c in range(n, len(frames) - n, step)]
    took = time.perf_counter() - t0
    if not rows:
        print("   rien a balayer")
        return 0
    vals = [s for _, s in rows]
    lo, hi = min(vals), max(vals)
    best = rows[int(np.argmin(vals))][0]
    for x, s in rows:
        bar = "#" * int((s - lo) / max(hi - lo, 1e-9) * 36)
        print("   %6.2fs  %+.3f  %-36s%s"
              % (x, s, bar, "  <-- changement le plus net" if x == best else ""))
    print()
    print("creux le plus profond a %.2f s ; contraste %.3f -> %.3f"
          % (best, lo, hi))
    print("balayage fait en %.0f ms (%d positions)" % (took * 1000, len(rows)))
    print()
    print("A LIRE : un creux ne vaut que si le contraste est franc. Mesure sur")
    print("deux voix de meme genre, le creux tombait a plus d-une seconde de la")
    print("vraie frontiere, et la vraie frontiere etait l-un des points les PLUS")
    print("semblables. Verifier le resultat a l-oreille avant d-en tirer quoi que")
    print("ce soit.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
