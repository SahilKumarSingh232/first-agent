"""Spend Studio — a local voice-enabled expense tracker."""
import calendar
from datetime import date
from decimal import Decimal
import html

import pandas as pd
import plotly.express as px
import streamlit as st

from config import DEFAULT_CURRENCY
from database import Database
from models import CATEGORIES, CURRENCIES, ExpenseInput, format_money
from voice_recorder import record_audio, process_voice_command, process_text_command
from expense_tools import commit_action

st.set_page_config(page_title="Spend Studio", page_icon="◈", layout="wide", initial_sidebar_state="collapsed")
db = Database()
db.initialize()

st.markdown("""
<style>
.block-container {max-width: 1120px; padding-top: 4rem; padding-bottom: 3rem}
[data-testid="stDivider"] {margin: .15rem 0 .45rem}
[data-testid="stRadio"] [role="radiogroup"] {gap: .5rem; flex-wrap: wrap}
[data-testid="stRadio"] [role="radiogroup"] label {border: 1px solid #dce5ef;
    border-radius: 20px; padding: 5px 13px; background: #f5f8fc}
[data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
    border-color: #1e40af; background: #e5edff}
.brand {font-size: 23px; font-weight: 750; color: #17376d; letter-spacing: -.8px}
.brand small {display: block; font-size: 11px; font-weight: 600; letter-spacing: 1.4px; color: #52677f}
.hero {margin: 12px 0 20px}
.hero h1 {font-size: 34px; margin: 0 0 3px; color: #102449; line-height: 1.25; letter-spacing: -1px}
.hero p {margin: 0; color: #52677f; font-size: 16px}
.preview-card {background: #f0f5fb; border: 1px solid #dce5ef; border-radius: 14px;
               padding: 16px 20px; margin-bottom: 12px; color: #102449}
.preview-card p {margin: 4px 0; overflow-wrap: anywhere}
[data-testid="stMetric"] {border: 1px solid #dce5ef; border-radius: 16px; padding: 16px;
                          background: rgba(59,130,246,.045)}
[data-testid="stMetricValue"] {font-size: 1.65rem}
[data-testid="stForm"] {border-radius: 16px}
</style>
""", unsafe_allow_html=True)

st.markdown('<div class="brand">◈ Spend Studio<small>PERSONAL FINANCE</small></div>', unsafe_allow_html=True)
page = st.radio("Navigation", ["Record", "Expenses"],
                horizontal=True, key="page", label_visibility="collapsed")
currency = DEFAULT_CURRENCY if DEFAULT_CURRENCY in CURRENCIES else "INR"
if page != "Record":
    currency = st.selectbox("Reporting currency", CURRENCIES,
                            index=CURRENCIES.index(DEFAULT_CURRENCY) if DEFAULT_CURRENCY in CURRENCIES else 0)
st.divider()


def open_record():
    st.session_state["page"] = "Record"


today = date.today()
month = today.strftime("%Y-%m")


def hero(title, subtitle):
    st.markdown(f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>',
                unsafe_allow_html=True)


def total(rows):
    return sum(row["amount_minor"] for row in rows if row["currency"] == currency)


def display_rows(rows):
    return [{"ID": r["id"], "Description": r["description"], "Amount": r["amount_minor"] / 100,
             "Currency": r["currency"], "Category": r["category"], "Date": r["date"]} for r in rows]


def show_answer(data):
    """Render read-only answers from voice commands."""
    kind = data["type"]
    st.markdown("#### Spending answer")
    if kind == "multi":
        st.caption(data["period"] + " · Separate totals by currency")
        if data.get("search"):
            st.caption(f"Description matches: {data['search']}")
        if not data["reports"]:
            st.info("No matching expenses.")
        for report in data["reports"]:
            st.metric(report["currency"], report["total"])
            st.caption(f"{report['count']} matching expenses")
        return
    st.caption(data["period"] + " · " + data["currency"])
    if data.get("search"):
        st.caption(f"Description matches: {data['search']}")
    if kind == "summary":
        category = data.get("category") or "All categories"
        st.metric(f"Total · {category}", data["total"])
        st.caption(f"{data['count']} matching expenses")
        if data["categories"]:
            st.dataframe(pd.DataFrame([{"Category": k, "Spent": v}
                         for k, v in data["categories"].items()]), hide_index=True, use_container_width=True)
        if data["largest"]:
            row = data["largest"]
            st.text(f"Largest: {row['description']} · {row['amount']} · {row['date']}")
    elif kind == "list":
        if data["expenses"]:
            st.dataframe(pd.DataFrame(data["expenses"]), hide_index=True, use_container_width=True)
            st.caption(f"Showing {len(data['expenses'])} of {data['count']} matching expenses.")
        else:
            st.info("No matching expenses.")


