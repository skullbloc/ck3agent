"""Which men-at-arms a ruler may recruit, by the game's files (1.21.2), from reads of the ruler himself.

The bridge asks the game's own check before it recruits. These rules are read first, from what the ruler's window shows, so
a refusal says which one, and what cannot be read refuses.

* the number: common/defines REGIMENT_MAA_CAP_BY_TIER by the ruler's highest title, one more for each known innovation
  with men_at_arms_cap. A dynasty's fifth warfare legacy adds one that is not read, so it is not counted.
* the type: common/men_at_arms_types can_recruit, and common/culture/innovations unlock_maa.
"""
from __future__ import annotations

from typing import Any, Optional

#: REGIMENT_MAA_CAP_BY_TIER by ruler_tier (0 no title, 1 baron, 2 count, 3 duke, 4 king, 5 emperor)
CAP_BY_TIER = (0, 1, 2, 3, 4, 5, 6)
CAP_INNOVATIONS = ("innovation_mustering_grounds", "innovation_house_soldiers", "innovation_men_at_arms",
                   "innovation_standing_armies")
#: The governments with no men_at_arms_cap of their own (common/governments): only for these is the number known
GOVERNMENTS = ("feudal", "tribal", "clan")
#: Open to every ruler of these governments
FREE_TYPES = ("light_footmen", "bowmen", "light_horsemen", "pikemen_unit")
#: type -> the innovation his culture must know
BY_INNOVATION = {
    "armored_footmen": "innovation_quilted_armor", "onager": "innovation_catapult",
    "armored_horsemen": "innovation_arched_saddle", "mangonel": "innovation_mangonel",
    "crossbowmen": "innovation_advanced_bowmaking", "trebuchet": "innovation_trebuchet",
    "landsknecht": "innovation_zweihanders", "goedendag": "innovation_adaptive_militia",
    "gendarme": "innovation_valets", "picchieri": "innovation_pike_columns", "praetorian": "innovation_legionnaires",
    "chasseur": "innovation_desert_tactics", "caballero": "innovation_caballeros", "hobelar": "innovation_hobbies",
    "schiltron": "innovation_rectilinear_schiltron", "paiks": "innovation_bamboo_bows",
    "sahel_horsemen": "innovation_sahel_horsemen", "sarawit": "innovation_sarawit",
    "shenbigong": "innovation_repeating_crossbow", "guanch_vaulter": "innovation_pole_vault",
    "camel_rider": "innovation_war_camels", "rocket_carts": "innovation_rocket_cart",
}
#: What can_recruit asks of these besides, and nothing here reads: the game's own check answers it when the recruit is sent
_HERITAGE = "that your culture's heritage is not Chinese, Korean, Japonic, Buyeo or Vietnamese"
_HEAVY = "that no tradition of your culture bans heavy regiments"
ALSO_ASKED = {"onager": _HERITAGE, "mangonel": _HERITAGE, "trebuchet": _HERITAGE,
              "armored_footmen": _HEAVY, "armored_horsemen": _HEAVY}
#: A type of neither list hangs on a tradition, a legacy, an accolade or another government, none of which is read here
NOT_READ = ("its unlock (a tradition of your culture, a dynasty legacy, an accolade or another government) is not read "
            "here, so it is not recruited")


def government_of(raw: Any) -> Optional[str]:
    g = str(raw or "").removesuffix("_government")
    return g or None


def cap(tier: Any, government: Any, known: Optional[set]) -> Optional[int]:
    """How many regiments the ruler may have, or None when a part of it did not read."""
    if government_of(government) not in GOVERNMENTS or known is None or not isinstance(tier, int) \
            or not 0 < tier < len(CAP_BY_TIER):
        return None
    return CAP_BY_TIER[tier] + sum(1 for i in CAP_INNOVATIONS if i in known)


def locked(maa_type: str, government: Any, known: Optional[set]) -> Optional[str]:
    """Why the ruler may not recruit this type, or None when he may."""
    g = government_of(government)
    if g is None:
        return "your government did not read"
    if g not in GOVERNMENTS:
        return f"what a {g} ruler may recruit is not read here"
    if maa_type in FREE_TYPES:
        return None
    need = BY_INNOVATION.get(maa_type)
    if need is None:
        return NOT_READ
    if known is None:
        return "your culture's innovations did not read"
    return None if need in known else f"your culture does not know {need}"
