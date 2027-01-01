"""What an order's window lists beside its price: told where the price or the outcome is told.

order_effects.json holds, for every order open to the seat (interactions, decisions, wars by casus belli and side, realm laws,
schemes), each kind of effect on his ruler or realm that the game names before he confirms. It is read from the
game's files. `told` puts an order's entry in words: a kind with a number that holds whatever the moment is given with it. A window
shows the one branch that holds now; of what hangs on a condition the kind alone is named, never an amount. The orders whose losses
weigh most have sentences of their own (SAID), with only the cases he sees by choosing whom or what; the kinds a sentence covers
leave the list behind it, no other. What the planner of an activity lists is written out (PLANNER).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

FILE = Path(__file__).resolve().parent / "order_effects.json"
_TABLE: dict = {}

#: how a part of the window is headed in a reply
HEAD = {"price": "price", "done": "when_done", "refused": "if_he_refuses", "failed": "if_it_fails", "cooldown": "again_after",
        "cooldown_against_recipient": "again_after_with_him", "victory": "victory", "white_peace": "white_peace", "defeat": "defeat",
        "invalidated": "if_it_ends_without_a_winner", "while it stands": "while_it_stands", "revoked": "when_it_is_given_up"}
#: the kinds whose name in the table is not yet a reader's
WORD = {"opinion of him": "opinion others have of you", "his own opinion": "your own opinion of another", "modifier": "a lasting modifier",
        "title": "titles or land", "vassal": "who is whose vassal", "relation": "friendships or feuds", "trait": "a trait",
        "unread": "an effect that was not followed",
        "acceptance": "acceptance between two cultures", "glory": "glory of an acclaimed knight", "faction": "discontent of factions against you",
        "claim": "claims", "hook": "a hook", "truce": "a truce", "faith": "faith", "struggle": "the phase of a struggle", "prisoner": "prisoners",
        "law": "a law", "culture": "culture", "government": "your form of government", "building": "buildings", "scheme": "schemes",
        "regency": "a regency", "death": "a death", "war": "a war", "council": "your council", "courtier": "your courtiers", "marriage": "a marriage",
        "abdication": "the loss of a throne", "secret": "a secret of yours", "heir": "who is heir", "house": "your house", "artifact": "an artifact",
        "betrothal": "a betrothal", "alliance": "an alliance", "innovation": "innovations", "men-at-arms": "men-at-arms or troops",
        "nickname": "a nickname", "grounds used up": "the end of your grounds against him", "situation": "a situation of the region",
        "travel": "a journey", "hostage": "hostages", "holy site": "holy sites", "puppet": "who steers whom", "legend": "a legend", "renown": "renown", "option": "options you can add to the send, some with a price",
        "treasury_or_gold": "gold"}
#: what a law's standing flag means in its window (localization crown_authority_*_effects, tribal_authority_*_effects)
FLAG = {"vassal_internal_wars_banned": "your vassals may not wage war on each other, unless one uses a hook on you",
        "vassal_all_wars_banned": "your vassals may wage no war, unless one uses a hook on you",
        "vassal_refusal_is_treason": "a vassal who refuses you commits a crime", "title_revocation_allowed": "you can revoke titles",
        "vassal_retraction_allowed": "you can retract vassals", "can_have_tributaries": "you can have tributaries",
        "can_change_partition_succession_laws": "you can change between the partition succession laws open to you",
        "can_change_succession_laws": "you can change to any succession law open to you",
        "titles_cannot_leave_realm_on_succession": "no one outside the realm inherits your vassals' titles",
        "imprisonment_toggle_on": "characters can be imprisoned", "imprisonment_toggle_enable": "characters cannot be imprisoned",
        "can_designate_heirs": "you can designate your heir"}
#: a law's modifiers in words: (words, "%" for a share)
MODIFIER = {"vassal_tax_contribution_mult": ("taxes from your vassals", "%"), "vassal_levy_contribution_mult": ("levies from your vassals", "%"),
            "domain_limit": ("domain limit", ""), "vassal_limit": ("vassal limit", "")}
#: before the kinds that hang on a condition of their own, or whose size is not worked out: named, without an amount
MAY = "may also change"
#: the flags and modifiers of a law without words here
LAW_MORE = "other rules its window names"


PER_TIER = " x your top title's rank (count 2, duke 3, king 4, emperor 5)"


def table() -> dict:
    if not _TABLE:
        _TABLE.update(json.loads(FILE.read_text(encoding="utf-8")))
    return _TABLE


def entry(family: str, order: Any) -> Optional[dict]:
    """The table's row of an order, {part: {kind: sizes}}; None for one that is not in it."""
    return (table().get(family) or {}).get(str(order or "").strip().lower())


