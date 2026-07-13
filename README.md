# 한국어 OpenDART RAG 챗봇 MVP

팀원이 프로젝트 결과를 이해하고 mock/실데이터 실행과 서비스 배포까지 따라 하려면 **[팀 공유·실행·배포 가이드](docs/TEAM_HANDOFF.md)**를 먼저 읽는다. 이 문서에는 실제 테스트 질문·결과 검증, 약 1.27GB runtime data의 별도 전달 방법, AWS 권한 설정, 비전공자용 용어 설명이 포함되어 있다.

OpenDART에서 개발 서버가 미리 수집한 공시와 정형 재무 데이터만으로 회사 질문에 답하는 FastAPI 챗봇이다. 일반 금융 용어는 Amazon Bedrock의 모델 지식을 사용하고, 웹 검색은 하지 않는다. EPS와 매출채권회전율 같은 지원 지표는 LLM이 아니라 로컬 정형 데이터에서 결정적으로 조회한다. 투자 자문 서비스가 아니다.

## 요청 처리 구조

`POST /api/chat` 요청은 먼저 종목코드·회사 별칭·지표·연도를 해석한다.

- `structured_metric`: EPS와 매출채권회전율을 OpenDART 정형 JSONL에서 조회한다. CFS를 우선하고 없을 때만 OFS를 표시해 사용한다.
- `text_rag`: 회사별 NumPy 인덱스에서 공시 청크를 검색하고 Bedrock에 출처 라벨과 함께 제공한다. 문맥에 없는 회사 사실은 답하지 않는다.
- `general`: 유상증자나 영업이익 같은 일반 개념을 DART 검색 없이 Bedrock이 설명한다.
- `clarification`: 회사가 모호하거나 최대 비교 회사 수를 넘으면 범위를 다시 묻는다.

혼합 질문은 공시로 확인한 사실과 일반 설명을 분리한다. 다중 회사 질문은 각 회사에서 독립적으로 검색/조회하여 누락을 숨기지 않는다. 자세한 흐름은 [아키텍처](docs/architecture.md)에 있다.

## 빌드 서버와 서비스 서버

빌드 서버는 corpCode 확인, 2023~2025년 최종 사업·반기·1/3분기보고서 수집, 원본 ZIP의 모든 첨부 보존과 안전한 추출, 읽기 쉬운 XML/HTML/TXT 파싱, 정형 계정/지표 수집, 청킹·임베딩·평가·패키징을 수행한다. PDF, HWP/HWPX, 이미지, 스프레드시트와 중첩 압축은 보존하되 RAG 색인에는 넣지 않는다.

서비스 서버는 패키지된 데이터만 읽고 API, 정형 조회, 질의 임베딩, NumPy 검색, Bedrock 호출만 수행한다. 원본 ZIP, 추출 파일, DART 키, 재파싱과 재색인은 필요 없다. 임베딩은 정규화된 NumPy `float32`이므로 A6000에서 만든 인덱스를 A100이나 CPU에서 읽을 수 있다. 개발과 서비스 모두 한 GPU면 충분하고 CPU fallback을 지원한다.

## 빠른 시작: mock

Python 3.11 이상을 사용한다. 일반 테스트는 네트워크, GPU, DART/AWS 자격 증명, Hugging Face 다운로드를 요구하지 않는다.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
APP_MODE=mock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

브라우저에서 `http://localhost:8000`을 열거나 다음을 확인한다.

```bash
curl -fsS http://localhost:8000/api/health
curl -fsS http://localhost:8000/api/companies
curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자와 SK하이닉스의 EPS를 비교해줘."}]}'
```

mock 응답은 삼성전자·SK하이닉스 픽스처임을 명시하며 OpenDART와 Bedrock을 호출하지 않는다.
mock API는 코드 내부의 결정적 fixture를 사용하므로 `build-fixtures`가 필요 없다. 별도 fixture build data를 만들 때만 실제 데이터와 격리된 `BUILD_DATA_DIR=/tmp/dart-chat-fixtures python -m dart_chat.cli build-fixtures`를 사용한다.

## 설정

`.env.example`을 복사하되 실제 `.env`와 키 파일은 Git에 추가하지 않는다. 주요 항목은 다음과 같다.

