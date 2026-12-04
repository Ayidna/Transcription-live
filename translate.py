"""Local machine translation with NLLB-200 (distilled 600M).

The target language is chosen in the app (French, English or Chinese) and can
be switched at any time: NLLB is one multilingual model, so a change of target
costs nothing but a different forced first token.

Two backends, same model. **CTranslate2** is used when `models/nllb-ct2`
exists — the same engine faster-whisper runs on, three to four times quicker
than transformers here, which is what makes a translation in progress possible
at all. Otherwise it falls back to transformers. Build the fast one once with:

    ct2-transformers-converter --model facebook/nllb-200-distilled-600M \\
        --output_dir models/nllb-ct2 --quantization int8_float16

This module also carries the two things that go with Chinese on screen: pinyin,
and the background thread that translates a sentence while it is still being
spoken.
"""
from __future__ import annotations

import os
import re
import threading
from collections import deque
from functools import lru_cache

MODEL_ID = "facebook/nllb-200-distilled-600M"
CT2_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "nllb-ct2")

FLORES = {
    "zh": "zho_Hans",
    "zh-tw": "zho_Hant",
    "yue": "yue_Hant",
    "en": "eng_Latn",
    "fr": "fra_Latn",
    "de": "deu_Latn",
    "es": "spa_Latn",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
}
# Offered as translation targets in the app, in this order.
TARGETS = [("Français", "fr"), ("Anglais", "en"), ("Chinois", "zh")]
TARGET_NAMES = {"fr": "français", "en": "anglais", "zh": "chinois"}
DEFAULT_TARGET = "fr"

MAX_OUT = 320
# Trailing punctuation on the translation of an unfinished sentence: the model
# closes a sentence it has not heard the end of.
SPECULATION = re.compile(r"[\s\.\!\?,;:…。！？，；：、]+$")


class Translator:
    """One loaded NLLB, on whichever backend is available."""

    def __init__(
        self,
        device: str = "cuda",
        model_id: str = MODEL_ID,
        target: str = DEFAULT_TARGET,
        backend: str = "auto",
    ):
        from transformers import AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        self.ct2 = None
        self.model = None
        if backend in ("auto", "ct2") and os.path.isdir(CT2_DIR):
            self._open_ct2(device)
        if self.ct2 is None:
            self._open_torch(device, model_id)
        self.target = ""
        self._flores = ""
        self._bos = 0
        self.set_target(target)

    # -- backends

    def _open_ct2(self, device: str) -> None:
        # CTranslate2 wants cublas64_12.dll / cudnn64_9.dll on the DLL search
        # path; they ship inside the pip wheels, where Windows will not look.
        import cuda_fix

        cuda_fix.enable()
        import ctranslate2

        has_cuda = ctranslate2.get_cuda_device_count() > 0
        self.device = device if (device == "cuda" and has_cuda) else "cpu"
        self.backend = "ctranslate2"
        self.ct2 = ctranslate2.Translator(
            CT2_DIR,
            device=self.device,
            # Measured on this RTX 3070 Ti Laptop: int8_float16 is 2.7x
            # SLOWER than float16 here -- 452 ms against 167 ms for one
            # draft -- because dequantising costs more than the narrower
            # math saves on Ampere. The weights inside model.bin stay
            # int8-quantised either way, so this buys speed and changes
            # nothing in the output.
            compute_type="float16" if self.device == "cuda" else "int8",
        )

    def _open_torch(self, device: str, model_id: str) -> None:
        import torch
        from transformers import AutoModelForSeq2SeqLM

        self.torch = torch
        self.device = device if torch.cuda.is_available() else "cpu"
        self.backend = "transformers"
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForSeq2SeqLM.from_pretrained(model_id, dtype=dtype)
        self.model.to(self.device)
        self.model.eval()

    # -- target language

    def _lang_token_id(self, flores_code: str) -> int:
        tok = self.tokenizer
        tid = tok.convert_tokens_to_ids(flores_code)
        unk = getattr(tok, "unk_token_id", None)
        if tid is None or tid == unk:
            # Older transformers releases exposed the mapping directly.
            mapping = getattr(tok, "lang_code_to_id", None)
            if mapping and flores_code in mapping:
                return mapping[flores_code]
            raise RuntimeError(f"Code de langue NLLB introuvable : {flores_code}")
        return tid

    def set_target(self, target: str) -> None:
        """Pick the output language, by its short code (fr / en / zh)."""
        flores = FLORES.get(target)
        if flores is None:
            raise ValueError(f"Langue cible inconnue : {target}")
        self.target, self._flores = target, flores
        self._bos = self._lang_token_id(flores)

    # -- translating

    def translate(
        self, text: str, src_lang: str, beams: int = 4, prefix: str = "", leash: int = 0
    ) -> str:
        """`beams=1` is the greedy, fast path; the final pass uses beam search.

        `prefix` is a translation the answer must *begin* with. It is how a
        sentence in progress is translated: the decoder is handed the French
        already on screen and only writes the continuation, so it can neither
        contradict what has been read nor spend time re-deciding it. `leash`
        caps how many new tokens it may add on top of that prefix.
        """
        text = text.strip()
        if not text:
            return ""
        src = FLORES.get(src_lang)
        if src is None or src == self._flores:
            # Nothing to do, and an empty answer keeps the app from showing the
            # same sentence twice side by side.
            return ""
        self.tokenizer.src_lang = src
        if self.ct2 is not None:
            return self._translate_ct2(text, beams, prefix, leash)
        return self._translate_torch(text, beams)

    def _translate_ct2(
        self, text: str, beams: int, prefix: str = "", leash: int = 0
    ) -> str:
        tok = self.tokenizer
        source = tok.convert_ids_to_tokens(tok.encode(text, truncation=True, max_length=384))
        forced = [self._flores]
        if prefix:
            forced += tok.convert_ids_to_tokens(
                tok.encode(prefix, add_special_tokens=False)
            )
        room = len(forced) + leash if leash else MAX_OUT
        result = self.ct2.translate_batch(
            [source],
            target_prefix=[forced],
            beam_size=max(1, int(beams)),
            max_decoding_length=min(MAX_OUT, room),
            no_repeat_ngram_size=4,
        )
        # The forced language token leads the hypothesis; it is not text. And
        # a greedy decode of half a sentence does emit <unk> and </s>, which
        # without skip_special_tokens are printed literally into the subtitle.
        hypothesis = result[0].hypotheses[0][1:]
        ids = tok.convert_tokens_to_ids(hypothesis)
        return tok.decode(ids, skip_special_tokens=True).strip()

    def _translate_torch(self, text: str, beams: int) -> str:
        tok = self.tokenizer
        batch = tok(text, return_tensors="pt", truncation=True, max_length=384)
        batch = {k: v.to(self.device) for k, v in batch.items()}
        with self.torch.inference_mode():
            out = self.model.generate(
                **batch,
                forced_bos_token_id=self._bos,
                max_new_tokens=MAX_OUT,
                num_beams=max(1, int(beams)),
                no_repeat_ngram_size=4,
                length_penalty=1.0,
            )
        return tok.batch_decode(out, skip_special_tokens=True)[0].strip()


