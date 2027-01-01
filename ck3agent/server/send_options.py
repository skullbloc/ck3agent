"""The options a send can name that move the recipient's answer, or what the send costs, and that the game's check is not told.

The bridge's check (query_interaction_check) puts an offer to the game as it stands with no option chosen; the send takes
`send_options`. So a refusal read from the check is a refusal of the plain offer, and is said to be one. The table is
read off common/character_interactions: the options of each order open here that its ai_accept, auto_accept or cost asks
for. An option that only adds a demand (what a released prisoner has to promise) moves no refusal and is not in it.
"""
from __future__ import annotations

from typing import Any

MOVES: dict[str, tuple] = {
    "arrange_marriage_interaction": ("matrilineal", "hook", "piety_cost_reduction", "influence_send_option", "herd_send_option"),
    "demand_conversion_interaction": ("hook", "influence_send_option"),
    "divorce_character_rel_head_interaction": ("divorce_hook", "divorce_justified", "donate_faith", "threaten_priest", "offer_pilgrimage"),
    "hof_ask_for_claim_interaction": ("claim_hook", "influence_send_option"),
    "hof_ask_for_gold_interaction": ("hook", "influence_send_option", "offer_pilgrimage"),
    "imprison_interaction": ("hook",),
    "negotiate_alliance_interaction": ("hook", "influence"),
    "offer_vassalization_interaction": ("low_obligations", "normal_obligations", "high_obligations", "religious_exemption",
                                        "religious_exemption_clan", "no_exemption_clan", "influence_send_option"),
    "ransom_interaction": ("extortionate_gold", "extortionate_current_gold", "gold", "current_gold", "favor",
                           "influence_send_option", "herd_send_option", "current_herd"),
    "revoke_title_interaction": ("hook",),
    "take_vows_interaction": ("hook", "demand", "simony_paid_vows"),
}
#: the check's refusals an option can move: his answer and the price
_MOVED = ("target_would_reject", "send_cost_unaffordable")


def plain_only(interaction: Any, chk: Any = None) -> str:
    """What to say beside a check of this order that said no: that it was asked without options, and which there are. "" when it
    has none that move the answer, or when `chk` (the check's row) is no such refusal."""
    names = MOVES.get(str(interaction or ""))
    if not names or (isinstance(chk, dict) and chk.get("refused_by") not in _MOVED
                     and not (chk.get("sendable") is True and chk.get("answer") == "no")):
        return ""
    return ("asked of the plain offer: send_options " + " / ".join(names) + " can change his answer or the price, the game takes "
            "each only when its own conditions hold, and no check here is told one; the send asks the game again")
