"""inspect(subject="threats"): the neighbours who could threaten you.

PLAYER PARITY: the game's live casus-belli check run with a neighbour as the attacker (what HIS
declare-war screen would show) is not a player's to see, so it is not asked. Each row carries what a
player reads off the character and title windows: his strength against yours, his claims on titles
you hold (query_claims of him), whether he is at war with you, and whether he is of a higher rank than
you. `grounds` names them. For a higher rank the row adds his limit in counties for forced vassalage
and the condition of that war that is not read here (FORCED_NEEDS): the seat never hears that he can.
A player sees the innovations of any culture: its name on a ruler's window opens the culture's own window
(gui/window_character.gui, gui/shared/cooltip.gui OpenGameViewData 'culture_window'), whose innovations tab stands for
every culture and shows each innovation as known or not (gui/window_culture.gui CultureInnovation.IsActive).

Candidates: the top lieges of the counties within two map steps of yours (query_map_graph over your
held counties, land and sea crossings of the baked map), strongest first, at most MAX_ATTACKERS.
Not covered, and said in every reply: realms farther than that, your own liege and vassals' internal
wars, the casus belli he holds other than claims (not shown to a player), and whether his AI wants the
war.

vassalization_cb (common/casus_belli_types/00_vassalization.txt:10-92): the attacker needs one of the
perk Forced Vassalage, a struggle phase that allows it, or a conqueror's bonuses; his primary title must
be of a higher rank than yours (an emperor's above a king's too); and your realm must hold at most
vassalization_size_limit counties, 4 + 3 for each of casus_belli, chronicle_writing, divine_right and
rightful_ownership his culture knows (script_values/00_war_values.txt:680-720).
"""
from __future__ import annotations

from typing import Any, Optional

import partition_forecast as _pf

MAX_ATTACKERS = 8
HOPS = 2
#: the same in a neighbour's row
FORCED_UNREAD = "not known: his perk, struggle phase or conqueror's bonuses are not read here"
#: the vassalization war shut by rank or size; the other war that takes a vassal has no such limit (00_subjugation.txt)
FORCED_CLOSED = "not by the vassalization casus belli (closed_by); a subjugation war is not judged here"
#: the ground of a neighbour of a higher rank: he may offer vassalage; whether he may force it is not read
HIGHER_RANK = "higher_rank"
NOT_COVERED = ("realms farther than two map steps from your counties that have not yet attacked you; your "
               "liege's and vassals' internal wars; casus belli other than his claims (a player does not see "
               "another ruler's casus belli); whether his AI wants the war")
VASSALIZATION_CB = "vassalization_cb"
#: what decides whether a ruler has that casus belli at all (its allowed_for_character), read for no neighbour
FORCED_NEEDS = ("he also needs the perk Forced Vassalage, a struggle phase that allows it, or a conqueror's "
                "bonuses: not read here, so whether he can is not known")

#: actor id -> {neighbour id: [grounds]} at the last threats read (news)
_LAST: dict = {}
#: (William of England attacked Munster 1079.11 from beyond two map steps and was named
#: in attackers_new only at 1081.07, after his Irish vassals brought his realm into the ring): actor id -> the
#: leaders who have led a war against him, seen in any read here; they stay candidates however far they are
_ATTACKED_BY: dict = {}


def reset() -> None:
    _LAST.clear()
    _ATTACKED_BY.clear()


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _i(v) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


async def candidates(gw, me: int) -> tuple[list, Optional[str], list]:
    """(attacker ids strongest first, why unread or None, my county keys)."""
    import map_view as _mv
    hier = _d(await gw.read("query_title_hierarchy", {"character_id": me}))
    mine = sorted({t.get("key") for t in hier.get("held_titles") or []
                   if isinstance(t, dict) and _i(t.get("tier")) == 2 and t.get("key")})
    if not mine:
        return [], "your held counties were not read (query_title_hierarchy)", []
    reads = [_d(await gw.read("query_map_graph", {"character_id": me, "scope": "explicit", "counties": part,
                                                  "hops": HOPS, "max_nodes": 200})) for part in _mv.county_chunks(mine)]
    graph = _mv.merge_graphs([_mv.parse_graph(g["text"]) for g in reads if g.get("text")])
    g = next((g for g in reads if not g.get("text")), {})
    if not graph or g:
        return [], ("the bridge's map graph did not answer"
                    + (f" ({g.get('error')})" if g.get("error") else "") + ": no neighbour is enumerated"), mine
    holders = sorted({n["holder"] for k, n in graph.items() if k not in mine and _i(n.get("holder"))})
    chars = await gw.read_many([("query_character", {"character_id": h}) for h in holders]) if holders else []
    tops = sorted({(_i(_d(c).get("top_liege_id")) or h) for h, c in zip(holders, chars) if _d(c)} - {me})
    return sorted(set(tops) | await attacked_by(gw, me)), None, mine


