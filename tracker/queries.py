"""Read-only expense questions, evaluated against the complete local table."""
from datetime import date, timedelta
from decimal import Decimal
import re

from .models import display_money
from .services import filtered_rows, sequence_ids


# Common category expressions used in everyday spending questions.
CATEGORY_EXPRESSIONS = (
    ({"travel", "traveling", "travelling", "transportation", "transport", "commuting",
      "commute", "getting around", "transit"},
     {"transport", "transportation", "travel", "transit", "commuting"}),
    ({"dining", "eating out", "meals", "food and drinks"},
     {"food", "dining", "restaurants"}),
    ({"medical", "healthcare", "health care", "medical care"},
     {"health", "healthcare", "medical"}),
    ({"bills", "household bills", "utility bills"},
     {"utilities", "utility", "bills"}),
    ({"entertainment", "fun activities", "recreation"},
     {"entertainment", "recreation"}),
)


def category_question(text, state, today):
    """Resolve clear category questions after intent interpretation."""
    if isinstance(text, str):
        text = re.sub(r"\b(spend|spent|spending)\s+(traveling|travelling|commuting)\b",
                      r"\1 on \2", text, flags=re.I)
    query = local_query(text, state, today)
    if not query or query.get("search_terms"):
        return None
    subject = query.get("search") or next((c["name"].casefold() for c in state["categories"]
                                            if c["id"] == query.get("category_id")), "")
    subject = re.sub(r"\s+category$", "", subject).strip()
    for expressions, names in CATEGORY_EXPRESSIONS:
        if subject not in expressions:
            continue
        ids = [c["id"] for c in state["categories"] if c["name"].casefold().strip() in names]
        if ids:
            query.pop("search", None)
            query.pop("category_id", None)
            return {**query, "scope": "categories", "category_ids": ids, "label": subject}
    return None


def _period(text, today):
    """Remove supported date phrases and return inclusive bounds."""
    day = date.fromisoformat(today)
    start = end = None
    match = re.search(r"\b(?:from|between) (\d{4}-\d{2}-\d{2}) (?:to|and|through) (\d{4}-\d{2}-\d{2})\b", text)
    if match:
        first, last = (date.fromisoformat(value) for value in match.groups())
        if first > last: raise ValueError("The start date must precede the end date.")
        return text[:match.start()] + " " + text[match.end():], {"start": first.isoformat(), "end": last.isoformat()}
    match = re.search(r"\b(?:on|dated) (\d{4}-\d{2}-\d{2})\b", text)
    if match:
        value = date.fromisoformat(match.group(1)).isoformat()
        return text[:match.start()] + " " + text[match.end():], {"start": value, "end": value}
    patterns = (
        (r"\b(?:today|this day)\b", day, day),
        (r"\byesterday\b", day - timedelta(days=1), day - timedelta(days=1)),
        (r"\bthis week\b", day - timedelta(days=day.weekday()), day),
        (r"\blast week\b", day - timedelta(days=day.weekday()+7),
         day - timedelta(days=day.weekday()+1)),
        (r"\bthis month\b", day.replace(day=1), day),
        (r"\blast month\b", (day.replace(day=1)-timedelta(days=1)).replace(day=1),
         day.replace(day=1)-timedelta(days=1)),
        (r"\bthis year\b", day.replace(month=1, day=1), day),
        (r"\blast year\b", date(day.year-1, 1, 1), date(day.year-1, 12, 31)),
        (r"\ball time\b|\bever\b|\boverall\b", None, None),
    )
    for pattern, first, last in patterns:
        if re.search(pattern, text):
            text = re.sub(pattern, " ", text)
            start, end = first, last
            break
    return text, {k: v.isoformat() for k, v in (("start", start), ("end", end)) if v}


