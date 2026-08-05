from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .bedrock_client import BedrockClient, BedrockError
from .chat_service import ChatService
from .companies import CompanyCatalog
from .config import Settings, get_settings
from .embeddings import SentenceTransformerEmbedder
from .metric_resolver import StructuredMetricRepository
from .models import ChatRequest, ChatResponse, HealthResponse
from .validation import require_valid_runtime_data
from .vector_store import IndexValidationError, LazyVectorStore


def _find_web_dir() -> Path:
    candidates = (
        Path.cwd() / "web",
        Path(__file__).resolve().parent / "web",
        Path(__file__).resolve().parents[2] / "web",
        Path("/app/web"),
    )
    return next((path for path in candidates if (path / "index.html").is_file()), candidates[0])


WEB_DIR = _find_web_dir()
MAX_REQUEST_BYTES = 64 * 1024


class RequestSizeLimitMiddleware:
    """Reject streamed/chunked request bodies as soon as the byte cap is crossed."""

    def __init__(self, app: Any, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise ValueError("request_body_too_large")
            return message

        try:
            await self.app(scope, limited_receive, send)
        except ValueError as exc:
            if str(exc) != "request_body_too_large":
                raise
            await send(
                {
                    "type": "http.response.start",
                    "status": 413,
                    "headers": [(b"content-type", b"application/json; charset=utf-8")],
                }
            )
            await send(
                {
                    "type": "http.response.body",
                    "body": '{"detail":"요청 본문은 64KiB를 초과할 수 없습니다."}'.encode(),
                }
            )


def _build_service(settings: Settings, catalog: CompanyCatalog) -> tuple[ChatService, bool, str]:
    if settings.app_mode == "mock":
        return ChatService(settings, catalog=catalog), True, "cpu"
    if not settings.answer_model_id or not settings.router_model_id:
        raise RuntimeError(
            "APP_MODE=bedrock에서는 BEDROCK_MODEL_ID 또는 라우터/답변 모델 ID가 필요합니다."
        )
    if not settings.embedding_model_revision:
        raise RuntimeError(
            "Bedrock 서비스 모드에서는 인덱스와 동일한 EMBEDDING_MODEL_REVISION이 필요합니다."
        )
    require_valid_runtime_data(
        settings.runtime_data_dir,
        expected_dataset_version=settings.dataset_version,
        expected_company_count=len(catalog.companies),
        expected_embedding_model=settings.embedding_model,
        expected_embedding_revision=settings.embedding_model_revision,
        verify_checksums=True,
        scan_secrets=False,
        full_embedding_scan=False,
    )
    embedder = SentenceTransformerEmbedder(
        settings.embedding_model,
        revision=settings.embedding_model_revision,
        device=settings.embedding_device,
        batch_size=settings.embedding_batch_size,
        cache_folder=str(settings.model_cache_dir),
    )
    store = LazyVectorStore(
        settings.runtime_data_dir / "indexes",
        embedder,
        embedding_model=settings.embedding_model,
        embedding_revision=settings.embedding_model_revision or "",
        cache_size=settings.index_cache_size,
    )
    # LLM 백엔드 선택: sglang(로컬 무료 모델) 또는 bedrock(AWS).
    # 두 클라이언트 모두 동일한 converse() 인터페이스를 제공한다.
    if settings.llm_backend == "sglang":
        from .sglang_client import SGLangClient

        llm_client: Any = SGLangClient(settings)
    else:
        llm_client = BedrockClient(settings)
    repository = StructuredMetricRepository(settings.runtime_data_dir)
    return (
        ChatService(
            settings,
            catalog=catalog,
            bedrock=llm_client,
            metric_repository=repository,
            retriever=store,
        ),
        True,
        embedder.device,
    )


def create_app(settings: Settings | None = None, service: ChatService | None = None) -> FastAPI:
    configured = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        catalog = CompanyCatalog()
        if service is None:
            built, valid, device = _build_service(configured, catalog)
        else:
            built, valid, device = service, True, "cpu"
        app.state.chat_service = built
        app.state.catalog = catalog
        app.state.runtime_data_valid = valid
        app.state.device = device
        yield

    app = FastAPI(
        title="한국어 OpenDART RAG Chatbot", version=configured.app_version, lifespan=lifespan
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=configured.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "ngrok-skip-browser-warning"],
    )
    app.add_middleware(RequestSizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)

    @app.middleware("http")
    async def enforce_request_size(request: Request, call_next: Any):
        raw_length = request.headers.get("content-length")
        if raw_length:
            try:
                if int(raw_length) > MAX_REQUEST_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "요청 본문은 64KiB를 초과할 수 없습니다."},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400, content={"detail": "Content-Length 헤더가 올바르지 않습니다."}
                )
        return await call_next(request)

    @app.exception_handler(BedrockError)
    async def bedrock_error(_: Request, exc: BedrockError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(IndexValidationError)
    async def index_error(_: Request, exc: IndexValidationError):
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "로컬 공시 인덱스를 사용할 수 없습니다. 런타임 데이터와 임베딩 "
                    f"설정을 확인해 주세요. {exc}"
                )
            },
        )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        if not (WEB_DIR / "index.html").is_file():
            raise HTTPException(status_code=404, detail="데모 페이지를 찾을 수 없습니다.")
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        return HealthResponse(
            status="ready",
            app_version=configured.app_version,
            dataset_version=configured.dataset_version,
            runtime_data_valid=request.app.state.runtime_data_valid,
            embedding_model=configured.embedding_model,
            device=request.app.state.device,
            app_mode=configured.app_mode,
        )

    @app.get("/api/companies")
    async def companies(request: Request) -> dict[str, Any]:
        catalog = request.app.state.catalog
        return {
            "count": len(catalog.companies),
            "companies": [company.as_api_dict() for company in catalog.companies],
        }

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
        return request.app.state.chat_service.chat(payload)

    if WEB_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app


app = create_app()
