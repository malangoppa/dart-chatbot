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
DEBT_RATIO_ALIASES = (
    "부채비율",
    "부채 비율",
    "debt ratio",
    "debt-to-equity",
    "debt to equity",
)
EQUITY_RATIO_ALIASES = (
    "자기자본비율",
    "자기자본 비율",
    "자기 자본 비율",
    "equity ratio",
)
CURRENT_RATIO_ALIASES = (
    "유동비율",
    "유동 비율",
    "current ratio",
)
QUICK_RATIO_ALIASES = (
    "당좌비율",
    "당좌 비율",
    "quick ratio",
    "acid-test",
    "acid test",
)

# 파생 재무비율 정의. 계산은 파이썬이 수행하고 LLM은 관여하지 않는다.
# inputs: 계산에 필요한 원계정(IFRS 표준 계정 ID). 하나라도 없으면 보류한다.
# compute: 금액 dict → 비율(%). explain: 계산 과정 문자열(입력값·공식) 생성.
DERIVED_RATIOS: dict[str, dict[str, Any]] = {
    "debt_ratio": {
        "label": "부채비율",
        "inputs": {
            "liabilities": "ifrs-full_Liabilities",
            "equity": "ifrs-full_Equity",
        },
        "compute": lambda a: a["liabilities"] / a["equity"] * 100,
        "explain": lambda a, f: (
            f"부채총계 {f(a['liabilities'])} ÷ 자본총계 {f(a['equity'])} × 100"
        ),
    },
    "equity_ratio": {
        "label": "자기자본비율",
        "inputs": {
            "equity": "ifrs-full_Equity",
            "assets": "ifrs-full_Assets",
        },
        "compute": lambda a: a["equity"] / a["assets"] * 100,
        "explain": lambda a, f: (
            f"자본총계 {f(a['equity'])} ÷ 자산총계 {f(a['assets'])} × 100"
        ),
    },
    "current_ratio": {
        "label": "유동비율",
        "inputs": {
            "current_assets": "ifrs-full_CurrentAssets",
            "current_liabilities": "ifrs-full_CurrentLiabilities",
        },
        "compute": lambda a: a["current_assets"] / a["current_liabilities"] * 100,
        "explain": lambda a, f: (
            f"유동자산 {f(a['current_assets'])} ÷ "
            f"유동부채 {f(a['current_liabilities'])} × 100"
        ),
    },
    "quick_ratio": {
        "label": "당좌비율",
        "inputs": {
            "current_assets": "ifrs-full_CurrentAssets",
            "inventories": "ifrs-full_Inventories",
            "current_liabilities": "ifrs-full_CurrentLiabilities",
        },
        "compute": lambda a: (
            (a["current_assets"] - a["inventories"]) / a["current_liabilities"] * 100
        ),
        "explain": lambda a, f: (
            f"(유동자산 {f(a['current_assets'])} − 재고자산 {f(a['inventories'])}) ÷ "
            f"유동부채 {f(a['current_liabilities'])} × 100"
        ),
    },
    # 매출채권회전율 = 매출액 ÷ 평균 매출채권. 평균 = (당기+전기)/2.
    # 단위는 % 가 아니라 '회'.
    "receivables_turnover": {
        "label": "매출채권회전율",
        "unit": "회",
        "inputs": {
            "revenue": "ifrs-full_Revenue",
            "receivables": ("ifrs-full_CurrentTradeReceivables", True),  # 평균값
        },
        "compute": lambda a: a["revenue"] / a["receivables"],
        "explain": lambda a, f: (
            f"매출액 {f(a['revenue'])} ÷ 평균 매출채권 {f(a['receivables'])}"
        ),
    },
}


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
    # 파생 지표의 계산 과정(입력값·공식). 직접 조회 지표는 None.
    detail: str | None = None


