from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EPS_ALIASES = (
    "기본 주당 순이익",
    "희석 주당 순이익",
    "기본주당순이익",
    "희석주당순이익",
    "기본 주당이익",
    "희석 주당이익",
    "기본주당이익",
    "희석주당이익",
    "주당 순이익",
    "주당순이익",
    "주당 이익",
    "주당이익",
    "eps",
)
RECEIVABLE_ALIASES = (
    "accounts receivable turnover",
    "receivables turnover",
    "매출채권 회전율",
    "매출채권회전율",
)


@dataclass(frozen=True)
class MetricRequest:
    metric_name: str
    fiscal_year: int | None


@dataclass(frozen=True)
class MetricValue:
    stock_code: str
    metric_name: str
    label: str
    value: str
    fiscal_year: int
    report_name: str
    basis: str | None
    unit: str | None
    source: dict[str, Any]


def detect_metric(question: str) -> MetricRequest | None:
    folded = question.casefold()
    year_match = re.search(r"(?<!\d)(202[3-5])(?:\s*년)?(?!\d)", question)
    year = int(year_match.group(1)) if year_match else None
    if any(alias in folded for alias in RECEIVABLE_ALIASES):
        return MetricRequest("receivables_turnover", year)
    korean_eps = any(alias in folded for alias in EPS_ALIASES if alias != "eps")
    english_eps = re.search(r"(?<![a-z])eps(?![a-z])", folded) is not None
    if korean_eps or english_eps:
        has_basic = "기본" in question
        has_diluted = "희석" in question
        if has_basic and not has_diluted:
            name = "basic_eps"
        elif has_diluted and not has_basic:
            name = "diluted_eps"
        else:
            name = "eps"
        return MetricRequest(name, year)
    return None


