# DartChatbot 배포 구성 및 과정

> 목적: 공모전 데모용으로 웹사이트(DiscloseAI)에서 챗봇을 사용할 수 있게 배포한 실제 구성과 과정 기록.
> 담당: 챗봇 개발 및 배포

이 문서는 계획이 아니라 **실제로 배포하며 겪은 문제와 해결 과정**을 담는다. 초기 계획에서 여러 지점(터널 방식, LLM 백엔드, 호스팅)이 현실 제약 때문에 바뀌었고, 그 전환 판단을 함께 기록한다.

---

## 0. 최종 구조

```
사용자 브라우저
  │  ① 홈페이지 열기 (https)
  ▼
Vercel  ── 홈페이지 서빙 + /api/chat 프록시
  │  ② 우측 채팅창에서 질문 (same-origin /api/chat)
  │     Vercel이 뒤에서 챗봇 서버를 대신 호출
  ▼
ngrok  ── GPU 서버로 가는 https 터널
  │
  ▼
GPU 서버의 챗봇 (uvicorn + FastAPI)
  ├─ LLM 라우팅: 질의 의도 분류
  ├─ 정형 조회: EPS·재무비율 등은 로컬 데이터에서 직접 계산 (LLM 미사용)
  ├─ 벡터 검색: 서술형 질문은 공시 청크 검색 (e5-small 임베딩)
  └─ 답변 생성: sglang으로 서빙되는 Qwen3-32B
        │
        ▼
   한국어 답변 → ngrok → Vercel → 브라우저
```

### 왜 이 구조인가

| 질문 | 답 |
|---|---|
| 왜 GPU 서버가 필요한가 | 챗봇이 약 3GB(인덱스 1.2GB + 라이브러리 2GB). Vercel 서버리스 제한 250MB를 크게 초과 |
| 왜 하필 GPU 서버인가 | GPU 성능이 목적이 아니라, 24시간 켜져 있고 3GB를 담을 서버가 필요해서. 이미 보유 중이라 사용 (임베딩은 CPU로 돌려 GPU 자원 충돌 회피) |
| 왜 Vercel인가 | 정적 호스팅을 넘어 **API 프록시**가 필요해서. 챗봇 주소(ngrok)를 코드에 노출하지 않고, same-origin `/api/chat`으로 CORS·mixed content 문제를 함께 해결 |
| 왜 ngrok인가 | GPU 서버가 방화벽 뒤에 있어 외부에서 직접 접근 불가. 터널로 우회하되, Cloudflare가 막혀 ngrok으로 전환(§2 참조) |

---

## 1. 배포 구성

**GPU 서버**
- 배포 경로: `/home/tta/dartchatbot/`
- 실행: `uvicorn dart_chat.api:app --host 0.0.0.0 --port 8000` (nohup 백그라운드)
- Python 3.10 (서버에 3.11 미설치 → `requires-python>=3.10`으로 조정)
- 임베딩: `intfloat/multilingual-e5-small`, `EMBEDDING_DEVICE=cpu`

**데이터 이전**
- 로컬 `releases/dart-runtime-2023-2025-v1/` (1.2GB)를 GPU 서버로 전송
- `verify-runtime-data`로 무결성 검증: 체크섬 1,326개, 회사 49개, 인덱스 49개 통과

**공개 경로**
- ngrok으로 `https://<subdomain>.ngrok-free.dev` 터널 생성 (443 포트)
- ngrok 무료 티어의 브라우저 경고 우회를 위해 요청에 `ngrok-skip-browser-warning` 헤더 사용
- Vercel이 이 주소를 프록시로 감싸 사용자에게는 노출하지 않음

---

## 2. 배포 중 겪은 문제와 해결

배포 과정에서 세 번의 방향 전환이 있었다. 각각 초기 계획이 현실 제약에 막혀 대안으로 바꾼 사례다.

### 문제 1 — Cloudflare Tunnel이 방화벽에 막힘 → ngrok으로 전환

