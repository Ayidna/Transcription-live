"""Audio capture: microphone or Windows WASAPI loopback (system sound).

Backend is `soundcard`: unlike PortAudio/sounddevice (whose bundled PortAudio
19.7-devel has no loopback support), it exposes WASAPI loopback natively and
resamples to the requested rate itself.

Produces mono float32 blocks at 16 kHz and cuts them into utterances: Silero
decides what is a voice, and a turn detector decides when a sentence is over.
"""
from __future__ import annotations

import os
import queue
import threading
import time
import warnings
import wave
from dataclasses import dataclass

import numpy as np
import soundcard as sc

warnings.filterwarnings("ignore", module="soundcard")

TARGET_SR = 16000
BLOCK = 512  # ~32 ms at 16 kHz


@dataclass
class Device:
    name: str
    loopback: bool
    handle: object  # soundcard microphone object

    @property
    def label(self) -> str:
        return f"[{'SYSTÈME' if self.loopback else 'MICRO'}] {self.name}"


def list_devices() -> list[Device]:
    """Real microphones plus every speaker exposed as a loopback source."""
    devices: list[Device] = []
    try:
        default_mic = sc.default_microphone()
        default_mic_name = default_mic.name if default_mic else None
    except Exception:
        default_mic_name = None
    try:
        default_spk = sc.default_speaker()
        default_spk_name = default_spk.name if default_spk else None
    except Exception:
        default_spk_name = None

    try:
        mics = sc.all_microphones(include_loopback=False)
    except Exception:
        mics = []
    for mic in mics:
        devices.append(Device(name=mic.name, loopback=False, handle=mic))

    try:
        speakers = sc.all_speakers()
    except Exception:
        speakers = []
    for spk in speakers:
        try:
            handle = sc.get_microphone(id=str(spk.name), include_loopback=True)
        except Exception:
            continue
        devices.append(Device(name=spk.name, loopback=True, handle=handle))

    def sort_key(d: Device) -> tuple:
        default = d.name in (default_mic_name, default_spk_name)
        return (not default, d.loopback, d.name.lower())

    return sorted(devices, key=sort_key)


def has_speech(block: np.ndarray, noise_floor: float) -> bool:
    """Guard against Whisper hallucinating sentences out of near-silence.

    Whisper invents fluent text from room noise ("Here, I will introduce..."),
    so anything barely above the measured noise floor is not sent to it.
    """
    if len(block) == 0:
        return False
    rms = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
    return rms > max(noise_floor * 3.0, 0.004)


@dataclass
class Utterance:
    audio: np.ndarray
    start: float
    end: float
    seq: int


class SpeechGate:
    """Silero VAD, driven one frame at a time, to say whether a voice is on.

    An energy test cannot tell a voice from a noise of the same loudness, and
    both of its failures were measured here on synthetic noise:

    * Bursty noise -- a keyboard, a door -- opened **12 utterances over 13.4 s**
      of pure non-speech, each one a wasted Whisper decode and a chance to
      invent text. Silero refused all twelve.
    * Steady noise is worse than it looks. The floor adapts to it, the
      threshold climbs with the floor, and at 5 dB of signal-to-noise the
      speech itself no longer reaches it: **zero utterances, the segmenter
      goes deaf**. Silero found 13.3 s of speech in the same signal.

    The model is run on its own 512-sample frame (32 ms) with its recurrent
    state carried across calls, so each block costs one pass and nothing is
    ever recomputed. Measured at well under a millisecond a frame.

    It fails open: if onnxruntime or the model is missing, every block counts
    as speech and the energy test alone decides, which is what the app did
    before. Going deaf would be a worse failure than being noisy.
    """

    FRAME = 512          # the model's own frame: 32 ms at 16 kHz
    CONTEXT = 64         # samples of the previous frame the model wants
    ON = 0.5             # start believing a voice is there
    OFF = 0.35           # and stop only below this, so a breath does not cut

    def __init__(self) -> None:
        self.ready = False
        self.prob = 0.0
        self.speech = False
        try:
            from faster_whisper.vad import get_vad_model

            self._sess = get_vad_model().session
            self.ready = True
        except Exception:
            self._sess = None
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, self.CONTEXT), dtype=np.float32)
        self._tail = np.zeros(0, dtype=np.float32)
        self.prob = 0.0
        self.speech = False

    def push(self, block: np.ndarray) -> bool:
        """Feed a block; answer whether a voice is speaking right now."""
        if not self.ready:
            return True
        self._tail = np.concatenate(
            (self._tail, np.asarray(block, dtype=np.float32).reshape(-1))
        )
        while self._tail.size >= self.FRAME:
            frame = self._tail[: self.FRAME]
            self._tail = self._tail[self.FRAME :]
            x = np.concatenate((self._ctx, frame.reshape(1, -1)), axis=1)
            try:
                probs, self._h, self._c = self._sess.run(
                    None, {"input": x, "h": self._h, "c": self._c}
                )
            except Exception:
                self.ready = False
                return True
            self.prob = float(np.asarray(probs).reshape(-1)[-1])
            self._ctx = frame[-self.CONTEXT :].reshape(1, -1).copy()
            self.speech = self.prob > (self.OFF if self.speech else self.ON)
        return self.speech