def detect_metric(question: str) -> MetricRequest | None:
    folded = question.casefold()
    year_match = re.search(r"(?<!\d)(202[3-5])(?:\s*년)?(?!\d)", question)
    year = int(year_match.group(1)) if year_match else None
    if any(alias in folded for alias in RECEIVABLE_ALIASES):
        return MetricRequest("receivables_turnover", year)
    if any(alias in folded for alias in DEBT_RATIO_ALIASES):
        return MetricRequest("debt_ratio", year)
    if any(alias in folded for alias in EQUITY_RATIO_ALIASES):
        return MetricRequest("equity_ratio", year)
    if any(alias in folded for alias in QUICK_RATIO_ALIASES):
        return MetricRequest("quick_ratio", year)
    if any(alias in folded for alias in CURRENT_RATIO_ALIASES):
        return MetricRequest("current_ratio", year)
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
        # 파생 지표(부채비율·매출채권회전율 등)는 계정(accounts)에서 계산한다.
        source_records = accounts if request.metric_name in DERIVED_RATIOS else (
            ratios if request.metric_name == "receivables_turnover" else accounts
        )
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
        if request.metric_name in DERIVED_RATIOS:
            return self._compute_ratio(
                request.metric_name, stock_code, records, selected_year
            )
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

    # ---- 파생 재무비율 (파이썬이 계산, LLM은 관여하지 않음) ----

    @staticmethod
    def _numeric_amount(raw: Any) -> int | None:
        if raw in (None, ""):
            return None
        try:
            return int(str(raw).replace(",", ""))
        except (TypeError, ValueError):
            try:
                return int(float(str(raw).replace(",", "")))
            except (TypeError, ValueError):
                return None

    @staticmethod
    def _is_cfs(record: dict[str, Any]) -> bool:
        raw = str(
            record.get("fs_div", record.get("financial_statement_division", ""))
        ).upper()
        return raw == "CFS" or "연결" in str(record.get("fs_nm", ""))

    def _amount_by_account_id(
        self, records: list[dict[str, Any]], account_id: str, *, average: bool = False
    ) -> tuple[int | None, str | None, dict[str, Any] | None]:
        """계정 ID로 금액을 찾는다. 연결(CFS)을 개별(OFS)보다 우선한다.

        average=True면 (당기+전기)/2 평균을 반환한다(회전율의 평균잔액 등).
        """
        ordered = sorted(records, key=lambda r: 0 if self._is_cfs(r) else 1)
        for record in ordered:
            if record.get("account_id") != account_id:
                continue
            current = self._numeric_amount(
                record.get("current_amount", record.get("thstrm_amount"))
            )
            if current is None:
                continue
            basis = "CFS" if self._is_cfs(record) else "OFS"
            if not average:
                return current, basis, record
            prior = self._numeric_amount(
                record.get("prior_amount", record.get("frmtrm_amount"))
            )
            value = (current + prior) // 2 if prior is not None else current
            return value, basis, record
        return None, None, None

    @staticmethod
    def _kor_amount(value: int) -> str:
        n = abs(int(value))
        if n >= 10**12:
            return f"{n / 10**12:.1f}조원"
        if n >= 10**8:
            return f"{n / 10**8:.0f}억원"
        return f"{n:,}원"

    def _compute_ratio(
        self, metric_name: str, stock_code: str, records: list[dict[str, Any]], year: int
    ) -> list[MetricValue]:
        """파생 재무비율을 파이썬으로 계산한다. 필요한 원계정이 없으면 보류한다."""
        spec = DERIVED_RATIOS[metric_name]
        # 계산에 필요한 각 항목의 금액을 계정 ID로 조회한다.
        # inputs 값은 "계정ID"(당기값) 또는 ("계정ID", average) 튜플(평균값) 형태.
        amounts: dict[str, int] = {}
        anchor: dict[str, Any] | None = None
        basis: str | None = None
        for key, spec_value in spec["inputs"].items():
            if isinstance(spec_value, tuple):
                account_id, use_average = spec_value
            else:
                account_id, use_average = spec_value, False
            amount, item_basis, rec = self._amount_by_account_id(
                records, account_id, average=use_average
            )
            if amount is None:
                return []  # 원계정 누락 → 계산하지 않고 보류 (지어내지 않음)
            amounts[key] = amount
            if anchor is None:
                anchor, basis = rec, item_basis
        try:
            ratio = spec["compute"](amounts)
        except ZeroDivisionError:
            return []
        return [
            MetricValue(
                stock_code,
                metric_name,
                spec["label"],
                f"{ratio:.1f}",
                year,
                str(anchor.get("report_name", anchor.get("report_nm", "사업보고서"))),
                basis,
                spec.get("unit", "%"),
                self._source(anchor),
                spec["explain"](amounts, self._kor_amount),
            )
        ]
