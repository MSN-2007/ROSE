"""
Text-to-Speech engines for MARK XL.

EdgeTTS     – free Microsoft TTS (internet required, no API key)
Kokoro      – ROSE's natural voice, on this computer (an extra part)
ElevenLabs  – cloud API (API key required, best quality)
XTTS v2     – offline, speaks in a cloned voice (optional install)
"""
from __future__ import annotations

import asyncio
import os
import queue as _queue
import re
import threading
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from core.hinglish import for_voice

HINDI_EDGE_VOICE = "hi-IN-SwaraNeural"


class _LazySoundDevice:
    """Loads sounddevice on first use, so ROSE still starts without PortAudio."""

    def __getattr__(self, name: str):
        import sounddevice
        return getattr(sounddevice, name)


sd = _LazySoundDevice()



# USE_TF=0 stops transformers from importing TensorFlow (saves 4-8 s startup).
# Do NOT set USE_TORCH or USE_JAX explicitly — forcing those values breaks
# transformers' lazy-loader on certain versions, causing AutoModel and other
# classes to vanish from the public namespace.  Auto-detection is reliable.
os.environ.setdefault("USE_TF",                 "0")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


# ---------------------------------------------------------------------------
# Audio playback helpers
# ---------------------------------------------------------------------------

def _play_np(samples, sample_rate: int) -> None:
    """Play float32 mono (or stereo) audio via sounddevice."""
    sd.play(np.asarray(samples, dtype=np.float32), sample_rate)
    sd.wait()


def _play_audio_bytes(audio_bytes: bytes) -> None:
    """Decode MP3/WAV/OGG bytes and play via sounddevice (uses miniaudio)."""
    import miniaudio
    decoded = miniaudio.decode(
        audio_bytes,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=1,
    )
    samples = np.array(decoded.samples, dtype=np.float32)
    sd.play(samples, decoded.sample_rate)
    sd.wait()


# ---------------------------------------------------------------------------
# Engines
# ---------------------------------------------------------------------------

class EdgeTTSEngine:
    """Microsoft EdgeTTS – free, requires internet."""

    def __init__(self, voice: str = "en-GB-SoniaNeural"):
        self.voice = voice

    def speak(self, text: str, hindi: bool = False) -> None:
        try:
            import edge_tts
            loop = asyncio.new_event_loop()
            try:
                audio_bytes = loop.run_until_complete(self._synth(for_voice(text), HINDI_EDGE_VOICE) if hindi else self._synth(text, self.voice))
            finally:
                loop.close()
            if audio_bytes:
                _play_audio_bytes(audio_bytes)
                return
        except Exception:
            pass

        # Native Windows SAPI voice fallback (zero dependencies, works on any Windows PC)
        try:
            import win32com.client
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            speaker.Speak(text)
        except Exception:
            pass

    async def _synth(self, text: str, voice: str) -> bytes:
        import edge_tts
        comm = edge_tts.Communicate(text, voice)
        buf  = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)


class KokoroTTSEngine:
    """ROSE's natural voice, on this computer: English, Hindi and Hinglish.

    Kokoro 82M through ONNX, without PyTorch. It is the "speech" part in core/extras.py. On a plain
    processor it speaks about four times faster than it is heard.
    """

    REPO, REVISION = "onnx-community/Kokoro-82M-v1.0-ONNX", "1939ad2a8e416c0acfeecc08a694d14ef25f2231"   # Apache-2.0
    MODEL = "onnx/model_quantized.onnx"
    VOICES = {"af_heart": "hf_alpha", "bf_emma": "hf_alpha", "am_michael": "hm_omega", "bm_george": "hm_omega"}   # each with its Hindi partner

    def __init__(self, voice: str = "af_heart", speed: float = 1.0) -> None:
        self.voice = voice if voice in self.VOICES else "af_heart"
        self.speed = min(2.0, max(0.5, speed))
        self._stop = threading.Event()
        names = (self.voice, self.VOICES[self.voice])
        from kokoro_onnx import Kokoro
        model = self._file(self.MODEL)
        voices = Path(model).with_name(f"rose-{'-'.join(names)}.npz")
        if not voices.exists():
            np.savez(voices, **{n: np.fromfile(self._file(f"voices/{n}.bin"), np.float32).reshape(-1, 1, 256) for n in names})
        self._kokoro = Kokoro(model, str(voices))

    @classmethod
    def _file(cls, name: str) -> str:
        from huggingface_hub import hf_hub_download
        try:
            return hf_hub_download(cls.REPO, name, revision=cls.REVISION, local_files_only=True)
        except OSError:   # not here yet
            return hf_hub_download(cls.REPO, name, revision=cls.REVISION)

    @classmethod
    def download(cls) -> None:
        for name in (cls.MODEL, *(f"voices/{n}.bin" for n in {*cls.VOICES, *cls.VOICES.values()})):
            cls._file(name)

    def synthesise(self, text: str, hindi: bool = False) -> np.ndarray:
        """One sentence as 24 kHz sound."""
        lang = "hi" if hindi else "en-gb" if self.voice.startswith("b") else "en-us"
        sounds = self._kokoro.tokenizer.phonemize(for_voice(text) if hindi else text, lang)
        sounds = re.sub(r"\([a-z-]+\)", "", sounds).strip()   # "(en)" marks a change of language, and would be read out
        if not sounds:
            return np.zeros(0, np.float32)
        return self._kokoro.create(sounds, voice=self.VOICES[self.voice] if hindi else self.voice, speed=self.speed, is_phonemes=True)[0]

    def speak(self, text: str, hindi: bool = False) -> None:
        self._stop.clear()
        sentences = [s for s in re.split(r"(?<=[.!?\u0964])\s+", text) if re.search(r"\w", s)]
        ready: _queue.Queue[np.ndarray | Exception | None] = _queue.Queue()

        def prepare() -> None:   # the next sentence is made while this one is heard
            try:
                for sentence in sentences:
                    if self._stop.is_set():
                        break
                    ready.put(self.synthesise(sentence, hindi))
            except Exception as e:
                ready.put(e)
            finally:
                ready.put(None)

        threading.Thread(target=prepare, daemon=True).start()
        while (sound := ready.get()) is not None and not self._stop.is_set():
            if isinstance(sound, Exception):
                raise sound
            if sound.size:
                _play_np(sound, 24_000)

    def stop(self) -> None:
        self._stop.set()


