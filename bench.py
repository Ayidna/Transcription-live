"""Measurement harness: replays fixed audio through the live decode loop and
stores numbers that can be compared from one version to the next.

Why a harness and not a throwaway script
----------------------------------------
Every latency figure this project has produced so far came from a one-off
script that was deleted afterwards, so no two numbers were ever strictly
comparable. Three traps were paid for in wrong conclusions:

* the GPU idles at 210 MHz and clocks to 1785 MHz under load, so a cold burst
  reads up to 2.7x slower than a warm one -- every run warms up here, and the
  clock is sampled and stored so a contaminated run stays visible;
* the test files on disk are 22 050 Hz, not 16 000; feeding them raw plays them
  1.378x slow and six semitones down, which quietly changes every number;
* wall-clock time and audio time are not the same thing. While a decode runs,
  speech keeps arriving, so the next decode starts on a *longer* buffer. A
  bench that feeds fixed-size chunks measures a machine that does not exist.

The replay below reproduces that coupling exactly: the buffer grows by the
measured duration of the decode that just ran.

What is in scope
----------------
The streaming decode loop (`streaming.StreamingTranscriber`), which is where
the latency lives: ~650 ms of a ~950 ms cycle. The segmenter (VAD, turn
detection) is deliberately left out so that two decode policies are compared on
byte-identical input. A segmenter-level scenario is a separate harness.

Usage
-----
    python bench.py run --label baseline-agree2 --repeats 3
    python bench.py list
    python bench.py compare baseline-agree2 alignatt-f4
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import time
from datetime import datetime, timezone

import numpy as np

import streaming

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "_bench", "runs")
SR = 16000

# A decode under this many samples has nothing to work on; the live loop uses
# the same floor (streaming.step).
MIN_SAMPLES = 4000


# --------------------------------------------------------------------------
# audio
# --------------------------------------------------------------------------
def load_audio(path: str) -> tuple[np.ndarray, int]:
    """Read a wav as float32 mono at 16 kHz, and report its real rate."""
    from math import gcd

    from scipy.io import wavfile
    from scipy.signal import resample_poly

    rate, data = wavfile.read(path)
    x = np.asarray(data)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if np.issubdtype(np.asarray(data).dtype, np.integer):
        x = x.astype(np.float32) / float(np.iinfo(np.asarray(data).dtype).max)
    else:
        x = x.astype(np.float32)
    if rate != SR:
        g = gcd(int(rate), SR)
        x = resample_poly(x, SR // g, rate // g).astype(np.float32)
    return np.ascontiguousarray(x, dtype=np.float32), int(rate)


# --------------------------------------------------------------------------
# the fixture set
# --------------------------------------------------------------------------
FIXTURES = os.path.join(HERE, "_bench", "fixtures")
FIXTURE_S = 10.0

# One excerpt per source: ten seconds is above the 5.4 s median utterance the
# turn detector now produces, so a fixture stands for a long real sentence
# rather than a whole lecture.


def distinct_count(text: str) -> int:
    """How many *different* tokens a reference holds.

    Scoring a candidate window by its total token count rewards exactly the
    failure it should reject: the window at 1.7 s of test_en.wav decoded to
    223 words of which 5 were distinct -- "de la fonction" repeated forty
    times -- and won by a landslide. `vad_filter` does not catch it either, it
    only trims silence. Diversity does.
    """
    if streaming.CJK.search(text):
        return len({c for c in text if not c.isspace()})
    return len({w.strip(".,!?;:").lower() for w in text.split() if w.strip(".,!?;:")})


def token_count(text: str) -> int:
    """Length of a reference in its own units: characters for CJK, else words.

    Counting words in Chinese gives 2 for a perfectly good 38-character
    sentence, because CJK is written without spaces. That misread cost a round
    of "the Chinese fixture is broken" when it was fine.
    """
    if streaming.CJK.search(text):
        return len([c for c in text if not c.isspace()])
    return len(text.split())


def _best_window(tr, x: np.ndarray, want_s: float, candidates: int = 8) -> tuple[int, int]:
    """Offset of the window holding the most speech, judged by the ASR itself.

    Energy does not work. Two of the first six fixtures came out empty because
    a relative threshold saturates on a uniformly noisy track: every window
    scored 1.0, the tie went to the first one, and the first ten seconds of a
    lecture recording are the silent intro. `reel01` had a flat profile --
    p20 0.0164, p90 0.0247, no dynamic range at all -- which is continuous
    noise, indistinguishable from speech by energy alone.

    So the decoder decides. Candidate windows are spread evenly over the
    source, each is decoded greedily, and the one yielding the most tokens
    wins. Deterministic, and it optimises exactly what the bench needs: words
    to measure.
    """
    want = int(want_s * SR)
    if len(x) <= want:
        return 0, 0
    # Skip the outer 5 %: intros, applause and end credits.
    lo, hi = int(0.05 * len(x)), len(x) - want - int(0.05 * len(x))
    if hi <= lo:
        lo, hi = 0, len(x) - want
    best_off, best_n = lo, -1
    for k in range(candidates):
        off = lo + (hi - lo) * k // max(1, candidates - 1)
        _unlock(tr)
        segments, _info = tr.model.transcribe(
            x[off : off + want], beam_size=1, temperature=0.0,
            condition_on_previous_text=False,
        )
        text = " ".join(s.text for s in segments).strip()
        n = distinct_count(text)
        if n > best_n:
            best_off, best_n = off, n
    return best_off, best_n


def cmd_fixtures(args) -> None:
    """Carve a fixed set of excerpts out of the real session recordings.

    The sessions hold eleven hours of the real thing: accented English
    lectures captured through loopback, which is the actual target. Two
    synthetic files are kept as controls. The excerpts stay out of git -- they
    are the user's own recordings.
    """
    import glob as _glob

    import asr
    from scipy.io import wavfile

    os.makedirs(FIXTURES, exist_ok=True)
    for stale in _glob.glob(os.path.join(FIXTURES, "*.wav")):
        os.remove(stale)

    print(f"modele  : {args.model} (pour choisir les fenetres)")
    tr = asr.Transcriber(model_size=args.model, compute_type=args.compute,
                         language="auto")

    pool = sorted(_glob.glob(os.path.join(HERE, "sessions", "**", "*.wav"), recursive=True))
    long_enough = [p for p in pool
                   if os.path.getsize(p) > int(args.min_source_s) * SR * 2]
    picks = []
    if long_enough and args.count > 0:
        # Spread the picks instead of taking the first few, which would all
        # come from the same lecture.
        stride = max(1, len(long_enough) // args.count)
        picks = long_enough[::stride][: args.count]

    written = []
    rejected = []
    todo = [(p, os.path.relpath(p, HERE)) for p in picks]
    todo += [(os.path.join(HERE, c), c) for c in ("test_en.wav", "test_zh.wav")
             if os.path.isfile(os.path.join(HERE, c))]

    for i, (path, origin) in enumerate(todo):
        x, _native = load_audio(path)
        control = origin in ("test_en.wav", "test_zh.wav")
        if control:
            # A control keeps its whole file. Cutting a window out of it moved
            # the start, which flipped Whisper's language guess on test_en.wav
            # to French -- "Il etudie le chain rule" -- and poisoned both the
            # reference and the run. Language identification is unstable on a
            # truncated opening, and a control exists precisely to be stable.
            off, cut = 0, x
            n = distinct_count(" ".join(
                s.text for s in tr.model.transcribe(
                    x, beam_size=1, temperature=0.0,
                    condition_on_previous_text=False)[0]))
        else:
            off, n = _best_window(tr, x, FIXTURE_S, candidates=args.candidates)
            cut = x[off : off + int(FIXTURE_S * SR)]
            if len(cut) < int(FIXTURE_S * SR * 0.9):
                rejected.append((origin, n))
                continue
        if n < args.min_tokens:
            rejected.append((origin, n))
            continue
        name = ("temoin_" + origin) if control else f"reel{len(written)+1:02d}.wav"
        wavfile.write(os.path.join(FIXTURES, name), SR,
                      (np.clip(cut, -1.0, 1.0) * 32767).astype(np.int16))
        written.append((name, origin, off / SR, n))

    print(f"{len(written)} extraits de {FIXTURE_S:.0f} s dans {FIXTURES}")
    for name, origin, off, n in written:
        print(f"  {name:20s} {n:4d} jetons distincts  <- {origin}  a {off:7.1f} s")
    for origin, n in rejected:
        print(f"  ECARTE ({n} jetons distincts, seuil {args.min_tokens}) : {origin}")


# --------------------------------------------------------------------------
# accuracy
# --------------------------------------------------------------------------
def _distance(a: list, b: list) -> int:
    """Levenshtein distance between two sequences.

    Written out rather than pulled from jiwer: fifteen lines against a new
    dependency, in a project whose whole point is running with nothing
    installed beyond what the models need.
    """
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def error_rate(hypothesis: str, reference: str) -> tuple[float, str]:
    """Word error rate, or character error rate for Chinese and Japanese.

    CJK is scored per character because it is written without spaces: word
    splitting would be arbitrary and the rate meaningless.
    """
    if not reference.strip():
        return float("nan"), "none"
    cjk = bool(streaming.CJK.search(reference))
    if cjk:
        ref = [c for c in reference if not c.isspace()]
        hyp = [c for c in hypothesis if not c.isspace()]
        unit = "cer"
    else:
        ref = [streaming._norm(w) for w in reference.split()]
        hyp = [streaming._norm(w) for w in hypothesis.split()]
        ref = [w for w in ref if w]
        hyp = [w for w in hyp if w]
        unit = "wer"
    if not ref:
        return float("nan"), unit
    return _distance(hyp, ref) / len(ref), unit


# --------------------------------------------------------------------------
# what the screen showed, cycle by cycle
# --------------------------------------------------------------------------
class Tracker:
    """Records what stood at every word position on screen, cycle by cycle.

    A position is followed by index, but a word is *identified by the text it
    ends up with*. The first version of this harness anchored on the index
    alone and reported negative display latencies -- a word shown before it
    had been spoken -- because the word first seen at index 5 was another one
    that got overwritten. Three figures come out of the history instead:

    * display   -- the word's final text first appeared at that position; the
                   moment the information actually reached the screen;
    * stable    -- the position stopped changing; the moment it stopped
                   flickering, which may be later if it oscillated;
    * commit    -- the word was frozen by the policy and can never move.

    All three are counted from the instant the word stopped being spoken.
    """

    def __init__(self) -> None:
        self.history: dict[int, list[tuple[float, str, int]]] = {}
        self.committed_t: dict[int, float] = {}
        self.committed_c: dict[int, int] = {}
        self.audio_end: dict[int, float] = {}

    def observe(self, t: float, committed: list, pending: list, abs_off: float,
                cycle: int = 0) -> None:
        for i, w in enumerate(committed + pending):
            key = streaming._norm(w.text)
            if not key:
                continue
            h = self.history.setdefault(i, [])
            if not h or h[-1][1] != key:
                h.append((t, key, cycle))
        for i, w in enumerate(committed):
            if i not in self.committed_t:
                self.committed_t[i] = t
                self.committed_c[i] = cycle
                # Committed words keep buffer-relative timestamps, and the
                # buffer started at abs_off on the cycle that committed them.
                self.audio_end[i] = abs_off + w.end

    def rows(self, final_committed: list) -> list[dict]:
        out = []
        for i in sorted(self.committed_t):
            if i >= len(final_committed):
                continue
            final = streaming._norm(final_committed[i].text)
            hist = self.history.get(i, [])
            shown = next(((t, c) for t, k, c in hist if k == final), None)
            if shown is None:
                continue
            first, first_cycle = shown
            end = self.audio_end[i]
            out.append(
                {
                    "index": i,
                    "audio_end_s": round(end, 3),
                    "display_lat_s": round(first - end, 3),
                    "stable_lat_s": round(hist[-1][0] - end, 3),
                    "commit_lat_s": round(self.committed_t[i] - end, 3),
                    # Cycles, not seconds: the GPU clock moves every duration
                    # in this file, but it cannot move a count of decodes. This
                    # is the figure to read when two runs were measured under
                    # different clock conditions.
                    "confirm_cycles": self.committed_c[i] - first_cycle,
                    "churn": len(hist) - 1,
                }
            )
        return out


# --------------------------------------------------------------------------
# the replay
# --------------------------------------------------------------------------
# Named variants. A variant is a set of constructor options for the streaming
# transcriber, so that "the established version" and a candidate can be built
# in the same process and measured alternately.
VARIANTS: dict[str, dict] = {
    "etabli": {"drop_filler": False},   # main before the live filler filter
    "filtre": {"drop_filler": True},    # the filter wired into the live path
    # AlignAtt, at three margins. The margin is its only knob: how many
    # seconds of audio at the end of the buffer keep their words provisional.
    # A first sweep ran each margin in its own process, where the GPU clock
    # alone can move a cycle by 50 ms; these are interleaved against "filtre",
    # which differs from them in the policy and nothing else.
    #
    # keep_s is spelled out here even where it is 0: `KEEP` is now 2.0, so
    # these would otherwise inherit retention and stop meaning "AlignAtt as
    # published", which is what they exist to measure.
    "aa25": {"policy": "alignatt", "margin": 0.25, "keep_s": 0.0},
    "aa50": {"policy": "alignatt", "margin": 0.50, "keep_s": 0.0},
    "aa80": {"policy": "alignatt", "margin": 0.80, "keep_s": 0.0},
    # The same two margins, but the commit no longer drags the trim with it:
    # 2 s of committed audio stay in the buffer as context. The first sweep
    # could not tell apart what AlignAtt costs by freezing a word too early
    # and what it costs by starving the decoder -- its buffer fell from
    # 3.13 s to 1.64 s. These variants hold the buffer still so the question
    # has one answer; "la2k" is the control that retention alone changes
    # nothing for LocalAgreement.
    "aa25k": {"policy": "alignatt", "margin": 0.25, "keep_s": 2.0},
    "aa80k": {"policy": "alignatt", "margin": 0.80, "keep_s": 2.0},
    "la2k": {"keep_s": 2.0},
    # Retention turned out to be the finding rather than AlignAtt. The value
    # is not settled: this branch measured 2 s best, an independent replication
    # measured 1 s and 4 s both better than 2 s. Two non-monotone series in
    # opposite directions means neither has the power to rank them, so the
    # sweep is run again with more repeats. `k0` is the published behaviour --
    # commit and forget -- and has to be named now that KEEP is 2.0.
    "k0": {"keep_s": 0.0},
    "k1": {"keep_s": 1.0},
    "k2": {"keep_s": 2.0},
    "k3": {"keep_s": 3.0},
    "k4": {"keep_s": 4.0},
    "k6": {"keep_s": 6.0},
}


def replay(tr, audio: np.ndarray, policy: str, step_s: float = 0.65,
           max_cycles: int = 600, variant: str = "filtre") -> dict:
    """Run the streaming loop over `audio` in simulated real time.

    The cadence is the one in `app.py:_loop_live`:

        next decode = end of this decode + max(STEP_S, this decode * 0.5)

    so the wall interval between two decodes is the decode itself plus about
    STEP_S, and the buffer grows by that whole interval -- not by the decode
    time alone. Getting this wrong starved the buffer to 0.8 s, where Whisper
    hallucinates, and inflated the error rate to 30 %.

    The segmenter is not in the loop: no VAD gate, no turn detection, no
    utterance reset. One file is one utterance, which is what makes two decode
    policies comparable on byte-identical input.
    """
    if variant not in VARIANTS:
        raise SystemExit(f"variante inconnue : {variant!r} (connues : "
                         + ", ".join(VARIANTS) + ")")
    st = streaming.StreamingTranscriber(tr, **VARIANTS[variant])
    if policy != "agree2":
        if not hasattr(st, "policy"):
            raise SystemExit(
                f"politique {policy!r} demandee, mais streaming.py n-en connait qu-une"
            )
        st.policy = policy
    total = len(audio) / SR
    tk = Tracker()
    cycles: list[dict] = []

    abs_off = 0.0
    sim_t = min(step_s, total)  # nothing to decode before the audio arrives
    stale = 0
    # Committed words, in the audio's own time frame. The double detector
    # below needs that frame and cannot rebuild it: a committed word keeps the
    # timestamps of the buffer it was decoded in, and every trim moves that
    # buffer's origin, so the spans of two words committed on either side of a
    # trim are not comparable. Only this loop knows the origin, and only until
    # the trim is applied.
    com_abs: list[tuple[str, float, float]] = []

    while len(cycles) < max_cycles:
        if sim_t <= abs_off:
            sim_t = min(abs_off + step_s, total)
        lo, hi = int(abs_off * SR), int(min(sim_t, total) * SR)
        buf = audio[lo:hi]
        if len(buf) < MIN_SAMPLES:
            if sim_t >= total:
                break
            sim_t = min(sim_t + step_s, total)
            continue

        t0 = time.perf_counter()
        trim = st.step(buf)
        dt = time.perf_counter() - t0
        visible_at = sim_t + dt  # audio kept arriving while the GPU was busy

        tk.observe(visible_at, st.state.committed, st.state.pending, abs_off,
                   cycle=len(cycles))
        for w in st.state.committed[len(com_abs):]:
            com_abs.append((streaming._norm(w.text),
                            abs_off + w.start, abs_off + w.end))
        cycles.append(
            {
                "sim_t_s": round(visible_at, 3),
                "buffer_s": round(len(buf) / SR, 3),
                "decode_ms": round(dt * 1000.0, 2),
                "committed": len(st.state.committed),
                "pending": len(st.state.pending),
                "trim_s": round(trim, 3),
            }
        )
        abs_off += trim
        sim_t = visible_at + max(step_s, dt * 0.5)

        # Past the end of the file the buffer no longer grows, so the loop can
        # only be waiting for words that will never settle.
        if visible_at >= total:
            stale = stale + 1 if trim <= 0.0 else 0
            if stale >= 2 or abs_off >= total - 0.1:
                break

    # Holding committed audio as context risks committing the same word twice,
    # if its boundary drifts by more than the 20 ms of slack. A real double is
    # two adjacent committed words with the same text whose spans overlap;
    # "that that" in genuine speech does not overlap itself.
    #
    # Read from `com_abs`, not from `st.state.committed`: the latter mixes
    # time frames, which made this count 47 doubles on a 20-clip sweep at zero
    # retention -- where the mechanism it watches cannot run at all. Every one
    # of them was a word whose buffer-relative start sat below the end of a
    # word decoded one trim earlier.
    doubles = sum(
        1 for a, c in zip(com_abs, com_abs[1:])
        if a[0] and a[0] == c[0] and c[1] < a[2] - 1e-6
    )
    return {
        "cycles": cycles,
        "doubles": doubles,
        "words": tk.rows(st.state.committed),
        "committed_words": len(st.state.committed),
        "pending_words": len(st.state.pending),
        "streaming_text": st.text_so_far(),
        "audio_s": round(total, 3),
        "consumed_s": round(abs_off, 3),
        "sim_end_s": round(cycles[-1]["sim_t_s"], 3) if cycles else 0.0,
    }


# --------------------------------------------------------------------------
# provenance
# --------------------------------------------------------------------------
def _git() -> dict:
    def run(*args):
        try:
            return subprocess.run(
                ["git", *args], cwd=HERE, capture_output=True, text=True, timeout=10
            ).stdout.strip()
        except Exception:
            return ""

    return {
        "commit": run("rev-parse", "--short", "HEAD"),
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(run("status", "--porcelain")),
    }


def _gpu_clock() -> int | None:
    """Current SM clock in MHz, or None.

    Sampled at the edges of a run only: nvidia-smi costs tens of ms, so calling
    it per cycle would contaminate the very numbers it is meant to qualify.
    """
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=clocks.sm", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip().splitlines()
        return int(out[0].strip())
    except Exception:
        return None


# --------------------------------------------------------------------------
# statistics
# --------------------------------------------------------------------------
def _pct(values: list[float], q: float) -> float:
    vals = [v for v in values if v is not None and not math.isnan(v)]
    if not vals:
        return float("nan")
    return float(np.percentile(np.asarray(vals, dtype=float), q))


def summarise(rep: dict) -> dict:
    """Condense one replay into comparable figures.

    There is deliberately no RTF here. Defined as busy time over audio time it
    came out at 1.006 and was tautological: the simulated clock only advances
    through decode time and the wait that follows, so the ratio is fixed by
    construction. What actually says whether the loop keeps up is the buffer:
    bounded means it keeps up, growing means it does not. `duty_pct` says how
    much of the wall clock the GPU is busy, which is the headroom left.
    """
    words = rep["words"]
    cycles = rep["cycles"]
    disp = [w["display_lat_s"] for w in words]
    stab = [w["stable_lat_s"] for w in words]
    com = [w["commit_lat_s"] for w in words]
    churn = [w["churn"] for w in words]
    confirm = [w["confirm_cycles"] for w in words]
    decode = [c["decode_ms"] for c in cycles]
    busy = sum(decode) / 1000.0
    span = max(1e-9, rep.get("sim_end_s", 0.0))
    return {
        "words": len(words),
        "cycles": len(cycles),
        "display_p50_s": round(_pct(disp, 50), 3),
        "display_p90_s": round(_pct(disp, 90), 3),
        "stable_p50_s": round(_pct(stab, 50), 3),
        "commit_p50_s": round(_pct(com, 50), 3),
        "commit_p90_s": round(_pct(com, 90), 3),
        "confirm_cycles_p50": round(_pct(confirm, 50), 2),
        "revised_pct": round(100.0 * sum(1 for c in churn if c) / max(1, len(churn)), 1),
        "churn_per_word": round(sum(churn) / max(1, len(churn)), 2),
        "decode_p50_ms": round(_pct(decode, 50), 1),
        "decode_p90_ms": round(_pct(decode, 90), 1),
        "buffer_p90_s": round(_pct([c["buffer_s"] for c in cycles], 90), 2),
        "buffer_max_s": round(max([c["buffer_s"] for c in cycles] or [0]), 2),
        "duty_pct": round(100.0 * busy / span, 1),
        "lag_s": round(span - rep["audio_s"], 2),
        "uncommitted_s": round(rep["audio_s"] - rep.get("consumed_s", 0.0), 2),
        "doubles": rep.get("doubles", 0),
        "error_rate": rep.get("error_rate"),
        "error_unit": rep.get("error_unit"),
    }


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def _audio_list(spec: str) -> list[str]:
    """Resolve --audio into a list of files: a name, a glob, or the fixtures."""
    import glob as _glob

    if spec == "fixtures":
        found = sorted(_glob.glob(os.path.join(FIXTURES, "*.wav")))
        if not found:
            raise SystemExit("aucun extrait ; lance 'python bench.py fixtures' d-abord")
        return found
    direct = os.path.join(HERE, spec)
    if os.path.isfile(direct):
        return [direct]
    found = sorted(_glob.glob(direct))
    if not found:
        raise SystemExit(f"audio introuvable : {spec}")
    return found


def _unlock(tr) -> None:
    """Forget the language vote between two clips.

    `Transcriber` locks the language after three agreeing votes, which is right
    for a live session but wrong for a fixture set that spans languages: the
    Chinese control would be decoded as English and its error rate would mean
    nothing. Each clip gets a fresh vote, as if it were its own session.
    """
    if tr.requested == "auto":
        tr.locked = None
        tr._votes = {}


def cmd_run(args) -> None:
    import asr

    os.makedirs(RUNS, exist_ok=True)
    files = _audio_list(args.audio)
    print(f"audio   : {len(files)} fichier(s)")
    print(f"modele  : {args.model} / {args.compute}")
    tr = asr.Transcriber(model_size=args.model, compute_type=args.compute,
                         language=args.language)

    clips = []
    for path in files:
        x, native = load_audio(path)
        _unlock(tr)
        # Reference text: the accurate offline decode the app itself falls back
        # on at the end of an utterance. Measuring against it isolates what
        # streaming costs from what Whisper gets wrong, which is the question.
        reference, lang, _ = tr.transcribe(x)
        n, uniq = token_count(reference), distinct_count(reference)
        if n < 8:
            print(f"  {os.path.basename(path):22s} ECARTE : {n} jetons de reference")
            continue
        if n > 30 and n > 3 * uniq:
            # A reference that repeats itself is a decoder loop, not speech:
            # 238 words for 16 distinct ones. Scoring against it is nonsense.
            print(f"  {os.path.basename(path):22s} ECARTE : reference en boucle "
                  f"({n} jetons pour {uniq} distincts)")
            continue
        clips.append({"path": path, "name": os.path.basename(path), "audio": x,
                      "native_rate": native, "reference": reference, "language": lang})
        print(f"  {os.path.basename(path):22s} {len(x)/SR:5.1f} s  [{lang}]  "
              f"{n:4d} jetons de reference")
    if not clips:
        raise SystemExit("aucun extrait exploitable")

    # Warm-up. Without it the first cycles read the 210 MHz idle clock and
    # every percentile below is wrong.
    warm = clips[0]["audio"][: int(5 * SR)]
    for _ in range(args.warmup):
        tr.model.transcribe(warm, language=tr.locked, beam_size=1,
                            temperature=0.0, word_timestamps=True)
    clock_before = _gpu_clock()

    items = []
    for k in range(args.repeats):
        for clip in clips:
            _unlock(tr)
            if tr.requested == "auto":
                # The replay must not spend its first cycles guessing: the
                # reference pass already settled this clip's language.
                tr.locked = clip["language"]
            rep = replay(tr, clip["audio"], policy=args.policy, step_s=args.step,
                         variant=args.variant)
            rep["error_rate"], rep["error_unit"] = error_rate(
                rep["streaming_text"], clip["reference"]
            )
            rep["audio_name"] = clip["name"]
            rep["repeat"] = k + 1
            s = summarise(rep)
            items.append({"summary": s, **rep})
            print(
                f"  essai {k+1}/{args.repeats} {clip['name']:20s} "
                f"{s['words']:3d} mots, affichage p50 {s['display_p50_s']:5.2f} s, "
                f"figement p50 {s['commit_p50_s']:5.2f} s, "
                f"{s['revised_pct']:4.0f} % repris, "
                f"{s['error_unit']} {100*s['error_rate']:5.1f} %"
            )

    clock_after = _gpu_clock()
    if clock_before or clock_after:
        print(f"horloge GPU : {clock_before} -> {clock_after} MHz")
    if clock_before and clock_after and min(clock_before, clock_after) < 800:
        # 1785 MHz is this laptop's boost ceiling and 210 MHz its idle floor.
        # Mid-range values are the power limit, not a cold clock, and they hit
        # every run alike -- so they do not break a comparison, they only move
        # the absolute figures.
        print("ATTENTION : horloge basse, les valeurs absolues sont pessimistes")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    doc = {
        "label": args.label,
        "stamp": stamp,
        "git": _git(),
        "config": {
            "audio": args.audio,
            "files": [c["name"] for c in clips],
            "audio_s": round(sum(len(c["audio"]) for c in clips) / SR, 2),
            "model": args.model,
            "compute": args.compute,
            "language": args.language,
            "policy": args.policy,
            "step_s": args.step,
            "repeats": args.repeats,
            "warmup": args.warmup,
        },
        "gpu_sm_mhz": {"before": clock_before, "after": clock_after},
        "references": {c["name"]: c["reference"] for c in clips},
        "items": items,
        "median": _median_summary([i["summary"] for i in items]),
    }
    path = os.path.join(RUNS, f"{stamp}_{args.label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print()
    print("ecrit   :", path)
    _show(doc["median"], args.label)


def _prepare(args):
    """Load the clips, their reference decodes, and warm the GPU up."""
    import asr

    files = _audio_list(args.audio)
    print(f"audio   : {len(files)} fichier(s)")
    print(f"modele  : {args.model} / {args.compute}")
    tr = asr.Transcriber(model_size=args.model, compute_type=args.compute,
                         language=args.language)
    clips = []
    for path in files:
        x, native = load_audio(path)
        _unlock(tr)
        reference, lang, _ = tr.transcribe(x)
        n, uniq = token_count(reference), distinct_count(reference)
        if n < 8:
            print(f"  {os.path.basename(path):22s} ECARTE : {n} jetons de reference")
            continue
        if n > 30 and n > 3 * uniq:
            print(f"  {os.path.basename(path):22s} ECARTE : reference en boucle "
                  f"({n} jetons pour {uniq} distincts)")
            continue
        clips.append({"path": path, "name": os.path.basename(path), "audio": x,
                      "native_rate": native, "reference": reference, "language": lang})
        print(f"  {os.path.basename(path):22s} {len(x)/SR:5.1f} s  [{lang}]  "
              f"{n:4d} jetons de reference")
    if not clips:
        raise SystemExit("aucun extrait exploitable")
    warm = clips[0]["audio"][: int(5 * SR)]
    for _ in range(args.warmup):
        tr.model.transcribe(warm, language=tr.locked, beam_size=1,
                            temperature=0.0, word_timestamps=True)
    return tr, clips


def _one(tr, clip, args, variant):
    _unlock(tr)
    if tr.requested == "auto":
        # The replay must not spend its first cycles guessing: the reference
        # pass already settled this clip's language.
        tr.locked = clip["language"]
    rep = replay(tr, clip["audio"], policy=args.policy, step_s=args.step,
                 variant=variant)
    rep["error_rate"], rep["error_unit"] = error_rate(
        rep["streaming_text"], clip["reference"]
    )
    rep["audio_name"] = clip["name"]
    rep["variant"] = variant
    return rep


def _write(args, label, clips, items, clocks, extra=None) -> str:
    os.makedirs(RUNS, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    doc = {
        "label": label,
        "stamp": stamp,
        "git": _git(),
        "config": {
            "audio": args.audio,
            "files": [c["name"] for c in clips],
            "audio_s": round(sum(len(c["audio"]) for c in clips) / SR, 2),
            "model": args.model,
            "compute": args.compute,
            "language": args.language,
            "policy": args.policy,
            "step_s": args.step,
            "repeats": args.repeats,
            "warmup": args.warmup,
            **(extra or {}),
        },
        "gpu_sm_mhz": clocks,
        "references": {c["name"]: c["reference"] for c in clips},
        "items": items,
        "median": _median_summary([i["summary"] for i in items]),
    }
    path = os.path.join(RUNS, f"{stamp}_{label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return path


def cmd_ab(args) -> None:
    """Measure several variants alternately, in one process.

    Two separate runs are not comparable on timings: between them the GPU
    clock moved from 1230 to 1515 MHz and the median decode fell from 334 to
    281 ms, which flattered the candidate by about 50 ms a cycle for reasons
    that had nothing to do with it. Here each clip is decoded by every variant
    back to back, and the order is reversed on every other repeat, so whatever
    drift remains is shared and cancels.
    """
    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    for v in variants:
        if v not in VARIANTS:
            raise SystemExit(f"variante inconnue : {v!r} (connues : "
                             + ", ".join(VARIANTS) + ")")
    tr, clips = _prepare(args)
    clock_before = _gpu_clock()

    bags: dict[str, list] = {v: [] for v in variants}
    for k in range(args.repeats):
        order = variants if k % 2 == 0 else list(reversed(variants))
        for clip in clips:
            for v in order:
                rep = _one(tr, clip, args, v)
                s = summarise(rep)
                rep["repeat"] = k + 1
                bags[v].append({"summary": s, **rep})
                print(f"  essai {k+1}/{args.repeats} {clip['name']:20s} "
                      f"{v:8s} {s['words']:3d} mots, "
                      f"figement p50 {s['commit_p50_s']:5.2f} s, "
                      f"{s['confirm_cycles_p50']:4.1f} cycles, "
                      f"{s['revised_pct']:4.0f} % repris, "
                      f"{s['error_unit']} {100*s['error_rate']:5.1f} %")

    clocks = {"before": clock_before, "after": _gpu_clock()}
    print(f"horloge GPU : {clocks['before']} -> {clocks['after']} MHz")
    print()
    written = []
    for v in variants:
        label = f"{args.label}-{v}"
        written.append(_write(args, label, clips, bags[v], clocks,
                              extra={"variant": v, "ab_with": variants}))
        print("ecrit   :", written[-1])
    print()
    for v in variants:
        _show(_median_summary([i["summary"] for i in bags[v]]), v)


def _median_summary(summaries: list[dict]) -> dict:
    """Median of each metric across repeats.

    Median, not mean: one repeat landing on a Windows hiccup should not move
    the figure, and that happens often enough to matter.
    """
    out: dict = {}
    for key in summaries[0]:
        vals = [
            s[key] for s in summaries
            if isinstance(s[key], (int, float))
            and not (isinstance(s[key], float) and math.isnan(s[key]))
        ]
        if vals:
            out[key] = round(float(np.median(vals)), 3)
        else:
            out[key] = summaries[0][key]
    return out


LABELS = [
    ("display_p50_s", "affichage p50", "s"),
    ("display_p90_s", "affichage p90", "s"),
    ("stable_p50_s", "stabilise p50", "s"),
    ("commit_p50_s", "figement p50", "s"),
    ("commit_p90_s", "figement p90", "s"),
    ("confirm_cycles_p50", "cycles de confirmation", ""),
    ("revised_pct", "mots repris", "%"),
    ("churn_per_word", "reecritures/mot", ""),
    ("decode_p50_ms", "decodage p50", "ms"),
    ("decode_p90_ms", "decodage p90", "ms"),
    ("buffer_p90_s", "tampon p90", "s"),
    ("buffer_max_s", "tampon max", "s"),
    ("duty_pct", "GPU occupe", "%"),
    ("lag_s", "retard final", "s"),
    ("uncommitted_s", "audio non fige", "s"),
    ("doubles", "mots figes en double", ""),
    ("error_rate", "ecart au hors-ligne", "x"),
    ("words", "mots mesures", ""),
    ("cycles", "cycles", ""),
]


def _show(med: dict, label: str) -> None:
    print(f"--- {label} ---")
    for key, name, unit in LABELS:
        v = med.get(key)
        if v is None:
            continue
        if unit == "x":
            print(f"  {name:22s} {100*float(v):8.1f} %")
        else:
            print(f"  {name:22s} {float(v):8.3f} {unit}")


def _load_runs() -> list[dict]:
    if not os.path.isdir(RUNS):
        return []
    out = []
    for name in sorted(os.listdir(RUNS)):
        if name.endswith(".json"):
            with open(os.path.join(RUNS, name), encoding="utf-8") as f:
                doc = json.load(f)
            doc["_file"] = name
            out.append(doc)
    return out


def find_run(label: str) -> dict:
    """Most recent run carrying this label, or this exact file name."""
    runs = _load_runs()
    exact = [r for r in runs if r["_file"] == label or r["_file"] == label + ".json"]
    if exact:
        return exact[-1]
    named = [r for r in runs if r["label"] == label]
    if not named:
        raise SystemExit(f"aucun run nomme {label!r}; 'python bench.py list' pour voir")
    return named[-1]


def cmd_list(args) -> None:
    runs = _load_runs()
    if not runs:
        raise SystemExit("aucun run; lance 'python bench.py run --label ...'")
    print(f"{'quand':17s} {'label':24s} {'commit':9s} {'audio':14s} {'politique':10s}")
    for r in runs:
        g, c = r["git"], r["config"]
        print(
            f"{r['stamp']:17s} {r['label']:24s} "
            f"{g['commit'] + ('*' if g['dirty'] else ''):9s} "
            f"{c['audio']:14s} {c['policy']:10s} "
            f"{len(c.get('files', [])) or 1:2d} fich."
        )


def cmd_compare(args) -> None:
    base, cand = find_run(args.baseline), find_run(args.candidate)
    a, b = base["median"], cand["median"]
    print(f"reference : {base['label']}  ({base['git']['commit']}, {base['stamp']})")
    print(f"candidat  : {cand['label']}  ({cand['git']['commit']}, {cand['stamp']})")
    if base["config"]["audio"] != cand["config"]["audio"]:
        print("ATTENTION : audio different, la comparaison ne vaut rien")
    print()
    print(f"{'metrique':22s} {'reference':>11s} {'candidat':>11s} {'ecart':>11s}")
    for key, name, unit in LABELS:
        x, y = a.get(key), b.get(key)
        if x is None or y is None:
            continue
        x, y = float(x), float(y)
        if unit == "x":
            x, y = 100 * x, 100 * y
        delta = y - x
        rel = f"{100*delta/x:+.1f} %" if x else "n/a"
        print(f"{name:22s} {x:11.3f} {y:11.3f} {delta:+8.3f} ({rel})")


def _walsh_median(d: list) -> float:
    """Hodges-Lehmann estimate of the paired shift: the median of the averages
    of every pair of differences, itself included. It is to the Wilcoxon test
    what the mean is to the t-test -- the size of the effect the p-value is
    about -- and unlike the median of the differences it does not sit on one
    observation."""
    w = [(d[i] + d[j]) / 2.0 for i in range(len(d)) for j in range(i, len(d))]
    return float(np.median(w))


def cmd_paired(args) -> None:
    """Rank the variants of one `ab` run by paired comparison across clips.

    `compare` reads the pooled median of each run, which is what two sweeps of
    `keep_s` were read on -- and they came out non-monotone in opposite
    directions. The pooled median cannot do this job: it mixes how hard a clip
    is with what the variant does, and clip difficulty is the larger of the
    two by far. Here every variant meets every clip, so the comparison is
    paired and the clip's own difficulty cancels.

    The independent unit is the clip, not the replay: repeats of one clip are
    the same audio measured again, so they are averaged into one number per
    clip first and the test is run across clips. Treating 8 repeats of 20
    clips as 160 observations would shrink the interval by claiming evidence
    that is not there.
    """
    from scipy import stats

    runs = []
    for name in sorted(os.listdir(RUNS)):
        if not name.endswith(".json"):
            continue
        doc = json.load(open(os.path.join(RUNS, name), encoding="utf-8"))
        if doc["label"].startswith(args.label + "-"):
            runs.append(doc)
    if len(runs) < 2:
        raise SystemExit(f"il faut au moins deux variantes nommees "
                         f"{args.label}-* ; 'python bench.py list' pour voir")

    # Keep the run written last for each variant: a label can be measured
    # again, and the newest is the one the caller means.
    byv: dict[str, dict] = {}
    for doc in sorted(runs, key=lambda d: d["stamp"]):
        byv[doc["config"].get("variant", doc["label"])] = doc
    variants = list(byv)

    key = args.metric
    # Per clip, per variant: the median over repeats.
    cells: dict[str, dict[str, float]] = {}
    extras: dict[str, dict[str, list]] = {}
    for v, doc in byv.items():
        bag: dict[str, list] = {}
        for it in doc["items"]:
            s = it["summary"]
            if key not in s or s[key] is None:
                continue
            val = float(s[key])
            if math.isnan(val):
                continue
            bag.setdefault(it["audio_name"], []).append(val)
            extras.setdefault(v, {}).setdefault("buffer_max_s", []).append(
                float(s.get("buffer_max_s", float("nan"))))
            extras[v].setdefault("doubles", []).append(int(s.get("doubles", 0)))
        for clip, vals in bag.items():
            cells.setdefault(clip, {})[v] = float(np.median(vals))

    clips = sorted(c for c, row in cells.items() if len(row) == len(variants))
    dropped = sorted(set(cells) - set(clips))
    if len(clips) < 4:
        raise SystemExit("moins de 4 extraits mesures par toutes les "
                         "variantes : rien a classer")

    scale = 100.0 if key in ("error_rate",) else 1.0
    unit = "%" if scale == 100.0 else ""
    print(f"serie    : {args.label}  ({len(clips)} extraits x "
          f"{byv[variants[0]]['config']['repeats']} essais, "
          f"{byv[variants[0]]['git']['commit']})")
    print(f"metrique : {key}  (mediane par extrait, puis apparie entre extraits)")
    if dropped:
        print(f"ecartes  : {', '.join(dropped)} (pas mesures partout)")
    print()
    print(f"{'variante':10s} {'mediane':>10s} {'moyenne':>10s} {'pire':>10s} "
          f"{'tampon max':>11s} {'doubles':>8s}")
    for v in variants:
        col = [cells[c][v] for c in clips]
        bmax = max(x for x in extras.get(v, {}).get("buffer_max_s", [0])
                   if not math.isnan(x))
        ndub = sum(extras.get(v, {}).get("doubles", [0]))
        print(f"{v:10s} {scale*float(np.median(col)):9.2f}{unit} "
              f"{scale*float(np.mean(col)):9.2f}{unit} "
              f"{scale*max(col):9.2f}{unit} {bmax:10.2f} s {ndub:8d}")
    print()
    print("appariement : ecart (ligne - colonne), estime de Hodges-Lehmann, "
          "p de Wilcoxon bilateral")
    print("un ecart negatif veut dire que la ligne mesure plus bas que la colonne")
    print()
    for i, a in enumerate(variants):
        for b in variants[i + 1:]:
            d = [cells[c][a] - cells[c][b] for c in clips]
            wins = sum(1 for x in d if x < 0)
            ties = sum(1 for x in d if x == 0)
            hl = _walsh_median(d)
            try:
                p = float(stats.wilcoxon(d, zero_method="wilcox").pvalue)
            except ValueError:   # every difference is zero
                p = 1.0
            mark = "***" if p < 0.01 else "**" if p < 0.05 else "   "
            print(f"  {a:>6s} - {b:<6s} {scale*hl:+8.2f}{unit}  "
                  f"p = {p:6.4f} {mark}  "
                  f"{wins}/{len(d) - ties - wins} extraits plus bas/plus haut"
                  + (f", {ties} ex aequo" if ties else ""))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="mesurer une variante")
    r.add_argument("--label", required=True)
    r.add_argument("--audio", default="fixtures",
                   help="un fichier, un motif, ou \"fixtures\"")
    r.add_argument("--model", default="large-v3-turbo")
    r.add_argument("--compute", default="float16")
    r.add_argument("--language", default="auto")
    r.add_argument("--policy", default="agree2")
    r.add_argument("--step", type=float, default=0.65)  # app.App.STEP_S
    r.add_argument("--repeats", type=int, default=3)
    r.add_argument("--warmup", type=int, default=4)
    r.set_defaults(func=cmd_run)

    a = sub.add_parser("ab", help="mesurer plusieurs variantes en alternance")
    a.add_argument("--label", required=True)
    a.add_argument("--variants", default="etabli,filtre")
    a.add_argument("--audio", default="fixtures")
    a.add_argument("--model", default="large-v3-turbo")
    a.add_argument("--compute", default="float16")
    a.add_argument("--language", default="auto")
    a.add_argument("--policy", default="agree2")
    a.add_argument("--step", type=float, default=0.65)
    a.add_argument("--repeats", type=int, default=3)
    a.add_argument("--warmup", type=int, default=4)
    a.set_defaults(func=cmd_ab)

    f = sub.add_parser("fixtures", help="decouper le jeu d-extraits")
    f.add_argument("--count", type=int, default=6)
    f.add_argument("--min-source-s", type=int, default=300)
    f.add_argument("--candidates", type=int, default=8)
    f.add_argument("--min-tokens", type=int, default=12)
    f.add_argument("--model", default="large-v3-turbo")
    f.add_argument("--compute", default="float16")
    f.set_defaults(func=cmd_fixtures)

    sub.add_parser("list", help="lister les runs").set_defaults(func=cmd_list)

    c = sub.add_parser("compare", help="comparer deux runs")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.set_defaults(func=cmd_compare)

    w = sub.add_parser("paired", help="classer les variantes d-un run ab")
    w.add_argument("label", help="le prefixe du run ab, p.ex. keep20")
    w.add_argument("--metric", default="error_rate")
    w.set_defaults(func=cmd_paired)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
