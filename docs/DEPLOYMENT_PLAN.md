# DartChatbot 웹사이트 연동 배포 계획

> 목적: 공모전 데모용으로 웹사이트(GitHub Pages)에서 챗봇을 사용할 수 있게 만든다.
> 작성일: 2026-07-20
> 담당: 챗봇 개발 및 배포

---

## 0. 전체 구조

```
사용자 브라우저
  │  ① 홈페이지 열기
  ▼
GitHub Pages (정적 HTML)
https://cvc-project.github.io/DiscloseAI/...
  │
  │  ② 우측 채팅창에서 질문 → https 호출
  ▼
Cloudflare Tunnel (무료, https 주소 제공)
  │
  │  ③ 서버가 미리 열어둔 통로로 전달
  ▼
GPU 서버의 챗봇 (Docker)
  ├─ 공시 인덱스 검색       (서버 내부 처리)
  ├─ 질문 임베딩 (e5-small) (서버 내부 처리)
  └─ ④ 근거 + 질문 전달
        ▼
     AWS Bedrock (한국어 답변 생성)
        │
        ▼
   답변 + 출처 → 브라우저
```

### 왜 이 구조인가

| 질문 | 답 |
|---|---|
| 왜 GPU 서버가 필요한가 | 챗봇이 약 3GB(인덱스 1.2GB + 라이브러리 2GB). Vercel 제한 250MB를 크게 초과 |
| 왜 하필 GPU인가 | GPU 성능이 필요해서가 아니라, 24시간 켜져 있고 3GB를 담을 서버가 필요해서. 이미 보유 중이라 사용 |
| 왜 Cloudflare Tunnel인가 | GPU 서버가 IP 제한이 걸려 있어 외부 사용자가 직접 접근 불가. Tunnel은 서버가 바깥으로 연결을 거는 방식이라 방화벽을 건드리지 않음. 덤으로 https 제공 |
| 왜 https가 꼭 필요한가 | 홈페이지가 https라서, http 주소를 부르면 브라우저가 mixed content로 차단함 |

---

## 1. 사전 준비 (시작 전 확보할 것)

- [ ] **AWS Bedrock API 키 재발급** — 기존 키는 만료되어 작동하지 않음 (3개 리전에서 인증 실패 확인)
- [ ] **GPU 서버 접속 정보** — `ssh <user>@<host>`
- [ ] **GPU 서버에 Docker 설치 여부 확인** — `docker --version`
- [ ] **GPU 서버 여유 디스크 확인** — 최소 5GB (`df -h`)
- [ ] **프론트팀 확인** — 챗봇 위젯을 넣을 위치, 홈페이지 최종 주소

---

## 2. 단계별 작업

### Phase 1. 데이터 이전 (30분~1시간)

- [ ] 로컬의 `releases/dart-runtime-2023-2025-v1/` 를 GPU 서버로 복사
  ```bash
  rsync -avh --progress --partial \
    releases/dart-runtime-2023-2025-v1/ \
    <user>@<gpu-server>:/srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/
  ```
- [ ] GPU 서버에서 무결성 검증
  ```bash
  python -m dart_chat.cli verify-runtime-data \
    --path /srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/runtime-data
  ```
  - 체크섬 1,326개, 회사 49개, 인덱스 49개가 모두 통과해야 함
  - 실패 시 일부 파일만 고치지 말고 전체 재전송

**완료 기준:** `verify-runtime-data` 성공

---

### Phase 2. 챗봇 서버 실행 (30분)

- [ ] GPU 서버에 코드 clone
- [ ] `.env` 작성 (아래 항목)
  ```dotenv
  APP_MODE=bedrock
  RUNTIME_DATA_DIR=/srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/runtime-data
  AWS_REGION=us-east-1
  AWS_BEARER_TOKEN_BEDROCK=<재발급한 새 키>
  BEDROCK_MODEL_ID=us.anthropic.claude-sonnet-4-6
  EMBEDDING_MODEL=intfloat/multilingual-e5-small
  EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
  EMBEDDING_DEVICE=cuda
  CORS_ORIGINS=https://cvc-project.github.io
  ```
  - ⚠️ `AWS_PROFILE=` 은 빈 값으로 두면 `ProfileNotFound` 오류 발생 → 반드시 주석 처리
  - ⚠️ `CORS_ORIGINS` 는 경로 없이 `https://도메인` 형태만
