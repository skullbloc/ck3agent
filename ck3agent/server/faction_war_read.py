"""The faction-war read: a faction against the ruler, over or near its demand threshold, in the game's terms.

For each such faction: who backs it (the members, each one's soldiers), its strength against the crown's (the game's
power ratio, the number it tests against the faction's own threshold: faction_threshold.py), each backer's opinion of the ruler and the opinion
modifiers the game keeps for it, when its demand comes, and the levers a player has, each with the toolkit's exact
call, beside the ones the toolkit has no call for. Carried by inspect(subject="factions") as `war_read`; observe
carries it in one line on its first page (`faction_line`, and the first row of observe(depth="news")) whenever a
faction against the ruler is over its threshold.

The reads (the bridge's handlers, query_handlers.cpp):
  * query_faction_threat: faction_id, type, leader_id, discontent, power_ratio (the faction's soldiers against the
    ruler's side without them, x100: faction_letters.faction_power), member_count, the demand state (ultimatum,
    ai_press_chance_pct, demand_cooldown_until) and the war state (at_war, war_id);
  * query_factions: per faction its member_rows (id, name, military_strength: the member realm's soldiers now,
    is_leader) and leader_name;
  * query_vassal_loyalty: opinion_of_me per DIRECT vassal (the game's opinion getter: his opinion of the ruler);
  * query_opinion_breakdown (actor the backer, target the ruler): total_opinion and active_modifiers (modifier,
    value, decaying, end_date), the pair's own modifiers; the rest of the total (traits, laws, legitimacy) is not
    itemized by the read;
  * query_realm_laws (the crown authority level), query_innovation_progress (the innovation the raise needs),
    query_realm and query_character (the prestige price: event_prices.crown_authority_price);
  * redesign.imprison_rows (query_interaction_check: the game's own send check and the target's answer).

  * the claimant a claimant faction presses for and the title it claims: query_factions / query_faction_threat
    special_character_id and special_title_id (the faction's own fields, re_factions.md section 9); then
    query_title_succession of that title (its line: is the claimant in it, at which place) and query_character of
    the claimant (his dynasty against your ruler's). A bridge without the fields reads "unread", said so.

Not read by the bridge, said so in words: the 20-year crown authority cooldown (a character variable).

SHOW INPUTS, NOT VERDICTS: no lever is named as the better one (succession_reads.VERDICT_RE, checked by the tests).
The builders are pure (dicts in, dict out); `gather` makes the reads.
"""
from __future__ import annotations

from typing import Any, Optional

import faction_letters as _fl
import faction_threshold as _ft
import law_line_reads as _llr

#: The backers whose opinion modifiers are read (the strongest by soldiers), one read each
MODIFIERS_READ = 3
#: The opinion modifiers shown per backer, the most negative first
MODIFIERS_SHOWN = 4
#: The call that gives the whole read the line summarizes
FULL_READ = 'inspect(subject="factions")'
#: The line's length the builder keeps to, dropping its least needed parts first
LINE_MAX = 500

POWER_BASIS = ("query_faction_threat power_ratio: the faction's soldiers against your ruler's side without them, "
               "x100 (100 = as strong as you); threshold: " + _ft.THRESHOLD_BASIS)
SOLDIERS_BASIS = "query_factions member_rows military_strength: each backer's realm soldiers now"
YOUR_SIDE_BASIS = ("arithmetic on the two reads: the backers' soldiers x 100 / the power ratio; the game's own count "
                   "of either side is not read")
OPINION_SOURCE = "query_vassal_loyalty opinion_of_me: the game's opinion of your ruler, direct vassals only"
MODIFIER_SOURCE = ("query_opinion_breakdown active_modifiers: the opinion modifiers the game keeps between the backer "
                   "and your ruler; traits, laws and legitimacy are in the total, not itemized")
CLAIMANT_UNREAD = ("unread: this bridge's faction reply carries no special_character_id (a bridge built before the "
                   "faction's special character and title were read)")
CLAIMANT_SOURCE = ("query_factions special_character_id / special_title_id (the faction's claimant and claimed title); "
                   "query_title_succession of that title (heirs: the line, first 16) and query_character of the "
                   "claimant (dynasty_id) against your ruler's")
NOT_A_DIRECT_VASSAL = "unread: not a direct vassal in query_vassal_loyalty"
LOYALTY_UNREAD = "unread: query_vassal_loyalty did not answer"
MODIFIERS_NOT_READ = f"not read: the {MODIFIERS_READ} strongest backers' modifiers are read"
BREAKDOWN_UNREAD = "unread: query_opinion_breakdown did not answer"

#: crown authority's raise, as the game's files write it (common/laws/00_realm_laws.txt crown_authority can_pass,
#: common/scripted_triggers/00_law_triggers.txt can_pass_law_ca1/2/3_trigger)
CA_INNOVATION = {1: "innovation_plenary_assemblies", 2: "innovation_royal_prerogative",
                 3: "innovation_royal_prerogative"}
CA_COOLDOWN = ("20 years after the last crown authority change (some cultures wait less): whether it is over is not read "
               "here")
#: how the state of the raise begins when a read shows a condition of the game's file unmet
MISSING = "missing as read: "
CA_SOURCE = ("the crown authority law as its window shows it")
#: revocation is a crown authority flag (title_revocation_allowed, crown_authority_1 and up; the group is cumulative)
REVOKE_LEVEL = 1

#: The levers a player has that the toolkit has no call for, each with why (the line names them by `short`)
NOT_THROUGH_TOOLKIT = [
    {"lever": "a council seat for a backer", "short": "a council seat",
     "why": "no call seats a councillor: the game's AI fills your council"},
    {"lever": "raise your levies before the demand", "short": "levies",
     "why": "no call raises levies: the game's AI raises your armies once a war is on; the calls that add "
            "soldiers now are men-at-arms and mercenaries (levers)"},
    {"lever": "call your allies before the demand", "short": "allies before the war",
     "why": "call_ally takes the war's id, and no war exists until the demand is refused; an alliance made now is "
            "one you can call then (levers)"},
    {"lever": "remove the claimant's claim", "short": "the claim",
     "why": "no call removes another character's claim; the claimant is named in the read, and the levers name "
            "what the toolkit can do toward him"},
]


