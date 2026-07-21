/* DART 공시 챗봇 위젯
 *
 * 사용법 (홈페이지 HTML에 두 줄만 추가)
 *   <link rel="stylesheet" href="chatbot-widget.css">
 *   <script src="chatbot-widget.js"></script>
 *
 * 배치 방식
 *   DartChat.mount();                 // 우측 하단에 떠 있는 버튼
 *   DartChat.mount("#chatbot-area");  // 지정한 요소 안에 채워 넣기
 *
 * 자동 실행: data-dartchat-auto 속성이 script 태그에 있으면 floating 으로 자동 mount.
 */
(function () {
  "use strict";

  // ===================== 설정 =====================
  // 서버 주소가 바뀌면 API_BASE 만 바꾸면 된다. (ngrok 재시작 시 주소가 변함)
  const CONFIG = {
    API_BASE: "https://etching-earthly-hexagram.ngrok-free.dev", // ← ngrok 주소
    TITLE: "DART 공시 챗봇",
    SUBTITLE: "49개 상장사 · 2023~2025 정기공시",
    COLOR: "#2563eb",
    GREETING: "궁금한 기업 공시를 물어보세요.\n예) 삼성전자의 EPS가 몇이야?",
    DISCLAIMER: "", // 비워두면 하단 문구가 표시되지 않는다
    MAX_HISTORY: 20, // 서버 제한과 동일
  };
  // ngrok 무료 티어의 브라우저 경고 페이지를 건너뛰기 위한 헤더.
  // ngrok을 안 쓰게 되면 이 헤더는 있어도 무해하다.
  const EXTRA_HEADERS = { "ngrok-skip-browser-warning": "true" };
  // ================================================

  const ERROR_BY_STATUS = {
    400: "질문을 이해하지 못했습니다. 회사명을 포함해 다시 물어봐 주세요.",
    413: "질문이 너무 깁니다. 조금 줄여서 다시 보내주세요.",
    422: "요청 형식에 문제가 있습니다. 새로고침 후 다시 시도해 주세요.",
    429: "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
    503: "챗봇 서버에 일시적인 문제가 있습니다. 잠시 후 다시 시도해 주세요.",
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text; // innerHTML 금지 (XSS 방지)
    return node;
  }

  function Widget(target) {
    // 서버는 대화를 기억하지 않으므로 브라우저가 보관했다가 매번 함께 보낸다.
    const history = [];
    const inline = Boolean(target);

    const root = el("div", "dartchat-root");
    root.dataset.mode = inline ? "inline" : "floating";
    root.style.setProperty("--dartchat-accent", CONFIG.COLOR);

    // ---- 패널 ----
    const panel = el("div", "dartchat-panel");
    if (!inline) panel.hidden = true;

    const header = el("div", "dartchat-header");
    const titleBox = el("div");
    titleBox.append(el("div", "dartchat-title", CONFIG.TITLE));
    if (CONFIG.SUBTITLE) titleBox.append(el("div", "dartchat-subtitle", CONFIG.SUBTITLE));
    header.append(titleBox);

    let launcher = null;
    if (!inline) {
      const close = el("button", "dartchat-close", "×");
      close.type = "button";
      close.setAttribute("aria-label", "챗봇 닫기");
      close.addEventListener("click", () => toggle(false));
      header.append(close);
    }

    const log = el("div", "dartchat-log");
    log.setAttribute("role", "log");
    log.setAttribute("aria-live", "polite");
    if (CONFIG.GREETING) log.append(el("div", "dartchat-hint", CONFIG.GREETING));

    const form = el("form", "dartchat-form");
    const input = el("textarea", "dartchat-input");
    input.rows = 1;
    input.placeholder = "질문을 입력하세요";
    input.setAttribute("aria-label", "질문 입력");
    const send = el("button", "dartchat-send", "보내기");
    send.type = "submit";
    form.append(input, send);

    panel.append(header, log, form);
    if (CONFIG.DISCLAIMER) panel.append(el("div", "dartchat-footer", CONFIG.DISCLAIMER));

    // ---- 떠 있는 버튼 ----
    if (!inline) {
      launcher = el("button", "dartchat-launcher", "💬");
      launcher.type = "button";
      launcher.setAttribute("aria-label", "챗봇 열기");
      launcher.addEventListener("click", () => toggle(true));
      root.append(launcher);
    }
    root.append(panel);

    function toggle(open) {
      panel.hidden = !open;
      if (launcher) launcher.hidden = open;
      if (open) input.focus();
    }

    function addMessage(text, kind) {
      const node = el("div", "dartchat-msg " + kind, text);
      log.append(node);
      log.scrollTop = log.scrollHeight;
      return node;
    }

    function addSources(items) {
      if (!items || items.length === 0) return;
      const box = el("div", "dartchat-sources");
      box.append(el("div", "dartchat-sources-title", "출처"));
      items.forEach((s) => {
        const label = `[${s.source_id}] ${s.corp_name} · ${s.report_name || "보고서"}`;
        if (s.dart_url) {
          const a = el("a", null, label);
          a.href = s.dart_url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          box.append(a);
        } else {
          box.append(el("span", null, label));
        }
      });
      log.append(box);
      log.scrollTop = log.scrollHeight;
    }

    function showTyping() {
      const node = el("div", "dartchat-msg bot");
      const dots = el("span", "dartchat-typing");
      dots.append(el("i"), el("i"), el("i"));
      node.append(dots);
      log.append(node);
      log.scrollTop = log.scrollHeight;
      return node;
    }

    async function ask(question) {
      history.push({ role: "user", content: question });
      const typing = showTyping();
      send.disabled = true;

      try {
        const res = await fetch(CONFIG.API_BASE + "/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json", ...EXTRA_HEADERS },
          body: JSON.stringify({ messages: history.slice(-CONFIG.MAX_HISTORY) }),
        });

        let payload = null;
        try {
          payload = await res.json();
        } catch (_) {
          /* 본문이 JSON이 아닌 경우 아래에서 상태 코드로 처리 */
        }

        if (!res.ok) {
          const detail = payload && payload.detail;
          throw new Error(
            typeof detail === "string" && detail
              ? detail
              : ERROR_BY_STATUS[res.status] || `요청에 실패했습니다. (${res.status})`
          );
        }

        typing.remove();
        addMessage(payload.answer, "bot");
        history.push({ role: "assistant", content: payload.answer });
        addSources(payload.sources);
      } catch (err) {
        typing.remove();
        history.pop(); // 실패한 질문은 대화 기록에서 제거해 다음 요청을 오염시키지 않는다
        const offline =
          err instanceof TypeError
            ? "챗봇 서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요."
            : err.message;
        addMessage(offline, "err");
      } finally {
        send.disabled = false;
        input.focus();
      }
    }

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const question = input.value.trim();
      if (!question || send.disabled) return;
      addMessage(question, "user");
      input.value = "";
      input.style.height = "auto";
      ask(question);
    });

    // Enter 전송, Shift+Enter 줄바꿈
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        form.requestSubmit();
      }
    });
    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 96) + "px";
    });

    (target || document.body).append(root);
    return { root, open: () => toggle(true), close: () => toggle(false) };
  }

  const DartChat = {
    config: CONFIG,
    mount(selector) {
      let target = null;
      if (selector) {
        target = typeof selector === "string" ? document.querySelector(selector) : selector;
        if (!target) {
          console.warn("[DartChat] 대상 요소를 찾지 못해 떠 있는 버튼으로 표시합니다:", selector);
        }
      }
      return Widget(target);
    },
  };

  window.DartChat = DartChat;

  // script 태그에 data-dartchat-auto 가 있으면 자동 실행
  const current = document.currentScript;
  if (current && current.hasAttribute("data-dartchat-auto")) {
    const sel = current.getAttribute("data-dartchat-target");
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => DartChat.mount(sel));
    } else {
      DartChat.mount(sel);
    }
  }
})();
