"""Small, dependency-light client for the official OpenDART APIs."""

from __future__ import annotations

import io
import random
import time
import zipfile
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import httpx

BASE_URL = "https://opendart.fss.or.kr/api"
SUCCESS_STATUS = "000"
TRANSIENT_HTTP_STATUS = {408, 425, 429, 500, 502, 503, 504}
TRANSIENT_DART_STATUS = {"800", "900", "901"}


class OpenDartError(RuntimeError):
    """An actionable OpenDART request error without secret-bearing request URLs."""

    def __init__(self, message: str, *, status: str | None = None, transient: bool = False):
        super().__init__(message)
        self.status = status
        self.transient = transient


class OpenDartClient:
    """Synchronous OpenDART client with bounded retry and injectable transport."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 30,
        max_retries: int = 5,
        request_delay_seconds: float = 0.2,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not api_key:
            raise OpenDartError("DART_API_KEY가 설정되지 않았습니다.")
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._delay = max(0.0, request_delay_seconds)
        self._sleep = sleep
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> OpenDartClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _request(self, endpoint: str, params: Mapping[str, Any]) -> httpx.Response:
        safe_params = {**params, "crtfc_key": self._api_key}
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            if self._delay:
                self._sleep(self._delay)
            try:
                response = self._client.get(
                    f"{BASE_URL}/{endpoint}", params=safe_params, timeout=self._timeout
                )
                if response.status_code in TRANSIENT_HTTP_STATUS:
                    raise OpenDartError(
                        f"OpenDART 일시 오류(HTTP {response.status_code})",
                        transient=True,
                    )
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.TransportError, OpenDartError) as exc:
                last_error = exc
                transient = not isinstance(exc, OpenDartError) or exc.transient
                if attempt >= self._max_retries or not transient:
                    break
                # Bounded exponential backoff with a small jitter.
                self._sleep(min(8.0, 0.5 * (2**attempt)) + random.random() * 0.1)
        raise OpenDartError(
            f"OpenDART 요청이 {self._max_retries + 1}회 시도 후 실패했습니다: "
            f"{type(last_error).__name__}",
            transient=True,
        ) from last_error

    @staticmethod
    def _raise_for_dart_status(payload: Mapping[str, Any]) -> None:
        status = str(payload.get("status", SUCCESS_STATUS))
        if status != SUCCESS_STATUS:
            message = str(payload.get("message", "알 수 없는 오류"))
            raise OpenDartError(
                f"OpenDART 오류 {status}: {message}",
                status=status,
                transient=status in TRANSIENT_DART_STATUS,
            )

    def get_json(self, endpoint: str, **params: Any) -> dict[str, Any]:
        for attempt in range(self._max_retries + 1):
            response = self._request(endpoint, params)
            try:
                payload = response.json()
            except ValueError as exc:
                raise OpenDartError("OpenDART가 유효한 JSON을 반환하지 않았습니다.") from exc
            if not isinstance(payload, dict):
                raise OpenDartError("OpenDART JSON 응답 형식이 올바르지 않습니다.")
            try:
                self._raise_for_dart_status(payload)
            except OpenDartError as exc:
                if not exc.transient or attempt >= self._max_retries:
                    raise
                self._sleep(min(8.0, 0.5 * (2**attempt)))
                continue
            return payload
        raise AssertionError("unreachable")

    def get_zip(self, endpoint: str, **params: Any) -> bytes:
        content = self._request(endpoint, params).content
        if not zipfile.is_zipfile(io.BytesIO(content)):
            # Binary endpoints return an XML error body on failure.
            preview = content[:1024].decode("utf-8", errors="ignore")
            raise OpenDartError(
                "OpenDART ZIP 응답이 손상되었거나 API 오류 응답입니다"
                + (f" ({preview[:120]})" if "status" in preview.lower() else ".")
            )
        return content

    def download_corp_codes(self) -> bytes:
        return self.get_zip("corpCode.xml")

    def download_document(self, receipt_number: str) -> bytes:
        return self.get_zip("document.xml", rcept_no=receipt_number)

    def iter_filings(
        self,
        corp_code: str,
        detail_type: str,
        *,
        begin_date: str = "20230101",
        end_date: str,
        page_count: int = 100,
    ) -> Iterator[dict[str, Any]]:
        page = 1
        while True:
            try:
                payload = self.get_json(
                    "list.json",
                    corp_code=corp_code,
                    bgn_de=begin_date,
                    end_de=end_date,
                    pblntf_ty="A",
                    pblntf_detail_ty=detail_type,
                    last_reprt_at="Y",
                    page_no=page,
                    page_count=page_count,
                )
            except OpenDartError as exc:
                if exc.status == "013":  # official "no data" status
                    return
                raise
            rows = payload.get("list", [])
            if not isinstance(rows, list):
                raise OpenDartError("OpenDART 공시 목록의 list 필드가 올바르지 않습니다.")
            yield from (row for row in rows if isinstance(row, dict))
            total_pages = int(payload.get("total_page", 1) or 1)
            if page >= total_pages:
                break
            page += 1
