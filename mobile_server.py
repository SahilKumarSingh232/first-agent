"""Mobile PWA backend. Run locally with uvicorn mobile_server:app."""
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from time import monotonic
import secrets

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import DEFAULT_CURRENCY
from database import Database
from expense_tools import prepare_action, commit_action
from models import CATEGORIES, CURRENCIES, ExpenseInput
from voice_recorder import process_voice_command, transcribe_recording
from agent import run_agent

db = Database()
lock = Lock()
pending = {}
completed = OrderedDict()


class Recording(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    mime: str
    audio: str = Field(max_length=4_000_000)


class DeleteRequest(BaseModel):
    expense_ids: list[int] = Field(min_length=1, max_length=50)


class Confirmation(BaseModel):
    token: str


class ExpenseEdit(BaseModel):
    description: str
    amount: str
    currency: str
    category: str
    date: str

class TextCommand(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@asynccontextmanager
async def lifespan(app):
    db.initialize()
    yield


app = FastAPI(title="Spend Studio Mobile", lifespan=lifespan)


def preview_delete(action):
    token = secrets.token_urlsafe(24)
    now = monotonic()
    for key, (created, _) in list(pending.items()):
        if now - created > 600:
            pending.pop(key, None)
    pending[token] = (now, action)
    records = action["data"] if action["kind"] == "delete_expenses" else [action["data"]]
    return {"type": "delete_preview", "token": token, "records": records}


@app.get("/api/config")
def config():
    return {"currencies": CURRENCIES, "categories": CATEGORIES, "default_currency": DEFAULT_CURRENCY}


@app.get("/api/expenses")
def expenses():
    return db.list_expenses()


@app.post("/api/interpret")
def interpret(recording: Recording):
    """Return an intent without reading or writing the phone's expense records."""
    try:
        transcript = transcribe_recording(recording.model_dump())
        action = run_agent(None, text=transcript, voice_defaults=True, interpret_only=True)
        return {"action": action, "transcript": transcript}
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/interpret-text")
def interpret_text(command: TextCommand):
    try:
        action = run_agent(None, text=command.text, voice_defaults=True, interpret_only=True)
        return {"action": action, "transcript": command.text}
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/voice")
def voice(recording: Recording):
    # A repeated request ID returns the same result instead of saving twice.
    with lock:
        if recording.id in completed:
            return completed[recording.id]
        try:
            result = process_voice_command(db, recording.model_dump())
            if "pending_delete" in result:
                result["pending_delete"] = preview_delete(result["pending_delete"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        completed[recording.id] = result
        if len(completed) > 100:
            completed.popitem(last=False)
        return result


@app.post("/api/delete/preview")
def delete_preview(request: DeleteRequest):
    with lock:
        try:
            action = prepare_action(db, "delete_expense", {"expense_ids": request.expense_ids})
            return preview_delete(action)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.post("/api/delete/confirm")
def delete_confirm(request: Confirmation):
    with lock:
        entry = pending.get(request.token)
        if not entry or monotonic() - entry[0] > 600:
            pending.pop(request.token, None)
            raise HTTPException(400, "This preview expired. Request deletion again.")
        try:
            commit_action(db, entry[1])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        pending.pop(request.token, None)
        return {"deleted": True}


@app.put("/api/expenses/{expense_id}")
def edit_expense(expense_id: int, request: ExpenseEdit):
    try:
        db.update_expense(expense_id, ExpenseInput(**request.model_dump()))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"updated": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "mobile", html=True), name="mobile")