class StructuredMetricRepository:
    """Read normalized OpenDART JSONL without requiring a database."""

    def __init__(self, runtime_data_dir: str | Path) -> None:
        self.root = Path(runtime_data_dir) / "structured"
        if (self.root / "normalized").is_dir():
            self.root = self.root / "normalized"
        self._records: dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}

    @staticmethod
    def _read_jsonl(paths: Iterable[Path]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in paths:
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        value = json.loads(line)
                        records.extend(value if isinstance(value, list) else [value])
            except (OSError, json.JSONDecodeError):
                continue
        return records

    def _for_company(self, stock_code: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if stock_code not in self._records:
            account_root = self.root / "financial_accounts"
            ratio_root = self.root / "financial_ratios"
            account_paths = (
                [p for p in account_root.rglob("*.jsonl") if stock_code in str(p)]
                if account_root.exists()
                else []
            )
            ratio_paths = (
                [p for p in ratio_root.rglob("*.jsonl") if stock_code in str(p)]
                if ratio_root.exists()
                else []
            )
            # Some builders use flat files whose names do not include the code.
            if not account_paths and account_root.exists():
                account_paths = list(account_root.rglob("*.jsonl"))
            if not ratio_paths and ratio_root.exists():
                ratio_paths = list(ratio_root.rglob("*.jsonl"))
            accounts = [
                r
                for r in self._read_jsonl(account_paths)
                if str(r.get("stock_code", "")).zfill(6) == stock_code
            ]
            ratios = [
                r
                for r in self._read_jsonl(ratio_paths)
                if str(r.get("stock_code", "")).zfill(6) == stock_code
            ]
            self._records[stock_code] = accounts, ratios
        return self._records[stock_code]

    @staticmethod
    def _year(record: dict[str, Any]) -> int | None:
        value = record.get("fiscal_year", record.get("bsns_year"))
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _annual(record: dict[str, Any]) -> bool:
        code = str(record.get("report_code", record.get("reprt_code", "")))
        name = str(record.get("report_name", record.get("report_nm", "")))
        return code in {"11011", "A001"} or "사업보고서" in name

    @staticmethod
    def _source(record: dict[str, Any]) -> dict[str, Any]:
        receipt = record.get("receipt_number", record.get("rcept_no"))
        return {
            "corp_name": record.get("corp_name"),
            "stock_code": str(record.get("stock_code", "")).zfill(6),
            "report_name": record.get("report_name", record.get("report_nm", "사업보고서")),
            "receipt_date": record.get("receipt_date", record.get("rcept_dt")),
            "receipt_number": receipt,
            "source_filename": None,
            "dart_url": record.get("source_url")
            or (f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}" if receipt else None),
        }

    def lookup(self, stock_code: str, request: MetricRequest) -> list[MetricValue]:
        accounts, ratios = self._for_company(stock_code)
        source_records = ratios if request.metric_name == "receivables_turnover" else accounts
        years = sorted(
            {
                year
                for r in source_records
                if (year := self._year(r)) in {2023, 2024, 2025} and self._annual(r)
            },
            reverse=True,
        )
        selected_year = (
            request.fiscal_year
            if request.fiscal_year is not None
            else (years[0] if years else None)
        )
        if selected_year is None:
            return []
        records = [r for r in source_records if self._year(r) == selected_year and self._annual(r)]
        if request.metric_name == "receivables_turnover":
            records = [
                r
                for r in records
                if "매출채권" in str(r.get("indicator_name", r.get("idx_nm", "")))
                and "회전율" in str(r.get("indicator_name", r.get("idx_nm", "")))
            ]
            if not records:
                return []
            record = records[0]
            value = record.get("indicator_value", record.get("idx_val"))
            if value in (None, ""):
                return []
            return [
                MetricValue(
                    stock_code,
                    "receivables_turnover",
                    str(record.get("indicator_name", record.get("idx_nm"))),
                    str(value),
                    selected_year,
                    str(record.get("report_name", record.get("report_nm", "사업보고서"))),
                    None,
                    record.get("unit"),
                    self._source(record),
                )
            ]

        candidates: list[tuple[str, dict[str, Any]]] = []
        for record in records:
            account_id = record.get("account_id", "")
            account_name = record.get("account_name", record.get("account_nm", ""))
            account_detail = record.get("account_detail", "")
            account = f"{account_id} {account_name} {account_detail}".casefold()
            if (
                "주당" not in account
                and "earningspershare" not in account
                and "basicanddilutedearningslosspershare" not in account
            ):
                continue
            folded_id = str(account_id).casefold()
            combined_name = "기본" in account and "희석" in account
            if "basicanddiluted" in folded_id:
                kinds = ("basic_eps", "diluted_eps")
            elif "dilutedearnings" in folded_id:
                kinds = ("diluted_eps",)
            elif "basicearnings" in folded_id:
                kinds = ("basic_eps", "diluted_eps") if combined_name else ("basic_eps",)
            else:
                kinds = (
                    ("diluted_eps",)
                    if ("희석" in account or "diluted" in account)
                    else ("basic_eps",)
                )
            for kind in kinds:
                if (
                    request.metric_name in {"basic_eps", "diluted_eps"}
                    and kind != request.metric_name
                ):
                    continue
                candidates.append((kind, record))

        # CFS first, then OFS. Preserve one record per basic/diluted kind.
        def basis(record: dict[str, Any]) -> str:
            raw = str(record.get("financial_statement_division", record.get("fs_div", ""))).upper()
            return "CFS" if raw == "CFS" or "연결" in str(record.get("fs_nm", "")) else "OFS"

        def preference(item: tuple[str, dict[str, Any]]) -> tuple[int, int]:
            name = str(item[1].get("account_name", item[1].get("account_nm", "")))
            preferred = "우선주" in name or "종류주" in name
            return (0 if basis(item[1]) == "CFS" else 1, 1 if preferred else 0)

        candidates.sort(key=preference)
        values: list[MetricValue] = []
        seen: set[str] = set()
        for kind, record in candidates:
            if kind in seen:
                continue
            amount = record.get("current_amount", record.get("thstrm_amount"))
            if amount in (None, ""):
                amount = record.get("current_cumulative_amount", record.get("thstrm_add_amount"))
            if amount in (None, ""):
                continue
            seen.add(kind)
            values.append(
                MetricValue(
                    stock_code,
                    kind,
                    "희석주당이익" if kind == "diluted_eps" else "기본주당이익",
                    str(amount),
                    selected_year,
                    str(record.get("report_name", record.get("report_nm", "사업보고서"))),
                    basis(record),
                    record.get("currency", record.get("currency_nm", "원/주")),
                    self._source(record),
                )
            )
        return values
