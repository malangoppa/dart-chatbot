# OpenDART RAG 챗봇 팀 공유·실행·배포 가이드

> 대상: 개발자가 아닌 팀원을 포함한 프로젝트 참여자  
> 기준 애플리케이션: `0.1.0`  
> 기준 데이터셋: `dart-2023-2025-v1`  
> 최종 실데이터 검증일: 2026-07-12

이 문서는 팀원이 프로젝트의 목적과 결과를 이해하고, GitHub 코드를 받아 mock 데모를 실행하거나, 별도로 전달받은 실제 데이터와 AWS 권한으로 실제 서비스를 시험하고 배포할 수 있도록 만든 인수인계 문서다.

## 빠른 찾아보기

- 전체 구조만 알고 싶다면 [1. 한눈에 보는 프로젝트](#1-한눈에-보는-프로젝트)와 [2. 아키텍처](#2-아키텍처)를 읽는다.
- 진행된 작업과 수집 결과는 [3. 완료된 작업과 산출물](#3-완료된-작업과-산출물)을 본다.
- 챗봇이 실제로 검증됐는지는 [4. 테스트 질문과 결과 검증](#4-테스트-질문과-결과-검증)을 본다.
- 5분 안에 데모를 실행하려면 [5. Git 코드만으로 mock 실행](#5-git-코드만으로-mock-실행)을 따른다.
- 실제 데이터로 시험하려면 [6. 실제 데이터와 Bedrock으로 실행](#6-실제-데이터와-bedrock으로-실행)을 따른다.
- 데이터 전달 담당자는 [7. 데이터 번들 전달](#7-데이터-번들-전달)을 본다.
- 서비스 배포 담당자는 [8. 서비스 배포](#8-서비스-배포)를 본다.
- 웹사이트 담당자는 [9. 웹사이트 연동](#9-웹사이트-연동)을 본다.
- 낯선 용어는 [14. 용어집](#14-용어집)에서 찾는다.
- 오류가 나면 [13. 문제 해결](#13-문제-해결)을 본다.

## 목차

1. [한눈에 보는 프로젝트](#1-한눈에-보는-프로젝트)
2. [아키텍처](#2-아키텍처)
3. [완료된 작업과 산출물](#3-완료된-작업과-산출물)
4. [테스트 질문과 결과 검증](#4-테스트-질문과-결과-검증)
5. [Git 코드만으로 mock 실행](#5-git-코드만으로-mock-실행)
6. [실제 데이터와 Bedrock으로 실행](#6-실제-데이터와-bedrock으로-실행)
7. [데이터 번들 전달](#7-데이터-번들-전달)
8. [서비스 배포](#8-서비스-배포)
9. [웹사이트 연동](#9-웹사이트-연동)
10. [API 명세](#10-api-명세)
11. [Git에 포함된 것과 포함되지 않은 것](#11-git에-포함된-것과-포함되지-않은-것)
12. [보안과 운영 주의사항](#12-보안과-운영-주의사항)
13. [문제 해결](#13-문제-해결)
14. [용어집](#14-용어집)
15. [제한사항과 향후 작업](#15-제한사항과-향후-작업)
16. [파일별 상세 안내와 근거](#16-파일별-상세-안내와-근거)

---

## 1. 한눈에 보는 프로젝트

이 프로젝트는 금융감독원 OpenDART에서 미리 수집한 49개 회사의 공시를 바탕으로 한국어 질문에 답하는 챗봇 MVP다. 회사별 사실과 수치는 로컬 데이터에서 찾고, 자연스러운 설명 작성에는 Amazon Bedrock의 생성형 AI를 사용한다. 실시간 웹 검색은 하지 않는다.

### 현재 상태

| 항목 | 상태 | 팀원이 알아야 할 점 |
|---|---|---|
| 소스 코드 | GitHub 공유 완료 | `main` 브랜치를 clone하면 된다. |
| mock 데모 | 즉시 실행 가능 | DART 키, AWS 권한, GPU, 실제 데이터가 필요 없다. |
| 실제 49개사 데이터 | 수집·색인·검증 완료 | 크기가 커서 Git에는 없으며 별도 전달해야 한다. |
| 실제 Bedrock 답변 | 라이브 호출 검증 완료 | 각 실행 환경에 승인된 AWS 권한이 필요하다. |
| CPU 서비스 | 검증 완료 | GPU가 없는 서비스 서버에서도 동작한다. |
| CUDA 서비스 | 단일 A100으로 검증 완료 | GPU는 선택 사항이며 한 장만 사용한다. |
| 웹사이트 연결 | API와 예제 구현 완료 | 기존 HTML에서 `fetch()`로 연결할 수 있다. |

### 가장 중요한 구분

1. **Git 코드만 받은 경우**: mock 모드로 UI, API, 회사 해석, EPS 비교 등의 동작을 시험할 수 있다.
2. **실제 데이터 번들까지 받은 경우**: 실제 OpenDART 기반 검색과 정형 재무 조회가 가능하다.
3. **실제 데이터와 AWS 권한을 모두 받은 경우**: 로컬 검색 결과를 Bedrock이 한국어 답변으로 만드는 전체 서비스를 시험할 수 있다.

실제 서비스 서버에는 DART API 키가 필요 없다. DART API 키는 새로운 공시를 다시 수집할 때만 빌드 서버에서 사용한다.

### 내 상황에 맞는 실행 경로

| 내 상황 | 따라갈 절차 |
|---|---|
| 코드와 UI를 빠르게 보고 싶다 | Git clone → [5. Git 코드만으로 mock 실행](#5-git-코드만으로-mock-실행) |
| 실제 회사 데이터로 Python 서버를 시험하고 싶다 | Git clone + runtime archive + AWS 권한 → [6. 실제 데이터와 Bedrock으로 실행](#6-실제-데이터와-bedrock으로-실행) |
| 서비스 서버에 컨테이너로 올리고 싶다 | 검증된 runtime directory + IAM role → [8. 서비스 배포](#8-서비스-배포) |

---

## 2. 아키텍처

### 2.1 쉬운 설명

이 챗봇은 질문을 받자마자 AI에게 전부 맡기지 않는다. 먼저 코드가 회사명, 종목코드, 연도, EPS 같은 정확한 지표를 찾아낸다. 그 다음 질문 종류에 따라 가장 안전한 자료원을 선택한다.

- 정확한 숫자는 로컬 OpenDART 정형 데이터에서 그대로 찾는다.
- 회사에 관한 서술형 질문은 로컬 공시에서 관련 문단을 검색한 뒤 Bedrock에 근거로 제공한다.
- 일반 금융 용어는 회사 공시를 찾지 않고 Bedrock이 설명한다.
- 질문이 모호하면 추측하지 않고 다시 질문한다.

### 2.2 요청 처리 흐름

```text
HTML 웹사이트 또는 데모 페이지
              │
              │ POST /api/chat
              ▼
        FastAPI 백엔드
              │
              ▼
결정적 전처리: 회사·종목코드·지표·연도 해석
              │
      ┌───────┼───────────────┬──────────────┐
      ▼       ▼               ▼              ▼
정확한 지표  회사별 질문      일반 금융 질문  모호한 질문
      │       │               │              │
      ▼       ▼               ▼              ▼
정형 JSONL   회사별 NumPy     Bedrock 지식    범위 재질문
직접 조회    벡터 검색         설명
      │       │
      │       ▼
      │   관련 공시 문단 + 출처
      │       │
      │       ▼
      │   Bedrock 근거 기반 답변
      └───────┴───────────────┬──────────────┘
                              ▼
              한국어 답변 + 처리 경로 + 출처
```

### 2.3 네 가지 답변 경로

| API의 `retrieval_mode` | 언제 사용하는가 | 값이나 설명의 출처 |
|---|---|---|
| `structured_metric` | EPS, 매출채권회전율처럼 지원되는 정확한 지표 | 로컬 OpenDART 정형 JSONL. 숫자를 LLM이 만들지 않는다. |
| `text_rag` | 특정 회사의 위험, 연구개발, 사업 내용 등 | 로컬 공시 문단을 검색하고 Bedrock이 해당 근거로 답한다. |
| `general` | 유상증자, 영업이익 등 일반 개념 | Bedrock의 일반 지식. 회사 공시를 사용하지 않는다. |
| `clarification` | 회사나 질문 범위가 모호하거나 비교 회사가 너무 많음 | 추측하지 않고 사용자에게 범위를 다시 묻는다. |

### 2.4 빌드 서버와 서비스 서버의 역할

| 빌드 서버 | 서비스 서버 |
|---|---|
| DART API로 원본과 정형 데이터를 수집 | 이미 만들어진 runtime bundle을 읽음 |
| ZIP을 안전하게 풀고 XML/HTML/TXT를 파싱 | 사용자 질문만 임베딩 |
| 문서를 작은 chunk로 나누고 전체 임베딩 생성 | 정형 값 조회 또는 NumPy 벡터 검색 |
| 인덱스 검증·평가·패키징 | Bedrock 호출과 HTTP API 제공 |
| DART API 키 필요 | DART API 키와 원본 ZIP 불필요 |

이 분리 덕분에 서비스 서버에서 대규모 수집과 색인을 반복할 필요가 없다. A6000/A100에서 만든 임베딩도 표준 NumPy `float32` 배열이므로 CPU 서버에서 읽을 수 있다.

### 2.5 실제 데이터 처리 과정

```text
OpenDART 공식 API
  → 원본 ZIP 보존 및 안전한 압축 해제
  → XML/HTML/TXT 텍스트 추출
  → 1,800자 chunk 생성(250자 overlap)
  → multilingual-e5-small 임베딩
  → 회사별 NumPy 인덱스
  → 정형 재무 JSONL과 함께 runtime bundle로 패키징
  → 서비스 서버에 읽기 전용 마운트
```

PDF, HWP/HWPX, 이미지, 스프레드시트 등은 빌드 서버에 보존할 수 있지만 이 MVP의 검색 인덱스에는 넣지 않는다.

---

## 3. 완료된 작업과 산출물

### 3.1 구현된 기능

- 49개 회사의 이름·영문명·별칭·6자리 종목코드 해석
- `SK`, `LG`, `KT`, `KT&G`처럼 짧은 별칭이 긴 회사명 내부에서 잘못 인식되지 않도록 처리
- 2023~2025 사업보고서, 반기보고서, 1분기·3분기보고서의 최종본 검색
- OpenDART 원본 ZIP 보존, 경로 순회 공격 차단, 전체 첨부 추출, SHA-256 기록
- XML/HTML/TXT 한국어 텍스트 추출, 문단 중심 chunk 생성, 결정적 chunk ID 생성
- OpenDART 정형 계정과 재무지표의 raw 응답 및 정규화 JSONL 저장
- 기본/희석 EPS 분리, CFS 우선 및 OFS fallback, 매출채권회전율 미존재 시 명시적 답변 보류
- E5 임베딩 생성, 회사별 NumPy 검색, 여러 회사의 근거 독립 확보
- Bedrock 라우터와 답변 생성기, 근거 라벨 `[S1]` 형식, 일반 설명과 공시 사실 분리
- Stateless FastAPI, 순수 HTML/CSS/JavaScript 데모, CORS 제한, 요청 크기 제한
- mock 모드, 실제 Bedrock 모드, CLI, 테스트, Docker CPU/CUDA 구성
- runtime bundle 패키징·체크섬·manifest·호환성 검증

### 3.2 실제 수집 및 색인 결과

| 항목 | 결과 |
|---|---:|
| 지원 회사 | 49개, corpCode 해석 누락 0 |
| 선택된 최종 정기공시 | 588건 |
| 원본 ZIP 다운로드 성공 | 582건 |
| OpenDART에 원문이 없어 실패한 건 | 6건 (`status 014`) |
| 사업보고서 | 143건 |
| 반기보고서 | 147건 |
| 분기보고서 | 292건 |
| 추출 및 RAG 대상 파일 | 778개 |
| 파싱 성공 / 실패 | 778 / 0 |
| 정규화 재무 계정 | 228,263건 |
| 정규화 재무 지표 | 29,460건 |
| OpenDART 데이터 없음 조합 | 438개 |
| 검색 chunk | 201,344개 |
| 회사별 인덱스 | 49개 |
| 전체 build data | 약 5.5GB |

원문 없음 6건은 코드 오류로 숨기지 않고 `artifacts/crawl_summary.json`에 접수번호와 OpenDART 오류를 기록했다.

### 3.3 임베딩과 런타임 결과

- 모델: `intfloat/multilingual-e5-small`
- 고정 revision: `614241f622f53c4eeff9890bdc4f31cfecc418b3`
- 차원: 384
- 저장 형식: 정규화된 NumPy `float32`
- runtime bundle: 1,327개 파일, 1,272,573,902 bytes(약 1.27GB, 십진 표기)
- 압축 archive: 약 423MB
- 검증한 체크섬: 1,326개
- Bedrock 검증 모델: `us.anthropic.claude-sonnet-4-6`

### 3.4 검토 과정에서 발견하고 고친 주요 문제

별도 리뷰에서 보고서 유형 오분류, 결합 EPS 분류, 대화 history, runtime 파일 권한, Docker 비밀 제외, 다중 회사 근거 보장, 요청 크기 우회, 설치 wheel의 웹 경로, checksum 경로 등을 발견해 수정했다. 전체 finding과 검증 결과는 [`REVIEW_REPORT.md`](../REVIEW_REPORT.md)에 있다.

이 인수인계 문서 자체도 별도 검수 루프를 거쳤다.

- Architect: 실제 코드·보고서·artifact를 읽고 목차와 독자별 실행 흐름 설계
- Critic: 비전공 팀원이 처음부터 따라 할 때 빠진 설명과 모호한 절차 검토
- Fact-checker: 수치, 경로, CLI, API, Docker, mock/Bedrock 동작을 구현과 줄 단위 대조
- Final architect: critic 수정 반영, runtime 직접 다운로드·검증·실행 흐름 재확인

이 과정에서 EPS의 Bedrock 미호출, mock API에 불필요한 `build-fixtures`, Docker의 AWS profile mount, broad EPS의 `metric_name`, 서버 기동 실패와 실행 중 503의 차이, archive checksum과 직접 다운로드 절차를 바로잡거나 보강했다.

---

## 4. 테스트 질문과 결과 검증

### 4.1 테스트가 실제로 수행됐는가?

그렇다. 단순히 화면이 열리는지만 확인한 것이 아니라 다음 네 층으로 검증했다.

1. **오프라인 자동 테스트**: 네트워크·AWS·DART·GPU 없이 회사 해석, ZIP 보안, 파싱, 검색, 재무 조회, API, 패키징을 검증했다.
2. **실제 OpenDART 검증**: 49개사 실제 수집·파싱·정형 재무·인덱스를 생성하고 산출물 수와 무결성을 검사했다.
3. **실제 Bedrock 평가**: 일반 질문과 공시 RAG 답변은 실제 Converse API로 호출했다. EPS는 같은 `bedrock` 모드 서비스 안에서 Bedrock을 거치지 않는 로컬 정형 경로로 검증했다.
4. **서비스 이식성 검증**: raw build data 없이 패키지된 데이터만 읽기 전용으로 마운트해 CPU와 단일 A100 컨테이너를 시험했다.

자동 테스트 결과는 `23 passed`, Ruff 정적 검사 결과는 `All checks passed`였다.

### 4.2 실제 평가 질문 9개

아래 질문은 `python -m dart_chat.cli eval-live` 평가 집합에 포함되어 실제 데이터로 실행됐다.

| 질문 | 선택된 경로 | 확인한 내용 |
|---|---|---|
| 삼성전자의 EPS가 몇이야? | `structured_metric` | 회사, 2025년, 기본·희석 EPS, 보고서와 출처 |
| 삼성전자의 eps가 몇이야? | `structured_metric` | 영문 소문자 별칭도 같은 지표로 해석 |
| 삼성전자의 기본주당이익과 희석주당이익을 알려줘. | `structured_metric` | 기본과 희석 값을 분리 |
| 삼성전자의 매출채권 회전율이 몇이야? | `structured_metric` | 데이터가 없을 때 값을 만들지 않고 답변 보류 |
| 삼성전자와 SK하이닉스의 EPS를 비교해줘. | `structured_metric` | 두 회사 모두 독립 조회되고 누락되지 않음 |
| 삼성전자의 주요 사업 위험을 알려줘. | `text_rag` | 삼성전자 공시 source 4개 제공과 인용 |
| 삼성전자와 SK하이닉스의 연구개발 관련 내용을 비교해줘. | `text_rag` | 두 회사 모두 근거에 기여, source/chunk 8개 |
| 유상증자가 뭐야? | `general` | DART를 사용하지 않는 일반 설명 |
| 영업이익과 순이익의 차이가 뭐야? | `general` | DART를 사용하지 않는 일반 설명 |

### 4.3 정확한 EPS 질문의 결과와 검증 방식

실제 평가 결과:

| 회사 | 기간/보고서 | 재무 기준 | 기본 EPS | 희석 EPS | 출처 수 |
|---|---|---|---:|---:|---:|
| 삼성전자 | 2025 사업보고서 | CFS | 6605 KRW | 6603 KRW | 2 |
| SK하이닉스 | 2025 사업보고서 | CFS | 62044 KRW | 60378 KRW | 2 |

삼성전자 질문의 실제 결정적 답변 형식은 다음과 같았다.

```text
OpenDART 정형 재무 데이터 조회 결과입니다.
- 삼성전자: 2025년 사업보고서 (2025.12), CFS 기준 기본주당이익 6605 KRW
- 삼성전자: 2025년 사업보고서 (2025.12), CFS 기준 희석주당이익 6603 KRW
※ 제공 정보는 투자 권유가 아닙니다.
```

이 결과는 LLM에게 “맞는 것 같은가?”라고 평가시킨 것이 아니다. 단위 테스트, `eval-live`의 프로그램 assertion, raw↔normalized 대조와 생성 artifact 확인을 합쳐 다음 항목을 검증했다.

- 단위 테스트: `삼성전자`→`005930`, 다중 회사 집합, CFS 우선, 기본/희석 구분
- `eval-live`: `structured_metric` 경로, 회사 존재, 최신 2025년, 로컬 값의 답변 포함, source 존재, 누락 지표 abstention
- raw 대조: 답변에 사용한 네 EPS 값이 정규화 JSONL과 원본 OpenDART raw 응답에서 정확히 같은지 확인
- artifact 확인: 보고서, 접수번호, DART URL, 두 회사 source가 구조화되어 기록됐는지 확인

원본↔정규화 비교 4개 값은 모두 통과했다. 상세 기계 판독 결과는 [`artifacts/eval_results.json`](../artifacts/eval_results.json)에 있다.

### 4.4 없는 지표를 어떻게 검증했는가

`삼성전자의 매출채권 회전율이 몇이야?`는 2025년 로컬 OpenDART 정형 지표에 값이 없었다. 시스템은 임의 계산이나 모델 기억을 사용하지 않고 다음처럼 답했다.

```text
수집된 OpenDART 정형 재무지표에서 해당 기간의 매출채권회전율을 확인할 수 없습니다.
```

평가 코드는 값이 없을 때 `확인할 수 없습니다`라는 명시적 답변 보류가 있는지 확인했다. 이는 그럴듯한 숫자를 만들어내는 환각을 막기 위한 테스트다.

### 4.5 텍스트 RAG를 어떻게 검증했는가

`삼성전자와 SK하이닉스의 연구개발 관련 내용을 비교해줘.` 평가에서:

- 삼성전자와 SK하이닉스의 종목코드가 모두 해석됐다.
- 회사별 검색이 독립적으로 수행됐다.
- 총 8개의 chunk/source가 제공됐다.
- 두 종목코드 모두 검색 근거에 포함됐다.
- 최종 답변에 제공된 source ID 인용이 존재했다.
- source에는 회사, 보고서, 접수일, 접수번호, 파일명, DART URL, chunk ID가 기록됐다.

사업 위험 질문에는 삼성전자 source 4개가 반환됐다. 검색 문맥이 구체적 내용을 충분히 제공하지 못한 부분은 확인 불가로 표시하고, 일반적 설명은 공시 확인 사실과 분리했다.

다만 이 MVP에는 별도의 생성 후 grounding verifier가 없다. 즉, source 존재·회사별 기여·인용 여부는 규칙으로 확인하지만 모든 자연어 문장을 또 다른 모델이 재검증하지는 않는다.

실제 R&D 비교 답변에는 다음과 같은 내용이 포함됐다. 아래는 전체 답변 중 짧은 발췌이며, 전체 내용과 source 배열은 `artifacts/eval_results.json`에 있다.

```text
삼성전자 vs SK하이닉스 R&D 비교 분석

삼성전자 2025년 연간 R&D비용 총계:
37조 7,548억원 (37,754,815백만원), 매출액 대비 11.3% [S3]

SK하이닉스:
공시 문맥에서 연구개발 조직 구조에 대한 상세 내용은 확인할 수 없음
```

이 평가의 source 예에는 삼성전자 2025 사업보고서 접수번호 `20260310002820`과 양사의 여러 분기·반기보고서가 포함됐다. 자동 검사는 양사 종목코드가 모두 source에 있는지와 source ID 인용 여부를 확인했다. 개별 자연어 주장 전체의 의미 일치까지 자동 보증한 것은 아니므로 원문 링크와 source를 함께 제공한다.

### 4.6 일반 질문 결과 예시

`유상증자가 뭐야?`는 `retrieval_mode=general`, `use_dart=false`, source 0개로 실행됐고 실제 Bedrock 답변에는 다음 설명이 포함됐다.

```text
기업이 새로운 주식을 발행하고, 투자자로부터 돈을 받고
그 주식을 파는 방식으로 자본금을 늘리는 것입니다.
```

이 테스트는 회사별 DART 검색이 실행되지 않는지와 일반 경로가 선택되는지를 확인한다. 일반 회계 설명의 모든 문장을 별도 정답 데이터로 채점하지는 않는다.

### 4.7 재현용 품질 명령

```bash
pytest
ruff check .
```

`eval-live`는 raw OpenDART build data와 build index까지 있는 **개발 서버용** 평가다. runtime bundle만 받은 서비스 팀원은 대신 [6.5 서비스 스모크 테스트](#65-실제-서비스-스모크-테스트)를 사용해야 한다.

---

## 5. Git 코드만으로 mock 실행

### 5.1 준비물

- Git
- Python 3.11 이상
- 약간의 Python 패키지 설치 공간
- 패키지 설치를 위한 인터넷 연결

AWS 계정, DART API 키, GPU, 실제 데이터는 필요 없다. 시스템 Python에 설치하지 않고 사용자 디렉터리의 가상환경을 사용하므로 root 권한도 필요 없다.

### 5.2 코드 받기와 설치

```bash
git clone https://github.com/sumin-statqt/DartChatbot.git
cd DartChatbot
git checkout v0.1.0
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
```

Windows PowerShell에서는 가상환경 활성화만 다음처럼 다르다.

```powershell
.venv\Scripts\Activate.ps1
```

`v0.1.0`은 이 문서와 함께 검증한 재현 기준 tag다. 최신 개발 상태가 필요하면 `main`을 사용하되 결과가 달라질 수 있다. 저장소가 비공개로 전환되면 GitHub 계정 인증 또는 읽기 권한이 필요하다.

### 5.3 mock 서버 시작

```bash
APP_MODE=mock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

Windows PowerShell:

```powershell
$env:APP_MODE="mock"
uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

브라우저에서 `http://localhost:8000`을 연다. 화면의 mock 표시와 함께 삼성전자·SK하이닉스 fixture 질문을 시험할 수 있다. mock 답변은 실제 최신 OpenDART 결과라고 해석하면 안 된다.

mock API는 코드 안에 있는 deterministic fixture를 사용하므로 `build-fixtures` 실행이 필요 없다. 해당 CLI는 패키징·색인 실습용 별도 fixture build data를 만드는 명령이다. 이를 실습하려면 실제 build data와 섞이지 않도록 빈 임시 경로를 사용한다.

```bash
BUILD_DATA_DIR=/tmp/dart-chat-fixtures \
  python -m dart_chat.cli build-fixtures
```

### 5.4 API 확인

```bash
curl -fsS http://localhost:8000/api/health
curl -fsS http://localhost:8000/api/companies
curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자와 SK하이닉스의 EPS를 비교해줘."}]}'
```

### 5.5 코드 품질 확인

```bash
pytest
ruff check .
```

일반 테스트는 네트워크 호출을 차단하므로 AWS나 DART 자격 증명이 없어도 통과해야 한다.

---

## 6. 실제 데이터와 Bedrock으로 실행

### 6.1 데이터와 AWS 권한만 있으면 가능한가?

가능하다. 정확히는 다음 네 가지가 필요하다.

1. GitHub의 애플리케이션 코드
2. 별도로 전달받은 검증 완료 runtime data
3. Amazon Bedrock 모델 사용 권한이 있는 IAM role 또는 각 팀원의 승인된 AWS 자격 증명
4. `intfloat/multilingual-e5-small`의 정확한 revision을 처음 내려받을 인터넷 연결, 또는 별도로 전달받은 model cache

서비스 실행에는 원본 ZIP, 전체 build data, DART API 키가 필요 없다.

### 6.2 실제 데이터의 현재 위치와 용량

개발 서버 기준 위치:

```text
/data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1/
├── runtime-data/                              약 1.27GB
└── ...

/data1/zxcv581/project/dart/releases/
└── dart-runtime-2023-2025-v1.tar.gz          약 423MB
```

정확한 runtime 파일 합계는 1,272,573,902 bytes, 1,327개 파일이다. archive와 release 디렉터리는 `.gitignore` 대상이므로 GitHub에는 없다. 팀원이 실제 서비스를 시험하려면 소유자가 archive를 비공개 채널로 전달해야 한다.

archive와 압축 해제된 bundle만 동시에 보관해도 약 1.7GB가 필요하다. 여기에 Python 패키지 또는 Docker image, E5 model cache와 임시 공간이 별도로 필요하다. 환경마다 크기가 달라 총량을 고정값으로 말하지 않으며, 전달 전후 `df -h`와 `du -sh`로 충분한 여유를 확인한다.

### 6.3 전달받은 archive 풀기

Git 저장소 루트에 archive를 놓았다고 가정한다.

```bash
mkdir -p releases
tar -xzf dart-runtime-2023-2025-v1.tar.gz -C releases
find releases/dart-runtime-2023-2025-v1 -maxdepth 2 -type f | head
```

압축 구조에 따라 최종 경로가 다음과 같은지 확인한다.

```text
releases/dart-runtime-2023-2025-v1/runtime-data/
├── catalog/
├── structured/
├── indexes/
├── dataset_manifest.json
└── checksums.sha256
```

### 6.4 실행 전에 데이터 검증

```bash
source .venv/bin/activate
python -m dart_chat.cli verify-runtime-data \
  --path releases/dart-runtime-2023-2025-v1/runtime-data
```

이 명령은 체크섬, 49개 회사, 49개 인덱스, chunk/embedding 행 수, dtype·차원·정규화, manifest, 금지 raw ZIP과 명백한 비밀 흔적을 검사한다. 실패하면 검사를 우회하지 말고 archive를 다시 받아야 한다.

### 6.5 실제 서비스 환경 설정

`.env.example`을 `.env`로 복사한 뒤 아래 항목을 환경에 맞게 설정한다. 실제 자격 증명은 문서, Git, Slack, 브라우저 JavaScript에 넣지 않는다.

```dotenv
APP_MODE=bedrock
RUNTIME_DATA_DIR=./releases/dart-runtime-2023-2025-v1/runtime-data

AWS_REGION=<Bedrock 모델을 사용할 AWS 리전>
BEDROCK_MODEL_ID=<접근 권한이 있는 Bedrock model 또는 inference profile ID>
BEDROCK_ROUTER_MODEL_ID=
BEDROCK_ANSWER_MODEL_ID=

EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
EMBEDDING_DEVICE=cpu
MODEL_CACHE_DIR=./model-cache
HF_HOME=./model-cache
```

AWS 인증은 다음 우선순위를 권장한다.

- 서비스 서버: 해당 서버/컨테이너에 연결된 최소 권한 IAM role
- Python을 직접 실행하는 개발 PC: 본인의 AWS profile 또는 조직이 승인한 단기 자격 증명. profile을 쓰면 `.env`의 `AWS_PROFILE`에 profile 이름을 지정한다.
- Bedrock API key를 지원하는 환경: `AWS_BEARER_TOKEN_BEDROCK` 환경 변수. 이 값도 비밀이다.

`AWS_PROFILE` 이름만 Docker 컨테이너에 전달해도 호스트의 `~/.aws` 파일이 자동으로 보이지는 않는다. Docker 서비스는 IAM role 또는 bearer token을 우선 사용한다. 로컬 profile이 꼭 필요하면 아래와 같은 별도 override 파일을 만들고 자격 증명 디렉터리를 읽기 전용으로 마운트한다. 이 파일에는 key 값이 아니라 경로만 기록한다.

```yaml
# docker-compose.aws-profile.yml
services:
  api:
    volumes:
      - ${HOME}/.aws:/home/app/.aws:ro
```

```bash
AWS_PROFILE=<profile-name> docker compose \
  -f docker-compose.yml \
  -f docker-compose.aws-profile.yml \
  up --build -d
```

컨테이너의 비-root 사용자(UID 10001)가 마운트된 profile을 읽을 수 있어야 한다. 조직 보안 정책상 이를 허용하지 않으면 profile 파일 권한을 느슨하게 바꾸지 말고 IAM role 또는 승인된 다른 인증 방식을 사용한다.

AWS CLI가 설치된 개발 PC에서는 서버 시작 전에 다음 명령으로 현재 profile의 계정·role을 확인할 수 있다. 이 명령은 Bedrock 모델 권한까지 보증하지 않으므로 실제 일반 질문 스모크 테스트도 수행해야 한다.

```bash
AWS_PROFILE=<profile-name> aws sts get-caller-identity
```

장기 access key와 secret key를 `.env`에 직접 저장하지 않는다.

프로젝트에서 검증한 모델은 `us.anthropic.claude-sonnet-4-6`이지만, 계정·리전에서 해당 inference profile 접근이 허용되어야 한다. 모델 ID를 코드에 하드코딩하지 않은 이유는 계정마다 접근 가능한 모델이 다를 수 있기 때문이다.

### 6.6 로컬에서 실제 서버 시작

```bash
APP_MODE=bedrock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

처음 실행할 때 E5 임베딩 모델을 내려받을 수 있다. 제한망이라면 데이터 전달자에게 exact revision model cache도 별도로 요청하고 `MODEL_CACHE_DIR`와 `HF_HOME`을 해당 경로로 지정한다.

### 6.7 실제 서비스 스모크 테스트

다른 터미널에서 다음 순서로 확인한다.

```bash
curl -fsS http://localhost:8000/api/health

curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"유상증자가 뭐야?"}]}'

curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자의 EPS가 몇이야?"}]}'

curl -fsS -X POST http://localhost:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자와 SK하이닉스의 연구개발 관련 내용을 비교해줘."}]}'
```

확인 기준:

- health의 `status`가 `ready`, `runtime_data_valid`가 `true`인가
- 일반 질문은 `retrieval_mode=general`, `use_dart=false`인가
- EPS는 `structured_metric`, 2025년, 회사와 source가 반환되는가
- R&D 비교는 `text_rag`이며 두 회사 source가 모두 있는가
- 모든 응답과 source에 비밀값이 노출되지 않는가

health의 `ready`는 runtime data와 모델 설정이 호환되어 서버가 준비됐다는 뜻이지, Bedrock 호출 권한까지 사전 검증했다는 뜻은 아니다. `유상증자가 뭐야?` 같은 실제 일반 질문이 성공해야 Bedrock 인증·모델 접근까지 확인된다.

`eval-live`는 전체 raw build data가 있는 개발 서버용이다. runtime bundle만 전달받은 팀원은 위 API 스모크 테스트를 사용한다.

---

## 7. 데이터 번들 전달

### 7.1 권장 전달 대상

일반 서비스 시험에는 다음 하나만 필수다.

```text
dart-runtime-2023-2025-v1.tar.gz   약 423MB
```

서비스 서버가 Hugging Face에서 모델을 내려받을 수 없다면 exact revision model cache도 별도로 전달한다. model cache는 runtime archive에 포함되어 있지 않다.

### 7.2 내 PC로 직접 내려받는 두 가지 방법

결론부터 말하면 다음 개발 서버 디렉터리의 **내용 전체**를 내려받으면 실제 서비스 데이터로 사용할 수 있다.

```text
/data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1/runtime-data/
```

`runtime-data/` 아래의 일부 회사나 일부 파일만 선택하지 말고 디렉터리 전체를 그대로 유지해야 한다. 내부 파일 간 순서와 checksum이 맞아야 하기 때문이다. 이 디렉터리만으로 서비스 실행은 가능하지만, 전달용 manifest와 archive checksum까지 보존하려면 상위 `dart-runtime-2023-2025-v1/` release 전체를 받는 것이 더 좋다.

#### 방법 A: 압축 archive 다운로드 — 권장

압축 파일은 약 423MB라서 약 1.27GB의 풀린 디렉터리를 파일별로 전송하는 것보다 간단하다. **내 로컬 PC 터미널에서** 다음을 실행한다. `<USER>`와 `<DEVELOPMENT_SERVER>`는 실제 SSH 사용자와 서버 주소로 바꾼다.

```bash
cd "$HOME/DartChatbot"
mkdir -p incoming releases

scp <USER>@<DEVELOPMENT_SERVER>:/data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1.tar.gz \
  incoming/
scp <USER>@<DEVELOPMENT_SERVER>:/data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1.tar.gz.sha256 \
  incoming/

cd incoming
sha256sum -c dart-runtime-2023-2025-v1.tar.gz.sha256
tar -xzf dart-runtime-2023-2025-v1.tar.gz -C ../releases
cd ..
```

Windows에서는 PowerShell의 `scp`/`tar` 또는 WinSCP 같은 SFTP 도구로 두 파일을 `DartChatbot\incoming`에 받고 압축을 풀 수 있다. checksum 검증 도구를 사용할 수 없는 GUI 환경이라면 파일을 임의 수정하지 말고, 가능하면 WSL 또는 Git Bash에서 위 명령을 실행한다.

완료 후 권장 구조:

```text
DartChatbot/
├── src/
├── docs/
├── .env
└── releases/
    └── dart-runtime-2023-2025-v1/
        ├── inventory.json
        ├── release_manifest.json
        └── runtime-data/
            ├── catalog/
            ├── structured/
            ├── indexes/
            ├── dataset_manifest.json
            └── checksums.sha256
```

#### 방법 B: `runtime-data/` 디렉터리를 직접 복사

archive 대신 디렉터리를 직접 받을 수도 있다. 중단 후 재개와 다수 파일 전송에는 `rsync`가 적합하다. **내 로컬 PC의 Git 저장소 루트에서** 실행한다.

```bash
mkdir -p releases/dart-runtime-2023-2025-v1/runtime-data

rsync -avh --progress --partial \
  <USER>@<DEVELOPMENT_SERVER>:/data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1/runtime-data/ \
  releases/dart-runtime-2023-2025-v1/runtime-data/
```

끝의 `/`는 디렉터리 자체를 한 번 더 중첩하지 않고 그 내용을 복사하기 위해 중요하다. 복사 후 다음처럼 `dataset_manifest.json`이 정확히 한 단계 아래에 있어야 한다.

```text
releases/dart-runtime-2023-2025-v1/runtime-data/dataset_manifest.json
```

다음처럼 `runtime-data/runtime-data/`가 생겼다면 경로가 한 단계 중복된 것이므로 실행 설정을 하기 전에 디렉터리 구조를 바로잡는다.

### 7.3 다운로드한 데이터를 코드에 연결하고 실행

어떤 위치에 내려받아도 가능하지만, 위와 같이 Git 저장소의 `releases/dart-runtime-2023-2025-v1/runtime-data`에 두는 것을 권장한다. `releases/`는 Git에서 무시되므로 실수로 커밋되지 않는다.

먼저 가상환경에서 검증한다.

```bash
cd "$HOME/DartChatbot"
source .venv/bin/activate

python -m dart_chat.cli verify-runtime-data \
  --path "$PWD/releases/dart-runtime-2023-2025-v1/runtime-data"
```

`.env`에서 같은 경로를 지정한다. Git 저장소 안에 놓았다면 상대 경로가 이식하기 쉽다.

```dotenv
APP_MODE=bedrock
RUNTIME_DATA_DIR=./releases/dart-runtime-2023-2025-v1/runtime-data
EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
EMBEDDING_DEVICE=cpu
```

AWS 리전·Bedrock 모델·인증을 [6.5 실제 서비스 환경 설정](#65-실제-서비스-환경-설정)대로 준비한 다음 실행한다.

```bash
APP_MODE=bedrock uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000
```

Docker로 실행할 때는 같은 최종 디렉터리를 지정한다.

```bash
export RUNTIME_DATA_HOST_PATH="$PWD/releases/dart-runtime-2023-2025-v1/runtime-data"
docker compose up --build -d
curl -fsS http://localhost:8000/api/health
```

다른 위치에 데이터를 저장했다면 `RUNTIME_DATA_DIR`와 `RUNTIME_DATA_HOST_PATH`만 그 실제 경로로 바꾼다. 소스 코드를 수정할 필요는 없다.

### 7.4 왜 GitHub에 올리지 않는가

- 압축 전 runtime data가 약 1.27GB로 소스 코드 저장소에 부적합하다.
- 임베딩 배열과 정형 데이터는 코드와 별도 버전으로 교체·rollback해야 한다.
- 원본 공시와 build data는 서비스에 필요 없고 크기만 키운다.
- AWS/DART 자격 증명과 model cache는 Git에 들어가면 안 된다.

### 7.5 안전한 전달 방법

같은 조직 서버라면 `rsync`를 권장한다.

```bash
rsync -avh --progress \
  /data1/zxcv581/project/dart/releases/dart-runtime-2023-2025-v1/ \
  user@service-server:/srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/
```

또는 접근 제한된 조직용 파일 저장소/비공개 객체 스토리지에 archive를 올리고, 필요한 팀원에게만 짧은 수명의 다운로드 권한을 준다. 공개 GitHub Release나 공개 URL은 피한다.

현재 생성된 archive의 SHA-256은 다음과 같다.

```text
01e03f1eaf0821e6ae8671ab039b64c50ed4d616ad70e5fc1b73e55826f12d19  dart-runtime-2023-2025-v1.tar.gz
```

전달자는 archive 옆에 checksum 파일을 만든다.

```bash
sha256sum dart-runtime-2023-2025-v1.tar.gz \
  > dart-runtime-2023-2025-v1.tar.gz.sha256
```

수신자는 두 파일을 같은 디렉터리에 놓고 압축을 풀기 전에 확인한다.

```bash
sha256sum -c dart-runtime-2023-2025-v1.tar.gz.sha256
```

`OK`가 아니면 압축을 풀거나 실행하지 말고 다시 전송한다. 다른 시점에 새로 패키징한 archive는 같은 데이터셋 이름이어도 gzip metadata 때문에 archive hash가 달라질 수 있으므로 전달자가 함께 제공한 sidecar 값을 기준으로 한다.

### 7.6 전달 후 확인

수신자는 반드시 다음을 실행한다.

```bash
python -m dart_chat.cli verify-runtime-data \
  --path /전달받은/경로/dart-runtime-2023-2025-v1/runtime-data
```

체크섬이 실패하면 일부 파일만 수동 수정하지 말고 archive 전체를 다시 전달한다.

---

## 8. 서비스 배포

### 8.1 배포 전 체크리스트

- [ ] Git `main` 코드가 준비됨
- [ ] 검증 완료 runtime bundle이 서비스 서버에 있음
- [ ] `verify-runtime-data`가 성공함
- [ ] Bedrock IAM 권한과 리전·모델 ID가 준비됨
- [ ] E5 모델 온라인 다운로드 또는 exact revision cache가 준비됨
- [ ] 공개 서비스라면 HTTPS reverse proxy, 사용자 인증, rate limit 방안을 별도로 준비함
- [ ] 웹사이트 origin에 맞게 `CORS_ORIGINS`를 제한함

### 8.2 CPU Docker 배포

CPU가 기본이고 GPU는 필수가 아니다. `.env`에 `APP_MODE=bedrock`, AWS, Bedrock, embedding revision을 설정한 뒤:

```bash
export RUNTIME_DATA_HOST_PATH="$PWD/releases/dart-runtime-2023-2025-v1/runtime-data"
docker compose up --build -d
docker compose ps
curl -fsS http://localhost:8000/api/health
```

컨테이너는 runtime data를 `/app/runtime-data:ro`로 읽기 전용 마운트한다. root filesystem도 읽기 전용이고 비-root 사용자로 실행하며 Linux capability를 제거한다. Docker 자체를 사용할 권한이나 설치는 서버 관리자에게 요청해야 할 수 있지만 컨테이너 내부 애플리케이션은 root로 실행되지 않는다.

AWS 인증은 실행 방식에 따라 다르다. EC2/ECS 등에서는 서비스 IAM role이 권장된다. bearer token은 환경 변수로만 전달한다. 개발 PC의 `AWS_PROFILE`을 Docker에서 사용하려면 [6.5의 읽기 전용 profile mount](#65-실제-서비스-환경-설정)가 추가로 필요하다. profile 이름만 설정해서는 호스트 자격 증명 파일이 컨테이너로 전달되지 않는다.

### 8.3 온라인 모델 cache와 사전 cache

온라인 첫 실행은 Compose의 `model-cache` named volume에 모델을 저장한다. 제한망에서 미리 받으려면 개발 서버에서:

```bash
MODEL_CACHE_DIR=./model-cache HF_HOME=./model-cache \
  python -m dart_chat.cli prefetch-embedding-model
chmod -R a+rX ./model-cache
```

서비스 서버에서 사전 cache 경로를 지정한다.

```bash
export MODEL_CACHE_VOLUME="/절대/경로/model-cache"
docker compose up --build -d
```

### 8.4 선택적 CUDA 배포

NVIDIA driver와 NVIDIA Container Toolkit이 설치된 서버에서만 사용한다.

```bash
CUDA_VISIBLE_DEVICES=0 docker compose \
  -f docker-compose.yml \
  -f docker-compose.cuda.yml \
  up --build -d
```

한 GPU만 지원 경로로 사용한다. GPU 환경 문제가 있으면 인덱스를 다시 만들지 말고 CPU 구성으로 실행할 수 있다.

### 8.5 운영 확인과 rollback

배포 후 health, 회사 수, 일반 질문, EPS, 두 회사 RAG를 순서대로 확인한다. 새 데이터 버전은 기존 디렉터리를 덮어쓰지 않고 새 버전 경로에 배치한다. 검증 후 `RUNTIME_DATA_HOST_PATH`만 새 버전으로 바꾸고 재시작한다. 문제가 생기면 이전 검증 완료 경로로 되돌린다.

이 MVP에는 사용자 인증, rate limiting, 운영 모니터링, 완전한 클라우드 인프라가 포함되지 않는다. 보완 없이 인터넷에 직접 공개하지 않는다.

---

## 9. 웹사이트 연동

웹사이트는 백엔드의 `POST /api/chat`을 호출한다. API는 stateless이므로 후속 질문 문맥을 유지하려면 브라우저가 최근 대화를 매번 함께 보낸다.

```js
const response = await fetch("https://api.example.com/api/chat", {
  method: "POST",
  headers: {"Content-Type": "application/json"},
  body: JSON.stringify({
    messages: [
      {role: "user", content: "삼성전자의 EPS가 몇이야?"}
    ]
  })
});

const payload = await response.json();
if (!response.ok) throw new Error(payload.detail ?? "챗봇 요청 실패");
answerElement.textContent = payload.answer;
```

임의의 assistant 답변을 `innerHTML`로 넣지 말고 `textContent`를 사용한다. 브라우저 JavaScript에 AWS 키나 DART 키를 절대 넣지 않는다.

배포 방식은 같은 도메인의 reverse proxy가 가장 단순하다. 웹사이트가 `https://example.com`이고 `/api/`를 내부 FastAPI로 전달하면 브라우저는 상대 URL `/api/chat`을 사용하고 CORS 문제를 줄일 수 있다. 별도 API 도메인을 사용하면 `.env`에 정확한 origin을 지정한다.

```dotenv
CORS_ORIGINS=https://example.com
```

자세한 예제는 [`docs/integration.md`](integration.md)에 있다.

---

## 10. API 명세

### 10.1 Endpoint

| Method | 경로 | 용도 |
|---|---|---|
| GET | `/` | 최소 데모 웹페이지 |
| GET | `/api/health` | 서비스·데이터·모델·device 상태 |
| GET | `/api/companies` | 지원 회사 49개 목록 |
| POST | `/api/chat` | Stateless 대화 요청 |

### 10.2 요청 예

```json
{
  "messages": [
    {"role": "user", "content": "삼성전자의 EPS가 몇이야?"}
  ]
}
```

허용 role은 `user`, `assistant`다. 최대 20개 메시지, 메시지당 8,000자, 전체 대화 32,000자, HTTP 본문 64KiB로 제한하며 알 수 없는 필드는 거부한다. 마지막 메시지는 `user`여야 한다.

### 10.3 주요 응답 필드

```json
{
  "answer": "...",
  "use_dart": true,
  "retrieval_mode": "structured_metric",
  "metric_name": "eps",
  "selected_fiscal_year": 2025,
  "companies": [
    {"name": "삼성전자", "stock_code": "005930"}
  ],
  "sources": [
    {
      "source_id": "S1",
      "corp_name": "삼성전자",
      "stock_code": "005930",
      "report_name": "사업보고서 (2025.12)",
      "receipt_date": "20260310",
      "receipt_number": "20260310002820",
      "source_filename": null,
      "dart_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260310002820"
    }
  ]
}
```

### 10.4 오류 처리

| 상태 | 의미 | 대응 |
|---|---|---|
| 200 + `clarification` | 회사가 모호하거나 비교 회사가 기본 5개를 넘음 | `answer`의 재질문에 따라 범위를 조정 |
| 400 | 잘못된 `Content-Length` 등 HTTP 요청 오류 | 요청 header 수정 |
| 413 | 요청이 64KiB를 초과 | 대화 history를 줄임 |
| 422 | JSON/role/필드 형식 오류 | 요청 schema 수정 |
| 503 | 실행 중 Bedrock 또는 lazy index 요청 오류 | 서버 로그, AWS 권한, 해당 회사 index 확인 |

runtime checksum, embedding manifest, 필수 모델 설정이 틀리면 endpoint가 열리기 전에 서버 기동 자체가 실패할 수 있다. 이때 `/api/health`가 열릴 것이라고 기대하지 말고 다음 로그를 확인한다.

```bash
docker compose logs api
```

---

## 11. Git에 포함된 것과 포함되지 않은 것

### GitHub에 포함됨

- Python 애플리케이션 코드와 CLI
- 테스트와 작은 deterministic fixture 생성 코드
- 49개 회사 설정
- HTML/CSS/JavaScript 데모
- Dockerfile과 CPU/CUDA Compose
- README, 아키텍처, 연동, 배포, 데이터 전송, 실행·평가·리뷰 보고서
- 수집·평가·패키징 결과를 요약한 작은 JSON artifact

### GitHub에 포함되지 않음

- `.env`, AWS/DART key 및 token
- 원본 공시 ZIP과 추출 문서
- 전체 정형 재무 데이터
- NumPy 임베딩과 회사별 인덱스
- `runtime-data/`와 release archive
- Hugging Face model cache와 모델 가중치
- 대용량 로그와 임시 파일

제외 규칙은 `.gitignore`와 `.dockerignore`에 있다. 팀 문서의 로컬 경로는 데이터 소유자가 archive를 찾기 위한 정보이며 Git clone만으로 해당 파일이 생기는 것은 아니다.

---

## 12. 보안과 운영 주의사항

- 어떤 key/token도 Git, 문서, issue, Slack, 이메일 본문, 브라우저 JavaScript에 복사하지 않는다.
- 서비스에서는 정적 AWS key보다 최소 권한 IAM role을 권장한다.
- DART key는 빌드 서버의 crawler에만 필요하며 서비스 서버로 전달하지 않는다.
- runtime archive는 비밀키를 포함하지 않지만 대규모 가공 데이터이므로 조직 정책에 맞춰 비공개 전달한다.
- 컨테이너 이미지에 runtime data, model cache, 자격 증명을 복사하지 않는다.
- runtime data는 읽기 전용으로 마운트하고 서비스 시작 시 manifest/checksum 호환성을 검증한다.
- CORS에 `*`를 사용하지 말고 실제 웹사이트 origin만 등록한다.
- HTTPS, 사용자 인증, rate limiting, 감사 로그, 모니터링을 추가하기 전 공개 인터넷에 직접 노출하지 않는다.
- 답변은 공시 이해를 돕는 정보이며 투자 권유가 아니다.

---

## 13. 문제 해결

### `runtime-data`가 없다는 오류

Git에는 runtime data가 없다. [7. 데이터 번들 전달](#7-데이터-번들-전달)에 따라 archive를 별도로 받아 풀고 `RUNTIME_DATA_DIR`를 맞춘다.

### manifest 또는 embedding model 불일치

서비스 설정은 다음 값을 정확히 사용해야 한다.

```text
EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
embedding dimension=384
```

검사를 우회하거나 다른 모델로 질문을 임베딩하면 검색 품질을 보장할 수 없으므로 서버가 의도적으로 시작을 거부한다.

### Bedrock authentication/model access 오류

- AWS 리전이 해당 모델/inference profile과 일치하는지 확인한다.
- IAM role/profile에 Bedrock Converse 호출 권한이 있는지 확인한다.
- 조직 계정에서 해당 모델 접근이 허용됐는지 확인한다.
- token을 파일이나 코드에 붙여 넣지 말고 표준 환경 변수 또는 IAM role로 제공한다.

### 모델 다운로드 오류

인터넷이 제한된 환경이면 `prefetch-embedding-model`로 만든 exact revision cache를 전달받고 `HF_HOME`과 `MODEL_CACHE_DIR`를 지정한다.

### Docker permission 오류

사용자는 root가 필요 없지만, 호스트에서 Docker daemon을 사용할 권한과 Docker 설치는 관리자 설정일 수 있다. 권한을 우회하지 말고 서버 관리자에게 요청하거나 Python 가상환경 실행을 사용한다.

### GPU 오류

GPU는 필수가 아니다. `.env`에서 `EMBEDDING_DEVICE=cpu`로 변경하고 기본 `docker-compose.yml`만 사용한다. 문서 인덱스를 다시 만들 필요는 없다.

### 답변에 원하는 회사 근거가 없음

지원 회사인지 `/api/companies`에서 확인한다. 한 요청의 회사 수 기본 제한은 5개다. RAG source에 요청한 모든 회사가 있는지 확인하고, 없으면 비교 범위를 줄이거나 더 구체적인 기간·주제를 질문한다.

---

## 14. 용어집

| 용어 | 쉬운 설명과 이 프로젝트에서의 의미 |
|---|---|
| OpenDART | 금융감독원의 공식 전자공시 API다. 이 프로젝트의 회사 공시와 정형 재무 수치 원천이다. |
| 공시 | 회사가 투자자와 시장에 공식적으로 공개하는 보고서다. 사업·반기·분기보고서를 수집했다. |
| 정형 데이터 | 계정명, 기간, 금액처럼 규칙적인 필드로 된 데이터다. EPS는 문장 검색이 아니라 이 데이터에서 직접 조회한다. |
| JSONL | 한 줄마다 JSON record 하나를 저장하는 파일 형식이다. 회사·연도별 정형 데이터를 단순하고 이식성 있게 저장한다. |
| raw/build data | raw는 OpenDART 원본 응답, build data는 파싱·색인 과정 전체 산출물이다. 서비스에는 더 작은 runtime bundle만 전달한다. |
| RAG | Retrieval-Augmented Generation의 약자다. AI가 답하기 전에 로컬 문서에서 관련 근거를 찾아 함께 제공하는 방식이다. |
| LLM | 대규모 언어 모델이다. 이 프로젝트에서는 Bedrock을 통해 자연스러운 한국어 설명에 사용한다. |
| Amazon Bedrock | AWS가 여러 생성형 AI 모델을 API로 제공하는 서비스다. 라우팅과 답변 생성에 사용한다. |
| 임베딩 | 문장을 의미를 나타내는 숫자 배열로 바꾸는 과정이다. 비슷한 질문과 공시 문단을 찾는 데 쓴다. |
| 벡터 검색 | 질문의 숫자 배열과 문서 배열의 유사도를 계산해 관련 문단을 찾는 방법이다. 전용 DB 없이 NumPy를 사용한다. |
| 코사인 유사도 | 두 벡터 방향이 얼마나 비슷한지 나타내는 값이다. 정규화된 벡터의 dot product로 계산한다. |
| chunk | 긴 공시를 검색하기 쉬운 작은 문단 단위로 나눈 것이다. 기본 약 1,800자다. |
| index | chunk와 임베딩의 순서를 맞춰 검색할 수 있게 만든 파일 묶음이다. 회사마다 별도로 있다. |
| CFS | 연결재무제표다. 지배회사와 종속회사를 합친 기준이며 사용자 수치에 우선 사용한다. |
| OFS | 별도재무제표다. 해당 법인만의 기준이며 CFS가 없을 때만 사용 사실을 알리고 fallback한다. |
| EPS | 주당이익이다. 기본 EPS와 잠재주식 영향을 반영한 희석 EPS를 분리해 보여준다. |
| runtime bundle | 서비스에 필요한 카탈로그, 정형 데이터, chunk, 임베딩만 모은 배포 데이터다. 원본 ZIP은 없다. |
| manifest | 데이터 버전, 모델, 차원, 파일 수 등 bundle의 설명서다. 호환되지 않는 데이터 사용을 막는다. |
| revision | 같은 모델 이름 안에서도 정확한 파일 버전을 가리키는 식별자다. 색인과 질문 임베딩의 revision이 같아야 한다. |
| inference profile | Bedrock 모델을 특정 리전 또는 여러 리전에 걸쳐 호출하도록 AWS가 제공하는 식별자다. 계정별 접근 권한이 필요하다. |
| checksum | 파일 내용으로 계산한 지문이다. 전달 중 손상·변경 여부를 확인한다. 여기서는 SHA-256을 쓴다. |
| source/source ID | 답변 근거가 된 공시 정보와 `[S1]` 같은 짧은 표식이다. API는 접수번호·보고서·URL도 함께 반환한다. |
| receipt number | DART 공시의 고유 접수번호다. 어떤 원문을 사용했는지 추적하는 기준이다. |
| API | 프로그램끼리 정해진 형식으로 요청·응답하는 창구다. 웹사이트는 `/api/chat`을 호출한다. |
| Stateless | 서버가 사용자별 대화 상태를 저장하지 않는다는 뜻이다. 브라우저가 최근 메시지를 매 요청에 포함한다. |
| CORS | 다른 웹사이트 도메인이 API를 호출할 수 있는지 정하는 브라우저 보안 규칙이다. 허용 origin을 제한한다. |
| Reverse proxy | 공개 HTTPS 요청을 내부 FastAPI로 전달하는 앞단 서버다. 같은 도메인 연동과 보안 설정을 단순화한다. |
| mock | 외부 API를 호출하지 않고 고정 fixture로 동작을 보여주는 모드다. 기능 데모용이지 실제 재무 결과가 아니다. |
| fixture | 테스트를 반복 가능하게 만드는 작은 고정 예제 데이터다. 삼성전자와 SK하이닉스 예제가 있다. |
| Abstention | 근거가 없을 때 추측하지 않고 “확인할 수 없다”고 답하는 동작이다. |
| smoke test | 배포 직후 health와 대표 질문 몇 개로 핵심 기능이 살아 있는지 빠르게 확인하는 시험이다. |
| assertion | 실제 결과가 기대 조건과 다르면 테스트를 실패시키는 프로그램 검사다. 단순 육안 확인보다 반복 가능하다. |
| fallback | 우선 방법을 쓸 수 없을 때 정해진 차선책을 쓰는 동작이다. 예를 들어 CFS가 없을 때만 OFS를 사용한다. |
| origin | 브라우저 관점의 프로토콜·도메인·포트 조합이다. CORS는 허용할 웹사이트 origin을 정확히 지정한다. |
| rate limit | 한 사용자나 IP가 일정 시간에 보낼 수 있는 요청 수를 제한하는 보호 장치다. 이 MVP에는 아직 없다. |
| CPU/GPU | CPU만으로 서비스 가능하다. GPU는 질문 임베딩 속도를 높일 수 있지만 필수는 아니며 한 장만 사용한다. |
| Docker | 코드와 실행 환경을 컨테이너로 묶는 도구다. 서버 간 Python 환경 차이를 줄인다. |
| IAM role | AWS 자원에 필요한 권한만 서버에 부여하는 방식이다. 정적 key 파일보다 운영에 안전하다. |

---

## 15. 제한사항과 향후 작업

- 지원 회사는 설정된 49개뿐이다.
- 데이터 범위는 2023~2025 회계연도의 최종 사업·반기·1/3분기보고서다.
- XML/HTML/TXT만 검색하며 PDF, HWP/HWPX, 이미지, 스프레드시트는 인덱싱하지 않는다.
- 복잡한 표는 텍스트 구조가 일부 손실될 수 있다.
- 결정적 지표는 EPS와 매출채권회전율 별칭만 지원한다.
- OpenDART에 매출채권회전율이 없으면 직접 계산하지 않는다.
- 실시간 웹 검색, reranker, 생성 후 별도 grounding verifier는 없다.
- 사용자 인증, rate limiting, 운영 모니터링, 자동 확장, Kubernetes/Terraform은 MVP 범위 밖이다.
- 회사 공시 내용도 이후 정정될 수 있으므로 source의 기간·접수번호·원문 링크를 함께 확인해야 한다.
- 챗봇은 투자 자문 또는 매매 추천 서비스가 아니다.

향후 공개 서비스 전에는 인증, rate limiting, HTTPS/reverse proxy, 모니터링, 비용·지연 관측, 데이터 갱신 정책, 보안 검토를 추가하는 것이 우선이다.

---

## 16. 파일별 상세 안내와 근거

### 팀원이 우선 읽을 문서

| 파일 | 내용 |
|---|---|
| [`README.md`](../README.md) | 프로젝트 전체 개요와 빠른 명령 |
| [`docs/architecture.md`](architecture.md) | 핵심 구조와 신뢰 경계 |
| [`docs/integration.md`](integration.md) | HTML/JavaScript 연동과 요청 schema |
| [`docs/deployment.md`](deployment.md) | CPU/CUDA 배포와 model cache |
| [`docs/data-transfer.md`](data-transfer.md) | runtime bundle 전송과 rollback |
| [`RUN_REPORT.md`](../RUN_REPORT.md) | 실제 수집·Bedrock·컨테이너 실행 결과 |
| [`EVAL_REPORT.md`](../EVAL_REPORT.md) | 9개 평가와 EPS 검증 결과 |
| [`REVIEW_REPORT.md`](../REVIEW_REPORT.md) | 발견된 문제, 수정, 재검증 기록 |

### 기계 판독 가능한 결과

| 파일 | 내용 |
|---|---|
| [`artifacts/data_inventory.json`](../artifacts/data_inventory.json) | 회사·공시·파일·계정·chunk 수 |
| [`artifacts/crawl_summary.json`](../artifacts/crawl_summary.json) | 수집 성공/실패와 status 014 상세 |
| [`artifacts/live_pilot_results.json`](../artifacts/live_pilot_results.json) | 삼성전자·SK하이닉스 파일럿 결과 |
| [`artifacts/eval_results.json`](../artifacts/eval_results.json) | 질문별 route, 회사, source, 답변, raw 대조 |
| [`artifacts/runtime_package_summary.json`](../artifacts/runtime_package_summary.json) | bundle 경로·파일 수·크기·검증 상태 |

### 주요 코드

| 파일 | 역할 |
|---|---|
| [`src/dart_chat/api.py`](../src/dart_chat/api.py) | FastAPI endpoint, 시작 검증, CORS, 요청 크기 제한 |
| [`src/dart_chat/chat_service.py`](../src/dart_chat/chat_service.py) | 네 답변 경로를 하나의 응답으로 조합 |
| [`src/dart_chat/companies.py`](../src/dart_chat/companies.py) | 회사·별칭·종목코드 해석 |
| [`src/dart_chat/dart_client.py`](../src/dart_chat/dart_client.py) | OpenDART 공식 API, timeout, retry, 오류 처리 |
| [`src/dart_chat/ingestion.py`](../src/dart_chat/ingestion.py) | 공시 검색, ZIP 검증, 안전한 추출, resume |
| [`src/dart_chat/structured_finance.py`](../src/dart_chat/structured_finance.py) | 정형 재무 수집·정규화 |
| [`src/dart_chat/metric_resolver.py`](../src/dart_chat/metric_resolver.py) | EPS·회전율 별칭과 결정적 조회 |
| [`src/dart_chat/vector_store.py`](../src/dart_chat/vector_store.py) | 회사별 lazy NumPy 벡터 검색 |
| [`src/dart_chat/bedrock_client.py`](../src/dart_chat/bedrock_client.py) | Bedrock Converse 추상화와 오류 처리 |
| [`src/dart_chat/runtime_packaging.py`](../src/dart_chat/runtime_packaging.py) | 추론 파일만 release로 패키징 |
| [`src/dart_chat/validation.py`](../src/dart_chat/validation.py) | checksum, manifest, embedding, 비밀·raw 파일 검증 |
| [`src/dart_chat/cli.py`](../src/dart_chat/cli.py) | 수집·색인·평가·패키징 명령 진입점 |

지원 회사의 단일 기준은 [`config/companies.json`](../config/companies.json)이다. 코드와 문서의 요약 수치가 다르게 보이면 먼저 기계 판독 가능한 artifact와 해당 데이터셋 manifest를 확인한다.
