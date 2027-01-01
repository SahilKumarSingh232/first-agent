"""Settings and assistant screens."""
import json
import streamlit as st

from . import gemini
from .backup import export_backup, import_backup
from .models import CURRENCIES, State, display_money
from .services import filtered_rows, budget_status
from .ui import categories, category_select


def assistant(s, day, key, model, submit):
    from .home import voice_turn
    st.title("AI Assistant")
    st.caption("Type a command or record audio. Commands and recordings are sent to Gemini when you submit.")
    if not key: st.info("Add a Gemini API key in Settings to use the assistant. Manual entry remains available.")
    for m in s["messages"][-30:]:
        with st.chat_message(m["role"]): st.write(m["text"])
    voice_turn(bool(key),submit,state=s)
    command = st.chat_input("Ask about spending or add an expense", disabled=not key)
    if command: submit(text=command)


def settings(s, day, timezone, propose, key, model):
    st.title("Settings")
    ai, storage, general, organization, memory = st.tabs(["AI", "Storage", "Preferences", "Categories & rules", "Memory"])
    with ai:
        st.subheader("Gemini API")
        st.caption("Your key is kept in this Streamlit session only. API requests may incur charges.")
        generation = st.session_state.get("key_generation",0)
        with st.form("api_key"):
            value = st.text_input("Gemini API key",type="password",key=f"api_key_{generation}")
            save = st.form_submit_button("Use key for this session")
        if save:
            if value.strip():
                st.session_state["user_key"] = value.strip()
                st.session_state["key_generation"] = generation+1
                st.session_state["connection_status"] = "Key set. Test connection to verify."
                st.rerun()
            else: st.warning("Enter a key first.")
        st.caption("Active key · "+("Session key" if st.session_state.get("user_key") else "Server default" if key else "Not configured"))
        selected = st.selectbox("Model", [gemini.DEFAULT_MODEL,"gemini-3.8-flash","Custom"],
                                index=0 if model==gemini.DEFAULT_MODEL else 1 if model=="gemini-3.8-flash" else 2)
        if selected=="Custom": selected = st.text_input("Model ID",value=model)
        st.session_state["model"] = selected
        st.caption("Connection status: "+st.session_state.get("connection_status","Not tested"))
        if st.button("Test connection",disabled=not key):
            try:
                with st.spinner("Testing Gemini connection…"): gemini.test_connection(key,selected)
                st.session_state["connection_status"]="Connected"
            except Exception as exc:
                st.session_state["connection_status"]=gemini.friendly_error(exc)
            st.rerun()
        if st.button("Remove session key"):
            st.session_state.pop("user_key",None)
            st.session_state.pop("connection_status",None)
            st.session_state["key_generation"]=generation+1
            st.rerun()
        st.caption("A server default may be configured with GEMINI_API_KEY. Free-tier availability depends on your account and model.")
    with storage:
        st.subheader("Device storage")
        st.write("Mode · "+s["preferences"]["storage_mode"].title())
        st.write("Last browser save · "+st.session_state.get("saved_at","Not saved yet"))
        st.write("Selected file · "+st.session_state.get("file_name","None"))
        if s["preferences"]["storage_mode"] == "file":
            saved_revision = st.session_state.get("file_revision")
            st.caption("File up to date" if saved_revision == st.session_state.get("revision",0)
                       else "File has unsaved changes. Save or download a new backup.")
        st.caption("Browser storage is managed by your browser and can be cleared. Streamlit runs on a server and receives data for processing.")
        mode = st.selectbox("Storage mode",["browser","file"],index=["browser","file"].index(s["preferences"]["storage_mode"]),
                            format_func=lambda v: "Browser storage" if v=="browser" else "Local file with browser recovery")
        if st.button("Review storage mode"): propose("preferences",{"storage_mode":mode})
        st.caption("Direct file saving is available only in supported browsers. Otherwise download a new backup. Downloads do not update an existing file.")
        backup = export_backup(s)
        st.download_button("Export JSON backup",backup,"spend-studio-backup.json","application/json")
        from .ui import rows_frame
        st.download_button("Export expenses CSV",rows_frame(s,s["expenses"],s["columns"]).to_csv(index=False),
                           "expenses.csv","text/csv")
        upload = st.file_uploader("Import JSON backup",type=["json"])
        if upload:
            try:
                incoming = import_backup(upload.getvalue())
                st.success(f'Valid backup · {len(incoming["expenses"])} expenses, {len(incoming["budgets"])} budgets')
                mode = st.radio("Import method",["merge","replace"],horizontal=True)
                st.caption("Merge keeps existing records when IDs match. Replace changes all application data.")
                if st.button("Review import"): propose("import",{"state":incoming,"mode":mode})
            except ValueError: st.error("This file is not a valid supported backup.")
        if st.button("Review deletion of local data"): propose("clear_data",{})
        if s["history"]:
            st.caption("Recent changes · "+", ".join(h["kind"] for h in s["history"]))
            if st.button("Review undo"): propose("undo",{})
    with general:
        p=s["preferences"]
        cur=st.selectbox("Default currency",CURRENCIES,index=CURRENCIES.index(p["currency"]))
        style=st.selectbox("Currency display format",["code_first","code_last"],
                           index=["code_first","code_last"].index(p["currency_format"]),
                           format_func=lambda v:"INR 250.00" if v=="code_first" else "250.00 INR")
        cats=categories(s)
        cat=st.selectbox("Default category",list(cats),index=list(cats).index(p["category_id"]) if p["category_id"] in cats else 0,format_func=cats.get)
        payment=st.text_input("Default payment method",value=p["payment_method"])
        fmt=st.selectbox("Date display preference",["YYYY-MM-DD","DD/MM/YYYY","MM/DD/YYYY"],index=["YYYY-MM-DD","DD/MM/YYYY","MM/DD/YYYY"].index(p["date_format"]))
        if st.button("Review preferences"): propose("preferences",{"currency":cur,"currency_format":style,"category_id":cat,"payment_method":payment,"date_format":fmt})
        if st.button("Review reset table layout"): propose("reset_layout",{})
    with organization:
        cats=categories(s)
        name=st.text_input("New category name")
        if st.button("Review new category"): propose("create_category",{"name":name})
        cat=category_select(s,"Category to manage",key="manage_cat")
        rename=st.text_input("New category label",value=cats[cat])
        if st.button("Review rename"): propose("rename_category",{"id":cat,"name":rename})
        target=category_select(s,"Merge into",key="merge_cat")
        if st.button("Review merge categories"): propose("merge_categories",{"id":cat,"target":target})
        if st.button("Review remove unused category"): propose("delete_category",{"id":cat})
        phrase=st.text_input("Description contains")
        rulecat=category_select(s,"Assign category",key="rulecat")
        if st.button("Review categorization rule"): propose("set_rule",{"phrase":phrase,"category_id":rulecat})
        for rule in s["rules"]:
            st.write(rule["phrase"]+" → "+cats[rule["category_id"]])
            if st.button("Review remove rule",key="rule_"+rule["phrase"]): propose("delete_rule",{"phrase":rule["phrase"]})
    with memory:
        st.write(f"Device date · {day} · {timezone}")
        st.caption("Conversation resets when the device's local calendar day changes. Expenses and settings remain.")
        if st.button("Clear today's conversation"):
            s2={**s,"messages":[]}
            st.session_state["conversation_clear_requested"]=s2


