"""Home voice conversation and expense list."""
import streamlit as st

from . import ui
from .voice import record_turn, decode_turn


def voice_turn(enabled, submit, reviewing=False, state=None):
    ss = st.session_state
    messages = (state or {}).get("messages", [])
    reply = messages[-1]["text"] if messages and messages[-1]["role"] == "assistant" else ""
    speak = ss.get("read_aloud", False)
    payload = record_turn(enabled, reply if speak else "", ss.get("voice_reply_token", "") if speak else "")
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
    voice_turn(bool(key) and not reviewing, submit, reviewing, state)
    with st.form("home_command", clear_on_submit=True):
        command = st.text_input("Or type a command", placeholder="How much did I spend today?", disabled=reviewing)
        send = st.form_submit_button("Send", disabled=reviewing)
    if send and command.strip(): submit(text=command.strip())
    for message in state["messages"][-8:]:
        with st.chat_message(message["role"]): st.write(message["text"])


def home_expenses(state, day, propose):
    st.subheader("Expense table")
    rows = sorted(state["expenses"], key=lambda r: (r["date"], r["created_at"]), reverse=True)
    if rows:
        st.dataframe(ui.rows_frame(state, rows), hide_index=True, width="stretch")
    else:
        st.caption("No expenses yet. Record one or add it manually below.")
    with st.expander("Add an expense manually", expanded=not rows):
        ui.expense_form(state, day, propose)
