"""Environment-only application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def _integer(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _floating(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


@dataclass(slots=True)
class Settings:
    app_mode: str = field(default_factory=lambda: os.getenv("APP_MODE", "mock"))
    app_version: str = field(default_factory=lambda: os.getenv("APP_VERSION", "0.1.0"))
    dataset_version: str = "dart-2023-2025-v1"
    dart_api_key: str | None = field(default_factory=lambda: os.getenv("DART_API_KEY") or None)
    aws_region: str | None = field(default_factory=lambda: os.getenv("AWS_REGION") or None)
    aws_profile: str | None = field(default_factory=lambda: os.getenv("AWS_PROFILE") or None)
    bedrock_model_id: str | None = field(
        default_factory=lambda: os.getenv("BEDROCK_MODEL_ID") or None
    )
    bedrock_router_model_id: str | None = field(
        default_factory=lambda: os.getenv("BEDROCK_ROUTER_MODEL_ID") or None
    )
    bedrock_answer_model_id: str | None = field(
        default_factory=lambda: os.getenv("BEDROCK_ANSWER_MODEL_ID") or None
    )
    build_data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("BUILD_DATA_DIR", "./data"))
    )
    runtime_data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("RUNTIME_DATA_DIR", "./runtime-data"))
    )
    releases_dir: Path = field(
        default_factory=lambda: Path(os.getenv("RELEASES_DIR", "./releases"))
    )
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    )
    embedding_model_revision: str | None = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL_REVISION") or None
    )
    embedding_device: str = field(default_factory=lambda: os.getenv("EMBEDDING_DEVICE", "auto"))
    embedding_batch_size: int = field(default_factory=lambda: _integer("EMBEDDING_BATCH_SIZE", 64))
    model_cache_dir: Path = field(
        default_factory=lambda: Path(os.getenv("MODEL_CACHE_DIR", "./model-cache"))
    )
    chunk_size_chars: int = field(default_factory=lambda: _integer("CHUNK_SIZE_CHARS", 1800))
    chunk_overlap_chars: int = field(default_factory=lambda: _integer("CHUNK_OVERLAP_CHARS", 250))
    top_k_per_company: int = field(default_factory=lambda: _integer("TOP_K_PER_COMPANY", 4))
    max_context_chunks: int = field(default_factory=lambda: _integer("MAX_CONTEXT_CHUNKS", 16))
    max_companies_per_query: int = field(
        default_factory=lambda: _integer("MAX_COMPANIES_PER_QUERY", 5)
    )
    index_cache_size: int = field(default_factory=lambda: _integer("INDEX_CACHE_SIZE", 8))
    max_history_messages: int = field(default_factory=lambda: _integer("MAX_HISTORY_MESSAGES", 6))
    bedrock_max_tokens: int = field(default_factory=lambda: _integer("BEDROCK_MAX_TOKENS", 1200))
    dart_request_delay_seconds: float = field(
        default_factory=lambda: _floating("DART_REQUEST_DELAY_SECONDS", 0.2)
    )
    dart_request_timeout_seconds: float = field(
        default_factory=lambda: _floating("DART_REQUEST_TIMEOUT_SECONDS", 30)
    )
    dart_max_retries: int = field(default_factory=lambda: _integer("DART_MAX_RETRIES", 5))
    min_full_crawl_free_gb: float = field(
        default_factory=lambda: _floating("MIN_FULL_CRAWL_FREE_GB", 250)
    )
    cors_origins: list[str] = field(
        default_factory=lambda: [
            x.strip()
            for x in os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(
                ","
            )
            if x.strip()
        ]
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    # LLM 백엔드 선택: "bedrock"(기본) 또는 "sglang"(로컬 OpenAI 호환 서버)
    llm_backend: str = field(default_factory=lambda: os.getenv("LLM_BACKEND", "bedrock"))
    sglang_base_url: str = field(
        default_factory=lambda: os.getenv("SGLANG_BASE_URL", "http://localhost:30000/v1")
    )
    sglang_model_id: str | None = field(
        default_factory=lambda: os.getenv("SGLANG_MODEL_ID") or None
    )

    def __post_init__(self) -> None:
        if self.app_mode not in {"mock", "bedrock"}:
            raise ValueError("APP_MODE는 mock 또는 bedrock이어야 합니다.")
        if self.chunk_overlap_chars >= self.chunk_size_chars:
            raise ValueError("CHUNK_OVERLAP_CHARS는 CHUNK_SIZE_CHARS보다 작아야 합니다.")
        if self.max_context_chunks < self.max_companies_per_query:
            raise ValueError(
                "MAX_CONTEXT_CHUNKS는 MAX_COMPANIES_PER_QUERY 이상이어야 합니다."
            )

    @property
    def router_model_id(self) -> str | None:
        if self.llm_backend == "sglang":
            return self.sglang_model_id
        return self.bedrock_router_model_id or self.bedrock_model_id

    @property
    def answer_model_id(self) -> str | None:
        if self.llm_backend == "sglang":
            return self.sglang_model_id
        return self.bedrock_answer_model_id or self.bedrock_model_id


def get_settings() -> Settings:
    load_dotenv(override=False)
    return Settings()
