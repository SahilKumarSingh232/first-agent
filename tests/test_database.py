import pytest

from database import Database
from models import ExpenseInput
from expense_tools import prepare_action, commit_action, get_summary


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()
    return database


def expense(description="Lunch", amount="250", currency="INR", category="Food", day="2026-12-30"):
    return ExpenseInput(description, amount, currency, category, day)


def test_crud(db):
    item_id = db.add_expense(expense())
    assert db.get_expense(item_id)["amount_minor"] == 25000
    db.update_expense(item_id, expense(amount="12.34"))
    assert db.get_expense(item_id)["amount_minor"] == 1234
    db.delete_expense(item_id)
    assert db.get_expense(item_id) is None
    with pytest.raises(ValueError):
        db.update_expense(item_id, expense())


def test_filter_and_currency_summary(db):
    db.add_expense(expense())
    db.add_expense(expense("Train", "20", "USD", "Transport"))
    db.add_expense(expense("Milk", "50", "INR", "Groceries", "2026-11-01"))
    assert len(db.list_expenses("2026-12-01", "2026-12-31", "Food")) == 1
    assert get_summary(db, "2026-12", "INR")["total"] == "INR 250.00"


def test_budget_upsert(db):
    db.set_budget("2026-12", "INR", None, "1000")
    db.set_budget("2026-12", "INR", None, "1200")
    db.set_budget("2026-12", "INR", "Food", "500")
    budgets = db.list_budgets("2026-12", "INR")
    assert [b["amount_minor"] for b in budgets] == [120000, 50000]
    db.delete_budget("2026-12", "INR", None)
    assert len(db.list_budgets("2026-12", "INR")) == 1


def test_preview_does_not_write_until_committed(db):
    data = vars(expense())
    action = prepare_action(db, "add_expense", data)
    assert db.list_expenses() == []
    item_id = commit_action(db, action)
    update = prepare_action(db, "update_expense", {"expense_id": item_id, "amount": "300"})
    assert db.get_expense(item_id)["amount_minor"] == 25000
    commit_action(db, update)
    assert db.get_expense(item_id)["amount_minor"] == 30000


def test_invalid_proposal_never_written(db):
    data = vars(expense(amount=""))
    with pytest.raises(ValueError):
        prepare_action(db, "add_expense", data)
    assert db.list_expenses() == []
    with pytest.raises(ValueError):
        prepare_action(db, "update_expense", {"expense_id": 999, "amount": "10"})


def test_description_is_stored_literally(db):
    item_id = db.add_expense(expense("Coffee ' and tea"))
    assert db.get_expense(item_id)["description"] == "Coffee ' and tea"


def test_category_and_date_reports(db):
    db.add_expense(expense("Lunch", "250", "INR", "Food", "2026-12-30"))
    db.add_expense(expense("Dinner", "100", "INR", "Food", "2026-12-29"))
    db.add_expense(expense("Bus", "20", "INR", "Transport", "2026-12-30"))
    db.add_expense(expense("Lunch", "12", "USD", "Food", "2026-12-30"))
    answer = get_summary(db, currency="INR", category="Food",
                         start_date="2026-12-30", end_date="2026-12-30")
    assert answer["total"] == "INR 250.00"
    assert answer["count"] == 1
    assert get_summary(db, currency="INR", category="Food", all_time=True)["total"] == "INR 350.00"
    with pytest.raises(ValueError):
        get_summary(db, currency="INR", month="2026-12", all_time=True)


def test_list_and_budget_answers(db):
    db.add_expense(expense())
    db.set_budget("2026-12", "INR", None, "1000")
    listing = prepare_action(db, "list_expenses", {"currency": "INR", "all_time": True})
    assert listing["data"]["expenses"][0]["description"] == "Lunch"
    budget = prepare_action(db, "get_budget_status", {"month": "2026-12", "currency": "INR"})
    assert budget["data"]["budgets"][0]["remaining"] == "INR 750.00"


def test_specific_item_does_not_include_entire_category(db):
    db.add_expense(expense("Coffee", "100", "INR", "Food"))
    db.add_expense(expense("Lunch", "250", "INR", "Food"))
    db.add_expense(expense("Coffee beans", "12", "USD", "Food"))
    report = get_summary(db, currency="ALL", search="coffee", all_time=True)
    totals = {r["currency"]: r["total"] for r in report["reports"]}
    assert totals == {"INR": "INR 100.00", "USD": "USD 12.00"}
    listing = prepare_action(db, "list_expenses",
                             {"currency": "ALL", "search": "coffee", "all_time": True})
    assert listing["data"]["count"] == 2


def test_delete_requires_preview_and_confirmation(db):
    item_id = db.add_expense(expense("Coffee", "25"))
    action = prepare_action(db, "delete_expense", {"search": "coffee"})
    assert action["expense_id"] == item_id
    assert db.get_expense(item_id) is not None
    commit_action(db, action)
    assert db.get_expense(item_id) is None


def test_ambiguous_or_changed_deletion_is_rejected(db):
    item_id = db.add_expense(expense("Coffee", "25"))
    db.add_expense(expense("Coffee beans", "50"))
    with pytest.raises(ValueError, match="Several expenses"):
        prepare_action(db, "delete_expense", {"search": "coffee"})
    action = prepare_action(db, "delete_expense", {"expense_id": item_id})
    db.update_expense(item_id, expense("Coffee", "30"))
    with pytest.raises(ValueError, match="changed"):
        commit_action(db, action)
    assert db.get_expense(item_id) is not None


def test_bulk_delete_by_ids_and_descriptions(db):
    first = db.add_expense(expense("Coffee", "25"))
    second = db.add_expense(expense("Lunch", "100"))
    third = db.add_expense(expense("Taxi", "50"))
    action = prepare_action(db, "delete_expense", {"expense_ids": [first], "searches": ["lunch"]})
    assert action["kind"] == "delete_expenses"
    assert len(db.list_expenses()) == 3
    commit_action(db, action)
    assert [r["id"] for r in db.list_expenses()] == [third]


def test_bulk_delete_all_matches_and_atomic_change_check(db):
    first = db.add_expense(expense("Coffee", "25"))
    second = db.add_expense(expense("Coffee beans", "50"))
    action = prepare_action(db, "delete_expense", {"search": "coffee", "all_matches": True})
    db.update_expense(second, expense("Coffee beans", "60"))
    with pytest.raises(ValueError, match="changed"):
        commit_action(db, action)
    assert db.get_expense(first) and db.get_expense(second)

