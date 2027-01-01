"""Convert an explicitly selected legacy SQLite database to a portable backup."""
import argparse
from decimal import Decimal
from pathlib import Path
import sqlite3

from tracker.backup import export_backup
from tracker.models import fresh_state
from tracker.services import mutate


def convert(path):
    state = fresh_state()
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM expenses ORDER BY id"):
            category = "rent" if row["category"] == "Housing" else row["category"].lower()
            if category not in {c["id"] for c in state["categories"]}: category = "other"
            state = mutate(state, "add_expense", {
                "description":row["description"], "amount":str(Decimal(row["amount_minor"])/100),
                "currency":row["currency"], "category_id":category, "date":row["date"]})
        for row in db.execute("SELECT * FROM budgets ORDER BY month"):
            category = row["category"].lower() if row["category"] else None
            if category == "housing": category = "rent"
            if category and category not in {c["id"] for c in state["categories"]}: category = "other"
            # Legacy budgets were month-specific. Only the latest per scope is retained.
            state = mutate(state,"set_budget",{"amount":str(row["amount_minor"]//100)+"."+str(row["amount_minor"]%100).zfill(2),
                "currency":row["currency"],"category_id":category})
    state["history"] = []
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("output")
    args = parser.parse_args()
    with open(args.output, "x", encoding="utf-8") as out:
        out.write(export_backup(convert(args.database)))
