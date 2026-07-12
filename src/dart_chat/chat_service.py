from __future__ import annotations

from typing import Any

from .bedrock_client import BedrockClient, BedrockError
from .companies import Company, CompanyCatalog
from .metric_resolver import MetricRequest, MetricValue, StructuredMetricRepository, detect_metric
from .models import ChatRequest, ChatResponse, CompanyRef, SourceRef
from .prompts import GENERAL_SYSTEM_PROMPT, GROUNDED_SYSTEM_PROMPT
from .routing import SourceRouter, canonical_bedrock_messages

MOCK_METRICS: dict[str, dict[str, list[MetricValue]]] = {
    "005930": {
        "eps": [
            MetricValue(
                "005930",
                "basic_eps",
                "기본주당이익",
                "4,950",
                2025,
                "사업보고서 (2025.12)",
                "CFS",
                "원/주",
                {},
            ),
            MetricValue(
                "005930",
                "diluted_eps",
                "희석주당이익",
                "4,945",
                2025,
                "사업보고서 (2025.12)",
                "CFS",
                "원/주",
                {},
            ),
        ],
        "receivables_turnover": [],
    },
    "000660": {
        "eps": [
            MetricValue(
                "000660",
                "basic_eps",
                "기본주당이익",
                "3,120",
                2025,
                "사업보고서 (2025.12)",
                "CFS",
                "원/주",
                {},
            )
        ],
        "receivables_turnover": [
            MetricValue(
                "000660",
                "receivables_turnover",
                "매출채권회전율",
                "8.40",
                2025,
                "사업보고서 (2025.12)",
                None,
                "회",
                {},
            )
        ],
    },
}


