"""Tap-to-record microphone component with one-second silence detection."""
import base64
import binascii
from pathlib import Path

import streamlit.components.v1 as components

_recorder = components.declare_component(
    "conversation_microphone",
    path=str(Path(__file__).resolve().parents[1] / "components" / "voice_recorder"),
)


def record_turn(enabled=True, reply="", reply_token=""):
    return _recorder(enabled=enabled, reply=reply, reply_token=reply_token,
                     key="conversation_microphone", default=None)


def decode_turn(payload):
    if payload.get("mime") != "audio/wav":
        raise ValueError("Unsupported recording format.")
    encoded = payload.get("audio", "")
    if not isinstance(encoded, str) or not encoded or len(encoded) > 4_000_000:
        raise ValueError("Recording is empty or too long.")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Recording could not be read.") from exc
    if not audio.startswith(b"RIFF") or audio[8:12] != b"WAVE":
        raise ValueError("Invalid WAV recording.")
    return audio
