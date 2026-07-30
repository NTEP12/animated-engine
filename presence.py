"""
presence.py

Two features layered on top of the LCU, neither of which Riot documents
officially, so both are wrapped defensively and are expected to be the
first thing to break after a client patch:

  1. Chat presence — appear online/away/dnd/offline to friends, and set a
     custom status message. Backed by GET/PUT /lol-chat/v1/me.
  2. Profile background — set your client profile's background splash art
     to any skin you own. Backed by GET /lol-champions/v1/inventories/
     {summonerId}/skins-minimal (to list what you own) and POST
     /lol-summoner/v1/current-summoner/summoner-profile (to set it).
"""

from __future__ import annotations

from typing import Optional

from lcu_client import LcuClient

# Increasingly permissive, per community documentation of the client's own
# chat modes: offline hides you entirely, "chat" is normal online.
AVAILABILITY_VALUES = {"chat", "away", "dnd", "offline", "mobile"}


def get_presence(client: LcuClient) -> dict:
    data = client.get("/lol-chat/v1/me") or {}
    return {
        "availability": data.get("availability"),
        "status_message": data.get("statusMessage", ""),
    }


def set_presence(client: LcuClient, availability: Optional[str] = None,
                  status_message: Optional[str] = None) -> dict:
    body = {}
    if availability is not None:
        if availability not in AVAILABILITY_VALUES:
            raise ValueError(f"Unknown availability value: {availability!r}")
        body["availability"] = availability
    if status_message is not None:
        body["statusMessage"] = status_message[:60]  # client truncates around here anyway
    if not body:
        raise ValueError("Nothing to update")
    client.put("/lol-chat/v1/me", json_body=body)
    return get_presence(client)


def list_owned_skins(client: LcuClient, summoner_id: int) -> list:
    data = client.get(f"/lol-champions/v1/inventories/{summoner_id}/skins-minimal") or []
    owned = []
    for skin in data:
        ownership = skin.get("ownership") or {}
        if not ownership.get("owned"):
            continue
        owned.append({
            "id": skin.get("id"),
            "name": skin.get("name"),
            "champion_id": skin.get("championId"),
            "tile_path": skin.get("tilePath"),
        })
    return owned


def get_current_background_skin_id(client: LcuClient) -> Optional[int]:
    data = client.get("/lol-summoner/v1/current-summoner/summoner-profile") or {}
    return data.get("backgroundSkinId")


def set_background_skin(client: LcuClient, skin_id: int) -> None:
    client.post(
        "/lol-summoner/v1/current-summoner/summoner-profile",
        json_body={"key": "backgroundSkinId", "value": skin_id},
    )
