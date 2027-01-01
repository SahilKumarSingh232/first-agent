"""Portable, versioned data models. Money is stored in integer minor units."""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

CURRENCIES = ("INR", "USD", "EUR", "GBP", "CAD", "AUD", "SGD", "AED")
NAMES = ("Food", "Groceries", "Transport", "Shopping", "Rent", "Utilities",
         "Entertainment", "Health", "Education", "Other")
CORE = ("id", "date", "description", "amount_minor", "currency", "category_id",
        "payment_method", "notes")
ColumnType = Literal["text", "number", "money", "date", "boolean", "dropdown"]


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc)


def money(value):
    """All supported currencies have two decimal places."""
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0 < amount <= 1_000_000_000:
            raise ValueError("Amount must be positive and at most one billion.")
        scaled = amount * 100
        if scaled != scaled.to_integral_value():
            raise ValueError("Use at most two decimal places.")
        return int(scaled)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Enter a valid amount.") from exc


def display_money(minor, currency, style="code_first"):
    amount = f"{Decimal(minor) / 100:,.2f}"
    return f"{amount} {currency}" if style == "code_last" else f"{currency} {amount}"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Category(Model):
    id: str = Field(default_factory=uid)
    name: str = Field(min_length=1, max_length=80)


class Expense(Model):
    id: str = Field(default_factory=uid)
    date: date
    description: str = Field(min_length=1, max_length=200)
    amount_minor: int = Field(gt=0, le=100_000_000_000)
    currency: str
    category_id: str
    payment_method: str = ""
    notes: str = ""
    custom_fields: dict = Field(default_factory=dict)
    original_amount_minor: int | None = Field(default=None, gt=0)
    split_parts: int | None = Field(default=None, ge=2, le=1000)
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

    @model_validator(mode="after")
    def currency_supported(self):
        if self.currency not in CURRENCIES:
            raise ValueError("Unsupported currency.")
        return self


class Column(Model):
    id: str
    label: str = Field(min_length=1, max_length=100)
    type: ColumnType = "text"
    visible: bool = True
    default: str | int | bool | None = None
    options: list[str] = Field(default_factory=list)
    calculation: dict | None = None


class Budget(Model):
    id: str = Field(default_factory=uid)
    category_id: str | None = None
    currency: str = "INR"
    amount_minor: int = Field(gt=0)
    threshold: int = Field(default=80, ge=1, le=100)


class Rule(Model):
    phrase: str = Field(min_length=1)
    category_id: str


class View(Model):
    id: str = Field(default_factory=uid)
    name: str = Field(min_length=1)
    columns: list[str] = Field(default_factory=list)
    filters: dict = Field(default_factory=dict)
    sort: str = "date"
    descending: bool = True
    group: str = ""


class Preferences(Model):
    currency: str = "INR"
    currency_format: Literal["code_first", "code_last"] = "code_first"
    date_format: str = "YYYY-MM-DD"
    category_id: str = "food"
    payment_method: str = ""
    default_view: str | None = None
    storage_mode: Literal["browser", "file"] = "browser"


class Message(Model):
    role: Literal["user", "assistant"]
    text: str


def default_columns():
    labels = ("ID", "Date", "Description", "Amount", "Currency", "Category",
              "Payment Method", "Notes")
    types = {"date": "date", "amount_minor": "money"}
    return [Column(id=k, label=v, visible=k != "payment_method", type=types.get(k, "text")) for k, v in zip(CORE, labels)]


class State(Model):
    schema_version: Literal[1] = 1
    expenses: list[Expense] = Field(default_factory=list)
    categories: list[Category] = Field(default_factory=lambda: [
        Category(id=n.lower(), name=n) for n in NAMES])
    columns: list[Column] = Field(default_factory=default_columns)
    budgets: list[Budget] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    views: list[View] = Field(default_factory=list)
    preferences: Preferences = Field(default_factory=Preferences)
    conversation_day: str = ""
    messages: list[Message] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list)

    @model_validator(mode="after")
    def references(self):
        for collection in (self.expenses, self.categories, self.columns, self.budgets, self.views):
            ids = [item.id for item in collection]
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate IDs in data.")
        categories = {c.id for c in self.categories}
        if any(e.category_id not in categories for e in self.expenses):
            raise ValueError("Expense references an unknown category.")
        if any(b.category_id and b.category_id not in categories for b in self.budgets):
            raise ValueError("Budget references an unknown category.")
        if any(r.category_id not in categories for r in self.rules):
            raise ValueError("Rule references an unknown category.")
        if not set(CORE) <= {c.id for c in self.columns}:
            raise ValueError("Core columns must be preserved.")
        # Keep legacy payment values for backups while removing the column from the UI.
        for column in self.columns:
            if column.id == "id":
                column.visible = True
                column.label = "ID"
            elif column.id == "payment_method":
                column.visible = False
        if self.preferences.currency not in CURRENCIES or any(b.currency not in CURRENCIES for b in self.budgets):
            raise ValueError("Unsupported currency.")
        if self.preferences.category_id not in categories:
            raise ValueError("Unknown default category.")
        if self.preferences.date_format not in ("YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY"):
            raise ValueError("Unsupported date format.")
        if self.preferences.default_view and self.preferences.default_view not in {v.id for v in self.views}:
            raise ValueError("Unknown default view.")
        return self


def fresh_state():
    return State().model_dump(mode="json")