def expense_fields(prefix, initial=None):
    initial = initial or {}
    description = st.text_input("Description", value=initial.get("description", ""), key=prefix+"desc")
    amount = st.text_input("Amount", value=initial.get("amount", ""), key=prefix+"amount",
                           placeholder="250.00")
    col1, col2, col3 = st.columns(3)
    with col1:
        selected_currency = initial.get("currency", currency)
        cur = st.selectbox("Currency", CURRENCIES, index=CURRENCIES.index(selected_currency), key=prefix+"cur")
    with col2:
        category = st.selectbox("Category", CATEGORIES,
                                index=CATEGORIES.index(initial.get("category", "Food")), key=prefix+"cat")
    with col3:
        day = st.date_input("Date", value=date.fromisoformat(initial.get("date", today.isoformat())), key=prefix+"day")
    return ExpenseInput(description, amount, cur, category, day.isoformat())


if page == "Record":
    hero("Voice assistant", "Tap the microphone to record an expense or ask about your spending.")
    payload = record_audio()
    with st.form("text_command", clear_on_submit=True):
        command = st.text_input("Type a command", placeholder="Change yesterday's lunch to Food")
        submitted = st.form_submit_button("Send command")
    st.caption("For updates without IDs, expense details are sent to NVIDIA to identify matching rows.")
    if submitted and command.strip():
        try:
            with st.spinner("Understanding your request…"):
                st.session_state["voice_result"] = process_text_command(db, command.strip())
        except ValueError as exc:
            st.session_state["voice_result"] = {"question": str(exc)}
        except Exception:
            st.session_state["voice_result"] = {"question": "Could not process the command. Try again."}
    if payload and payload.get("id") != st.session_state.get("last_voice_id"):
        # Remember the recording before processing so Streamlit reruns cannot save it twice.
        st.session_state["last_voice_id"] = payload.get("id")
        st.session_state.pop("voice_result", None)
        try:
            with st.spinner("Understanding your request…"):
                st.session_state["voice_result"] = process_voice_command(db, payload)
        except ValueError as exc:
            st.session_state["voice_result"] = {"question": str(exc)}
        except Exception:
            st.session_state["voice_result"] = {"question": "Could not process the recording. Check your NVIDIA configuration and try again."}
    result = st.session_state.get("voice_result")
    if result:
        if "id" in result:
            data = result["data"]
            st.success(f"Saved: {data['description']} · {data['currency']} {data['amount']} · {data['category']}")
        elif "deleted" in result:
            st.success(f"Deleted {result['deleted']} expense(s).")
        elif "pending_delete" in result:
            action = result["pending_delete"]
            records = action["data"] if action["kind"] == "delete_expenses" else [action["data"]]
            st.warning(f"Confirm permanent deletion of {len(records)} expense(s).")
            st.dataframe(pd.DataFrame(records), width="stretch", hide_index=True)
            confirm_col, cancel_col = st.columns(2)
            if confirm_col.button("Confirm delete", type="primary"):
                try:
                    commit_action(db, action)
                    st.session_state["voice_result"] = {"deleted": len(records)}
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if cancel_col.button("Cancel deletion"):
                st.session_state.pop("voice_result", None)
                st.rerun()
        elif "pending_update" in result:
            action = result["pending_update"]
            records = action["data"]
            st.warning(f"Review changes to {len(records)} expense(s) before saving.")
            if action["kind"] == "update_expenses":
                preview = []
                for record in records:
                    old = record["before"]
                    description, minor, cur, category, day = record["after"]
                    preview.append({"ID": old["id"], "Description before": old["description"],
                        "Description after": description, "Amount before": old["amount_minor"] / 100,
                        "Amount after": minor / 100, "Currency before": old["currency"],
                        "Currency after": cur, "Category before": old["category"],
                        "Category after": category, "Date before": old["date"], "Date after": day})
                st.dataframe(pd.DataFrame(preview), hide_index=True, use_container_width=True)
            else:
                st.json(records)
            confirm_col, cancel_col = st.columns(2)
            if confirm_col.button("Confirm changes", type="primary"):
                try:
                    commit_action(db, action)
                    st.session_state["voice_result"] = {"updated": True}
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if cancel_col.button("Cancel changes"):
                st.session_state.pop("voice_result", None)
                st.rerun()
        elif result.get("updated"):
            st.success("Expenses updated.")
        elif "answer" in result:
            show_answer(result["answer"])
        else:
            st.warning(result["question"])
        if result.get("transcript"):
            st.caption(f"Transcript: {result['transcript']}")
    st.subheader("Recent expenses")
    recent = db.list_expenses()[:5]
    if recent:
        st.dataframe(pd.DataFrame(display_rows(recent)), use_container_width=True, hide_index=True)
    else:
        st.caption("Your saved expenses will appear here.")

