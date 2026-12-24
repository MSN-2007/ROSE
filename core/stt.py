"""
Speech-to-Text engines for MARK XL.

Whisper  – offline transcription via faster-whisper (VAD-buffered)
Vosk     – offline streaming transcription (lighter)
"""
import json
import threading
from typing import Any

import numpy as np

MIXED = "en+hi"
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
                raise RuntimeError(f"Speech recognition isn't ready ({engine.error}). Run: python setup.py")
            _shared = (wanted, engine)
        return _shared[1].transcribe(audio)


class WhisperSTT:
    """Offline transcription using faster-whisper with graceful fallback."""

    def __init__(self, model_name: str = "base", language: str | None = None):
        self._model = None
        self.error = ""
        self._mixed = language == MIXED     # English, Hindi or both in one sentence
        self._language = None if (not language or language.strip().lower() == "auto") else language.strip().lower()
        try:
            import os
            from faster_whisper import WhisperModel
            print(f"[STT] Loading Whisper '{model_name}'…")
            try:
                import torch
                device  = "cuda" if torch.cuda.is_available() else "cpu"
                compute = "float16" if device == "cuda" else "int8"
            except Exception:
                device, compute = "cpu", "int8"

            self._model = WhisperModel(model_name, device=device, compute_type=compute)
            print(f"[STT] Whisper '{model_name}' ready ({device})")
        except Exception as e:
            self.error = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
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


class VoskSTT:
    """Streaming transcription using Vosk."""

    def __init__(self, model_path: str | None = None, language: str = "en-us"):
        from vosk import Model, KaldiRecognizer
        print("[STT] Loading Vosk model…")
        if model_path:
            model = Model(model_path)
        else:
            lang  = language.strip().lower() if language and language.strip().lower() != "auto" else "en-us"
            model = Model(lang=lang)
        self._rec = KaldiRecognizer(model, 16000)
        print("[STT] Vosk ready.")

    def process_chunk(self, audio_bytes: bytes) -> tuple[str, bool]:
        """Feed raw int16 LE PCM bytes. Returns (text, is_final)."""
        if self._rec.AcceptWaveform(audio_bytes):
            result = json.loads(self._rec.Result())
            return result.get("text", ""), True
        partial = json.loads(self._rec.PartialResult())
        return partial.get("partial", ""), False
