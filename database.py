"""SQLite persistence. Each operation opens and closes its own connection."""
from contextlib import contextmanager
import sqlite3
from pathlib import Path

from config import DB_PATH
from models import ExpenseInput, check_category, check_currency, check_month, minor_units


class Database:
    def __init__(self, path: str | Path = DB_PATH):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        with self.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    description TEXT NOT NULL,
                    amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
                    currency TEXT NOT NULL,
                    category TEXT NOT NULL,
                    date TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS expense_date ON expenses(date);
                CREATE TABLE IF NOT EXISTS budgets (
                    month TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    category TEXT NOT NULL,
                    amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
                    PRIMARY KEY(month, currency, category)
                );
            """)

    def add_expense(self, expense: ExpenseInput) -> int:
        values = expense.validated()
        with self.connection() as conn:
            cursor = conn.execute(
                "INSERT INTO expenses(description, amount_minor, currency, category, date) VALUES (?, ?, ?, ?, ?)",
                values)
            return cursor.lastrowid

    def get_expense(self, expense_id: int) -> dict | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
            return dict(row) if row else None

    def list_expenses(self, start: str | None = None, end: str | None = None,
                      category: str | None = None) -> list[dict]:
        conditions, args = [], []
        for column, operator, value in (("date", ">=", start), ("date", "<=", end),
                                         ("category", "=", category)):
            if value is not None:
                conditions.append(f"{column} {operator} ?")
                args.append(value)
        query = "SELECT * FROM expenses"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY date DESC, id DESC"
        with self.connection() as conn:
            return [dict(row) for row in conn.execute(query, args)]

    def update_expense(self, expense_id: int, expense: ExpenseInput):
        values = expense.validated()
        with self.connection() as conn:
            cursor = conn.execute(
                "UPDATE expenses SET description=?, amount_minor=?, currency=?, category=?, date=? WHERE id=?",
                (*values, expense_id))
            if not cursor.rowcount:
                raise ValueError("Expense not found.")

    def delete_expense(self, expense_id: int):
        with self.connection() as conn:
            if not conn.execute("DELETE FROM expenses WHERE id=?", (expense_id,)).rowcount:
                raise ValueError("Expense not found.")

    def set_budget(self, month: str, currency: str, category: str | None, amount: object):
        values = (check_month(month), check_currency(currency),
                  check_category(category) if category else "", minor_units(amount))
        with self.connection() as conn:
            conn.execute("""INSERT INTO budgets(month, currency, category, amount_minor)
                VALUES (?, ?, ?, ?) ON CONFLICT(month, currency, category)
                DO UPDATE SET amount_minor=excluded.amount_minor""", values)

    def list_budgets(self, month: str, currency: str) -> list[dict]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM budgets WHERE month=? AND currency=? ORDER BY category",
                                (check_month(month), check_currency(currency)))
            return [dict(row) for row in rows]

    def delete_budget(self, month: str, currency: str, category: str | None):
        with self.connection() as conn:
            conn.execute("DELETE FROM budgets WHERE month=? AND currency=? AND category=?",
                         (check_month(month), check_currency(currency),
                          check_category(category) if category else ""))