- 수집: `DART_API_KEY`, `BUILD_DATA_DIR`, 요청 지연·timeout·재시도 수
- 생성: `AWS_REGION`, `BEDROCK_MODEL_ID`; 선택 router/answer 모델 ID는 기본 ID로 fallback
- 임베딩: `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION`, `EMBEDDING_DEVICE`, 배치 크기
- 런타임: `RUNTIME_DATA_DIR`, 회사별 top K, 문맥·회사·대화 제한, CORS origin
- 버전: `APP_VERSION`과 데이터셋 `dart-2023-2025-v1`은 별도로 관리

`EMBEDDING_DEVICE=auto`는 CUDA, 사용 가능한 Apple MPS, CPU 순으로 선택한다. 한 GPU만 노출하려면 `CUDA_VISIBLE_DEVICES=0`처럼 설정한다. Bedrock 운영에는 IAM 역할을 권장하며 브라우저에 어떤 키도 넣지 않는다.

## OpenDART 수집과 색인

OpenDART 공식 API만 사용한다. 키가 없으면 명령은 한국어 안내와 함께 종료하며 라이브 결과를 만들지 않는다.

```bash
python -m dart_chat.cli resolve-companies
python -m dart_chat.cli crawl --company 005930 --year 2025
python -m dart_chat.cli crawl-structured --company 005930 --year 2025
python -m dart_chat.cli parse --company 005930 --year 2025
python -m dart_chat.cli build-index --company 005930
python -m dart_chat.cli status
```

`bootstrap`은 회사 해석, 공시·정형 수집, 파싱, 색인을 순서대로 수행하며 `--company`, `--year`, `--limit`, `--dry-run`, `--force` 필터를 지원한다. 중단 후에는 검증된 파일을 재사용하고 `--force`일 때만 다시 받는다.

전체 수집 전 삼성전자와 SK하이닉스 2025년 파일럿을 완료한 후 실제 용량을 측정한다.

```bash
python -m dart_chat.cli storage-preflight
python -m dart_chat.cli bootstrap
```

최소 권장 여유는 250GB, 선호 개발 용량은 500GB다. 부족하면 파일럿을 보존하고 전체 수집만 중단한다. 자동 삭제는 하지 않는다.

## 정형 재무와 텍스트 데이터

계정은 `fnlttSinglAcntAll.json`, 지표는 `fnlttSinglIndx.json`에서 받아 원본 응답과 회사/연도별 정규화 JSONL을 함께 보존한다. EPS는 기본·희석을 구분하고 당기 값을 사용한다. 매출채권회전율은 정확한 활동성 지표만 사용하며 없으면 직접 계산하지 않고 확인 불가로 답한다.

공시 ZIP의 `.xml`, `.html`, `.htm`, `.xhtml`, `.txt`만 텍스트화한다. 스크립트/스타일을 제거하고 한국어, 제목, 단순 행형 표를 최대한 보존한다. 기본 청크는 1,800자, overlap 250자다. E5 passage/query prefix를 임베딩 시점에만 붙이며 원문 청크에는 저장하지 않는다.

## 평가와 품질 확인

```bash
pytest
ruff check .
python -m dart_chat.cli eval-live
```

오프라인 테스트는 fake embedder와 mock client로 회사 별칭, 보고기간, ZIP 경로 순회, 파싱, 청크 ID, NumPy 검색, 지표 CFS/OFS 우선순위, API, 패키징을 결정적으로 확인한다. `eval-live`의 회사 수치는 로컬 원본/정규화 값과 프로그램으로 비교하며 LLM 평가만으로 성공 처리하지 않는다. 자격 증명이 없으면 fixture 결과와 차단된 라이브 단계를 보고서에서 구분한다.

## 런타임 데이터 패키징

```bash
python -m dart_chat.cli package-runtime-data --archive
python -m dart_chat.cli verify-runtime-data \
  --path releases/dart-runtime-2023-2025-v1/runtime-data
```

패키저는 `catalog`, 정규화 `structured`, 회사별 `indexes`만 허용 목록으로 복사하고 `dataset_manifest.json`, `checksums.sha256`, 파일 inventory를 만든다. 기존 릴리스를 덮어쓰지 않으며 전체 검증 후 staging 디렉터리를 원자적으로 공개한다. 검증은 체크섬, 필수 파일, 회사/접수/청크 중복, JSON 가독성, 임베딩 dtype·차원·행 수·정규화, 모델 호환성, 원시 ZIP과 명백한 비밀 흔적 부재를 확인한다.

