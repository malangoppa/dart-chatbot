"""Corporate-code resolution, filing selection, and safe document extraction."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree

from .dart_client import OpenDartClient, OpenDartError

REPORT_RE = re.compile(
    r"(?P<kind>사업|반기|분기)보고서\s*\(\s*"
    r"(?P<year>20\d{2})\.(?P<month>\d{1,2})\s*\)"
)
DETAIL_CATEGORY = {"A001": "annual", "A002": "half", "A003": "quarter"}
ELIGIBLE_EXTENSIONS = {".xml", ".html", ".htm", ".xhtml", ".txt"}
RECEIPT_RE = re.compile(r"^\d{14}$")


@dataclass(frozen=True)
class ReportPeriod:
    fiscal_year: int
    month: int
    category: str

    @property
    def fiscal_period(self) -> str:
        return f"{self.fiscal_year}.{self.month:02d}"


def parse_report_period(report_name: str) -> ReportPeriod | None:
    match = REPORT_RE.search(report_name)
    if not match:
        return None
    month = int(match.group("month"))
    kind = match.group("kind")
    if month not in range(1, 13):
        return None
    category = {"사업": "annual", "반기": "half", "분기": "quarter"}[kind]
    return ReportPeriod(int(match.group("year")), month, category)


def is_target_period(period: ReportPeriod, years: set[int]) -> bool:
    if period.fiscal_year not in years:
        return False
    return (period.category, period.month) in {
        ("annual", 12),
        ("half", 6),
        ("quarter", 3),
        ("quarter", 9),
    }


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def parse_corp_code_xml(xml_bytes: bytes) -> dict[str, dict[str, str]]:
    root = ElementTree.fromstring(xml_bytes)
    result: dict[str, dict[str, str]] = {}
    for item in root.findall(".//list"):
        stock_code = (item.findtext("stock_code") or "").strip()
        if not re.fullmatch(r"\d{6}", stock_code):
            continue
        result[stock_code] = {
            "corp_code": (item.findtext("corp_code") or "").strip(),
            "corp_name": (item.findtext("corp_name") or "").strip(),
            "stock_code": stock_code,
            "modify_date": (item.findtext("modify_date") or "").strip(),
        }
    return result


def cache_corp_codes(
    client: OpenDartClient, catalog_dir: Path, *, force: bool = False
) -> dict[str, dict[str, str]]:
    """Cache the untouched ZIP, safely extract CORPCODE.xml, and return stock mapping."""
    zip_path = catalog_dir / "corp_code.zip"
    xml_path = catalog_dir / "corp_code.xml"
    if force or not (zip_path.exists() and zipfile.is_zipfile(zip_path) and xml_path.exists()):
        content = client.download_corp_codes()
        _atomic_write(zip_path, content)
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            candidates = [
                info
                for info in archive.infolist()
                if PurePosixPath(info.filename).name.lower() == "corpcode.xml"
            ]
            if len(candidates) != 1:
                raise OpenDartError("기업코드 ZIP에서 CORPCODE.xml을 정확히 하나 찾지 못했습니다.")
            info = candidates[0]
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts:
                raise OpenDartError("기업코드 ZIP의 안전하지 않은 경로가 차단되었습니다.")
            _atomic_write(xml_path, archive.read(info))
    return parse_corp_code_xml(xml_path.read_bytes())


def resolve_companies(
    configured: Iterable[dict[str, Any]], stock_mapping: dict[str, dict[str, str]]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    resolved, problems = [], []
    for company in configured:
        stock_code = str(company["stock_code"])
        dart = stock_mapping.get(stock_code)
        if not dart:
            problems.append({"stock_code": stock_code, "reason": "missing"})
            continue
        configured_name = str(company["name"])
        accepted_names = {
            str(name).replace(" ", "").casefold()
            for name in (configured_name, *company.get("aliases", []))
        }
        if dart["corp_name"].replace(" ", "").casefold() not in accepted_names:
            problems.append(
                {
                    "stock_code": stock_code,
                    "reason": "name_mismatch",
                    "configured_name": configured_name,
                    "dart_name": dart["corp_name"],
                }
            )
            continue
        resolved.append(
            {
                "display_name": configured_name,
                **dart,
                "aliases": list(company.get("aliases", [])),
            }
        )
    return resolved, problems


def select_filings(
    rows: Iterable[dict[str, Any]], detail_type: str, years: set[int]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    selected: dict[str, dict[str, Any]] = {}
    unparsed: list[dict[str, Any]] = []
    for row in rows:
        report_name = str(row.get("report_nm", ""))
        period = parse_report_period(report_name)
        if period is None:
            unparsed.append(dict(row))
            continue
        if not is_target_period(period, years):
            continue
        if period.category != DETAIL_CATEGORY[detail_type]:
            continue
        receipt = str(row.get("rcept_no", ""))
        if not RECEIPT_RE.fullmatch(receipt):
            continue
        selected.setdefault(
            receipt,
            {
                "corp_code": str(row.get("corp_code", "")),
                "corp_name": str(row.get("corp_name", "")),
                "stock_code": str(row.get("stock_code", "")),
                "receipt_number": receipt,
                "report_name": report_name,
                "report_detail_type": detail_type,
                "report_category": DETAIL_CATEGORY[detail_type],
                "fiscal_year": period.fiscal_year,
                "fiscal_period": period.fiscal_period,
                "receipt_date": str(row.get("rcept_dt", "")),
                "filer_name": str(row.get("flr_nm", "")),
                "remarks": str(row.get("rm", "")),
                "dart_url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}",
            },
        )
    return list(selected.values()), unparsed


def collect_filing_catalog(
    client: OpenDartClient,
    companies: Iterable[dict[str, Any]],
    *,
    years: set[int] | None = None,
    end_date: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    filings, unparsed = [], []
    years = years or {2023, 2024, 2025}
    end_date = end_date or date.today().strftime("%Y%m%d")
    for company in companies:
        for detail_type in ("A001", "A002", "A003"):
            rows = list(client.iter_filings(company["corp_code"], detail_type, end_date=end_date))
            for row in rows:
                row.setdefault("stock_code", company["stock_code"])
            chosen, rejected = select_filings(rows, detail_type, years)
            filings.extend(chosen)
            unparsed.extend(rejected)
    unique = {filing["receipt_number"]: filing for filing in filings}
    return sorted(unique.values(), key=lambda x: x["receipt_number"]), unparsed


def safe_extract_zip(zip_path: Path, destination: Path) -> list[dict[str, Any]]:
    """Extract files without traversal, symlink, recursive archive, or overwrite risk."""
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    records: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts or "\x00" in name:
                raise OpenDartError(f"ZIP 경로 이동 시도가 차단되었습니다: {name!r}")
            # Unix symlink bits.
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise OpenDartError(f"ZIP 심볼릭 링크가 차단되었습니다: {name!r}")
            if info.is_dir():
                continue
            target = destination.joinpath(*pure.parts)
            if root not in target.resolve().parents:
                raise OpenDartError(f"ZIP 대상 경로가 추출 디렉터리 밖입니다: {name!r}")
            data = archive.read(info)
            if target.exists() and target.read_bytes() != data:
                raise OpenDartError(f"서로 다른 파일을 덮어쓸 수 없습니다: {name!r}")
            if not target.exists():
                _atomic_write(target, data)
            extension = target.suffix.lower()
            records.append(
                {
                    "source_filename": pure.name,
                    "relative_path": pure.as_posix(),
                    "extension": extension,
                    "size_bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "eligible_for_rag": extension in ELIGIBLE_EXTENSIONS,
                    "parse_status": "pending" if extension in ELIGIBLE_EXTENSIONS else "skipped",
                    "parse_error": None,
                }
            )
    return records


def _completed_inventory_valid(files_path: Path, extracted: Path) -> bool:
    try:
        records = [json.loads(line) for line in files_path.read_text("utf-8").splitlines() if line]
        if not records:
            return False
        for record in records:
            target = extracted / str(record["relative_path"])
            if not target.is_file() or target.stat().st_size != int(record["size_bytes"]):
                return False
            if hashlib.sha256(target.read_bytes()).hexdigest() != record["sha256"]:
                return False
        return True
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return False


def download_filing(
    client: OpenDartClient, filing: dict[str, Any], build_data_dir: Path, *, force: bool = False
) -> dict[str, Any]:
    receipt = str(filing["receipt_number"])
    if not RECEIPT_RE.fullmatch(receipt):
        raise ValueError("접수번호는 14자리 숫자여야 합니다.")
    directory = build_data_dir / "raw" / str(filing["stock_code"]) / receipt
    zip_path = directory / "original.zip"
    extracted = directory / "extracted"
    files_path = directory / "files.jsonl"
    if (
        zip_path.exists()
        and zipfile.is_zipfile(zip_path)
        and files_path.exists()
        and _completed_inventory_valid(files_path, extracted)
        and not force
    ):
        return {
            **filing,
            "download_status": "success",
            "raw_zip_path": str(zip_path),
            "extracted_directory": str(extracted),
        }
    if force and extracted.exists():
        shutil.rmtree(extracted)
    _atomic_write(zip_path, client.download_document(receipt))
    records = safe_extract_zip(zip_path, extracted)
    for record in records:
        record["receipt_number"] = receipt
    _atomic_write(
        files_path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode()
    )
    result = {
        **filing,
        "raw_zip_path": str(zip_path),
        "extracted_directory": str(extracted),
        "download_status": "success",
    }
    _atomic_write(
        directory / "filing.json", json.dumps(result, ensure_ascii=False, indent=2).encode()
    )
    return result
