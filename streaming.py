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

    def __init__(self, transcriber, agreement: int = 2,
                 policy: str | None = None, margin: float | None = None,
                 drop_filler: bool = True):
        self.tr = transcriber
        self.agreement = agreement
        self.policy = policy or self.POLICY
        self.margin = self.MARGIN if margin is None else margin
        # On by default: showing Whisper's filler and swapping it a second
        # later is strictly worse than never showing it. The switch exists so
        # the bench can measure the two side by side in one process, which is
        # the only way to compare them under the same GPU clock.
        self.drop_filler = drop_filler
        self.state = StreamState()
        self._prev: list[Word] = []

    def reset(self) -> None:
        self.state = StreamState()
        self._prev = []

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
        """
        if len(audio) < 4000:  # under 0.25 s there is nothing to decode
            return 0.0
        hypothesis = self._decode(audio)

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
            self.state.committed.extend(settled)
            trim = settled[-1].end
            # The audio behind these words is going away, so the remaining
            # hypothesis shifts back by the same amount.
            rest = hypothesis[stable:]
            self._prev = [Word(w.text, w.start - trim, w.end - trim) for w in rest]
            self.state.pending = self._prev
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
