# 작업 규칙

- 설정: `python3.11 -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'`
- 테스트: `pytest`
- 린트: `ruff check .`
- 실행: `APP_MODE=mock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000`
- Docker: `docker compose up --build`
- 비밀값을 코드, 테스트, 로그, 문서, 이미지 또는 Git에 넣지 않는다.
- 일반 테스트는 네트워크, GPU, DART 키, AWS 자격 증명, 모델 다운로드 없이 통과해야 한다.
- 서비스 시작과 배포 전 런타임 데이터 및 임베딩 manifest 호환성을 검증한다.
- 변경 후 관련 테스트와 Ruff를 실행하고 보안, 근거성, 이식성, 재현성을 검토한다.
