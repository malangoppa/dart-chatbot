# 런타임 데이터 전송

릴리스의 `runtime-data/`에는 해석된 회사/공시 카탈로그, 정규화 정형 데이터, 회사별 청크·NumPy 임베딩·인덱스 manifest, 데이터셋 manifest와 체크섬만 있다. 원본 ZIP, 추출 문서, 로그, 임시 파일, DART 키, 모델 가중치는 없다. 원본은 재현과 감사 목적상 빌드 서버에 보관하지만 추론에는 필요하지 않다.

```bash
python -m dart_chat.cli package-runtime-data --archive
rsync -avh --progress \
  releases/dart-runtime-2023-2025-v1/ \
  user@service-server:/srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/
```

전송 뒤 서비스 서버에서 다음을 실행한다.

```bash
python -m dart_chat.cli verify-runtime-data \
  --path /srv/dart-chatbot/releases/dart-runtime-2023-2025-v1/runtime-data
```

개인 객체 스토리지를 사용할 때는 버킷을 비공개로 유지하고 서버 역할에 특정 객체 읽기 권한만 부여한다. 업로드 전후 `checksums.sha256`을 보존하고, 암호화와 짧은 수명의 전송 자격 증명을 사용한다. 공개 URL을 만들지 않는다.

애플리케이션 버전과 데이터셋 버전은 독립적이다. 코드 배포가 기존 데이터 형식을 지원하는지 manifest로 검사한다. 새 데이터는 새 버전 디렉터리에 먼저 전송·검증한 다음 심볼릭 링크나 배포 변수만 원자적으로 바꾼다. 문제가 생기면 이전 검증 완료 디렉터리로 해당 포인터를 되돌리고 API를 재시작한다. 릴리스 디렉터리를 제자리에서 수정하지 않는다.
