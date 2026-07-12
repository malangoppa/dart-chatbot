# HTML 웹사이트 연동

## 요청과 응답

웹사이트는 백엔드의 `POST /api/chat`에 최근 메시지를 함께 보낸다. 서버는 상태를 저장하지 않으므로 후속 질문을 유지하려면 브라우저가 직전 메시지를 다시 보내야 한다. 기본 Bedrock 전달 한도는 최근 6개이며 API 자체의 메시지 수·본문 크기 제한도 적용된다.

```js
const response = await fetch("http://localhost:8000/api/chat", {
  method: "POST",
  headers: {"Content-Type": "application/json"},
  body: JSON.stringify({
    messages: [{role: "user", content: "삼성전자의 EPS가 몇이야?"}]
  })
});
const payload = await response.json();
if (!response.ok) throw new Error(payload.detail ?? "챗봇 요청 실패");
answerElement.textContent = payload.answer; // 임의 답변에 innerHTML을 사용하지 않는다.
```

허용 role은 `user`, `assistant`이며 알 수 없는 필드는 거부될 수 있다. 정상 응답의 핵심 필드는 `answer`, `use_dart`, `retrieval_mode`, `companies`, `sources`이고, 정형 지표이면 `metric_name`, `selected_fiscal_year`가 추가된다. `retrieval_mode`는 `general`, `structured_metric`, `text_rag`, `clarification` 중 하나다. 출처에는 회사·종목코드·보고서·접수일·접수번호·원본 파일명·DART URL이 포함된다.

HTTP 422는 요청 형식 오류, 400은 해석/제한 오류, 503은 데이터·Bedrock 설정 오류로 취급한다. 화면에는 서버가 반환한 한국어 오류를 표시하되 비밀값이나 전체 요청을 로깅하지 않는다. 재시도는 네트워크 오류와 일시적 5xx에만 제한적으로 적용한다.

## 배치 방식

로컬에서는 HTML과 API를 모두 `http://localhost:8000`에서 제공하므로 상대 URL `/api/chat`을 쓴다. 독립 도메인이라면 배포 API URL로 바꾸고 백엔드 `CORS_ORIGINS=https://www.example.com`처럼 정확한 웹사이트 origin만 허용한다. `*`와 자격 증명 조합은 사용하지 않는다.

권장 운영 방식은 같은 도메인의 reverse proxy다. 예를 들어 Nginx가 `/api/`를 `http://127.0.0.1:8000/api/`로 전달하고 나머지는 정적 HTML로 제공하면 브라우저 코드는 계속 상대 URL을 쓰며 CORS가 필요 없다. 프록시는 요청 크기와 타임아웃을 API 제한에 맞추고 원본 HTTPS 정보를 전달한다.

AWS 키와 DART 키는 JavaScript, HTML, 빌드 산출물에 절대 넣지 않는다. 서비스 서버의 IAM 역할 또는 백엔드 환경 변수만 사용한다.