class TurnDetector:
    """Says whether the speaker has *finished*, not merely paused.

    A silence timer cannot tell the two apart, so the app waited 900 ms for
    every sentence to be sure. Reading back 238 utterances the app had itself
    recorded showed what that costs: the median saved utterance holds **three
    sentences and 54 words**, and 72.7 % of them hold two or more. NLLB was
    therefore being handed three sentences at a time, which is the real reason
    live translation lagged and drifted.

    This is Pipecat's Smart Turn v3.2 (BSD-2): Whisper Tiny plus a linear
    classifier, ~8 M parameters, run on the last 8 s of the sentence. It reads
    the audio itself, not a transcript, so it hears the prosody -- which is
    what distinguishes a finished sentence from a breath.

    Measured here on 26 minutes of real lecture, against Whisper's full
    beam-search decode of each utterance:

        threshold   cuts   on a sentence end   mid-sentence   ends caught
        0.50        244       79.9 %             20.1 %          77 %
        0.95        193       88.6 %             11.4 %          68 %
        0.98        133       92.5 %              7.5 %          48 %

    0.95 is the default because the two errors are not symmetric: a cut in the
    wrong place splits a sentence and is visible in the translation, while a
    missed cut merely leaves the old 900 ms behaviour. Raise it to 0.98 to be
    stricter still.

    It fails open: with no model file, no onnxruntime or no transformers, the
    detector simply never fires and the 900 ms rule keeps running as before.
    """

    SR = TARGET_SR
    WINDOW = 8 * TARGET_SR     # the model takes at most 8 s
    THRESHOLD = 0.95
    PATH = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "models", "smart-turn", "smart-turn-v3.2-cpu.onnx",
    )

    def __init__(self) -> None:
        self.ready = False
        self.prob = 0.0
        self._sess = None
        self._fx = None

    def load(self) -> bool:
        """Load the model. Slow (it imports transformers), so call it off the
        audio thread."""
        if self.ready:
            return True
        try:
            import onnxruntime as ort
            from transformers import WhisperFeatureExtractor

            if not os.path.exists(self.PATH):
                return False
            # faster-whisper's own extractor is NOT interchangeable here: it
            # produces 801 frames instead of 800 and normalises differently,
            # and the classifier was trained on the transformers one.
            self._fx = WhisperFeatureExtractor(chunk_length=8)
            opts = ort.SessionOptions()
            opts.graph_optimization_level = (
                ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            )
            self._sess = ort.InferenceSession(
                self.PATH, opts, providers=["CPUExecutionProvider"]
            )
            self.ready = True
        except Exception:
            self.ready = False
        return self.ready

    def done(self, audio: np.ndarray) -> float:
        """Probability that the turn is over. 0.0 when unavailable."""
        if not self.ready:
            return 0.0
        a = np.asarray(audio, dtype=np.float32).reshape(-1)
        if a.size == 0:
            return 0.0
        # Keep the END of the speech and pad on the LEFT, the way the model
        # was trained: what matters is how the turn finishes.
        a = a[-self.WINDOW :] if a.size > self.WINDOW else np.pad(
            a, (self.WINDOW - a.size, 0), mode="constant"
        )
        try:
            x = self._fx(
                a, sampling_rate=self.SR, return_tensors="np",
                padding="max_length", max_length=self.WINDOW,
                truncation=True, do_normalize=True,
            )
            f = np.expand_dims(
                x.input_features.squeeze(0).astype(np.float32), 0
            )
            # The ONNX graph already applies the sigmoid, despite the output
            # being named "logits": this is a probability, not a logit.
            self.prob = float(self._sess.run(None, {"input_features": f})[0][0][0])
        except Exception:
            self.ready = False
            return 0.0
        return self.prob


