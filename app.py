"""
app.py

Entry point. Starts the background LCU-polling thread, then serves:
  GET /            the web UI
  GET /api/stats   current snapshot as JSON, polled by the page

Run with: python app.py
Then open http://127.0.0.1:5000
"""

from __future__ import annotations

import os
import threading
from urllib.parse import quote

import requests
from flask import Flask, Response, jsonify, render_template, request

import presence
import storage
import tracker
from lcu_client import LcuClient
from rank_math import format_rank

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(APP_DIR, "data", "tracker.json")

HOST = os.environ.get("LP_TRACKER_HOST", "127.0.0.1")
PORT = int(os.environ.get("LP_TRACKER_PORT", "5000"))

app = Flask(__name__)

_lock = threading.Lock()
_state = storage.load_state(STATE_PATH)
_runtime = {"connected": False}
_client = LcuClient()


def _start_background_thread() -> None:
    thread = threading.Thread(
        target=tracker.run_forever,
        args=(_client, _state, _runtime, _lock, STATE_PATH),
        daemon=True,
    )
    thread.start()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/stats")
def api_stats():
    with _lock:
        connected = _runtime["connected"]
        meta = dict(_state["meta"])
        current = dict(_state["current"])
        totals = dict(_state["totals"])
        recent_games = list(_state["recent_games"])
        tracking_since = _state["tracking_since"]
        rank_established = _state["baseline"]["established"]

    wins, losses = totals["wins"], totals["losses"]
    total_games = wins + losses
    win_rate = round((wins / total_games) * 100, 1) if total_games else None

    seconds_played = totals["seconds_played"]

    rank_display = (
        format_rank(current["tier"], current["division"], current["lp"])
        if rank_established
        else "Unranked"
    )

    return jsonify({
        "connected": connected,
        "summoner_name": meta["summoner_name"],
        "summoner_level": meta["summoner_level"],
        "rank_established": rank_established,
        "rank_display": rank_display,
        "net_lp": totals["net_lp"],
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "seconds_played": seconds_played,
        "hours_played": round(seconds_played / 3600, 1),
        "tracking_since": tracking_since,
        "recent_games": recent_games,
    })


@app.route("/api/presence", methods=["GET"])
def api_get_presence():
    with _lock:
        if not _runtime["connected"]:
            return jsonify({"connected": False})
        try:
            data = presence.get_presence(_client)
        except requests.RequestException:
            return jsonify({"connected": False, "error": "Could not reach the League client."})
    return jsonify({"connected": True, **data})


@app.route("/api/presence", methods=["POST"])
def api_set_presence():
    body = request.get_json(silent=True) or {}
    availability = body.get("availability")
    status_message = body.get("status_message")

    with _lock:
        if not _runtime["connected"]:
            return jsonify({"error": "Not connected to the League client."}), 409
        try:
            data = presence.set_presence(_client, availability=availability, status_message=status_message)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except requests.RequestException:
            return jsonify({
                "error": "The client rejected that request. This feature relies on an "
                         "undocumented endpoint that Riot can change without notice.",
            }), 502
    return jsonify({"connected": True, **data})


@app.route("/api/skins")
def api_skins():
    with _lock:
        if not _runtime["connected"]:
            return jsonify({"connected": False, "skins": []})
        summoner_id = _state["meta"].get("summoner_id")
        if not summoner_id:
            return jsonify({"connected": True, "skins": [], "error": "Still identifying your summoner \u2014 try again shortly."})
        try:
            skins = presence.list_owned_skins(_client, summoner_id)
            current_bg = presence.get_current_background_skin_id(_client)
        except requests.RequestException:
            return jsonify({
                "connected": True,
                "skins": [],
                "error": "Couldn't load your skin inventory \u2014 this uses an undocumented "
                         "client endpoint that may have changed.",
            })

    for skin in skins:
        skin["tile_url"] = (
            "/api/asset?path=" + quote(skin["tile_path"], safe="")
            if skin.get("tile_path") else None
        )

    return jsonify({"connected": True, "skins": skins, "current_background_skin_id": current_bg})


@app.route("/api/background", methods=["POST"])
def api_set_background():
    body = request.get_json(silent=True) or {}
    skin_id = body.get("skin_id")
    if not isinstance(skin_id, int):
        return jsonify({"error": "skin_id must be an integer."}), 400

    with _lock:
        if not _runtime["connected"]:
            return jsonify({"error": "Not connected to the League client."}), 409
        try:
            presence.set_background_skin(_client, skin_id)
        except requests.RequestException:
            return jsonify({"error": "The client rejected that request."}), 502

    return jsonify({"ok": True, "skin_id": skin_id})


@app.route("/api/asset")
def api_asset():
    path = request.args.get("path", "")
    # Only ever proxy plugin asset paths, never arbitrary LCU endpoints.
    if not path.startswith("/") or "/assets/" not in path:
        return Response(status=400)

    with _lock:
        if not _runtime["connected"]:
            return Response(status=503)
        try:
            content, content_type = _client.get_binary(path)
        except requests.RequestException:
            return Response(status=502)

    return Response(content, mimetype=content_type)


_start_background_thread()

if __name__ == "__main__":
    # use_reloader=False is deliberate: Flask's reloader would otherwise
    # import this module twice and spin up two background polling threads.
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
