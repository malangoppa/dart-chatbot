from __future__ import annotations

from typing import Any

from .bedrock_client import BedrockClient, parse_json_object
from .companies import CompanyCatalog
from .models import ChatMessage, RouteDecision
from .prompts import ROUTER_SYSTEM_PROMPT


def canonical_bedrock_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Drop leading assistant turns and merge adjacent roles for Converse."""
    result: list[dict[str, str]] = []
    for message in messages:
        role = message["role"]
        content = message["content"].strip()
        if not content or (not result and role == "assistant"):
            continue
        if result and result[-1]["role"] == role:
            result[-1]["content"] += "\n" + content
        else:
            result.append({"role": role, "content": content})
    return result


class SourceRouter:
    def __init__(
        self, catalog: CompanyCatalog, bedrock: BedrockClient | None, settings: Any
    ) -> None:
        self.catalog = catalog
        self.bedrock = bedrock
        self.settings = settings

    def route(self, question: str, history: list[ChatMessage]) -> RouteDecision:
        explicit = self.catalog.resolve(question)
        if getattr(self.settings, "app_mode", "mock") == "mock" or self.bedrock is None:
            companies = explicit
            if not companies:
                # Deterministic conversational carry-over; the prior assistant text is
                # only used to resolve scope, never as factual evidence.
                for message in reversed(history[:-1]):
                    companies = self.catalog.resolve(message.content)
                    if companies:
                        break
            return RouteDecision(
                use_dart=bool(companies),
                company_stock_codes=[company.stock_code for company in companies],
                rewritten_question=question,
                needs_clarification=False,
            )

        max_history = int(getattr(self.settings, "max_history_messages", 6))
        catalog_text = ", ".join(f"{c.name}({c.stock_code})" for c in self.catalog.companies)
        deterministic = [c.stock_code for c in explicit]
        prompt = (
            f"지원 회사: {catalog_text}\n결정적으로 감지된 회사 코드: {deterministic}\n"
            f"현재 질문: {question}"
        )
        messages = [{"role": m.role, "content": m.content} for m in history[-max_history:-1]]
        messages.append({"role": "user", "content": prompt})
        messages = canonical_bedrock_messages(messages)
        try:
            model_id = getattr(self.settings, "bedrock_router_model_id", None) or getattr(
                self.settings, "bedrock_model_id", ""
            )
            raw = self.bedrock.converse(
                ROUTER_SYSTEM_PROMPT, messages, model_id=model_id, temperature=0.0, max_tokens=500
            )
            decision = RouteDecision.model_validate(parse_json_object(raw))
        except (ValueError, TypeError):
            # Conservative fallback: explicit company names always require DART;
            # otherwise treat it as a general question.
            return RouteDecision(
                use_dart=bool(explicit),
                company_stock_codes=deterministic,
                rewritten_question=question,
            )
        allowed = set(self.catalog.by_stock_code)
        codes = [code for code in decision.company_stock_codes if code in allowed]
        if explicit:
            codes = list(dict.fromkeys([*deterministic, *codes]))
            decision.use_dart = True
        decision.company_stock_codes = codes
        if decision.use_dart and not codes and not decision.needs_clarification:
            decision.needs_clarification = True
            decision.clarification_question = (
                "어느 지원 회사의 공시를 확인할까요? 회사명을 구체적으로 알려 주세요."
            )
        return decision
