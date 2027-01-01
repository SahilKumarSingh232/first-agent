import pytest

from tracker.models import fresh_state
from tracker.services import mutate
from tracker.queries import local_query, answer_query


@pytest.fixture
def state():
    s = fresh_state()
    for description, amount, category, day in [
        ("tea", "20", "food", "2027-01-01"),
        ("coke", "40", "food", "2027-01-01"),
        ("Serum", "600", "shopping", "2027-01-01"),
        ("Coffee", "35", "food", "2026-12-31"),
        ("Coffee beans", "15", "food", "2027-01-01"),
    ]:
        s = mutate(s, "add_expense", {"description": description, "amount": amount,
                   "currency": "INR", "category_id": category, "date": day})
    return s


@pytest.mark.parametrize("question", [
    "how i spend on coffee", "how much have I spent on coffee?",
    "How much did I spend on coffee", "total spent on coffee",
])
def test_description_totals(state, question):
    query = local_query(question, state, "2027-01-01")
    assert query is not None
    assert "INR 50.00" in answer_query(state, query, "2027-01-01")


def test_missing_description_is_not_category_total(state):
    query = local_query("how much have I spent on pizza?", state, "2027-01-01")
    answer = answer_query(state, query, "2027-01-01")
    assert "No matching expenses" in answer
    assert "INR 0.00" in answer


def test_period_and_category(state):
    query = local_query("How much did I spend on coffee today?", state, "2027-01-01")
    assert "INR 15.00" in answer_query(state, query, "2027-01-01")
    query = local_query("How much did I spend on Food this month?", state, "2027-01-01")
    assert "INR 75.00" in answer_query(state, query, "2027-01-01")


@pytest.mark.parametrize("command", [
    "I spent 20 on coffee", "Add 20 for coffee", "Change ID 2 to 50",
    "Delete the coffee expense", "Update coffee to 40",
])
def test_commands_are_not_queries(state, command):
    assert local_query(command, state, "2027-01-01") is None


def test_count_and_id(state):
    query = local_query("How many coffee expenses are there?", state, "2027-01-01")
    assert "2 matching expenses" in answer_query(state, query, "2027-01-01")
    query = local_query("Show expense ID 2", state, "2027-01-01")
    answer = answer_query(state, query, "2027-01-01")
    assert "coke" in answer and "tea" not in answer


def test_breakdown_percent_and_comparison(state):
    answer = answer_query(state, {"metric": "breakdown", "group": "month"}, "2027-01-01")
    assert "2026-12" in answer and "2027-01" in answer
    answer = answer_query(state, {"metric": "percent", "search": "coffee"}, "2027-01-01")
    assert "7.0%" in answer
    answer = answer_query(state, {"metric": "compare", "search": "coffee"}, "2027-01-01")
    assert "INR 35.00" in answer and "INR 15.00" in answer


def test_extremes_and_median(state):
    assert "Largest · Serum" in answer_query(state, {"metric": "largest"}, "2027-01-01")
    assert "Smallest · Coffee beans" in answer_query(state, {"metric": "smallest"}, "2027-01-01")
    assert "Median expense · INR 35.00" in answer_query(state, {"metric": "median"}, "2027-01-01")


def test_show_category_and_date(state):
    query = local_query("Show Food expenses this month", state, "2027-01-01")
    answer = answer_query(state, query, "2027-01-01")
    assert "INR 75.00" in answer and "Serum" not in answer
    query = local_query("How much on coffee on 2027-01-01", state, "2027-01-01")
    assert "INR 15.00" in answer_query(state, query, "2027-01-01")
