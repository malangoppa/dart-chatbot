from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from dart_chat.api import create_app
from dart_chat.bedrock_client import parse_json_object
from dart_chat.chat_service import ChatService
from dart_chat.companies import CompanyCatalog
from dart_chat.metric_resolver import MetricRequest, StructuredMetricRepository, detect_metric
from dart_chat.models import ChatRequest
from dart_chat.routing import canonical_bedrock_messages


def settings(**overrides):
    values = {
        "app_mode": "mock",
        "app_version": "test",
        "dataset_version": "dart-2023-2025-v1",
        "embedding_model": "fake",
        "max_history_messages": 6,
        "max_companies_per_query": 5,
        "cors_origins": ["http://localhost:8000"],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def message(question):
    return ChatRequest.model_validate({"messages": [{"role": "user", "content": question}]})


def test_catalog_has_49_and_longest_aliases():
    catalog = CompanyCatalog()
    assert len(catalog.companies) == 49
    assert [
        company.stock_code for company in catalog.resolve("SK하이닉스와 LG전자를 KT&G와 비교")
    ] == ["000660", "066570", "033780"]
    assert catalog.resolve("SK의 지주회사 사업") == [catalog.get("034730")]
    assert catalog.resolve("LG전자") == [catalog.get("066570")]
    assert catalog.resolve("KT&G") == [catalog.get("033780")]
    assert catalog.resolve("셀트리온과 신한금융") == [catalog.get("068270"), catalog.get("055550")]


def test_metric_detection_is_deterministic():
    assert detect_metric("삼성전자의 eps가 몇이야?").metric_name == "eps"
    assert detect_metric("2024년 기본 주당 순이익").metric_name == "basic_eps"
    assert detect_metric("희석주당이익").metric_name == "diluted_eps"
    assert detect_metric("매출채권 회전율").metric_name == "receivables_turnover"
    assert detect_metric("2022년 EPS").fiscal_year is None


def test_mock_structured_comparison_and_missing_abstention():
    service = ChatService(settings())
    response = service.chat(message("삼성전자와 SK하이닉스의 EPS를 비교해줘."))
    assert response.retrieval_mode == "structured_metric"
    assert response.selected_fiscal_year == 2025
    assert {company.stock_code for company in response.companies} == {"005930", "000660"}
    assert "4,950" in response.answer and "3,120" in response.answer
    assert len(response.sources) == 3
    missing = service.chat(message("삼성전자의 매출채권 회전율이 몇이야?"))
    assert "확인할 수 없습니다" in missing.answer
    assert missing.sources == []


def test_mock_general_and_multi_company_rag():
    service = ChatService(settings())
    general = service.chat(message("유상증자가 뭐야?"))
    assert general.retrieval_mode == "general" and not general.use_dart
    rag = service.chat(message("삼성전자와 SK하이닉스의 연구개발 관련 내용을 비교해줘."))
    assert rag.retrieval_mode == "text_rag"
    assert {source.stock_code for source in rag.sources} == {"005930", "000660"}
    assert "[S1]" in rag.answer and "[S2]" in rag.answer


def test_api_is_stateless_and_rejects_bad_payload():
    app = create_app(settings())
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        health = client.get("/api/health").json()
        assert health["status"] == "ready" and health["app_mode"] == "mock"
        companies = client.get("/api/companies").json()
        assert companies["count"] == len(companies["companies"]) == 49
        first = client.post(
            "/api/chat", json={"messages": [{"role": "user", "content": "삼성전자 EPS가 몇이야?"}]}
        )
        second = client.post(
            "/api/chat", json={"messages": [{"role": "user", "content": "유상증자가 뭐야?"}]}
        )
        assert first.json()["retrieval_mode"] == "structured_metric"
        assert second.json()["retrieval_mode"] == "general"
        assert client.post("/api/chat", json={"messages": [], "extra": 1}).status_code == 422
        assert (
            client.post(
                "/api/chat", content=b"x" * 70_000, headers={"content-type": "application/json"}
            ).status_code
            == 413
        )


def test_router_json_fences_and_malformed():
    assert parse_json_object('```json\n{"use_dart": false}\n```')["use_dart"] is False
    try:
        parse_json_object("not json")
    except ValueError:
        pass
    else:
        raise AssertionError("malformed router output must fail")


def test_bedrock_history_drops_leading_assistant_and_merges_roles():
    assert canonical_bedrock_messages(
        [
            {"role": "assistant", "content": "old"},
            {"role": "user", "content": "first"},
            {"role": "user", "content": "second"},
            {"role": "assistant", "content": "answer"},
            {"role": "user", "content": "current"},
        ]
    ) == [
        {"role": "user", "content": "first\nsecond"},
        {"role": "assistant", "content": "answer"},
        {"role": "user", "content": "current"},
    ]


def test_structured_repository_prefers_cfs_and_separates_eps(tmp_path: Path):
    folder = tmp_path / "structured" / "financial_accounts" / "005930"
    folder.mkdir(parents=True)
    records = [
        {
            "stock_code": "005930",
            "fiscal_year": 2025,
            "report_code": "11011",
            "account_name": "기본주당이익",
            "current_amount": "100",
            "financial_statement_division": "OFS",
        },
        {
            "stock_code": "005930",
            "fiscal_year": 2025,
            "report_code": "11011",
            "account_name": "기본주당이익",
            "current_amount": "200",
            "financial_statement_division": "CFS",
        },
        {
            "stock_code": "005930",
            "fiscal_year": 2025,
            "report_code": "11011",
            "account_name": "희석주당이익",
            "current_amount": "190",
            "financial_statement_division": "CFS",
        },
    ]
    folder.joinpath("2025.jsonl").write_text(
        "\n".join(__import__("json").dumps(record, ensure_ascii=False) for record in records),
        encoding="utf-8",
    )
    values = StructuredMetricRepository(tmp_path).lookup("005930", MetricRequest("eps", None))
    assert [(value.metric_name, value.value, value.basis) for value in values] == [
        ("basic_eps", "200", "CFS"),
        ("diluted_eps", "190", "CFS"),
    ]


def test_structured_repository_reads_build_layout(tmp_path: Path):
    folder = tmp_path / "structured" / "normalized" / "financial_ratios" / "005930"
    folder.mkdir(parents=True)
    folder.joinpath("2025.jsonl").write_text(
        '{"stock_code":"005930","fiscal_year":2025,"report_code":"11011",'
        '"indicator_name":"매출채권회전율","indicator_value":"7.1"}\n',
        encoding="utf-8",
    )
    values = StructuredMetricRepository(tmp_path).lookup(
        "005930", MetricRequest("receivables_turnover", None)
    )
    assert values[0].value == "7.1"


def test_combined_eps_emits_basic_and_diluted_and_supports_followup(tmp_path: Path):
    folder = tmp_path / "structured" / "financial_accounts" / "005930"
    folder.mkdir(parents=True)
    folder.joinpath("2025.jsonl").write_text(
        '{"stock_code":"005930","fiscal_year":2025,"report_code":"11011",'
        '"account_id":"ifrs-full_BasicAndDilutedEarningsLossPerShare",'
        '"account_name":"기본 및 희석 주당이익","current_amount":"123",'
        '"financial_statement_division":"CFS"}\n',
        encoding="utf-8",
    )
    repository = StructuredMetricRepository(tmp_path)
    values = repository.lookup("005930", MetricRequest("eps", None))
    assert [(value.metric_name, value.value) for value in values] == [
        ("basic_eps", "123"),
        ("diluted_eps", "123"),
    ]
    service = ChatService(settings())
    response = service.chat(
        ChatRequest.model_validate(
            {
                "messages": [
                    {"role": "user", "content": "삼성전자 실적을 보자"},
                    {"role": "assistant", "content": "어떤 지표인가요?"},
                    {"role": "user", "content": "EPS는?"},
                ]
            }
        )
    )
    assert response.retrieval_mode == "structured_metric"
    assert response.companies[0].stock_code == "005930"
