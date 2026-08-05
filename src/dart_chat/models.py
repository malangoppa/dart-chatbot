from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8_000)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("메시지 내용은 비어 있을 수 없습니다.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_request(self) -> ChatRequest:
        messages = self.messages
        if messages and messages[-1].role != "user":
            raise ValueError("마지막 메시지는 user 역할이어야 합니다.")
        if sum(len(message.content) for message in messages) > 32_000:
            raise ValueError("전체 대화 길이는 32,000자를 초과할 수 없습니다.")
        return self


class CompanyRef(BaseModel):
    name: str
    stock_code: str


class SourceRef(BaseModel):
    source_id: str
    chunk_id: str | None = None
    corp_name: str
    stock_code: str
    report_name: str | None = None
    receipt_date: str | None = None
    receipt_number: str | None = None
    source_filename: str | None = None
    dart_url: str | None = None


class ChatResponse(BaseModel):
    answer: str
    use_dart: bool
    retrieval_mode: Literal["general", "structured_metric", "text_rag", "clarification"]
    metric_name: str | None = None
    selected_fiscal_year: int | None = None
    companies: list[CompanyRef] = Field(default_factory=list)
    sources: list[SourceRef] = Field(default_factory=list)
    mock: bool = False


class RouteDecision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    use_dart: bool
    company_stock_codes: list[str] = Field(default_factory=list)
    rewritten_question: str
    needs_clarification: bool = False
    clarification_question: str | None = None
    # 질의 의도: metric_value(수치 조회) | definition(용어 뜻) |
    # descriptive(회사 공시 서술) | general(일반 개념) | auto(미분류/mock)
    intent: str = "auto"


class HealthResponse(BaseModel):
    status: str
    app_version: str
    dataset_version: str
    runtime_data_valid: bool
    embedding_model: str
    device: str
    app_mode: str
