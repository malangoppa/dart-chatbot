"""Collection and deterministic normalization of OpenDART financial data."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .dart_client import OpenDartClient, OpenDartError

REPORT_CODES = {"annual": "11011", "q1": "11013", "half": "11012", "q3": "11014"}
REPORT_NAMES = {
    "11011": "사업보고서",
    "11013": "1분기보고서",
    "11012": "반기보고서",
    "11014": "3분기보고서",
}
INDICATOR_CLASSES = ("M210000", "M220000", "M230000", "M240000")


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _jsonl(records: Iterable[dict[str, Any]]) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8")


def normalize_accounts(
    rows: Iterable[dict[str, Any]],
    *,
    company: dict[str, Any],
    fiscal_year: int,
    report_code: str,
    fs_div: str,
) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        receipt = str(row.get("rcept_no", ""))
        normalized.append(
            {
                "corp_code": company["corp_code"],
                "corp_name": company.get("corp_name", company.get("display_name", "")),
                "stock_code": company["stock_code"],
                "fiscal_year": fiscal_year,
                "report_code": report_code,
                "report_name": REPORT_NAMES.get(report_code, report_code),
                "fs_div": str(row.get("fs_div", fs_div)),
                "statement_type": str(row.get("sj_div", "")),
                "account_id": str(row.get("account_id", "")),
                "account_name": str(row.get("account_nm", "")),
                "account_detail": str(row.get("account_detail", "")),
                "current_amount": row.get("thstrm_amount"),
                "current_cumulative_amount": row.get("thstrm_add_amount"),
                "prior_amount": row.get("frmtrm_amount"),
                "prior_cumulative_amount": row.get("frmtrm_add_amount"),
                "two_periods_prior_amount": row.get("bfefrmtrm_amount"),
                "two_periods_prior_cumulative_amount": row.get("bfefrmtrm_add_amount"),
                "currency": str(row.get("currency", "")),
                "receipt_number": receipt,
                "source_url": (
                    f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}" if receipt else None
                ),
            }
        )
    return normalized


def normalize_ratios(
    rows: Iterable[dict[str, Any]],
    *,
    company: dict[str, Any],
    fiscal_year: int,
    report_code: str,
    indicator_class: str,
) -> list[dict[str, Any]]:
    return [
        {
            "corp_code": company["corp_code"],
            "corp_name": company.get("corp_name", company.get("display_name", "")),
            "stock_code": company["stock_code"],
            "fiscal_year": fiscal_year,
            "report_code": report_code,
            "indicator_class": indicator_class,
            "indicator_code": str(row.get("idx_code", "")),
            "indicator_name": str(row.get("idx_nm", "")),
            "indicator_value": row.get("idx_val"),
            "settlement_date": str(row.get("stlm_dt", "")),
            "receipt_number": str(row.get("rcept_no", "")) or None,
            "source_reference": "fnlttSinglIndx.json",
        }
        for row in rows
    ]


def crawl_structured_for_company(
    client: OpenDartClient,
    company: dict[str, Any],
    year: int,
    output_dir: Path,
    *,
    report_codes: Iterable[str] = ("11011", "11013", "11012", "11014"),
    force: bool = False,
) -> dict[str, int]:
    """Fetch raw and normalized records; unavailable combinations are not fabricated."""
    counts = {"accounts": 0, "ratios": 0, "unavailable": 0}
    stock = str(company["stock_code"])
    for report_code in report_codes:
        account_records: list[dict[str, Any]] = []
        for fs_div in ("CFS", "OFS"):
            raw_path = (
                output_dir
                / "raw"
                / "financial_accounts"
                / stock
                / f"{year}_{report_code}_{fs_div}.json"
            )
            try:
                if raw_path.exists() and not force:
                    payload = json.loads(raw_path.read_text("utf-8"))
                else:
                    payload = client.get_json(
                        "fnlttSinglAcntAll.json",
                        corp_code=company["corp_code"],
                        bsns_year=str(year),
                        reprt_code=report_code,
                        fs_div=fs_div,
                    )
                    _write_atomic(
                        raw_path, json.dumps(payload, ensure_ascii=False, indent=2).encode()
                    )
                account_records.extend(
                    normalize_accounts(
                        payload.get("list", []),
                        company=company,
                        fiscal_year=year,
                        report_code=report_code,
                        fs_div=fs_div,
                    )
                )
            except OpenDartError as exc:
                # 013 means no data; preserve that as an explicit unavailable count.
                if exc.status == "013":
                    counts["unavailable"] += 1
                    continue
                raise
        norm_accounts = (
            output_dir / "normalized" / "financial_accounts" / stock / f"{year}_{report_code}.jsonl"
        )
        _write_atomic(norm_accounts, _jsonl(account_records))
        counts["accounts"] += len(account_records)

        ratio_records: list[dict[str, Any]] = []
        for indicator_class in INDICATOR_CLASSES:
            raw_path = (
                output_dir
                / "raw"
                / "financial_ratios"
                / stock
                / f"{year}_{report_code}_{indicator_class}.json"
            )
            try:
                if raw_path.exists() and not force:
                    payload = json.loads(raw_path.read_text("utf-8"))
                else:
                    payload = client.get_json(
                        "fnlttSinglIndx.json",
                        corp_code=company["corp_code"],
                        bsns_year=str(year),
                        reprt_code=report_code,
                        idx_cl_code=indicator_class,
                    )
                    _write_atomic(
                        raw_path, json.dumps(payload, ensure_ascii=False, indent=2).encode()
                    )
                ratio_records.extend(
                    normalize_ratios(
                        payload.get("list", []),
                        company=company,
                        fiscal_year=year,
                        report_code=report_code,
                        indicator_class=indicator_class,
                    )
                )
            except OpenDartError as exc:
                if exc.status == "013":
                    counts["unavailable"] += 1
                    continue
                raise
        norm_ratios = (
            output_dir / "normalized" / "financial_ratios" / stock / f"{year}_{report_code}.jsonl"
        )
        _write_atomic(norm_ratios, _jsonl(ratio_records))
        counts["ratios"] += len(ratio_records)
    return counts


def load_jsonl_files(directory: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not directory.exists():
        return records
    for path in sorted(directory.glob("*.jsonl")):
        for line_number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"{path}:{line_number}: JSON 객체가 아닙니다.")
                records.append(value)
    return records
