import json

import pytest

import agent
from database import Database
from expense_tools import prepare_action, commit_action
from models import ExpenseInput
import voice_recorder


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "bulk.db")
    database.initialize()
    for name in ("Coffee", "Lunch", "Taxi"):
        database.add_expense(ExpenseInput(name, "100", "INR", "Other", "2026-12-30"))
    return database


def test_bulk_update_preview_and_confirm(db):
    action = prepare_action(db, "update_expense", {"expense_ids": [1, 2], "category": "Food"})
    assert db.get_expense(1)["category"] == "Other"
    commit_action(db, action)
    assert db.get_expense(1)["category"] == db.get_expense(2)["category"] == "Food"
    assert db.get_expense(3)["category"] == "Other"


def test_changed_row_cancels_entire_update(db):
    action = prepare_action(db, "update_expense", {"expense_ids": [1, 2], "category": "Food"})
    db.update_expense(2, ExpenseInput("Lunch", "120", "INR", "Other", "2026-12-30"))
    with pytest.raises(ValueError, match="changed"):
        commit_action(db, action)
    assert db.get_expense(1)["category"] == "Other"


def test_description_resolves_against_real_rows(db, monkeypatch):
    replies = iter([
        {"name": "update_expense", "arguments": {"target": "coffee", "category": "Food"}},
        {"ids": [1], "question": None},
    ])
    monkeypatch.setattr(agent, "chat", lambda *a, **kw: {"content": json.dumps(next(replies))})
    result = agent.run_agent(db, text="Change my coffee category to Food")
    assert result["kind"] == "update_expenses"
    assert result["data"][0]["before"]["id"] == 1
    assert db.get_expense(1)["category"] == "Other"


def test_ambiguous_description_asks_without_writing(db, monkeypatch):
    replies = iter([
        {"name": "update_expense", "arguments": {"target": "food", "amount": "200"}},
        {"ids": [1, 2], "question": None},
    ])
    monkeypatch.setattr(agent, "chat", lambda *a, **kw: {"content": json.dumps(next(replies))})
    assert agent.run_agent(db, text="Change my food expense to 200")["kind"] == "clarify"
    assert db.get_expense(1)["amount_minor"] == 10000


def test_voice_update_waits_for_confirmation(db, monkeypatch):
    action = prepare_action(db, "update_expense", {"expense_ids": [1], "amount": "200"})
    monkeypatch.setattr(voice_recorder, "run_agent", lambda *a, **kw: action)
    assert voice_recorder.process_text_command(db, "Change coffee to 200")["pending_update"] == action
    assert db.get_expense(1)["amount_minor"] == 10000


def test_invalid_bulk_changes_never_write(db):
    with pytest.raises(ValueError):
        prepare_action(db, "update_expense", {"expense_ids": [1, 2], "amount": "-5"})
    assert db.get_expense(1)["amount_minor"] == 10000
