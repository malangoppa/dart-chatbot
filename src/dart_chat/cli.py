"""Operational command line interface for build and runtime workflows."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

from .config import Settings, get_settings


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _client(settings: Settings):
    from .dart_client import OpenDartClient

    if not settings.dart_api_key:
        raise RuntimeError(
            "DART_API_KEY가 설정되지 않았습니다. 환경 변수로 설정한 뒤 다시 실행하세요."
        )
    return OpenDartClient(
        settings.dart_api_key,
        timeout_seconds=settings.dart_request_timeout_seconds,
        max_retries=settings.dart_max_retries,
        request_delay_seconds=settings.dart_request_delay_seconds,
    )


def _configured_catalog() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "companies.json"


def _resolved(settings: Settings) -> list[dict[str, Any]]:
    from .operations import read_json

    path = settings.build_data_dir / "catalog" / "companies_resolved.json"
    if not path.exists():
        raise RuntimeError("회사 코드가 해석되지 않았습니다. resolve-companies를 먼저 실행하세요.")
    return read_json(path)


def cmd_resolve(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .ingestion import cache_corp_codes, resolve_companies
    from .operations import read_json, select_companies, write_json

    configured = select_companies(read_json(_configured_catalog()), args.company, args.limit)
    if args.dry_run:
        return {"dry_run": True, "companies": len(configured)}
    with _client(settings) as client:
        mapping = cache_corp_codes(client, settings.build_data_dir / "catalog", force=args.force)
    resolved, problems = resolve_companies(configured, mapping)
    write_json(settings.build_data_dir / "catalog" / "companies_resolved.json", resolved)
    write_json(settings.build_data_dir / "catalog" / "company_resolution_problems.json", problems)
    return {"resolved": len(resolved), "problems": problems}


def cmd_crawl(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .ingestion import collect_filing_catalog, download_filing
    from .operations import read_jsonl, select_companies, write_json, write_jsonl

    companies = select_companies(_resolved(settings), args.company, args.limit)
    years = set(args.year or [2023, 2024, 2025])
    if args.dry_run:
        return {"dry_run": True, "companies": len(companies), "years": sorted(years)}
    with _client(settings) as client:
        filings, unparsed = collect_filing_catalog(client, companies, years=years)
        completed = []
        failures = []
        for filing in filings:
            try:
                completed.append(
                    download_filing(client, filing, settings.build_data_dir, force=args.force)
                )
            except Exception as exc:
                failures.append(
                    {
                        "receipt_number": filing.get("receipt_number"),
                        "stock_code": filing.get("stock_code"),
                        "corp_name": filing.get("corp_name"),
                        "report_name": filing.get("report_name"),
                        "fiscal_year": filing.get("fiscal_year"),
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    }
                )
    catalog_path = settings.build_data_dir / "catalog" / "filings.jsonl"
    existing = {
        item["receipt_number"]: item
        for item in read_jsonl(catalog_path)
        if item.get("receipt_number")
    }
    existing.update({item["receipt_number"]: item for item in completed})
    write_jsonl(catalog_path, sorted(existing.values(), key=lambda item: item["receipt_number"]))
    unparsed_path = settings.build_data_dir / "catalog" / "unparsed_report_names.jsonl"
    existing_unparsed = {
        (item.get("rcept_no"), item.get("report_nm")): item for item in read_jsonl(unparsed_path)
    }
    existing_unparsed.update(
        {(item.get("rcept_no"), item.get("report_nm")): item for item in unparsed}
    )
    write_jsonl(unparsed_path, existing_unparsed.values())
    summary = {
        "selected": len(filings),
        "downloaded_or_resumed": len(completed),
        "failures": failures,
        "unparsed_report_names": len(unparsed),
    }
    write_json(Path("artifacts/crawl_summary.json"), summary)
    return summary


def cmd_crawl_structured(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .operations import enrich_structured_metadata, select_companies
    from .structured_finance import crawl_structured_for_company

    companies = select_companies(_resolved(settings), args.company, args.limit)
    years = args.year or [2023, 2024, 2025]
    if args.dry_run:
        return {"dry_run": True, "companies": len(companies), "years": years}
    total = {"accounts": 0, "ratios": 0, "unavailable": 0}
    with _client(settings) as client:
        for company in companies:
            for year in years:
                counts = crawl_structured_for_company(
                    client,
                    company,
                    year,
                    settings.build_data_dir / "structured",
                    force=args.force,
                )
                for key, value in counts.items():
                    total[key] += value
    enriched = enrich_structured_metadata(settings.build_data_dir)
    return {"companies": len(companies), "years": years, "metadata_enriched": enriched, **total}


def cmd_parse(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .operations import parse_build_data, read_jsonl

    filings = read_jsonl(settings.build_data_dir / "catalog" / "filings.jsonl")
    if args.company:
        needles = set(args.company)
        filings = [
            filing
            for filing in filings
            if filing.get("stock_code") in needles or filing.get("corp_name") in needles
        ]
    if args.year:
        filings = [filing for filing in filings if filing.get("fiscal_year") in args.year]
    if args.limit:
        filings = filings[: args.limit]
    if args.dry_run:
        return {"dry_run": True, "filings": len(filings)}
    return parse_build_data(
        settings.build_data_dir,
        filings,
        chunk_size=settings.chunk_size_chars,
        overlap=settings.chunk_overlap_chars,
    )


def cmd_build_index(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .embeddings import SentenceTransformerEmbedder, build_company_index
    from .operations import read_jsonl

    processed = settings.build_data_dir / "processed"
    directories = (
        sorted(path for path in processed.iterdir() if path.is_dir()) if processed.exists() else []
    )
    if args.company:
        directories = [path for path in directories if path.name in set(args.company)]
    if args.limit:
        directories = directories[: args.limit]
    if args.dry_run:
        return {"dry_run": True, "companies": [path.name for path in directories]}
    if not directories:
        raise RuntimeError("인덱싱할 처리 청크가 없습니다. parse를 먼저 실행하세요.")
    embedder = SentenceTransformerEmbedder(
        settings.embedding_model,
        revision=settings.embedding_model_revision,
        device=settings.embedding_device,
        batch_size=settings.embedding_batch_size,
        cache_folder=str(settings.model_cache_dir),
    )
    manifests = {}
    for directory in directories:
        chunks = read_jsonl(directory / "chunks.jsonl")
        manifests[directory.name] = build_company_index(
            chunks,
            settings.build_data_dir / "indexes" / directory.name,
            embedder,
            dataset_version=settings.dataset_version,
            embedding_model=settings.embedding_model,
            embedding_model_revision=settings.embedding_model_revision or "",
            chunk_size_chars=settings.chunk_size_chars,
            chunk_overlap_chars=settings.chunk_overlap_chars,
        )
    return {"companies": len(manifests), "manifests": manifests}


def cmd_bootstrap(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    stages = {}
    stages["resolve_companies"] = cmd_resolve(args, settings)
    stages["crawl"] = cmd_crawl(args, settings)
    stages["crawl_structured"] = cmd_crawl_structured(args, settings)
    stages["parse"] = cmd_parse(args, settings)
    stages["build_index"] = cmd_build_index(args, settings)
    return stages


def cmd_status(_: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .operations import disk_usage_bytes, read_json, read_jsonl

    resolved_path = settings.build_data_dir / "catalog" / "companies_resolved.json"
    filings_path = settings.build_data_dir / "catalog" / "filings.jsonl"
    indexes = settings.build_data_dir / "indexes"
    return {
        "build_data_dir": str(settings.build_data_dir),
        "size_bytes": disk_usage_bytes(settings.build_data_dir),
        "resolved_companies": len(read_json(resolved_path)) if resolved_path.exists() else 0,
        "filings": len(read_jsonl(filings_path)),
        "indexes": len([path for path in indexes.iterdir() if path.is_dir()])
        if indexes.exists()
        else 0,
    }


def cmd_build_fixtures(_: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .operations import build_fixture_data

    return build_fixture_data(settings.build_data_dir, _configured_catalog())


def cmd_storage(_: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .operations import storage_preflight

    return storage_preflight(settings.build_data_dir, settings.min_full_crawl_free_gb)


def cmd_prefetch(_: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .embeddings import SentenceTransformerEmbedder

    model = SentenceTransformerEmbedder(
        settings.embedding_model,
        revision=settings.embedding_model_revision,
        device="cpu",
        cache_folder=str(settings.model_cache_dir),
    )
    return {
        "model": settings.embedding_model,
        "revision": settings.embedding_model_revision,
        "dimension": model.dimension,
        "cache": str(settings.model_cache_dir),
    }


def cmd_package(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .runtime_packaging import package_result_dict, package_runtime_data

    result = package_runtime_data(
        settings.build_data_dir,
        settings.releases_dir,
        dataset_version=settings.dataset_version,
        release_name=args.release_name,
        create_archive=args.archive,
        application_version=settings.app_version,
    )
    value = package_result_dict(result)
    from .operations import write_json

    summary = dict(value)
    for key in ("release_dir", "runtime_data_dir", "archive_path"):
        if summary.get(key):
            with suppress(ValueError):
                summary[key] = str(Path(summary[key]).resolve().relative_to(Path.cwd().resolve()))
    write_json(Path("artifacts/runtime_package_summary.json"), summary)
    return value


def cmd_verify(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    from .validation import validate_runtime_data

    report = validate_runtime_data(
        args.path,
        expected_dataset_version=settings.dataset_version,
        expected_company_count=49,
        expected_embedding_model=args.embedding_model,
        expected_embedding_revision=args.embedding_revision,
        expected_embedding_dimension=args.embedding_dimension,
    )
    if not report.valid:
        raise RuntimeError(" / ".join(report.errors))
    return report.to_dict()


def cmd_eval(_: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    """Run deterministic route checks; real Bedrock calls occur in bedrock mode."""
    from .chat_service import ChatService
    from .companies import CompanyCatalog
    from .metric_resolver import StructuredMetricRepository, detect_metric
    from .models import ChatMessage, ChatRequest
    from .operations import validate_eps_raw_normalized, write_json

    catalog = CompanyCatalog()
    repository = StructuredMetricRepository(
        settings.runtime_data_dir if settings.runtime_data_dir.exists() else settings.build_data_dir
    )
    if settings.app_mode == "bedrock":
        from .bedrock_client import BedrockClient
        from .embeddings import SentenceTransformerEmbedder
        from .vector_store import LazyVectorStore

        embedder = SentenceTransformerEmbedder(
            settings.embedding_model,
            revision=settings.embedding_model_revision,
            device=settings.embedding_device,
            batch_size=settings.embedding_batch_size,
            cache_folder=str(settings.model_cache_dir),
        )
        retriever = LazyVectorStore(
            settings.build_data_dir / "indexes",
            embedder,
            embedding_model=settings.embedding_model,
            embedding_revision=settings.embedding_model_revision or "",
            cache_size=settings.index_cache_size,
        )
        service = ChatService(
            settings,
            catalog=catalog,
            bedrock=BedrockClient(settings),
            metric_repository=repository,
            retriever=retriever,
        )
    else:
        service = ChatService(settings, catalog=catalog, metric_repository=repository)
    questions = [
        "삼성전자의 EPS가 몇이야?",
        "삼성전자의 eps가 몇이야?",
        "삼성전자의 기본주당이익과 희석주당이익을 알려줘.",
        "삼성전자의 매출채권 회전율이 몇이야?",
        "삼성전자와 SK하이닉스의 EPS를 비교해줘.",
        "삼성전자의 주요 사업 위험을 알려줘.",
        "삼성전자와 SK하이닉스의 연구개발 관련 내용을 비교해줘.",
        "유상증자가 뭐야?",
        "영업이익과 순이익의 차이가 뭐야?",
    ]
    results = []
    raw_checks = validate_eps_raw_normalized(settings.build_data_dir, ["005930", "000660"], 2025)
    for question in questions:
        response = service.chat(ChatRequest(messages=[ChatMessage(role="user", content=question)]))
        metric = detect_metric(question)
        if metric:
            if response.retrieval_mode != "structured_metric" or not response.companies:
                raise RuntimeError(f"정형 지표 경로 검증 실패: {question}")
            if metric.fiscal_year is None and response.selected_fiscal_year != 2025:
                raise RuntimeError(f"최신 연도 선택 검증 실패: {question}")
            for company in response.companies:
                values = repository.lookup(company.stock_code, metric)
                if values:
                    if not all(value.value in response.answer for value in values):
                        raise RuntimeError(f"정형 값 답변 일치 검증 실패: {question}")
                    if not response.sources:
                        raise RuntimeError(f"정형 출처 검증 실패: {question}")
                elif "확인할 수 없습니다" not in response.answer:
                    raise RuntimeError(f"누락 지표 abstention 검증 실패: {question}")
        if response.retrieval_mode == "text_rag" and len(response.companies) > 1:
            evidence = {source.stock_code for source in response.sources}
            requested = {company.stock_code for company in response.companies}
            if not requested.issubset(evidence):
                raise RuntimeError(f"다중 회사 근거 기여 검증 실패: {question}")
        results.append(
            {
                "question": question,
                "retrieval_mode": response.retrieval_mode,
                "companies": [company.stock_code for company in response.companies],
                "source_count": len(response.sources),
                "selected_fiscal_year": response.selected_fiscal_year,
                "sources": [source.model_dump() for source in response.sources],
                "cited_source_count": sum(
                    f"[{source.source_id}]" in response.answer for source in response.sources
                )
                if response.retrieval_mode == "text_rag"
                else None,
                "has_source_citations": any(
                    f"[{source.source_id}]" in response.answer for source in response.sources
                )
                if response.retrieval_mode == "text_rag"
                else None,
                "answer": response.answer,
            }
        )
    payload = {
        "app_mode": settings.app_mode,
        "raw_normalized_eps_checks": raw_checks,
        "results": results,
    }
    write_json(Path("artifacts/eval_results.json"), payload)
    return payload


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--company", action="append", help="회사명 또는 종목코드; 반복 가능")
    parser.add_argument("--year", action="append", type=int, choices=[2023, 2024, 2025])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m dart_chat.cli")
    sub = root.add_subparsers(dest="command", required=True)
    commands = {
        "resolve-companies": cmd_resolve,
        "crawl": cmd_crawl,
        "crawl-structured": cmd_crawl_structured,
        "parse": cmd_parse,
        "build-index": cmd_build_index,
        "bootstrap": cmd_bootstrap,
    }
    for name, handler in commands.items():
        item = sub.add_parser(name)
        _common(item)
        item.set_defaults(handler=handler)
    for name, handler in {
        "status": cmd_status,
        "build-fixtures": cmd_build_fixtures,
        "eval-live": cmd_eval,
        "storage-preflight": cmd_storage,
        "prefetch-embedding-model": cmd_prefetch,
    }.items():
        item = sub.add_parser(name)
        item.set_defaults(handler=handler)
    item = sub.add_parser("package-runtime-data")
    item.add_argument("--release-name")
    item.add_argument("--archive", action="store_true")
    item.set_defaults(handler=cmd_package)
    item = sub.add_parser("verify-runtime-data")
    item.add_argument("--path", type=Path, required=True)
    item.add_argument("--embedding-model")
    item.add_argument("--embedding-revision")
    item.add_argument("--embedding-dimension", type=int)
    item.set_defaults(handler=cmd_verify)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        result = args.handler(args, get_settings())
        _print(result)
        return 0
    except KeyboardInterrupt:
        print(
            "중단되었습니다. 완료된 파일은 보존되며 같은 명령으로 재개할 수 있습니다.",
            file=sys.stderr,
        )
        return 130
    except Exception as exc:
        print(f"오류: {exc}", file=sys.stderr)
        if os.getenv("LOG_LEVEL", "INFO").upper() == "DEBUG":
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
