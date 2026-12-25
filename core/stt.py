"""
Speech-to-Text engines for MARK XL.

Whisper  – offline transcription via faster-whisper (VAD-buffered)
Vosk     – offline streaming transcription (lighter)
"""
import threading
from typing import Any

import numpy as np

from core.extras import explain, have, missing

MIXED = "en+hi"
# A Whisper base trained on Hinglish, 78 MB, Apache-2.0. It writes Hindi in Latin letters when asked for English.
HINGLISH_MODEL, HINGLISH_REVISION = "MSpider3/whisper-hindi2hinglish-swift-ct2", "484362f23d657c07c2762ce1c52d7b4a7ab49d25"
_shared: tuple[tuple[str, str], Any] | None = None
_lock = threading.Lock()


def transcribe(audio: np.ndarray, config: dict[str, Any]) -> str:
    """Transcribe with one Whisper model shared by the microphone, the dashboard and phones."""
    global _shared
    wanted = (str(config.get("stt_model") or "base"), str(config.get("stt_language") or ""))
    with _lock:
        if _shared is None or _shared[0] != wanted:
            engine = WhisperSTT(*wanted)
            if engine._model is None:
                if not have("voice"):
                    raise RuntimeError(missing("voice"))
                raise RuntimeError(f"Speech recognition isn't ready ({engine.error}). Run: python setup.py")
            _shared = (wanted, engine)
        return _shared[1].transcribe(audio)


def read_audio(path: Any) -> np.ndarray:
    """Any audio file as float32 mono 16 kHz. faster-whisper's own reader breaks on newer versions of `av`."""
    try:
        import av
    except ImportError as e:
        raise RuntimeError(explain(e)) from e
    parts: list[np.ndarray] = []
    with av.open(str(path)) as recording:
        if not recording.streams.audio:
            raise ValueError("there is no sound in this file")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in recording.decode(audio=0):
            parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
        parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]   # what the resampler still holds
    return np.concatenate(parts).astype(np.float32) / 32768.0 if parts else np.zeros(0, np.float32)


def transcribe_file(path: Any) -> str:
    """Text of a recording, heard on this computer. '' when nobody speaks in it."""
    from memory.config_manager import load_api_keys
    audio = read_audio(path)
    return transcribe(audio, load_api_keys()) if audio.size else ""


class WhisperSTT:
    """Offline transcription using faster-whisper with graceful fallback."""

    def __init__(self, model_name: str = "base", language: str | None = None):
        self._model = None
        self.error = ""
        self._mixed = language == MIXED     # English, Hindi or both in one sentence
        revision = None
        if self._mixed and model_name in ("tiny", "base"):   # the larger general models are the user's own choice
            model_name, revision, self._mixed, language = HINGLISH_MODEL, HINGLISH_REVISION, False, "en"
        self._language = None if (not language or language.strip().lower() == "auto") else language.strip().lower()
        try:
            from faster_whisper import WhisperModel
            print(f"[STT] Loading Whisper '{model_name}'…")
            try:
                import torch
                device  = "cuda" if torch.cuda.is_available() else "cpu"
                compute = "float16" if device == "cuda" else "int8"
            except Exception:
                device, compute = "cpu", "int8"

            self._model = WhisperModel(model_name, device=device, compute_type=compute, revision=revision)
            print(f"[STT] Whisper '{model_name}' ready ({device})")
        except Exception as e:
            self.error = explain(e).splitlines()[0][:200] if str(e) else type(e).__name__
            print(f"[STT] Whisper STT unavailable ({e}) — running in text/dashboard mode.")

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe a float32 mono 16 kHz numpy array. Returns transcript string."""
        if self._model is None:
            return ""
        try:
            segments, info = self._run(audio, None if self._mixed else self._language)
            if self._mixed and info.language not in ("en", "hi"):
                # Hinglish is often taken for Urdu, which would come out in Arabic letters, or for a language nobody spoke.
                odds = dict(info.all_language_probs or [])
                hindi = sum(odds.get(x, 0.0) for x in ("hi", "ur", "pa", "mr", "ne", "sa"))
                segments, _ = self._run(audio, "hi" if hindi >= odds.get("en", 0.0) else "en")
            return " ".join(s.text for s in segments).strip()
        except Exception as e:
            print(f"[STT] Transcription error: {e}")
            raise

    def _run(self, audio: np.ndarray, language: str | None) -> tuple[Any, Any]:
        return self._model.transcribe(
            audio,
            language=language,
            beam_size=1,                       # greedy — 2-3x faster
            best_of=1,
            condition_on_previous_text=False,  # no hallucinations, faster
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
        )
