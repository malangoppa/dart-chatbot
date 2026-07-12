"""Portable normalized float32 embedding creation."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import numpy as np

DEFAULT_MODEL = "intfloat/multilingual-e5-small"


class Embedder(Protocol):
    dimension: int

    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


def normalize_rows(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float32)
    if values.ndim != 2:
        raise ValueError("임베딩은 2차원 배열이어야 합니다.")
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("0 벡터 임베딩은 정규화할 수 없습니다.")
    return np.ascontiguousarray(values / norms, dtype=np.float32)


def select_device(requested: str = "auto") -> str:
    if requested != "auto":
        return requested
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


class SentenceTransformerEmbedder:
    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        *,
        revision: str | None = None,
        device: str = "auto",
        batch_size: int = 64,
        cache_folder: str | None = None,
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.revision = revision or ""
        self.device = select_device(device)
        self.batch_size = batch_size
        self._model = SentenceTransformer(
            model_name, revision=revision, device=self.device, cache_folder=cache_folder
        )
        dimension_getter = getattr(
            self._model,
            "get_embedding_dimension",
            self._model.get_sentence_embedding_dimension,
        )
        self.dimension = int(dimension_getter())

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        values = self._model.encode(
            list(texts),
            batch_size=self.batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return normalize_rows(values)


def build_company_index(
    chunks: list[dict[str, Any]],
    output_dir: Path,
    embedder: Embedder,
    *,
    dataset_version: str = "dart-2023-2025-v1",
    embedding_model: str = DEFAULT_MODEL,
    embedding_model_revision: str = "",
    chunk_size_chars: int = 1800,
    chunk_overlap_chars: int = 250,
) -> dict[str, Any]:
    if not chunks:
        raise ValueError("빈 청크 목록으로 인덱스를 만들 수 없습니다.")
    output_dir.mkdir(parents=True, exist_ok=True)
    values = normalize_rows(embedder.encode([f"passage: {chunk['text']}" for chunk in chunks]))
    if len(values) != len(chunks):
        raise ValueError("임베딩 행 수와 청크 수가 다릅니다.")
    np.save(output_dir / "embeddings.npy", values, allow_pickle=False)
    with (output_dir / "chunks.jsonl").open("w", encoding="utf-8") as stream:
        for chunk in chunks:
            stream.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    manifest = {
        "format_version": 1,
        "dataset_version": dataset_version,
        "embedding_model": embedding_model,
        "embedding_model_revision": embedding_model_revision,
        "embedding_dimension": int(values.shape[1]),
        "embedding_dtype": "float32",
        "embedding_normalized": True,
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "chunk_size_chars": chunk_size_chars,
        "chunk_overlap_chars": chunk_overlap_chars,
        "chunk_count": len(chunks),
        "build_timestamp": datetime.now(timezone.utc).isoformat(),  # noqa: UP017
    }
    (output_dir / "index_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
