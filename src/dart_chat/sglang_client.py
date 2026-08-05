"""로컬 sglang(OpenAI 호환) 서버를 통한 LLM 호출 클라이언트.

BedrockClient와 동일한 converse() 인터페이스를 제공하므로 라우터·답변 생성부는
수정 없이 이 클라이언트로 교체할 수 있다. 무료 오픈소스 모델(예: Qwen)을 GPU에서
직접 서빙하는 sglang 엔드포인트를 호출한다.
"""

from __future__ import annotations

from typing import Any

from .bedrock_client import BedrockError


class SGLangClient:
    def __init__(self, settings: Any, client: Any = None) -> None:
        self.settings = settings
        self._client = client  # 테스트 주입용
        self._base_url = str(
            getattr(settings, "sglang_base_url", None) or "http://localhost:30000/v1"
        ).rstrip("/")

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import httpx
            except ImportError as exc:  # pragma: no cover
                raise BedrockError("sglang 호출에 httpx가 필요합니다.") from exc
            self._client = httpx.Client(timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0))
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
            raise BedrockError("SGLANG_MODEL_ID(또는 라우터/답변 모델 ID)를 설정해 주세요.")
        # OpenAI 호환 chat/completions 형식. system을 첫 메시지로 넣는다.
        chat_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        for message in messages:
            chat_messages.append({"role": message["role"], "content": message["content"]})
        payload = {
            "model": model_id,
            "messages": chat_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            response = self._get_client().post(
                f"{self._base_url}/chat/completions", json=payload
            )
            if response.status_code != 200:
                raise BedrockError(
                    f"sglang 호출 실패 (HTTP {response.status_code}): "
                    f"{response.text[:200]}"
                )
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            return _strip_reasoning(content).strip()
        except BedrockError:
            raise
        except Exception as exc:
            name = exc.__class__.__name__
            raise BedrockError(f"sglang 호출에 실패했습니다: {name}") from exc


def _strip_reasoning(text: str) -> str:
    """Qwen 등 추론형 모델의 <think>...</think> 블록을 제거한다."""
    import re

    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
