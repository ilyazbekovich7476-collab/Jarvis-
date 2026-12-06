"""Адаптеры моделей JARVIS.

Каждая модель — это класс с одним методом `chat(messages)`.
Чтобы добавить новую модель, достаточно добавить новый класс
и записать его в `build_registry()`.
Ключи берутся ТОЛЬКО из переменных окружения, в коде их нет.
"""
import os
from dataclasses import dataclass

import httpx

TIMEOUT = 60.0


class ModelError(Exception):
    """Понятная ошибка для пользователя (без секретов)."""


@dataclass
class ModelInfo:
    id: str
    title: str


class GeminiAdapter:
    def __init__(self, key: str, model: str):
        self._key = key
        self._model = model
        self.info = ModelInfo(id="gemini", title=f"Gemini ({model})")

    async def chat(self, messages: list[dict], system: str = "") -> str:
        contents = []
        for m in messages:
            role = "model" if m["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        body: dict = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                r = await client.post(
                    url, json=body, headers={"x-goog-api-key": self._key}
                )
        except httpx.HTTPError:
            raise ModelError("Gemini не отвечает. Попробуй ещё раз.")
        if r.status_code == 429:
            raise ModelError("Gemini: лимит запросов. Подожди минуту.")
        if r.status_code in (400, 401, 403):
            raise ModelError("Gemini: ключ не подошёл. Проверь GEMINI_KEY.")
        if r.status_code != 200:
            raise ModelError(f"Gemini: ошибка {r.status_code}.")
        try:
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, ValueError):
            raise ModelError("Gemini вернул пустой ответ.")


class OpenRouterAdapter:
    """Любая модель через OpenRouter (формат OpenAI)."""

    def __init__(self, key: str, model: str, model_id: str, title: str):
        self._key = key
        self._model = model
        self.info = ModelInfo(id=model_id, title=title)

    async def chat(self, messages: list[dict], system: str = "") -> str:
        msgs = ([{"role": "system", "content": system}] if system else []) + messages
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                r = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    json={"model": self._model, "messages": msgs},
                    headers={"Authorization": f"Bearer {self._key}"},
                )
        except httpx.HTTPError:
            raise ModelError("OpenRouter не отвечает. Попробуй ещё раз.")
        if r.status_code == 429:
            raise ModelError("OpenRouter: лимит запросов на сегодня.")
        if r.status_code in (401, 403):
            raise ModelError("OpenRouter: ключ не подошёл. Проверь OPENROUTER_KEY.")
        if r.status_code != 200:
            raise ModelError(f"OpenRouter: ошибка {r.status_code}.")
        try:
            return r.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ModelError("OpenRouter вернул пустой ответ.")


def build_registry() -> dict:
    """Собирает только те модели, для которых есть ключ."""
    registry: dict = {}
    gemini_key = os.environ.get("GEMINI_KEY", "").strip()
    if gemini_key:
        a = GeminiAdapter(gemini_key, os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
        registry[a.info.id] = a
    or_key = os.environ.get("OPENROUTER_KEY", "").strip()
    if or_key:
        # Две модели через OpenRouter. Список бесплатных моделей часто меняется,
        # поэтому названия можно поправить в настройках сервера без правки кода:
        #   OPENROUTER_MODEL_1, OPENROUTER_MODEL_2.
        # В списке модель подписана своим настоящим названием, чтобы не вводить в заблуждение.
        for n, default in (("1", "openrouter/free"), ("2", "nvidia/nemotron-3-ultra-550b-a55b:free")):
            name = os.environ.get(f"OPENROUTER_MODEL_{n}", default).strip() or default
            m = OpenRouterAdapter(or_key, name, f"openrouter{n}", f"{name} (OpenRouter)")
            registry[m.info.id] = m
    return registry