def _tier(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 6 else None


def _sure(c: dict, tier: Optional[int]) -> str:
    """The amount that holds whatever the moment, in words; "" for none."""
    sure = c.get("sure_n", 0) + (c.get("sure_per_tier", 0) * tier if tier else 0)
    out = f"{sure:+g}" if sure else ""
    if not tier and c.get("sure_per_tier"):
        out = (out + " and " if out else "") + f"{c['sure_per_tier']:+g}{PER_TIER}"
    return out


def words(row: dict, tier: Any = None, leave_out: Any = (), traits: Any = None) -> str:
    """One part of a window in a line: what is sure with its amount, then the names of the kinds that hang on a condition or whose size
    is not worked out. `traits`: his, when they were read: stress that only other traits bring is not his."""
    tier, sure, may = _tier(tier), [], []
    for kind, c in row.items():
        if kind in leave_out:
            continue
        if kind == "cooldown":
            sure.append(c["span"])
            continue
        if kind.startswith("flag:"):
            said = FLAG.get(kind[5:])
            (sure if said else may).append(said or LAW_MORE)
            continue
        if kind.startswith("m:"):
            name, unit = MODIFIER.get(kind[2:], ("", ""))
            n = c.get("sure_n")
            if n is None or not (name or kind.endswith("_opinion")):
                may.append(LAW_MORE)
            elif name:
                sure.append(f"{name} {n * 100:+g}%" if unit else f"{name} {n:+g}")
            else:
                sure.append(f"opinion of {kind[2:-8].replace('_', ' ')} vassals {n:+g}")
            continue
        name = WORD.get(kind, kind)
        first = _sure(c, tier)
        if first:
            sure.append(f"{name} {first}")
        if c.get("more") or c.get("by_rank"):
            may.append(name)
        elif c.get("traits"):
            his = None if traits is None else [t for t in c["traits"] if t in traits]
            if his is None or his:
                may.append(name + (f" (you are {' and '.join(his).replace('_', ' ')})" if his else ""))
    may = list(dict.fromkeys(may))
    if LAW_MORE in may:
        may.append(may.pop(may.index(LAW_MORE)))
    return "; ".join(x for x in (", ".join(dict.fromkeys(sure)), f"{MAY}: " + ", ".join(may) if may else "") if x)


#: what declaring any war does (the declaration block that the casus belli files share)
DECLARING = (("prestige", "prestige level", "legitimacy", "opinion of him", "alliance", "vassal", "modifier", "betrothal", "piety", "trait"),
             lambda t: ("his opinion of you -25, each of his parents' -15; with a truce, an alliance, a betrothal or a hostage between you it also "
                        "costs prestige, maybe a prestige level, and leaves a bad modifier for years (a truce: legitimacy too; the alliance ends); "
                        "a bond of tribute between you ends; your parochial vassals may think less of you; where your rite holds the Peace of God "
                        "tenet, a war on a ruler of your own faith costs 100 piety, and one in a truce may give your ruler the trait excommunicated"))


def priced(row: dict, tier: Any = None) -> str:
    """The currencies of a price, with the amount where it holds whatever the moment; the game's own check gives the sum."""
    out = [" ".join(x for x in (WORD.get(kind, kind), "" if c.get("more") else _sure(c, _tier(tier)).replace("-", "")) if x)
           for kind, c in row.items()]
    return "in " + ", ".join(dict.fromkeys(out)) if out else ""


def _times(n: float, tier: Optional[int]) -> str:
    return f"{n * tier:g}" if tier else f"{n:g}{PER_TIER}"


#: (family, order) -> {part: (the kinds the sentence covers, the sentence by his tier)}
SAID = {
    ("interaction", "disinherit_interaction"): {"done": (
        ("legitimacy", "opinion of him"),
        lambda t: (f"legitimacy -{_times(100, t)} for your primary heir, -{_times(50, t)} for another child, -{_times(20, t)} for any other; "
                   "his opinion of you -75, that of dynasty members outside your house -15, that of your courtly vassals -20 for 10 years if "
                   "he is an heir of yours of undisputed heritage, that of your dynasty's head, when that is another, -40 for 20 years; he "
                   "may become your rival, and an heir who takes his place his"))},
    ("interaction", "take_vows_interaction"): {"done": (
        ("legitimacy", "opinion of him"),
        lambda t: (f"legitimacy -{_times(50, t)} for your primary heir, -{_times(20, t)} for another heir (a gain instead for a "
                   "daughter under a tenet that rewards it); his opinion of you -15, or -50 when it is demanded or he is your prisoner with a claim or "
                   "a place in your succession; a demand also tyranny +10 if he is your heir, and he may become your rival; if he is close family, your "
                   "court chaplain's +20 and your head of faith's +10 (+10 and none for a bastard)")), "refused": (
        ("opinion of him", "piety"), lambda t: "his opinion of you -30 for 10 years; the piety comes back; a demand he refuses still brings its tyranny and ill will")},
    ("interaction", "revoke_title_interaction"): {"done": (
        ("tyranny", "legitimacy"),
        lambda t: ("without grounds against him: tyranny +20 (twice that for an emperor of the Empire who leads the Ghibellines, from a vassal in northern "
                   "Italy who is none) and, unless the title lies in the duchy of your capital, legitimacy -100 (a barony "
                   "costs neither)")), "refused": (
        ("tyranny", "legitimacy", "war"),
        lambda t: "the same tyranny and legitimacy, and he rebels: a war, which other vassals may join")},
}


#: what the planner of each activity lists for its host before he confirms (localization activity_*_host_desc, *_guest_desc,
#: *_selection_tooltip); what the evening or the road then brings comes in events
PLANNER = {
    "feast": ("may bring prestige, legitimacy, the opinion of your courtly vassals and of those who attend, less stress and the reveler "
              "trait; better food, more; the county where it is held gets a modifier for 5 years"),
    "hunt": "may bring prestige, legitimacy, less stress, the opinion of your glory hound vassals and a trophy (an artifact)",
    "pilgrimage": "piety, legitimacy, less stress and your faith's pilgrim trait; the farther the site, the more piety",
}

#: his top title's tier, and his traits, at the last resolve of a call, by ruler (every call resolves its ruler afresh)
_TIER_NOW: dict = {}
_TRAITS_NOW: dict = {}


def note_ruler(ruler: Any, char: Any) -> None:
    char = char if isinstance(char, dict) else {}
    _TIER_NOW[ruler] = _tier(char.get("ruler_tier"))
    got = char.get("traits")
    _TRAITS_NOW[ruler] = {str(t.get("name") if isinstance(t, dict) else t) for t in got} if isinstance(got, list) else None


def tier_now(ruler: Any) -> Optional[int]:
    return _TIER_NOW.get(ruler)


def traits_now(ruler: Any) -> Any:
    return _TRAITS_NOW.get(ruler)


def _declares(family: str, order: Any, row: dict) -> bool:
    """A war he declares whose table row has the block the sentence was written from."""
    return family == "war" and str(order).endswith(":attacker") and set(DECLARING[0]) <= set(row.get("done") or {})


def told(family: str, order: Any, tier: Any = None, parts: Any = None, leave_out: Any = (), traits: Any = None) -> Optional[dict]:
    """{heading: words} of an order's window beside its price as the reply gives it; None for an order that is not in the table, or
    whose window lists nothing."""
    if family == "activity":
        got = PLANNER.get(str(order or "").strip().lower())
        return {"when_done": got} if got else None
    got = entry(family, order)
    if got is None:
        return None
    said = SAID.get((family, str(order).strip().lower())) or ({"done": DECLARING} if _declares(family, order, got) else {})
    out: dict = {}
    for part, row in got.items():
        if parts is not None and part not in parts:
            continue
        if part == "send_option":
            out["options"] = WORD["option"]
            continue
        covers, sentence = said.get(part) or ((), None)
        if part == "price":
            line = priced(row, tier)
        else:
            line = "; ".join(x for x in (sentence(_tier(tier)) if sentence else "", words(row, tier, (*covers, *leave_out), traits)) if x)
        if line:
            out[HEAD.get(part, part)] = line
    return out or None


# ── wars ─────────────────────────────────────────────────────────────────────────────
#: what a winner of no higher tier than the loser's gains, and as much again for each tier the loser stands above him
#: (06_dlc_ce1_legitimacy_effects.txt war_end_legitimacy_effect)
WAR_LEGITIMACY = 50
#: where a tier did not read
WAR_LEGITIMACY_RULE = ("legitimacy by the two rulers' top titles: a win brings some when yours is no higher than the loser's; the loser of the war "
                       "loses none")
_RULER = {2: "a count", 3: "a duke", 4: "a king", 5: "an emperor"}


def legitimacy_by_his_rank(tier: Any) -> str:
    """What a win brings a ruler of this tier, by the rank of the ruler he beats."""
    m = _tier(tier)
    if m is None or not 2 <= m <= 5:
        return WAR_LEGITIMACY_RULE
    lower = "; against a lower one none" if m > 2 else ""
    return ("a win brings legitimacy: " + ", ".join(f"{_gain(m, lo)} against {_RULER[lo]}" for lo in range(m, 6)) + lower)


def _gain(won: int, lost: int) -> int:
    return 0 if won > lost else WAR_LEGITIMACY * (1 + lost - won)


#: the parts of a window an order's own reply repeats
AFTER_PARTS = ("done", "refused", "failed", "while it stands", "cooldown", "cooldown_against_recipient")
#: the parts of a war's window: what declaring it does and each ending, for the side that declares
WAR_PARTS = ("done", "victory", "white_peace", "defeat")
#: the kinds an ending's price rows give already (redesign.peace_prices: prestige, gold; the truce beside them)
ENDING_TOLD = ("prestige", "gold", "truce", "legitimacy")


def war_ending(cb: Any, side: Any, part: str, tier: Any = None, traits: Any = None, leave_out: Any = (),
               told: Any = ENDING_TOLD[:3]) -> Optional[str]:
    """What one ending of a war lists for his side beside what is `told` elsewhere (prestige, gold and truce); None when the
    casus belli is not in the table."""
    row = entry("war", f"{cb}:{side}")
    if row is None:
        return None
    return words(row.get(part) or {}, tier, (*told, *(ENDING_TOLD[3:] if _by_rank(cb) else ()), *leave_out), traits) or "nothing more"


def _by_rank(cb: Any) -> bool:
    """Does this war's end give its winner legitimacy by the two titles' ranks and in no other way?"""
    rows = [((entry("war", f"{cb}:{side}") or {}).get(part) or {}).get("legitimacy") or {}
            for side in ("attacker", "defender") for part in WAR_PARTS[1:]]
    return any(rows) and all(set(c) <= {"by_rank"} for c in rows)


def ending_legitimacy(cb: Any, side: Any, part: str, my_tier: Any = None, his_tier: Any = None) -> Any:
    """The legitimacy an ending gives him: a number with both tiers read, else the rule; None where the war's end gives none."""
    won = part == ("victory" if side == "attacker" else "defeat")
    if not won or not _by_rank(cb) or "legitimacy" not in ((entry("war", f"{cb}:{side}") or {}).get(part) or {}):
        return None
    got = war_legitimacy(cb, my_tier, his_tier)
    return got.get("you_win", got.get("rule"))


def son_losses(order: str, tier: Any) -> dict:
    """What disinheriting a younger son, or his vows, takes beside the price: his legitimacy by the ruler's tier, and the rest
    of the window's list."""
    child, other = {"disinherit_interaction": (50, 20), "take_vows_interaction": (20, 0)}[order]
    return {"legitimacy": f"-{_times(child, _tier(tier))} if he is your {'child' if other else 'heir'}" + (
        f", -{_times(other, _tier(tier))} if not" if other else "")}


def wars_told(cbs: Any, tier: Any = None, declaring: bool = True, most: int = 99, traits: Any = None) -> Optional[dict]:
    """What the wars of these casus belli list beside price, prestige, gold and truce: at the declaration, the legitimacy of
    a win, and each casus belli's endings; None when none of them is in the table. Of more than `most` casus belli the kinds
    their endings list are named once for all, with the call that gives each its own."""
    by, first, ranked = {}, None, set()
    for cb in dict.fromkeys(str(c) for c in cbs or [] if c):
        if entry("war", f"{cb}:attacker") is None:
            continue
        first = first or cb
        by[cb] = {p: war_ending(cb, "attacker", p, tier, traits) for p in WAR_PARTS if p != "done"}
        if ending_legitimacy(cb, "attacker", "victory"):
            ranked.add(cb)
            if (k := _holy(cb)) > 1:
                by[cb]["victory"] += f"; {'twice' if k == 2 else 'three times'} the legitimacy by rank"
    if not by:
        return None
    out: dict = {"declaring": told("war", f"{first}:attacker", tier, ("done",), traits=traits).get("when_done")} if declaring else {}
    if ranked:
        out["legitimacy_by_rank"] = legitimacy_by_his_rank(tier) + (
            "" if ranked == set(by) else "; not in " + ", ".join(c for c in by if c not in ranked))
    if len(by) > most:
        kinds = {WORD.get(k, k) for cb in by for part in WAR_PARTS[1:] for k in (entry("war", f"{cb}:attacker").get(part) or {})
                 if k not in ENDING_TOLD}
        return {**out, "endings_not_listed": "endings " + MAY.replace("also ", "") + ", each by its casus belli: " + ", ".join(sorted(kinds))
                + "; cbs of a target gives each its own"}
    if len(by) > 1:             # what every one of them lists stands once, under `each`
        rows = {p: [entry("war", f"{cb}:attacker").get(p) or {} for cb in by] for p in WAR_PARTS[1:]}
        same = {p: {k: c for k, c in rs[0].items() if k not in ENDING_TOLD and all(r.get(k) == c for r in rs)} for p, rs in rows.items()}
        each = {p: said for p, c in same.items() if (said := words(c, tier, (), traits))}
        if each:
            own = {cb: {p: war_ending(cb, "attacker", p, tier, traits, tuple(same[p])) + (
                "" if p != "victory" or cb not in ranked or _holy(cb) == 1 else r[p][r[p].rindex("; "):]) for p in r} for cb, r in by.items()}
            by = {"each": each, **{cb: {p: x for p, x in r.items() if x != "nothing more"} for cb, r in own.items()}}
    return {**out, "endings": by}


def _holy(cb: Any) -> int:
    """How many times the legitimacy by rank this casus belli brings."""
    return 3 if "major_religious" in str(cb) or "great_holy" in str(cb) else 2 if str(cb) in ("minor_religious_war", "religious_war") else 1


def war_legitimacy(cb: Any, my_tier: Any = None, his_tier: Any = None) -> dict:
    """{"you_win", "you_lose", ...}: the legitimacy a war's end gives; in words where a tier is not read."""
    k, m, h = _holy(cb), _tier(my_tier), _tier(his_tier)
    if m is None or h is None or not (2 <= m <= 6 and 2 <= h <= 6):
        return {"rule": legitimacy_by_his_rank(m) + ("" if k == 1 else f", all {'doubled' if k == 2 else 'tripled'} in this holy war")}
    return {"you_win": k * _gain(m, h), "you_lose": 0, "he_gains_if_you_lose": k * _gain(h, m),
            "not_in_it": "a nomadic winner gets half again as much; the winner of a war over the Byzantine Empire 1000 more"}
