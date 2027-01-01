"""What the game's window shows a player before he starts to befriend, seduce or court someone, for the seat.

One script that changes nothing (bridge/include/scheme_window.h) has the game work out the scheme's own prediction and writes
marks: the steps of the five words the sum reaches, the named parts and which way each pulls, secret or open, which schemes of the
same kind run, and what it costs. With them comes what the game's own functions for that window say: how long it takes (takes) and
the one running scheme it would end (replaces; bridge/src/scheme_engine.cpp scheme_before_start). This module puts both into words.
A field that was not answered says that it was not read; without the predicted difficulty the scheme is not opened
(redesign._unchecked_lever_guard, and the bridge door).

The number behind the word is shown in the game's debug mode only, and is not told. The window rounds the length to whole months
("11 months"); the exact days stand in the bridge's reply (phase_days) for a test, and are not told either. "Scheme Modifiers" is one line in the window
whatever stands behind it, and one line here.
"""
from __future__ import annotations

from typing import Any, Optional

import reopened

#: localization schemes_l_english.yml scheme_odds_prediction_level_*, in the order of the steps (defines
#: DEFAULT_ODDS_PREDICTION_LEVEL_BREAKPOINTS)
WORDS = ("Very Hard", "Hard", "Moderate", "Easy", "Very Easy")
STEPS = (10, 20, 30, 40)

#: scheme_odds.*, as the window names each part
PARTS = {
    "OPINION": "their opinion of you", "TIER": "their title's rank",
    "SPYMASTER": "you are their spymaster", "LIEGE_SPYMASTER": "you are their liege's spymaster",
    "HOST_SPYMASTER": "you are their host's spymaster", "GUARDIAN": "you are their guardian", "DIARCH": "you are their diarch",
    "LIEGE": "you are their liege", "COUNCILLOR": "you are their councillor", "LOVER": "you are their lover",
    "SPOUSE": "you are their spouse", "CONSORT": "you are their consort", "FAMILY": "you are their close family",
    "OWN_SKILL": "your {skill}", "THEIR_SKILL": "their {skill}", "MODIFIERS": "Scheme Modifiers",
    "LUST_DEMON": "Claimed Possession by Lust Demons",
    "SAME_SIDE": "you are both on one side, both Guelph or both Ghibelline",
    "OTHER_SIDE": "one of you is Guelph and the other Ghibelline",
    "POLYAMORY": "a tenet of your rite helps courting and seducing",
}
SKILL = {"befriend_interaction": "diplomacy", "court_interaction": "diplomacy", "seduce_interaction": "intrigue"}
TYPE = {"befriend_interaction": "befriend", "court_interaction": "courting", "seduce_interaction": "seduce"}

TAKES_NOT_READ = ("not read: the window shows how long it will take, and the game did not give it here. Once it runs, "
                 "inspect(subject='schemes') shows its progress and goal")
REPLACES_NOT_READ = ("not read: the window warns when the new scheme puts an end to a running one of the same kind, and names it. You run "
                     "{runs}; expect that one may end")
UNREAD = ("what the game's window shows a player before he starts this (the predicted difficulty and its reasons) was not read ({why}), so "
          "it is not opened: a player would know it before he tries. Nothing was sent")
#: The bridge's own words for why, in plain ones.
WHY = {
    "scheme_closed": "the game's side of this toolkit was started without the switch for it",
    "unknown_template": "the game's side of this toolkit was started without the switch for it, or is an older one",
    "scheme_files_changed": "the game's own files for this scheme are not the ones this toolkit was written for",
    "asked_as_played_unavailable": "this build cannot have the game judge it as for a played ruler",
}
SEDUCE_REFUSED = {
    "seduce_places_not_found": ("the two places of the game's own script where seducing treats a ruler its AI runs unlike a player were not "
                                "found, so your chance would be wrong and you could not stop at the end. Seducing is closed in this game"),
    "seduce_places_not_looked_for_yet": ("the two places of the game's own script where seducing treats a ruler its AI runs unlike a player are "
                                         "still being looked for; it takes seconds. Ask again"),
    "seduce_places_not_for_this_ruler": "this ruler is not yet among those the game's script is answered for as a player; ask again after a day",
    "seduce_not_switched_on": "the game's side of this toolkit was started without the switch for it",
}


def likelihood(marks: set) -> Any:
    """The window's word; both words where the sum lies on a step (which side the window counts it to is not known); None unread."""
    if "READ" not in marks:
        return None
    at = [f"ODDS_FROM_{s}" in marks for s in STEPS]
    over = [f"ODDS_OVER_{s}" in marks for s in STEPS]
    if at != sorted(at, reverse=True) or over != sorted(over, reverse=True) or any(o and not a for a, o in zip(at, over)):
        return None                                                   # marks that contradict each other are no reading
    low, high = sum(over), sum(at)
    return WORDS[low] if low == high else f"{WORDS[low]} or {WORDS[high]}"


def takes(raw: dict) -> str:
    """The window's Phase Length in the game's own words. A scheme of these three has one phase: it is how long the whole takes."""
    t = raw.get("takes")
    return t.strip() if isinstance(t, str) and any(c.isdigit() for c in t) else TAKES_NOT_READ


