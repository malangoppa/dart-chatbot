# 평가 보고서

## 결과

- 상태: `passed`
- 실제 OpenDART: 사용
- 실제 Bedrock: 사용
- 평가 질문: 9개
- 정형 지표 경로: 5개
- 텍스트 RAG 경로: 2개
- 일반 경로: 2개

## 결정적 수치 검증

| 회사 | 연도/보고서 | 기준 | 기본 EPS | 희석 EPS | raw 일치 |
|---|---|---|---:|---:|---|
| 삼성전자 | 2025 사업보고서 | CFS | 6605 KRW | 6603 KRW | 통과 |
| SK하이닉스 | 2025 사업보고서 | CFS | 62044 KRW | 60378 KRW | 통과 |

- `EPS`, `eps`, 기본/희석 별칭이 모두 `structured_metric`으로 연결됐다.
- 답변 값은 정규화 JSONL과 원본 `fnlttSinglAcntAll` 응답에서 account ID/name/value를 대조했다.
- 매출채권회전율은 Samsung 2025 정형 지표에 없어 값을 만들지 않고 abstain했다.
- 다중 회사 EPS는 어느 회사도 누락하지 않고 4개 structured source를 반환했다.

## 텍스트 RAG

- 사업 위험 질문: Samsung source 4개.
- R&D 비교: Samsung/SK source 8개, 두 종목코드 모두 기여, chunk ID 기록, `[S…]` 인용 존재.
- 회사별 사실은 local DART context에 한정하고 불충분한 회사/항목은 확인 불가로 표시했다.
- 상세 machine-readable 결과는 `artifacts/eval_results.json`에 있다.

## 일반 질문

- `유상증자가 뭐야?`, `영업이익과 순이익의 차이가 뭐야?`는 DART를 사용하지 않고 Bedrock 일반 경로로 답했다.

## 제한

- 인용은 제공 source 중 답변에 직접 사용한 source ID를 대상으로 하며 모든 검색 chunk를 의무 인용하지 않는다.
- 단순 규칙 검사는 source ID와 회사별 근거 기여를 확인하지만 별도 LLM grounding verifier는 없다.
- 평가는 투자 조언 정확성을 보증하지 않는다.
