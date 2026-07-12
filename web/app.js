const form = document.getElementById("chat-form");
const input = document.getElementById("question");
const send = document.getElementById("send");
const transcript = document.getElementById("transcript");
const errorBox = document.getElementById("error");
const sources = document.getElementById("sources");
const sourcesSection = document.getElementById("sources-section");
const history = [];

function textElement(tag, value, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = value;
  return node;
}

function addMessage(role, content) {
  const node = document.createElement("div");
  node.className = `message ${role}`;
  node.append(textElement("p", content));
  transcript.append(node);
  transcript.scrollTop = transcript.scrollHeight;
}

function showSources(items) {
  sources.replaceChildren();
  sourcesSection.hidden = items.length === 0;
  items.forEach((item) => {
    const card = document.createElement("article");
    card.className = "source-card";
    card.append(textElement("strong", `[${item.source_id}] ${item.corp_name}`));
    card.append(textElement("span", item.report_name || "보고서 정보 없음"));
    if (item.receipt_date) card.append(textElement("span", `접수일 ${item.receipt_date}`));
    if (item.dart_url) {
      const link = textElement("a", "DART 원문 열기");
      link.href = item.dart_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      card.append(link);
    }
    sources.append(card);
  });
}

async function loadStatus() {
  try {
    const [healthResponse, companiesResponse] = await Promise.all([fetch("/api/health"), fetch("/api/companies")]);
    if (!healthResponse.ok || !companiesResponse.ok) throw new Error("서비스 정보를 불러오지 못했습니다.");
    const health = await healthResponse.json();
    const catalog = await companiesResponse.json();
    const mode = document.getElementById("mode");
    mode.textContent = health.app_mode === "mock" ? "MOCK 모드" : `${health.device.toUpperCase()} 준비됨`;
    mode.classList.toggle("mock", health.app_mode === "mock");
    const container = document.getElementById("companies");
    catalog.companies.forEach((company) => container.append(textElement("span", company.name)));
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || send.disabled) return;
  errorBox.hidden = true;
  addMessage("user", question);
  history.push({ role: "user", content: question });
  input.value = "";
  send.disabled = true;
  send.textContent = "확인 중…";
  try {
    const response = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history.slice(-20) }) });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || "답변 요청에 실패했습니다.");
    addMessage("assistant", payload.answer);
    history.push({ role: "assistant", content: payload.answer });
    showSources(payload.sources || []);
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  } finally {
    send.disabled = false;
    send.textContent = "보내기";
    input.focus();
  }
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

loadStatus();