원본과 런타임 분리, rsync·비공개 객체 스토리지·rollback 절차는 [데이터 전송](docs/data-transfer.md)에 있다.

## Docker 배포

CPU가 기본이다.

```bash
export RUNTIME_DATA_HOST_PATH="$PWD/releases/dart-runtime-2023-2025-v1/runtime-data"
docker compose up --build
```

컨테이너는 비-root 사용자, 읽기 전용 root filesystem, capability 제거, `/tmp` tmpfs, 읽기 전용 데이터 마운트와 health check를 사용한다. 모델 캐시는 별도 마운트다. NVIDIA 드라이버와 NVIDIA Container Toolkit이 있는 서버에서는 다음 선택 구성을 쓴다.

```bash
docker compose -f docker-compose.yml -f docker-compose.cuda.yml up --build
```

정확한 모델 revision을 개발 서버에서 미리 받으려면 `python -m dart_chat.cli prefetch-embedding-model`을 실행한다. Compose는 기본적으로 쓰기 가능한 `model-cache` named volume을 사용한다. 사전 캐시는 `MODEL_CACHE_VOLUME=/절대/경로/model-cache`로 bind mount하며 다른 UID에서도 읽을 수 있어야 한다. 상세 절차는 [배포 문서](docs/deployment.md)에 있다.

## 웹사이트 연결

API는 `GET /`, `GET /api/health`, `GET /api/companies`, `POST /api/chat`을 제공한다. 데모는 순수 HTML/CSS/JavaScript이며 임의 답변에 `innerHTML`을 사용하지 않는다. 독립 웹사이트는 JSON 요청을 `fetch()`로 보내고 최근 대화를 매번 포함한다. 같은 도메인 reverse proxy가 권장되며 별도 도메인은 `CORS_ORIGINS`에 정확한 origin을 등록한다. 예제와 오류 처리는 [연동 문서](docs/integration.md)에 있다.

## 지원 범위와 알려진 제한

49개 회사를 지원하며 보완된 카탈로그에는 POSCO홀딩스, KB금융, NAVER, 신한지주가 포함된다. 실제 OpenDART corpCode 해석 단계에서는 각 6자리 종목코드를 기준으로 검증하고, 누락이나 불일치를 다른 회사로 대체하지 않는다. 회사 해석은 긴 별칭과 명시 종목코드를 우선하며 SK/LG/KT를 긴 회사명 내부에서 오인하지 않는다.

전체 목록은 `config/companies.json`이 단일 기준이다: 삼성전자, SK하이닉스, 삼성바이오로직스, LG에너지솔루션, 현대차, 기아, 셀트리온, 삼성SDI, LG화학, 삼성물산, 현대모비스, 하나금융지주, 카카오, 삼성화재, 메리츠금융지주, 고려아연, 포스코퓨처엠, HMM, LG전자, SK텔레콤, 삼성생명, 우리금융지주, 한화에어로스페이스, 크래프톤, KT&G, 두산에너빌리티, SK, 삼성전기, 카카오뱅크, LG, HD현대중공업, 한국전력, HD현대, 기업은행, 아모레퍼시픽, S-Oil, 포스코인터내셔널, 한화오션, 대한항공, 유한양행, KT, SK이노베이션, 삼성에스디에스, 하이브, GS, POSCO홀딩스, KB금융, NAVER, 신한지주.

그 밖의 MVP 제한은 다음과 같다.

- 2023~2025년 최종 정기보고서와 지정 회사만 지원한다.
- 복잡한 표는 텍스트 구조가 손실될 수 있고 PDF/HWP/이미지/스프레드시트는 검색하지 않는다.
- OpenDART 정형 API에 없는 지표를 계산하지 않는다.
- 웹 검색, reranker, 생성 후 grounding verifier가 없다.
- 인증, rate limiting, 대규모 확장, 모니터링, 완전한 클라우드 배포 인프라는 향후 과제다.
- 생성 답변은 공시 이해 보조이며 투자 판단이나 추천이 아니다.

문제가 생기면 먼저 runtime 검증 명령을 실행하고, `/api/health`의 데이터셋/모델/device/mode를 확인한다. 모델 접근 거부는 Bedrock region·model access·IAM 권한을, DART 오류는 키 설정·공식 상태 코드·요청 지연을 확인한다. 인덱스 모델/차원 불일치는 설정을 억지로 우회하지 말고 정확한 번들과 모델 cache를 다시 배포한다.
