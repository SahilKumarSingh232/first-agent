"""Tests for the browser-local application's deterministic domain logic."""
from copy import deepcopy
from decimal import Decimal

import pytest
from pydantic import ValidationError

from tracker.backup import export_backup, import_backup
from tracker.gemini import Intent, prepare
from tracker.models import fresh_state, money
from tracker.services import mutate, roll_day, budget_status, filtered_rows, calculate


def expense(amount="250", **extra):
    return dict(description="Lunch", amount=amount, currency="INR",
                category_id="food", date="2027-01-01", **extra)


@pytest.fixture
def state():
    return mutate(fresh_state(), "add_expense", expense())


@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity", "1.001", None])
def test_invalid_money(amount):
    with pytest.raises(ValueError): money(amount)


def test_exact_money():
    assert money("0.29") == 29
    assert money("250.50") == 25050


def test_update_delete_undo(state):
    key = state["expenses"][0]["id"]
    changed = mutate(state, "update_expense", {"ids":[key],"changes":{"amount":"300"}})
    assert changed["expenses"][0]["amount_minor"] == 30000
    assert state["expenses"][0]["amount_minor"] == 25000
    deleted = mutate(changed, "delete_expense", {"ids":[key]})
    assert deleted["expenses"] == []
    assert mutate(deleted, "undo", {})["expenses"] == changed["expenses"]


def test_split_and_merge(state):
    key = state["expenses"][0]["id"]
    split = mutate(state, "split_expense", {"id":key,"parts":3})
    assert split["expenses"][0]["amount_minor"] == 8334
    assert "250" in split["expenses"][0]["notes"]
    duplicate = mutate(split, "duplicate_expense", {"id":key})
    ids = [r["id"] for r in duplicate["expenses"]]
    merged = mutate(duplicate, "merge_expenses", {"ids":ids})
    assert len(merged["expenses"]) == 1
    assert merged["expenses"][0]["amount_minor"] == 16668


def test_no_cross_currency_merge(state):
    other = expense()
    other["currency"] = "USD"
    two = mutate(state, "add_expense", other)
    with pytest.raises(ValueError):
        mutate(two, "merge_expenses", {"ids":[r["id"] for r in two["expenses"]]})


def test_budget(state):
    state = mutate(state, "set_budget", {"amount":"300","currency":"INR","category_id":"food","threshold":80})
    result = budget_status(state,state["budgets"][0],"2027-01")
    assert result["remaining"] == 5000 and result["warning"]
    assert result["percent"] == Decimal(25000)*100/30000
    state = mutate(state, "delete_budget", {"id":state["budgets"][0]["id"]})
    assert not state["budgets"]


def test_columns_views_and_calculation(state):
    state = mutate(state,"add_column",{"label":"Work","type":"boolean"})
    key = state["columns"][-1]["id"]
    state = mutate(state,"column_settings",{"id":key,"changes":{"label":"Work expense"}})
    order = [c["id"] for c in state["columns"]][::-1]
    state = mutate(state,"reorder_columns",{"ids":order})
    assert state["columns"][0]["id"] == key
    state = mutate(state,"add_column",{"label":"Half","type":"number",
        "calculation":{"left":{"field":"amount_minor"},"op":"divide","right":"2"}})
    assert calculate(state["columns"][-1],state["expenses"][0]) == Decimal("125")
    state = mutate(state,"save_view",{"name":"Food","columns":order,"filters":{"category_id":"food"}})
    restored = import_backup(export_backup(state))
    assert restored["views"][0]["name"] == "Food"
    assert restored["columns"][0]["label"] == "Work expense"


def test_field_validation(state):
    state = mutate(state,"add_column",{"label":"Payment","type":"dropdown","options":["Cash","Card"]})
    key = state["columns"][-1]["id"]
    with pytest.raises(ValueError):
        mutate(state,"update_expense",{"ids":[state["expenses"][0]["id"]],"changes":{"custom_fields":{key:"UPI"}}})
    with pytest.raises(ValueError):
        mutate(state,"remove_column",{"id":"description"})


def test_daily_memory_preserves_data(state):
    roll_day(state,"2027-01-01")
    state["messages"] = [{"role":"user","text":"hello"}]
    roll_day(state,"2027-01-01")
    roll_day(state,"2027-01-01")
    assert state["messages"]
    expenses = deepcopy(state["expenses"])
    history = deepcopy(state["history"])
    roll_day(state,"2027-01-02")
    assert state["messages"] == []
    assert state["expenses"] == expenses and state["history"] == history
    assert len(filtered_rows(state,{"start":"2027-01-01","end":"2027-01-01"})) == 1


def test_backup_merge_replace_and_validation(state):
    backup = export_backup(state)
    assert "api_key" not in backup
    restored = import_backup(backup)
    assert restored == state
    merged = mutate(state,"import",{"mode":"merge","state":restored})
    assert len(merged["expenses"]) == 1
    replaced = mutate(state,"import",{"mode":"replace","state":fresh_state()})
    assert not replaced["expenses"]
    for invalid in ("{}",'{"schema_version": 99}',"not json"):
        with pytest.raises(ValueError): import_backup(invalid)


def test_category_rule_and_reassignment(state):
    state = mutate(state,"create_category",{"name":"Gym"})
    gym = state["categories"][-1]["id"]
    state = mutate(state,"set_rule",{"phrase":"fitness","category_id":gym})
    row = expense()
    row.pop("category_id")
    row["description"] = "Fitness class"
    state = mutate(state,"add_expense",row)
    assert state["expenses"][-1]["category_id"] == gym
    with pytest.raises(ValueError): mutate(state,"delete_category",{"id":gym})
    state = mutate(state,"merge_categories",{"id":gym,"target":"food"})
    assert state["expenses"][-1]["category_id"] == "food"