def replaced(raw: dict, runs: list) -> Any:
    """What the window's warning names: the one running scheme that ends, by its kind and its target. The window shows no warning
    when none ends. `runs` are the kinds the script saw running: an answer they contradict is no reading."""
    r = raw.get("replaces", "unread")
    if r is None:
        return "nothing: none of the schemes you run ends" if runs else "nothing: you run no personal scheme"
    if isinstance(r, dict) and r.get("type") in runs and r.get("target_id"):
        return {"scheme": r["type"], **{k: r[k] for k in ("target_id", "target_name") if r.get(k)},
                "what": "this scheme of yours ends when the new one starts"}
    if r == "unread" and not runs:
        return "nothing: you run no personal scheme"
    return REPLACES_NOT_READ.format(runs=", ".join(runs) or "none that was read")


MAY_END = ("starting this scheme may put an end to one you run: before_you_start.replaces says which. The game's window warns a player "
           "of it before he sends, so nothing was sent. Send again with args.confirm_ends_scheme=true to start it all the same")


def may_end_one(shown: Optional[dict]) -> bool:
    """Would the window warn, or is it not known that it would not?"""
    r = (shown or {}).get("replaces", "nothing")
    return not (isinstance(r, str) and r.startswith("nothing"))


def said(interaction: str, marks: Any, raw: Optional[dict] = None) -> Optional[dict]:
    """The window's fields from one read's marks and the reply they came with; None when the difficulty was not among them."""
    raw = raw or {}
    m = {x for x in (marks or ()) if isinstance(x, str)}
    word = likelihood(m) if interaction in TYPE else None
    if word is None or "PICKED" not in m:
        return None
    name = lambda p: PARTS[p].format(skill=SKILL[interaction])        # noqa: E731
    secret = True if "SECRET" in m and "OPEN" not in m else False if "OPEN" in m and "SECRET" not in m else "not read"
    runs = sorted(x.removeprefix("RUNS_").lower() for x in m if x.startswith("RUNS_"))
    costs = [f"{lvl.lower()} stress, for you are {trait.lower()}" for trait, _, lvl in
             (x.removeprefix("STRESS_").partition("_") for x in sorted(m) if x.startswith("STRESS_"))]
    if "SOULMATE" in m:
        costs.append("you betray your promise to your soulmate, whose opinion of you falls")
    out = {
        "predicted_difficulty": word,
        "because": {"helps": [name(p) for p in PARTS if f"P_{p}_HELPS" in m], "hurts": [name(p) for p in PARTS if f"P_{p}_HURTS" in m]},
        "takes": takes(raw),
        "secret": secret,
        "replaces": replaced(raw, runs),
        "costs": costs or "nothing beside a price named with this check",
    }
    if "NO_LOVER" in m:
        out["also"] = "you and they will not become lovers"
    return out


#: (ruler, target, interaction) -> the game's date his window was last read whole. The door sends none without it.
_READ: dict = {}


#: (ruler, target, interaction) -> the fields of his last reading, for the reply of the start itself; taken once.
_SHOWN: dict = {}


def take_shown(actor_id: Any, target_id: Any, interaction: str) -> Optional[dict]:
    name = interaction if interaction in reopened.SCHEMES else f"{interaction}_interaction"
    return _SHOWN.pop((actor_id, target_id, name), None)


def not_started(actor_id: Any, target_id: Any, interaction: str) -> None:
    """Read, told, and held back: the door asks for a new reading."""
    _READ.pop((actor_id, target_id, interaction), None)
    _SHOWN.pop((actor_id, target_id, interaction), None)


def read_on(actor_id: Any, target_id: Any, interaction: str) -> Optional[str]:
    return _READ.get((actor_id, target_id, interaction))


def key_of(params: Any) -> tuple:
    p = params if isinstance(params, dict) else {}
    num = lambda v: int(v) if str(v or "").strip().isdigit() else 0   # noqa: E731
    return num(p.get("actor_id") or p.get("character_id")), num(p.get("target_id")), str(p.get("interaction_type") or "")


def send_refused(params: Any) -> str:
    """Why the door does not send this one, else "": one of the three whose window was not read for him and her. Taken once."""
    k = key_of(params)
    if k[2] not in reopened.SCHEMES or _READ.pop(k, None) is not None:
        return ""
    return UNREAD.format(why="it was not asked for him right before")


async def window(script_write, actor_id: int, target_id: int, interaction: str, date: Any = None) -> tuple:
    """(fields, "") or (None, why): one read. `script_write` is redesign._script_write bound to its gateway."""
    key = (actor_id, target_id, interaction)
    _READ.pop(key, None)
    sent = await script_write("scheme_window", {"actor_id": actor_id, "target_id": target_id, "interaction_type": interaction})
    raw = sent.get("raw") if isinstance(sent.get("raw"), dict) else {}
    if raw.get("success") is not True:
        code = str(raw.get("reason") or raw.get("error") or "no answer")
        return None, WHY.get(code, code)
    # `picked`: how often the game's condition was answered with yes, of him alone (a character is known by his whole id). The
    # game asks it more than once in one run, so any count above none is he.
    if not isinstance(raw.get("picked"), int) or raw["picked"] < 1 or raw.get("target_id") != target_id:
        return None, "the game did not find them among the living"
    if sent.get("guard") != "ran":
        return None, "the game's log did not give the answer"
    fields = said(interaction, sent.get("marks"), raw)
    if fields is None:
        return None, "the game did not work it out"
    if len(_READ) > 256:
        _READ.clear()
        _SHOWN.clear()
    _READ[key] = str(date or "read")
    _SHOWN[key] = fields
    return fields, ""