- **계획:** Cloudflare Tunnel로 GPU 서버를 외부에 노출
- **문제:** Cloudflare Tunnel은 7844 포트로 연결하는데, GPU 서버 방화벽이 이 포트를 차단해 연결 실패
- **진단:** 일반 웹(443)은 나가는데 7844만 막힌 것을 확인. 방화벽이 특정 포트만 허용하는 구성
- **해결:** 443 포트를 사용하는 **ngrok**으로 전환하여 터널 성립

### 문제 2 — AWS Bedrock 권한 회수 → 로컬 오픈소스 LLM으로 전환

- **상황:** 초기에는 답변 생성을 AWS Bedrock(Claude)으로 처리
- **문제:** Bedrock 권한이 회수되어 라우팅·답변 생성이 전부 인증 실패(403)
- **해결:** GPU 서버에서 sglang으로 서빙 중인 **Qwen3-32B**(오픈소스, 무료)로 전환
- **핵심 설계 효과:** LLM 호출을 `converse()` 인터페이스로 추상화해둔 덕에, 기존 라우팅·답변 코드는 그대로 두고 동일 인터페이스의 `sglang_client.py`만 추가해 교체. `LLM_BACKEND` 환경변수로 백엔드 선택 → Bedrock 복구 시 설정만으로 되돌릴 수 있음
- **비용:** 유료(Bedrock) → 무료(로컬 GPU). 수치 조회는 원래 LLM을 안 쓰므로 숫자 정확성은 영향 없음

### 문제 3 — GitHub Pages는 서버 기능이 없어 챗봇 연결 불가 → Vercel 프록시

- **문제:** GitHub Pages는 정적 파일만 서빙해 API 프록시가 불가능. 챗봇 주소를 코드에 직접 박으면 공개 저장소에 노출되고 CORS·mixed content 문제 발생
- **해결:** Vercel의 서버리스 프록시로 `/api/chat`을 same-origin 처리. 챗봇 주소를 숨기고 CORS를 근본 회피
- 결과적으로 GitHub Pages 링크에서는 챗봇이 비활성, Vercel 링크에서 정상 동작

---

## 3. 검증 (스모크 테스트)

```bash
curl -H "ngrok-skip-browser-warning: true" https://<ngrok-주소>/api/health

curl -H "ngrok-skip-browser-warning: true" -X POST https://<ngrok-주소>/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"삼성전자의 EPS가 몇이야?"}]}'
```

**확인 항목**
- [x] health `status=ready`, `runtime_data_valid=true`
- [x] EPS 등 수치 질문 → 정형 조회로 정확한 값 반환 (LLM 미사용)
- [x] "유상증자가 뭐야?" 등 일반 질문 → Qwen 답변
- [x] "삼성전자 사업 내용" 등 서술 질문 → 공시 검색 + Qwen 답변
- [x] 지원하지 않는 회사 → 지어내지 않고 없다고 답함
- [x] 답변·응답에 비밀값(키 등) 미노출
- [x] 사무실 밖 네트워크(외부 인터넷)에서 동작

---

## 4. 알려진 제약과 향후 계획

| 항목 | 내용 | 방향 |
|---|---|---|
| 데이터 최신성 | 2023~2025 스냅샷 기반, 실시간 공시 미반영 | 수집 파이프라인 주기적 재실행(배치)로 갱신 |
| 지원 범위 | 49개 회사, 정기공시만 | 공모전 데모 범위로 수용 |
| RAG 검색 품질 | 청킹 시 표지·목차 노이즈가 섞여 서술형 질의 정밀도 저하 | 재순위(reranker), 임베딩 업그레이드(BGE-M3), 섹션 기반 청킹(Parent-Child) 설계 완료 |
| ngrok 임시 주소 | 무료 티어라 재시작 시 주소가 바뀔 수 있음 | 유지 중에는 고정. 필요 시 고정 도메인 연결 |

---

## 5. 보안 원칙

1. 비밀값은 `.env`에만 둔다. 코드·문서·프론트엔드에 직접 쓰지 않는다.
2. `.env`는 Git에 올리지 않는다(`.gitignore` 등록).
3. 한 번이라도 노출된 키는 재사용하지 않고 재발급한다.
4. `CORS_ORIGINS`는 실제 홈페이지 origin만 등록한다(`*` 금지).
5. 챗봇 주소는 Vercel 프록시 뒤에 두어 클라이언트 코드에 노출하지 않는다.
