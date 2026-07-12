"""Deterministic boundary-aware character chunking."""

from __future__ import annotations

import hashlib
import re
from typing import Any


def _cut(text: str, start: int, target: int, minimum: int) -> int:
    if target >= len(text):
        return len(text)
    window = text[start:target]
    for pattern in ("\n\n", "\n", ". ", "다. ", " "):
        position = window.rfind(pattern)
        if position >= minimum:
            return start + position + len(pattern)
    return target


def split_text(text: str, chunk_size: int = 1800, overlap: int = 250) -> list[str]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size는 양수이고 overlap은 0 이상 chunk_size 미만이어야 합니다.")
    text = text.strip()
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = _cut(text, start, min(len(text), start + chunk_size), max(1, chunk_size // 2))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        next_start = max(start + 1, end - overlap)
        # Prefer starting at a boundary inside the overlap zone.
        boundary = re.search(r"(?:\n\n|\n|\s)", text[next_start:end])
        start = next_start + (boundary.end() if boundary else 0)
    return chunks


def make_chunks(
    text: str, metadata: dict[str, Any], *, chunk_size: int = 1800, overlap: int = 250
) -> list[dict[str, Any]]:
    result, seen = [], set()
    source_identity = "|".join(
        str(metadata.get(key, ""))
        for key in ("stock_code", "receipt_number", "source_relative_path")
    )
    for index, chunk_text in enumerate(split_text(text, chunk_size, overlap)):
        fingerprint = hashlib.sha256(chunk_text.encode()).hexdigest()
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        chunk_id = hashlib.sha256(f"{source_identity}|{index}|{fingerprint}".encode()).hexdigest()[
            :24
        ]
        result.append({"chunk_id": chunk_id, "text": chunk_text, **metadata, "chunk_index": index})
    return result
