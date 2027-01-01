import base64

import pytest

import voice_recorder
from database import Database


@pytest.fixture
def db(tmp_path):
    db = Database(tmp_path / "voice.db")
    db.initialize()
    return db


def payload():
    return {"id": "test", "mime": "audio/wav",
            "audio": base64.b64encode(b"RIFFxxxxWAVEtest").decode()}


def test_voice_saves_valid_new_expense(db, monkeypatch):
    monkeypatch.setattr(voice_recorder, "transcribe_audio", lambda *args: "Lunch 250 today")
    monkeypatch.setattr(voice_recorder, "run_agent", lambda *args, **kwargs: {
        "kind": "add_expense", "data": {"description": "Lunch", "amount": "250",
        "currency": "INR", "category": "Food", "date": "2026-12-30"}})
    result = voice_recorder.process_voice_command(db, payload())
    assert result["id"]
    assert db.get_expense(result["id"])["amount_minor"] == 25000


@pytest.mark.parametrize("kind", ["clarify", "set_budget"])
def test_voice_never_commits_other_actions(db, monkeypatch, kind):
    monkeypatch.setattr(voice_recorder, "transcribe_audio", lambda *args: "Unclear")
    monkeypatch.setattr(voice_recorder, "run_agent", lambda *args, **kwargs: {
        "kind": kind, "question": "What amount?"})
    assert "question" in voice_recorder.process_voice_command(db, payload())
    assert db.list_expenses() == []


def test_invalid_audio_is_rejected(db):
    with pytest.raises(ValueError):
        voice_recorder.process_voice_command(db, {"mime": "audio/wav", "audio": "invalid!"})


def test_voice_returns_read_only_answer(db, monkeypatch):
    monkeypatch.setattr(voice_recorder, "transcribe_audio", lambda *args: "How much did I spend on food?")
    answer = {"type": "summary", "total": "INR 0.00"}
    monkeypatch.setattr(voice_recorder, "run_agent", lambda *args, **kwargs: {
        "kind": "result", "data": answer})
    result = voice_recorder.process_voice_command(db, payload())
    assert result["answer"] == answer
    assert db.list_expenses() == []


def test_voice_delete_waits_for_confirmation(db, monkeypatch):
    from models import ExpenseInput
    from expense_tools import prepare_action
    item_id = db.add_expense(ExpenseInput("Coffee", "25", "INR", "Food", "2026-12-30"))
    action = prepare_action(db, "delete_expense", {"expense_id": item_id})
    monkeypatch.setattr(voice_recorder, "transcribe_audio", lambda *args: "Delete coffee")
    monkeypatch.setattr(voice_recorder, "run_agent", lambda *args, **kwargs: action)
    result = voice_recorder.process_voice_command(db, payload())
    assert result["pending_delete"] == action
    assert db.get_expense(item_id) is not None

