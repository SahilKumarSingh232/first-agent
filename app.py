"""Spend Studio — browser-local expense tracking with a Gemini assistant."""
from copy import deepcopy
import os

import streamlit as st
from dotenv import load_dotenv

from tracker import gemini, ui, home
from tracker.queries import local_query, answer_query
from tracker.browser_store import device_store
from tracker.models import CURRENCIES, State, fresh_state, uid
from tracker.services import mutate, roll_day, budget_status, find, needs_confirmation
from tracker.settings_ui import assistant, settings

load_dotenv()
st.set_page_config(page_title="Spend Studio", page_icon="◈", layout="wide", initial_sidebar_state="collapsed")


def cloud_setting(name, default=""):
    """Support both local environment variables and Community Cloud secrets."""
    if os.getenv(name, "").strip():
        return os.environ[name].strip()
    try:
        return str(st.secrets.get(name, default)).strip()
    except (FileNotFoundError, KeyError):
        return default


server_key=cloud_setting("GEMINI_API_KEY")
server_model=cloud_setting("GEMINI_MODEL",gemini.DEFAULT_MODEL)
st.markdown("""
<style>
.block-container{max-width:1120px;padding-top:3rem;padding-bottom:3rem}
.brand{font-size:23px;font-weight:750;letter-spacing:-.7px;color:#315fc4}
.eyebrow{font-size:11px;font-weight:650;letter-spacing:1.5px;color:#63758c;margin-bottom:12px}
[data-testid="stRadio"] [role="radiogroup"]{gap:8px;flex-wrap:wrap}
[data-testid="stRadio"] [role="radiogroup"] label{border:1px solid #879ab655;border-radius:12px;padding:8px 14px;min-height:44px}
[data-testid="stRadio"] [role="radiogroup"] label:has(input:checked){background:#315fc41c;border-color:#315fc4}
[data-testid="stMetric"]{border:1px solid #879ab655;border-radius:16px;padding:16px;background:#315fc409}
[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-secondary"]{min-height:44px;border-radius:10px}
button:focus-visible,input:focus-visible{outline:2px solid #315fc4!important;outline-offset:2px}
@media(max-width:640px){.block-container{padding:2rem 1rem} [data-testid="stMetric"]{padding:9px}
[data-testid="stMetricValue"]{font-size:1.15rem} [data-testid="stRadio"] [role="radiogroup"] label{padding:6px 9px}}
</style>
<div class="brand">◈ Spend Studio</div><div class="eyebrow">PERSONAL FINANCE</div>
""", unsafe_allow_html=True)

ss = st.session_state
page = st.radio("Navigation", ui.PAGES, horizontal=True, label_visibility="collapsed")
event = device_store(ss.get("command"), ss.get("state"), page=="Settings",
                     reload_token=ss.get("reload_token",""), clock_token=ss.get("clock_token",""),
                     revision=ss.get("revision",0))


def queue(state):
    ss["editor_epoch"]=ss.get("editor_epoch",0)+1
    if ss.get("temporary"):
        ss["state"]=state
        return
    ss["command"]={"id":uid(),"revision":ss.get("revision",0),"state":state}


def propose(kind, data):
    try:
        candidate=mutate(ss["state"],kind,data)
        if needs_confirmation(ss["state"],candidate):
            ss["proposal"]={"kind":kind,"candidate":candidate}
        else:
            if kind=="clear_data":
                candidate["history"]=[]
                candidate["messages"]=[]
            queue(candidate)
            if ss.get("temporary"): ss["notice"]="Changes applied to this temporary session."
        st.rerun()
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        st.error("Could not prepare change. Check the selected values and try again.")


