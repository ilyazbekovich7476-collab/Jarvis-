"use strict";

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = "jarvis_token";
let history = []; // [{role, content}]
let busy = false;

function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
}
function setToken(t) {
  try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch {}
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = "Bearer " + token;
  const res = await fetch(path, { ...options, headers });
  let data = {};
  try { data = await res.json(); } catch {}
  if (res.status === 401 && path !== "/api/login") { showLogin(); }
  if (!res.ok) throw new Error(data.detail || "Ошибка " + res.status);
  return data;
}

function showLogin() {
  setToken("");
  $("app").classList.add("hidden");
  $("login").classList.remove("hidden");
}

async function showApp() {
  $("login").classList.add("hidden");
  $("app").classList.remove("hidden");
  try {
    const { models } = await api("/api/models");
    fillModels(models);
  } catch (e) {
    addMessage("error", e.message);
  }
  renderEmpty();
}

function fillModels(models) {
  const main = $("model"), aud = $("auditor");
  main.innerHTML = ""; aud.innerHTML = "";
  if (!models.length) {
    addMessage("error", "Ни одна модель не подключена. Добавь ключи в настройках сервера.");
    return;
  }
  for (const m of models) {
    main.add(new Option(m.title, m.id));
    aud.add(new Option(m.title, m.id));
  }
  // По умолчанию аудитор — другая модель, если она есть.
  if (models.length > 1) aud.selectedIndex = 1;
}

function renderEmpty() {
  if (history.length) return;
  const chat = $("chat");
  if (chat.children.length === 0) {
    const d = document.createElement("div");
    d.className = "empty";
    d.textContent = "Я на связи. Напиши, чем помочь.";
    chat.appendChild(d);
  }
}

function clearEmpty() {
  const e = document.querySelector(".empty");
  if (e) e.remove();
}

function addMessage(kind, text, who) {
  clearEmpty();
  const d = document.createElement("div");
  d.className = "msg " + kind;
  if (who) {
    const w = document.createElement("span");
    w.className = "who";
    w.textContent = who;
    d.appendChild(w);
  }
  d.appendChild(document.createTextNode(text)); // textContent: никакого HTML от модели
  $("chat").appendChild(d);
  scrollDown();
  return d;
}

function addAudit(text, who) {
  const d = document.createElement("div");
  d.className = "audit";
  const b = document.createElement("b");
  b.textContent = "Аудит" + (who ? " · " + who : "") + ": ";
  d.appendChild(b);
  d.appendChild(document.createTextNode(text));
  $("chat").appendChild(d);
  scrollDown();
}

function scrollDown() {
  const c = $("chat");
  c.scrollTop = c.scrollHeight;
}

function setBusy(v) {
  busy = v;
  $("orb").classList.toggle("busy", v);
  $("send").disabled = v;
}

async function send(text) {
  if (busy || !text.trim()) return;
  setBusy(true);
  addMessage("user", text);
  history.push({ role: "user", content: text });
  const body = { model: $("model").value, messages: history };
  if ($("audit-on").checked) body.audit_by = $("auditor").value;
  try {
    const r = await api("/api/chat", { method: "POST", body: JSON.stringify(body) });
    history.push({ role: "assistant", content: r.reply });
    addMessage("assistant", r.reply, r.model);
    if (r.audit) addAudit(r.audit, r.audit_model);
  } catch (e) {
    history.pop(); // сообщение не ушло — убираем из истории
    addMessage("error", e.message);
  } finally {
    setBusy(false);
  }
}

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("login-error").textContent = "";
  try {
    const r = await api("/api/login", { method: "POST", body: JSON.stringify({ password: $("password").value }) });
    setToken(r.token);
    $("password").value = "";
    showApp();
  } catch (e) {
    $("login-error").textContent = e.message;
  }
});

$("composer").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const text = $("input").value;
  $("input").value = "";
  autosize();
  send(text);
});

$("input").addEventListener("keydown", (ev) => {
  // Enter — отправить на компьютере; на телефоне Enter даёт новую строку.
  if (ev.key === "Enter" && !ev.shiftKey && window.matchMedia("(min-width: 800px)").matches) {
    ev.preventDefault();
    $("composer").requestSubmit();
  }
});
$("input").addEventListener("input", autosize);
function autosize() {
  const t = $("input");
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 140) + "px";
}

$("audit-on").addEventListener("change", () => { $("auditor").disabled = !$("audit-on").checked; });
$("clear").addEventListener("click", () => {
  history = [];
  $("chat").innerHTML = "";
  renderEmpty();
});
$("logout").addEventListener("click", () => {
  history = [];
  $("chat").innerHTML = "";
  showLogin();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

if (getToken()) showApp(); else showLogin();
