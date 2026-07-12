"""Build a small, portable inference-data release from development outputs.

The packager deliberately copies files by allow-list.  Raw DART documents,
logs, temporary files, model caches, and credentials therefore cannot leak into
the service bundle merely because they exist below the build-data directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tarfile
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .validation import RuntimeValidationError, validate_runtime_data

DEFAULT_DATASET_VERSION = "dart-2023-2025-v1"


class RuntimePackagingError(RuntimeError):
    """Raised when required build outputs are absent or inconsistent."""


@dataclass(frozen=True)
class PackageResult:
    release_dir: str
    runtime_data_dir: str
    archive_path: str | None
    file_count: int
    total_bytes: int
    dataset_version: str
    validation_ok: bool


def _json_dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _files(root: Path, *, omit_checksums: bool = False) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if omit_checksums and path.name == "checksums.sha256":
            continue
        yield path


def write_checksums(runtime_dir: Path) -> Path:
    """Write deterministic GNU sha256sum-compatible checksums atomically."""

    lines = [
        f"{sha256_file(path)}  {path.relative_to(runtime_dir).as_posix()}"
        for path in _files(runtime_dir, omit_checksums=True)
    ]
    target = runtime_dir / "checksums.sha256"
    temporary = target.with_name(".checksums.sha256.tmp")
    temporary.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    os.replace(temporary, target)
    return target


def _copy_file(source: Path, destination: Path) -> None:
    if source.is_symlink():
        raise RuntimePackagingError(f"심볼릭 링크 산출물은 패키징하지 않습니다: {source}")
    if not source.is_file():
        raise RuntimePackagingError(f"필수 빌드 산출물이 없습니다: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _copy_structured(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise RuntimePackagingError(f"필수 빌드 산출물 디렉터리가 없습니다: {source}")
    destination.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise RuntimePackagingError(f"심볼릭 링크 산출물은 패키징하지 않습니다: {path}")
        if path.is_file() and path.suffix.lower() in {".json", ".jsonl"}:
            _copy_file(path, destination / path.relative_to(source))


def _copy_indexes(source: Path, destination: Path) -> None:
    if not source.is_dir():
        raise RuntimePackagingError(f"필수 빌드 산출물 디렉터리가 없습니다: {source}")
    company_dirs = [path for path in sorted(source.iterdir()) if path.is_dir()]
    if not company_dirs:
        raise RuntimePackagingError(f"회사별 인덱스가 없습니다: {source}")
    for company_dir in company_dirs:
        if company_dir.is_symlink():
            raise RuntimePackagingError(f"심볼릭 링크 산출물은 패키징하지 않습니다: {company_dir}")
        for name in ("embeddings.npy", "chunks.jsonl", "index_manifest.json"):
            _copy_file(company_dir / name, destination / company_dir.name / name)


def _normalize_portable_permissions(root: Path) -> None:
    """Make copied data readable by an unrelated non-root service UID."""
    root.chmod(0o755)
    for path in root.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)


def _read_company_count(path: Path) -> int:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimePackagingError(f"회사 카탈로그를 읽을 수 없습니다: {path}: {exc}") from exc
    if not isinstance(payload, list):
        raise RuntimePackagingError("companies_resolved.json 최상위 값은 배열이어야 합니다.")
    return len(payload)


def package_runtime_data(
    build_data_dir: str | Path,
    releases_dir: str | Path,
    *,
    dataset_version: str = DEFAULT_DATASET_VERSION,
    release_name: str | None = None,
    create_archive: bool = False,
    expected_company_count: int | None = None,
    application_version: str = "0.1.0",
) -> PackageResult:
    """Create and verify a versioned runtime release.

    Existing release directories are never overwritten.  A staging directory is
    renamed only after full validation, so interruption cannot create a release
    that looks complete.
    """

    build = Path(build_data_dir).expanduser().resolve()
    releases = Path(releases_dir).expanduser().resolve()
    name = release_name or f"dart-runtime-{dataset_version.removeprefix('dart-')}"
    final_release = releases / name
    if final_release.exists():
        raise RuntimePackagingError(
            f"릴리스 경로가 이미 존재합니다. 다른 이름을 사용하세요: {final_release}"
        )
    planned_archive = releases / f"{name}.tar.gz" if create_archive else None
    if planned_archive and planned_archive.exists():
        raise RuntimePackagingError(f"아카이브가 이미 존재합니다: {planned_archive}")
    releases.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=releases))
    runtime = stage / "runtime-data"
    try:
        _copy_file(
            build / "catalog" / "companies_resolved.json",
            runtime / "catalog" / "companies_resolved.json",
        )
        _copy_file(
            build / "catalog" / "filings.jsonl", runtime / "catalog" / "filings.jsonl"
        )
        _copy_structured(
            build / "structured" / "normalized" / "financial_accounts",
            runtime / "structured" / "financial_accounts",
        )
        _copy_structured(
            build / "structured" / "normalized" / "financial_ratios",
            runtime / "structured" / "financial_ratios",
        )
        _copy_indexes(build / "indexes", runtime / "indexes")
        _normalize_portable_permissions(runtime)

        company_count = _read_company_count(runtime / "catalog" / "companies_resolved.json")
        built_at = datetime.now(UTC).isoformat()
        dataset_manifest = {
            "format_version": 1,
            "dataset_version": dataset_version,
            "application_version": application_version,
            "supported_company_count": company_count,
            "fiscal_years": [2023, 2024, 2025],
            "created_at": built_at,
        }
        _json_dump(runtime / "dataset_manifest.json", dataset_manifest)
        write_checksums(runtime)

        validation = validate_runtime_data(
            runtime,
            expected_dataset_version=dataset_version,
            expected_company_count=expected_company_count,
            verify_checksums=True,
            scan_secrets=True,
        )
        if not validation.valid:
            raise RuntimeValidationError("; ".join(validation.errors))

        inventory = []
        for path in _files(runtime):
            inventory.append(
                {
                    "path": path.relative_to(runtime).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                }
            )
        release_manifest = {
            "format_version": 1,
            "release_name": name,
            "dataset_version": dataset_version,
            "application_version": application_version,
            "created_at": built_at,
            "runtime_directory": "runtime-data",
            "file_count": len(inventory),
            "total_bytes": sum(item["size_bytes"] for item in inventory),
            "validation": validation.to_dict(),
        }
        release_manifest["validation"]["path"] = "runtime-data"
        _json_dump(stage / "release_manifest.json", release_manifest)
        _json_dump(stage / "inventory.json", {"files": inventory})
        root_checksums = "".join(
            f"{item['sha256']}  runtime-data/{item['path']}\n"
            for item in inventory
            if item["path"] != "checksums.sha256"
        )
        (stage / "checksums.sha256").write_text(root_checksums, encoding="utf-8")
        _normalize_portable_permissions(stage)
        os.replace(stage, final_release)

        archive_path: Path | None = planned_archive
        if archive_path:
            with tarfile.open(archive_path, "w:gz") as archive:
                archive.add(final_release, arcname=name, recursive=True)

        result = PackageResult(
            release_dir=str(final_release),
            runtime_data_dir=str(final_release / "runtime-data"),
            archive_path=str(archive_path) if archive_path else None,
            file_count=len(inventory),
            total_bytes=sum(item["size_bytes"] for item in inventory),
            dataset_version=dataset_version,
            validation_ok=True,
        )
        return result
    except Exception:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise


def package_result_dict(result: PackageResult) -> dict[str, Any]:
    return asdict(result)
