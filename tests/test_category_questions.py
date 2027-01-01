import pytest

from tracker.models import fresh_state
from tracker.services import mutate
from tracker.queries import category_question, answer_query


@pytest.fixture
def state():
    s = fresh_state()
    for description, amount, category, day in [
        ("Taxi", "120", "transport", "2027-01-02"),
        ("Bus", "30", "transport", "2027-01-02"),
        ("Train", "200", "transport", "2027-01-01"),
        ("Lunch", "80", "food", "2027-01-02"),
    ]:
        s = mutate(s, "add_expense", {"description": description, "amount": amount,
                   "category_id": category, "currency": "INR", "date": day})
    return s


@pytest.mark.parametrize("question", [
    "How much have I spent on traveling today?",
    "How much did I spend on travelling today?",
    "How much have I spent traveling today?",
    "How much did I spend on commuting today?",
    "Show getting around expenses today",
])
def test_travel_today(state, question):
    query = category_question(question, state, "2027-01-02")
    assert query is not None
    answer = answer_query(state, query, "2027-01-02")
    assert "INR 150.00" in answer
    assert "2027-01-02" in answer


def test_no_travel_today(state):
    query = category_question("How much on travel today?", state, "2027-01-03")
    assert "INR 0.00" in answer_query(state, query, "2027-01-03")


def test_changes_are_not_routed_as_questions(state):
    assert category_question("Add 100 for traveling today", state, "2027-01-02") is None
