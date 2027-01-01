"""Validate agent requests and prepare changes for explicit user approval."""
from datetime import date
import calendar

from database import Database
from models import (CURRENCIES, ExpenseInput, check_currency, check_month, check_category, check_date,
                    minor_units, format_money)


def reporting_period(month=None, start_date=None, end_date=None, all_time=False):
    """Resolve a month or inclusive date range for read-only reports."""
    if sum(bool(x) for x in (month, start_date or end_date, all_time)) > 1:
        raise ValueError("Choose one reporting period.")
    if all_time:
        return None, None, "All time"
    if start_date or end_date:
        if not start_date or not end_date:
            raise ValueError("Provide both start and end dates.")
        start, end = check_date(start_date), check_date(end_date)
        if start > end:
            raise ValueError("Start date must be before the end date.")
        return start, end, start if start == end else f"{start} to {end}"
    month = check_month(month or date.today().strftime("%Y-%m"))
    year, number = map(int, month.split("-"))
    end = calendar.monthrange(year, number)[1]
    return month + "-01", f"{month}-{end:02d}", month


def report_rows(db, currency, category=None, search=None, **period):
    currency = "ALL" if currency == "ALL" else check_currency(currency)
    if category:
        category = check_category(category)
    if search is not None:
        if not isinstance(search, str) or not 1 <= len(search.strip()) <= 100:
            raise ValueError("Enter a valid description search.")
        search = search.strip().casefold()
    start, end, label = reporting_period(**period)
    rows = [r for r in db.list_expenses(start, end, category)
            if (currency == "ALL" or r["currency"] == currency)
            and (not search or search in r["description"].casefold())]
    return rows, currency, label


def get_summary(db: Database, month=None, currency=None, category=None, search=None, **period) -> dict:
    rows, currency, label = report_rows(db, currency, category, search, month=month, **period)
    if currency == "ALL":
        reports = [get_summary(db, month=month, currency=cur, category=category,
                               search=search, **period)
                   for cur in CURRENCIES if any(r["currency"] == cur for r in rows)]
        return {"type": "multi", "period": label, "search": search, "reports": reports}
    totals = {}
    for row in rows:
        totals[row["category"]] = totals.get(row["category"], 0) + row["amount_minor"]
    largest = max(rows, key=lambda r: r["amount_minor"], default=None)
    return {"type": "summary", "month": month, "period": label, "currency": currency,
            "category": category, "search": search, "count": len(rows),
            "total": format_money(sum(totals.values()), currency),
            "categories": {k: format_money(v, currency) for k, v in totals.items()},
            "largest": report_expense(largest) if largest else None}


def report_expense(row):
    return {"id": row["id"], "description": row["description"], "category": row["category"],
            "date": row["date"], "amount": format_money(row["amount_minor"], row["currency"])}


def list_report(db, currency, category=None, search=None, limit=10, **period):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Choose between 1 and 50 expenses.")
    rows, currency, label = report_rows(db, currency, category, search, **period)
    return {"type": "list", "period": label, "currency": currency, "search": search,
            "count": len(rows), "expenses": [report_expense(r) for r in rows[:limit]]}


def budget_report(db, month, currency):
    month, currency = check_month(month), check_currency(currency)
    rows, _, _ = report_rows(db, currency, month=month)
    items = []
    for budget in db.list_budgets(month, currency):
        category = budget["category"]
        spent = sum(r["amount_minor"] for r in rows if not category or r["category"] == category)
        items.append({"category": category or "Overall monthly",
                      "limit": format_money(budget["amount_minor"], currency),
                      "spent": format_money(spent, currency),
                      "remaining": format_money(budget["amount_minor"] - spent, currency)})
    return {"type": "budget", "period": month, "currency": currency, "budgets": items}


def prepare_deletions(db, args):
    """Resolve requested IDs and descriptions into a confirmation preview."""
    single_id, search = args.get("expense_id"), args.get("search")
    ids, searches = args.get("expense_ids") or [], args.get("searches") or []
    all_matches = args.get("all_matches", False)
    if not isinstance(ids, list) or not isinstance(searches, list) or not isinstance(all_matches, bool):
        raise ValueError("Provide a list of IDs or descriptions.")
    plural = bool(ids or searches)
    if single_id is not None:
        ids = [*ids, single_id]
    if search is not None:
        searches = [*searches, search]
    if not ids and not searches:
        raise ValueError("Give the IDs or descriptions of the expenses to delete.")
    if len(ids) + len(searches) > 50:
        raise ValueError("Request at most 50 IDs or descriptions at a time.")
    if any(isinstance(i, bool) or not isinstance(i, int) or i < 1 for i in ids):
        raise ValueError("Provide valid expense IDs.")
    if any(not isinstance(s, str) or not 1 <= len(s.strip()) <= 200 for s in searches):
        raise ValueError("Provide valid description keywords.")
    day = check_date(args["date"]) if args.get("date") else None
    currency = check_currency(args["currency"]) if args.get("currency") else None
    rows = [r for r in db.list_expenses() if (not day or r["date"] == day)
            and (not currency or r["currency"] == currency)]
    selected = {}
    if not plural and single_id is not None and search is not None:
        rows = [r for r in rows if r["id"] == single_id
                and search.strip().casefold() in r["description"].casefold()]
        if not rows:
            raise ValueError("No expense matches that ID and description.")
        selected[rows[0]["id"]] = rows[0]
    else:
        for target_id in ids:
            row = next((r for r in rows if r["id"] == target_id), None)
            if not row:
                raise ValueError(f"Expense ID {target_id} was not found.")
            selected[row["id"]] = row
        for term in searches:
            found = [r for r in rows if term.strip().casefold() in r["description"].casefold()]
            if not found:
                raise ValueError(f"No expenses match '{term}'. Nothing was deleted.")
            if len(found) > 1 and not all_matches:
                found_ids = ", ".join(str(r["id"]) for r in found[:10])
                raise ValueError(f"Several expenses match '{term}' (IDs {found_ids}). Give specific IDs or request all matches.")
            selected.update({r["id"]: r for r in found})
    if len(selected) > 50:
        raise ValueError("More than 50 expenses match. Narrow your request.")
    records = [report_expense(r) for r in selected.values()]
    if len(records) == 1:
        return {"kind": "delete_expense", "expense_id": records[0]["id"], "data": records[0]}
    return {"kind": "delete_expenses", "data": records}