class ElevenLabsTTSEngine:
    """ElevenLabs cloud TTS – API key required."""

    def __init__(self, api_key: str, voice_id: str = "pNInz6obpgDQGcFmaJgB"):
        self.api_key  = api_key
        self.voice_id = voice_id

    def speak(self, text: str, hindi: bool = False) -> None:   # the model finds the language itself
        import requests
        headers = {
            "xi-api-key":   self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text":     text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        resp = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}",
            json=payload, headers=headers, timeout=30,
        )
        resp.raise_for_status()
        _play_audio_bytes(resp.content)


VOICE_SAMPLE = Path(__file__).resolve().parent.parent / "memory" / "voice" / "sample.wav"


def save_voice_sample(audio: np.ndarray, rate: int = 16_000) -> float:
    """Keep the recording a cloned voice is made from. Returns its length in seconds."""
    import wave
    seconds = len(audio) / rate
    if not 6 <= seconds <= 60:
        raise ValueError("Record between 6 and 60 seconds of clear speech.")
    if float(np.sqrt(np.mean(audio ** 2))) < 0.005:
        raise ValueError("The recording is too quiet. Move closer to the microphone and try again.")
    VOICE_SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    partial = VOICE_SAMPLE.with_suffix(".part")
    with wave.open(str(partial), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(audio / max(float(np.abs(audio).max()), 1e-6) * 0.9, -1, 1) * 32767).astype("<i2").tobytes())
    os.chmod(partial, 0o600)
    os.replace(partial, VOICE_SAMPLE)
    return seconds


class XTTSEngine:
    """A cloned voice with XTTS v2, on this computer. The model is about 2 GB and downloads once."""

    MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"

    def __init__(self, language: str = "en") -> None:
        if not VOICE_SAMPLE.exists():
            raise RuntimeError("Record a voice first, in Settings.")
        try:
            import torch
            from TTS.api import TTS
        except ImportError as e:
            raise RuntimeError("Voice cloning isn't installed. Run: python setup.py --voice-cloning") from e
        # The model asks for this in a terminal prompt. It was already accepted in Settings, or this isn't reached.
        os.environ["COQUI_TOS_AGREED"] = "1"
        self._language = language
        self._tts = TTS(self.MODEL).to("cuda" if torch.cuda.is_available() else "cpu")

    def speak(self, text: str, hindi: bool = False) -> None:
        samples = self._tts.tts(text=for_voice(text) if hindi else text, speaker_wav=str(VOICE_SAMPLE),
                                language="hi" if hindi else self._language)
        _play_np(np.asarray(samples, dtype=np.float32), 24_000)


# ---------------------------------------------------------------------------
# Thread-safe player wrapper
# ---------------------------------------------------------------------------

class TTSPlayer:
    """
    Wraps any *Engine. Exposes a blocking speak() method
    meant to be called from a dedicated background thread.
    """

    def __init__(self, engine):
        self._engine  = engine
        self._playing = False
        self._lock    = threading.Lock()

    def speak(
        self,
        text:     str,
        on_start: Optional[Callable] = None,
        on_done:  Optional[Callable] = None,
        hindi:    bool = False,
    ) -> None:
        """Synthesise and play text. BLOCKING – call from a dedicated thread."""
        try:
            with self._lock:
                self._playing = True
            if on_start:
                on_start()
            self._engine.speak(text, hindi=hindi)
        except Exception as e:
            print(f"[TTS] Error: {e}")
        finally:
            with self._lock:
                self._playing = False
            if on_done:
                on_done()

    def stop(self) -> None:
        if hasattr(self._engine, "stop"):
            self._engine.stop()   # no further sentences
        sd.stop()
        with self._lock:
            self._playing = False


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_tts_player(config: dict) -> TTSPlayer:
    engine_name = config.get("tts_engine", "edgetts").lower()
    if engine_name == "kokoro":
        voice  = config.get("kokoro_voice", "af_heart")
        speed  = float(config.get("tts_speed", 1.0))
        engine = KokoroTTSEngine(voice=voice, speed=speed)
    elif engine_name == "elevenlabs":
        api_key  = config.get("elevenlabs_api_key", "")
        voice_id = config.get("tts_voice", "pNInz6obpgDQGcFmaJgB")
        engine   = ElevenLabsTTSEngine(api_key=api_key, voice_id=voice_id)
    elif engine_name == "xtts":
        if not config.get("xtts_licence_accepted"):
            raise RuntimeError("Accept the voice model's licence in Settings first.")
        engine = XTTSEngine(language=str(config.get("tts_language") or "en"))
    else:   # edgetts (default)
        voice  = config.get("tts_voice", "en-GB-SoniaNeural")
        engine = EdgeTTSEngine(voice=voice)
    return TTSPlayer(engine)
