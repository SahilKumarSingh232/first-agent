"""Deterministic operations. Every mutation produces a new validated snapshot."""
from copy import deepcopy
from datetime import date
from decimal import Decimal, InvalidOperation

from .models import (State, Expense, Category, Column, Budget, Rule, View, CORE,
                     default_columns, money, now, uid)


def find(items, key):
    for item in items:
        if item["id"] == key:
            return item
    raise ValueError("The selected item no longer exists.")


def needs_confirmation(before, after):
    """Confirm changes that remove expense records."""
    return bool({r["id"] for r in before["expenses"]} - {r["id"] for r in after["expenses"]})


def sequence_ids(state):
    """Display numbers are contiguous; internal IDs remain stable across edits."""
    ordered = sorted(state["expenses"], key=lambda r: (r["created_at"], r["id"]))
    return {row["id"]: index for index, row in enumerate(ordered, start=1)}


def roll_day(state, local_day):
    date.fromisoformat(local_day)
    if state["conversation_day"] != local_day:
        state["messages"] = []
        state["conversation_day"] = local_day


def validate_field(column, value):
    if value is None or value == "":
        return
    kind = column["type"]
    if kind in ("number", "money"):
        try:
            if not Decimal(str(value)).is_finite():
                raise ValueError("Enter a finite number.")
        except InvalidOperation as exc:
            raise ValueError("Enter a number.") from exc
    elif kind == "date":
        date.fromisoformat(str(value))
    elif kind == "boolean" and not isinstance(value, bool):
        raise ValueError("Enter a checkbox value.")
    elif kind == "dropdown" and value not in column["options"]:
        raise ValueError("Choose a listed option.")
    elif kind == "text" and not isinstance(value, str):
        raise ValueError("Enter text.")


def validate_expense_fields(state, expense):
    columns = {c["id"]: c for c in state["columns"] if c["id"] not in CORE}
    for key, value in expense["custom_fields"].items():
        if key not in columns:
            raise ValueError("Unknown custom field.")
        validate_field(columns[key], value)
    payment = next(c for c in state["columns"] if c["id"] == "payment_method")
    if payment["type"] == "dropdown":
        validate_field(payment, expense["payment_method"])


def calculate(column, expense):
    spec = column["calculation"]
    if not spec:
        return None
    def operand(value):
        if isinstance(value, dict) and set(value) == {"field"}:
            key = value["field"]
            raw = expense.get(key, expense.get("custom_fields", {}).get(key))
            return Decimal(str(raw)) / 100 if key == "amount_minor" else Decimal(str(raw))
        return Decimal(str(value))
    try:
        left, right = operand(spec["left"]), operand(spec["right"])
        op = spec["op"]
        if op == "add": return left + right
        if op == "subtract": return left - right
        if op == "multiply": return left * right
        if op == "divide": return left / right
    except (KeyError, TypeError, ArithmeticError, ValueError):
        return None
    return None


