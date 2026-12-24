"""EN event names, shared by the generators that list events
(build_pack_values.py, build_farming_stages.py).

Hand-written names are in data/event_names.yaml, for events EN game data
doesn't have yet.
"""
import re
from pathlib import Path

import yaml

EVENT_NAMES = Path(__file__).resolve().parent.parent / "data/event_names.yaml"
# Files whose changes can change a name: add these to a generator's inputs.
EVENT_NAME_INPUTS = [EVENT_NAMES, Path(__file__).resolve()]
RERUN_RE = re.compile(r"^(act\w+?)sre$")


def load_event_names() -> dict:
    with EVENT_NAMES.open(encoding="utf-8") as f:
        return {str(k): v for k, v in (yaml.safe_load(f) or {}).items()}


def original_id(event_id: str | None) -> str | None:
    """The event a rerun repeats: act47sre -> act47side. None if not a rerun."""
    m = RERUN_RE.match(event_id or "")
    return f"{m.group(1)}side" if m else None


def event_name(event_id: str | None, cn_name: str | None, en_names: dict, manual: dict) -> tuple:
    """(name, source) of an event. en_names: {event id: name in EN game data}.
    source: en (game data) | yaml (event_names.yaml) | rerun (the original's
    name + " - Rerun") | cn (none known)."""
    if en_names.get(event_id):
        return en_names[event_id], "en"
    if manual.get(event_id):
        return manual[event_id], "yaml"
    original = original_id(event_id)
    name = en_names.get(original) or manual.get(original)
    if name:
        return f"{name} - Rerun", "rerun"
    return cn_name, "cn"
