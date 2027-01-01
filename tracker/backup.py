"""Versioned JSON backups. API credentials never enter the State model."""
import json
from .models import State


def export_backup(state):
    validated = State.model_validate(state).model_dump(mode="json")
    return json.dumps(validated, indent=2, ensure_ascii=False)


def import_backup(content):
    raw = json.loads(content)
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise ValueError("Unsupported or missing backup version.")
    required = {"expenses", "categories", "columns", "budgets", "rules", "views", "preferences"}
    if not required <= raw.keys():
        raise ValueError("Backup is missing required sections.")
    return State.model_validate(raw).model_dump(mode="json")
