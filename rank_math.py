"""
rank_math.py

Riot's ranked ladder isn't a single number — LP resets to 0 every time you
change division or tier, so "wins - losses" or the raw LP field alone can't
tell you your true net movement (e.g. Gold IV 90 LP -> Gold III 5 LP is a
gain, even though the LP field itself went down).

rank_value() flattens tier + division + LP into one comparable integer,
using the common convention of 100 points per division. Taking the
difference of two rank_value() calls gives the true LP delta across
promotions, demotions, and tier changes alike.
"""

from __future__ import annotations

from typing import Optional

# Tiers with sub-divisions (IV/III/II/I). Master and above are a single
# open-ended bracket with no divisions.
DIVIDED_TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND"]
APEX_TIERS = ["MASTER", "GRANDMASTER", "CHALLENGER"]

DIVISION_VALUE = {"IV": 0, "III": 1, "II": 2, "I": 3}
POINTS_PER_DIVISION = 100
POINTS_PER_TIER = len(DIVISION_VALUE) * POINTS_PER_DIVISION  # 400


def rank_value(tier: Optional[str], division: Optional[str], lp: Optional[int]) -> Optional[int]:
    """Returns a single comparable integer for a rank, or None if the
    player is unranked / provisional and there's nothing to compare yet."""
    if not tier or lp is None:
        return None

    tier = tier.upper()
    lp = int(lp)

    if tier in DIVIDED_TIERS:
        tier_idx = DIVIDED_TIERS.index(tier)
        div_val = DIVISION_VALUE.get((division or "").upper(), 0)
        return tier_idx * POINTS_PER_TIER + div_val * POINTS_PER_DIVISION + lp

    if tier in APEX_TIERS:
        # Master/GM/Challenger share one continuous LP axis above Diamond I.
        apex_base = len(DIVIDED_TIERS) * POINTS_PER_TIER
        return apex_base + lp

    return None


def format_rank(tier: Optional[str], division: Optional[str], lp: Optional[int]) -> str:
    if not tier:
        return "Unranked"
    tier = tier.upper()
    tier_label = tier.capitalize()
    if tier in APEX_TIERS:
        return f"{tier_label} \u00b7 {lp} LP"
    div = (division or "").upper()
    if div:
        return f"{tier_label} {div} \u00b7 {lp} LP"
    return f"{tier_label} \u00b7 {lp} LP"
