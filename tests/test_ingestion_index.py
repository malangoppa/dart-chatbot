from __future__ import annotations

import json
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest

from dart_chat.chunking import make_chunks, split_text
from dart_chat.dart_client import OpenDartClient
from dart_chat.embeddings import build_company_index
from dart_chat.ingestion import (
    is_target_period,
    parse_report_period,
    resolve_companies,
    safe_extract_zip,
    select_filings,
)
from dart_chat.parsing import extract_text
from dart_chat.vector_store import IndexValidationError, LazyVectorStore, load_and_validate_index


class FakeEmbedder:
    dimension = 3

    def encode(self, texts):
        rows = []
        for text in texts:
            if "연구개발" in text:
                rows.append([1.0, 0.0, 0.0])
            elif "매출" in text:
                rows.append([0.0, 1.0, 0.0])
            else:
                rows.append([0.0, 0.0, 1.0])
        return np.asarray(rows, dtype=np.float32)


def _zip(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)


def test_reporting_period_keeps_both_quarters_and_uses_reporting_year():
    assert is_target_period(parse_report_period("분기보고서 (2025.03)"), {2025})
    assert is_target_period(parse_report_period("분기보고서 (2025.09)"), {2025})
    assert parse_report_period("사업보고서 (2025.12)").fiscal_year == 2025
    assert not is_target_period(parse_report_period("분기보고서 (2025.06)"), {2025})


def test_filing_selection_deduplicates_and_records_unparsed():
    base = {
        "corp_code": "00126380",
        "corp_name": "삼성전자",
        "stock_code": "005930",
        "rcept_no": "20260301000001",
        "rcept_dt": "20260301",
    }
    selected, unparsed = select_filings(
        [
            {**base, "report_nm": "사업보고서 (2025.12)"},
            {**base, "report_nm": "사업보고서 (2025.12)"},
            {**base, "rcept_no": "20260301000002", "report_nm": "정정 공시"},
        ],
        "A001",
        {2025},
    )
    assert len(selected) == 1
    assert selected[0]["fiscal_year"] == 2025
    assert len(unparsed) == 1


def test_filing_selection_never_mislabels_another_report_category():
    row = {
        "corp_code": "00126380",
        "corp_name": "삼성전자",
        "stock_code": "005930",
        "rcept_no": "20260301000001",
        "rcept_dt": "20260301",
        "report_nm": "사업보고서 (2025.12)",
    }
    assert select_filings([row], "A003", {2025})[0] == []
    selected, _ = select_filings([row], "A001", {2025})
    assert selected[0]["report_detail_type"] == "A001"


def test_company_resolution_accepts_official_name_alias_but_never_substitutes():
    configured = [
        {"name": "현대차", "stock_code": "005380", "aliases": ["현대차", "현대자동차"]}
    ]
    mapping = {
        "005380": {
            "corp_code": "00164742",
            "corp_name": "현대자동차",
            "stock_code": "005380",
            "modify_date": "20260712",
        }
    }
    resolved, problems = resolve_companies(configured, mapping)
    assert not problems
    assert resolved[0]["display_name"] == "현대차"
    assert resolved[0]["corp_name"] == "현대자동차"


def test_list_filings_uses_final_report_parameters_and_pagination():
    seen = []

    def handler(request: httpx.Request):
        seen.append(dict(request.url.params))
        page = int(request.url.params["page_no"])
        return httpx.Response(
            200,
            json={"status": "000", "total_page": 2, "list": [{"page": page}]},
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http:
        client = OpenDartClient(
            "secret", client=http, sleep=lambda _: None, request_delay_seconds=0
        )
        assert [
            x["page"] for x in client.iter_filings("00126380", "A003", end_date="20260712")
        ] == [1, 2]
    assert all(row["last_reprt_at"] == "Y" and row["pblntf_ty"] == "A" for row in seen)
    assert all(row["pblntf_detail_ty"] == "A003" for row in seen)
    assert all("crtfc_key" in row for row in seen)


def test_safe_zip_extracts_nested_files_and_rejects_traversal(tmp_path):
    good = tmp_path / "good.zip"
    _zip(good, {"nested/보고서.xml": b"<doc>ok</doc>", "image.png": b"png"})
    records = safe_extract_zip(good, tmp_path / "out")
    assert (tmp_path / "out/nested/보고서.xml").exists()
    assert [r["eligible_for_rag"] for r in records] == [True, False]
    bad = tmp_path / "bad.zip"
    _zip(bad, {"../escape.txt": b"bad"})
    with pytest.raises(RuntimeError, match="경로 이동"):
        safe_extract_zip(bad, tmp_path / "bad-out")
    assert not (tmp_path / "escape.txt").exists()


def test_korean_html_and_cp949_txt_extraction(tmp_path):
    html = tmp_path / "a.html"
    html.write_bytes(
        "<h1>연구개발</h1><script>비밀</script><table><tr><td>투자액</td><td>100</td></tr></table>".encode()
    )
    text = extract_text(html)
    assert "연구개발" in text and "투자액" in text and "비밀" not in text
    txt = tmp_path / "a.txt"
    txt.write_bytes("삼성전자 공시 내용".encode("cp949"))
    assert "삼성전자" in extract_text(txt)


def test_chunking_overlap_and_deterministic_ids():
    text = "가" * 80 + "\n\n" + "나" * 80 + "\n\n" + "다" * 80
    parts = split_text(text, chunk_size=120, overlap=20)
    assert len(parts) >= 2
    metadata = {
        "stock_code": "005930",
        "receipt_number": "20250101000001",
        "source_relative_path": "a.xml",
    }
    assert make_chunks(text, metadata, chunk_size=120, overlap=20) == make_chunks(
        text, metadata, chunk_size=120, overlap=20
    )


def _build(root: Path, code: str, text: str):
    chunk = {
        "chunk_id": f"{code}-1",
        "text": text,
        "stock_code": code,
        "corp_name": code,
    }
    build_company_index([chunk], root / code, FakeEmbedder(), embedding_model="fake")


def test_portable_index_validation_lazy_cache_and_multicompany_retrieval(tmp_path):
    _build(tmp_path, "005930", "연구개발 투자")
    _build(tmp_path, "000660", "연구개발 확대")
    loaded = load_and_validate_index(
        tmp_path / "005930", expected_model="fake", expected_dimension=3
    )
    assert loaded.embeddings.dtype == np.float32
    store = LazyVectorStore(tmp_path, FakeEmbedder(), embedding_model="fake", cache_size=1)
    hits = store.search("연구개발 비교", ["005930", "000660"], top_k_per_company=1)
    assert {hit["stock_code"] for hit in hits} == {"005930", "000660"}
    assert list(store._cache) == ["000660"]


def test_index_row_mismatch_is_actionable(tmp_path):
    _build(tmp_path, "005930", "매출")
    path = tmp_path / "005930/chunks.jsonl"
    path.write_text(path.read_text("utf-8") + json.dumps({"chunk_id": "extra"}) + "\n", "utf-8")
    with pytest.raises(IndexValidationError, match="일치하지 않습니다"):
        load_and_validate_index(tmp_path / "005930")
