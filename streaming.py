"""Word-by-word live transcription (LocalAgreement-2).

Block mode waits for the end of a sentence before decoding, so text lands in
one lump. Here the growing audio buffer is re-decoded every few hundred ms and
a word is *committed* only once two consecutive decodes agree on it. Committed
words never move again; everything after them is shown as provisional text that
keeps being revised. That is what makes subtitles readable live.

Reference: Macháček, Dabre & Bojar, "Turning Whisper into Real-Time Transcription
System" (LocalAgreement-n policy).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


# Chinese and Japanese (kana + kanji) write without spaces, so their tokens
# must be concatenated; Whisper still returns them one "word" at a time.
CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
_CJK = CJK
_WORDY = re.compile(r"^\w", re.UNICODE)


def separator(left: str, right: str) -> str:
    """What goes between two fragments: a space, unless either side is CJK."""
    if not left or not right:
        return ""
    return "" if CJK.match(right[0]) or CJK.match(left[-1]) else " "


def _norm(word: str) -> str:
    """Compare words without punctuation or case: Whisper changes those between
    decodes even when it has clearly heard the same word."""
    return re.sub(r"[^\w]+", "", word, flags=re.UNICODE).lower()


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class StreamState:
    committed: list[Word] = field(default_factory=list)
    pending: list[Word] = field(default_factory=list)

    @property
    def committed_text(self) -> str:
        return _join(self.committed)

    @property
    def pending_text(self) -> str:
        return _join(self.pending)


def _join(words: list[Word]) -> str:
    out = ""
    for w in words:
        bare = w.text.strip()
        if not bare:
            continue
        if not out:
            out = bare
        elif _CJK.match(bare) or _CJK.match(out[-1]):
            out += bare  # no spaces in Chinese or Japanese
        elif _WORDY.match(bare):
            out += " " + bare
        else:
            out += bare  # punctuation sticks to the previous word
    return re.sub(r"[ \t]+", " ", out).strip()


class StreamingTranscriber:
    """Decodes a growing buffer repeatedly and commits only stable words."""

    # How a word earns the right to be shown as final.
    #
    # "agreement" is LocalAgreement-2: wait until two consecutive decodes say
    # the same word. Safe, but it costs a whole cycle of latency, and the
    # team that published the method (ÚFAL's whisper_streaming) has since
    # deprecated it in favour of the policy below.
    #
    # "alignatt" commits on a single decode, from where each word sits in the
    # audio: a word that ended well before the edge of the buffer rests on
    # audio that is not going to change, so decoding it again gains nothing.
    # Only the words near the edge are held back.
    POLICY = "agreement"
    # Seconds of audio left uncommitted at the end of the buffer. Whisper's
    # last word routinely runs to the buffer edge whatever was really said,
    # so this margin is what keeps that guess out of the committed text.
    MARGIN = 0.8

    # Seconds of already-committed audio to keep in the buffer anyway.
    #
    # Both published policies conflate two decisions that are not the same
    # one: "this word is final on screen" and "its audio can be forgotten".
    # They conflate them because re-decoding is assumed expensive. Measured
    # here it is not -- a decode costs 289 ms plus 26 ms per second of buffer,
    # because Whisper's encoder pads to 30 s whatever it is given -- so a
    # committed word can keep its audio and still never move on screen. That
    # matters because committing earlier also trims earlier, which starves
    # the buffer of the context the decoder needs; the two effects cannot be
    # told apart unless they are separated.
    #
    # Measured on 20 clips from 18 recordings x 8 interleaved repeats, paired
    # across clips (`bench.py paired`). Retention against none: 15 to 17 clips
    # in 20 lower, p <= 0.004, and words rewritten fall from 32 % to ~24 %,
    # with display latency unchanged. Nearly all of the gain is in the first
    # second. Past it, the trend is -0.19 point per second, not established
    # (p = 0.10), while the cost is certain: +0.8 s of buffer and +7 ms of
    # decode per second. 2 s is therefore not an optimum -- 1 to 6 s cannot be
    # told apart -- but a margin past the step that matters, at a cost that
    # stays small.
    #
    # An earlier sweep on 8 clips seemed to single out 2 s. It was read on a
    # pooled median, and on a version that committed a word twice in one replay
    # in four, which added 0 to 4 points of error with no trend: neither
    # artefact survives here.
    #
    # 0.0 is the published behaviour: commit and forget.
    KEEP = 2.0

    def __init__(self, transcriber, agreement: int = 2,
                 policy: str | None = None, margin: float | None = None,
                 drop_filler: bool = True, keep_s: float | None = None):
        self.tr = transcriber
        self.agreement = agreement
        self.policy = policy or self.POLICY
        self.margin = self.MARGIN if margin is None else margin
        self.keep_s = self.KEEP if keep_s is None else keep_s
        # On by default: showing Whisper's filler and swapping it a second
        # later is strictly worse than never showing it. The switch exists so
        # the bench can measure the two side by side in one process, which is
        # the only way to compare them under the same GPU clock.
        self.drop_filler = drop_filler
        self.state = StreamState()
        self._prev: list[Word] = []
        # Seconds of committed audio still sitting at the front of the buffer
        # because of `keep_s`. Words that end inside it are already on screen,
        # so a hypothesis hands them back and they are skipped below. That
        # skip is a shortcut, not the guarantee: see `_last`.
        self._held = 0.0
        # Seconds of audio already dropped from the front of the buffer, so
        # that a committed word can be stored in the audio's own time frame
        # rather than that of the buffer it happened to be decoded in.
        self._abs = 0.0
        # The last committed word, in absolute time. A word that repeats it on
        # audio that overlaps it has already been shown, and is refused.
        self._last: Word | None = None

    def reset(self) -> None:
        self.state = StreamState()
        self._prev = []
        self._held = 0.0
        self._abs = 0.0
        self._last = None

    def _decode(self, audio) -> list[Word]:
        words: list[Word] = []
        segments, info = self.tr.model.transcribe(
            audio,
            language=self.tr.locked,
            task="transcribe",
            beam_size=1,  # greedy: this runs many times per second
            temperature=0.0,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            condition_on_previous_text=False,
            word_timestamps=True,
            no_speech_threshold=0.6,
            # The glossary matters most here: these greedy fragments are where
            # a proper noun is mangled, long before the final decode sees the
            # whole sentence.
            hotwords=self.tr.context or None,
        )
        # Whisper's filler -- "like and subscribe", "thanks for watching" --
        # is already stripped from the final line by asr._strip_hallucination,
        # but the live path never called it, so the subtitle showed the spam
        # for a second and then silently swapped it for the real sentence. The
        # harness caught five such segments in a single ten-second replay of
        # Chinese audio. They arrive as whole segments, which is exactly the
        # shape the existing filter was written for.
        from asr import _strip_hallucination

        lang = self.tr.locked or ""
        for seg in segments:
            flat = seg.text.strip()
            if self.drop_filler and flat and not _strip_hallucination(flat, lang):
                continue
            for w in seg.words or []:
                if w.word.strip():
                    words.append(Word(w.word, w.start, w.end))
        if self.tr.locked is None:
            self.tr._vote(info.language, info.language_probability)
        return words

    def step(self, audio) -> float:
        """Decode the buffer, commit what has settled, and return how many
        seconds of audio the caller should now drop from the front.

        Each decode covers only the *uncommitted* audio. The longest common
        prefix with the previous hypothesis is what two independent decodes
        agree on, so it is committed and its audio is trimmed away — after
        which those words can never be re-decoded, and therefore never change.

        With `keep_s` the trim lags behind the commit: the words stay final on
        screen, but their audio stays in the buffer as context for the next
        decode. They come back in the next hypothesis, which is why two things
        happen here. The retained stretch is skipped, cheaply, by time; and
        then no word is committed that repeats the previous committed word on
        audio overlapping it. The second is the one that holds: the first is a
        threshold sitting on a word boundary, and Whisper moves those.
        """
        if len(audio) < 4000:  # under 0.25 s there is nothing to decode
            return 0.0
        hypothesis = self._decode(audio)
        if self._held > 0.0:
            # Drop what the retained stretch hands back. This is a shortcut,
            # and it cannot be more than that: the trim lands on a word
            # boundary by construction (`end - keep_s`), and Whisper moves its
            # boundaries by a few tens of ms between decodes, so a threshold
            # placed there is a coin flip -- measured at one duplicated word
            # per four replays. What a word says, not when it says it, is what
            # must not appear twice, and that is enforced at the commit.
            hypothesis = [w for w in hypothesis if w.end > self._held + 0.02]

        stable = 0
        if self.policy == "alignatt":
            # Commit every word that finished before the edge zone, and stop
            # at the first one that reaches into it: everything after that
            # word may still be revised when more audio arrives.
            edge = len(audio) / 16000.0 - self.margin
            for w in hypothesis:
                if w.end <= edge:
                    stable += 1
                else:
                    break
        else:
            for a, b in zip(self._prev, hypothesis):
                if _norm(a.text) and _norm(a.text) == _norm(b.text):
                    stable += 1
                else:
                    break

        trim = 0.0
        if stable:
            settled = hypothesis[:stable]
            # A committed word is final, so it is stored in the audio's own
            # time frame; the buffer's frame moves under it at every trim.
            fresh = []
            for w in settled:
                here = Word(w.text, w.start + self._abs, w.end + self._abs)
                if (self._last is not None
                        and _norm(here.text) == _norm(self._last.text)
                        and here.start < self._last.end - 1e-6):
                    # Same word, on audio that overlaps where it was already
                    # committed: it is on screen already. A genuine repetition
                    # -- "that that" -- does not overlap itself, so it passes.
                    continue
                fresh.append(here)
                self._last = here
            self.state.committed.extend(fresh)
            end = settled[-1].end
            # The commit itself is final either way. `keep_s` only decides how
            # much of its audio stays behind as context for the next decode.
            trim = max(0.0, end - self.keep_s)
            self._held = end - trim
            # The audio ahead of the trim is going away, so everything that
            # stays shifts back by that much.
            rest = hypothesis[stable:]
            self._prev = [Word(w.text, w.start - trim, w.end - trim) for w in rest]
            self.state.pending = self._prev
            self._abs += trim
        else:
            self._prev = hypothesis
            self.state.pending = hypothesis
        return trim

    def text_so_far(self) -> str:
        parts = [self.state.committed_text, self.state.pending_text]
        return " ".join(p for p in parts if p).strip()

    def finish(self, audio) -> str:
        """End of sentence: decode once with the accurate settings and keep that
        as the final text, so the line that stays on screen is the best one."""
        text, lang, _ = self.tr.transcribe(audio)
        self.reset()
        return text