def local_query(text, state, today):
    """Recognize straightforward questions. Leave complex language to Gemini."""
    if not text or not isinstance(text, str):
        return None
    q = " ".join(text.casefold().strip().split()).rstrip("?.! ")
    if not re.match(r"^(how (?:much|many|(?:have|did|do|i)\b)|show\b|list\b|total\b|find\b|what did i spend\b)", q):
        return None
    if re.search(r"\b(compare|versus|vs|average|median|percentage|percent|ratio|highest|lowest|largest|smallest|biggest|"
                 r"trend|before|after|more than|less than|over|under|breakdown|per)\b", q):
        return None
    q, bounds = _period(q, today)
    q = " ".join(q.split())
    if bounds:
        q = re.sub(r"\s+(?:on|for|during|in)$", "", q)
    match = re.search(r"(?:\b(?:expense\s+)?id\s*|#)(\d+)\b", q)
    if match:
        if not re.match(r"^(show|list|find|what|how much)\b", q):
            return None
        return {"display_id": int(match.group(1)), "summary": False, **bounds}
    count = bool(re.match(r"^how many\b", q))
    search = None
    # Common spoken forms include “how I spend on coffee” and “how much have I spent on coffee”.
    match = re.search(r"\b(?:on|about|for)\s+(.+)$", q)
    if match:
        search = match.group(1).strip()
    elif count:
        match = re.match(r"how many (.+?) (?:expenses?|transactions?|records?|entries)\b", q)
        if match: search = match.group(1).strip()
    elif re.match(r"^(show|list|find)\b", q):
        match = re.match(r"^(?:show|list|find)(?: me)? (.+)$", q)
        if match:
            remainder = match.group(1)
            subject = re.fullmatch(r"(.+?) (?:expenses|transactions|records)", remainder)
            if subject and subject.group(1) not in ("all", "my", "all my"):
                search = subject.group(1)
            elif remainder not in ("expenses", "all expenses", "transactions", "all records",
                                   "records", "all transactions", "my expenses"):
                return None
    elif not re.fullmatch(r"(?:how much (?:have i |did i |do i |i have |i |was )?"
                          r"(?:spent|spend|spent in total)|total(?: spent| spending| expenses)?|"
                          r"how many (?:expenses|transactions|records|entries)(?: are there| do i have)?)", q):
        return None
    result = {**bounds, "summary": not bool(re.match(r"^(show|list|find)\b", q))}
    if search:
        search = re.sub(r"\s+(?:expenses?|transactions?|records?)(?: are there)?$", "", search).strip()
        search = re.sub(r"^(?:the|my)\s+", "", search)
        if not search: return None
        cats = {c["name"].casefold(): c["id"] for c in state["categories"]}
        if search in cats:
            result["category_id"] = cats[search]
        elif search.endswith(" category") and search[:-9] in cats:
            result["category_id"] = cats[search[:-9]]
        elif re.search(r"\s+and\s+", search):
            result["search_terms"] = re.split(r"\s+and\s+", search)
        else:
            result["search"] = search
    return result


def matching_rows(state, query, sort="date"):
    rows = filtered_rows(state, query, sort)
    if query.get("scope") == "descriptions":
        names = set(query.get("description_matches", []))
        rows = [r for r in rows if r["description"].casefold().strip() in names]
    elif query.get("scope") == "categories":
        ids = set(query.get("category_ids", []))
        rows = [r for r in rows if r["category_id"] in ids]
    if query.get("search_terms"):
        terms = [term.casefold() for term in query["search_terms"]]
        rows = [r for r in rows if any(term in (r["description"]+" "+r["notes"]).casefold() for term in terms)]
    if "display_id" in query:
        numbers = sequence_ids(state)
        rows = [r for r in rows if numbers[r["id"]] == query["display_id"]]
    return rows


