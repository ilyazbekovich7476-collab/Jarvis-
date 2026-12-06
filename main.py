"""JARVIS — сервер, этап 1.

Запуск:  uvicorn main:app --host 0.0.0.0 --port 8000
Секреты (только в настройках сервера, не в коде):
  JARVIS_PASSWORD — пароль входа
  JARVIS_SECRET   — случайная строка для подписи входа
  GEMINI_KEY, OPENROUTER_KEY — ключи моделей
"""
import base64
import hashlib
import hmac
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from models import ModelError, build_registry

BASE = Path(__file__).parent
# Все файлы лежат в одной папке (так проще загрузить с телефона).
# Отдаём ТОЛЬКО эти файлы, чтобы код сервера не был виден снаружи.
PUBLIC_FILES = {
    "style.css", "app.js", "manifest.json", "icon-192.png", "icon-512.png",
}
TOKEN_TTL = 60 * 60 * 24 * 30  # 30 дней
MAX_MESSAGES = 40
MAX_CHARS = 8000

SYSTEM_PROMPT = (
    "Ты JARVIS — личный ИИ-ассистент. Отвечай по-русски, ясно и по делу, "
    "простыми словами. Если не уверен — честно скажи об этом."
)
AUDIT_PROMPT = (
    "Ты независимый технический аудитор. Тебе дают вопрос и ответ другого ИИ. "
    "Найди ошибки, риски и слабые места, предложи улучшения. "
    "Отвечай по-русски, коротко, списком. Если всё верно — так и скажи."
)

app = FastAPI(title="JARVIS")
registry = build_registry()


def _secret() -> bytes:
    s = os.environ.get("JARVIS_SECRET", "")
    if not s:
        raise HTTPException(500, "На сервере не задан JARVIS_SECRET.")
    return s.encode()


def make_token() -> str:
    exp = str(int(time.time()) + TOKEN_TTL)
    sig = hmac.new(_secret(), exp.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{exp}.{sig}".encode()).decode()


def check_token(token: str) -> bool:
    try:
        exp, sig = base64.urlsafe_b64decode(token.encode()).decode().split(".", 1)
        good = hmac.new(_secret(), exp.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and int(exp) > time.time()
    except HTTPException:
        raise
    except Exception:
        return False


def require_auth(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer ") or not check_token(authorization[7:]):
        raise HTTPException(401, "Нужно войти.")


# Простая защита от подбора пароля: не больше 5 попыток в минуту с одного адреса.
_attempts: dict[str, list[float]] = {}


def _rate_limit(ip: str):
    now = time.time()
    hits = [t for t in _attempts.get(ip, []) if now - t < 60]
    if len(hits) >= 5:
        raise HTTPException(429, "Слишком много попыток. Подожди минуту.")
    hits.append(now)
    _attempts[ip] = hits


class LoginIn(BaseModel):
    password: str = Field(max_length=200)


class Msg(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=MAX_CHARS)


class ChatIn(BaseModel):
    model: str
    messages: list[Msg] = Field(min_length=1, max_length=MAX_MESSAGES)
    audit_by: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/login")
def login(data: LoginIn, x_forwarded_for: str = Header(default="local")):
    _rate_limit(x_forwarded_for.split(",")[0].strip())
    expected = os.environ.get("JARVIS_PASSWORD", "")
    if not expected:
        raise HTTPException(500, "На сервере не задан JARVIS_PASSWORD.")
    if not hmac.compare_digest(data.password.encode(), expected.encode()):
        raise HTTPException(401, "Неверный пароль.")
    return {"token": make_token()}


@app.get("/api/models", dependencies=[Depends(require_auth)])
def list_models():
    return {"models": [{"id": m.info.id, "title": m.info.title} for m in registry.values()]}


@app.post("/api/chat", dependencies=[Depends(require_auth)])
async def chat(data: ChatIn):
    model = registry.get(data.model)
    if not model:
        raise HTTPException(400, "Эта модель не подключена. Проверь ключи на сервере.")
    msgs = [m.model_dump() for m in data.messages]
    try:
        reply = await model.chat(msgs, system=SYSTEM_PROMPT)
    except ModelError as e:
        raise HTTPException(502, str(e))

    result = {"reply": reply, "model": model.info.title, "audit": None}

    if data.audit_by:
        auditor = registry.get(data.audit_by)
        if not auditor:
            result["audit"] = "Аудитор не подключён."
        else:
            question = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
            packet = f"ВОПРОС:\n{question}\n\nОТВЕТ ИИ:\n{reply}"
            try:
                result["audit"] = await auditor.chat(
                    [{"role": "user", "content": packet[: MAX_CHARS * 2]}],
                    system=AUDIT_PROMPT,
                )
                result["audit_model"] = auditor.info.title
            except ModelError as e:
                result["audit"] = f"Аудит не удался: {e}"
    return result


@app.get("/")
def index():
    return FileResponse(BASE / "index.html")


@app.get("/sw.js")
def service_worker():
    # Service worker должен отдаваться из корня, чтобы работать на всём сайте.
    return FileResponse(BASE / "sw.js", media_type="application/javascript")


@app.get("/static/{name}")
def public_file(name: str):
    if name not in PUBLIC_FILES:
        raise HTTPException(404, "Не найдено.")
    return FileResponse(BASE / name)
