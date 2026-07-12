"""Best-effort extraction for explicitly supported text document formats."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from charset_normalizer import from_bytes

ELIGIBLE_EXTENSIONS = {".xml", ".html", ".htm", ".xhtml", ".txt"}
WHITESPACE = re.compile(r"[ \t\f\v]+")
BLANK_LINES = re.compile(r"\n{3,}")


def decode_text(data: bytes) -> str:
    for encoding, marker in (
        ("utf-8-sig", b"\xef\xbb\xbf"),
        ("utf-16", b"\xff\xfe"),
        ("utf-16", b"\xfe\xff"),
    ):
        if data.startswith(marker):
            return data.decode(encoding, errors="replace")
    best = from_bytes(data).best()
    if best is not None:
        return str(best)
    for encoding in ("utf-8", "cp949", "euc-kr"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def normalize_text(text: str) -> str:
    lines = [
        WHITESPACE.sub(" ", line).strip()
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    return BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def extract_text(path: Path) -> str:
    extension = path.suffix.lower()
    if extension not in ELIGIBLE_EXTENSIONS:
        raise ValueError(f"지원하지 않는 텍스트 형식입니다: {extension}")
    decoded = decode_text(path.read_bytes())
    if extension == ".txt":
        return normalize_text(decoded)
    soup = BeautifulSoup(decoded, "lxml")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    # Newline separators retain headings and row-oriented table content.
    return normalize_text(soup.get_text("\n"))


def is_meaningful(text: str, minimum_chars: int = 20) -> bool:
    return len(re.sub(r"\s", "", text)) >= minimum_chars


def parse_filing_documents(
    filing: dict[str, Any], *, minimum_chars: int = 20
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Parse every eligible extracted file while isolating individual failures."""
    extracted = Path(filing["extracted_directory"])
    documents, failures = [], []
    for path in sorted(extracted.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ELIGIBLE_EXTENSIONS:
            continue
        relative = path.relative_to(extracted).as_posix()
        try:
            text = extract_text(path)
            if not is_meaningful(text, minimum_chars):
                failures.append({"relative_path": relative, "reason": "empty_or_near_empty"})
                continue
            documents.append(
                {
                    "text": text,
                    "source_filename": path.name,
                    "source_relative_path": relative,
                }
            )
        except Exception as exc:  # one malformed attachment must not abort a filing
            failures.append({"relative_path": relative, "reason": type(exc).__name__})
    return documents, failures
