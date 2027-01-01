"""Streamlit views. Changes are submitted through the shared preview workflow."""
from datetime import date, timedelta
from decimal import Decimal
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from .models import CORE, CURRENCIES, display_money, money
from .services import filtered_rows, budget_status, calculate, find

PAGES = ("Dashboard", "AI Assistant", "Expense Table", "Budgets", "Reports", "Settings")


def categories(s):
    return {c["id"]: c["name"] for c in s["categories"]}


def formatted(s, amount, currency):
    return display_money(amount, currency, s["preferences"]["currency_format"])


def category_select(s, label="Category", optional=False, key=None):
    cats = categories(s)
    choices = ([None] if optional else []) + list(cats)
    return st.selectbox(label, choices, format_func=lambda k: cats.get(k, "Overall") if k else "Overall", key=key)


def rows_frame(s, rows, columns=None):
    cats = categories(s)
    cols = columns or [c for c in s["columns"] if c["visible"]]
    result = []
    for row in rows:
        entry = {}
        for col in cols:
            key = col["id"]
            if key == "amount_minor": value = str(Decimal(row[key])/100)
            elif key == "category_id": value = cats.get(row[key], row[key])
            elif key == "date":
                fmt = s["preferences"]["date_format"]
                value = date.fromisoformat(row[key]).strftime({"YYYY-MM-DD":"%Y-%m-%d","DD/MM/YYYY":"%d/%m/%Y","MM/DD/YYYY":"%m/%d/%Y"}[fmt])
            elif key in CORE: value = row.get(key)
            elif col.get("calculation"):
                result = calculate(col, row)
                value = "" if result is None else str(result)
            else: value = row["custom_fields"].get(key, col["default"])
            entry[col["label"]] = value
        result.append(entry)
    return pd.DataFrame(result)


def dashboard(s, day, propose):
    st.title("Spending overview")
    st.caption("Your personal finance workspace · Device-local records")
    currency = st.selectbox("Reporting currency", CURRENCIES, index=CURRENCIES.index(s["preferences"]["currency"]), key="dash_currency")
    today = date.fromisoformat(day)
    week = (today-timedelta(days=today.weekday())).isoformat()
    month = day[:7]
    rows = [r for r in s["expenses"] if r["currency"] == currency]
    total = lambda rs: sum(r["amount_minor"] for r in rs)
    monthly = [r for r in rows if r["date"].startswith(month)]
    metrics = [("Today", total(r for r in rows if r["date"] == day)),
               ("This week", total(r for r in rows if week <= r["date"] <= day)),
               ("This month", total(monthly))]
    cols = st.columns(3)
    for col, (label, value) in zip(cols, metrics): col.metric(label, formatted(s, value, currency))
    overall = next((b for b in s["budgets"] if b["category_id"] is None and b["currency"] == currency), None)
    if overall:
        status = budget_status(s, overall, month)
        st.metric("Monthly budget remaining", formatted(s, status["remaining"], currency))
        st.progress(min(1.0, float(status["percent"]/100)), text=f'{status["percent"]:.0f}% used')
        if status["warning"]: st.warning("Monthly budget warning threshold reached.")
    else:
        st.info("Set a monthly budget on the Budgets page to track your remaining balance.")
    st.subheader("Monthly insights")
    if monthly:
        frame = pd.DataFrame([{"Date": r["date"], "Category": categories(s)[r["category_id"]],
                               "Amount": r["amount_minor"]} for r in monthly])
        frame["Amount"] = frame["Amount"]/100
        left, right = st.columns(2)
        fig = px.bar(frame.groupby("Category", as_index=False)["Amount"].sum(), x="Amount", y="Category",
                     orientation="h", color_discrete_sequence=["#315fc4"])
        fig.update_layout(margin=dict(l=5,r=5,t=10,b=5), height=310)
        left.plotly_chart(fig, width='stretch')
        fig = px.line(frame.groupby("Date", as_index=False)["Amount"].sum(), x="Date", y="Amount", markers=True,
                      color_discrete_sequence=["#087e76"])
        fig.update_layout(margin=dict(l=5,r=5,t=10,b=5), height=310)
        right.plotly_chart(fig, width='stretch')
        largest = max(monthly, key=lambda r:r["amount_minor"])
        st.caption(f'Largest this month · {largest["description"]} · {formatted(s, largest["amount_minor"], currency)}')
    else: st.info("Your monthly charts will appear after your first expense.")
    st.subheader("Recent expenses")
    recent = sorted(s["expenses"], key=lambda r:(r["date"], r["created_at"]), reverse=True)[:5]
    if recent:
        for row in recent:
            with st.container(border=True):
                st.markdown("**"+row["description"]+"**")
                st.caption(row["date"]+" · "+categories(s)[row["category_id"]]+" · "+formatted(s,row["amount_minor"],row["currency"]))
    else: st.caption("No expenses yet. Add one in Expense Table or AI Assistant.")


