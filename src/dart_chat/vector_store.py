"""Validated, bounded lazy loading and NumPy dot-product retrieval."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .embeddings import Embedder, normalize_rows


class IndexValidationError(RuntimeError):
    pass


@dataclass
class CompanyIndex:
    embeddings: np.ndarray
    chunks: list[dict[str, Any]]
    manifest: dict[str, Any]


def load_and_validate_index(
    directory: Path,
    *,
    expected_model: str | None = None,
    expected_revision: str | None = None,
    expected_dimension: int | None = None,
) -> CompanyIndex:
    required = [
        directory / name for name in ("embeddings.npy", "chunks.jsonl", "index_manifest.json")
    ]
    missing = [path.name for path in required if not path.is_file()]
    if missing:
        raise IndexValidationError(f"필수 인덱스 파일이 없습니다: {', '.join(missing)}")
    try:
        manifest = json.loads(required[2].read_text("utf-8"))
        chunks = [
            json.loads(line) for line in required[1].read_text("utf-8").splitlines() if line.strip()
        ]
        embeddings = np.load(required[0], allow_pickle=False, mmap_mode="r")
    except Exception as exc:
        raise IndexValidationError(f"인덱스 파일이 손상되었습니다: {type(exc).__name__}") from exc
    if int(manifest.get("format_version", -1)) != 1:
        raise IndexValidationError("지원하지 않는 인덱스 형식입니다.")
    if embeddings.ndim != 2 or embeddings.dtype != np.float32:
        raise IndexValidationError("임베딩은 2차원 NumPy float32 배열이어야 합니다.")
    if len(embeddings) != len(chunks) or len(chunks) != int(manifest.get("chunk_count", -1)):
        raise IndexValidationError("임베딩 행 수, 청크 수, manifest 청크 수가 일치하지 않습니다.")
    if embeddings.shape[1] != int(manifest.get("embedding_dimension", -1)):
        raise IndexValidationError("임베딩 차원이 manifest와 일치하지 않습니다.")
    if expected_model is not None and manifest.get("embedding_model") != expected_model:
        raise IndexValidationError("서비스 임베딩 모델이 인덱스 모델과 일치하지 않습니다.")
    if (
        expected_revision not in (None, "")
        and manifest.get("embedding_model_revision") != expected_revision
    ):
        raise IndexValidationError("서비스 임베딩 모델 revision이 인덱스와 일치하지 않습니다.")
    if expected_dimension is not None and embeddings.shape[1] != expected_dimension:
        raise IndexValidationError("서비스 임베딩 차원이 인덱스와 일치하지 않습니다.")
    if not manifest.get("embedding_normalized"):
        raise IndexValidationError("정규화되지 않은 임베딩 인덱스입니다.")
    if len(embeddings) and not np.allclose(np.linalg.norm(embeddings, axis=1), 1.0, atol=2e-3):
        raise IndexValidationError("임베딩 값이 단위 길이로 정규화되지 않았습니다.")
    return CompanyIndex(embeddings, chunks, manifest)


class LazyVectorStore:
    def __init__(
        self,
        indexes_dir: Path,
        embedder: Embedder,
        *,
        embedding_model: str,
        embedding_revision: str = "",
        cache_size: int = 8,
    ) -> None:
        if cache_size < 1:
            raise ValueError("cache_size는 1 이상이어야 합니다.")
        self.indexes_dir = indexes_dir
        self.embedder = embedder
        self.embedding_model = embedding_model
        self.embedding_revision = embedding_revision
        self.cache_size = cache_size
        self._cache: OrderedDict[str, CompanyIndex] = OrderedDict()

    def _load(self, stock_code: str) -> CompanyIndex:
        if stock_code in self._cache:
            self._cache.move_to_end(stock_code)
            return self._cache[stock_code]
        loaded = load_and_validate_index(
            self.indexes_dir / stock_code,
            expected_model=self.embedding_model,
            expected_revision=self.embedding_revision,
            expected_dimension=self.embedder.dimension,
        )
        self._cache[stock_code] = loaded
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)
        return loaded

    def search(
        self,
        query: str,
        stock_codes: Sequence[str],
        *,
        top_k_per_company: int = 4,
        max_context_chunks: int = 16,
        max_companies: int = 5,
    ) -> list[dict[str, Any]]:
        unique_codes = list(dict.fromkeys(stock_codes))
        if len(unique_codes) > max_companies:
            raise ValueError(f"한 번에 최대 {max_companies}개 회사만 비교할 수 있습니다.")
        if top_k_per_company < 1:
            raise ValueError("top_k_per_company는 1 이상이어야 합니다.")
        if max_context_chunks < len(unique_codes):
            raise ValueError("회사별 근거 보장을 위해 context 수는 회사 수 이상이어야 합니다.")
        if not query.strip() or not unique_codes:
            return []
        query_vector = normalize_rows(self.embedder.encode([f"query: {query}"]))[0]
        results: list[dict[str, Any]] = []
        for code in unique_codes:
            index = self._load(code)
            scores = np.asarray(index.embeddings @ query_vector)
            count = min(max(0, top_k_per_company), len(scores))
            if not count:
                continue
            candidates = np.argpartition(-scores, count - 1)[:count]
            candidates = candidates[np.argsort(-scores[candidates])]
            for row in candidates:
                results.append({**index.chunks[int(row)], "score": float(scores[int(row)])})
        # Per-company selection above guarantees contribution when total cap permits it.
        results.sort(key=lambda item: item["score"], reverse=True)
        if max_context_chunks >= len(unique_codes):
            chosen, chosen_ids = [], set()
            for code in unique_codes:
                hit = next((r for r in results if r.get("stock_code") == code), None)
                if hit:
                    chosen.append(hit)
                    chosen_ids.add(hit["chunk_id"])
            chosen.extend(r for r in results if r["chunk_id"] not in chosen_ids)
            return chosen[:max_context_chunks]
        return results[:max_context_chunks]