def mutate(state, kind, data):
    """Apply an explicitly selected operation to a private working copy."""
    s = deepcopy(state)
    if kind == "undo":
        if not s["history"]:
            raise ValueError("There is no change to undo.")
        previous = s["history"].pop()["snapshot"]
        s.update(previous)
        return State.model_validate(s).model_dump(mode="json")
    snapshot = {k: deepcopy(s[k]) for k in
                ("expenses", "categories", "columns", "budgets", "rules", "views", "preferences")}
    if kind == "edit_expense_rows":
        for edit in data["rows"]:
            s = mutate(s, "update_expense", {"ids":[edit["id"]], "changes":edit["changes"]})
        s["history"] = deepcopy(state["history"])
    elif kind == "add_expense":
        rows = data if isinstance(data, list) else [data]
        for row in rows:
            row = dict(row)
            if "amount" in row:
                row["amount_minor"] = money(row.pop("amount"))
            if not row.get("category_id"):
                desc = row.get("description", "").casefold()
                row["category_id"] = next((r["category_id"] for r in s["rules"]
                    if r["phrase"].casefold() in desc), s["preferences"]["category_id"])
            for col in s["columns"]:
                if col["id"] == "payment_method" and not row.get("payment_method") and col["default"]:
                    row["payment_method"] = str(col["default"])
                if col["id"] not in CORE and col["default"] is not None:
                    row.setdefault("custom_fields", {}).setdefault(col["id"], col["default"])
            item = Expense.model_validate(row).model_dump(mode="json")
            validate_expense_fields(s, item)
            s["expenses"].append(item)
    elif kind == "update_expense":
        ids, changes = data["ids"], dict(data["changes"])
        allowed = {"description", "amount", "currency", "category_id", "date", "payment_method", "notes", "custom_fields"}
        if not set(changes) <= allowed or not ids:
            raise ValueError("Invalid expense changes.")
        if "amount" in changes:
            changes["amount_minor"] = money(changes.pop("amount"))
        for key in set(ids):
            row = find(s["expenses"], key)
            row_changes = dict(changes)
            if "custom_fields" in row_changes:
                row_changes["custom_fields"] = {**row["custom_fields"], **row_changes["custom_fields"]}
            if "amount_minor" in row_changes:
                row_changes.update(original_amount_minor=None, split_parts=None)
            row.update(row_changes, updated_at=now().isoformat())
            Expense.model_validate(row)
            validate_expense_fields(s, row)
    elif kind == "delete_expense":
        ids = set(data["ids"])
        for key in ids: find(s["expenses"], key)
        s["expenses"] = [r for r in s["expenses"] if r["id"] not in ids]
    elif kind == "duplicate_expense":
        row = deepcopy(find(s["expenses"], data["id"]))
        row.update(id=uid(), created_at=now().isoformat(), updated_at=now().isoformat())
        s["expenses"].append(row)
    elif kind == "split_expense":
        row = find(s["expenses"], data["id"])
        parts = data["parts"]
        if type(parts) is not int or not 2 <= parts <= 1000:
            raise ValueError("Choose between 2 and 1000 people.")
        original = row.get("original_amount_minor") or row["amount_minor"]
        share, remainder = divmod(original, parts)
        if not share:
            raise ValueError("The share is too small.")
        row["amount_minor"] = share + (1 if remainder else 0)
        row["original_amount_minor"] = original
        row["split_parts"] = parts
        row["notes"] += f" [Share of {Decimal(original)/100} {row['currency']} / {parts}]"
        row["updated_at"] = now().isoformat()
    elif kind == "merge_expenses":
        ids = list(dict.fromkeys(data["ids"]))
        if len(ids) < 2: raise ValueError("Select at least two expenses.")
        rows = [find(s["expenses"], key) for key in ids]
        if len({r["currency"] for r in rows}) != 1:
            raise ValueError("Merge only expenses in the same currency.")
        rows[0]["amount_minor"] = sum(r["amount_minor"] for r in rows)
        rows[0].update(original_amount_minor=None, split_parts=None)
        rows[0]["updated_at"] = now().isoformat()
        s["expenses"] = [r for r in s["expenses"] if r["id"] not in ids[1:]]
    elif kind == "set_budget":
        row = dict(data)
        row["amount_minor"] = money(row.pop("amount"))
        match = next((b for b in s["budgets"] if b["category_id"] == row.get("category_id")
                      and b["currency"] == row["currency"]), None)
        if match:
            row["id"] = match["id"]
            s["budgets"].remove(match)
        s["budgets"].append(Budget.model_validate(row).model_dump(mode="json"))
    elif kind == "delete_budget":
        find(s["budgets"], data["id"])
        s["budgets"] = [b for b in s["budgets"] if b["id"] != data["id"]]
    elif kind == "create_category":
        name = data["name"].strip()
        if any(c["name"].casefold() == name.casefold() for c in s["categories"]):
            raise ValueError("Category already exists.")
        s["categories"].append(Category(name=name).model_dump())
    elif kind in ("rename_category", "merge_categories"):
        row = find(s["categories"], data["id"])
        if kind == "rename_category":
            name = data["name"].strip()
            if not name or any(c["id"] != row["id"] and c["name"].casefold() == name.casefold() for c in s["categories"]):
                raise ValueError("Choose a unique category name.")
            row["name"] = name
        else:
            target = find(s["categories"], data["target"])
            if target == row: raise ValueError("Choose a different category.")
            for collection in ("expenses", "budgets", "rules"):
                for item in s[collection]:
                    if item["category_id"] == row["id"]: item["category_id"] = target["id"]
            if s["preferences"]["category_id"] == row["id"]:
                s["preferences"]["category_id"] = target["id"]
            s["categories"].remove(row)
    elif kind == "delete_category":
        row = find(s["categories"], data["id"])
        if any(r["category_id"] == row["id"] for group in ("expenses", "budgets", "rules") for r in s[group]) or s["preferences"]["category_id"] == row["id"]:
            raise ValueError("Reassign this category before removing it.")
        s["categories"].remove(row)
    elif kind == "set_rule":
        rule = Rule.model_validate(data).model_dump()
        s["rules"] = [r for r in s["rules"] if r["phrase"].casefold() != rule["phrase"].casefold()] + [rule]
    elif kind == "delete_rule":
        s["rules"] = [r for r in s["rules"] if r["phrase"] != data["phrase"]]
    elif kind == "add_column":
        col = Column(id=uid(), **data).model_dump()
        if any(c["label"].casefold() == col["label"].casefold() for c in s["columns"]):
            raise ValueError("A column with that label already exists.")
        spec = col["calculation"]
        if spec:
            if set(spec) != {"left", "right", "op"} or spec["op"] not in ("add", "subtract", "multiply", "divide"):
                raise ValueError("Invalid calculation.")
            numeric = {"amount_minor"} | {c["id"] for c in s["columns"] if c["type"] in ("number", "money")}
            for operand in (spec["left"], spec["right"]):
                if isinstance(operand, dict):
                    if set(operand) != {"field"} or operand["field"] not in numeric:
                        raise ValueError("Choose a numeric field.")
                elif not Decimal(str(operand)).is_finite():
                    raise ValueError("Choose a finite constant.")
            if spec["op"] == "divide" and spec["right"] == "0":
                raise ValueError("Cannot divide by zero.")
        validate_field(col, col["default"])
        s["columns"].append(col)
    elif kind == "column_settings":
        col = find(s["columns"], data["id"])
        if col["id"] in ("id", "payment_method"):
            raise ValueError("The ID column is fixed and Payment Method is removed.")
        changes = data["changes"]
        allowed = ({"label", "visible", "type", "default", "options"} if col["id"] == "payment_method"
                   else {"label", "visible"} if col["id"] in CORE
                   else {"label", "visible", "type", "default", "options", "calculation"})
        if not set(changes) <= allowed: raise ValueError("Invalid column settings.")
        col.update(changes)
        Column.model_validate(col)
        if not col["label"] or any(c["id"] != col["id"] and c["label"].casefold() == col["label"].casefold() for c in s["columns"]):
            raise ValueError("Choose a unique column label.")
        validate_field(col, col["default"])
        for row in s["expenses"]: validate_expense_fields(s, row)
    elif kind == "remove_column":
        key = data["id"]
        if key in CORE: raise ValueError("Core columns cannot be removed.")
        find(s["columns"], key)
        if any(c["calculation"] and key in str(c["calculation"]) for c in s["columns"] if c["id"] != key):
            raise ValueError("Remove dependent calculations first.")
        s["columns"] = [c for c in s["columns"] if c["id"] != key]
        for row in s["expenses"]: row["custom_fields"].pop(key, None)
    elif kind == "reorder_columns":
        ids = data["ids"]
        if len(ids) != len(set(ids)) or set(ids) != {c["id"] for c in s["columns"]}:
            raise ValueError("Include each column once.")
        s["columns"] = [find(s["columns"], key) for key in ids]
    elif kind == "reset_layout":
        s["columns"] = default_columns() + [c for c in s["columns"] if c["id"] not in CORE]
        s["preferences"]["default_view"] = None
    elif kind == "save_view":
        view = View.model_validate(data).model_dump()
        s["views"] = [v for v in s["views"] if v["id"] != view["id"]] + [view]
    elif kind == "delete_view":
        find(s["views"], data["id"])
        s["views"] = [v for v in s["views"] if v["id"] != data["id"]]
        if s["preferences"]["default_view"] == data["id"]: s["preferences"]["default_view"] = None
    elif kind == "preferences":
        if not set(data) <= set(s["preferences"]): raise ValueError("Unknown preference.")
        s["preferences"].update(data)
    elif kind == "import":
        incoming = State.model_validate(data["state"]).model_dump(mode="json")
        if data["mode"] == "replace":
            for key in snapshot: s[key] = incoming[key]
        elif data["mode"] == "merge":
            # Existing IDs win. Import categories and columns before records.
            for key in ("categories", "columns", "expenses", "budgets", "views"):
                existing = {r["id"] for r in s[key]}
                s[key].extend(r for r in incoming[key] if r["id"] not in existing)
            for rule in incoming["rules"]:
                if rule not in s["rules"]: s["rules"].append(rule)
        else: raise ValueError("Choose merge or replace.")
    elif kind == "clear_data":
        from .models import fresh_state
        s.update({k: fresh_state()[k] for k in snapshot})
    else:
        raise ValueError("Unsupported operation.")
    s["history"] = (s["history"] + [{"kind": kind, "snapshot": snapshot}])[-10:]
    return State.model_validate(s).model_dump(mode="json")