def expense_form(s, day, propose, row=None):
    row = row or {}
    prefs = s["preferences"]
    with st.form("expense_form_"+row.get("id","new")):
        desc = st.text_input("Description", value=row.get("description",""))
        amount = st.text_input("Amount", value=str(Decimal(row["amount_minor"])/100) if row else "")
        currency = st.selectbox("Currency", CURRENCIES, index=CURRENCIES.index(row.get("currency", prefs["currency"])))
        cats = categories(s)
        selected = row.get("category_id", prefs["category_id"])
        cat = st.selectbox("Category", list(cats), index=list(cats).index(selected) if selected in cats else 0,
                           format_func=cats.get)
        when = st.date_input("Date", value=date.fromisoformat(row.get("date",day)))
        payment_column = next(c for c in s["columns"] if c["id"] == "payment_method")
        payment_value = row.get("payment_method", payment_column["default"] or prefs["payment_method"])
        if payment_column["type"] == "dropdown":
            choices = [""] + payment_column["options"]
            payment = st.selectbox("Payment method", choices, index=choices.index(payment_value) if payment_value in choices else 0)
        else:
            payment = st.text_input("Payment method", value=payment_value)
        notes = st.text_area("Notes", value=row.get("notes",""))
        custom = {}
        for c in s["columns"]:
            if c["id"] in CORE or c.get("calculation"): continue
            value = row.get("custom_fields",{}).get(c["id"], c["default"])
            label, kind = c["label"], c["type"]
            if kind == "boolean": value = st.checkbox(label, value=bool(value))
            elif kind == "dropdown":
                value = st.selectbox(label, [""]+c["options"],
                                     index=([""]+c["options"]).index(value) if value in c["options"] else 0)
            else: value = st.text_input(label, value="" if value is None else str(value))
            custom[c["id"]] = value
        submit = st.form_submit_button("Review changes" if row else "Review expense", type="primary")
    if submit:
        data = dict(description=desc, amount=amount, currency=currency, category_id=cat, date=when.isoformat(),
                    payment_method=payment, notes=notes, custom_fields=custom)
        if row: propose("update_expense", {"ids":[row["id"]], "changes":data})
        else: propose("add_expense", data)


