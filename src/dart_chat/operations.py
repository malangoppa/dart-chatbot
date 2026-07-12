"""Small orchestration helpers shared by CLI commands."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from .chunking import make_chunks
from .embeddings import build_company_index
from .parsing import parse_filing_documents


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", "utf-8")
    temporary.replace(path)


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), "utf-8"
    )
    temporary.replace(path)


def select_companies(
    companies: Sequence[dict[str, Any]], filters: Sequence[str] | None, limit: int | None
) -> list[dict[str, Any]]:
    selected = list(companies)
    if filters:
        needles = {item.casefold() for item in filters}
        selected = [
            company
            for company in selected
            if str(company.get("stock_code")) in needles
            or str(company.get("display_name", company.get("name", ""))).casefold() in needles
        ]
        missing = needles - {
            value
            for company in selected
            for value in (
                str(company.get("stock_code")),
                str(company.get("display_name", company.get("name", ""))).casefold(),
            )
        }
        if missing:
            raise ValueError(f"지원 회사에서 찾을 수 없습니다: {', '.join(sorted(missing))}")
    return selected[:limit] if limit else selected


def parse_build_data(
    build_data_dir: Path,
    filings: Sequence[dict[str, Any]],
    *,
    chunk_size: int,
    overlap: int,
) -> dict[str, Any]:
    by_company: dict[str, list[dict[str, Any]]] = {}
    failures: list[dict[str, Any]] = []
    for filing in filings:
        if filing.get("download_status") != "success":
            continue
        documents, parse_failures = parse_filing_documents(filing)
        failures.extend(
            {"receipt_number": filing["receipt_number"], **failure} for failure in parse_failures
        )
        inventory_path = Path(filing["extracted_directory"]).parent / "files.jsonl"
        inventory = read_jsonl(inventory_path)
        successful_paths = {document["source_relative_path"] for document in documents}
        failure_by_path = {
            failure["relative_path"]: failure["reason"] for failure in parse_failures
        }
        for record in inventory:
            relative = record.get("relative_path")
            if not record.get("eligible_for_rag"):
                record["parse_status"] = "skipped"
            elif relative in successful_paths:
                record["parse_status"] = "success"
                record["parse_error"] = None
            else:
                record["parse_status"] = "failed"
                record["parse_error"] = failure_by_path.get(relative, "not_parsed")
        write_jsonl(inventory_path, inventory)
        for document in documents:
            metadata = {
                key: filing.get(key)
                for key in (
                    "corp_name",
                    "stock_code",
                    "corp_code",
                    "receipt_number",
                    "report_name",
                    "report_detail_type",
                    "fiscal_year",
                    "fiscal_period",
                    "receipt_date",
                    "dart_url",
                )
            }
            metadata.update(
                source_filename=document["source_filename"],
                source_relative_path=document["source_relative_path"],
            )
            chunks = make_chunks(document["text"], metadata, chunk_size=chunk_size, overlap=overlap)
            by_company.setdefault(str(filing["stock_code"]), []).extend(chunks)
    for stock_code, chunks in by_company.items():
        write_jsonl(build_data_dir / "processed" / stock_code / "chunks.jsonl", chunks)
    write_jsonl(build_data_dir / "logs" / "parse_failures.jsonl", failures)
    return {
        "companies": len(by_company),
        "chunks": sum(len(chunks) for chunks in by_company.values()),
        "failures": len(failures),
    }


def enrich_structured_metadata(build_data_dir: Path) -> int:
    """Join normalized records to the local filing catalog without a database."""
    report_categories = {
        "11011": ("annual", "12"),
        "11012": ("half", "06"),
        "11013": ("quarter", "03"),
        "11014": ("quarter", "09"),
    }
    filings = read_jsonl(build_data_dir / "catalog" / "filings.jsonl")
    by_key = {}
    by_receipt = {}
    for filing in filings:
        by_receipt[str(filing.get("receipt_number"))] = filing
        for report_code, (category, month) in report_categories.items():
            if (
                filing.get("report_category") == category
                and str(filing.get("fiscal_period", "")).endswith(f".{month}")
            ):
                by_key[
                    (
                        str(filing.get("stock_code")),
                        int(filing.get("fiscal_year")),
                        report_code,
                    )
                ] = filing
    updated = 0
    normalized = build_data_dir / "structured" / "normalized"
    for path in normalized.rglob("*.jsonl"):
        records = read_jsonl(path)
        changed = False
        for record in records:
            receipt = str(record.get("receipt_number") or "")
            filing = by_receipt.get(receipt)
            if filing is None:
                filing = by_key.get(
                    (
                        str(record.get("stock_code")),
                        int(record.get("fiscal_year")),
                        str(record.get("report_code")),
                    )
                )
            if filing:
                record["report_name"] = filing.get("report_name")
                record["receipt_number"] = filing.get("receipt_number")
                record["receipt_date"] = filing.get("receipt_date")
                record["source_url"] = filing.get("dart_url")
                changed = True
                updated += 1
        if changed:
            write_jsonl(path, records)
    return updated


def validate_eps_raw_normalized(
    build_data_dir: Path, stock_codes: Sequence[str], fiscal_year: int = 2025
) -> list[dict[str, Any]]:
    """Prove normalized annual CFS EPS values are unchanged from raw OpenDART."""
    checks: list[dict[str, Any]] = []
    for stock_code in stock_codes:
        normalized_path = (
            build_data_dir
            / "structured"
            / "normalized"
            / "financial_accounts"
            / stock_code
            / f"{fiscal_year}_11011.jsonl"
        )
        raw_path = (
            build_data_dir
            / "structured"
            / "raw"
            / "financial_accounts"
            / stock_code
            / f"{fiscal_year}_11011_CFS.json"
        )
        normalized = [
            record
            for record in read_jsonl(normalized_path)
            if record.get("fs_div") == "CFS" and "주당" in str(record.get("account_name", ""))
        ]
        raw = read_json(raw_path).get("list", []) if raw_path.is_file() else []
        for record in normalized:
            matched = any(
                item.get("account_id") == record.get("account_id")
                and item.get("account_nm") == record.get("account_name")
                and str(item.get("thstrm_amount")) == str(record.get("current_amount"))
                for item in raw
            )
            checks.append(
                {
                    "stock_code": stock_code,
                    "fiscal_year": fiscal_year,
                    "account_id": record.get("account_id"),
                    "account_name": record.get("account_name"),
                    "value": record.get("current_amount"),
                    "matches_raw": matched,
                }
            )
    if not checks or not all(check["matches_raw"] for check in checks):
        raise ValueError("EPS 원본/정규화 값 일치 검증에 실패했습니다.")
    return checks


class DeterministicFixtureEmbedder:
    """Offline-only stable embedder; never used for a live E5 index."""

    dimension = 384

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        rows = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            for index, value in enumerate(text.encode("utf-8")):
                rows[row, (digest[index % len(digest)] + index) % self.dimension] += value + 1
            if not rows[row].any():
                rows[row, 0] = 1
        return rows


def build_fixture_data(build_data_dir: Path, companies_config: Path) -> dict[str, Any]:
    """Create tiny, explicitly fake Samsung/SK data for offline validation."""
    companies = read_json(companies_config)
    resolved = []
    corp_codes = {"005930": "00126380", "000660": "00164779"}
    for company in companies:
        resolved.append(
            {
                "display_name": company["name"],
                "corp_name": company["name"],
                "corp_code": corp_codes.get(company["stock_code"], f"F{company['stock_code']}"),
                "stock_code": company["stock_code"],
                "modify_date": "fixture",
                "aliases": company["aliases"],
            }
        )
    write_json(build_data_dir / "catalog" / "companies_resolved.json", resolved)
    filings: list[dict[str, Any]] = []
    fixture_texts = {
        "005930": (
            "삼성전자는 2025년 사업보고서에서 반도체 연구개발 투자를 "
            "지속했다고 공시했습니다."
        ),
        "000660": "SK하이닉스는 2025년 사업보고서에서 메모리 연구개발 역량 강화를 공시했습니다.",
    }
    for index, (stock_code, text) in enumerate(fixture_texts.items(), 1):
        company = next(item for item in resolved if item["stock_code"] == stock_code)
        receipt = f"202603{index:02d}000001"
        filing = {
            "corp_code": company["corp_code"],
            "corp_name": company["corp_name"],
            "stock_code": stock_code,
            "receipt_number": receipt,
            "report_name": "사업보고서 (2025.12) [MOCK]",
            "report_detail_type": "A001",
            "report_category": "annual",
            "fiscal_year": 2025,
            "fiscal_period": "2025.12",
            "receipt_date": "20260331",
            "filer_name": company["corp_name"],
            "remarks": "MOCK FIXTURE",
            "dart_url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}",
            "download_status": "fixture",
        }
        filings.append(filing)
        chunks = make_chunks(
            text,
            {
                **{key: filing.get(key) for key in filing},
                "source_filename": "fixture.txt",
                "source_relative_path": "fixture.txt",
            },
        )
        processed = build_data_dir / "processed" / stock_code / "chunks.jsonl"
        write_jsonl(processed, chunks)
        build_company_index(
            chunks,
            build_data_dir / "indexes" / stock_code,
            DeterministicFixtureEmbedder(),
            embedding_model="fixture-deterministic-384",
        )
        account = {
            "corp_code": company["corp_code"],
            "corp_name": company["corp_name"],
            "stock_code": stock_code,
            "fiscal_year": 2025,
            "report_code": "11011",
            "report_name": "사업보고서 (2025.12) [MOCK]",
            "fs_div": "CFS",
            "statement_type": "포괄손익계산서",
            "account_id": "ifrs-full_BasicEarningsLossPerShare",
            "account_name": "기본주당이익",
            "current_amount": "6050" if stock_code == "005930" else "7340",
            "currency": "원/주",
            "receipt_number": receipt,
            "source_url": filing["dart_url"],
        }
        write_jsonl(
            build_data_dir
            / "structured"
            / "normalized"
            / "financial_accounts"
            / stock_code
            / "2025_11011.jsonl",
            [account],
        )
        ratio_records = []
        if stock_code == "005930":
            ratio_records.append(
                {
                    "corp_code": company["corp_code"],
                    "corp_name": company["corp_name"],
                    "stock_code": stock_code,
                    "fiscal_year": 2025,
                    "report_code": "11011",
                    "report_name": "사업보고서 (2025.12) [MOCK]",
                    "indicator_class": "M240000",
                    "indicator_code": "fixture",
                    "indicator_name": "매출채권회전율",
                    "indicator_value": "7.5회",
                    "settlement_date": "2025-12-31",
                    "receipt_number": receipt,
                }
            )
        write_jsonl(
            build_data_dir
            / "structured"
            / "normalized"
            / "financial_ratios"
            / stock_code
            / "2025_11011.jsonl",
            ratio_records,
        )
    # Runtime verification requires one portable index per supported company.
    # Only Samsung/SK contain answer fixtures; the remaining tiny indexes make
    # catalog/index compatibility testable without pretending to contain DART facts.
    for company in resolved:
        stock_code = company["stock_code"]
        if stock_code in fixture_texts:
            continue
        chunks = make_chunks(
            f"{company['display_name']} mock 인덱스 자리표시자이며 실제 공시 사실이 아닙니다.",
            {
                "corp_name": company["corp_name"],
                "stock_code": stock_code,
                "corp_code": company["corp_code"],
                "receipt_number": None,
                "report_name": "MOCK PLACEHOLDER",
                "report_detail_type": None,
                "fiscal_year": None,
                "fiscal_period": None,
                "receipt_date": None,
                "source_filename": "fixture.txt",
                "source_relative_path": "fixture.txt",
                "dart_url": None,
            },
        )
        build_company_index(
            chunks,
            build_data_dir / "indexes" / stock_code,
            DeterministicFixtureEmbedder(),
            embedding_model="fixture-deterministic-384",
        )
    write_jsonl(build_data_dir / "catalog" / "filings.jsonl", filings)
    return {"fixture": True, "companies": 2, "catalog_companies": len(resolved)}


def disk_usage_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def storage_preflight(build_data_dir: Path, minimum_free_gb: float = 250) -> dict[str, Any]:
    usage = shutil.disk_usage(build_data_dir.parent.resolve())
    existing = disk_usage_bytes(build_data_dir)
    pilot = sum(
        disk_usage_bytes(build_data_dir / category / code)
        for category in ("raw", "processed", "structured", "indexes")
        for code in ("005930", "000660")
    )
    live_pilot = sum(
        disk_usage_bytes(build_data_dir / "raw" / code) for code in ("005930", "000660")
    )
    multiplier = 1.6
    estimate = int((pilot / 2 * 49 * 3 if live_pilot else 0) * multiplier)
    gib = 1024**3
    return {
        "total_gb": round(usage.total / gib, 2),
        "free_gb": round(usage.free / gib, 2),
        "existing_data_gb": round(existing / gib, 3),
        "pilot_data_gb": round(pilot / gib, 3),
        "estimated_full_collection_gb": round(estimate / gib, 2) if live_pilot else None,
        "safety_multiplier": multiplier,
        "minimum_recommended_free_gb": minimum_free_gb,
        "preferred_development_capacity_gb": 500,
        "enough_for_full_crawl": bool(
            live_pilot and usage.free >= max(minimum_free_gb * gib, estimate)
        ),
        "message": (
            "파일럿 실측값이 없어 전체 수집을 시작할 수 없습니다. "
            "먼저 2개 회사 파일럿을 실행하세요."
            if not live_pilot
            else "전체 수집을 진행할 수 있습니다."
            if usage.free >= max(minimum_free_gb * gib, estimate)
            else "안전 여유 공간이 부족하므로 전체 수집을 시작하지 마세요."
        ),
    }
