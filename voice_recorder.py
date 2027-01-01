"""Local Streamlit microphone component and automatic voice entry."""
import base64
import binascii
from pathlib import Path

import streamlit.components.v1 as components

from agent import run_agent, transcribe_audio
from expense_tools import commit_action

_recorder = components.declare_component(
    "voice_recorder", path=str(Path(__file__).parent / "voice_recorder_ui")
)


def record_audio():
    return _recorder(key="home_microphone", default=None)


def transcribe_recording(payload):
    """Validate a WAV upload and return its transcript."""
    if not isinstance(payload, dict) or payload.get("mime") != "audio/wav":
        raise ValueError("Invalid recording. Please try again.")
    encoded = payload.get("audio", "")
    if not isinstance(encoded, str) or not encoded or len(encoded) > 4_000_000:
        raise ValueError("Recording is empty or too long.")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid recording. Please try again.") from exc
    if not audio.startswith(b"RIFF") or audio[8:12] != b"WAVE":
        raise ValueError("Invalid WAV recording.")
    return transcribe_audio(audio, "audio/wav")


def process_voice_command(db, payload):
    """Save new expenses or return read-only answers after recording ends."""
    transcript = transcribe_recording(payload)
    return process_text_command(db, transcript)


def process_text_command(db, text):
    transcript = text
    action = run_agent(db, text=transcript, voice_defaults=True)
    if action["kind"] == "clarify":
        return {"question": action["question"], "transcript": transcript}
    if action["kind"] == "result":
        return {"answer": action["data"], "transcript": transcript}
    if action["kind"] in ("delete_expense", "delete_expenses"):
        return {"pending_delete": action, "transcript": transcript}
    if action["kind"] in ("update_expense", "update_expenses"):
        return {"pending_update": action, "transcript": transcript}
    if action["kind"] != "add_expense":
        return {"question": "Voice can add expenses, answer questions, or propose a deletion.",
                "transcript": transcript}
    expense_id = commit_action(db, action)
    return {"id": expense_id, "data": action["data"], "transcript": transcript}

