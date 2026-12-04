"""Speaker verification: is this your voice? (SpeechBrain ECAPA, on the CPU.)

Enrolment (`python -m orion --enroll`) records a few sentences and saves your voiceprint, a list of
192 numbers that describes how your voice sounds, to data/voiceprint.npy (private: never committed).
After that, each spoken request is compared with it: other voices can still chat and ask questions,
but only yours can make ORION act (Tier 1 actions) or let it go online.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from orion.paths import DATA, MODELS

VOICEID_DIR = MODELS / "voiceid"
VOICEPRINT = DATA / "voiceprint.npy"
SOURCE = "speechbrain/spkrec-ecapa-voxceleb"
SAMPLE_RATE = 16_000
MIN_SECONDS = 1.0  # shorter clips are too little to recognise a voice reliably


@dataclass(frozen=True)
class Verdict:
    verified: bool
    score: float  # cosine similarity with your voiceprint (higher = more like you)
    reason: str = ""


class VoiceId:
    def __init__(self, threshold: float = 0.35) -> None:
        import torch
        from speechbrain.inference.speaker import EncoderClassifier
        from speechbrain.utils.fetching import LocalStrategy

        torch.set_num_threads(4)  # ~0.16 s per check; leaves most of the CPU for everything else
        VOICEID_DIR.mkdir(parents=True, exist_ok=True)
        self._torch = torch
        # COPY, not symlinks: Windows often doesn't allow symlinks without admin rights.
        self._model = EncoderClassifier.from_hparams(
            source=SOURCE,
            savedir=str(VOICEID_DIR),
            run_opts={"device": "cpu"},
            local_strategy=LocalStrategy.COPY,
        )
        self.threshold = threshold
        self._lock = threading.Lock()
        self.voiceprint: np.ndarray | None = load_voiceprint()

    @property
    def enrolled(self) -> bool:
        return self.voiceprint is not None

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """A unit-length 192-number description of the voice in this 16 kHz audio."""
        wav = self._torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
        with self._lock, self._torch.no_grad():
            vec = self._model.encode_batch(wav).squeeze().numpy()
        return vec / max(np.linalg.norm(vec), 1e-9)

    def verify(self, audio: np.ndarray) -> Verdict:
        if self.voiceprint is None:
            return Verdict(True, 1.0, "no voiceprint yet: everyone is treated as you")
        if len(audio) < MIN_SECONDS * SAMPLE_RATE:
            return Verdict(False, 0.0, "too short to recognise the voice")
        score = float(self.embed(audio) @ self.voiceprint)
        return Verdict(score >= self.threshold, score)


def make_voiceprint(embeddings: list[np.ndarray]) -> np.ndarray:
    mean = np.mean(np.stack(embeddings), axis=0)
    return mean / max(np.linalg.norm(mean), 1e-9)


def save_voiceprint(vec: np.ndarray, path: Path = VOICEPRINT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, vec.astype(np.float32))


def load_voiceprint(path: Path = VOICEPRINT) -> np.ndarray | None:
    return np.load(path) if path.exists() else None


def forget_voiceprint(path: Path = VOICEPRINT) -> bool:
    if path.exists():
        path.unlink()
        return True
    return False