- [ ] Docker 실행
  ```bash
  export RUNTIME_DATA_HOST_PATH=/srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/runtime-data
  CUDA_VISIBLE_DEVICES=0 docker compose \
    -f docker-compose.yml -f docker-compose.cuda.yml up --build -d
  ```
- [ ] 서버 내부에서 확인
  ```bash
  curl http://localhost:8000/api/health
  curl -X POST http://localhost:8000/api/chat \
    -H 'Content-Type: application/json' \
    -d '{"messages":[{"role":"user","content":"삼성전자의 EPS가 몇이야?"}]}'
  curl -X POST http://localhost:8000/api/chat \
    -H 'Content-Type: application/json' \
    -d '{"messages":[{"role":"user","content":"유상증자가 뭐야?"}]}'
  ```

**완료 기준:**
- `/api/health` 의 `status=ready`, `runtime_data_valid=true`
- EPS 질문 → 숫자와 출처 반환
- 일반 질문 → AWS 답변 반환 (이게 되어야 AWS 키까지 검증된 것)

---

### Phase 3. Cloudflare Tunnel 연결 (20분)

Tunnel은 GPU 서버가 바깥으로 연결을 거는 방식이라 방화벽/IP 허용 목록을 건드리지 않는다.

- [ ] GPU 서버에 `cloudflared` 설치
- [ ] Tunnel 실행 (임시 주소 방식 — 계정 불필요)
  ```bash
  cloudflared tunnel --url http://localhost:8000
  ```
  → `https://xxxx-yyyy.trycloudflare.com` 형태의 주소가 출력됨
- [ ] 외부(휴대폰 데이터 등 사무실 밖)에서 접속 테스트
  ```
  https://<받은주소>/api/health
  ```
- [ ] 서버 재시작에도 유지되도록 백그라운드 실행 설정

**⚠️ 주의:** 임시 주소는 Tunnel을 재시작할 때마다 바뀐다.
시연 직전에 주소가 바뀌면 홈페이지 코드도 같이 고쳐야 하므로,
- 시연 전날 켜서 그대로 유지하거나
- Cloudflare 계정을 만들어 고정 주소(named tunnel)를 사용한다

**완료 기준:** 사무실 밖 네트워크에서 https 주소로 `/api/health` 응답 확인

---

### Phase 4. 호출 횟수 제한 추가 (1시간)

공개 주소가 되면 누구나 호출할 수 있고, 질문 1건마다 AWS 크레딧이 소모된다.

- [ ] 프론트엔드가 아닌 **챗봇 프로그램**(`src/dart_chat/api.py`)에 IP 기준 제한 추가
  - 프론트엔드 제한은 사용자가 우회 가능하므로 무의미
- [ ] 기준 예: 같은 IP에서 1분에 10회, 하루 200회
- [ ] 초과 시 429 응답과 한국어 안내 메시지
- [ ] 테스트: 연속 호출 시 차단되는지 확인

**완료 기준:** 제한 초과 시 429 반환 확인

---

### Phase 5. 채팅 위젯 제작 (1시간)

홈페이지가 정적 HTML이므로, 파일 하나를 추가하고 `<script>` 한 줄만 넣는 방식이 가장 간단하다.
프론트팀 코드를 건드리지 않으므로 충돌이 없다.

- [ ] `chatbot-widget.js` 작성
  - 우측 하단 플로팅 버튼 → 클릭 시 우측 패널 열림
  - 대화 기록을 브라우저가 보관하고 매번 함께 전송 (서버는 대화를 기억하지 않음)
  - 답변 + 출처 링크 표시
  - 로딩 표시 (답변까지 수 초 소요)
  - 에러 메시지 표시 (422/400/413/429/503)
  - `textContent` 사용 (`innerHTML` 금지 — 보안)
  - 상단에 `API_BASE` 상수 하나로 서버 주소 관리