def prepare_action(db: Database, name: str, args: dict) -> dict:
    """Return a validated preview. This function never writes to the database."""
    if name == "get_summary":
        return {"kind": "result", "data": get_summary(db, **args)}
    if name == "list_expenses":
        return {"kind": "result", "data": list_report(db, **args)}
    if name == "get_budget_status":
        return {"kind": "result", "data": budget_report(db, **args)}
    if name == "add_expense":
        expense = ExpenseInput(**args)
        expense.validated()
        return {"kind": name, "data": vars(expense)}
    if name == "delete_expense":
        return prepare_deletions(db, args)
    if name == "update_expense":
        if "expense_ids" in args:
            return prepare_bulk_update(db, args["expense_ids"],
                                       {k: v for k, v in args.items() if k != "expense_ids"})
        expense_id = int(args["expense_id"])
        old = db.get_expense(expense_id)
        if not old:
            raise ValueError("Expense not found.")
        values = {"description": old["description"], "amount": f'{old["amount_minor"] / 100:.2f}',
                  "currency": old["currency"], "category": old["category"], "date": old["date"]}
        changes = {k: v for k, v in args.items() if k != "expense_id" and v is not None}
        if not changes:
            raise ValueError("Specify at least one change.")
        values.update(changes)
        ExpenseInput(**values).validated()
        return {"kind": name, "data": values, "expense_id": expense_id}
    if name == "set_budget":
        month = check_month(args["month"])
        currency = check_currency(args["currency"])
        category = args.get("category") or None
        if category:
            check_category(category)
        minor_units(args["amount"])
        return {"kind": name, "data": {"month": month, "currency": currency,
                "category": category, "amount": args["amount"]}}
    raise ValueError("Unknown tool request.")


def prepare_bulk_update(db, ids, changes):
    """Build a snapshot of each proposed change without writing any rows."""
    fields = {"description", "amount", "currency", "category", "date"}
    if (not isinstance(ids, list) or not ids or
            any(type(i) is not int or i < 1 for i in ids)):
        raise ValueError("Choose valid expense IDs.")
    if not changes or set(changes) - fields or any(v is None for v in changes.values()):
        raise ValueError("Specify valid fields to change.")
    records = []
    for expense_id in dict.fromkeys(ids):
        old = db.get_expense(expense_id)
        if not old:
            raise ValueError(f"Expense ID {expense_id} was not found.")
        values = {"description": old["description"],
                  "amount": f'{old["amount_minor"] // 100}.{old["amount_minor"] % 100:02d}',
                  "currency": old["currency"], "category": old["category"], "date": old["date"]}
        values.update(changes)
        validated = ExpenseInput(**values).validated()
        records.append({"before": old, "after": validated})
    return {"kind": "update_expenses", "data": records}


def update_checked(db, records):
    """Apply the entire confirmed preview only if none of its rows changed."""
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for record in records:
            old = record["before"]
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (old["id"],)).fetchone()
            if not row or dict(row) != old:
                raise ValueError("An expense changed or was removed. Request the update again.")
        for record in records:
            conn.execute("""UPDATE expenses SET description=?, amount_minor=?, currency=?,
                category=?, date=? WHERE id=?""", (*record["after"], record["before"]["id"]))


def commit_action(db: Database, action: dict):
    """Call only after the user confirms the displayed preview."""
    kind, data = action["kind"], action["data"]
    if kind == "add_expense":
        return db.add_expense(ExpenseInput(**data))
    if kind == "update_expense":
        return db.update_expense(action["expense_id"], ExpenseInput(**data))
    if kind == "update_expenses":
        return update_checked(db, data)
    if kind == "delete_expense":
        return delete_checked(db, [data])
    if kind == "delete_expenses":
        return delete_checked(db, data)
    if kind == "set_budget":
        return db.set_budget(**data)
    raise ValueError("This action cannot be saved.")


def delete_checked(db, records):
    """Delete the confirmed snapshot atomically, rejecting changed records."""
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for record in records:
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (record["id"],)).fetchone()
            if not row or report_expense(dict(row)) != record:
                raise ValueError("An expense changed or was removed. Please request deletion again.")
        conn.executemany("DELETE FROM expenses WHERE id = ?", [(r["id"],) for r in records])

