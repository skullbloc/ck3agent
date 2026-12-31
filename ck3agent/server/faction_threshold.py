"""What power a faction needs before its demand, by the game's own rule for its type.

No import of the toolkit's other modules: the benchmark's wake check loads this file too, so the news, the faction reads
and the wake answer by one rule.

The game's files (common/factions/*.txt, power_threshold and discontent_progress; common/scripted_modifiers/
00_faction_modifiers.txt, dynamic_power_threshold_scripted_modifier and common_discontent_progress_modifier;
common/script_values/00_faction_values.txt):

* a peasant or nomad faction needs no power: its threshold is 0 and its discontent rises every month;
* any other has a base of 80, and 20 more while its target holds the perk Hard Rule; for each of three other faction types
  that stands against the same ruler it is lower: by 20 when one of that type is at war, by 10 when one is at or over its
  own threshold, else by 5, all three never by more than 70;
* a civic autonomy faction (burghers of a county) needs 25 and the people's faction of a republic's capital 50, whoever else
  stands against the ruler; what a month does to their discontent hangs on the county's opinion, control and more, unread here;
* a month changes its discontent by +3, and by up to 10 more the further its power is over the threshold; under it by -3.
  Events can change it besides.

The factions window gives a player the threshold itself (FACTIONS_WINDOW_POWER_THRESHOLD_TT) and the monthly change
(FACTIONS_WINDOW_DISCONTENT_PROGRESS_TT). A bridge that sends the game's own number (`power_threshold`, worked out by the game
once a month beside the power) is believed; without it the threshold is worked out here from the factions read, as the range
it can lie in where something is not read.
"""
from __future__ import annotations

import math
from typing import Any, Optional

BASE = 80
HARD_RULE_PERK = "hard_rule_perk"
HARD_RULE_ADDS = 20
AT_WAR, OVER_ITS_OWN, PRESENT, MOST_OFF = 20, 10, 5, 70
#: type -> the discontent it gains every month whatever its power; the game can add to it for some rulers
NO_POWER_NEEDED = {"peasant_faction": 2, "escalated_peasant_faction": 2, "nomadic_faction": 5}
_C, _I, _L, _P = "claimant_faction", "independence_faction", "liberty_faction", "populist_faction"
#: type -> the three other types that lower its threshold
LOWERED_BY = {_I: (_C, _L, _P), _L: (_C, _I, _P), _C: (_L, _I, _P), _P: (_C, _I, _L),
              "nation_fracturing_faction": (_C, _L, _P), "replace_ceremonial_regent_faction": (_C, _I, _P),
              "restore_ceremonial_liege_faction": (_C, _I, _P), "ceremonial_claimant_faction": (_L, _I, _P),
              "imperial_policy_faction": (_C, _I, _L)}
#: type -> the power it needs, which nothing moves; their monthly change is not settled by what is read here
OWN_BASE = {"burgher_autonomy_faction": 25, "republic_popular_faction": 50}
BASE_PROGRESS = 3
EXTRA_FACTOR = 4
EXTRA_MAX = 10
#: the types whose discontent the game can raise by more than the rule above (a realm whose vassals may be attacked, a
#: dynastic cycle in unrest): their monthly change is told as the least it is
MORE_A_MONTH = frozenset(("peasant_faction", "escalated_peasant_faction", "populist_faction"))