# ------------------------------------------------------------------ pinyin

HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
KANA = re.compile(r"[぀-ゟ゠-ヿｦ-ﾟ]")
_PINYIN = None


def is_chinese(text: str) -> bool:
    """Han characters and no kana.

    Japanese writes with Han characters too, so the kana are what tells the two
    apart when there is no language code at hand.
    """
    return bool(HAN.search(text)) and not KANA.search(text)


@lru_cache(maxsize=512)
def pinyin(text: str) -> str:
    """Toned pinyin for a Chinese sentence; "" if there is nothing to romanise.

    Cached, because the sentence in progress is re-rendered on every animation
    frame and its prefix does not change between two of them.
    """
    global _PINYIN
    if _PINYIN is None:
        try:
            from pypinyin import Style, lazy_pinyin

            _PINYIN = lambda s: lazy_pinyin(s, style=Style.TONE)  # noqa: E731
        except ImportError:
            _PINYIN = False  # python -m pip install pypinyin
    if not _PINYIN or not is_chinese(text):
        return ""
    out = ""
    for token in _PINYIN(text):
        token = token.strip()
        if not token:
            continue
        # Punctuation sticks to the syllable before it; syllables are spaced.
        if out and (token[0].isalnum() or HAN.search(token)):
            out += " "
        out += token
    return out.strip()


# ------------------------------------------------------- live translation


