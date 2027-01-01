import base64
from fastapi.testclient import TestClient
import mobile_server


def test_interpret_returns_intent_without_saving(monkeypatch):
    monkeypatch.setattr(mobile_server, "transcribe_recording", lambda _: "How much on coffee?")
    def interpret(db, **kwargs):
        assert db is None
        assert kwargs["interpret_only"] is True
        return {"name": "get_summary", "arguments": {"search": "coffee"}}
    monkeypatch.setattr(mobile_server, "run_agent", interpret)
    with TestClient(mobile_server.app) as client:
        response = client.post("/api/interpret", json={
            "id": "test", "mime": "audio/wav", "audio": base64.b64encode(b"test").decode()})
    assert response.status_code == 200
    assert response.json()["action"]["name"] == "get_summary"


def test_text_interpret_rejects_empty_input():
    with TestClient(mobile_server.app) as client:
        assert client.post("/api/interpret-text", json={"text": ""}).status_code == 422
