# 리뷰 보고서

2026-07-12에 OpenDART 수집, 정형재무, 검색/근거성, 보안, 컨테이너, 패키징, API/HTML, 테스트 재현성의 8개 관점을 병렬 리뷰했다. 아래에는 결론과 검증 가능한 조치만 기록한다.

| Finding | 심각도 | 결정/수정 | 검증 |
|---|---|---|---|
| 모든 공시가 A003으로 dedup되는 유형 오류 | Critical | 파싱 category와 요청 detail type 일치 검사 추가, catalog/청크/인덱스/번들 재생성 | 연간143·반기147·분기292, 오표기 0 |
| 결합 기본·희석 EPS 분류 오류 | High | combined ID/name은 양 지표로, 명시 diluted ID 우선, 보통주 우선 | 결합 EPS 회귀 테스트 통과 |
| Bedrock history가 assistant로 시작 가능 | High | leading assistant 제거, 인접 role 병합 | history 단위 테스트 통과 |
| 런타임 파일/릴리스 0600·0700 이식성 | High | 파일0644·디렉터리0755 정규화 | 다른 UID CPU 시작 성공 |
| 비밀 파일이 Docker context에 포함 가능 | High | `.dockerignore` credential 패턴, key 파일 0600 | build context/권한 확인 |
| 보고서/artifact가 live 결과와 불일치 | High | 실제 OpenDART/Bedrock/CPU/CUDA 결과로 재작성 | JSON 파싱 및 수치 대조 |
| eval-live가 raw 값/출처/chunk를 검증하지 않음 | High | raw↔normalized EPS 대조, 값/abstention/source/company/chunk 기록 추가 | 9문항, raw check 4개 통과 |
| 설치 wheel에서 config/web 경로 실패 | High/Medium | cwd·package data·Docker 경로 지원, web asset wheel 포함 | 최종 이미지 `/` 200 |
| multi-company context cap이 회사 근거를 누락 가능 | Medium | Settings와 vector store 양쪽에서 cap/company invariant 강제 | 두 회사 source 기여 확인 |
| chunk metadata 회사 identity 미검증 | Medium | index directory와 chunk stock_code 일치 검사 | 손상 회귀 테스트 통과 |
| chunked 요청이 Content-Length 제한 우회 | Medium | ASGI receive 단계 누적 byte 제한 | 기존 70KB 413 및 코드 리뷰 |
| metric follow-up이 prior user 회사 범위를 잃음 | Medium | 이전 user turn에서만 결정적으로 회사 해석 | follow-up 테스트 통과 |
| resume가 불완전 extraction을 성공 처리 | Medium | inventory file/size/SHA-256 전부 확인 후 skip | 재수집 시 582건 resume |
| files.jsonl parse 상태가 pending | Medium | 파싱 후 success/skipped/failed 갱신 | success 778, pending 0 |
| 정형 source 접수일/보고서명 부족 | Medium | filing catalog를 254,806 normalized row에 결합 | API receipt_date 확인 |
| 런타임 symlink 허용 | Medium | 전체 runtime symlink 거부 | validator 회귀 경로 포함 |
| 임베딩 norm을 128행만 검사 | Medium | CLI는 전 행 batch scan, startup은 lightweight 표본 | 201,344행 검증 통과 |
| root checksum 경로와 staging 절대 경로 | Medium | `runtime-data/` prefix, manifest 상대 path | root `sha256sum -c` 통과 |
| model cache bind 권한/AWS profile 문서 | Medium | named volume 기본, prefetch bind와 profile ro mount 문서화 | Compose config 확인 |
| 테스트 네트워크 격리 미강제 | Medium | autouse socket 차단 fixture | 23개 테스트 통과 |

남은 낮은 위험/비목표:

- OpenDART가 원문 파일 없음(status 014)을 반환한 6건은 코드로 복구할 수 없어 명시적 missing으로 유지한다.
- PDF/HWP/이미지/스프레드시트와 복잡한 표 재구성은 MVP 비목표다.
- 별도 post-generation grounding verifier, 인증, rate limit, 운영 모니터링은 없다.
- FastAPI TestClient 의존성에서 upstream deprecation warning 1건이 있으나 기능 실패는 아니다.
