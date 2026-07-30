"""
storage.py

Persists tracker state to a plain JSON file. Writes are atomic (write to a
temp file, then os.replace) so a crash or power loss mid-write can't leave
a half-written, corrupted state file behind.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict

DEFAULT_STATE: Dict[str, Any] = {
    "meta": {
        "summoner_name": None,
        "summoner_level": None,
        "summoner_id": None,
    },
    "baseline": {
        "established": False,
        "tier": None,
        "division": None,
        "lp": None,
        "wins": None,
        "losses": None,
        "rank_value": None,
    },
    "current": {
        "tier": None,
        "division": None,
        "lp": None,
        "wins": None,
        "losses": None,
        "rank_value": None,
    },
    "totals": {
        "net_lp": 0,
        "wins": 0,
        "losses": 0,
        "seconds_played": 0,
    },
    "last_processed_game_id": None,
    "recent_games": [],
    "tracking_since": None,
}

MAX_RECENT_GAMES = 10


def load_state(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        state = json.loads(json.dumps(DEFAULT_STATE))  # deep copy
        state["tracking_since"] = datetime.now(timezone.utc).isoformat()
        save_state(path, state)
        return state
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        # Merge onto defaults in case the schema grew since this file was written.
        state = json.loads(json.dumps(DEFAULT_STATE))
        _deep_merge(state, loaded)
        return state
    except (json.JSONDecodeError, OSError):
        # Corrupt or unreadable — start fresh rather than crash the app.
        state = json.loads(json.dumps(DEFAULT_STATE))
        state["tracking_since"] = datetime.now(timezone.utc).isoformat()
        save_state(path, state)
        return state


def save_state(path: str, state: Dict[str, Any]) -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tracker-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _deep_merge(base: dict, overlay: dict) -> None:
    for key, value in overlay.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
