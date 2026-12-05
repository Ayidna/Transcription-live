"""Speech recognition with faster-whisper (CTranslate2, CUDA)."""
from __future__ import annotations

import cuda_fix

cuda_fix.enable()

import numpy as np  # noqa: E402

SUPPORTED = {"zh": "Chinois", "en": "Anglais", "ja": "Japonais", "fr": "Français"}

# Approximate download size of each CTranslate2 model, in GB.
MODEL_SIZES = {
    "small": 0.5,
    "medium": 1.5,
    "large-v3": 3.1,
    "large-v3-turbo": 1.6,
    "distil-large-v3": 1.5,
}


def _repo(model_size: str) -> str:
    """Ask faster-whisper which HF repo backs a model name.

    The mapping is not guessable: large-v3-turbo lives under mobiuslabsgmbh,
    not Systran, so reconstructing the name by hand checks the wrong folder.
    """
    from faster_whisper.utils import _MODELS

    return _MODELS.get(model_size, f"Systran/faster-whisper-{model_size}")


def is_cached(model_size: str) -> bool:
    """True when the model is fully downloaded, so loading it won't block."""
    import glob
    import os

    from huggingface_hub.constants import HF_HUB_CACHE

    folder = os.path.join(HF_HUB_CACHE, "models--" + _repo(model_size).replace("/", "--"))
    if not os.path.isdir(folder):
        return False
    # A leftover *.incomplete blob from an interrupted run says nothing about
    # model.bin, which the hub only materializes once fully downloaded.
    for path in glob.glob(os.path.join(folder, "snapshots", "*", "model.bin")):
        try:
            if os.path.getsize(path) > 100_000_000:
                return True
        except OSError:
            continue
    return False


class Transcriber:
    """Wraps a Whisper model with language locking and a rolling text prompt.

    Whisper re-detects the language on every chunk, which is unstable on short
    utterances. In "auto" mode we vote over the first few segments and then lock
    the language for the rest of the session.
    """

    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str = "auto",
    ):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.requested = language
        self.locked: str | None = None if language == "auto" else language
        self._votes: dict[str, int] = {}
        # Terms the user expects to hear: proper nouns of an anime, the jargon
        # of a lecture. Passed to Whisper as `hotwords`, which biases decoding
        # toward them. Empty means the model is left exactly as it was.
        #
        # Measured on a calculus sentence: on the live greedy fragments,
        # "chain rule" came out right in 5 decodes out of 13 without a
        # glossary and 11 out of 13 with one, and it was right from 2,5 s of
        # audio instead of 4,6 s, which is the latency that matters while
        # reading. The cost is +14 ms a draft for five terms, +23 ms for
        # sixty -- against ~450 ms for the draft itself.
        #
        # Note for later: faster-whisper drops `hotwords` when `prefix` is
        # also given (see WhisperModel.get_prompt). We never pass `prefix`.
        self.context = ""

    @property
    def language(self) -> str | None:
        return self.locked

    def _vote(self, lang: str, prob: float) -> None:
        if self.locked or prob < 0.55 or lang not in SUPPORTED:
            return
        self._votes[lang] = self._votes.get(lang, 0) + 1
        if self._votes[lang] >= 3:
            self.locked = lang

    def transcribe(self, audio: np.ndarray) -> tuple[str, str, float]:
        """Return (text, language, avg_logprob). Empty text means "discard"."""
        segments, info = self.model.transcribe(
            audio,
            language=self.locked,
            task="transcribe",
            beam_size=5,
            temperature=[0.0, 0.2, 0.4],
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            condition_on_previous_text=False,
            no_speech_threshold=0.55,
            log_prob_threshold=-1.1,
            hotwords=self.context or None,
        )
        parts, logprobs = [], []
        for seg in segments:
            txt = seg.text.strip()
            if not txt:
                continue
            parts.append(txt)
            logprobs.append(seg.avg_logprob)
        lang = self.locked or info.language
        if not self.locked:
            self._vote(info.language, info.language_probability)
        text = " ".join(parts).strip()
        text = _strip_hallucination(text, lang)
        score = float(np.mean(logprobs)) if logprobs else -9.0
        return text, lang, score


# Whisper's classic filler outputs on silence or music.
_JUNK = {
    "谢谢大家",
    "谢谢观看",
    "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目",
    "字幕由amara.org社区提供",
    "字幕志愿者 李宗盛",
    # Japanese: Whisper falls back to the closing words of YouTube videos.
    "ご視聴ありがとうございました",
    "ご視聴ありがとうございました。",
    "ご視聴ありがとうございます",
    "ご視聴ありがとうございます。",
    "ありがとうございました",
    "ありがとうございました。",
    "チャンネル登録をお願いします",
    "チャンネル登録をお願いします。",
    "次の動画でお会いしましょう。",
    "thank you.",
    "thanks for watching!",
    "thank you for watching.",
    "you",
    "bye.",
    ".",
    "。",
}


def _strip_hallucination(text: str, lang: str) -> str:
    flat = text.strip()
    if not flat:
        return ""
    if flat.lower() in _JUNK or flat in _JUNK:
        return ""
    # A single token repeated many times is never real speech.
    words = flat.split()
    if len(words) >= 6 and len(set(words)) <= 2:
        return ""
    if lang in ("zh", "ja") and len(flat) >= 8 and len(set(flat)) <= 2:
        return ""
    return flat