class ChatService:
    def __init__(
        self,
        settings: Any,
        catalog: CompanyCatalog | None = None,
        bedrock: BedrockClient | None = None,
        metric_repository: StructuredMetricRepository | None = None,
        retriever: Any = None,
    ) -> None:
        self.settings = settings
        self.catalog = catalog or CompanyCatalog()
        self.bedrock = bedrock
        self.metric_repository = metric_repository
        self.retriever = retriever
        self.router = SourceRouter(self.catalog, bedrock, settings)

    @property
    def mock(self) -> bool:
        return getattr(self.settings, "app_mode", "mock") == "mock"

    def chat(self, request: ChatRequest) -> ChatResponse:
        question = request.messages[-1].content
        explicit = self.catalog.resolve(question)
        metric = detect_metric(question)
        if metric:
            companies = explicit
            if not companies:
                for message in reversed(request.messages[:-1]):
                    if message.role == "user":
                        companies = self.catalog.resolve(message.content)
                        if companies:
                            break
            if not companies:
                return self._clarify("어느 지원 회사의 지표를 확인할까요? 회사명을 알려 주세요.")
            return self._structured(metric, companies)

        decision = self.router.route(question, request.messages)
        if decision.needs_clarification:
            return self._clarify(
                decision.clarification_question or "질문을 조금 더 구체적으로 알려 주세요."
            )
        companies = [
            company for code in decision.company_stock_codes if (company := self.catalog.get(code))
        ]
        max_companies = int(getattr(self.settings, "max_companies_per_query", 5))
        if len(companies) > max_companies:
            return self._clarify(
                f"한 번에 최대 {max_companies}개 회사를 비교할 수 있습니다. "
                "회사 범위를 좁혀 주세요."
            )
        if not decision.use_dart:
            return self._general(request)
        if not companies:
            return self._clarify("어느 지원 회사의 공시를 확인할까요? 회사명을 알려 주세요.")
        return self._text_rag(decision.rewritten_question, request, companies)

    def _clarify(self, answer: str) -> ChatResponse:
        return ChatResponse(
            answer=answer, use_dart=False, retrieval_mode="clarification", mock=self.mock
        )

    def _lookup(self, company: Company, metric: MetricRequest) -> list[MetricValue]:
        if self.mock:
            base = MOCK_METRICS.get(company.stock_code, {}).get(
                "receivables_turnover" if metric.metric_name == "receivables_turnover" else "eps",
                [],
            )
            values = list(base)
            if metric.fiscal_year and metric.fiscal_year != 2025:
                return []
            if metric.metric_name in {"basic_eps", "diluted_eps"}:
                values = [value for value in values if value.metric_name == metric.metric_name]
            return values
        if self.metric_repository is None:
            return []
        return self.metric_repository.lookup(company.stock_code, metric)

    def _structured(self, metric: MetricRequest, companies: list[Company]) -> ChatResponse:
        lines: list[str] = [
            "[모의 데이터]" if self.mock else "OpenDART 정형 재무 데이터 조회 결과입니다."
        ]
        sources: list[SourceRef] = []
        # The MVP dataset is bounded to 2023–2025; absent an explicit year the
        # deterministic policy selects the latest target annual period even
        # when the requested value is missing and the answer must abstain.
        selected_year: int | None = metric.fiscal_year or 2025
        for company in companies:
            values = self._lookup(company, metric)
            if not values:
                if metric.metric_name == "receivables_turnover":
                    lines.append(
                        f"- {company.name}: 수집된 OpenDART 정형 재무지표에서 "
                        "해당 기간의 매출채권회전율을 확인할 수 없습니다."
                    )
                else:
                    lines.append(
                        f"- {company.name}: 수집된 OpenDART 정형 재무데이터에서 "
                        "해당 기간의 EPS를 확인할 수 없습니다."
                    )
                continue
            selected_year = values[0].fiscal_year
            for value in values:
                basis = f", {value.basis} 기준" if value.basis else ""
                unit = f" {value.unit}" if value.unit else ""
                lines.append(
                    f"- {company.name}: {value.fiscal_year}년 {value.report_name}{basis} "
                    f"{value.label} {value.value}{unit}"
                )
                source_data = dict(value.source)
                source_data.update(
                    {
                        "corp_name": source_data.get("corp_name") or company.name,
                        "stock_code": company.stock_code,
                        "report_name": source_data.get("report_name") or value.report_name,
                    }
                )
                sources.append(SourceRef(source_id=f"S{len(sources) + 1}", **source_data))
        lines.append("※ 제공 정보는 투자 권유가 아닙니다.")
        return ChatResponse(
            answer="\n".join(lines),
            use_dart=True,
            retrieval_mode="structured_metric",
            metric_name=metric.metric_name,
            selected_fiscal_year=selected_year,
            companies=[CompanyRef(name=c.name, stock_code=c.stock_code) for c in companies],
            sources=sources,
            mock=self.mock,
        )

    def _general(self, request: ChatRequest) -> ChatResponse:
        if self.mock:
            return ChatResponse(
                answer=(
                    "[모의 응답] 일반 금융 용어에 대한 설명입니다. 실제 Bedrock 모드에서는 "
                    "모델이 한국어로 설명합니다.\n※ 제공 정보는 투자 권유가 아닙니다."
                ),
                use_dart=False,
                retrieval_mode="general",
                mock=True,
            )
        if self.bedrock is None:
            raise BedrockError("Bedrock 클라이언트가 구성되지 않았습니다.")
        maximum = int(getattr(self.settings, "max_history_messages", 6))
        messages = [{"role": m.role, "content": m.content} for m in request.messages[-maximum:]]
        messages = canonical_bedrock_messages(messages)
        model_id = getattr(self.settings, "bedrock_answer_model_id", None) or getattr(
            self.settings, "bedrock_model_id", ""
        )
        answer = self.bedrock.converse(
            GENERAL_SYSTEM_PROMPT,
            messages,
            model_id=model_id,
            temperature=0.1,
            max_tokens=int(getattr(self.settings, "bedrock_max_tokens", 1200)),
        )
        return ChatResponse(answer=answer, use_dart=False, retrieval_mode="general")

    def _retrieve(self, question: str, stock_codes: list[str]) -> list[dict[str, Any]]:
        if self.retriever is None:
            return []
        method = getattr(self.retriever, "retrieve", None) or getattr(
            self.retriever, "search", None
        )
        if method is None:
            return []
        try:
            return list(
                method(
                    question,
                    stock_codes,
                    top_k_per_company=int(getattr(self.settings, "top_k_per_company", 4)),
                    max_context_chunks=int(getattr(self.settings, "max_context_chunks", 16)),
                    max_companies=int(getattr(self.settings, "max_companies_per_query", 5)),
                )
            )
        except TypeError:
            return list(method(question, stock_codes))

    @staticmethod
    def _source_from_chunk(chunk: dict[str, Any], source_id: str) -> SourceRef:
        receipt = chunk.get("receipt_number")
        return SourceRef(
            source_id=source_id,
            chunk_id=chunk.get("chunk_id"),
            corp_name=str(chunk.get("corp_name", "")),
            stock_code=str(chunk.get("stock_code", "")),
            report_name=chunk.get("report_name"),
            receipt_date=chunk.get("receipt_date"),
            receipt_number=receipt,
            source_filename=chunk.get("source_filename"),
            dart_url=chunk.get("dart_url")
            or (
                f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}"
                if receipt and not str(receipt).startswith("MOCK")
                else None
            ),
        )

    def _text_rag(
        self, question: str, request: ChatRequest, companies: list[Company]
    ) -> ChatResponse:
        if self.mock:
            chunks = [
                {
                    "text": (
                        f"{company.name}의 2025년 사업보고서 모의 공시 문맥입니다. "
                        "연구개발 및 주요 사업 위험 정보는 회사별 공시에 기재됩니다."
                    ),
                    "corp_name": company.name,
                    "stock_code": company.stock_code,
                    "report_name": "사업보고서 (2025.12)",
                    "receipt_date": "2026-03-10",
                    "receipt_number": f"MOCK{company.stock_code}",
                    "source_filename": "mock.xml",
                    "dart_url": None,
                }
                for company in companies
            ]
        else:
            chunks = self._retrieve(question, [company.stock_code for company in companies])
        sources = [
            self._source_from_chunk(chunk, f"S{index}") for index, chunk in enumerate(chunks, 1)
        ]
        if not chunks:
            answer = (
                "수집된 OpenDART 공시 문맥에서 질문에 답할 근거를 찾지 못했습니다.\n"
                "※ 제공 정보는 투자 권유가 아닙니다."
            )
        elif self.mock:
            facts = "\n".join(
                f"- {source.corp_name}: 모의 공시 문맥을 확인했습니다. [{source.source_id}]"
                for source in sources
            )
            answer = (
                f"[모의 응답]\n{facts}\n"
                "※ 실제 회사 사실이 아니며, 제공 정보는 투자 권유가 아닙니다."
            )
        else:
            if self.bedrock is None:
                raise BedrockError("Bedrock 클라이언트가 구성되지 않았습니다.")
            context_parts = []
            for source, chunk in zip(sources, chunks, strict=True):
                context_parts.append(
                    f"[{source.source_id}]\n"
                    f"회사: {source.corp_name}\n"
                    f"보고서: {source.report_name or '-'}\n"
                    f"접수일: {source.receipt_date or '-'}\n"
                    f"파일: {source.source_filename or '-'}\n"
                    f"URL: {source.dart_url or '-'}\n"
                    f"내용:\n{chunk.get('text', '')}"
                )
            prompt = f"질문: {question}\n\n공시 문맥:\n" + "\n\n".join(context_parts)
            model_id = getattr(self.settings, "bedrock_answer_model_id", None) or getattr(
                self.settings, "bedrock_model_id", ""
            )
            answer = self.bedrock.converse(
                GROUNDED_SYSTEM_PROMPT,
                [{"role": "user", "content": prompt}],
                model_id=model_id,
                temperature=0.1,
                max_tokens=int(getattr(self.settings, "bedrock_max_tokens", 1200)),
            )
        return ChatResponse(
            answer=answer,
            use_dart=True,
            retrieval_mode="text_rag",
            companies=[CompanyRef(name=c.name, stock_code=c.stock_code) for c in companies],
            sources=sources,
            mock=self.mock,
        )
