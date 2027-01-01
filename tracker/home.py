"""Home voice conversation and expense list."""
from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st

from .models import CORE, CURRENCIES
from . import ui
from .services import sequence_ids
from .voice import record_turn, decode_turn


def voice_turn(enabled, submit, reviewing=False, state=None, controls=True):
    ss = st.session_state
    messages = (state or {}).get("messages", [])
    reply = messages[-1]["text"] if messages and messages[-1]["role"] == "assistant" else ""
    speak = controls and ss.get("read_aloud", False)
    payload = record_turn(enabled, reply if speak else "", ss.get("voice_reply_token", "") if speak else "")
    if controls:
        st.toggle("Read responses aloud", key="read_aloud", help="Uses your browser's speech synthesis voice when available.")
    if not enabled:
        if reviewing: st.caption("Finish reviewing the current change before recording again.")
        else: st.info("Add a Gemini API key in Settings → AI to use voice commands.")
    if isinstance(payload, dict) and payload.get("id") != st.session_state.get("last_voice_turn"):
        st.session_state["last_voice_turn"] = payload.get("id")
        try:
            audio = decode_turn(payload)
            if enabled: submit(audio=audio, mime="audio/wav")
        except ValueError as exc:
            st.error(str(exc))


def home_voice(state, key, submit, reviewing=False):
    st.title("Expense assistant")
    st.caption("Tap the microphone, speak, then pause for one second to send your command.")
    with st.expander("What can I ask or change?"):
        st.markdown(
            "**Ask about the table**\n\n"
            "- How much have I spent on coffee?\n"
            "- How much did I spend on fizzy drinks? (can match Coke or Pepsi)\n"
            "- How much did I spend on getting around? (can match Transport)\n"
            "- Show Food expenses this month.\n"
            "- What is my largest expense?\n"
            "- Show expense ID 2.\n\n"
            "**Change the table**\n\n"
            "- Add 20 rupees for coffee.\n"
            "- Change ID 2 to 50 rupees.\n"
            "- Delete ID 2. Deletion asks for confirmation."
        )
    voice_turn(bool(key) and not reviewing, submit, reviewing, state, controls=False)
    if state["messages"] and state["messages"][-1]["role"] == "assistant":
        reply = state["messages"][-1]["text"]
        if reply != "Review the proposed change before confirming.":
            st.info(reply)


def home_expenses(state, day, propose):
    st.subheader("Expense table")
    numbers = sequence_ids(state)
    rows = sorted(state["expenses"], key=lambda r: numbers[r["id"]])
    if rows:
        editable_table(state, rows, propose)
    else:
        st.caption("No expenses yet. Record one or add it manually below.")
    with st.expander("Add an expense manually", expanded=not rows):
        ui.expense_form(state, day, propose)
    if rows:
        with st.expander("Delete an expense"):
            lookup = {r["id"]: r for r in rows}
            selected = st.selectbox("Expense to delete", list(lookup),
                format_func=lambda k: f'#{numbers[k]} · {lookup[k]["description"]}')
            if st.button("Delete selected expense"):
                propose("delete_expense", {"ids": [selected]})


def editable_table(state, rows, propose):
    """Edit visible fields in place. Stable IDs remain hidden and read-only."""
    cats = ui.categories(state)
    cat_ids = {name: key for key, name in cats.items()}
    numbers = sequence_ids(state)
    columns = [c for c in state["columns"] if c["visible"] and c["id"] != "payment_method"]
    columns.sort(key=lambda c: c["id"] != "id")
    config = {"__record_id": None}
    readonly = ["__record_id", "id"]
    records = []
    for col in columns:
        key, label = col["id"], col["label"]
        if key == "id":
            config[key] = st.column_config.NumberColumn("ID", format="%d")
        elif col["calculation"]:
            config[key] = st.column_config.TextColumn(label)
            readonly.append(key)
        elif key == "category_id":
            config[key] = st.column_config.SelectboxColumn(label, options=list(cat_ids), required=True)
        elif key == "currency":
            config[key] = st.column_config.SelectboxColumn(label, options=list(CURRENCIES), required=True)
        elif key == "date":
            config[key] = st.column_config.DateColumn(label, required=True)
        elif key == "payment_method" and col["type"] == "dropdown":
            config[key] = st.column_config.SelectboxColumn(label, options=col["options"])
        elif key not in CORE and col["type"] == "boolean":
            config[key] = st.column_config.CheckboxColumn(label)
        elif key not in CORE and col["type"] == "dropdown":
            config[key] = st.column_config.SelectboxColumn(label, options=col["options"])
        else:
            config[key] = st.column_config.TextColumn(label, required=key in ("description", "amount_minor"))
    for row in rows:
        record = {"__record_id": row["id"]}
        for col in columns:
            key = col["id"]
            if key == "id": value = numbers[row["id"]]
            elif key == "amount_minor": value = str(Decimal(row[key])/100)
            elif key == "category_id": value = cats[row[key]]
            elif key == "date": value = date.fromisoformat(row[key])
            elif key in CORE: value = row[key]
            elif col["calculation"]:
                result = ui.calculate(col, row)
                value = "" if result is None else str(result)
            else:
                value = row["custom_fields"].get(key, col["default"])
                if value is not None and col["type"] not in ("boolean", "dropdown"):
                    value = str(value)
            record[key] = value
        records.append(record)
    frame = pd.DataFrame(records)
    epoch = st.session_state.get("editor_epoch", 0)
    edited = st.data_editor(frame, column_config=config, disabled=readonly, hide_index=True, num_rows="fixed",
                            width="stretch", key=f"dashboard_table_{epoch}")
    changes = []
    for before, after in zip(records, edited.to_dict("records")):
        core_changes, custom = {}, {}
        for col in columns:
            key = col["id"]
            if key == "id" or col["calculation"]: continue
            value = after.get(key)
            if value is not None and pd.isna(value): value = None
            if value == before.get(key): continue
            if key == "category_id": value = cat_ids.get(value, value)
            if key == "date" and hasattr(value, "isoformat"): value = value.isoformat()[:10]
            if key == "amount_minor": core_changes["amount"] = value
            elif key in CORE: core_changes[key] = value
            else: custom[key] = value
        if custom: core_changes["custom_fields"] = custom
        if core_changes: changes.append({"id": before["__record_id"], "changes": core_changes})
    if st.button("Save table changes", disabled=not changes, type="primary"):
        propose("edit_expense_rows", {"rows": changes})
