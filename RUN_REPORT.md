# 실행 보고서

## 메타데이터

- 애플리케이션 버전: `0.1.0`
- 데이터셋 버전: `dart-2023-2025-v1`
- 임베딩 모델: `intfloat/multilingual-e5-small`
- 임베딩 revision: `614241f622f53c4eeff9890bdc4f31cfecc418b3`
- Bedrock 모델: `us.anthropic.claude-sonnet-4-6`
- CPU 이미지: `dart-chatbot:0.1.0-cpu`, digest `sha256:4c708b092044e0a6dca88f3718a57903d893eaef23c299df5faef54d5b33589a`
- CUDA 이미지: `dart-chatbot:0.1.0-cuda`, digest `sha256:63a1139db234adea5fbc589552ffb24225bc4816bdab4500f305ca1d22050384`
- Application commit: `163d95ea425615eedef7a2d13702615b51c07fd8`

## Fixture/오프라인

- Python 3.11 컨테이너에서 테스트 `23 passed`, Ruff `All checks passed`.
- 테스트는 socket 접근을 자동 차단하며 DART/AWS/GPU/Hugging Face 다운로드가 필요 없다.
- mock FastAPI, 49개 회사, EPS 비교, 누락 지표 abstention, 두 회사 RAG, 패키징 손상 검사를 통과했다.
- fixture 번들은 실제 데이터와 분리해 `releases/dart-runtime-fixture-2023-2025-v1`에 보존했다.

## 실제 OpenDART 파일럿

- 삼성전자(005930), SK하이닉스(000660), 2025년.
- 연간·반기·1분기·3분기 총 8건 다운로드/ZIP 검증/전체 추출 성공, 실패 0건.
- 정형 계정 3,029건, 지표 528건, 청크 2,589개, 파싱 실패 0건.
- 실제 E5 검색에서 두 회사가 모두 근거를 제공했다.
- 삼성전자 기본/희석 EPS `6605`/`6603`, SK하이닉스 `62044`/`60378`을 CFS에서 확인했고 raw 응답과 정규화 값이 일치했다.
- 두 회사 매출채권회전율은 수집된 정형 지표에 없어 명시적으로 abstain했다.

## Storage preflight

- 파일럿 데이터 약 `0.057GB`, 보수적 전체 추정 `6.75GB`, 실행 당시 여유 약 `935.85GB`.
- 최소 권장 250GB를 충족해 전체 수집을 진행했다.

## 전체 수집/색인

- corpCode로 49개 회사 모두 해석, 문제 0건.
- 선택 공시 588건 중 원문 ZIP 582건 성공, OpenDART status 014(원문 없음) 6건.
- 정상 catalog: 연간 143, 반기 147, 분기 292건. 미해석 보고서명 0건.
- 원본 ZIP과 전체 첨부 보존, 추출 파일 778개. 모두 지원 텍스트 형식이며 parse success 778, failure 0.
- 정형 계정 228,263건, 지표 29,460건. OpenDART 데이터 없음 조합 438개.
- 전체 청크 201,344개, 회사별 인덱스 49개. 단일 A100 장치 0으로 생성했다.
- build data 약 5.5GB. 삭제나 자동 정리는 하지 않았다.

원문 없음 접수번호: `20231115000333`, `20240514001522`, `20250318001303`, `20260313001226`, `20260319000633`, `20260619000667`.

## Bedrock/평가

- 안내 파일에서 줄바꿈된 bearer token 두 조각을 결합해 공식 Converse 호출 성공.
- 결정적 EPS 경로, 일반 금융 설명, local RAG grounded answer 모두 실제 Bedrock에서 성공.
- `eval-live` 9문항: structured_metric 5, text_rag 2, general 2.
- Samsung/SK 2025 EPS raw↔normalized 4개 값이 모두 일치했다.
- R&D 비교는 양사에서 총 8개 chunk/source를 제공하고 source ID 인용을 생성했다.

## 런타임 패키지/이식성

- 릴리스: `releases/dart-runtime-2023-2025-v1/`
- runtime data: `releases/dart-runtime-2023-2025-v1/runtime-data/`
- archive: `releases/dart-runtime-2023-2025-v1.tar.gz` (약 423MB)
- inference 파일 1,327개, 1,272,573,902 bytes.
- 체크섬 1,326개, 회사/인덱스 49개, 청크 201,344개, 전체 임베딩 finite/unit norm 검증 통과.
- raw build data를 마운트하지 않고 runtime/model cache를 read-only로 마운트했다.
- CPU health `ready`, demo 200, EPS/RAG/Bedrock 성공.
- CUDA health `ready`, `device=cuda`, 단일 A100 RAG 성공.
- 컨테이너는 비루트, read-only root filesystem, capability 제거, no-new-privileges로 실행했다.

## 핵심 명령

```bash
python -m dart_chat.cli resolve-companies
python -m dart_chat.cli crawl
python -m dart_chat.cli crawl-structured
python -m dart_chat.cli parse
CUDA_VISIBLE_DEVICES=0 EMBEDDING_DEVICE=cuda python -m dart_chat.cli build-index
python -m dart_chat.cli eval-live
python -m dart_chat.cli package-runtime-data --archive
python -m dart_chat.cli verify-runtime-data --path releases/dart-runtime-2023-2025-v1/runtime-data
pytest
ruff check .
```

비밀값은 명령·보고서·소스·artifact에 기록하지 않았다.
