import json

import pytest

import agent
from database import Database


def test_agent_proposes_without_saving(tmp_path, monkeypatch):
    db = Database(tmp_path / "agent.db")
    db.initialize()
    arguments = {"description": "Lunch", "amount": "250", "currency": "INR",
                 "category": "Food", "date": "2026-12-30"}
    monkeypatch.setattr(agent, "chat", lambda *args, **kwargs: {
        "content": json.dumps({"name": "add_expense", "arguments": arguments})})
    assert agent.run_agent(db, text="Lunch 250 rupees today")["kind"] == "add_expense"
    assert db.list_expenses() == []


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.setattr(agent, "NVIDIA_API_KEY", "")
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        agent.chat([{"role": "user", "content": "Hello"}])


def test_transcription(monkeypatch):
    monkeypatch.setattr(agent, "chat", lambda *args, **kwargs: {"content": "Lunch 250 today"})
    assert agent.transcribe_audio(b"audio", "audio/wav") == "Lunch 250 today"


def test_tool_call_parsing():
    call = {"function": {"name": "get_summary", "arguments": '{"currency":"ALL"}'}}
    assert agent.parse_call({"tool_calls": [call]}) == ("get_summary", {"currency": "ALL"})


def test_invalid_response_does_not_become_action():
    with pytest.raises(ValueError):
        agent.parse_call({"content": "Please try again"})

