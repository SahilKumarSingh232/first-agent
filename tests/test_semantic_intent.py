import pytest

from tracker.gemini import Intent, prepare
from tracker import gemini
from tracker.models import fresh_state
from tracker.queries import answer_query
from tracker.services import mutate


@pytest.fixture
def state():
    s = fresh_state()
    for description, amount, category in [
        ("Coke", "40", "food"), ("Pepsi", "30", "food"),
        ("Bus fare", "20", "transport"), ("Tea", "10", "food"),
    ]:
        s = mutate(s, "add_expense", {"description": description, "amount": amount,
                   "category_id": category, "currency": "INR", "date": "2027-01-01"})
    return s


def test_semantic_item_selection_uses_actual_records(state):
    intent = Intent(tool="get_summary", arguments={
        "scope": "descriptions", "description_matches": ["Coke", "Pepsi"],
        "label": "fizzy drinks"})
    operation, query = prepare(intent, state)
    assert operation == "query"
    answer = answer_query(state, query, "2027-01-01")
    assert "INR 70.00" in answer and "2 matching expenses" in answer


def test_semantic_category_selection(state):
    operation, query = prepare(Intent(tool="get_summary", arguments={
        "scope": "categories", "category_ids": ["transport"], "label": "getting around"}), state)
    assert operation == "query"
    assert "INR 20.00" in answer_query(state, query, "2027-01-01")


def test_unknown_semantic_matches_never_return_entire_table(state):
    operation, query = prepare(Intent(tool="get_summary", arguments={
        "scope": "descriptions", "description_matches": ["Coffee"], "label": "coffee"}), state)
    answer = answer_query(state, query, "2027-01-01")
    assert "No matching expenses for coffee" in answer and "INR 0.00" in answer


def test_ambiguous_semantic_change_requires_specific_target(state):
    intent = Intent(tool="update_expense", arguments={
        "description_matches": ["Coke", "Pepsi"], "changes": {"amount": "50"}})
    operation, message = prepare(intent, state)
    assert operation == "message" and "Several expenses" in message
    intent.arguments.all_matches = True
    operation, data = prepare(intent, state)
    assert operation == "update_expense" and len(data["ids"]) == 2


def test_interpret_sends_catalog_and_uses_model_intent(state, monkeypatch):
    from types import SimpleNamespace
    import json

    class FakeClient:
        def __init__(self, **kwargs):
            self.models = self

        def generate_content(self, **kwargs):
            instruction = kwargs["contents"][0]
            assert '"Coke"' in instruction and '"Pepsi"' in instruction
            assert "First understand the user's intent" in instruction
            return SimpleNamespace(text=json.dumps({
                "tool": "get_summary", "arguments": {
                    "scope": "descriptions", "description_matches": ["Coke", "Pepsi"],
                    "label": "fizzy drinks"}}))

        def close(self):
            pass

    monkeypatch.setattr(gemini.genai, "Client", FakeClient)
    intent = gemini.interpret("test", "test-model", state, "2027-01-01",
                              text="How much did I spend on fizzy drinks?")
    operation, query = gemini.prepare(intent, state)
    assert operation == "query"
    assert "INR 70.00" in answer_query(state, query, "2027-01-01")