def table(s, day, propose):
    st.title("Expense Table")
    st.caption("Filter, edit and organize your records.")
    views = {v["id"]:v for v in s["views"]}
    choice = st.selectbox("Saved view", [None]+list(views),
        index=([None]+list(views)).index(s["preferences"]["default_view"]) if s["preferences"]["default_view"] in views else 0,
        format_func=lambda k:views[k]["name"] if k else "All expenses", key="view_choice")
    view = views.get(choice, {})
    f = view.get("filters", {})
    prefix = "filter_" + str(choice) + "_"
    with st.expander("Filters and sorting", expanded=True):
        search = st.text_input("Search descriptions or notes", value=f.get("search",""))
        cats = categories(s)
        cat = st.selectbox("Category filter", [None]+list(cats), index=([None]+list(cats)).index(f.get("category_id")) if f.get("category_id") in cats else 0,
                           format_func=lambda k:cats.get(k,"All categories"))
        currencies = ["All"]+list(CURRENCIES)
        cur = st.selectbox("Currency filter", currencies, index=currencies.index(f["currency"]) if f.get("currency") in currencies else 0)
        start = st.date_input("From", value=date.fromisoformat(f["start"]) if f.get("start") else None, key=prefix+"start")
        end = st.date_input("To", value=date.fromisoformat(f["end"]) if f.get("end") else None, key=prefix+"end")
        minimum = st.text_input("Minimum amount", value="")
        maximum = st.text_input("Maximum amount", value="")
        payment = st.text_input("Payment method filter", value=f.get("payment_method") or "")
        custom_cols = {c["id"]:c["label"] for c in s["columns"] if c["id"] not in CORE}
        custom_id = st.selectbox("Custom field filter", [None]+list(custom_cols), format_func=lambda k:custom_cols.get(k,"None"))
        custom_value = st.text_input("Custom field value")
        sort = st.selectbox("Sort by", list(CORE), index=list(CORE).index(view.get("sort")) if view.get("sort") in CORE else 1,
                            format_func=lambda k:next(c["label"] for c in s["columns"] if c["id"]==k))
        desc = st.checkbox("Descending", value=view.get("descending",True))
        group = st.selectbox("Group by", ["","category_id","currency","payment_method"],
                             index=["","category_id","currency","payment_method"].index(view.get("group",""))
                             if view.get("group","") in ["","category_id","currency","payment_method"] else 0)
    filters = dict(search=search, category_id=cat, currency=None if cur=="All" else cur,
                   start=start.isoformat() if start else None, end=end.isoformat() if end else None, payment_method=payment)
    try:
        if minimum: filters["min_minor"] = money(minimum)
        if maximum: filters["max_minor"] = money(maximum)
        if custom_id: filters["custom"] = [custom_id,custom_value]
        rows = filtered_rows(s, filters, sort, desc)
    except ValueError as exc:
        st.error(str(exc)); return
    selected_cols = view.get("columns") or [c["id"] for c in s["columns"] if c["visible"]]
    columns = [c for key in selected_cols for c in s["columns"] if c["id"]==key]
    st.caption(f"{len(rows)} matching expenses")
    if group:
        for value in sorted({r[group] for r in rows}):
            st.markdown("**"+(categories(s).get(value,value) or "Unspecified")+"**")
            st.dataframe(rows_frame(s,[r for r in rows if r[group]==value],columns),hide_index=True,width='stretch')
    elif rows: st.dataframe(rows_frame(s,rows,columns),hide_index=True,width='stretch')
    else: st.info("No matching expenses.")
    with st.expander("Add an expense", expanded=not s["expenses"]):
        expense_form(s,day,propose)
    with st.expander("Edit, duplicate, split or delete"):
        lookup = {r["id"]:r for r in s["expenses"]}
        if lookup:
            key = st.selectbox("Expense",list(lookup),format_func=lambda k:f'{lookup[k]["date"]} · {lookup[k]["description"]} · {display_money(lookup[k]["amount_minor"],lookup[k]["currency"])}')
            expense_form(s,day,propose,lookup[key])
            if st.button("Review duplicate"): propose("duplicate_expense",{"id":key})
            parts = st.number_input("People sharing the bill",min_value=2,max_value=1000,value=2)
            if st.button("Review split"): propose("split_expense",{"id":key,"parts":int(parts)})
            ids = st.multiselect("Select expenses for bulk actions",list(lookup),format_func=lambda k:lookup[k]["description"]+" · "+lookup[k]["date"])
            if st.button("Review deletion", disabled=not ids): propose("delete_expense",{"ids":ids})
            if st.button("Review merge", disabled=len(ids)<2): propose("merge_expenses",{"ids":ids})
            bulk_cat = category_select(s,"Bulk category",key="bulkcat")
            if st.button("Review category update",disabled=not ids): propose("update_expense",{"ids":ids,"changes":{"category_id":bulk_cat}})
        else: st.caption("Add an expense first.")
    with st.expander("Columns and layout"):
        for c in s["columns"]:
            with st.form("col_"+c["id"]):
                label = st.text_input("Display label", value=c["label"])
                visible = st.checkbox("Visible", value=c["visible"])
                changes = {"label":label,"visible":visible}
                if c["id"] not in CORE or c["id"] == "payment_method":
                    changes["type"] = st.selectbox("Type",["text","number","money","date","boolean","dropdown"],index=["text","number","money","date","boolean","dropdown"].index(c["type"]))
                    changes["options"] = [v.strip() for v in st.text_input("Dropdown options, comma separated",value=", ".join(c["options"])).split(",") if v.strip()]
                    changes["default"] = st.text_input("Default value",value="" if c["default"] is None else str(c["default"])) or None
                submit = st.form_submit_button("Review "+c["label"])
            if submit: propose("column_settings",{"id":c["id"],"changes":changes})
            if c["id"] not in CORE and st.button("Review removal of "+c["label"],key="remove_"+c["id"]):
                propose("remove_column",{"id":c["id"]})
        with st.form("new_column"):
            name = st.text_input("New column label")
            kind = st.selectbox("Column type",["text","number","money","date","boolean","dropdown"])
            options = st.text_input("Dropdown options, comma separated")
            add = st.form_submit_button("Review new column")
        if add: propose("add_column",{"label":name,"type":kind,"options":[v.strip() for v in options.split(",") if v.strip()]})
        st.caption("Calculated columns use a numeric field and a constant.")
        with st.form("calculated"):
            label = st.text_input("Calculated column label")
            field = st.selectbox("Numeric field", ["amount_minor"]+[c["id"] for c in s["columns"] if c["id"] not in CORE and c["type"] in ("number","money")])
            op = st.selectbox("Operation",["add","subtract","multiply","divide"])
            constant = st.text_input("Constant",value="1")
            add_calc = st.form_submit_button("Review calculation")
        if add_calc:
            try:
                if not Decimal(constant).is_finite() or (op=="divide" and Decimal(constant)==0): raise ValueError
                propose("add_column",{"label":label,"type":"number","calculation":{"left":{"field":field},"op":op,"right":constant}})
            except Exception: st.error("Enter a valid constant, and a nonzero divisor.")
        order = st.multiselect("Column order (select all in desired order)", [c["id"] for c in s["columns"]],
                               default=[c["id"] for c in s["columns"]])
        if st.button("Review order"): propose("reorder_columns",{"ids":order})
        if st.button("Review reset layout"): propose("reset_layout",{})
    with st.expander("Save this view"):
        name = st.text_input("View name")
        if st.button("Review save view"): propose("save_view",{"name":name,"columns":selected_cols,"filters":filters,"sort":sort,"descending":desc,"group":group})
        if choice:
            if st.button("Review set default"): propose("preferences",{"default_view":choice})
            if st.button("Review update view"): propose("save_view",{**view,"name":name or view["name"],"columns":selected_cols,"filters":filters,"sort":sort,"descending":desc,"group":group})
            if st.button("Review delete view"): propose("delete_view",{"id":choice})