def answer_query(state, query, today):
    """Calculate amounts in minor units and keep currencies separate."""
    metric = query.get("metric")
    if metric == "compare":
        current = date.fromisoformat(today).replace(day=1)
        previous_end = current - timedelta(days=1)
        base = {k: v for k, v in query.items() if k not in ("start", "end", "metric")}
        periods = [(previous_end.replace(day=1), previous_end), (current, date.fromisoformat(today))]
        results = []
        for first, last in periods:
            matches = matching_rows(state, {**base, "start": first.isoformat(), "end": last.isoformat()})
            totals = {}
            for row in matches:
                totals[row["currency"]] = totals.get(row["currency"], 0) + row["amount_minor"]
            results.append(totals)
        currencies = sorted(set(results[0]) | set(results[1])) or [state["preferences"]["currency"]]
        return "\n\n".join(
            f"{currency} · {periods[0][0]:%Y-%m}: {display_money(results[0].get(currency, 0), currency)}; "
            f"{periods[1][0]:%Y-%m} to date: {display_money(results[1].get(currency, 0), currency)}"
            for currency in currencies)
    rows = matching_rows(state, query, query.get("sort", "date"))
    numbers = sequence_ids(state)
    if not rows:
        subject = query.get("label") or query.get("search") or ", ".join(query.get("search_terms", [])) or (f'ID {query["display_id"]}' if "display_id" in query else "these filters")
        currency = query.get("currency") or state["preferences"]["currency"]
        return f"No matching expenses for {subject} in the table. Total recorded · {display_money(0, currency)}."
    totals = {}
    for row in rows:
        currency = row["currency"]
        totals[currency] = totals.get(currency, 0) + row["amount_minor"]
    lines = [f"{len(rows)} matching expense{'s' if len(rows) != 1 else ''}."]
    if query.get("label"):
        period = query.get("start") or query.get("end")
        if query.get("start") == query.get("end") and period:
            lines.insert(0, f'{query["label"].title()} · {period}')
        else:
            lines.insert(0, query["label"].title())
    lines.extend(f"Total recorded · {display_money(amount, currency)}" for currency, amount in sorted(totals.items()))
    if metric in ("largest", "smallest"):
        for currency in sorted(totals):
            select = max if metric == "largest" else min
            row = select((r for r in rows if r["currency"] == currency), key=lambda r: r["amount_minor"])
            lines.append(f'{metric.title()} · {row["description"]} · {display_money(row["amount_minor"], currency)}')
    if metric == "category":
        cats = {c["id"]: c["name"] for c in state["categories"]}
        for currency in sorted(totals):
            groups = {}
            for row in rows:
                if row["currency"] == currency:
                    cat = row["category_id"]
                    groups[cat] = groups.get(cat, 0) + row["amount_minor"]
            lines.extend(f"{cats.get(cat, cat)} · {display_money(amount, currency)}"
                         for cat, amount in sorted(groups.items(), key=lambda item: -item[1]))
    if metric == "average":
        for currency, amount in sorted(totals.items()):
            count = sum(r["currency"] == currency for r in rows)
            lines.append(f"Average per expense · {currency} {Decimal(amount)/100/count:.2f}")
    if metric == "median":
        for currency in sorted(totals):
            amounts = sorted(r["amount_minor"] for r in rows if r["currency"] == currency)
            mid = len(amounts) // 2
            median = Decimal(amounts[mid]) if len(amounts) % 2 else Decimal(amounts[mid-1]+amounts[mid])/2
            lines.append(f"Median expense · {currency} {median/100:.2f}")
    if metric == "percent":
        base = {k: v for k, v in query.items() if k in ("start", "end", "currency")}
        all_rows = filtered_rows(state, base)
        for currency, amount in sorted(totals.items()):
            denominator = sum(r["amount_minor"] for r in all_rows if r["currency"] == currency)
            if denominator:
                lines.append(f"Share of {currency} spending · {Decimal(amount)*100/denominator:.1f}%")
    if metric == "breakdown":
        group = query.get("group", "category_id")
        cats = {c["id"]: c["name"] for c in state["categories"]}
        groups = {}
        for row in rows:
            if group == "month": label = row["date"][:7]
            elif group == "category_id": label = cats.get(row["category_id"], row["category_id"])
            elif group in ("date", "description", "currency"): label = row[group]
            else: continue
            key = (label, row["currency"])
            groups[key] = groups.get(key, 0) + row["amount_minor"]
        lines.extend(f"{label} · {display_money(amount, currency)}"
                     for (label, currency), amount in sorted(groups.items()))
    if not query.get("summary", True):
        lines.extend(f'#{numbers[r["id"]]} · {r["date"]} · {r["description"]} · '
                     f'{display_money(r["amount_minor"], r["currency"])}' for r in rows[:100])
        if len(rows) > 100:
            lines.append(f"Showing 100 of {len(rows)} matching expenses.")
    return "\n\n".join(lines)