class Segmenter:
    """Cuts the stream into utterances, on Silero's verdict.

    The voice/no-voice call is made by `SpeechGate`; the energy test
    survives only as a fallback when Silero cannot be loaded.

    Keeps a short pre-roll so the first phoneme is never clipped, closes an
    utterance after `silence_ms` of quiet, and force-flushes long monologues
    while carrying the tail over so no word is lost at the seam.
    """

    # Samples kept for the waveform display: 64 ms at 16 kHz.
    WAVE_SAMPLES = 1024

    def __init__(
        self,
        # silence_ms: a lecturer pauses mid-sentence while enumerating ("dams,
        # embankments, canals…"); 650 ms split those into one-word utterances
        # that Whisper then transcribed without any context, so they came out
        # as garbage. 900 ms keeps the enumeration in one piece.
        silence_ms: int = 900,
        min_speech_ms: int = 400,
        # max_speech_s: each force-flush cuts mid-word and makes Whisper
        # duplicate or invent text at the seam. Whisper's own window is 30 s, so
        # 20 s stays within it while flushing far less often.
        max_speech_s: float = 20.0,
        preroll_ms: int = 300,
        # quick_silence_ms: used instead of silence_ms once the turn detector
        # says the speaker has finished rather than merely paused. The verdict
        # lands about 200 ms into the silence, so 300 ms is reachable and
        # saves 600 ms on every sentence it catches.
        quick_silence_ms: int = 300,
    ):
        self.silence_samples = int(TARGET_SR * silence_ms / 1000)
        self.quick_silence = int(TARGET_SR * quick_silence_ms / 1000)
        # Written by the turn-detector thread, read by the audio thread. A
        # plain bool needs no lock in CPython, and taking one inside an audio
        # callback would be a worse idea than reading a stale value.
        self.turn_done = False
        self.min_speech = int(TARGET_SR * min_speech_ms / 1000)
        self.max_speech = int(TARGET_SR * max_speech_s)
        self.preroll = int(TARGET_SR * preroll_ms / 1000)
        self.noise_floor = 0.0015
        self.level = 0.0
        self.gate = SpeechGate()
        # The newest slice of sound, kept for the display only: a single RMS
        # number can drive a bar but not a waveform, which needs the samples
        # themselves. 1024 samples at 16 kHz is 64 ms -- long enough for one
        # screen of wave and for an FFT with usable resolution, short enough
        # that copying it every block costs nothing.
        self.recent = np.zeros(self.WAVE_SAMPLES, dtype=np.float32)
        self.in_speech = False
        self._buf: list[np.ndarray] = []
        self._buf_len = 0
        self._pre: list[np.ndarray] = []
        self._pre_len = 0
        self._silence_run = 0
        self._seq = 0
        self._t0 = 0.0

    def _keep(self, block: np.ndarray) -> None:
        """Slide the newest samples into the display ring."""
        flat = np.asarray(block, dtype=np.float32).reshape(-1)
        n = self.recent.size
        if flat.size >= n:
            self.recent = flat[-n:].copy()
        else:
            self.recent = np.concatenate((self.recent[flat.size:], flat))

    def _thresholds(self) -> tuple[float, float]:
        on = max(self.noise_floor * 3.2, 0.0035)
        off = max(self.noise_floor * 1.8, 0.0022)
        return on, off

    def push(self, block: np.ndarray, t: float) -> list[Utterance]:
        """Feed a 16 kHz mono block; return completed utterances."""
        out: list[Utterance | None] = []
        if len(block) == 0:
            return []
        rms = float(np.sqrt(np.mean(block**2)) + 1e-9)
        self.level = rms
        self._keep(block)
        on, off = self._thresholds()

        heard = self.gate.push(block)
        if self.gate.ready:
            # Silero decides. The energy test stays only as a floor against
            # near-silence the model is unsure about, and the ambient floor
            # keeps being tracked for the level display.
            voiced = heard and rms > max(self.noise_floor * 0.9, 0.0008)
            if not heard:
                self.noise_floor = 0.97 * self.noise_floor + 0.03 * rms
        elif self.in_speech:
            voiced = rms > off
        else:
            voiced = rms > on
            if not voiced:
                # Track the ambient floor only while idle.
                self.noise_floor = 0.97 * self.noise_floor + 0.03 * rms

        if voiced:
            if not self.in_speech:
                self.in_speech = True
                self._buf = list(self._pre)
                self._buf_len = self._pre_len
                self._t0 = max(0.0, t - self._pre_len / TARGET_SR)
                self._pre.clear()
                self._pre_len = 0
            self._buf.append(block)
            self._buf_len += len(block)
            self._silence_run = 0
            if self._buf_len >= self.max_speech:
                out.append(self._close(t, keep_tail=True))
        elif self.in_speech:
            self._buf.append(block)
            self._buf_len += len(block)
            self._silence_run += len(block)
            # The 900 ms wait exists because a speaker pauses *inside* a
            # sentence. When the turn detector has recognised a finished
            # sentence, that reason is gone and the wait is pure latency.
            need = self.quick_silence if self.turn_done else self.silence_samples
            if self._silence_run >= need:
                out.append(self._close(t))
        else:
            self._pre.append(block)
            self._pre_len += len(block)
            while self._pre_len > self.preroll and self._pre:
                self._pre_len -= len(self._pre.pop(0))
        return [u for u in out if u is not None]

    def _close(self, t: float, keep_tail: bool = False) -> Utterance | None:
        audio = np.concatenate(self._buf) if self._buf else np.zeros(0, np.float32)
        # Capture this utterance's own start before keep_tail reassigns _t0 for
        # the NEXT one, otherwise a force-flushed segment is stamped with its end.
        start = self._t0
        self._buf, self._buf_len, self._silence_run = [], 0, 0
        self.in_speech = False
        self.turn_done = False
        if keep_tail and len(audio) > self.preroll:
            # Mid-sentence cut: carry the tail into the next utterance.
            tail = audio[-self.preroll :]
            self._pre, self._pre_len = [], 0
            self.in_speech = True
            self._buf = [tail]
            self._buf_len = len(tail)
            self._t0 = t - len(tail) / TARGET_SR
        if len(audio) < self.min_speech:
            return None
        self._seq += 1
        return Utterance(audio=audio, start=start, end=t, seq=self._seq)

    def tail(self, n: int) -> np.ndarray:
        """The last `n` samples of the sentence in progress, newest last.

        Read from another thread while the audio thread appends to `_buf`.
        Taking a snapshot of the list first is enough: appending to a list is
        atomic in CPython, so the worst case is missing the very last block,
        which is 32 ms of audio the detector does not need.
        """
        blocks, got, out = list(self._buf), 0, []
        for b in reversed(blocks):
            out.append(b)
            got += len(b)
            if got >= n:
                break
        if not out:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(out[::-1])[-n:]

    def flush(self, t: float) -> Utterance | None:
        if not self.in_speech:
            return None
        return self._close(t)


