# 서비스 서버 배포

## CPU 컨테이너

1. 검증된 릴리스를 서비스 서버로 전송한다.
2. `.env`에는 AWS/모델 설정만 넣고 Git에 추가하지 않는다. 가능하면 정적 AWS 키 대신 IAM 역할을 쓴다.
3. 런타임 경로를 지정하고 먼저 검증한다.

```bash
python -m dart_chat.cli verify-runtime-data \
  --path releases/dart-runtime-2023-2025-v1/runtime-data
export RUNTIME_DATA_HOST_PATH="$PWD/releases/dart-runtime-2023-2025-v1/runtime-data"
docker compose up --build -d
curl -fsS http://localhost:8000/api/health
```

컨테이너는 번들을 `/app/runtime-data:ro`로 마운트하고 재수집·재색인하지 않는다. `APP_MODE=bedrock`, `AWS_REGION`, `BEDROCK_MODEL_ID`를 설정해야 실제 답변을 생성한다. `APP_MODE=mock`은 데모 픽스처 전용이다.

## 모델 캐시와 오프라인 시작

온라인 환경은 첫 질의 때 지정 모델을 내려받을 수 있다. 제한망에서는 개발 서버에서 정확한 모델과 revision을 미리 받는다.

```bash
MODEL_CACHE_DIR=./model-cache HF_HOME=./model-cache \
  python -m dart_chat.cli prefetch-embedding-model
chmod -R a+rX ./model-cache
export MODEL_CACHE_VOLUME="$PWD/model-cache"
docker compose up --build -d
```

기본 Compose의 `model-cache` named volume은 온라인 첫 다운로드에 사용한다. 위 bind mount는 사전 캐시를 읽는 오프라인 배포용이며 host root 권한이 필요하지 않다. 캐시는 Git이나 런타임 데이터 릴리스에 넣지 않는다. 인덱스 manifest의 모델명·revision·차원과 서비스 설정이 다르면 검색을 거부한다.

운영은 IAM role을 권장한다. 개발용 `AWS_PROFILE`이 꼭 필요하면 Compose override에서 `${HOME}/.aws:/home/app/.aws:ro`를 추가하고 파일을 다른 UID가 읽을 수 있게 구성한다. 프로필 파일을 이미지에 복사하지 않는다.

## 선택적 CUDA

호스트에 호환 NVIDIA 드라이버와 NVIDIA Container Toolkit을 설치한 뒤 한 GPU로 실행한다.

```bash
CUDA_VISIBLE_DEVICES=0 docker compose \
  -f docker-compose.yml -f docker-compose.cuda.yml up --build -d
```

CUDA가 필수는 아니다. 드라이버/휠 조합이 맞지 않으면 CPU 구성을 사용한다. A6000에서 만든 `float32` NumPy 인덱스는 A100과 CPU에서도 동일하게 읽힌다.

운영 전에는 `/api/health`, 회사 수, 일반 질문, 정형 지표, 다중 회사 검색을 확인한다. 런타임 마운트 외 파일을 제거한 격리 환경에서 CPU 스모크 테스트하여 원본 데이터 의존이 없음을 확인한다. 이 MVP에는 인증, 속도 제한, 완전한 클라우드 인프라가 포함되지 않는다.