def answer_query(s, query, day):
    rows=filtered_rows(s,query,query.get("sort","date"))
    totals={}
    for r in rows: totals[r["currency"]]=totals.get(r["currency"],0)+r["amount_minor"]
    period=(query.get("start") or "All dates")+" to "+(query.get("end") or "present")
    lines=[period, f"{len(rows)} matching expenses."]
    lines.extend(display_money(v,k) for k,v in sorted(totals.items()))
    metric=query.get("metric","total")
    if metric=="largest":
        for currency in sorted(totals):
            row=max((r for r in rows if r["currency"]==currency),key=lambda r:r["amount_minor"])
            lines.append("Largest · "+row["description"]+" · "+display_money(row["amount_minor"],currency))
    if metric=="category":
        for currency in sorted(totals):
            groups={}
            for row in rows:
                if row["currency"]==currency:
                    cat=row["category_id"]
                    groups[cat]=groups.get(cat,0)+row["amount_minor"]
            winner=max(groups,key=groups.get)
            lines.append("Largest category · "+categories(s)[winner]+" · "+display_money(groups[winner],currency))
    if metric=="average" and query.get("start") and query.get("end"):
        from datetime import date
        from decimal import Decimal
        days=(date.fromisoformat(query["end"])-date.fromisoformat(query["start"])).days+1
        if days>0:
            lines.extend(f"Daily average · {k} {Decimal(v)/100/days:.2f}" for k,v in sorted(totals.items()))
    if metric=="compare":
        from datetime import date, timedelta
        current=date.fromisoformat(day).replace(day=1)
        previous=(current-timedelta(days=1)).replace(day=1)
        monthly={}
        for row in s["expenses"]:
            if query.get("currency") and row["currency"]!=query["currency"]: continue
            if query.get("category_id") and row["category_id"]!=query["category_id"]: continue
            key=(row["date"][:7],row["currency"])
            monthly[key]=monthly.get(key,0)+row["amount_minor"]
        for (month,currency),amount in sorted(monthly.items()):
            if month in (current.isoformat()[:7],previous.isoformat()[:7]):
                lines.append(month+" · "+display_money(amount,currency))
    if not query.get("summary"):
        lines.extend(f'{r["date"]} · {r["description"]} · {display_money(r["amount_minor"],r["currency"])}' for r in rows[:20])
    return "\n\n".join(lines)