elif page == "Expenses":
    hero("Spending overview", "Track daily activity and monthly spending trends.")
    st.button("＋ Record an expense", type="primary", on_click=open_record)
    all_rows = db.list_expenses()
    month_rows = [r for r in all_rows if r["date"].startswith(month)]
    today_rows = [r for r in all_rows if r["date"] == today.isoformat()]
    a, b, c = st.columns(3)
    a.metric("Spent today", format_money(total(today_rows), currency))
    b.metric("Spent this month", format_money(total(month_rows), currency))
    c.metric("This month’s entries", len([r for r in month_rows if r["currency"] == currency]))
    st.caption(f"Showing {currency} · {today.strftime('%B %Y')}")
    st.subheader("Monthly insights")
    with st.container():
        categories = {}
        for r in month_rows:
            if r["currency"] == currency:
                categories[r["category"]] = categories.get(r["category"], 0) + r["amount_minor"]
        if categories:
            chart = pd.DataFrame([{"Category": k, "Amount": v / 100} for k, v in categories.items()])
            fig = px.pie(chart, names="Category", values="Amount", hole=.55,
                         color_discrete_sequence=px.colors.qualitative.Safe)
            fig.update_layout(margin=dict(l=10, r=10, t=15, b=10), height=340)
            st.plotly_chart(fig, use_container_width=True)
        else:
            with st.container(border=True):
                st.markdown("**Your category breakdown will appear here**")
                st.caption("Record your first expense to see where your money goes.")
    st.subheader("Expense activity")
    f1, f2 = st.columns(2)
    with f1:
        start = st.date_input("From", value=today.replace(day=1))
    with f2:
        end = st.date_input("To", value=today.replace(day=calendar.monthrange(today.year, today.month)[1]))
    cat = st.selectbox("Category filter", ["All categories", *CATEGORIES])
    if start > end:
        st.error("The end date must be on or after the start date.")
    else:
        rows = [r for r in db.list_expenses(start.isoformat(), end.isoformat(),
                None if cat == "All categories" else cat) if r["currency"] == currency]
        if rows:
            st.dataframe(pd.DataFrame(display_rows(rows)), use_container_width=True, hide_index=True)
        else:
            st.info("No expenses match these filters.")
    with st.expander("Edit or delete an expense"):
        if not all_rows:
            st.caption("There are no expenses yet.")
        else:
            lookup = {r["id"]: r for r in all_rows}
            selected = st.selectbox("Expense", list(lookup), format_func=lambda i:
                f'#{i} · {lookup[i]["description"]} · {format_money(lookup[i]["amount_minor"], lookup[i]["currency"])}')
            row = lookup[selected]
            initial = {**row, "amount": str(Decimal(row["amount_minor"]) / 100)}
            with st.form(f"edit_{selected}"):
                edited = expense_fields(f"edit_{selected}_", initial)
                approved = st.checkbox("Confirm changes to this expense")
                save = st.form_submit_button("Save changes")
            if save:
                try:
                    if not approved:
                        raise ValueError("Confirm the changes first.")
                    db.update_expense(selected, edited)
                    st.success("Expense updated.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            with st.form(f"delete_{selected}"):
                approved_delete = st.checkbox("Confirm permanent deletion")
                delete = st.form_submit_button("Delete expense")
            if delete:
                if approved_delete:
                    db.delete_expense(selected)
                    st.rerun()
                else:
                    st.error("Confirm deletion first.")
