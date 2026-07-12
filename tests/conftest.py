"""Keep the normal test suite deterministic and offline."""

from __future__ import annotations

import socket

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch):
    def denied(*_args, **_kwargs):
        raise AssertionError("테스트에서 외부 네트워크 접근이 차단되었습니다.")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)