class StreamBuffer:
    """Audio of the sentence being spoken, for repeated partial decoding.

    Streaming mode re-decodes this growing buffer every few hundred ms, so it is
    reset once a sentence is committed instead of growing without bound.
    """

    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._len = 0
        self._lock = threading.Lock()
        self.start_time = 0.0

    def append(self, block: np.ndarray, t: float) -> None:
        with self._lock:
            if not self._chunks:
                self.start_time = max(0.0, t - len(block) / TARGET_SR)
            self._chunks.append(block)
            self._len += len(block)

    def get(self) -> tuple[np.ndarray, float]:
        with self._lock:
            if not self._chunks:
                return np.zeros(0, np.float32), self.start_time
            return np.concatenate(self._chunks), self.start_time

    def reset(self, t: float | None = None) -> None:
        with self._lock:
            self._chunks, self._len = [], 0
            if t is not None:
                self.start_time = t

    def trim(self, seconds: float) -> None:
        """Drop the first `seconds` of buffered audio.

        Streaming calls this once words are committed: the audio behind them is
        never decoded again, so a committed word can no longer change.
        """
        drop = int(seconds * TARGET_SR)
        if drop <= 0:
            return
        with self._lock:
            removed = 0
            while self._chunks and removed + len(self._chunks[0]) <= drop:
                removed += len(self._chunks.pop(0))
            if removed:
                self._len -= removed
                self.start_time += removed / TARGET_SR

    def keep_last(self, samples: int, t: float) -> None:
        """Between sentences, hold only a short pre-roll so the next sentence's
        first phoneme is already in the buffer when speech resumes."""
        with self._lock:
            while self._len > samples and len(self._chunks) > 1:
                self._len -= len(self._chunks.pop(0))
            self.start_time = max(0.0, t - self._len / TARGET_SR)

    @property
    def seconds(self) -> float:
        return self._len / TARGET_SR


