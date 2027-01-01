"""Streamlit bridge for the device-local IndexedDB component."""
from pathlib import Path
import streamlit.components.v1 as components

_component = components.declare_component(
    "device_storage", path=str(Path(__file__).resolve().parents[1] / "components" / "device_storage"))


def device_store(command=None, state=None, settings=False, reload_token="", clock_token="", revision=0):
    return _component(command=command, state=state if settings else None,
                      settings=settings, reload_token=reload_token, clock_token=clock_token,
                      revision=revision, key="device_storage", default=None)
