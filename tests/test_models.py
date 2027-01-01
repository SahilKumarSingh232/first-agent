import pytest

from models import ExpenseInput, minor_units, check_date, check_month, format_money


@pytest.mark.parametrize("value, expected", [("250", 25000), ("0.01", 1), ("12.30", 1230)])
def test_minor_units(value, expected):
    assert minor_units(value) == expected


@pytest.mark.parametrize("value", ["", None, "NaN", "Infinity", "-1", "0", "1.001", True, "abc"])
def test_invalid_money(value):
    with pytest.raises(ValueError):
        minor_units(value)


def test_expense_validation():
    expense = ExpenseInput(" Lunch ", "250.50", "inr", "Food", "2026-12-30")
    assert expense.validated() == ("Lunch", 25050, "INR", "Food", "2026-12-30")
    with pytest.raises(ValueError):
        ExpenseInput("", "10", "INR", "Food", "2026-12-30").validated()
    with pytest.raises(ValueError):
        ExpenseInput("Lunch", "10", "INR", "Unknown", "2026-12-30").validated()


@pytest.mark.parametrize("value", ["2026-02-30", "12/30/2026", "2026-2-01"])
def test_invalid_dates(value):
    with pytest.raises(ValueError):
        check_date(value)


def test_month_and_format():
    assert check_month("2026-12") == "2026-12"
    with pytest.raises(ValueError):
        check_month("2026-13")
    assert format_money(123456, "INR") == "INR 1,234.56"