class Recorder:
    """Streams a device into a 16 kHz WAV file and into a Segmenter."""

    def __init__(self, device: Device, wav_path: str | None = None):
        self.device = device
        self.wav_path = wav_path
        self.utterances: queue.Queue[Utterance] = queue.Queue()
        self.segmenter = Segmenter()
        self.turns = TurnDetector()
        self.stream = StreamBuffer()
        self.error: str | None = None
        self.started_at = 0.0
        self._wav: wave.Wave_write | None = None
        self._thread: threading.Thread | None = None
        self._turn_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._start_error: BaseException | None = None
        self._t = 0.0

    def start(self, timeout: float = 6.0) -> None:
        if self.wav_path:
            self._wav = wave.open(self.wav_path, "wb")
            self._wav.setnchannels(1)
            self._wav.setsampwidth(2)
            self._wav.setframerate(TARGET_SR)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._turn_thread = threading.Thread(target=self._watch_turns, daemon=True)
        self._turn_thread.start()
        # soundcard opens the stream inside the thread; surface failures here.
        if not self._ready.wait(timeout):
            self.stop()
            raise RuntimeError("le périphérique n'a pas démarré (timeout)")
        if self._start_error is not None:
            self.stop()
            raise self._start_error
        self.started_at = time.time()

    def _watch_turns(self) -> None:
        """Ask the turn detector, once, at the start of every silence.

        It runs on its own thread for two reasons. The audio thread must never
        block -- 80 ms of work there would cost dropped blocks and lost sound.
        And the worker thread is busy decoding Whisper for up to 400 ms at a
        time, which would push the verdict past the 300 ms it has to beat.

        Firing at ~120 ms of silence leaves the ~80 ms the detector needs, so
        the answer is ready before the shortened wait expires.
        """
        self.turns.load()
        if not self.turns.ready:
            return
        seg = self.segmenter
        fire_at = int(TARGET_SR * 0.120)
        asked = False
        while not self._stop.is_set():
            run = seg._silence_run if seg.in_speech else 0
            if run == 0:
                asked = False
            elif not asked and run >= fire_at and seg._buf_len >= seg.min_speech:
                asked = True
                audio = seg.tail(self.turns.WINDOW)
                if audio.size:
                    seg.turn_done = self.turns.done(audio) > self.turns.THRESHOLD
            self._stop.wait(0.02)

    def _loop(self) -> None:
        try:
            recorder = self.device.handle.recorder(
                samplerate=TARGET_SR, channels=1, blocksize=BLOCK
            )
        except Exception as exc:
            self._start_error = exc
            self._ready.set()
            return
        try:
            with recorder as rec:
                self._ready.set()
                while not self._stop.is_set():
                    data = rec.record(numframes=BLOCK)
                    block = np.asarray(data, dtype=np.float32)
                    if block.ndim > 1:
                        block = block.mean(axis=1)
                    if len(block) == 0:
                        continue
                    self._t += len(block) / TARGET_SR
                    if self._wav is not None:
                        pcm = np.clip(block, -1.0, 1.0)
                        try:
                            self._wav.writeframes((pcm * 32767).astype("<i2").tobytes())
                        except Exception:
                            pass
                    done = self.segmenter.push(block, self._t)
                    self.stream.append(block, self._t)
                    if not self.segmenter.in_speech and not done:
                        self.stream.keep_last(self.segmenter.preroll, self._t)
                    for utt in done:
                        self.utterances.put(utt)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self._start_error = self._start_error or exc
            self._ready.set()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._turn_thread is not None:
            self._turn_thread.join(timeout=2.0)
            self._turn_thread = None
        tail = self.segmenter.flush(self._t)
        if tail is not None:
            self.utterances.put(tail)
        if self._wav is not None:
            try:
                self._wav.close()
            except Exception:
                pass
            self._wav = None

    @property
    def level(self) -> float:
        return self.segmenter.level

    @property
    def recent(self) -> "np.ndarray":
        """The newest samples, for the waveform display."""
        return self.segmenter.recent

    @property
    def elapsed(self) -> float:
        return self._t
