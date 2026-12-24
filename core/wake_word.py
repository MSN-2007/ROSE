"""
core/wake_word.py — optional wake phrase.

WakeListener hears the phrase itself: each 80 ms of microphone sound goes through
two small speech models and a classifier, so speech without the phrase is never
transcribed. "Hey ROSE" is built in, and any other phrase can be taught from a few
recordings. WakeGate reads the transcript instead. It covers phones, and computers
where the listener isn't set up. Nothing is stored or sent for ignored speech.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

import numpy as np

FOLLOW_UP_SEC = 20.0
RATE = 16_000
STEP = 1_280            # 80 ms, the pace of the embedding model
WINDOW = 16             # embeddings the classifier sees: about 2 seconds of sound
MIN_SAMPLES, MAX_SAMPLES = 3, 10

WAKE_DIR = Path(__file__).resolve().parent.parent / "memory" / "wake"
BUILT_IN = Path(__file__).resolve().parent / "wake_models" / "hey_rose.npz"
BACKGROUND = BUILT_IN.with_name("background.npz")   # ordinary speech to learn against
_RELEASE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
_MODELS = {
    "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
}


class WakeGate:
    def __init__(self, config: dict[str, Any]) -> None:
        self.enabled = bool(config.get("wake_word_enabled", False))
        name = str(config.get("assistant_name") or "ROSE").lower()
        phrases = config.get("wake_phrases") or [f"hey {name}", f"ok {name}", name]
        self._phrases = [str(p).lower().strip() for p in phrases if str(p).strip()] or [name]
        # Whisper may write a made-up phrase in any way, so one the user taught is not compared with the transcript.
        self._taught = bool(config.get("wake_phrases"))
        alternatives = "|".join(re.escape(p) for p in sorted(self._phrases, key=len, reverse=True))
        self._pattern = re.compile(rf"^\W*(?:{alternatives})\b[\s,.!?:]*", re.I)
        self._open_until = 0.0

    @property
    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def keep_open(self) -> None:
        """Accept follow-ups without the phrase for a short while."""
        self._open_until = time.monotonic() + FOLLOW_UP_SEC

    def filter(self, transcript: str, heard: bool = False) -> str | None:
        """The command to run, "" when only the wake phrase was said, or None to ignore.

        `heard` means the listener already recognised the phrase in the sound.
        """
        text = transcript.strip()
        if not self.enabled:
            return text
        match = self._pattern.match(text)
        if match:
            self.keep_open()
            return text[match.end():].strip()
        if heard:
            # Whisper often spells the phrase its own way ("Hey, Rows"), so compare how it looks. A sound that
            # only resembled the phrase is ignored here.
            words = text.split()
            size = len(self._phrases[0].split())
            start = re.sub(r"[^\w ]", "", " ".join(words[:size]).lower())
            if self._taught or max(SequenceMatcher(None, start, p).ratio() for p in self._phrases) >= 0.6:
                self.keep_open()
                return " ".join(words[size:])
        return text if self.is_open else None


def models_ready() -> bool:
    return all((WAKE_DIR / name).exists() for name in _MODELS)


def download_models() -> None:
    """Fetch the two speech models once, about 2.4 MB, and check them before use."""
    import requests
    WAKE_DIR.mkdir(parents=True, exist_ok=True)
    for name, digest in _MODELS.items():
        target = WAKE_DIR / name
        if target.exists():
            continue
        data = requests.get(_RELEASE + name, timeout=60)
        data.raise_for_status()
        if hashlib.sha256(data.content).hexdigest() != digest:
            raise RuntimeError(f"{name} did not download correctly. Try again.")
        partial = target.with_suffix(".part")
        partial.write_bytes(data.content)
        os.replace(partial, target)


class _Features:
    """Turns sound into one 96-number embedding for every 80 ms."""

    def __init__(self) -> None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self._mel, self._embed = (ort.InferenceSession(str(WAKE_DIR / name), options, providers=["CPUExecutionProvider"])
                                  for name in _MODELS)

    def mel(self, audio: np.ndarray) -> np.ndarray:
        pcm = np.clip(audio, -1, 1)[None].astype(np.float32) * 32767
        return self._mel.run(None, {"input": pcm})[0].reshape(-1, 32) / 10 + 2

    def embed(self, mel: np.ndarray) -> np.ndarray:
        """One embedding for each 76-frame window, a window every 8 frames."""
        windows = np.stack([mel[i:i + 76] for i in range(0, len(mel) - 75, 8)])[..., None].astype(np.float32)
        return self._embed.run(None, {"input_1": windows})[0].reshape(-1, 96)

    def whole(self, audio: np.ndarray) -> np.ndarray:
        return self.embed(self.mel(audio))


class Classifier:
    """A small neural network over a two-second window of embeddings."""

    def __init__(self, w1: np.ndarray, b1: np.ndarray, w2: np.ndarray, b2: float, mean: np.ndarray, scale: np.ndarray,
                 threshold: float = 0.5) -> None:
        self.w1, self.b1, self.w2, self.b2, self.mean, self.scale, self.threshold = w1, b1, w2, float(b2), mean, scale, float(threshold)

    def score(self, windows: np.ndarray) -> np.ndarray:
        x = ((windows - self.mean) / self.scale).reshape(len(windows), -1)
        return _sigmoid(np.maximum(x @ self.w1 + self.b1, 0) @ self.w2 + self.b2)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        with open(partial, "wb") as f:
            np.savez_compressed(f, **{k: np.asarray(v, np.float16 if k == "w1" else np.float32) for k, v in vars(self).items()})
        os.replace(partial, path)

    @classmethod
    def load(cls, path: Path) -> Classifier:
        with np.load(path, allow_pickle=False) as d:
            return cls(**{k: d[k].astype(np.float32) for k in d.files})


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit(positive: np.ndarray, negative: np.ndarray, rounds: int = 1500, hidden: int = 32, seed: int = 0) -> Classifier:
    """Train on windows of shape (n, WINDOW, 96), practising most on the sounds it still gets wrong."""
    rng = np.random.default_rng(seed)
    sample = np.concatenate([positive, negative[rng.permutation(len(negative))[:4000]]])
    mean, scale = sample.mean((0, 1)).astype(np.float32), (sample.std((0, 1)) + 1e-3).astype(np.float32)
    yes, no = (((x - mean) / scale).reshape(len(x), -1).astype(np.float32) for x in (positive, negative))
    size = yes.shape[1]
    p = [rng.normal(0, (2 / size) ** 0.5, (size, hidden)).astype(np.float32), np.zeros(hidden, np.float32),
         rng.normal(0, 0.1, hidden).astype(np.float32), np.zeros(1, np.float32)]
    m, v = [np.zeros_like(x) for x in p], [np.zeros_like(x) for x in p]
    hard = np.arange(len(no))
    for t in range(1, rounds + 1):
        if t % 100 == 0:
            hard = np.argsort(np.maximum(no @ p[0] + p[1], 0) @ p[2])[-max(256, len(no) // 40):]
        x = np.concatenate([yes[rng.integers(len(yes), size=96)], no[rng.integers(len(no), size=128)], no[rng.choice(hard, 128)]])
        x = x * (rng.random(x.shape, np.float32) > 0.2) / 0.8     # dropout, so no single number decides
        y = np.r_[np.ones(96, np.float32), np.zeros(256, np.float32)]
        h = np.maximum(x @ p[0] + p[1], 0)
        error = (_sigmoid(h @ p[2] + p[3]) - y) / len(y)
        back = error[:, None] * p[2] * (h > 0)
        grads = [x.T @ back, back.sum(0), h.T @ error, error.sum(keepdims=True)]
        rate = 0.001 * min(1.0, 2 * (1 - t / (rounds + 1)))
        for k, g in enumerate(grads):    # Adam, with weight decay
            m[k], v[k] = 0.9 * m[k] + 0.1 * g, 0.999 * v[k] + 0.001 * g * g
            p[k] = p[k] - rate * ((m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8) + 0.02 * p[k])
    return Classifier(p[0], p[1], p[2], float(p[3][0]), mean, scale)


def _trim(audio: np.ndarray) -> np.ndarray:
    """The spoken part of a recording."""
    size = 320
    if len(audio) < size:
        return audio[:0]
    level = np.sqrt(np.mean(audio[:len(audio) // size * size].reshape(-1, size) ** 2, axis=1))
    loud = np.flatnonzero(level > max(0.004, float(level.max()) * 0.08))
    return audio[loud[0] * size:(loud[-1] + 1) * size] if len(loud) else audio[:0]


def phrase_windows(features: _Features, audio: np.ndarray, rng: np.random.Generator, copies: int = 1) -> np.ndarray:
    """Windows that end just after the phrase, at several loudness, noise and timing variations."""
    spoken, out = _trim(audio), []
    for _ in range(copies):
        gain, noise = rng.uniform(0.3, 1.2), 10 ** rng.uniform(-4, -2.3)
        # Lead-in and tail are random, so the classifier does not depend on silence around the phrase.
        clip = np.concatenate([np.zeros(RATE * 2 + int(rng.integers(STEP)), np.float32), spoken * gain,
                               np.zeros(int(rng.uniform(0.05, 0.3) * RATE), np.float32)])
        found = features.whole(clip + rng.normal(0, noise, len(clip)).astype(np.float32))
        out.append(found[-WINDOW:])
    return np.stack(out)


def windows_of(frames: np.ndarray, every: int = 1) -> np.ndarray:
    return np.stack([frames[i:i + WINDOW] for i in range(0, len(frames) - WINDOW + 1, every)])


def phrase_file(phrase: str) -> Path:
    name = re.sub(r"[^a-z0-9]+", "-", phrase.lower()).strip("-")
    return WAKE_DIR / f"{name or hashlib.sha256(phrase.encode()).hexdigest()[:12]}.npz"


def teach(phrase: str, recordings: Iterable[np.ndarray]) -> dict[str, Any]:
    """Learn a phrase from a few recordings of it. Only the classifier is kept, not the sound."""
    clips = [c for c in (np.asarray(r, np.float32) for r in recordings) if 0.25 * RATE <= len(_trim(c)) <= 2.5 * RATE]
    if len(clips) < MIN_SAMPLES:
        raise ValueError(f"I need {MIN_SAMPLES} clear recordings of the phrase, each under two seconds. I could use {len(clips)}.")
    if not models_ready():
        download_models()
    features, rng = _Features(), np.random.default_rng(0)
    with np.load(BACKGROUND, allow_pickle=False) as d:
        background = d["frames"].astype(np.float32) * d["scale"]
    negative = windows_of(background, 3)
    # Leave each recording out once, to see whether the phrase is recognised when it is said again.
    groups = [phrase_windows(features, c, rng, 12) for c in clips[:MAX_SAMPLES]]
    recognised = sum(float(np.median(fit(np.concatenate(groups[:i] + groups[i + 1:]), negative[::2], rounds=300).score(g))) > 0.5
                     for i, g in enumerate(groups))
    model = fit(np.concatenate(groups), negative, rounds=800)
    model.save(phrase_file(phrase))
    return {"recordings": len(groups), "recognised": recognised}


class WakeListener:
    """Feeds on microphone sound and says when the phrase was spoken."""

    def __init__(self, model: Classifier) -> None:
        self._features, self._model = _Features(), model
        self.reset()

    def reset(self) -> None:
        self._rest = np.zeros(0, np.float32)
        self._tail = np.zeros(480, np.float32)      # sound the spectrogram needs from the step before
        self._mel = np.full((76, 32), -4.0, np.float32)
        self._frames: list[np.ndarray] = []
        self._streak = 0

    def feed(self, chunk: np.ndarray) -> bool:
        """True once when the phrase has just been said."""
        self._rest, hit = np.concatenate([self._rest, chunk.astype(np.float32)]), False
        while len(self._rest) >= STEP:
            step, self._rest = self._rest[:STEP], self._rest[STEP:]
            self._mel = np.concatenate([self._mel, self._features.mel(np.concatenate([self._tail, step]))])[-76:]
            self._tail = step[-480:]
            self._frames = [*self._frames, self._features.embed(self._mel)[0]][-WINDOW:]
            if len(self._frames) < WINDOW:
                continue
            score = float(self._model.score(np.stack(self._frames)[None])[0])
            self._streak = self._streak + 1 if score > self._model.threshold else 0
            hit = hit or self._streak == 2      # two in a row: a single spike is usually noise
        return hit


def open_listener(config: dict[str, Any]) -> WakeListener | None:
    """The listener for the chosen phrase, or None when the transcript has to do."""
    if not config.get("wake_word_enabled"):
        return None
    phrase = str((config.get("wake_phrases") or [f"hey {config.get('assistant_name') or 'ROSE'}"])[0])
    path = phrase_file(phrase)
    if not path.exists():
        if phrase.lower() != "hey rose" or not BUILT_IN.exists():
            return None
        path = BUILT_IN
    try:
        if not models_ready():
            download_models()
        return WakeListener(Classifier.load(path))
    except Exception as e:
        print(f"[Wake] Listening for the phrase in the transcript instead: {e}")
        return None
