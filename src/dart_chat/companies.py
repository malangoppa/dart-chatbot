from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Company:
    name: str
    stock_code: str
    aliases: tuple[str, ...]
    corp_code: str | None = None
    corp_name: str | None = None

    def as_api_dict(self) -> dict[str, str]:
        return {"name": self.name, "stock_code": self.stock_code}


def default_catalog_path() -> Path:
    configured = os.getenv("COMPANIES_CONFIG")
    if configured:
        return Path(configured)
    candidates = (
        Path.cwd() / "config" / "companies.json",
        Path(__file__).resolve().parents[2] / "config" / "companies.json",
        Path("/app/config/companies.json"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "회사 카탈로그를 찾을 수 없습니다. COMPANIES_CONFIG를 설정하세요."
    )


class CompanyCatalog:
    def __init__(self, path: str | Path | None = None) -> None:
        raw = json.loads(
            (Path(path) if path else default_catalog_path()).read_text(encoding="utf-8")
        )
        self.companies = [
            Company(
                name=item.get("display_name", item.get("name")),
                stock_code=str(item["stock_code"]).zfill(6),
                aliases=tuple(
                    dict.fromkeys(
                        [item.get("display_name", item.get("name")), *item.get("aliases", [])]
                    )
                ),
                corp_code=item.get("corp_code"),
                corp_name=item.get("corp_name"),
            )
            for item in raw
        ]
        self.by_stock_code = {company.stock_code: company for company in self.companies}
        aliases = []
        for company in self.companies:
            aliases.extend((alias, company) for alias in company.aliases if alias)
        self._aliases = sorted(aliases, key=lambda pair: len(pair[0]), reverse=True)

    def resolve(self, text: str) -> list[Company]:
        matches: list[tuple[int, int, Company]] = []
        occupied: list[tuple[int, int]] = []
        # Explicit stock codes have priority and reserve their text span.
        for match in re.finditer(r"(?<!\d)(\d{6})(?!\d)", text):
            company = self.by_stock_code.get(match.group(1))
            if company:
                matches.append((match.start(), match.end(), company))
                occupied.append(match.span())
        folded = text.casefold()
        for alias, company in self._aliases:
            needle = alias.casefold()
            start = 0
            while True:
                pos = folded.find(needle, start)
                if pos < 0:
                    break
                end = pos + len(needle)
                start = pos + 1
                if any(pos < right and end > left for left, right in occupied):
                    continue
                if alias.upper() in {"SK", "LG", "KT", "GS"}:
                    before = text[pos - 1] if pos else ""
                    after = text[end] if end < len(text) else ""
                    # Korean particles (의/는/과...) may immediately follow a
                    # standalone Latin alias. Longer supported aliases already
                    # reserve overlapping spans above.
                    ascii_after = bool(re.match(r"[A-Za-z0-9&]", after))
                    if (before and before.isalnum()) or ascii_after:
                        continue
                matches.append((pos, end, company))
                occupied.append((pos, end))
        result: list[Company] = []
        seen: set[str] = set()
        for _, _, company in sorted(matches, key=lambda item: item[0]):
            if company.stock_code not in seen:
                seen.add(company.stock_code)
                result.append(company)
        return result

    def get(self, stock_code: str) -> Company | None:
        return self.by_stock_code.get(stock_code)