if isinstance(event,dict) and event.get("event_id") != ss.get("last_event"):
    ss["last_event"]=event.get("event_id")
    if event.get("day"): ss["day"]=event["day"]
    if event.get("timezone"): ss["timezone"]=event["timezone"]
    kind=event.get("type")
    if kind=="loaded":
        record=event.get("record")
        if record:
            try:
                loaded=State.model_validate(record["state"]).model_dump(mode="json")
                if ss.get("command"):
                    # A pending write is resolved by the component's transaction acknowledgment.
                    pass
                else:
                    ss["state"]=loaded
                    ss["revision"]=record["revision"]
                    ss["saved_at"]=record["saved_at"]
            except (ValueError,KeyError):
                ss["load_error"]="Stored data could not be validated. Export or restore a backup before continuing."
        elif "state" not in ss:
            ss["state"]=fresh_state()
            default=os.getenv("DEFAULT_CURRENCY","INR").upper()
            if default in CURRENCIES: ss["state"]["preferences"]["currency"]=default
            ss["revision"]=0
        ss.pop("storage_error",None)
    elif kind=="saved" and ss.get("command",{}).get("id")==event.get("operation"):
        ss["state"]=ss["command"]["state"]
        ss["revision"]=event["revision"]
        ss["saved_at"]=event["saved_at"]
        ss.pop("command",None)
        ss.pop("save_error",None)
        ss["notice"]="Saved on this device."
        st.rerun()
    elif kind=="save_error":
        ss["save_error"]=event.get("message","Device storage write failed.")
    elif kind=="storage_error":
        ss["storage_error"]="Browser storage is unavailable."
    elif kind=="file_saved":
        ss["file_name"]=event.get("name","")
        ss["file_revision"]=event.get("revision")
        ss["notice"]="Backup file saved."
    elif kind=="file_error": ss["notice"]="File save was cancelled or failed."
    elif kind=="clock":
        ss["clock_ready"]=event.get("token")

if ss.get("storage_error") and not ss.get("state"):
    st.error("Browser storage is unavailable. Check browser settings or use a temporary session.")
    if st.button("Continue without device persistence"):
        ss["temporary"]=True
        ss["state"]=fresh_state()
        st.rerun()
    st.stop()
if ss.get("load_error"):
    st.error(ss["load_error"])
    st.stop()
if "state" not in ss or "day" not in ss:
    st.info("Loading device storage…")
    st.stop()
if ss.get("temporary"): st.warning("Temporary session. Export a backup before closing.")
if ss.get("save_error"):
    st.error(ss["save_error"])
    from tracker.backup import export_backup
    st.download_button("Download unsaved changes",export_backup(ss["command"]["state"]),
                       "unsaved-backup.json","application/json")
    if st.button("Retry save"):
        ss["command"]["id"]=uid()
        ss.pop("save_error",None)
        st.rerun()
    if st.button("Reload device version"):
        ss.pop("command",None);ss.pop("save_error",None);ss.pop("proposal",None)
        ss["reload_token"]=uid()
        st.rerun()
    st.stop()
if ss.get("command"):
    st.info("Saving to device…")
    st.stop()
if "notice" in ss: st.success(ss.pop("notice"))
s=ss["state"]
if s["conversation_day"]!=ss["day"]:
    updated=deepcopy(s);roll_day(updated,ss["day"]);queue(updated)
    st.rerun()

# Request the device clock immediately before interpreting each new command.
def submit(text=None,audio=None,mime=None):
    ss["deferred"]={"text":text,"audio":audio,"mime":mime}
    ss["clock_token"]=uid()
    st.rerun()


if ss.get("deferred") and ss.get("clock_ready")==ss.get("clock_token"):
    request=ss.pop("deferred")
    key=ss.get("user_key") or server_key
    try:
        direct=local_query(request.get("text"),s,ss["day"])
        if not key and direct is None:
            ss["assistant_error"]="Add a Gemini API key in Settings → AI for this command."
            st.rerun()
        transcript=request.get("text") or ""
        if direct is not None:
            operation,data="query",direct
        else:
            with st.spinner("Understanding your command…"):
                intent=gemini.interpret(key,ss.get("model") or server_model,
                                        s,ss["day"],**request)
                transcript=request.get("text") or intent.transcript or ""
                direct=local_query(transcript,s,ss["day"])
                operation,data=("query",direct) if direct is not None else gemini.prepare(intent,s)
        response="Change applied."
        candidate=None
        if operation=="message": response=data
        elif operation=="query": response=answer_query(s,data,ss["day"])
        elif operation=="budget_status":
            lines=[]
            for b in s["budgets"]:
                status=budget_status(s,b,ss["day"][:7])
                lines.append(f'{b["currency"]} · {b["category_id"] or "Overall"} · {status["percent"]:.0f}% used')
            response="\n".join(lines) or "No budgets set."
        elif operation=="history": response="\n".join(h["kind"] for h in s["history"]) or "No changes yet."
        elif operation=="view":
            find(s["views"],data)
            ss["view_choice"]=data
            response="Open Expense Table to see the selected view."
        else:
            candidate=mutate(s,operation,data)
            if needs_confirmation(s,candidate):
                ss["proposal"]={"kind":operation,"candidate":candidate}
                response="Please confirm the expense deletion."
            elif operation=="add_expense":
                count=len(data) if isinstance(data,list) else 1
                response=f"Added {count} expense{'s' if count != 1 else ''}."
            elif operation=="update_expense":
                response="Expense changes saved."
        updated=deepcopy(s)
        updated["messages"]=(updated["messages"]+[
            {"role":"user","text":transcript or "Voice command"},
            {"role":"assistant","text":response}])[-60:]
        ss["voice_reply_token"]=uid()
        if candidate is not None and not ss.get("proposal"):
            candidate["messages"]=updated["messages"]
            candidate["conversation_day"]=updated["conversation_day"]
            queue(candidate)
        else:
            queue(updated)
        st.rerun()
    except Exception as exc:
        ss["assistant_error"]=gemini.friendly_error(exc)
        st.rerun()