def budgets(s, day, propose):
    st.title("Budgets")
    st.caption("Monthly limits recur each calendar month until you change or remove them.")
    for b in s["budgets"]:
        status = budget_status(s,b,day[:7])
        label = categories(s).get(b["category_id"],"Overall")
        with st.container(border=True):
            st.subheader(label+" · "+b["currency"])
            st.write(f'{formatted(s,status["spent"],b["currency"])} spent of {formatted(s,b["amount_minor"],b["currency"])}')
            st.progress(min(1.0,float(status["percent"]/100)))
            st.caption("Remaining "+formatted(s,status["remaining"],b["currency"]))
            if status["warning"]: st.warning("Budget warning threshold reached.")
            if st.button("Review removal",key=b["id"]): propose("delete_budget",{"id":b["id"]})
    with st.form("budget"):
        cat = category_select(s,"Budget scope",optional=True)
        cur = st.selectbox("Currency",CURRENCIES,index=CURRENCIES.index(s["preferences"]["currency"]))
        amount = st.text_input("Monthly limit")
        threshold = st.slider("Warning at percent",1,100,80)
        submit = st.form_submit_button("Review budget")
    if submit: propose("set_budget",{"category_id":cat,"currency":cur,"amount":amount,"threshold":threshold})


def reports(s, day, propose):
    st.title("Reports")
    today = date.fromisoformat(day)
    start = st.date_input("Start date",value=today.replace(day=1))
    end = st.date_input("End date",value=today)
    cur = st.selectbox("Currency",CURRENCIES,index=CURRENCIES.index(s["preferences"]["currency"]))
    if start>end: st.error("End date must follow start date."); return
    rows = filtered_rows(s,{"start":start.isoformat(),"end":end.isoformat(),"currency":cur})
    total = sum(r["amount_minor"] for r in rows)
    st.metric("Total · "+cur,formatted(s,total,cur))
    days = (end-start).days+1
    st.caption(f"Average per day · {cur} {Decimal(total)/100/days:.2f}")
    if not rows: st.info("No expenses in this period."); return
    cats = categories(s)
    grouped = {}
    for r in rows: grouped[cats[r["category_id"]]] = grouped.get(cats[r["category_id"]],0)+r["amount_minor"]
    frame = pd.DataFrame([{"Category":k,"Amount":v/100} for k,v in grouped.items()])
    st.plotly_chart(px.bar(frame,x="Category",y="Amount",color_discrete_sequence=["#315fc4"]),width='stretch')
    largest = max(rows,key=lambda r:r["amount_minor"])
    st.write("Largest expense · "+largest["description"]+" · "+formatted(s,largest["amount_minor"],cur))
    monthly = {}
    for r in s["expenses"]:
        if r["currency"]==cur: monthly[r["date"][:7]] = monthly.get(r["date"][:7],0)+r["amount_minor"]
    st.subheader("Monthly comparison")
    st.plotly_chart(px.bar(pd.DataFrame([{"Month":k,"Amount":v/100} for k,v in sorted(monthly.items())]),x="Month",y="Amount"),width='stretch')
    recurring = {}
    for r in rows: recurring[r["description"].casefold()] = recurring.get(r["description"].casefold(),0)+1
    st.caption("Repeated descriptions are possible recurring expenses.")
    for name,count in recurring.items():
        if count>1: st.write(f"{name} · {count} entries")
