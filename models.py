"""Shared validation and money conversions."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import re

CATEGORIES = ("Food", "Groceries", "Transport", "Housing", "Utilities",
              "Shopping", "Health", "Entertainment", "Education", "Other")
# All supported currencies use two decimal places.
CURRENCIES = ("INR", "USD", "EUR", "GBP", "CAD", "AUD", "SGD", "AED")


def minor_units(value: object) -> int:
    """Convert a positive decimal amount to integer cents/paise without rounding."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Enter an amount.")
    try:
        amount = Decimal(str(value).strip())
        if not amount.is_finite() or amount <= 0 or amount > Decimal("1000000000"):
            raise ValueError("Amount must be positive and at most 1 billion.")
        scaled = amount * 100
        if scaled != scaled.to_integral_value():
            raise ValueError("Use at most two decimal places.")
        return int(scaled)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Enter a valid decimal amount.") from exc


def check_currency(value: str) -> str:
    if not isinstance(value, str) or value.upper() not in CURRENCIES:
        raise ValueError("Choose a supported currency.")
    return value.upper()


def check_category(value: str) -> str:
    if value not in CATEGORIES:
        raise ValueError("Choose a supported category.")
    return value


def check_date(value: str | date) -> str:
    if isinstance(value, date):
        return value.isoformat()
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Enter a valid date in YYYY-MM-DD format.") from exc


def check_month(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}", value):
        raise ValueError("Enter a month in YYYY-MM format.")
    check_date(value + "-01")
    return value


@dataclass(frozen=True)
class ExpenseInput:
    description: str
    amount: object
    currency: str
    category: str
    date: str

    def validated(self) -> tuple[str, int, str, str, str]:
        if not isinstance(self.description, str) or not 1 <= len(self.description.strip()) <= 200:
            raise ValueError("Description must contain 1–200 characters.")
        return (self.description.strip(), minor_units(self.amount),
                check_currency(self.currency), check_category(self.category), check_date(self.date))


def format_money(minor: int, currency: str) -> str:
    return f"{currency} {Decimal(minor) / 100:,.2f}"

