from __future__ import annotations

import json
import re
from typing import Any


class BedrockError(RuntimeError):
    pass


class BedrockClient:
    def __init__(self, settings: Any, client: Any = None) -> None:
        self.settings = settings
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as exc:
                raise BedrockError("Bedrock 실행에 boto3가 필요합니다.") from exc
            region = getattr(self.settings, "aws_region", None)
            profile = getattr(self.settings, "aws_profile", None)
            session = boto3.Session(profile_name=profile or None, region_name=region or None)
            self._client = session.client(
                "bedrock-runtime",
                config=Config(
                    connect_timeout=10,
                    read_timeout=120,
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )
        return self._client

    def converse(
        self,
        system: str,
        messages: list[dict[str, str]],
        *,
        model_id: str,
        temperature: float = 0.1,
        max_tokens: int = 1200,
    ) -> str:
        if not model_id:
            raise BedrockError("BEDROCK_MODEL_ID(또는 라우터/답변 모델 ID)를 설정해 주세요.")
        payload = [{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages]
        try:
            response = self._get_client().converse(
                modelId=model_id,
                system=[{"text": system}],
                messages=payload,
                inferenceConfig={"temperature": temperature, "maxTokens": max_tokens},
            )
            blocks = response["output"]["message"]["content"]
            return "".join(block.get("text", "") for block in blocks).strip()
        except BedrockError:
            raise
        except Exception as exc:
            name = exc.__class__.__name__
            if name in {"AccessDeniedException", "UnauthorizedException"} or "AccessDenied" in str(
                exc
            ):
                raise BedrockError(
                    "Bedrock 모델 호출 권한 또는 모델 액세스를 확인해 주세요."
                ) from exc
            raise BedrockError(f"Bedrock 호출에 실패했습니다: {name}") from exc


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise ValueError("JSON 객체를 찾을 수 없습니다.") from None
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("라우터 출력은 JSON 객체여야 합니다.")
    return value