def test_agent_requires_amount_and_rejects_unknown_tool(state):
    intent = Intent.model_validate({"tool":"add_expense","arguments":{"expenses":[{"description":"Lunch","date":"2027-01-01"}]}})
    assert prepare(intent,state)[0] == "message"
    with pytest.raises(ValidationError): Intent.model_validate({"tool":"unknown"})
    with pytest.raises(ValueError): mutate(state,"unknown",{})


def test_agent_proposal_does_not_mutate_source(state):
    original = deepcopy(state)
    intent = Intent.model_validate({"tool":"add_expense","arguments":{"expenses":[expense()]}})
    kind,data = prepare(intent,state)
    proposal = mutate(state,kind,data)
    assert state == original and len(proposal["expenses"]) == 2


def test_rule_and_preferences_survive_rollover(state):
    state = mutate(state,"preferences",{"currency":"USD"})
    roll_day(state,"2027-02-01")
    assert state["preferences"]["currency"] == "USD"


def test_gemini_audio_uses_structured_response_without_real_api(monkeypatch, state):
    from tracker import gemini
    calls = {}
    class FakeModels:
        def generate_content(self, **kwargs):
            calls.update(kwargs)
            return type("Response", (), {"text":'{"tool":"clarify","question":"Which expense?"}'})()
    class FakeClient:
        def __init__(self, api_key):
            calls["key"] = api_key
            self.models = FakeModels()
        def close(self): calls["closed"] = True
    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    result = gemini.interpret("test-key", "test-model", state, "2027-01-01",
                              audio=b"test audio", mime="audio/wav")
    assert result.tool == "clarify"
    assert calls["model"] == "test-model"
    assert calls["config"].response_json_schema == gemini.response_schema()
    assert calls["closed"]


def test_budget_relative_update(state):
    from tracker.gemini import Intent, prepare
    state = mutate(state, "set_budget", {"amount":"5000","currency":"INR","category_id":"food"})
    intent = Intent.model_validate({"tool":"update_budget","arguments":{
        "id":state["budgets"][0]["id"],"amount":"1000","relative":True}})
    kind, data = prepare(intent,state)
    result = mutate(state,kind,data)
    assert result["budgets"][0]["amount_minor"] == 600000


def test_legacy_conversion_preserves_money(tmp_path):
    from database import Database
    from models import ExpenseInput
    from legacy_to_backup import convert
    db = Database(tmp_path / "legacy.db")
    db.initialize()
    db.add_expense(ExpenseInput("Lunch","250.50","INR","Food","2027-01-01"))
    db.set_budget("2027-01","INR","Food","5000")
    result = convert(db.path)
    assert result["expenses"][0]["amount_minor"] == 25050
    assert result["budgets"][0]["amount_minor"] == 500000
    assert not result["history"]


def test_gemini_errors_are_actionable():
    from google.genai import errors
    from tracker.gemini import friendly_error
    invalid = errors.ClientError(400, {"error":{"message":"API key not valid", "status":"INVALID_ARGUMENT"}})
    quota = errors.ClientError(429, {"error":{"message":"Rate limit", "status":"RESOURCE_EXHAUSTED"}})
    assert "API key" in friendly_error(invalid)
    assert "limit" in friendly_error(quota)


def test_gemini_json_schema_serializes_with_sdk():
    import httpx
    from google import genai
    from google.genai import types
    from tracker.gemini import Intent, response_schema
    import json
    def reply(request):
        body=json.loads(request.content)
        assert "responseJsonSchema" in body["generationConfig"]
        return httpx.Response(200,json={"candidates":[{"content":{"role":"model","parts":[
            {"text":'{"tool":"clarify","question":"OK"}'}]},"finishReason":"STOP"}]})
    client=genai.Client(api_key="dummy",http_options=types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(reply))))
    try:
        response=client.models.generate_content(model="test-model",contents="test",
            config=types.GenerateContentConfig(response_mime_type="application/json",
                                               response_json_schema=response_schema()))
        assert Intent.model_validate_json(response.text).tool == "clarify"
    finally:
        client.close()


def test_table_edits_save_without_deletion_confirmation(state):
    from tracker.services import needs_confirmation
    key = state["expenses"][0]["id"]
    edited = mutate(state, "edit_expense_rows", {"rows":[
        {"id":key,"changes":{"description":"Dinner","amount":"300"}}]})
    assert edited["expenses"][0]["amount_minor"] == 30000
    assert not needs_confirmation(state, edited)
    added = mutate(edited, "add_expense", expense())
    assert not needs_confirmation(edited, added)
    deleted = mutate(edited, "delete_expense", {"ids":[key]})
    assert needs_confirmation(edited, deleted)
    assert mutate(edited, "undo", {})["expenses"] == state["expenses"]


def test_display_ids_renumber_after_deletion(state):
    from tracker.services import sequence_ids
    state = mutate(state, "add_expense", expense())
    state = mutate(state, "add_expense", expense())
    numbers = sequence_ids(state)
    middle = next(key for key, number in numbers.items() if number == 2)
    last = next(key for key, number in numbers.items() if number == 3)
    deleted = mutate(state, "delete_expense", {"ids":[middle]})
    assert sorted(sequence_ids(deleted).values()) == [1, 2]
    assert sequence_ids(deleted)[last] == 2
    assert next(c for c in deleted["columns"] if c["id"]=="id")["visible"]
    assert not next(c for c in deleted["columns"] if c["id"]=="payment_method")["visible"]