- [ ] 로컬에서 동작 확인
- [ ] 참고 구현: `docs/frontend-example/index.html`

**완료 기준:** 로컬 페이지에서 위젯으로 대화 성공

---

### Phase 6. 홈페이지 연동 (10분)

- [ ] 홈페이지에 스크립트 추가
  ```html
  <script src="chatbot-widget.js"></script>
  ```
- [ ] `API_BASE` 를 Phase 3에서 받은 https 주소로 설정
- [ ] 실제 배포된 홈페이지에서 대화 테스트
- [ ] 사무실 밖 네트워크(휴대폰 데이터)에서 재확인

**완료 기준:** 공개된 홈페이지에서 외부 네트워크로 대화 성공

---

## 3. 최종 점검 목록

- [ ] 홈페이지 우측 채팅창이 열린다
- [ ] "삼성전자의 EPS가 몇이야?" → 숫자 + 출처 링크
- [ ] "삼성전자와 SK하이닉스의 EPS를 비교해줘" → 두 회사 모두 반환
- [ ] "삼성전자의 주요 사업 위험을 알려줘" → 공시 근거 기반 답변 + 출처
- [ ] "유상증자가 뭐야?" → 일반 설명
- [ ] 지원하지 않는 회사 → 없다고 답함 (지어내지 않음)
- [ ] 후속 질문("그럼 하이닉스는?")에 맥락 유지
- [ ] 사무실 밖에서도 동작
- [ ] 호출 제한 동작
- [ ] 답변에 AWS 키 등 비밀값이 노출되지 않음

---

## 4. 알려진 제약과 미해결 항목

| 항목 | 내용 | 처리 |
|---|---|---|
| 지원 범위 | 49개 회사, 2023~2025 정기공시만 | 공모전 데모 범위로 수용 |
| EPS 질문에 설명이 없음 | 숫자 조회 경로는 AWS를 거치지 않아 "설명해줘"가 무시됨 (숫자 환각 방지를 위한 설계) | 여유 있으면 개선 |
| AWS 장애 시 폴백 미작동 | `routing.py`의 예외 처리에 Bedrock 연결 오류가 포함되지 않아, AWS가 죽으면 챗봇 전체가 503 | 개선 권장 |
| 사용자 인증 없음 | 누구나 호출 가능 | Phase 4의 호출 제한으로 완화 |
| Tunnel 임시 주소 | 재시작 시 주소 변경 | 시연 전 고정 또는 계정 연결 |

---

## 5. 보안 원칙

1. 비밀값은 `.env` 파일에만 둔다. 코드·문서·프론트엔드에 직접 쓰지 않는다.
2. `.env` 는 절대 Git에 올리지 않는다. (`.gitignore`에 등록되어 있음)
3. 한 번이라도 노출된 키는 재사용하지 않고 재발급한다.
4. `CORS_ORIGINS` 는 실제 홈페이지 주소만 등록한다. `*` 금지.
5. 브라우저 JavaScript에 AWS 키나 DART 키를 넣지 않는다.

---

## 6. 진행 상황

| Phase | 상태 | 비고 |
|---|---|---|
| 사전 준비 | ⬜ 대기 | AWS 키 재발급, GPU 접속 정보 필요 |
| 1. 데이터 이전 | ⬜ 대기 | |
| 2. 챗봇 실행 | ⬜ 대기 | |
| 3. Tunnel 연결 | ⬜ 대기 | |
| 4. 호출 제한 | ⬜ 대기 | |
| 5. 위젯 제작 | ⬜ 대기 | |
| 6. 홈페이지 연동 | ⬜ 대기 | |

**이미 확인된 것 (로컬)**
- 로컬에서 챗봇 서버 기동 성공
- 공시 데이터 1.2GB 검증 통과
- EPS 질문 정상 응답 (삼성전자 기본 6605원 / 희석 6603원)
- 다른 주소(포트 3000)에서 CORS 통과 및 미등록 주소 차단 확인
- 참고용 연동 예제 작성 (`docs/frontend-example/index.html`)

**막혀 있는 것**
- AWS Bedrock API 키 만료 → 일반 질문·공시 검색 답변 불가 (숫자 조회는 정상)
