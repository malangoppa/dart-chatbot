from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from dart_chat.runtime_packaging import package_runtime_data
from dart_chat.validation import validate_runtime_data


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _make_build_data(root: Path) -> None:
    companies = [
        {"display_name": "삼성전자", "stock_code": "005930", "corp_code": "00126380"},
        {"display_name": "SK하이닉스", "stock_code": "000660", "corp_code": "00164779"},
    ]
    _write_json(root / "catalog/companies_resolved.json", companies)
    (root / "catalog/filings.jsonl").write_text("", encoding="utf-8")
    for kind in ("financial_accounts", "financial_ratios"):
        path = root / "structured/normalized" / kind / "fixture.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"stock_code": "005930"}) + "\n", encoding="utf-8")
    for company in companies:
        code = company["stock_code"]
        index = root / "indexes" / code
        index.mkdir(parents=True)
        np.save(index / "embeddings.npy", np.array([[1.0, 0.0, 0.0]], dtype=np.float32))
        (index / "chunks.jsonl").write_text(
            json.dumps({"chunk_id": f"{code}-1", "stock_code": code, "text": "공시"}) + "\n",
            encoding="utf-8",
        )
        _write_json(
            index / "index_manifest.json",
            {
                "format_version": 1,
                "dataset_version": "dart-2023-2025-v1",
                "embedding_model": "fake",
                "embedding_model_revision": "fixture-v1",
                "embedding_dimension": 3,
                "embedding_dtype": "float32",
                "embedding_normalized": True,
                "query_prefix": "query: ",
                "passage_prefix": "passage: ",
                "chunk_size_chars": 1800,
                "chunk_overlap_chars": 250,
                "chunk_count": 1,
                "build_timestamp": datetime.now(UTC).isoformat(),
            },
        )
    raw = root / "raw/005930/receipt/original.zip"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"not copied")
    (root / "indexes/005930/debug.log").write_text("not copied", encoding="utf-8")


def test_package_allowlist_and_verify(tmp_path: Path) -> None:
    build = tmp_path / "data"
    _make_build_data(build)
    result = package_runtime_data(
        build,
        tmp_path / "releases",
        expected_company_count=2,
        create_archive=True,
    )
    runtime = Path(result.runtime_data_dir)
    assert result.validation_ok
    assert Path(result.archive_path or "").is_file()
    assert Path(result.release_dir).stat().st_mode & 0o777 == 0o755
    assert all(
        "  runtime-data/" in line
        for line in (Path(result.release_dir) / "checksums.sha256").read_text().splitlines()
    )
    assert not list(runtime.rglob("*.zip"))
    assert not list(runtime.rglob("*.log"))
    report = validate_runtime_data(
        runtime,
        expected_company_count=2,
        expected_embedding_model="fake",
        expected_embedding_revision="fixture-v1",
        expected_embedding_dimension=3,
    )
    assert report.valid, report.errors
    assert report.index_count == 2
    assert report.chunk_count == 2
    assert runtime.stat().st_mode & 0o777 == 0o755
    assert all(path.stat().st_mode & 0o444 for path in runtime.rglob("*") if path.is_file())


def test_runtime_corruption_and_model_mismatch_are_actionable(tmp_path: Path) -> None:
    build = tmp_path / "data"
    _make_build_data(build)
    result = package_runtime_data(build, tmp_path / "releases", expected_company_count=2)
    runtime = Path(result.runtime_data_dir)
    chunks = runtime / "indexes/005930/chunks.jsonl"
    chunks.write_text(chunks.read_text(encoding="utf-8") + "{}\n", encoding="utf-8")
    report = validate_runtime_data(
        runtime,
        expected_company_count=2,
        expected_embedding_model="wrong-model",
    )
    assert not report.valid
    assert any("체크섬" in error for error in report.errors)
    assert any("실행 모델" in error for error in report.errors)
    assert any("임베딩 행" in error for error in report.errors)


def test_runtime_rejects_cross_company_chunks(tmp_path: Path) -> None:
    build = tmp_path / "data"
    _make_build_data(build)
    result = package_runtime_data(build, tmp_path / "releases", expected_company_count=2)
    runtime = Path(result.runtime_data_dir)
    chunks = runtime / "indexes/005930/chunks.jsonl"
    record = json.loads(chunks.read_text(encoding="utf-8"))
    record["stock_code"] = "000660"
    chunks.write_text(json.dumps(record) + "\n", encoding="utf-8")
    report = validate_runtime_data(runtime, expected_company_count=2)
    assert any("다른 회사 stock_code" in error for error in report.errors)
