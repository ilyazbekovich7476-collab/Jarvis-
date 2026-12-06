import os

os.environ["JARVIS_PASSWORD"] = "test-pass"
os.environ["JARVIS_SECRET"] = "test-secret"

import pytest
from fastapi.testclient import TestClient

import main
from models import ModelError, ModelInfo


class FakeModel:
    def __init__(self, id, reply="ответ", fail=False):
        self.info = ModelInfo(id=id, title=id.upper())
        self._reply, self._fail = reply, fail
        self.last_system = None

    async def chat(self, messages, system=""):
        self.last_system = system
        if self._fail:
            raise ModelError("сломалось")
        return self._reply


@pytest.fixture()
def client():
    main._attempts.clear()
    main.registry.clear()
    main.registry["a"] = FakeModel("a", "привет")
    main.registry["b"] = FakeModel("b", "аудит ок")
    return TestClient(main.app)


def login(client):
    r = client.post("/api/login", json={"password": "test-pass"})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_wrong_password(client):
    assert client.post("/api/login", json={"password": "bad"}).status_code == 401


def test_login_rate_limit(client):
    for _ in range(5):
        client.post("/api/login", json={"password": "bad"})
    assert client.post("/api/login", json={"password": "test-pass"}).status_code == 429


def test_api_requires_auth(client):
    assert client.get("/api/models").status_code == 401
    assert client.post("/api/chat", json={"model": "a", "messages": [{"role": "user", "content": "x"}]}).status_code == 401
    assert client.get("/api/models", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_models_list(client):
    h = login(client)
    ids = [m["id"] for m in client.get("/api/models", headers=h).json()["models"]]
    assert ids == ["a", "b"]


def test_chat(client):
    h = login(client)
    r = client.post("/api/chat", headers=h, json={"model": "a", "messages": [{"role": "user", "content": "привет"}]})
    assert r.status_code == 200
    assert r.json()["reply"] == "привет" and r.json()["audit"] is None


def test_chat_with_audit(client):
    h = login(client)
    r = client.post("/api/chat", headers=h, json={"model": "a", "audit_by": "b", "messages": [{"role": "user", "content": "q"}]})
    j = r.json()
    assert j["audit"] == "аудит ок" and j["audit_model"] == "B"
    assert "аудитор" in main.registry["b"].last_system.lower()


def test_audit_failure_does_not_lose_answer(client):
    h = login(client)
    main.registry["b"] = FakeModel("b", fail=True)
    r = client.post("/api/chat", headers=h, json={"model": "a", "audit_by": "b", "messages": [{"role": "user", "content": "q"}]})
    assert r.status_code == 200 and r.json()["reply"] == "привет" and "Аудит не удался" in r.json()["audit"]


def test_model_error_is_502(client):
    h = login(client)
    main.registry["a"] = FakeModel("a", fail=True)
    r = client.post("/api/chat", headers=h, json={"model": "a", "messages": [{"role": "user", "content": "q"}]})
    assert r.status_code == 502 and "сломалось" in r.json()["detail"]


def test_unknown_model_and_bad_input(client):
    h = login(client)
    assert client.post("/api/chat", headers=h, json={"model": "zzz", "messages": [{"role": "user", "content": "q"}]}).status_code == 400
    assert client.post("/api/chat", headers=h, json={"model": "a", "messages": []}).status_code == 422
    assert client.post("/api/chat", headers=h, json={"model": "a", "messages": [{"role": "system", "content": "q"}]}).status_code == 422
    assert client.post("/api/chat", headers=h, json={"model": "a", "messages": [{"role": "user", "content": "x" * 9000}]}).status_code == 422


def test_expired_token_rejected(client, monkeypatch):
    h = login(client)
    monkeypatch.setattr(main.time, "time", lambda: 9999999999)
    assert client.get("/api/models", headers=h).status_code == 401


def test_pwa_files(client):
    assert client.get("/").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/sw.js").status_code == 200
    assert client.get("/static/manifest.json").json()["display"] == "standalone"
    assert client.get("/static/icon-512.png").status_code == 200


def test_server_code_not_exposed(client):
    for name in ("main.py", "models.py", "test_jarvis.py", "render.yaml", "NOTES.md", "../main.py"):
        assert client.get("/static/" + name).status_code in (404, 422)
    assert client.get("/main.py").status_code == 404