def _num(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _do(intent: str, **args) -> dict:
    return {"tool": "do", "args": {"intent": intent, "args": args}}


def _interact(interaction: str, target: Any, **more) -> dict:
    return _do("interact", interaction=interaction, target_id=target, **more)


def watched(threat: Any, near: bool = True) -> list:
    """The threat rows of the factions against the ruler over their threshold (with `near`, all of
    them), not at war, the strongest first."""
    rows = threat.get("factions") if isinstance(threat, dict) else None
    out = []
    for f in rows if isinstance(rows, list) else []:
        if not isinstance(f, dict) or f.get("at_war"):
            continue
        if _fl.faction_power(f) is None and _ft.over(f) is not True:
            continue
        if _fl.over_threshold(f) or near:
            out.append(f)
    return sorted(out, key=lambda f: -(_fl.faction_power(f) or 0.0))


#: the line when every faction's power reads 0: the game fills it on its daily tick, and a load leaves it 0 until then
POWER_UNREAD_TICK = ("faction power unread until the next day (the game computes it on its daily tick and a loaded "
                     "game has not run one; every faction with backers reads 0)")


def power_unread_rows(threat: Any) -> list:
    """The threat rows (not at war, with backers) when EVERY such row reads power exactly 0 (the cache a load leaves
    before the first daily tick); [] when any reads a number (a real 0 then is a real 0)."""
    rows = threat.get("factions") if isinstance(threat, dict) else None
    live = [f for f in rows if isinstance(f, dict) and not f.get("at_war") and _int(f.get("member_count")) >= 1] \
        if isinstance(rows, list) else []
    if live and all(_fl.faction_power(f) == 0.0 for f in live):
        return sorted(live, key=lambda f: -(_num(f.get("discontent")) or 0.0))
    return []


def power_unread_line(rows: list) -> str:
    n = len(rows)
    named = ", ".join(f"{f.get('type') or 'faction'} {f.get('faction_id')} (discontent "
                      f"{round(_num(f.get('discontent'))) if _num(f.get('discontent')) is not None else 'unread'})"
                      for f in rows[:3])
    return (f"Faction: {n} faction{'' if n == 1 else 's'} against you, {POWER_UNREAD_TICK}: {named}"
            + (f" and {n - 3} more" if n > 3 else "") + ". Full read: " + FULL_READ)


def over_threshold(threat: Any) -> bool:
    """A faction against the ruler, not at war, at or over the demand power threshold (the wake's own test,
    faction_letters.crossed_threshold's bar)."""
    return bool(watched(threat, near=False))


def _members_by_faction(factions_reply: Any) -> Optional[dict]:
    """{faction_id: query_factions row}; None when the read did not answer."""
    rows = factions_reply.get("factions") if isinstance(factions_reply, dict) else None
    if not isinstance(rows, list):
        return None
    return {_int(f.get("faction_id")): f for f in rows if isinstance(f, dict)}


def _opinions(loyalty: Any) -> Optional[dict]:
    rows = loyalty.get("vassals") if isinstance(loyalty, dict) else None
    if not isinstance(rows, list):
        return None
    return {_int(v.get("id")): v.get("opinion_of_me") for v in rows
            if isinstance(v, dict) and isinstance(v.get("opinion_of_me"), int)}


def modifiers_of(reply: Any) -> Any:
    """A backer's opinion modifiers toward the ruler, the most negative first, with what the read does not itemize;
    words when the read did not answer."""
    mods = reply.get("active_modifiers") if isinstance(reply, dict) else None
    if not isinstance(mods, list):
        return BREAKDOWN_UNREAD
    rows = [{k: m[k] for k in ("modifier", "value", "decaying", "end_date") if m.get(k) is not None}
            for m in mods if isinstance(m, dict) and isinstance(m.get("value"), int)]
    rows.sort(key=lambda m: m["value"])
    out: dict = {"modifiers": rows[:MODIFIERS_SHOWN] if rows else "none read between the two"}
    if len(rows) > MODIFIERS_SHOWN:
        out["more_modifiers"] = len(rows) - MODIFIERS_SHOWN
    total = reply.get("total_opinion")
    if isinstance(total, int):
        out["total"] = total
        out["not_itemized"] = total - sum(m["value"] for m in rows)
    return out


def backer_rows(frow: Optional[dict], opinions: Optional[dict], breakdowns: Optional[dict]) -> Any:
    """Each member with his soldiers, his opinion of the ruler and its modifiers, the strongest first; words when
    the member read did not answer."""
    if not isinstance(frow, dict) or not isinstance(frow.get("member_rows"), list):
        return "unread: query_factions gave no member rows for this faction"
    out = []
    for m in frow["member_rows"]:
        if not isinstance(m, dict) or not _int(m.get("id")):
            continue
        mid = _int(m["id"])
        row: dict = {"id": mid, "name": m.get("name") or "unread",
                     "soldiers": m["military_strength"] if isinstance(m.get("military_strength"), int) else "unread"}
        if m.get("is_leader"):
            row["is_leader"] = True
        if opinions is None:
            row["opinion_of_your_ruler"] = LOYALTY_UNREAD
        else:
            row["opinion_of_your_ruler"] = opinions[mid] if mid in opinions else NOT_A_DIRECT_VASSAL
        out.append(row)
    out.sort(key=lambda r: -(r["soldiers"] if isinstance(r["soldiers"], int) else -1))
    for r in out:
        if breakdowns is not None and r["id"] in breakdowns:
            r["opinion_modifiers"] = modifiers_of(breakdowns[r["id"]])
        else:
            r["opinion_modifiers"] = MODIFIERS_NOT_READ
    return out


def strongest_backer(backers: Any, leader_id: int) -> Optional[dict]:
    """The backer with the most soldiers other than the leader, else the leader."""
    rows = [b for b in backers if isinstance(b, dict)] if isinstance(backers, list) else []
    others = [b for b in rows if b["id"] != leader_id]
    return (others or rows or [None])[0]


TO_UNDER_BASIS = ("arithmetic on the same two reads: the soldiers your side needs before the power ratio is under the "
                  "threshold (backers' soldiers x 100 / threshold, less your side now); the game recounts both sides "
                  "monthly, and your allies are not in the game's count")


def strength(f: dict, backers: Any) -> dict:
    p = _fl.faction_power(f)
    lo, hi = _ft.threshold(f)
    out: dict = {"power_pct": p if p is not None else "unread", "threshold": _ft.needs_word(f) if lo != hi or hi <= 0 else
                 int(hi) if hi == int(hi) else hi,
                 "basis": POWER_BASIS}
    soldiers = [b["soldiers"] for b in backers if isinstance(b.get("soldiers"), int)] \
        if isinstance(backers, list) else []
    if isinstance(backers, list) and backers and len(soldiers) == len(backers):
        out["backers_soldiers"] = sum(soldiers)
        out["soldiers_basis"] = SOLDIERS_BASIS
        if p:
            side = round(sum(soldiers) * 100 / p)
            out["your_side_without_them"] = side
            out["your_side_basis"] = YOUR_SIDE_BASIS
            if p >= hi == lo > 0:
                # the power ratio is under the threshold once your side passes backers x 100 / threshold
                out["your_soldiers_to_under_threshold"] = int(sum(soldiers) * 100 // hi) + 1 - side
                out["to_under_threshold_basis"] = TO_UNDER_BASIS
    else:
        out["backers_soldiers"] = "unread: a backer's soldiers did not read"
    return out


ALLIES_SOURCE = ("query_alliances rows. callable is the toolkit's reading of each ally (no realm, a hegemon above your rank, "
                 "your vassal or liege, under 100 strength), not the game's answer: the game's own check of the call runs only "
                 "against a war (do(intent=call_ally) check=true then)")
#: What no reply about a company may leave out: the bridge asks the game only when the hire is sent
HIRE_NOT_CHECKED = ("the game's own check of the hire (whether it is hired already, its range, its true price): asked only "
                    "when it is sent")
HIRE_BASIS = ("query_hireable_mercenaries: the companies it lists, less those read as out of your hire range, their men as the game lists them, the price "
              "the toolkit's estimate (do(action_class=mercenaries)) judged against your gold; the shortfall counts "
              "military strength, not men, so a company's men may count for less than their number")


def allies_row(reply: Any, judged: dict, names: dict) -> Any:
    """Each ally of the ruler and whether he can be called into a war: True, False (with why), the relation's own
    answer (a liege: only under that contract), or "unread" when his character read did not answer (never called
    callable for want of a read)."""
    rows = reply.get("alliances") if isinstance(reply, dict) else None
    if not isinstance(rows, list):
        return "unread: query_alliances did not answer"
    out = []
    for x in rows:
        i = _int(x.get("ally_id")) if isinstance(x, dict) else 0
        if not i:
            continue
        rel = judged.get(i) if isinstance(judged.get(i), dict) else {}
        if i not in names:
            c, why = "unread", "his character read did not answer"
        elif "callable" in rel and rel["callable"] is not True:
            c, why = rel["callable"], rel.get("relation")
        else:
            c, why = True, rel.get("relation")
        out.append({"id": i, "name": names.get(i) or "unread", "callable": c, **({"why": why} if why else {}),
                    "strength": x.get("military_strength")})
    return out


def _allies_part(a: Any) -> str:
    if not isinstance(a, list):
        return "allies unread"
    if not a:
        return "no ally to call (you have no alliance)"
    yes = [x for x in a if x.get("callable") is True]
    unread = [x for x in a if x.get("callable") == "unread"]
    more = f"; {len(unread)} unread" if unread else ""
    if yes:
        return "allies to call: " + ", ".join(f"{x['name']} ({x.get('strength')})" for x in yes) + more
    if unread:
        return f"{len(a)} allied{more}"
    return (f"{len(a)} allied, by the toolkit's reading (the game checks a call in the war): " +
            ", ".join(f"{x['name']} {x.get('why') or 'unread'}" for x in a))


def closing_hire(need: Any, mercs: Any, gold: Any) -> Optional[dict]:
    """The company that closes the shortfall: the cheapest listed whose estimated price your gold covers with
    at least `need` men; else the largest of those, marked as falling short; else none of them, with the cheapest named."""
    if not isinstance(need, int):
        return None
    if not isinstance(mercs, list):
        return {"state": "unread: the mercenary listing did not answer", "basis": HIRE_BASIS}
    rows = [r for r in mercs if isinstance(r, dict) and isinstance(r.get("troops"), int)]
    ok = [r for r in rows if r.get("affordable") is True]
    close = [r for r in ok if r["troops"] >= need]
    pick = close[0] if close else (max(ok, key=lambda r: r["troops"]) if ok else None)

    def one(r: dict) -> dict:
        return {"company_id": r.get("company_id"), "label": r.get("label"), "men": r.get("troops"),
                "price_estimate": r.get("price_estimate"), "gold": gold, "not_checked": HIRE_NOT_CHECKED,
                "call": r.get("do_call") or _do("hire_merc", company_id=r.get("company_id"))}
    if pick is None:
        out: dict = {"state": "no company listed is priced within your gold, by the toolkit's estimate", "gold": gold, "basis": HIRE_BASIS}
        if rows:
            out["cheapest"] = one(rows[0])
        return out
    return {**one(pick), "covers_the_men_short": pick["troops"] >= need, "men_short": need, "basis": HIRE_BASIS}


IN_HAND_BASIS = ("your gold now; soldiers not raised: query_levy_readiness military_current less the men of your raised "
                 "armies (query_armies troop_count)")


def in_hand(need: Any, gold: Any, levy: Any, armies: Any) -> Optional[dict]:
    """What the ruler has to close the shortfall with: his gold and his soldiers not yet raised. None when the
    faction is under the threshold (no shortfall); a read that did not answer is unread, in words."""
    if not isinstance(need, int):
        return None
    now = levy.get("military_current") if isinstance(levy, dict) else None
    rows = armies.get("armies") if isinstance(armies, dict) else None
    men = [a.get("troop_count") for a in rows if isinstance(a, dict)] if isinstance(rows, list) else None
    ok = _num(now) is not None and men is not None and all(_num(m) is not None for m in men)
    return {"gold": round(gold) if _num(gold) is not None else "unread",
            "soldiers_not_raised": max(0, round(now - sum(men))) if ok else "unread", "basis": IN_HAND_BASIS}


def _in_hand_part(h: Any) -> str:
    if not isinstance(h, dict):
        return ""
    return f"; in hand: {h['gold']} gold, {h['soldiers_not_raised']} soldiers not raised"


def _hire_part(h: Any) -> str:
    if not isinstance(h, dict):
        return ""
    if "company_id" not in h:
        return "; " + str(h.get("state") or "hire unread").split(":")[0]
    lab = str(h.get("label") or f"company {h.get('company_id')}")[:40]
    pr = h.get("price_estimate")
    known = isinstance(pr, (int, float)) and isinstance(h.get("gold"), (int, float))
    # the game lets a ruler hire into debt: a price over the purse is said so
    cost = (f"~{round(pr)} of your {round(h['gold'])} gold" + (", into debt" if pr > h["gold"] else "")
            if known else "price unread")
    return (f"; hire {lab} ({h.get('men')} men, {cost}; hire not checked)" if h.get("covers_the_men_short")
            else f"; the largest company priced within your gold, {lab} ({h.get('men')} men, {cost}; hire not checked), is short of it")


def demand_when(f: dict) -> str:
    """When the demand comes, by the demand state the window shows and the game's discontent rule."""
    if f.get("ultimatum") == "ai_may_press":
        return "its leader can send the demand at any time"
    if f.get("demand_cooldown_until"):
        return f"a demand was pressed; the next one waits until {f['demand_cooldown_until']}"
    return _fl.demand_when(f)


def crown_authority(laws_reply: Any, innovations: Optional[set], realm_counties: Any = None, learning: Any = None,
                    prestige: Any = None) -> dict:
    """Raising crown authority one level: the law, its call, and the game's requirements as read."""
    import event_prices as _ep  # noqa: PLC0415
    rows = _llr.realm_law_rows(laws_reply)
    base: dict = {"lever": "raise crown authority", "source": CA_SOURCE}
    if not rows:
        return {**base, "state": "unread: query_realm_laws returned no active_laws"}
    ca = next((r for r in rows if r.get("group") == _llr.CROWN_GROUP), None)
    if ca is None or not isinstance(ca.get("level"), int):
        return {**base, "state": "no crown authority law in force (another government's authority "
                                 "group, or none)"}
    lvl, mx = ca["level"], ca.get("max_level") if isinstance(ca.get("max_level"), int) else 3
    base["level_now"] = lvl
    if lvl >= mx:
        return {**base, "state": f"crown authority is at its max ({mx})"}
    nxt = lvl + 1
    law = f"crown_authority_{nxt}"
    need = CA_INNOVATION.get(nxt)
    known = ("unread: query_innovation_progress did not answer" if innovations is None
             else need in innovations)
    price = _ep.crown_authority_price(realm_counties, learning)
    pr = price["prestige"] if price else "unread: the realm's counties or the ruler's learning"
    have = _num(prestige)
    req = {"innovation": need, "innovation_known": known, "cooldown": CA_COOLDOWN,
           "prestige_price": pr, "prestige_now": round(have, 1) if have is not None else "unread"}
    out = {**base, "law": law, "call": _do("change_law", law=law), "requires": req}
    missing = []
    if known is False:
        missing.append(f"{need} not known")
    if isinstance(pr, (int, float)) and have is not None and have < pr:
        missing.append(f"{round(pr - have)} prestige short")
    if missing:
        out["state"] = MISSING + "; ".join(missing)
    elif known is True and have is not None and isinstance(pr, (int, float)):
        out["state"] = "open by the reads (the cooldown unread; the game checks it when change_law runs)"
    else:
        out["state"] = "unread in part: " + "; ".join(
            x for x in ("the innovation" if known is not True else "",
                        "the price or the prestige" if not (isinstance(pr, (int, float)) and have is not None)
                        else "", "the cooldown") if x)
    return out


def claimant_row(f: dict, frow: Optional[dict], ruler: Optional[dict], succession: Any, claimant: Any) -> Any:
    """Who a claimant faction presses for: the claimant, the title, his dynasty against your ruler's, and his place
    in the title's line as the game reads it; every unread part in words."""
    src = frow if isinstance(frow, dict) and "special_character_id" in frow else f
    if "special_character_id" not in src:
        return CLAIMANT_UNREAD
    cid = _int(src.get("special_character_id"))
    out: dict = {"id": cid or "unread", "source": CLAIMANT_SOURCE}
    name = src.get("special_character_name") or (claimant or {}).get("name") if isinstance(claimant, dict) else \
        src.get("special_character_name")
    out["name"] = name or "unread"
    tid = _int(src.get("special_title_id"))
    out["title"] = {"id": tid or "unread", "key": src.get("special_title_key") or "unread"}
    dyn = _int((claimant or {}).get("dynasty_id")) if isinstance(claimant, dict) else None
    rdyn = _int((ruler or {}).get("dynasty_id")) if isinstance(ruler, dict) else None
    out["dynasty_id"] = dyn or "unread: query_character of the claimant did not answer"
    out["of_your_dynasty"] = (dyn == rdyn) if dyn and rdyn else "unread"
    heirs = succession.get("heirs") if isinstance(succession, dict) else None
    if not isinstance(heirs, list):
        out["in_the_title_line"] = "unread: query_title_succession of the title did not answer"
    else:
        pos = next((_int(h.get("position")) for h in heirs if isinstance(h, dict)
                    and _int(h.get("character_id")) == cid), None)
        out["in_the_title_line"] = pos if pos else f"not among the first {len(heirs)} the game lists"
    return out


def _claimant_part(c: Any) -> str:
    if not isinstance(c, dict):
        return "claimant unread"
    who = f"{c.get('name') or 'unread'} ({c.get('id')})" if isinstance(c.get("id"), int) else "unread"
    dyn = {True: "your dynasty", False: "another dynasty"}.get(c.get("of_your_dynasty"), "dynasty unread")
    line = c.get("in_the_title_line")
    key = (c.get("title") or {}).get("key") or "the title"
    place = (f"heir {line} to {key}" if isinstance(line, int) else
             f"{line[:line.index(' the game')]} heirs of {key}" if str(line).startswith("not among the first ") else f"place in {key}'s line unread")
    return f"claimant {who}, {dyn}, {place}"


def _imprison_lever(tid: int, name: Any, row: Any) -> dict:
    out: dict = {"lever": "imprison", "target": {"id": tid, "name": name or "unread"}}
    if not isinstance(row, dict):
        out["state"] = "unread: the game's imprison check was not read"
        out["call"] = {"tool": "do", "args": {"action_class": "imprison_targets", "candidates": [tid]}}
        return out
    dc = row.get("do_call")
    # the game-judged row's own call (redesign.imprison_rows), in the tool form every other lever has
    out["call"] = (dc if "tool" in dc else {"tool": "do", "args": dc}) if isinstance(dc, dict) else \
        _interact("imprison_interaction", tid)
    bl = row.get("blocked")
    if isinstance(bl, dict):
        out["state"] = "blocked: " + str(bl.get("summary") or bl.get("gate") or "the game's check refused it")
    else:
        ans = row.get("answer")
        out["state"] = (f"offered by the game's check, his answer {ans}" if ans else "offered by the game's check") + \
            (f" ({row['chance_pct']}%)" if row.get("chance_pct") is not None else "")
        out["if_refused"] = "he may go to war with you over it"
    return out


def levers(f: dict, backers: Any, ca: dict, imprison: Optional[dict], ca_level: Optional[int]) -> list:
    """The levers the toolkit has a call for against this faction, each with its call and its state as read."""
    lead = _int(f.get("leader_id"))
    names = {b["id"]: b.get("name") for b in backers if isinstance(b, dict)} if isinstance(backers, list) else {}
    sb = strongest_backer(backers, lead)
    tid = sb["id"] if sb else "<a backer>"
    tname = (sb or {}).get("name")
    who = {"id": tid, "name": tname or "unread"}
    out = [
        {"lever": "gift", "target": who, "call": _interact("gift_interaction", tid),
         "state": "the game's validity and amount at the send; the reply reads back what left your purse",
         "moves": "his opinion of your ruler (the game's gift_opinion modifier)"},
        {"lever": "sway", "target": who, "call": _interact("sway_interaction", tid),
         "state": "starts a sway scheme on him; the game's validity at the send",
         "moves": "his opinion of your ruler as the scheme progresses"},
        {"lever": "grant a title", "target": who,
         "call": _interact("grant_titles_interaction", tid, title_id="<a title you hold>"),
         "state": "the game's validity at the send; he answers later",
         "moves": "his opinion of your ruler, and the soldiers of the land you grant join his side"},
    ]
    if lead:
        out.append(_imprison_lever(lead, f.get("leader_name") or names.get(lead),
                                   (imprison or {}).get(lead) if isinstance(imprison, dict) else None))
    if sb and sb["id"] != lead:
        out.append(_imprison_lever(sb["id"], tname,
                                   (imprison or {}).get(sb["id"]) if isinstance(imprison, dict) else None))
    rv = {"lever": "revoke a title", "target": who,
          "call": _interact("revoke_title_interaction", tid, title_id="<his title>"),
          "if_refused": "his answer comes later (the news names the title once it is yours); he may refuse and rebel"}
    if ca_level is None:
        rv["state"] = ("unread: no level of crown authority was read (a tribal realm, for one, has another law for it); the game judges "
                       "your right to revoke at the send")
    elif ca_level >= REVOKE_LEVEL:
        rv["state"] = (f"allowed by crown authority {ca_level} (title_revocation_allowed); a truce, a hook, an alliance and "
                       "a reason are judged at the send")
    else:
        rv["state"] = "crown authority 0 gives no right of revocation (crown_authority_1 does); the game judges it at the send"
    out.append(rv)
    out.append(ca)
    out.append({"lever": "answer the demand in advance", "call": _do("faction", action="respond_demand",
                                                                     response="accept | refuse | ai"),
                "state": "your standing answer to every faction demand; refusing is the faction's war"})
    out.append({"lever": "add soldiers now", "calls": [
        {"tool": "do", "args": {"action_class": "mercenaries"}},
        {"tool": "do", "args": {"action_class": "men_at_arms"}}],
        "state": "each row of those listings is priced against your gold"})
    out.append({"lever": "an alliance to call when the war comes",
                "call": _interact("negotiate_alliance_interaction", "<a ruler>"),
                "find": {"tool": "query", "args": {"domain": "marriage_candidates"}},
                "state": ("the game's validity at the send (a marriage between close kin of the two rulers is "
                          "what lets them ally); the other ruler's answer comes later: query(domain='alliances') lists the alliance once he agrees")})
    return out


def war_read(*, threat: Any, factions_reply: Any = None, loyalty: Any = None, breakdowns: Optional[dict] = None,
             laws_reply: Any = None, innovations: Optional[set] = None, realm_counties: Any = None,
             learning: Any = None, prestige: Any = None, imprison: Optional[dict] = None,
             near: bool = True, ruler: Optional[dict] = None, claimants: Optional[dict] = None,
             allies: Any = None, mercs: Any = None, gold: Any = None, levy: Any = None,
             armies: Any = None) -> list:
    """One row per faction against the ruler over (or near) its threshold, the strongest first."""
    by_id = _members_by_faction(factions_reply)
    ops = _opinions(loyalty)
    ca = crown_authority(laws_reply, innovations, realm_counties, learning, prestige)
    lvl = ca.get("level_now") if isinstance(ca.get("level_now"), int) else None
    out = []
    for f in watched(threat, near):
        fid = _int(f.get("faction_id"))
        frow = (by_id or {}).get(fid)
        if isinstance(frow, dict) and frow.get("leader_name") and not f.get("leader_name"):
            f = {**f, "leader_name": frow["leader_name"]}
        backers = backer_rows(frow, ops, breakdowns) if by_id is not None else \
            "unread: query_factions did not answer"
        p = _fl.faction_power(f)
        row: dict = {"faction_id": fid, "type": f.get("type"),
                     "over_threshold": _ft.over(f) if _ft.over(f) is not None else "not settled by what read here",
                     "leader": {"id": _int(f.get("leader_id")) or "unread", "name": f.get("leader_name") or "unread"}}
        if f.get("type") == "claimant_faction":
            got = (claimants or {}).get(fid) or {}
            row["claimant"] = claimant_row(f, frow, ruler, got.get("succession"), got.get("character"))
        row["strength"] = strength(f, backers)
        hire = closing_hire(row["strength"].get("your_soldiers_to_under_threshold"), mercs, gold) \
            if mercs is not None else None
        if hire is not None:
            row["strength"]["closing_hire"] = hire
        hand = in_hand(row["strength"].get("your_soldiers_to_under_threshold"), gold, levy, armies) \
            if levy is not None else None
        if hand is not None:
            row["strength"]["in_hand"] = hand
        if allies is not None:
            row["allies"] = allies
            row["allies_source"] = ALLIES_SOURCE
        d = _num(f.get("discontent"))
        row["discontent"] = d if d is not None else "unread"
        row["demand"] = demand_when(f)
        if f.get("type") in _fl.WANTS:
            row["wants"] = _fl.WANTS[f["type"]]
        row["backers"] = backers
        row["levers"] = levers(f, backers, ca, imprison, lvl)
        for lv in row["levers"]:
            if lv.get("lever") == "add soldiers now" and hire is not None:
                lv["closing_hire"] = hire
            if lv.get("lever") == "an alliance to call when the war comes" and allies is not None:
                lv["allies_now"] = _allies_part(allies)
        row["not_through_the_toolkit"] = [{k: v for k, v in n.items() if k != "short"} for n in NOT_THROUGH_TOOLKIT]
        row["sources"] = {"opinion": OPINION_SOURCE, "modifiers": MODIFIER_SOURCE}
        out.append(row)
    return out


# ── observe's first-page line ────────────────────────────────────────────────────────────
def _who(d: Any) -> str:
    if not isinstance(d, dict):
        return "unread"
    name, i = d.get("name"), d.get("id")
    if name and name != "unread" and isinstance(i, int):
        return f"{name} ({i})"
    return str(name if name and name != "unread" else i if isinstance(i, int) else "unread")


def _short_state(lv: dict) -> str:
    st = str(lv.get("state") or "")
    if st.startswith("blocked: "):
        # the game's own words when the summary carries them (after the last colon), else the summary
        return "blocked: " + st[len("blocked: "):].rsplit(": ", 1)[-1][:48]
    if st.startswith("offered"):
        return st.replace("offered by the game's check, his answer ", "answer ")
    return st.split(" (")[0][:60]


def _ca_part(ca: dict) -> str:
    law, st = ca.get("law"), str(ca.get("state") or "")
    if not law:
        return "raise crown authority: " + st
    lvl = ca.get("level_now")
    head = f"raise crown authority {lvl}->{lvl + 1}" if isinstance(lvl, int) else "raise crown authority"
    if st.startswith(MISSING):
        return f"{head} ({st})"
    if st.startswith("open"):
        pr = (ca.get("requires") or {}).get("prestige_price")
        return f"{head} ({pr} prestige; the cooldown unread)"
    return f"{head} ({st})"


_UNREAD_SHORT = {NOT_A_DIRECT_VASSAL: "not a direct vassal", LOYALTY_UNREAD: "the loyalty read did not answer"}


def first_page_line(rows: Any) -> Optional[str]:
    """observe's one line for the strongest faction over its threshold (None when none is): its leader and
    claimant, backers and soldiers, power against the crown's, the demand's timing, the strongest backer's opinion
    and its largest modifier, and the levers by name with the ones the toolkit has no call for; every unread value
    in words. Parts are dropped from the end of the lever list first to keep it under LINE_MAX."""
    over = [r for r in rows or [] if isinstance(r, dict) and r.get("over_threshold") is True]
    if not over:
        return None
    r = over[0]
    head = f"{r.get('type') or 'faction'} {r.get('faction_id')}, leader {_who(r.get('leader'))}"
    if "claimant" in r:
        head += ", " + _claimant_part(r["claimant"])
    st = r.get("strength") or {}
    backers = r.get("backers")
    if isinstance(backers, list):
        n = len(backers)
        sold = st.get("backers_soldiers")
        head += (f"; {n} backer{'' if n == 1 else 's'}, " +
                 (f"{sold} soldiers" if isinstance(sold, int) else "soldiers unread"))
    else:
        head += "; backers unread"
    p = st.get("power_pct")
    need = st.get("your_soldiers_to_under_threshold")
    bar = str(st.get("threshold")).split(":")[0]           # "none", "80", "between 80 and 100"
    bar = "it needs none to demand" if bar == "none" else "threshold " + bar
    power = (f"power {round(p)} vs your 100 without them ({bar}" +
             (f"; about {need} more of your soldiers puts it under{_in_hand_part(st.get('in_hand'))}{_hire_part(st.get('closing_hire'))})"
              if isinstance(need, int) else ")")
             if isinstance(p, (int, float)) else "power unread")
    d = r.get("discontent")
    disc = f"discontent {round(d)}/100" if isinstance(d, (int, float)) else "discontent unread"
    dem = str(r.get("demand") or "demand unread")
    dem = dem if dem.startswith(("its ", "a demand", "not ")) else "demand " + dem
    dem = dem.split(" at this pace")[0]
    dem = "demand in ~" + dem[len("demand about "):] if dem.startswith("demand about ") else dem
    lead = (r.get("leader") or {}).get("id")
    sb = strongest_backer(backers, lead if isinstance(lead, int) else 0) if isinstance(backers, list) else None
    if sb:
        op = sb.get("opinion_of_your_ruler")
        ops = f"opinion {op}" if isinstance(op, int) else "opinion unread (" + _UNREAD_SHORT.get(op, "not read") + ")"
        mods = sb.get("opinion_modifiers")
        mm = (mods or {}).get("modifiers") if isinstance(mods, dict) else None
        if not isinstance(op, int) and not isinstance(mods, dict):
            pass  # both unread: one clause says it
        elif isinstance(mm, list) and mm:
            ops += f" (largest: {mm[0].get('modifier', 'unread')} {mm[0].get('value')})"
        elif isinstance(mods, dict):
            ops += " (no modifier read between the two)"
        else:
            ops += " (its modifiers unread)"
        who = "strongest backer " + (sb.get("name") or "unread") + (" (the leader)" if sb.get("is_leader") else "")
        backer = f"{who} {ops}"
    else:
        backer = "strongest backer unread"
    lv = [x for x in r.get("levers") or [] if isinstance(x, dict)]
    # (text, drop rank): the parts go by rank, highest first, until the line is under LINE_MAX
    parts: list = []
    for x in lv:
        t = (x.get("target") or {}).get("name") if isinstance(x.get("target"), dict) else None
        if x["lever"] in ("gift", "sway"):
            parts.append((f"{x['lever']} {t or 'unread'}", 1 if x["lever"] == "sway" else 0))
        elif x["lever"] == "imprison":
            first = not any(p[0].startswith("imprison ") for p in parts)
            blocked = str(x.get("state") or "").startswith("blocked")
            parts.append((f"imprison {t or 'unread'} ({_short_state(x)})", 4 if not first else 2 if blocked else 0))
        elif x["lever"] == "raise crown authority":
            parts.append((_ca_part(x), 2 if str(x.get("state") or "").startswith(MISSING) else 0))
        elif x["lever"] == "grant a title":
            parts.append((f"grant {t or 'unread'} a title", 5))
        elif x["lever"] == "add soldiers now":
            # first: it answers the strength part's shortfall in the same units
            parts.insert(0, ("soldiers: mercenaries or men-at-arms", 0))
    no = ("no call for: " + ", ".join(n["short"] for n in NOT_THROUGH_TOOLKIT), 3)
    others = len(over) - 1
    tail = (f"; {others} more faction{'' if others == 1 else 's'} over the threshold" if others > 0 else "") + \
        ". Full read: " + FULL_READ

    def build(ps: list, with_no: bool) -> str:
        lev = "levers: " + (", ".join(p[0] for p in ps) if ps else "in the full read")
        al = [_allies_part(r["allies"])] if "allies" in r else []
        return ("Faction: " + "; ".join([head, power, disc + ", " + dem, backer] + al + [lev] +
                                        ([no[0]] if with_no else []))
                + tail)

    with_no = True
    line = build(parts, with_no)
    # 2: a lever the game's check already refuses goes before an open one
    for rank in (5, 4, 3, 2, 1, 0):
        if len(line) <= LINE_MAX:
            break
        if rank == no[1]:
            with_no = False
        if rank:
            parts = [p for p in parts if p[1] != rank]
            line = build(parts, with_no)
    while len(line) > LINE_MAX and len(parts) > 1:
        parts = parts[:-1]  # the last lever named goes first; the full read lists all of them
        line = build(parts, with_no)
    return line


# ── the reads ───────────────────────────────────────────────────────────────────────────
def _R():
    import redesign  # noqa: PLC0415 - redesign imports this module
    return redesign


async def _read_many(gw, specs: list) -> list:
    rm = getattr(gw, "read_many", None)
    if callable(rm):
        return list(await rm(specs))
    return [await gw.read(a, p) for a, p in specs]


async def gather(gw, me: int, *, threat: Any = None, factions_reply: Any = None, laws_reply: Any = None,
                 ruler: Optional[dict] = None, realm: Any = None, imprison: Optional[dict] = None,
                 near: bool = True) -> list:
    """war_read from the reads; [] when no faction against the ruler is over (or near) its threshold. A read
    already made is passed in rather than read again."""
    R = _R()
    if not isinstance(threat, dict):
        threat = await gw.read("query_faction_threat", {"character_id": me})
    rows = watched(threat, near)
    if not rows:
        return []
    if not isinstance(factions_reply, dict):
        factions_reply = await gw.read("query_factions", {"character_id": me})
    loyalty = await gw.read("query_vassal_loyalty", {"character_id": me})
    by_id = _members_by_faction(factions_reply) or {}
    # the strongest backers of the factions shown, their opinion modifiers read (one read each)
    ids: list = []
    for f in rows:
        mrows = (by_id.get(_int(f.get("faction_id"))) or {}).get("member_rows")
        ms = sorted([m for m in mrows if isinstance(m, dict) and _int(m.get("id"))] if isinstance(mrows, list) else [],
                    key=lambda m: -(m.get("military_strength") if isinstance(m.get("military_strength"), int) else -1))
        for m in ms[:MODIFIERS_READ]:
            if _int(m["id"]) not in ids:
                ids.append(_int(m["id"]))
    got = await _read_many(gw, [("query_opinion_breakdown", {"actor_id": i, "target_id": me}) for i in ids])
    breakdowns = {i: g for i, g in zip(ids, got)}
    if not isinstance(laws_reply, dict):
        laws_reply = await gw.read("query_realm_laws", {"character_id": me})
    if not isinstance(ruler, dict) or not ruler:
        ruler = R._char_section(await gw.read("query_character", {"character_id": me}))
    if not isinstance(realm, dict) or not realm:
        realm = await gw.read("query_realm", {"character_id": me})
        realm = realm if isinstance(realm, dict) else {}
    inn = await gw.read("query_innovation_progress", {"culture_id": _int(ruler.get("culture_id")),
                                                      "character_id": me})
    irows = inn.get("innovations") if isinstance(inn, dict) else None
    innovations = ({str(x.get("name")) for x in irows if isinstance(x, dict) and x.get("is_known")}
                   if isinstance(irows, list) else None)
    imprison = dict(imprison) if isinstance(imprison, dict) else {}
    targets: list = []
    for f in rows:
        lead = _int(f.get("leader_id"))
        mrows = (by_id.get(_int(f.get("faction_id"))) or {}).get("member_rows")
        ms = sorted([m for m in mrows if isinstance(m, dict) and _int(m.get("id")) and _int(m["id"]) != lead]
                    if isinstance(mrows, list) else [],
                    key=lambda m: -(m.get("military_strength") if isinstance(m.get("military_strength"), int)
                                    else -1))
        for t in ([lead] if lead else []) + ([_int(ms[0]["id"])] if ms else []):
            if t not in targets:
                targets.append(t)
    # the rows a caller passed (inspect's leader levers) are not judged again
    missing = [t for t in targets if t not in imprison]
    if missing:
        imprison.update(zip(missing, await R.imprison_rows(gw, me, missing)))
    # the claimant each claimant faction presses for: his title's line and his dynasty (two reads each)
    claimants: dict = {}
    for f in rows:
        frow = by_id.get(_int(f.get("faction_id"))) or {}
        src = frow if "special_character_id" in frow else f
        cid, tid = _int(src.get("special_character_id")), _int(src.get("special_title_id"))
        if f.get("type") == "claimant_faction" and cid:
            succ, ch = await _read_many(gw, [("query_title_succession", {"title_id": tid}),
                                             ("query_character", {"character_id": cid})]) if tid else \
                (None, await gw.read("query_character", {"character_id": cid}))
            claimants[_int(f.get("faction_id"))] = {"succession": succ, "character": R._char_section(ch)}
    # the allies the ruler could call, and the hire that closes the gap (only when a faction is over its threshold)
    allies = mercs = gold = levy = armies = None
    if any(_fl.over_threshold(f) for f in rows):
        gold = (R._dg.purse_of(ruler) or {}).get("gold")
        levy, armies = await _read_many(gw, [("query_levy_readiness", {"character_id": me}),
                                             ("query_armies", {"character_id": me})])
        levy = levy if isinstance(levy, dict) else {}
        names: dict = {}

        async def rd(action, params):
            r = await gw.read(action, params)
            if action == "query_character":
                c = R._char_section(r)
                if c and c.get("id") is not None:
                    names[_int((params or {}).get("character_id"))] = c.get("name") or "unread"
            return r
        try:
            al = await gw.read("query_alliances", {"character_id": me})
            judged = {}
            for x in (al.get("alliances") or []) if isinstance(al, dict) else []:
                i = _int(x.get("ally_id")) if isinstance(x, dict) else 0
                if i:
                    judged[i] = await R.ally_relation(rd, me, i, ruler, x)
            allies = allies_row(al, judged, names)
        except Exception:  # noqa: BLE001 - a read that raised: the allies unread, in words
            allies = "unread: the alliance reads raised"
        try:
            mercs = (await R.mercenary_rows(gw, me))[0]
        except Exception:  # noqa: BLE001
            mercs = "unread"
    sk = ruler.get("skills") if isinstance(ruler.get("skills"), dict) else {}
    return war_read(threat=threat, factions_reply=factions_reply, loyalty=loyalty, breakdowns=breakdowns,
                    laws_reply=laws_reply, innovations=innovations,
                    realm_counties=await R.priced_counties(gw, me, realm, ruler), learning=sk.get("learning"),
                    prestige=ruler.get("prestige"), imprison=imprison, near=near, ruler=ruler, claimants=claimants,
                    allies=allies, mercs=mercs, gold=gold, levy=levy, armies=armies)


async def crown_authority_now(gw, me: int) -> dict:
    """The crown-authority row (crown_authority) from its own reads: the realm laws, the culture's innovations, the
    realm's counties and the ruler's learning and prestige. For a refused change_law's read-back."""
    R = _R()
    laws_reply = await gw.read("query_realm_laws", {"character_id": me})
    ruler = R._char_section(await gw.read("query_character", {"character_id": me}))
    realm = await gw.read("query_realm", {"character_id": me})
    realm = realm if isinstance(realm, dict) else {}
    inn = await gw.read("query_innovation_progress", {"culture_id": _int(ruler.get("culture_id")), "character_id": me})
    irows = inn.get("innovations") if isinstance(inn, dict) else None
    innovations = ({str(x.get("name")) for x in irows if isinstance(x, dict) and x.get("is_known")}
                   if isinstance(irows, list) else None)
    sk = ruler.get("skills") if isinstance(ruler.get("skills"), dict) else {}
    return crown_authority(laws_reply, innovations, await R.priced_counties(gw, me, realm, ruler), sk.get("learning"),
                           ruler.get("prestige"))


def crown_authority_refusal(law: str, ca: dict) -> Optional[dict]:
    """Why the game may have refused `change_law law=crown_authority_N` when its reply named no condition: the
    conditions as read, the ones read as failing first, and the 20-year cooldown, which the bridge does not read.
    None when the law is not the next crown authority level the reads know of."""
    if ca.get("law") != law:
        return None
    req = ca.get("requires") or {}
    failing = [x.strip() for x in str(ca.get("state") or "")[len(MISSING):].split(";")] \
        if str(ca.get("state") or "").startswith(MISSING) else []
    checked = {"innovation": req.get("innovation"), "innovation_known": req.get("innovation_known"),
               "prestige_price": req.get("prestige_price"), "prestige_now": req.get("prestige_now")}
    if failing:
        summary = f"{law}: the game's conditions not met as read: " + "; ".join(failing)
    else:
        summary = (f"{law}: the game refused it and named no condition. The innovation and the prestige read as "
                   "met or unread (see checked); the condition these reads cannot see is the cooldown: " + str(CA_COOLDOWN))
    return {"summary": summary, "failing_as_read": failing, "checked": checked, "not_read": [CA_COOLDOWN],
            "source": CA_SOURCE}


async def line_for(gw, me: int, *, threat: Any, laws_reply: Any = None, ruler: Optional[dict] = None,
                   realm: Any = None) -> Optional[str]:
    """observe's faction line, or None when no faction against the ruler is over its threshold. A read that
    faults leaves its parts unread in words; the faction's own threat row still makes the line."""
    if not over_threshold(threat):
        unread = power_unread_rows(threat)
        return power_unread_line(unread) if unread else None
    try:
        rows = await gather(gw, me, threat=threat, laws_reply=laws_reply, ruler=ruler, realm=realm, near=False)
    except Exception:  # noqa: BLE001 - a read that raised: the line from the threat read alone, the rest unread
        rows = war_read(threat=threat, near=False)
    return first_page_line(rows)
