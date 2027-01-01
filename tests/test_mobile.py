from fastapi.testclient import TestClient
import pytest

import mobile_server
from database import Database
from models import ExpenseInput


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = Database(tmp_path / "mobile.db")
    db.initialize()
    monkeypatch.setattr(mobile_server, "db", db)
    mobile_server.pending.clear()
    mobile_server.completed.clear()
    with TestClient(mobile_server.app) as client:
        yield client


def test_mobile_shell(client):
    assert client.get("/").status_code == 200
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/api/config").json()["currencies"]


def test_mobile_delete_preview_then_confirm(client):
    item_id = mobile_server.db.add_expense(ExpenseInput("Coffee", "25", "INR", "Food", "2026-12-30"))
    preview = client.post("/api/delete/preview", json={"expense_ids": [item_id]}).json()
    assert mobile_server.db.get_expense(item_id)
    assert client.post("/api/delete/confirm", json={"token": preview["token"]}).status_code == 200
    assert mobile_server.db.get_expense(item_id) is None
    assert client.post("/api/delete/confirm", json={"token": preview["token"]}).status_code == 400


def test_voice_retries_do_not_duplicate(client, monkeypatch):
    calls = []
    def process(db, payload):
        calls.append(payload["id"])
        return {"id": db.add_expense(ExpenseInput("Lunch", "100", "INR", "Food", "2026-12-30"))}
    monkeypatch.setattr(mobile_server, "process_voice_command", process)
    payload = {"id": "same-recording", "mime": "audio/wav", "audio": "test"}
    assert client.post("/api/voice", json=payload).json() == client.post("/api/voice", json=payload).json()
    assert len(calls) == 1
    assert len(mobile_server.db.list_expenses()) == 1


def test_mobile_edit(client):
    item_id = mobile_server.db.add_expense(ExpenseInput("Coffee", "25", "INR", "Food", "2026-12-30"))
    response = client.put(f"/api/expenses/{item_id}", json={
        "description": "Coffee", "amount": "30.50", "currency": "INR",
        "category": "Food", "date": "2026-12-30"})
    assert response.status_code == 200
    assert mobile_server.db.get_expense(item_id)["amount_minor"] == 3050

