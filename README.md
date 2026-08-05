# DART Chatbot — 한국어 OpenDART 공시 기반 RAG 챗봇

금융감독원 **OpenDART** 전자공시를 근거로, 국내 상장사의 재무·공시 질문에 한국어로 답하는 RAG(Retrieval-Augmented Generation) 챗봇입니다. 수치는 지어내지 않고 정형 데이터에서 직접 조회하며, 서술형 답변은 실제 공시 원문을 근거로 생성합니다.

> **핵심 설계 원칙:** 재무 수치는 LLM이 생성하지 않는다. EPS 같은 값은 로컬 정형 데이터에서 결정적으로 조회하고, LLM은 근거가 확보된 서술에만 사용한다. — 회계 도메인에서 환각(hallucination)을 통제하기 위한 선택입니다.

---

## 목차

- [주요 특징](#주요-특징)
- [아키텍처](#아키텍처)
- [4가지 응답 경로](#4가지-응답-경로)
- [프로젝트 구조](#프로젝트-구조)
- [빠른 시작](#빠른-시작)
- [API](#api)
- [기술 스택](#기술-스택)
- [데이터셋](#데이터셋)
- [개발 노트](#개발-노트)
- [한계와 향후 계획](#한계와-향후-계획)

---

## 주요 특징

- **수치 무결성** — EPS, 매출채권회전율 등 지원 지표는 LLM이 아니라 OpenDART 정형 데이터(XBRL)에서 직접 조회합니다. 데이터가 없으면 값을 추정하지 않고 명시적으로 보류합니다. 기본/희석 EPS를 구분하고, 연결(CFS) 기준을 우선하며 없을 때만 개별(OFS)로 대체합니다.
- **파생 재무비율 계산** — 부채비율·자기자본비율·유동비율·당좌비율·매출채권회전율을 IFRS 표준 계정코드로 회사 무관하게 조회한 뒤 **파이썬 코드로 계산**하고, 계산 과정(입력값·공식)을 함께 제시합니다. 필요한 원계정이 없으면 계산하지 않고 보류합니다. 지표 정의를 데이터 테이블로 분리해 새 지표를 몇 줄로 추가할 수 있습니다.
- **의도 기반 라우팅** — LLM 라우터가 질의 의도(수치 조회 / 용어 정의 / 공시 서술 / 일반 개념)를 분류해 답변 경로를 결정합니다. 같은 지표라도 "EPS가 뭐야?"(정의)와 "삼성전자 EPS"(수치)를 구분합니다.
- **LLM 백엔드 추상화** — 답변 생성을 `converse()` 인터페이스로 추상화해, AWS Bedrock과 로컬 오픈소스 LLM(sglang 서빙)을 환경변수(`LLM_BACKEND`)만으로 교체할 수 있습니다.
- **근거 기반 서술** — 회사별 벡터 인덱스에서 공시 청크를 검색하고, 원문을 근거로만 답합니다. 문맥에 없는 사실은 답하지 않습니다.
- **이식성** — 임베딩은 정규화된 NumPy `float32` 배열이라 GPU에서 만든 인덱스를 CPU 서버에서 그대로 읽을 수 있습니다.
- **Stateless API** — FastAPI 기반. 대화 맥락은 클라이언트가 관리하고 매 요청에 함께 전송합니다.

---

## 아키텍처

이 프로젝트는 **빌드(수집·색인)** 와 **서빙(질의응답)** 을 분리합니다. 무거운 수집·임베딩은 빌드 단계에서 한 번만 수행하고, 서빙은 완성된 데이터 번들만 읽어 가볍게 동작합니다.

```
[빌드 서버]  OpenDART 수집 → 파싱 → 청킹 → 임베딩 → 인덱스/정형 데이터 번들
                                                          │ (읽기 전용)
                                                          ▼
[서빙 서버]  질문 → 의도 라우팅 → 정형 조회 or 벡터 검색 → LLM 답변 생성
                                              (Bedrock 또는 로컬 오픈소스 LLM)
```

**질의 처리 흐름:**

```
사용자 질문 (POST /api/chat)
    │
    ▼
회사·종목코드·지표·연도 결정적 해석
    │
    ▼
LLM 라우터 + 규칙 기반 분기
    │
    ├─ 수치 조회 → 정형 데이터 직접 조회 / 파생비율 파이썬 계산 (LLM 미사용)
    ├─ 공시 서술 → 벡터 검색 → 원문 근거로 LLM 답변
    ├─ 일반 개념 → LLM 지식으로 설명 (공시 미사용)
    └─ 모호함    → 사용자에게 범위 재질문
    │
    ▼
한국어 답변 + 출처(공시 접수번호·DART 링크)
```

---

## 4가지 응답 경로

| 경로 | 사용 시점 | 답변 근거 |
|---|---|---|
| `structured_metric` | EPS·부채비율·매출채권회전율 등 지표의 값 | 정형 데이터 직접 조회 / 파생비율은 파이썬 계산 (LLM 미사용) |
| `text_rag` | 특정 회사의 사업·위험·연구개발 등 서술 | 공시 청크 벡터 검색 후 LLM이 원문 근거로 서술 |
| `general` | 유상증자·EPS 정의 등 일반 금융 개념 | LLM의 일반 지식 (공시 미사용) |
| `clarification` | 회사가 모호하거나 비교 대상이 과다할 때 | 추측 대신 범위 재질문 |

---

## 프로젝트 구조

```
src/dart_chat/
├── api.py               # FastAPI 앱, HTTP 엔드포인트, 미들웨어
├── chat_service.py      # 질의응답 오케스트레이션 (4경로 분기)
├── routing.py           # LLM 기반 질의 라우터 (공시 필요 여부·회사 해석)
├── metric_resolver.py   # 정형 지표 조회 + 파생 재무비율 계산 (부채비율 등)
├── embeddings.py        # 문장 임베딩 (sentence-transformers)
├── vector_store.py      # 회사별 NumPy 벡터 검색
├── bedrock_client.py    # Amazon Bedrock 호출 래퍼
├── sglang_client.py     # 로컬 오픈소스 LLM(sglang) 호출 래퍼 (Bedrock 대체)
├── prompts.py           # 라우터·답변 시스템 프롬프트
├── chunking.py          # 문서 청킹 (경계 인식 분할)
├── companies.py         # 회사 카탈로그 / 별칭·종목코드 해석
├── ingestion.py         # OpenDART 수집·파싱 파이프라인
├── structured_finance.py# 정형 재무 계정/지표 정규화
├── dart_client.py       # OpenDART API 클라이언트
├── models.py            # Pydantic 요청/응답 스키마
├── config.py            # 환경변수 기반 설정
├── validation.py        # 런타임 데이터 무결성 검증
├── runtime_packaging.py # 데이터 번들 패키징·체크섬
└── cli.py               # 빌드/운영 CLI

web/                     # 순수 HTML/CSS/JS 데모 UI + 임베드 위젯
tests/                   # 오프라인 테스트 (네트워크·AWS 불필요)
config/                  # 회사 카탈로그(companies.json)
docs/                    # 아키텍처·배포·연동 상세 문서
```

**기능별 핵심 위치:**

| 기능 | 파일 |
|---|---|
| 질의 라우팅 | [`routing.py`](src/dart_chat/routing.py) → `SourceRouter.route()` |
| 전체 흐름 제어 | [`chat_service.py`](src/dart_chat/chat_service.py) → `chat()` |
| 정형 지표·파생비율 | [`metric_resolver.py`](src/dart_chat/metric_resolver.py) → `detect_metric`, `_compute_ratio`, `DERIVED_RATIOS` |
| 임베딩 | [`embeddings.py`](src/dart_chat/embeddings.py) → `SentenceTransformerEmbedder` |
| 벡터 검색 | [`vector_store.py`](src/dart_chat/vector_store.py) → `search()` |
| LLM 답변 생성 | [`bedrock_client.py`](src/dart_chat/bedrock_client.py) / [`sglang_client.py`](src/dart_chat/sglang_client.py) → `converse()` |

---

## 빠른 시작

Python 3.11+ 필요. **mock 모드**는 네트워크·GPU·AWS·실데이터 없이 동작해 UI와 API 흐름을 바로 확인할 수 있습니다.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
cp .env.example .env

APP_MODE=mock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

브라우저에서 `http://localhost:8000` 접속, 또는:

```bash
curl -fsS http://localhost:8000/api/health
curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자의 EPS가 몇이야?"}]}'
```

**실데이터 + Bedrock 모드**로 실행하려면 검증된 런타임 데이터 번들과 AWS Bedrock 권한이 필요합니다. 상세 절차는 [`docs/TEAM_HANDOFF.md`](docs/TEAM_HANDOFF.md)를 참고하세요.

### 테스트

```bash
pytest          # 오프라인 테스트 (네트워크·자격증명 불필요)
ruff check .    # 정적 검사
```

---

## API

| Method | 경로 | 설명 |
|---|---|---|
| `GET` | `/` | 데모 웹 UI |
| `GET` | `/api/health` | 서비스·데이터·모델 상태 |
| `GET` | `/api/companies` | 지원 회사 목록 |
| `POST` | `/api/chat` | Stateless 대화 요청 |

**요청 예시:**

```json
{ "messages": [ { "role": "user", "content": "삼성전자와 SK하이닉스의 EPS를 비교해줘" } ] }
```

**응답 예시(요약):**

```json
{
  "answer": "...",
  "retrieval_mode": "structured_metric",
  "companies": [{ "name": "삼성전자", "stock_code": "005930" }],
  "sources": [{ "source_id": "S1", "report_name": "사업보고서 (2025.12)", "dart_url": "https://dart.fss.or.kr/..." }]
}
```

역할은 `user`/`assistant`만 허용하며, 마지막 메시지는 `user`여야 합니다. 요청 크기·메시지 수 제한과 CORS 허용 origin은 환경변수로 관리합니다.

---

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 백엔드 | Python 3.11, FastAPI, Uvicorn, Pydantic |
| 임베딩/검색 | sentence-transformers (`multilingual-e5-small`), NumPy 벡터 검색 |
| LLM | Amazon Bedrock (Claude) / 로컬 오픈소스 LLM (sglang 서빙, 예: Qwen) — `LLM_BACKEND`로 선택 |
| 데이터 | OpenDART API, XBRL 정형 재무, BeautifulSoup/lxml 파싱 |
| 배포 | Docker (CPU/CUDA 구성), 환경변수 기반 설정 |
| 품질 | pytest, ruff |

---

## 데이터셋

빌드 파이프라인으로 수집·정규화한 실제 공시 데이터 규모(2023~2025):

| 항목 | 규모 |
|---|---|
| 지원 회사 | 49개 상장사 |
| 정기공시(사업·반기·분기보고서) | 588건 |
| 검색용 청크 | 201,344개 |
| 정규화 재무 계정 | 228,263건 |
| 정규화 재무 지표 | 29,460건 |

정형 데이터는 IFRS 표준 계정코드(예: `ifrs-full_CurrentAssets`)로 저장되어, 회사별 표기 차이와 무관하게 동일 지표를 조회·계산할 수 있습니다.

---

## 개발 노트

- **개발 방식:** AI 코딩 도구(Claude/Codex)를 활용해 구현하고, 생성된 코드를 실제 API 응답·로그·브라우저로 직접 검증하는 절차를 거쳤습니다.
- **환각 통제:** 가장 위험한 재무 수치는 LLM 경로에서 원천 배제(정형 데이터 직접 조회)하고, 서술형 답변은 원문을 컨텍스트에 두어 검증 가능한 상태로 유지합니다.
- **빌드/서빙 분리:** 대규모 수집·임베딩을 서빙에서 분리해, 서비스 서버는 완성된 데이터 번들만 읽어 가볍고 안정적으로 동작합니다.

---

## 한계와 향후 계획

- **데이터 최신성:** 2023~2025 스냅샷 기반으로, 신규 공시는 수집 파이프라인 재실행 시 반영됩니다(실시간 아님).
- **지원 범위:** 현재 49개 상장사로 한정.
- **RAG 검색 품질 (개선 진행 중):** 공시 원문 청킹 시 표지·목차가 노이즈로 섞여 서술형 질의의 검색 정밀도가 떨어지는 것을 진단했습니다. 개선 방향으로 ① 재순위(reranker) 단계 추가 ② 임베딩 모델 업그레이드(BGE-M3) ③ 목차 구조 기반 섹션 청킹(Parent-Child)을 설계했습니다.

---

> ⚠️ 본 서비스는 공시 이해를 돕는 정보 제공 목적이며, 투자 자문이 아닙니다. 중요한 판단 전에는 원문 공시를 확인하세요.