def filtered_rows(state, filters=None, sort="date", descending=True):
    f = filters or {}
    rows = state["expenses"]
    for key in ("category_id", "currency", "payment_method"):
        if f.get(key): rows = [r for r in rows if r[key] == f[key]]
    if f.get("start"): rows = [r for r in rows if r["date"] >= f["start"]]
    if f.get("end"): rows = [r for r in rows if r["date"] <= f["end"]]
    if f.get("min_minor"): rows = [r for r in rows if r["amount_minor"] >= f["min_minor"]]
    if f.get("max_minor"): rows = [r for r in rows if r["amount_minor"] <= f["max_minor"]]
    if f.get("search"): rows = [r for r in rows if f["search"].casefold() in (r["description"]+" "+r["notes"]).casefold()]
    if f.get("custom"):
        key, value = f["custom"]
        rows = [r for r in rows if str(r["custom_fields"].get(key, "")) == value]
    if sort in CORE:
        if sort == "id":
            numbers = sequence_ids(state)
            rows = sorted(rows, key=lambda r: numbers[r["id"]], reverse=descending)
        else:
            rows = sorted(rows, key=lambda r: (r.get(sort) or "", r["id"]), reverse=descending)
    return rows


def budget_status(state, budget, month):
    spent = sum(r["amount_minor"] for r in state["expenses"]
                if r["date"].startswith(month) and r["currency"] == budget["currency"]
                and (not budget["category_id"] or r["category_id"] == budget["category_id"]))
    limit = budget["amount_minor"]
    return {"spent": spent, "remaining": limit-spent, "percent": Decimal(spent)*100/limit,
            "warning": spent*100 >= limit*budget["threshold"]}
