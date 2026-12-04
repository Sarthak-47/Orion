"""Sentence meaning on the CPU: a small multilingual embedding model (ONNX, ~120 MB, no GPU).

Turns a sentence into a vector; sentences that mean the same thing get similar vectors, even across
languages and phrasings ("volume up", "turn it up a bit", "volume badha do"). Used by the fast path
and to pick which tools a question needs. Model files are pinned by checksum and kept in models/embed.
"""

from __future__ import annotations

import os
import threading
from functools import lru_cache

import numpy as np

from orion.audio.models import ModelFile, ensure_file
from orion.paths import MODELS

EMBED_DIR = MODELS / "embed"
_HF = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/main/"
EMBED_FILES = (
    ModelFile(
        "model_quantized.onnx",
        _HF + "onnx/model_quantized.onnx",
        118_308_126,
        "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
    ),
    ModelFile(
        "tokenizer.json",
        _HF + "tokenizer.json",
        17_082_913,
        "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
    ),
)
MAX_TOKENS = 64  # commands and questions are short


class Embedder:
    def __init__(self) -> None:
        import onnxruntime as rt
        from tokenizers import Tokenizer

        model_path, tokenizer_path = (ensure_file(f, EMBED_DIR) for f in EMBED_FILES)
        self._tok = Tokenizer.from_file(str(tokenizer_path))
        self._tok.enable_truncation(MAX_TOKENS)
        self._tok.enable_padding()
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 4) // 6))  # leave CPU for the voice
        opts.inter_op_num_threads = 1
        self._session = rt.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._lock = threading.Lock()

    def embed(self, texts: list[str]) -> np.ndarray:
        """Unit-length vectors, one row per text (cosine similarity = dot product)."""
        encodings = self._tok.encode_batch([t.strip().lower() or " " for t in texts])
        ids = np.array([e.ids for e in encodings], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        with self._lock:
            hidden = self._session.run(None, feed)[0]  # (batch, tokens, 384)
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        return pooled / np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9, None)


@lru_cache(maxsize=1)
def shared_embedder() -> Embedder:
    return Embedder()
