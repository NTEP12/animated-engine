"""
tracker.py

The background loop. Polls the LCU for the client's gameflow phase; when a
game is detected to have just ended, it looks up the completed match to
add its duration to total hours played, and — if it was a Ranked Solo/Duo
game — re-checks ranked stats to work out the LP/win/loss delta.

All state mutation happens under `lock` so /api/stats (read from the Flask
request thread) never sees a half-updated snapshot.
"""

from __future__ import annotations

import time
import threading
from datetime import datetime, timezone
from typing import Optional

import requests

from lcu_client import LcuClient
from rank_math import rank_value, format_rank
import storage

POLL_INTERVAL_SECONDS = 10
RECONNECT_INTERVAL_SECONDS = 5

RANKED_SOLO_QUEUE_TYPE = "RANKED_SOLO_5x5"
RANKED_SOLO_QUEUE_ID = 420

IN_GAME_PHASES = {"GameStart", "InProgress", "Reconnect", "WaitingForStats", "PreEndOfGame", "EndOfGame"}
POST_GAME_RESET_PHASES = {"None", "Lobby", "Matchmaking", "ChampSelect", "ReadyCheck", "CheckedIntoTournament"}

MAX_RECENT_GAMES = 10


def _extract_solo_entry(stats: Optional[dict]) -> Optional[dict]:
    """Handles both LCU response shapes seen across client versions."""
    if not stats:
        return None

    queue_map = stats.get("queueMap")
    entry = None
    if isinstance(queue_map, dict) and RANKED_SOLO_QUEUE_TYPE in queue_map:
        entry = queue_map[RANKED_SOLO_QUEUE_TYPE]
    else:
        for item in stats.get("queues", []) or []:
            if item.get("queueType") == RANKED_SOLO_QUEUE_TYPE:
                entry = item
                break

    if not entry or not entry.get("tier"):
        return None  # unranked / still in placements — nothing to compare yet

    return {
        "tier": entry.get("tier"),
        "division": entry.get("division"),
        "lp": entry.get("leaguePoints", 0),
        "wins": entry.get("wins", 0),
        "losses": entry.get("losses", 0),
    }


def _get_most_recent_match(client: LcuClient) -> Optional[dict]:
    data = client.get(
        "/lol-match-history/v1/products/lol/current-summoner/matches",
        params={"begIndex": 0, "endIndex": 0},
    )
    if not data:
        return None
    games = ((data.get("games") or {}).get("games")) or []
    return games[0] if games else None


def _refresh_summoner(client: LcuClient, state: dict) -> None:
    data = client.get("/lol-summoner/v1/current-summoner")
    if not data:
        return
    name = data.get("gameName") or data.get("displayName") or data.get("internalName")
    tag = data.get("tagLine")
    state["meta"]["summoner_name"] = f"{name}#{tag}" if (name and tag) else name
    state["meta"]["summoner_level"] = data.get("summonerLevel")
    state["meta"]["summoner_id"] = data.get("summonerId")


def _sync_ranked_stats(client: LcuClient, state: dict) -> Optional[dict]:
    """Pulls live Solo/Duo ranked stats and reconciles them against the
    last known snapshot. Handles three cases:
      - No rank yet (still in placements): does nothing.
      - First time we've ever seen a real rank: sets it as the baseline.
      - Otherwise: applies the delta (LP, wins, losses) to the running
        totals — this naturally also catches any games that finished
        while the tracker wasn't running, since it's comparing against
        whatever was last persisted to disk.
    Returns a dict describing the delta if anything changed, else None.
    """
    stats = client.get("/lol-ranked/v1/current-ranked-stats")
    entry = _extract_solo_entry(stats)
    if entry is None:
        return None

    new_value = rank_value(entry["tier"], entry["division"], entry["lp"])
    prev = state["current"]

    if prev["rank_value"] is None:
        snapshot = {
            "tier": entry["tier"],
            "division": entry["division"],
            "lp": entry["lp"],
            "wins": entry["wins"],
            "losses": entry["losses"],
            "rank_value": new_value,
        }
        state["baseline"] = {**snapshot, "established": True}
        state["current"] = snapshot
        return None

    lp_delta = new_value - prev["rank_value"]
    win_diff = entry["wins"] - prev["wins"]
    loss_diff = entry["losses"] - prev["losses"]

    state["current"] = {
        "tier": entry["tier"],
        "division": entry["division"],
        "lp": entry["lp"],
        "wins": entry["wins"],
        "losses": entry["losses"],
        "rank_value": new_value,
    }

    if lp_delta == 0 and win_diff == 0 and loss_diff == 0:
        return None  # nothing moved (e.g. a remake — Riot's own record excludes those)

    state["totals"]["net_lp"] += lp_delta
    state["totals"]["wins"] += max(win_diff, 0)
    state["totals"]["losses"] += max(loss_diff, 0)

    return {
        "lp_delta": lp_delta,
        "win_diff": win_diff,
        "loss_diff": loss_diff,
        "rank_after": format_rank(entry["tier"], entry["division"], entry["lp"]),
    }


def _process_completed_game(client: LcuClient, state: dict) -> None:
    game = _get_most_recent_match(client)
    if not game:
        return

    game_id = game.get("gameId")
    if game_id is None or game_id == state["last_processed_game_id"]:
        return  # already accounted for, or match history hasn't caught up yet

    duration = int(game.get("gameDuration") or 0)
    queue_id = game.get("queueId")

    state["totals"]["seconds_played"] += duration
    state["last_processed_game_id"] = game_id

    if queue_id == RANKED_SOLO_QUEUE_ID:
        result = _sync_ranked_stats(client, state)
        if result and (result["win_diff"] + result["loss_diff"] == 1):
            label = "win" if result["win_diff"] == 1 else "loss"
            state["recent_games"].insert(0, {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "result": label,
                "lp_delta": result["lp_delta"],
                "rank_after": result["rank_after"],
                "duration_seconds": duration,
            })
            state["recent_games"] = state["recent_games"][:MAX_RECENT_GAMES]


def run_forever(client: LcuClient, state: dict, runtime: dict, lock: threading.Lock, state_path: str) -> None:
    """Entry point for the background thread. Never returns."""
    previous_phase: Optional[str] = None
    was_connected = False

    while True:
        try:
            if not client.connected:
                if not client.connect():
                    with lock:
                        runtime["connected"] = False
                    time.sleep(RECONNECT_INTERVAL_SECONDS)
                    continue
            phase = client.get("/lol-gameflow/v1/gameflow-phase")
        except requests.RequestException:
            client.drop()
            with lock:
                runtime["connected"] = False
            was_connected = False
            previous_phase = None
            time.sleep(RECONNECT_INTERVAL_SECONDS)
            continue

        with lock:
            runtime["connected"] = True

            try:
                if state["meta"]["summoner_name"] is None:
                    _refresh_summoner(client, state)
            except requests.RequestException:
                pass

            if not was_connected or not state["baseline"]["established"]:
                # Freshly (re)connected, or no baseline yet — sync now so any
                # drift from while we were offline gets reconciled.
                try:
                    _sync_ranked_stats(client, state)
                except requests.RequestException:
                    pass

            if previous_phase in IN_GAME_PHASES and phase in POST_GAME_RESET_PHASES:
                try:
                    _process_completed_game(client, state)
                except requests.RequestException:
                    pass

            storage.save_state(state_path, state)

        was_connected = True
        previous_phase = phase
        time.sleep(POLL_INTERVAL_SECONDS)
