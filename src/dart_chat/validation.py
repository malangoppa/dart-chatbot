"""Runtime-data integrity and embedding compatibility checks."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


class RuntimeValidationError(RuntimeError):
    """Actionable runtime validation failure."""


@dataclass
class ValidationReport:
    path: str
    valid: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_files: int = 0
    company_count: int = 0
    index_count: int = 0
    chunk_count: int = 0
    dataset_version: str | None = None

    def fail(self, message: str) -> None:
        self.valid = False
        self.errors.append(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "valid": self.valid,
            "errors": self.errors,
            "warnings": self.warnings,
            "checked_files": self.checked_files,
            "company_count": self.company_count,
            "index_count": self.index_count,
            "chunk_count": self.chunk_count,
            "dataset_version": self.dataset_version,
        }


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeValidationError(f"JSON 파일을 읽을 수 없습니다: {path}: {exc}") from exc


def _jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    try:
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError("레코드가 객체가 아닙니다")
                yield line_number, value
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeValidationError(f"JSONL 파일을 읽을 수 없습니다: {path}: {exc}") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_checksums(root: Path, report: ValidationReport) -> None:
    checksum_path = root / "checksums.sha256"
    if not checksum_path.is_file():
        report.fail("checksums.sha256 파일이 없습니다.")
        return
    seen: set[str] = set()
    try:
        lines = checksum_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        report.fail(f"체크섬 파일을 읽을 수 없습니다: {exc}")
        return
    for number, line in enumerate(lines, 1):
        match = re.fullmatch(r"([0-9a-f]{64})  ([^\r\n]+)", line)
        if not match:
            report.fail(f"체크섬 {number}행 형식이 잘못되었습니다.")
            continue
        expected, relative = match.groups()
        rel_path = Path(relative)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            report.fail(f"체크섬 경로가 안전하지 않습니다: {relative}")
            continue
        if relative in seen:
            report.fail(f"체크섬 경로가 중복되었습니다: {relative}")
            continue
        seen.add(relative)
        target = root / rel_path
        if not target.is_file():
            report.fail(f"체크섬 대상 파일이 없습니다: {relative}")
        elif _sha256(target) != expected:
            report.fail(f"체크섬이 일치하지 않습니다: {relative}")
        report.checked_files += 1

    actual = {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.name != "checksums.sha256"
    }
    for relative in sorted(actual - seen):
        report.fail(f"체크섬 목록에서 누락된 파일입니다: {relative}")


def _validate_catalog(
    root: Path, report: ValidationReport, expected_company_count: int | None
) -> None:
    companies_path = root / "catalog" / "companies_resolved.json"
    filings_path = root / "catalog" / "filings.jsonl"
    if not companies_path.is_file():
        report.fail("catalog/companies_resolved.json 파일이 없습니다.")
    else:
        try:
            companies = _json(companies_path)
            if not isinstance(companies, list):
                raise RuntimeValidationError("회사 카탈로그 최상위 값이 배열이 아닙니다.")
            report.company_count = len(companies)
            if expected_company_count is not None and len(companies) != expected_company_count:
                report.fail(
                    f"지원 회사 수가 {expected_company_count}개가 아닙니다: {len(companies)}개"
                )
            stock_codes = [str(item.get("stock_code", "")) for item in companies]
            corp_codes = [str(item.get("corp_code", "")) for item in companies]
            if any(not re.fullmatch(r"\d{6}", code) for code in stock_codes):
                report.fail("회사 카탈로그에 유효하지 않은 6자리 종목코드가 있습니다.")
            if len(set(stock_codes)) != len(stock_codes):
                report.fail("회사 카탈로그에 중복 종목코드가 있습니다.")
            nonempty_corp = [code for code in corp_codes if code]
            if len(set(nonempty_corp)) != len(nonempty_corp):
                report.fail("회사 카탈로그에 중복 corp_code가 있습니다.")
        except (RuntimeValidationError, AttributeError) as exc:
            report.fail(str(exc))
    if not filings_path.is_file():
        report.fail("catalog/filings.jsonl 파일이 없습니다.")
    else:
        try:
            receipts: set[str] = set()
            for _, record in _jsonl(filings_path):
                receipt = str(record.get("receipt_number", ""))
                if receipt and receipt in receipts:
                    report.fail(f"중복 공시 접수번호가 있습니다: {receipt}")
                receipts.add(receipt)
        except RuntimeValidationError as exc:
            report.fail(str(exc))


def _validate_indexes(
    root: Path,
    report: ValidationReport,
    expected_dataset_version: str | None,
    expected_embedding_model: str | None,
    expected_embedding_revision: str | None,
    expected_embedding_dimension: int | None,
    full_embedding_scan: bool,
) -> None:
    indexes = root / "indexes"
    if not indexes.is_dir():
        report.fail("indexes 디렉터리가 없습니다.")
        return
    index_codes: set[str] = set()
    all_chunk_ids: set[str] = set()
    for company_dir in sorted(p for p in indexes.iterdir() if p.is_dir()):
        index_codes.add(company_dir.name)
        if not re.fullmatch(r"\d{6}", company_dir.name):
            report.fail(f"인덱스 디렉터리 이름이 6자리 종목코드가 아닙니다: {company_dir.name}")
        embeddings_path = company_dir / "embeddings.npy"
        chunks_path = company_dir / "chunks.jsonl"
        manifest_path = company_dir / "index_manifest.json"
        missing = [p.name for p in (embeddings_path, chunks_path, manifest_path) if not p.is_file()]
        if missing:
            report.fail(f"{company_dir.name} 인덱스 필수 파일 누락: {', '.join(missing)}")
            continue
        try:
            manifest = _json(manifest_path)
            required_keys = {
                "format_version",
                "dataset_version",
                "embedding_model",
                "embedding_model_revision",
                "embedding_dimension",
                "embedding_dtype",
                "embedding_normalized",
                "query_prefix",
                "passage_prefix",
                "chunk_size_chars",
                "chunk_overlap_chars",
                "chunk_count",
                "build_timestamp",
            }
            missing_keys = sorted(required_keys - set(manifest))
            if missing_keys:
                report.fail(
                    f"{company_dir.name}: manifest 필드 누락: {', '.join(missing_keys)}"
                )
            if manifest.get("format_version") != 1:
                report.fail(f"{company_dir.name}: 지원하지 않는 인덱스 format_version")
            if (
                expected_dataset_version
                and manifest.get("dataset_version") != expected_dataset_version
            ):
                report.fail(f"{company_dir.name}: 인덱스 데이터셋 버전이 다릅니다.")
            if manifest.get("embedding_dtype") != "float32":
                report.fail(f"{company_dir.name}: 임베딩 dtype 선언이 float32가 아닙니다.")
            if manifest.get("embedding_normalized") is not True:
                report.fail(f"{company_dir.name}: 정규화 임베딩 선언이 필요합니다.")
            if manifest.get("query_prefix") != "query: ":
                report.fail(f"{company_dir.name}: E5 query prefix가 올바르지 않습니다.")
            if manifest.get("passage_prefix") != "passage: ":
                report.fail(f"{company_dir.name}: E5 passage prefix가 올바르지 않습니다.")
            if (
                expected_embedding_model
                and manifest.get("embedding_model") != expected_embedding_model
            ):
                report.fail(f"{company_dir.name}: 실행 모델과 인덱스 모델이 다릅니다.")
            if (
                expected_embedding_revision is not None
                and manifest.get("embedding_model_revision") != expected_embedding_revision
            ):
                report.fail(f"{company_dir.name}: 임베딩 모델 revision이 다릅니다.")
            dimension = int(manifest.get("embedding_dimension", -1))
            if (
                expected_embedding_dimension is not None
                and dimension != expected_embedding_dimension
            ):
                report.fail(f"{company_dir.name}: 실행 임베딩 차원과 인덱스 차원이 다릅니다.")
            embeddings = np.load(embeddings_path, mmap_mode="r", allow_pickle=False)
            if embeddings.ndim != 2:
                report.fail(f"{company_dir.name}: embeddings.npy는 2차원이어야 합니다.")
                continue
            if embeddings.dtype != np.float32:
                report.fail(f"{company_dir.name}: embeddings.npy dtype이 float32가 아닙니다.")
            if embeddings.shape[1] != dimension:
                report.fail(f"{company_dir.name}: manifest와 실제 임베딩 차원이 다릅니다.")
            count = 0
            for _, chunk in _jsonl(chunks_path):
                chunk_id = str(chunk.get("chunk_id", ""))
                if not chunk_id:
                    report.fail(f"{company_dir.name}: chunk_id가 없는 청크가 있습니다.")
                elif chunk_id in all_chunk_ids:
                    report.fail(f"런타임 번들의 중복 chunk_id: {chunk_id}")
                if chunk_id:
                    all_chunk_ids.add(chunk_id)
                if str(chunk.get("stock_code", "")) != company_dir.name:
                    report.fail(
                        f"{company_dir.name}: 다른 회사 stock_code를 가진 청크가 있습니다."
                    )
                count += 1
            if embeddings.shape[0] != count:
                report.fail(
                    f"{company_dir.name}: 임베딩 행({embeddings.shape[0]})과 "
                    f"청크({count}) 수가 다릅니다."
                )
            if int(manifest.get("chunk_count", -1)) != count:
                report.fail(f"{company_dir.name}: manifest의 chunk_count가 실제와 다릅니다.")
            if count:
                scan_count = count if full_embedding_scan else min(count, 128)
                for start in range(0, scan_count, 8192):
                    sample = np.asarray(
                        embeddings[start : min(scan_count, start + 8192)], dtype=np.float32
                    )
                    norms = np.linalg.norm(sample, axis=1)
                    if not np.all(np.isfinite(sample)) or not np.allclose(
                        norms, 1.0, atol=2e-3
                    ):
                        scope = "전체" if full_embedding_scan else "표본"
                        report.fail(
                            f"{company_dir.name}: 임베딩 {scope}이 유한한 단위 벡터가 아닙니다."
                        )
                        break
            report.index_count += 1
            report.chunk_count += count
        except (RuntimeValidationError, OSError, ValueError, TypeError, AttributeError) as exc:
            report.fail(f"{company_dir.name} 인덱스를 검증할 수 없습니다: {exc}")
    companies_path = root / "catalog" / "companies_resolved.json"
    if companies_path.is_file():
        try:
            catalog_codes = {str(item.get("stock_code", "")) for item in _json(companies_path)}
            if catalog_codes != index_codes:
                missing = sorted(catalog_codes - index_codes)
                extra = sorted(index_codes - catalog_codes)
                if missing:
                    report.fail(f"회사 인덱스가 누락되었습니다: {', '.join(missing)}")
                if extra:
                    report.fail(f"카탈로그에 없는 회사 인덱스입니다: {', '.join(extra)}")
        except (RuntimeValidationError, AttributeError, TypeError) as exc:
            report.fail(f"인덱스-회사 카탈로그 대응을 검증할 수 없습니다: {exc}")


def _validate_structured(root: Path, report: ValidationReport) -> None:
    for name in ("financial_accounts", "financial_ratios"):
        directory = root / "structured" / name
        if not directory.is_dir():
            report.fail(f"structured/{name} 디렉터리가 없습니다.")
            continue
        for path in sorted(directory.rglob("*.jsonl")):
            try:
                for _ in _jsonl(path):
                    pass
            except RuntimeValidationError as exc:
                report.fail(str(exc))
        for path in sorted(directory.rglob("*.json")):
            try:
                _json(path)
            except RuntimeValidationError as exc:
                report.fail(str(exc))


_SECRET_NAME = re.compile(
    r"(^|[._-])(\.env|credentials?|secrets?|aws_access_key|dart_api_key)([._-]|$)", re.I
)
_SECRET_TEXT = re.compile(
    r"(?i)(aws_secret_access_key|aws_access_key_id|dart_api_key)\s*[=:]\s*[^\s\"']+"
)


def _validate_no_raw_or_secrets(root: Path, report: ValidationReport, scan_secrets: bool) -> None:
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix in {".zip", ".tar", ".gz", ".7z", ".rar"} or zipfile.is_zipfile(path):
            report.fail(f"런타임 번들에 원시/압축 파일이 포함되었습니다: {relative}")
        if scan_secrets and _SECRET_NAME.search(path.name):
            report.fail(f"비밀값 파일로 의심되는 이름입니다: {relative}")
        if scan_secrets and path.stat().st_size <= 2 * 1024 * 1024 and suffix in {
            ".json", ".jsonl", ".txt", ".env", ".ini", ".cfg", ".yaml", ".yml"
        }:
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if _SECRET_TEXT.search(content):
                report.fail(f"비밀값 할당으로 의심되는 내용이 있습니다: {relative}")


def validate_runtime_data(
    path: str | Path,
    *,
    expected_dataset_version: str | None = None,
    expected_company_count: int | None = 49,
    expected_embedding_model: str | None = None,
    expected_embedding_revision: str | None = None,
    expected_embedding_dimension: int | None = None,
    verify_checksums: bool = True,
    scan_secrets: bool = True,
    full_embedding_scan: bool = True,
) -> ValidationReport:
    """Fully validate a runtime bundle without loading all embeddings into RAM."""

    root = Path(path).expanduser().resolve()
    report = ValidationReport(path=str(root))
    if not root.is_dir():
        report.fail(f"런타임 데이터 디렉터리가 없습니다: {root}")
        return report
    for candidate in root.rglob("*"):
        if candidate.is_symlink():
            report.fail(f"런타임 번들에 심볼릭 링크가 있습니다: {candidate.relative_to(root)}")
    manifest_path = root / "dataset_manifest.json"
    if not manifest_path.is_file():
        report.fail("dataset_manifest.json 파일이 없습니다.")
    else:
        try:
            manifest = _json(manifest_path)
            if manifest.get("format_version") != 1:
                report.fail("지원하지 않는 dataset manifest format_version입니다.")
            report.dataset_version = manifest.get("dataset_version")
            if expected_dataset_version and report.dataset_version != expected_dataset_version:
                report.fail(
                    f"데이터셋 버전 불일치: 기대 {expected_dataset_version}, "
                    f"실제 {report.dataset_version}"
                )
            declared_count = manifest.get("supported_company_count")
            if not isinstance(declared_count, int) or declared_count < 1:
                report.fail("dataset manifest의 supported_company_count가 올바르지 않습니다.")
        except RuntimeValidationError as exc:
            report.fail(str(exc))
    if verify_checksums:
        _validate_checksums(root, report)
    _validate_catalog(root, report, expected_company_count)
    if manifest_path.is_file():
        try:
            declared_count = _json(manifest_path).get("supported_company_count")
            if isinstance(declared_count, int) and declared_count != report.company_count:
                report.fail(
                    "dataset manifest의 지원 회사 수와 회사 카탈로그 레코드 수가 다릅니다."
                )
        except (RuntimeValidationError, AttributeError):
            pass
    _validate_structured(root, report)
    _validate_indexes(
        root,
        report,
        report.dataset_version,
        expected_embedding_model,
        expected_embedding_revision,
        expected_embedding_dimension,
        full_embedding_scan,
    )
    _validate_no_raw_or_secrets(root, report, scan_secrets)
    return report


def require_valid_runtime_data(path: str | Path, **kwargs: Any) -> ValidationReport:
    """Validate and raise a Korean operational error suitable for API startup."""

    report = validate_runtime_data(path, **kwargs)
    if not report.valid:
        detail = " / ".join(report.errors[:5])
        raise RuntimeValidationError(
            "런타임 데이터 검증에 실패했습니다. 올바른 번들을 다시 배포하거나 "
            f"`python -m dart_chat.cli verify-runtime-data --path {path}`를 실행하세요. {detail}"
        )
    return report