async def attacked_by(gw, me: int, now_only: bool = False) -> set:
    """The leaders of the wars against `me` now (get_active_wars: the attacker of a war he
    defends), with every one seen before in this server (now_only: only the wars now); never `me`."""
    w = _d(await gw.read("get_active_wars", {"character_id": me}))
    seen = _ATTACKED_BY.setdefault(me, set())
    now = set()
    for x in w.get("wars") or []:
        if isinstance(x, dict) and _i(x.get("attacker_id")) and _i(x.get("attacker_id")) != me \
                and not x.get("is_attacker"):
            seen.add(_i(x.get("attacker_id")))
            now.add(_i(x.get("attacker_id")))
    return (now if now_only else set(seen)) - {me}


async def read(gw, me: int) -> dict:
    """The threats result (no envelope): {attackers: [...], vassalization: {...}, not_covered, unread?}."""
    tops, why, mine = await candidates(gw, me)
    me_realm = _d(await gw.read("query_realm", {"character_id": me}))
    me_chr = _d(await gw.read("query_character", {"character_id": me}))
    my_str = _i(me_realm.get("military_strength")) or _i(me_chr.get("military_strength"))
    my_tier = _i(me_chr.get("ruler_tier")) or _i(me_realm.get("ruler_tier"))
    my_counties = _i(me_realm.get("realm_total_counties"))
    out: dict[str, Any] = {"you": {"id": me, "tier": my_tier, "strength": my_str,
                                   "counties_in_realm": my_counties, "held_counties": len(mine)},
                           "not_covered": NOT_COVERED}
    if why:
        out["unread"] = why
    # each ruler's strength from his own character read (query_character military_strength, the read observe's
    # realms line and the map digest take it from too)
    chars = await gw.read_many([("query_character", {"character_id": t}) for t in tops]) if tops else []
    by_id = {t: _d(c) for t, c in zip(tops, chars)}
    strengths: dict = {t: _i(c.get("military_strength")) for t, c in by_id.items()}
    ranked = sorted(tops, key=lambda t: -(strengths.get(t) or 0))
    out["candidates_seen"] = len(ranked)
    at_war = await attacked_by(gw, me, now_only=True)
    if not isinstance(_d(await gw.read("get_active_wars", {"character_id": me})).get("wars"), list):
        out["wars_unread"] = "your wars were not read: who is at war with you is not known here"
    rows = []
    for t in ranked[:MAX_ATTACKERS]:
        ch = by_id.get(t) or {}
        row: dict[str, Any] = {"id": t, "name": ch.get("name"), "tier": _i(ch.get("ruler_tier")),
                               "strength": strengths.get(t)}
        if strengths.get(t) is None:
            row["strength"] = "not read"
        elif my_str:
            row["x_yours"] = round(strengths[t] / my_str, 1)
        grounds = []
        cl = _d(await gw.read("query_claims", {"character_id": t}))
        if isinstance(cl.get("claims"), list):
            on_mine = sorted({_i(c.get("title_id")) for c in cl["claims"] if isinstance(c, dict)
                              and _i(c.get("title_id")) and _i(c.get("holder_id")) == me})
            if on_mine:
                row["claims_on_your_titles"] = on_mine[:8]
                if len(on_mine) > 8:
                    row["claims_on_your_titles_count"] = len(on_mine)
                grounds.append("claim")
        else:
            row["claims_unread"] = "his claims were not read (query_claims)"
        if t in at_war:
            row["at_war_with_you"] = True
            grounds.append("at_war")
        tier = _i(ch.get("ruler_tier"))
        if isinstance(tier, int) and isinstance(my_tier, int) and tier > my_tier:
            row["vassalization"] = await _vassalization(gw, ch, my_tier, my_counties)
            grounds.append(HIGHER_RANK)
        row["grounds"] = grounds
        rows.append(row)
    out["attackers"] = rows
    if len(ranked) > MAX_ATTACKERS:
        out["more"] = f"{len(ranked) - MAX_ATTACKERS} weaker rulers in range were not listed"
    out["vassalization"] = vassalization_summary(
        my_tier, my_counties, [(r.get("vassalization") or {}).get("limit") for r in rows])
    _LAST[me] = {r["id"]: list(r["grounds"]) for r in rows}
    return out