if ss.get("assistant_error"): st.error(ss.pop("assistant_error"))
if page=="Dashboard":
    home.home_voice(s,ss.get("user_key") or server_key,
                    submit,reviewing=bool(ss.get("proposal")))
if ss.get("proposal"):
    proposal=ss["proposal"]
    candidate=proposal["candidate"]
    st.subheader("Confirm expense removal")
    st.write("Operation · "+proposal["kind"].replace("_"," ").title())
    for section in ("expenses","budgets","columns","categories","rules","views","preferences"):
        if s[section]!=candidate[section]:
            with st.expander("Before and after · "+section,expanded=True):
                before,after=s[section],candidate[section]
                if isinstance(before,list) and isinstance(after,list) and all(isinstance(v,dict) and "id" in v for v in before+after):
                    old={v["id"]:v for v in before}; new={v["id"]:v for v in after}
                    changed=[k for k in dict.fromkeys(list(old)+list(new)) if old.get(k)!=new.get(k)]
                    st.caption(f"{len(changed)} affected item(s)")
                    for k in changed[:50]: st.json({"before":old.get(k),"after":new.get(k)})
                    if not changed: st.json({"before":before,"after":after})
                else: st.json({"before":before,"after":after})
    if proposal["kind"] in ("clear_data","import","remove_column","delete_expense","merge_expenses","merge_categories"):
        st.warning("This change may remove or replace existing data. Review carefully.")
    confirm,cancel=st.columns(2)
    if confirm.button("Confirm deletion",type="primary"):
        # Keep the latest daily conversation when the proposal was prepared before its message was saved.
        candidate["messages"]=s["messages"];candidate["conversation_day"]=s["conversation_day"]
        if candidate["messages"] and candidate["messages"][-1]["text"]=="Please confirm the expense deletion.":
            candidate["messages"][-1]["text"]="Expense removal confirmed."
        if proposal["kind"]=="clear_data":
            candidate["history"]=[]
            candidate["messages"]=[]
        ss.pop("proposal",None)
        queue(candidate)
        if ss.get("temporary"): ss["notice"]="Updated in this temporary session."
        st.rerun()
    if cancel.button("Cancel deletion"):
        ss.pop("proposal",None)
        st.rerun()
    st.stop()

if page=="Dashboard":
    home.home_expenses(s,ss["day"],propose)
    with st.expander("Spending insights", expanded=True):
        ui.dashboard(s,ss["day"],propose)
elif page=="AI Assistant":
    assistant(s,ss["day"],ss.get("user_key") or server_key,
              ss.get("model") or server_model,submit)
elif page=="Expense Table": ui.table(s,ss["day"],propose)
elif page=="Budgets": ui.budgets(s,ss["day"],propose)
elif page=="Reports": ui.reports(s,ss["day"],propose)
elif page=="Settings":
    settings(s,ss["day"],ss.get("timezone","Unknown"),propose,ss.get("user_key") or server_key,
             ss.get("model") or server_model)
    if ss.get("conversation_clear_requested"):
        queue(ss.pop("conversation_clear_requested"));st.rerun()