def _n(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def power_of(f: Any) -> Optional[float]:
    for k in ("power_ratio", "power_pct_of_liege"):
        if isinstance(f, dict) and _n(f.get(k)):
            return float(f[k])
    return None


def told(f: Any) -> bool:
    """Does the row carry the game's number? A 0 on a type whose threshold is never 0 is a faction the game has not yet
    worked out, not one that needs no power."""
    return isinstance(f, dict) and _n(f.get("power_threshold")) and not (
        f["power_threshold"] <= 0 and (f.get("type") in LOWERED_BY or f.get("type") in OWN_BASE))


def threshold(f: Any) -> tuple:
    """(least, most) of the power this faction needs, from its own row: the game's number or the range `mark` wrote. A row
    without either gives the widest range its type allows."""
    f = f if isinstance(f, dict) else {}
    t = f.get("power_threshold")
    if told(f):
        return float(t), float(t)
    if isinstance(t, (list, tuple)) and len(t) == 2 and all(_n(x) for x in t):
        return float(t[0]), float(t[1])
    if f.get("type") in NO_POWER_NEEDED:
        return 0.0, 0.0
    if f.get("type") in OWN_BASE:
        return (float(OWN_BASE[f["type"]]),) * 2
    return float(BASE - MOST_OFF), float(BASE + HARD_RULE_ADDS)


def over(f: Any) -> Optional[bool]:
    """Has the faction the power its demand needs; None when a read or the threshold does not settle it."""
    p, (lo, hi) = power_of(f), threshold(f)
    if hi <= 0:
        return True
    if p is None:
        return None
    return True if p >= hi else False if p < lo else None


def mark(reply: Any, hard_rule: Optional[bool] = None) -> Any:
    """The faction reply with `power_threshold` on every row: a number, or [least, most] where it is not settled.
    `hard_rule`: whether the factions' target holds the perk; None when that was not read."""
    rows = reply.get("factions") if isinstance(reply, dict) else None
    if not isinstance(rows, list):
        return reply
    rows = [{k: v for k, v in f.items() if k != "power_threshold" or told(f) or not _n(v)} if isinstance(f, dict) else f
            for f in rows]
    live = [f for f in rows if isinstance(f, dict)]
    typed = all(isinstance(f.get("type"), str) and f["type"] != "unknown" for f in live)
    todo = [f for f in live if "power_threshold" not in f and f.get("type") in LOWERED_BY and typed]
    for f in live:
        if "power_threshold" not in f and f.get("type") in NO_POWER_NEEDED:
            f["power_threshold"] = 0
        elif "power_threshold" not in f and f.get("type") in OWN_BASE:
            f["power_threshold"] = OWN_BASE[f["type"]]
    perk = (0, HARD_RULE_ADDS) if hard_rule is None else ((HARD_RULE_ADDS,) * 2 if hard_rule else (0, 0))

    def off(kind: str) -> tuple:
        """(least, most) taken off for the factions of one type."""
        of = [f for f in live if f.get("type") == kind]
        if any(f.get("at_war") for f in of):
            return AT_WAR, AT_WAR
        if not of:
            return 0, 0
        said = [over(f) for f in of]
        return (OVER_ITS_OWN if True in said else PRESENT), (OVER_ITS_OWN if True in said or None in said else PRESENT)
    for _ in range(len(todo) + 2):                     # each depends on whether the others are over theirs: until it settles
        new = []
        for f in todo:
            o = [off(k) for k in LOWERED_BY[f["type"]]]
            new.append([BASE + perk[0] - min(MOST_OFF, sum(x[1] for x in o)),
                        BASE + perk[1] - min(MOST_OFF, sum(x[0] for x in o))])
        if [f.get("power_threshold") for f in todo] == new:
            break
        for f, r in zip(todo, new):
            f["power_threshold"] = r
    for f in todo:
        a, b = f["power_threshold"]
        if a == b:
            f["power_threshold"] = a
    return {**reply, "factions": rows}


def asks_perk(reply: Any) -> bool:
    """Does the perk of the factions' target move any threshold here (else it need not be read)?"""
    rows = reply.get("factions") if isinstance(reply, dict) else None
    return any(isinstance(f, dict) and not told(f) and f.get("type") not in NO_POWER_NEEDED and f.get("type") not in OWN_BASE
               for f in rows or []) if isinstance(rows, list) else False


def holds_hard_rule(lifestyle: Any) -> Optional[bool]:
    """From a query_lifestyle reply; None when its perks did not read."""
    perks = lifestyle.get("perks") if isinstance(lifestyle, dict) and not lifestyle.get("error") else None
    if not isinstance(perks, list):
        return None
    return HARD_RULE_PERK in [p.get("perk") or p.get("name") if isinstance(p, dict) else p for p in perks]


def per_month(f: Any) -> Optional[float]:
    """The month's change of its discontent by the rule (for MORE_A_MONTH the least); None when it is not settled."""
    kind = f.get("type") if isinstance(f, dict) else None
    if kind in NO_POWER_NEEDED:
        return float(NO_POWER_NEEDED[kind])
    if kind in OWN_BASE:
        return None
    p, (lo, hi) = power_of(f), threshold(f)
    if p is None:
        return None

    def at(t: float) -> float:
        if p < t:
            return float(-BASE_PROGRESS)
        return float(BASE_PROGRESS + min(EXTRA_MAX, math.floor(BASE_PROGRESS * EXTRA_FACTOR * (p - t) / t + 0.5)))
    a, b = at(lo), at(hi)
    return a if a == b else None


def rate_word(f: Any) -> str:
    """The month's change of its discontent in words, "" when it is not settled."""
    m = per_month(f)
    if m is None:
        return ""
    return f"{'at least ' if f.get('type') in MORE_A_MONTH else ''}{m:+g} a month"


def needs_word(f: Any) -> str:
    """The power its demand needs, in words."""
    lo, hi = threshold(f)
    if hi <= 0:
        return "none: a faction of this type can demand whatever its power"
    if lo == hi:
        return f"{lo:g}"
    return f"between {lo:g} and {hi:g}: what would settle it did not read here"


#: beside every threshold that is worked out: what a player reads of it
THRESHOLD_BASIS = ("the power its demand needs: 80 for most types, 20 more while your ruler holds the perk Hard Rule, less for "
                   "other factions against him, more so when they are strong or at war; "
                   "25 for a civic autonomy faction, 50 for a capital uprising, none for peasants and nomads")