def not_read(res: dict) -> Optional[str]:
    """What of a threats result did not read, so that no attacker named is not "nobody could"; None when all of it did."""
    you, rows = res.get("you") or {}, [r for r in res.get("attackers") or [] if isinstance(r, dict)]
    if res.get("unread"):
        return str(res["unread"])
    if you.get("tier") is None or you.get("counties_in_realm") is None:
        return "your own tier or your realm's counties did not read"
    if res.get("wars_unread"):
        return str(res["wars_unread"])
    if any(r.get("tier") is None or r.get("claims_unread") or (r.get("vassalization") or {}).get("unread") for r in rows):
        return "a neighbour's tier, claims or his culture's innovations did not read"
    return None


async def _vassalization(gw, ch: dict, my_tier, my_counties) -> dict:
    c = _i(ch.get("culture_id"))
    if c is None:
        return {"limit": None, "forced": FORCED_UNREAD, "unread": "his culture was not read"}
    # the culture's innovations, asked by the culture: the call is about no ruler. The first culture of the game (akan)
    # has the id 0, which the read takes for "not given": it is asked by the ruler
    inn = _d(await gw.read("query_innovation_progress", {"culture_id": c} if c else {"character_id": _i(ch.get("id"))}))
    rows = inn.get("innovations")
    known = ([str(x.get("name")) for x in rows if isinstance(x, dict) and x.get("is_known")]
             if isinstance(rows, list) else None)
    if known is None or not isinstance(my_tier, int) or not isinstance(my_counties, int):
        return {"limit": None, "forced": FORCED_UNREAD, "unread": "his culture's innovations or your county count were not read"}
    ex = _pf.vassalization_exposure(my_tier=my_tier, my_sub_realm_counties=my_counties,
                                    attacker_tier=_i(ch.get("ruler_tier")) or 0, attacker_innovations=known,
                                    attacker_unlocked=None)
    if ex["verdict"] == "closed":
        return {"limit": ex["limit"], "forced": FORCED_CLOSED, "closed_by": ex["closed_by"]}
    return {"limit": ex["limit"], "forced": FORCED_UNREAD}


def vassalization_summary(my_tier, my_counties, limits=None) -> dict:
    """The rule of forced vassalage with your count beside it. The limit is the highest one READ this read, from
    each higher neighbour's culture's innovations (_vassalization), never a start's constant; none read: the rule
    without a number. No row says that a neighbour CAN: the condition that decides it is not read (FORCED_NEEDS)."""
    read = [x for x in (limits or []) if isinstance(x, int) and not isinstance(x, bool)]
    lim = max(read) if read else None
    out = {"rule": ("the vassalization casus belli needs an attacker of a higher rank than yours with the perk Forced "
                    "Vassalage, a struggle phase that allows it or a conqueror's bonuses, and a realm of yours of at "
                    "most 4 + 3 per war innovation of his culture counties; a subjugation war (tribal rulers, some "
                    "faiths) also takes a vassal, and neither limit is its own"),
           "not_read": "which neighbour has the perk, the phase or the bonuses", "your_counties": my_counties}
    if not isinstance(my_counties, int):
        out["your_counties"] = "not read"
    elif lim is not None:
        out["limit_read"] = lim
        out["your_realm"] = (f"{'above' if my_counties > lim else 'not above'} {lim}, the highest limit of the "
                             f"{len(read)} higher-ranked neighbours read")
    return out


def new_attackers(me: int, before: Optional[dict]) -> list:
    """Neighbours with grounds (claim, at_war, higher_rank) they did not have at `before`."""
    now = _LAST.get(me) or {}
    if before is None:
        return []
    out = []
    for a, g in now.items():
        fresh = sorted(set(g) - set(before.get(a) or []))
        if fresh:
            out.append({"id": a, "grounds": fresh})
    return out