class LiveTranslator(threading.Thread):
    """Translates a sentence while it is still being spoken.

    NLLB cannot translate incrementally: every call re-decodes the whole
    output, which takes about 150 ms for a clause and up to 600 ms for a full
    sentence on CTranslate2 here (three to four times that on transformers).
    So it can neither run on the transcription's 650 ms cycle, nor on the ASR
    thread, where it would hold up the next decode.

    This thread therefore keeps a single *draft* slot that always holds the
    newest text and silently drops whatever it was handed in the meantime —
    the right thing to do, since an older draft of the same sentence is worth
    nothing. Finished sentences go through a queue instead: none of them may
    be lost, and they are translated with beam search, which is the version
    that ends up in the `.md`.

    A subtitle is unreadable not because it arrives late but because it
    changes after you have read it. So the French already on screen is handed
    back to the decoder as a **forced target prefix**: it writes the
    continuation and nothing else. Contradicting what has been read stops
    being something to detect and filter — it becomes impossible, and no draft
    has to be held back waiting for confirmation.

    It is also most of the latency gone. Re-translating the whole sentence
    took up to 1101 ms; continuing it decodes 3 to 15 tokens, 465 ms in the
    worst case measured. Characters taken back from one frame to the next, on
    five sentences: 1880 when the raw draft was shown, 112 when drafts were
    filtered by three-way agreement, **0** now.

    Two guards keep the forced prefix honest, both measured: the shown text may
    not run ahead of what has actually been said — without that, the decoder
    is forced to keep words it invented and rambles ("la fonction extérieure à
    la fonction extérieur") — and it gets two beams rather than one, which
    costs 84 ms and buys noticeably better French, affordable only because so
    few tokens are decoded.
    """

    # New tokens a draft may add on top of what is already shown.
    LEASH = 12
    # Beams for a draft. Cheap here, and clearly better French.
    DRAFT_BEAMS = 2
    # French words one unit of source is worth, used to stop the translation
    # running ahead of the speaker.
    PACE = {"zh": 0.55, "zh-tw": 0.55, "yue": 0.55, "ja": 0.55, "ko": 0.55}
    WORD_PACE = 1.15
    # Below this, a fragment carries too little to translate: NLLB answers a
    # whole invented sentence. 今天我们 ("today we") came back as "Aujourd'hui,
    # nous sommes à la hauteur."
    MIN_WORDS = 3
    MIN_CJK = 6

    def __init__(self, translator, on_draft, on_final, on_error=None) -> None:
        super().__init__(daemon=True)
        self.tr = translator
        self.on_draft = on_draft
        self.on_final = on_final
        self.on_error = on_error
        self._cv = threading.Condition()
        self._draft: tuple[str, str] | None = None
        self._finals: deque = deque()
        self._stop = False
        self._asked = ""
        self._shown = ""
        # Which sentence the thread is working on. A draft handed over before a
        # sentence ended can only finish afterwards, and it used to overwrite
        # the published text — so the next sentence was forced to continue the
        # previous one's translation, and the second subtitle opened with the
        # first one's words. A draft now carries the number of the sentence it
        # belongs to and is dropped if that sentence is over.
        self._epoch = 0

    # -- feeding, from the ASR thread

    def draft(self, text: str, src: str) -> None:
        """Ask for a provisional translation of the sentence so far."""
        text = text.strip()
        if not text or text == self._asked:
            return
        if src in ("zh", "zh-tw", "yue", "ja", "ko"):
            if len(text) < self.MIN_CJK:
                return
        elif len(text.split()) < self.MIN_WORDS:
            return
        self._asked = text
        with self._cv:
            self._draft = (text, src, self._epoch)
            self._cv.notify()

    def final(self, seq: int, text: str, src: str) -> None:
        """Ask for the definitive translation of a finished sentence."""
        with self._cv:
            self._finals.append((seq, text.strip(), src))
            self._cv.notify()

    def reset(self) -> None:
        """New sentence: forget the draft and what was published of the last."""
        self._asked = ""
        self._shown = ""
        with self._cv:
            self._epoch += 1
            self._draft = None

    def stop(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify()

    # -- the thread

    def run(self) -> None:
        while True:
            with self._cv:
                while not self._stop and not self._finals and self._draft is None:
                    self._cv.wait()
                if self._stop:
                    return
                if self._finals:
                    kind, job = "final", self._finals.popleft()
                else:
                    kind, job = "draft", self._draft
                    self._draft = None
            if kind == "final":
                seq, text, src = job
                self._shown = ""
                with self._cv:
                    self._epoch += 1
                try:
                    out = self.tr.translate(text, src, beams=4)
                except Exception as exc:
                    self._failed(exc)
                    out = ""
                # Answered even when it failed: the caller is holding the
                # sentence open until it hears back, and would hold it for ever.
                self.on_final(seq, out)
            else:
                text, src, epoch = job
                try:
                    whole = self.tr.translate(
                        text, src, beams=self.DRAFT_BEAMS,
                        prefix=self._shown, leash=self.LEASH,
                    )
                    if epoch != self._epoch:
                        continue  # its sentence ended while it was being made
                    self.on_draft(*self._advance(whole, text, src))
                except Exception as exc:  # a dead thread would freeze the subtitles
                    self._failed(exc)

    def _failed(self, exc: Exception) -> None:
        if self.on_error is not None:
            self.on_error(str(exc))

    def _room(self, source: str, src: str) -> int:
        """How many French words what has been said so far is worth.

        The decoder is forced to keep every word already shown, so a word shown
        too early is a word it can never take back. Capping the shown text to
        the length the source warrants is what keeps it from being forced to
        defend its own guesses.
        """
        pace = self.PACE.get(src)
        size = len(source) * pace if pace else len(source.split()) * self.WORD_PACE
        return max(0, int(size))

    def _advance(self, whole: str, source: str, src: str) -> tuple[str, str]:
        """Split a continued draft into (what was already shown, what is new).

        The last word is dropped: with the sentence unfinished it is the
        model's guess at what comes next, and the only word here that could
        still turn out wrong.
        """
        words = SPECULATION.sub("", whole).split()
        keep = max(0, len(words) - 1) if len(words) > 2 else len(words)
        keep = min(keep, self._room(source, src))
        before = self._shown
        now = " ".join(words[:keep])
        # The prefix was forced, so `now` starts with `before` — unless the
        # cap just pulled it shorter, or the tokeniser spaced something
        # differently. Splitting on the common prefix covers both.
        k = 0
        while k < min(len(before), len(now)) and before[k] == now[k]:
            k += 1
        if len(now) < len(before):
            now = before  # never un-show a word
            k = len(before)
        self._shown = now
        return now[:k], now[k:].lstrip()
