"""A faction's demand to the seat's ruler, before and after it arrives.

The game's AI answers a faction's demand for an AI-run ruler (a test run, 1079.11.13: a
populist faction's letter, `faction_demand.1001`, answered "grant independence", and its
leader took every title). A faction presses its demand by sending its target a letter event
(each type's `demand = { ... trigger_event = <event> }` in common/factions/*.txt); the AI picks
one of its options inside the same call. So the seat answers
in advance, with the levers it already has: `do(intent="event_rule")` for that letter's event,
or `do(intent="faction", args={action: "respond_demand", response: "refuse"})` for every
faction's letter. Refusing starts the faction's war on the ruler.

This module reads, from the game's own files, which letter each faction type sends and its
options (key, and whether it refuses: the bridge's rule, bridge/include/faction_demand.h), and
turns the bridge's query_faction_threat read into two news rows:

* `factions_against_you`: a faction aimed at the ruler that is new, changed its threat level,
  or stands high or critical (its AI leader may press now): discontent of 100, its power
  against the ruler's, who answers it now, and the
  levers. No answer is offered ahead of the other.
* `faction_demands_answered`: each demand letter answered since the last read (the bridge
  records every one for a controlled ruler): the answer, what the AI would have picked, who
  decided (event_rule / respond_demand / ai), and what follows.

Nothing here is guessed: an unread file or read says `unread` with the reason.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Optional

import event_twins as _twins
import faction_threshold as _ft
import game_text as _GT
import played_reach
import reopened
import seat_events as _SE

#: the bridge's rule (faction_demand.h is_refuse_key / is_accept_key)
_PREFIX = "FACTION_DEMAND_"


def is_refuse_key(k: Any) -> bool:
    return isinstance(k, str) and k.startswith(_PREFIX) and (k.endswith("_REFUSE") or k.endswith("_REFUSE_ADMIN"))


def is_accept_key(k: Any) -> bool:
    return (isinstance(k, str) and k.startswith(_PREFIX) and not k.endswith("_OPT")
            and "_ACCEPT" in k and "_ACCEPTED" not in k)


REFUSE_MEANS = "refusing starts the faction's war on your ruler (its casus belli); accepting grants its demand"



# ── a small reader for the game's script files ─────────────────────────────────
_TOK = re.compile(r'"[^"]*"|[{}=]|[^\s{}="#]+|#[^\n]*')


def parse(text: str) -> list:
    """The file as nested [(key, value)], a value a token or a list (a block)."""
    toks = [t for t in _TOK.findall(text.lstrip("﻿")) if not t.startswith("#")]
    pos = 0

    def block() -> list:
        nonlocal pos
        out: list = []
        while pos < len(toks):
            t = toks[pos]
            if t == "}":
                pos += 1
                return out
            if pos + 1 < len(toks) and toks[pos + 1] == "=":
                pos += 2
                if pos < len(toks) and toks[pos] == "{":
                    pos += 1
                    out.append((t.strip('"'), block()))
                elif pos < len(toks):
                    out.append((t.strip('"'), toks[pos].strip('"')))
                    pos += 1
            elif t == "{":
                pos += 1
                out.append(("", block()))
            else:
                out.append(("", t.strip('"')))
                pos += 1
        return out
    return block()


def _walk(node: Any):
    if isinstance(node, list):
        for k, v in node:
            yield k, v
            yield from _walk(v)


def _name_key(opt: list) -> Optional[str]:
    """An option's name: `name = KEY`, or a dynamic name's last `desc = KEY` (its fallback:
    the bridge reads the same, faction_demand.h name_key)."""
    for k, v in opt:
        if k == "name":
            if isinstance(v, str):
                return v
            descs = [x for kk, x in _walk(v) if kk == "desc" and isinstance(x, str)]
            return descs[-1] if descs else None
    return None


_FILES: dict = {}


def _parsed(path: Path) -> list:
    if path not in _FILES:
        _FILES[path] = parse(_GT.read(path))
    return _FILES[path]


def letter_options(event: str) -> tuple[Optional[list], str]:
    """(options, "") for a demand letter: [{index, key, refuses}] in file order (the engine's
    option order); (None, why) when the files cannot say."""
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    if not found or root is None:
        return None, where or f"no file under the game's events/ defines {event}"
    try:
        tree = _parsed(root / where)
    except OSError as e:
        return None, f"{where} could not be read ({type(e).__name__})"
    for k, v in tree:
        if k == event and isinstance(v, list):
            opts = [v2 for k2, v2 in v if k2 == "option" and isinstance(v2, list)]
            return [{"index": i, "key": _name_key(o), "refuses": is_refuse_key(_name_key(o))}
                    for i, o in enumerate(opts)], ""
    return None, f"{where} names {event} but its block did not parse"


def _flat(node: Any, depth: int = 0) -> str:
    """A parsed block as script text (for the conditions an option is offered under)."""
    if not isinstance(node, list):
        return str(node)
    parts = []
    for k, v in node:
        if k == "":
            parts.append(_flat(v, depth + 1))
        elif isinstance(v, list):
            parts.append(f"{k} = {{ {_flat(v, depth + 1)} }}")
        else:
            parts.append(f"{k} = {v}")
    return " ".join(parts)


#: The blocks that keep the ruler himself as the one asked; any other block asks about someone else.
_SAME_SCOPE = {"AND": 1, "custom_description": 1, "custom_tooltip": 1, "OR": 1, "root": 1, "NOT": -1, "NOR": -1, "NAND": -1}


def _ai_opens(node: Any, sign: int = 1) -> bool:
    """Whether a condition can hold for an AI ruler where it fails for a player's: `is_ai = yes` asked for (or
    `is_ai = no` ruled out), or a branch only a player must pass. Scripted triggers are not followed."""
    limit_ai = False                        # an earlier trigger_if of this chain was for AI rulers
    for k, v in node if isinstance(node, list) else []:
        if k == "is_ai":
            if (v == "yes") == (sign > 0):
                return True
        elif k in ("trigger_if", "trigger_else_if", "trigger_else") and isinstance(v, list):
            if k == "trigger_if":
                limit_ai = False
            limit = next((x for kk, x in v if kk == "limit"), [])
            asked = [x for kk, x in _walk(limit) if kk == "is_ai"]
            if limit_ai or "no" in asked or _ai_opens([x for x in v if x[0] != "limit"], sign):
                return True
            limit_ai = limit_ai or bool(asked)
        elif k in _SAME_SCOPE and _ai_opens(v, sign * _SAME_SCOPE[k]):
            return True
    return False


def option_names(opt: list) -> set:
    """Every key an option goes by: `name = KEY`, and each text of a name given as blocks (one a variant)."""
    out: set = set()
    for k, v in opt:
        if k == "name":
            out |= {v} if isinstance(v, str) else {x for kk, x in _walk(v) if kk in ("text", "desc") and isinstance(x, str)}
    return out


#: The parts of an option that are not what choosing it does.
_NOT_EFFECT = frozenset({"trigger", "ai_chance", "name", "show_as_unavailable", "highlight_portrait", "reason", "flavor",
                         "skill", "trait", "clicksound", "fallback", "exclusive"})
_AI_EFFECTS: dict = {}


def _asks_ai(node: Any) -> bool:
    return any(k == "is_ai" for k, _v in _walk(node))


def _words(node: Any):
    """Every key and every plain value under `node`, a dotted one by its last part too (scope:x.some_value)."""
    for k, v in _walk(node):
        for w in (k, v) if isinstance(v, str) else (k,):
            yield w
            if "." in w:
                yield w.rsplit(".", 1)[1]
        for x in ([v] if isinstance(v, str) else [x for kk, x in v if kk in _STARTS[k]]) if k in _STARTS else ():
            if isinstance(x, str):
                yield f"start:{x}"
        if k.isupper() and isinstance(v, str):
            yield f"start:{v}"                  # an argument of a scripted effect, which may name what that starts


#: What an effect starts by name (played_reach.STARTS): such a name is `start:<name>` in _words, so a word that merely tests for
#: it does not count as starting it.
_STARTS, _STARTED = played_reach.STARTS, played_reach.STARTED


def ai_effects(root: Path) -> frozenset:
    """Every name of the game's script that asks whether someone is an AI's, itself or through what it uses or sets off:
    scripted effects, triggers and values, events and on_actions, and the stories, schemes, wars, interactions and
    activities they start. What only words or picks for the AI is left out (_SAID)."""
    if root not in _AI_EFFECTS:
        body: dict = {}
        for d in ("common/scripted_effects", "common/scripted_triggers", "common/script_values", "common/on_action", "events",
                  *_STARTED):
            for p in sorted((root / d).rglob("*.txt")):
                for k, v in parse(_GT.read(p)):
                    if isinstance(v, (list, str)) and k != "namespace" and k not in _OF_OTHERS:
                        body.setdefault(f"start:{k}" if d in _STARTED else k, []).append(("", _unsaid(v)))
        uses = {k: set(_words([(k + "=", v)])) & body.keys() for k, v in body.items()}
        found = {k for k, v in body.items() if _asks_ai(v)}
        users: dict = {}
        for k, c in uses.items():
            for x in c:
                users.setdefault(x, []).append(k)
        new = list(found)
        while new:
            for k in users.get(new.pop(), ()):
                if k not in found:
                    found.add(k)
                    new.append(k)
        _AI_EFFECTS[root] = frozenset(found)
    return _AI_EFFECTS[root]


#: Read, and not followed: the letter a refused peasant revolt sends to the ruler's vassals asks who runs each of them.
_OF_OTHERS = frozenset(("faction_demand.0099",))
#: What a block says or shows, or how the game's own AI picks: no effect of an act.
_SAID = frozenset(("ai_chance", "ai_will_do", "ai_check_interval", "ai_potential", "desc", "title", "theme", "left_portrait",
                   "right_portrait", "center_portrait", "lower_left_portrait", "lower_right_portrait", "lower_center_portrait",
                   "override_background", "widget", "picture", "weight_multiplier"))


def _unsaid(node: Any) -> Any:
    return [(k, _unsaid(v)) for k, v in node if k not in _SAID] if isinstance(node, list) else node


NOT_ITS_OPTION = "it is not one of the event's options"


_REACH: dict = {}


def reach(root: Path) -> played_reach.Reach:
    if root not in _REACH:
        _REACH[root] = played_reach.Reach(root, parse)
    return _REACH[root]


def window_shut(event: str, option: Any = None) -> Optional[str]:
    return window_terms(event, option)[0]


def window_terms(event: str, option: Any = None) -> tuple:
    """(why, needs). `why`: why a player's event window would not let him choose `option` (a key or an index; None = the event as a
    whole) though the game's check of the option's own trigger may pass it for our ruler; None when nothing in
    the files says so; files that do not read are a reason. The bridge asks that check of every option a rule takes (EVENT_OPTION_IS_AVAILABLE);
    what it does not cover is an event no player is shown and an option an AI ruler has and a player has not,
    or that the window hides beside another. An option whose effect asks anywhere whether someone is an AI's is refused
    too: a coronation's great feast costs an AI ruler 12 months' income and a player 18. Whom it asks is not told apart,
    so some that treat both alike are refused with them.
    `needs` is "" but with the switch for such acts on (reopened.ACTS), when the bridge has the ruler taken for a played one
    instead: "played", where the option's trigger or effect asks who runs him, "later" where an event it puts off asks it too.
    Then one that asks further on than the bridge follows (played_reach.LOST) is refused still, and one of an event that asked it
    already when it fired, before the answer."""
    acts = reopened.on(reopened.ACTS)
    if _twins.is_twin(event):
        return _twins.SAME_WORDS, ""
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    if found is False:
        return None, ""                           # no such event: the caller's own refusal says so
    unread = "the game's event files did not read here, so who may take it is not known"
    if found is None or root is None:
        return unread, ""
    try:
        body = next((v for k, v in _parsed(root / where) if k == event and isinstance(v, list)), [])
        ai_effects(root)
    except OSError:
        return unread, ""
    if ("hidden", "yes") in body:
        return "the game shows this event to no player", ""
    if _ai_opens(next((v for k, v in body if k == "trigger"), [])):
        return "the game may fire this event only because an AI rules here", ""
    if option is None:
        return None, ""
    opts = [v for k, v in body if k == "option" and isinstance(v, list)]
    mine = [o for i, o in enumerate(opts) if option in option_names(o) or option == i]
    if not mine:
        return NOT_ITS_OPTION, ""
    needs = ""
    has = lambda o, key: (key, "yes") in o                                          # noqa: E731
    for o in mine:
        trigger = next((v for k, v in o if k == "trigger"), [])
        if acts and ("is_ai", "yes") in trigger:
            return "the option is one for a ruler the game's AI runs, and not for a player", ""
        if _ai_opens(trigger):
            if not acts:
                return "the option can be open to an AI ruler where a player would not have it", ""
            needs = needs or "played"
        if has(o, "fallback") and len(opts) > 1:
            return "the window shows this option only when no other is open", ""
        if not has(o, "exclusive") and any(has(x, "exclusive") for x in opts):
            return "another option of this event, when open, hides this one", ""
        does = [x for x in o if x[0] not in _NOT_EFFECT]
        does = _unsaid(does)
        when = reach(root).when(does) if acts else ()
        if when or _asks_ai(does) or not ai_effects(root).isdisjoint(_words(does)):
            if not when or played_reach.LOST in when:
                return "what it does can differ for a ruler the game's AI runs", ""
            if reach(root).when([x for x in body if x[0] == "immediate"]):
                return "the event asked who runs its ruler when it fired, and what the option does asks it again", ""
            needs = "later" if played_reach.CHAIN in when or needs == "later" else "played"
    return None, needs


_LETTERS: dict = {}


def letters() -> tuple[Optional[dict], str]:
    """{faction type: demand letter event} from common/factions/*.txt: of the events a type's
    `demand` block fires, the one whose options include one refusal (a notice to the members
    is not the letter). (None, why) when the files are not readable here."""
    if "map" in _LETTERS:
        return _LETTERS["map"], _LETTERS["why"]
    root = _SE.game_dir()
    if root is None or not (root / "common" / "factions").is_dir():
        return None, "the game's faction files are not readable here (set CK3_GAME_DIR to the game/ folder)"
    out: dict = {}
    try:
        for f in sorted((root / "common" / "factions").glob("*.txt")):
            for ftype, body in _parsed(f):
                if not isinstance(body, list):
                    continue
                demand = next((v for k, v in body if k == "demand" and isinstance(v, list)), None)
                if demand is None:
                    continue
                fired = []
                for k, v in _walk(demand):
                    if k == "trigger_event" and isinstance(v, str):
                        fired.append(v)
                    elif k == "trigger_event" and isinstance(v, list):
                        fired += [x for kk, x in v if kk == "id" and isinstance(x, str)]
                for ev in fired:
                    opts, _ = letter_options(ev)
                    if opts and sum(1 for o in opts if o["refuses"]) == 1 and any(
                            is_accept_key(o["key"]) for o in opts):
                        out[ftype] = ev
                        break
    except OSError as e:
        return None, f"the game's faction files could not be read ({type(e).__name__})"
    _LETTERS.update(map=out, why="")
    return out, ""


# ── the game's demand clock ───────────────────────────────────────
#: common/defines/00_defines.txt NFaction and common/script_values/00_faction_values.txt +
#: common/scripted_modifiers/00_faction_modifiers.txt: faction_threshold.py has the rule by type (the power a faction needs,
#: none for peasants and nomads, and what a month does to its discontent).
#: At DISCONTENT_THRESHOLD 100 it can send its demand, whatever its power is then. The factions window shows the discontent,
#: its monthly change, the threshold and the months left (factions_view_l_english.yml).
DISCONTENT_THRESHOLD = 100
DEMAND_RULE = ("at the power it needs or over it, its discontent rises every month, under it it falls; at discontent 100 it can "
               "send its demand at any time. " + _ft.THRESHOLD_BASIS + ". Events can change its discontent too")


def faction_power(f: Any) -> Optional[float]:
    """A recorded case (faction 75 on 0887.07.17: query read power_ratio 107.38, inspect power_pct_of_liege
    51.78 "medium"; Pepin's faction read 47.8 and 53.7 "low"/"medium", then declared and won): THE faction power
    every reader reports, the number the game compares with the faction's power threshold: the faction's soldiers against
    the ruler's without them, x100 (the bridge's power_ratio, CalcPowerRatio's cached +0x98; 00_factions.txt
    ai_demand_chance: "faction_power > 110" is "10% stronger than liege"). The old power_pct_of_liege,
    power_ratio / (power_ratio + 100), is a share of the two together that never reaches 80 while the faction is
    under 4x the ruler: never the game's test (the bridge sends power_pct_of_liege = power_ratio, read only
    where a reply has no power_ratio). None when the read has no number."""
    if not isinstance(f, dict):
        return None
    for k in ("power_ratio", "power_pct_of_liege"):
        v = f.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return round(float(v), 2)
    return None


def demand_clock(f: Any) -> Optional[dict]:
    """{over_threshold (None: not settled), per_month (None: not settled), months_to_demand} by the rule of the faction's own
    type; months_to_demand is 0 at discontent 100, None while the discontent falls or its change is not settled. None when
    the discontent did not read, or the power of a type that needs one."""
    d = f.get("discontent") if isinstance(f, dict) else None
    over = _ft.over(f)
    if not isinstance(d, (int, float)) or isinstance(d, bool) or (over is None and faction_power(f) is None):
        return None
    rate = _ft.per_month(f)
    months = 0 if d >= DISCONTENT_THRESHOLD else \
        max(0, math.ceil((DISCONTENT_THRESHOLD - float(d)) / rate)) if rate is not None and rate > 0 else None
    return {"over_threshold": over, "per_month": rate, "months_to_demand": months}


def demand_when(f: Any) -> str:
    """When its demand can come, as the factions window counts it, in words that stay true at every type."""
    clock = demand_clock(f)
    if clock is None:
        return "not told: its discontent or power did not read"
    m = clock["months_to_demand"]
    if m == 0:
        return "its discontent is at 100: it can send its demand at any time"
    if m is not None:
        return (f"{'within ' if f.get('type') in _ft.MORE_A_MONTH else ''}about {m} month{'' if m == 1 else 's'} at this pace, "
                "then at any time")
    if clock["per_month"] is not None:
        return ("its power is under what it needs, so its discontent falls"
                + (", unless unrest in the realm outweighs that" if f.get("type") in _ft.MORE_A_MONTH else "")
                + "; its power and its threshold can change")
    return "not told: whether its power is under what it needs is not settled by what read here"


def crossed_threshold(was: dict, now: dict) -> bool:
    """The faction read under the power its demand needs before and at or over it now."""
    return _ft.over(was) is False and _ft.over(now) is True and not now.get("at_war")


def over_threshold(f: Any) -> bool:
    """The faction has the power its demand needs (peasants and nomads need none) and is not at war."""
    return isinstance(f, dict) and _ft.over(f) is True and not f.get("at_war")


#: what losing the faction's war does, by the faction's type: (its casus belli, what is plain in its file, the kinds that sentence
#: covers). The rest of the window's list stands behind it, named (order_effects.war_ending)
_WAR_LOST = {
    "claimant_faction": ("claimant_faction_war", ("its claimant takes the claimed titles from your ruler while he lives; they leave your line "
                                                  "when the claimant is not of it; your ruler loses 200 legitimacy"), ("legitimacy", "title")),
    "independence_faction": ("independence_faction_war", (
        "its members leave your realm, independent; your ruler loses 150 prestige and 100 legitimacy, and his crown authority, when he has "
        "any, falls one step"), ("legitimacy", "law", "prestige", "vassal")),
    "liberty_faction": ("liberty_faction_war", (
        "your ruler loses 500 prestige and 100 legitimacy, his crown authority, when he has any, falls one step, and each ruler who fought "
        "for the faction gains a hook on him, a favour he owes"), ("legitimacy", "law", "prestige", "hook")),
    "peasant_faction": ("peasant_war", "your ruler loses 200 legitimacy", ("legitimacy",)),
    "populist_faction": ("populist_war", ("the rebels take the land they rose for; your ruler loses 200 legitimacy and one level of "
                                          "prestige"), ("legitimacy", "prestige level", "title")),
    "burgher_autonomy_faction": ("burgher_war", (
        "each county that rose becomes a republic that governs itself, and may leave your realm; your ruler loses 350 prestige and "
        "100 legitimacy"), ("legitimacy", "prestige", "title")),
    "republic_popular_faction": ("peasant_war", "your ruler loses 100 legitimacy", ("legitimacy",)),
}


def _war_lost() -> dict:
    import order_effects as _oe  # noqa: PLC0415
    return {t: said + "; " + _oe.words({k: v for k, v in ((_oe.entry("war", cb + ":defender") or {}).get("victory") or {}).items()
                                        if k not in covers})
            for t, (cb, said, covers) in _WAR_LOST.items()}


#: Read by `war_lost` alone, which every door calls; shown.clean holds a sentence of it back anywhere else
IF_WAR_LOST = _war_lost()


def war_lost(f: Any) -> Optional[str]:
    """What losing this faction's war does, as the war's window lists it: only of a war that is being fought, None otherwise."""
    return IF_WAR_LOST.get(str(f.get("type"))) if isinstance(f, dict) and f.get("at_war") is True else None


#: what a faction wants, in the line of the factions window (localization <type>_short_effect_desc; the claimed title and the law
#: it names by the case stand here in general words)
WANTS = {"claimant_faction": "wants a title of yours for its claimant", "independence_faction": "wants independence from you",
         "liberty_faction": "wants to lower crown authority (tribal authority in a tribal realm)",
         "peasant_faction": "wants lower county control", "populist_faction": "wants independence from you",
         "burgher_autonomy_faction": "wants civic privileges from you",
         "republic_popular_faction": "demands that you address the grievances of the people"}
#: the levers in the 13 tools that act on a faction against the ruler and are proven live
#: (a start-audit census: respond_demand 10 applied; levers.md l10_factions_liege: imprison, gift)
LEVERS = ["imprison its leader (inspect factions: levers.imprison)",
          "a gift to its members (inspect factions: levers.gift)",
          "answer the demand before it comes: do faction respond_demand (accept grants it, refuse = its war)"]


# ── observe's news ─────────────────────────────────────────────────────────────
_ROW_KEYS = ("faction_id", "type", "leader_id", "discontent", "power_ratio", "ultimatum",
             "ai_press_chance_pct", "demand_cooldown_until", "at_war", "war_id", "county_count", "member_count", "power_threshold")


def snapshot_part(threat: Any) -> dict:
    """What news diffs of the ruler's factions: each faction's row, the standing answer, the
    demand letters answered (None when query_faction_threat did not answer)."""
    if not isinstance(threat, dict) or not isinstance(threat.get("factions"), list):
        return {"factions_against": None, "demand_response": None, "demands_answered": None}
    rows = {}
    for f in threat["factions"]:
        if isinstance(f, dict) and isinstance(f.get("faction_id"), int):
            rows[f["faction_id"]] = {k: f[k] for k in _ROW_KEYS if k in f}
    ans = threat.get("demands_answered")
    return {"factions_against": rows, "demand_response": threat.get("demand_response"),
            "demands_answered": [a for a in ans if isinstance(a, dict)] if isinstance(ans, list) else None}


def _who_answers(snap: dict) -> str:
    """Who answers a demand that has not come. Whether an event_rule of the seat's is on its letter is not said: that would
    tell which event the letter is."""
    resp = snap.get("demand_response")
    if resp in ("accept", "refuse"):
        return f"your standing answer: {resp} (do faction respond_demand)"
    if resp is None:
        return "unknown: the standing answer did not read"
    return ("the game's AI, for your ruler, unless an event_rule of yours covers its letter; do faction respond_demand "
            "answers every faction's")


DEMAND_WHEN_IT_COMES = "what its letter offers and does is shown when it comes"


def _threat_row(f: dict, snap: dict, why: str) -> dict:
    row = {"faction_id": f.get("faction_id"), "type": f.get("type"), "leader_id": f.get("leader_id"),
           "shown_because": why}
    if isinstance(f.get("discontent"), (int, float)):
        row["discontent"] = f"{round(float(f['discontent']), 1)} of 100 (at 100 its leader may press the demand)"
    if isinstance(f.get("power_ratio"), (int, float)):
        row["power_pct"] = round(float(f["power_ratio"]), 1)
        row["power_basis"] = ("the faction's soldiers against your ruler's without them, x100: 100 = as strong "
                              "as you")
    for k in ("ultimatum", "ai_press_chance_pct", "demand_cooldown_until", "at_war", "war_id"):
        if k in f and f[k] is not None:
            row[k] = f[k]
    # The strength ratio against the demand threshold, the game's clock to the demand and the levers that exist;
    # what losing its war does only while that war is fought
    clock = demand_clock(f)
    if clock is not None and not f.get("at_war"):
        row["demand_needs_power"] = _ft.needs_word(f)
        row["over_demand_threshold"] = clock["over_threshold"] if clock["over_threshold"] is not None else \
            "not settled by what read here"
        row["demand_in"] = demand_when(f)
        if _ft.rate_word(f):
            row["discontent_change"] = _ft.rate_word(f)
        row["demand_rule"] = DEMAND_RULE
    if (lost := war_lost(f)):
        row["if_war_lost"] = lost
    if f.get("type") in WANTS:
        row["wants"] = WANTS[f["type"]]
    row["demand"] = DEMAND_WHEN_IT_COMES
    row["answered_now_by"] = _who_answers(snap)
    row["refusing"] = REFUSE_MEANS
    if not f.get("at_war"):
        row["levers"] = LEVERS
    return row


def news_part(prev: dict, snap: dict) -> dict:
    import shown as _shown  # noqa: PLC0415
    out: dict = {}
    old, new = prev.get("factions_against"), snap.get("factions_against")
    if new is None:
        if prev.get("factions_against") is not None:
            out["factions_unread"] = ("query_faction_threat did not answer: the factions against your ruler "
                                      "and the demands answered are unknown, not none")
        return out
    if prev.get("actor_id") != snap.get("actor_id"):
        old = None                     # a new ruler: every faction against him is news
    rows = []
    for fid, f in sorted(new.items()):
        was = (old or {}).get(fid)
        if old is None or was is None:
            why = "new"
        elif crossed_threshold(was, f):
            why = f"it now has the power its demand needs ({_ft.needs_word(f)}): its discontent climbs"
        elif bool(was.get("at_war")) != bool(f.get("at_war")):
            why = "at war with you now" if f.get("at_war") else "its war is over"
        elif f.get("ultimatum") == "ai_may_press":
            why = "its leader can send the demand at any time"
        elif over_threshold(f):
            why = ("it needs no power to demand: its discontent climbs every month" if _ft.threshold(f)[1] <= 0 else
                   f"it has the power its demand needs ({_ft.needs_word(f)})")
        elif over_threshold(was) and _ft.over(f) is False:
            why = f"its power is under what its demand needs again ({_ft.needs_word(f)})"
        else:
            continue
        rows.append(_threat_row(f, snap, why))
    if rows:
        out["factions_against_you"] = rows
    ans = snap.get("demands_answered")
    if isinstance(ans, list):
        last = max([a.get("seq") or 0 for a in prev.get("demands_answered") or [] if isinstance(a, dict)] or [0])
        done = []
        for a in ans:
            if (a.get("seq") or 0) <= last:
                continue
            me = snap.get("actor_id")
            row = {k: a.get(k) for k in ("date", "event", "answered", "by", "refused")}
            _shown.note_picks({"picks": [{"character_id": me, "event": a.get("event"), "applied": {"key": a.get("answered")}}]})
            row["options"] = _shown.tell(me, a.get("event"), a.get("options"), a.get("answered"))
            # A rule whose option the game did not offer: which was wanted and that the
            # AI's answer was applied (the bridge's record says by=ai; the pick record says the rest)
            pk = next((p for p in snap.get("event_picks") or [] if isinstance(p, dict)
                       and p.get("event") == a.get("event") and p.get("date") == a.get("date")
                       and p.get("answered_by") in ("ai", "event_rule_else")), None)
            if pk is not None:
                said: dict = {}
                used = _SE._rule_used(pk, _shown.rule_on(me, a.get("event")), row["options"], said)
                if used is False:
                    row.update({k2: said[k1] for k1, k2 in (("rule_wanted", "rule_wanted"), ("why", "rule_why")) if k1 in said})
                row["by"] = "ai" if pk.get("answered_by") == "ai" else "event_rule" if used else "event_rule_else"
            if a.get("refused"):
                # run f2 (1070.10.28): 32110's peasant war started and ended between two reads, so
                # wars_started never listed it; the row says what follows, not where it shows
                row["then"] = ("refused: the faction declared its war on your ruler at once (its casus belli); "
                               "a war that started and ended between two reads is in no wars_started row")
            else:
                row["then"] = f"granted: {a.get('answered')}"
            done.append(row)
        if done:
            out["faction_demands_answered"] = done
    return out


# ── the factions a VASSAL ruler is in ───────────────────────────────────────────────────
#: The game's AI may put a vassal ruler into a faction against his liege, and a faction he LEADS fights its war,
#: when its demand is refused, with him as its attacker (common/scripted_effects/00_faction_effects.txt
#: faction_start_war): a war he declared. Read from the bridge's query_factions on the liege (the member ids the
#: game keeps; factions.py confirms its writes with the same read). Built, not proven live on a vassal's observe.
#: An independent ruler (liege 0) is in no faction: the caller passes NO_LIEGE and nothing is read.
NO_LIEGE: dict = {"factions": []}
_MEMBER_KEYS = ("faction_id", "type", "leader_character_id", "discontent_pct", "ultimatum", "at_war", "war_id",
                "member_count")
JOINED = "joined since your last read"
FIRST = "a member at your first read"
LEADS = "your ruler leads it"
NOW_LEADS = "your ruler leads it now"
IF_REFUSED_LEADER = ("refused, its demand becomes a war on your liege with its leader as attacker: led by your "
                     "ruler, that war is one he declared")
IF_REFUSED_MEMBER = ("refused, its demand becomes a war on your liege led by {leader}; you fight in it on his side, "
                     "and if he leaves or dies a member may come to lead it")


def member_part(liege_factions: Any, actor_id: Any) -> dict:
    """{factions_in: {faction_id: row} of the factions aimed at the liege whose member ids hold the actor (None when
    the read did not answer), factions_in_unread: [faction_id] whose member list did not read}."""
    if not isinstance(liege_factions, dict) or not isinstance(liege_factions.get("factions"), list) or not actor_id:
        return {"factions_in": None, "factions_in_unread": None}
    rows, unread = {}, []
    for f in liege_factions["factions"]:
        if not isinstance(f, dict) or not isinstance(f.get("faction_id"), int):
            continue
        mem = f.get("members")
        leads = f.get("leader_character_id") == actor_id
        if isinstance(mem, list):
            inside = actor_id in mem or leads
        elif leads:
            inside = True
        else:
            if (f.get("member_count") or 0) > 0:
                unread.append(f["faction_id"])
            continue
        if inside:
            rows[f["faction_id"]] = {k: f[k] for k in _MEMBER_KEYS if k in f}
    return {"factions_in": rows, "factions_in_unread": unread}


def _member_row(f: dict, me: Any, why: str) -> dict:
    leads = f.get("leader_character_id") == me
    row = {"faction_id": f.get("faction_id"), "type": f.get("type"), "you_lead": leads, "why": why}
    if not leads:
        row["leader_id"] = f.get("leader_character_id")
    if isinstance(f.get("discontent_pct"), (int, float)):
        row["discontent"] = f"{round(float(f['discontent_pct']), 1)} of 100 (at 100 its leader may press the demand)"
    for k in ("ultimatum", "at_war", "war_id"):
        if f.get(k) is not None:
            row[k] = f[k]
    row["if_refused"] = (IF_REFUSED_LEADER if leads
                         else IF_REFUSED_MEMBER.format(leader=f.get("leader_character_id")))
    row["next"] = {"tool": "do", "args": {"intent": "faction", "args": {"action": "leave",
                                                                         "faction_id": f.get("faction_id")}}}
    return row


def member_news(prev: dict, snap: dict) -> dict:
    """`factions_you_are_in`: a membership new since the last read, and every faction the ruler leads at every read;
    `factions_left`: the ids he is no longer in; an unread membership is said, never read as none."""
    out: dict = {}
    new, me = snap.get("factions_in"), snap.get("actor_id")
    if snap.get("factions_in_unread"):
        out["factions_you_are_in_unread"] = ("the member lists of factions " + ", ".join(
            str(x) for x in snap["factions_in_unread"]) + " did not read: whether your ruler is in them is unknown")
    if new is None:
        if prev.get("factions_in") is not None:
            out["factions_you_are_in_unread"] = ("query_factions on your liege did not answer: the factions your "
                                                 "ruler is in are unknown, not none")
        return out
    old = prev.get("factions_in") if prev.get("actor_id") == me else None
    rows = []
    for fid, f in sorted(new.items()):
        was = (old or {}).get(fid)
        leads = f.get("leader_character_id") == me
        if was is None:
            why = FIRST if old is None else JOINED
        elif leads:
            why = LEADS if was.get("leader_character_id") == me else NOW_LEADS
        else:
            continue
        rows.append(_member_row(f, me, why))
    if rows:
        out["factions_you_are_in"] = rows
    left = sorted(fid for fid in (old or {}) if fid not in new)
    if left:
        out["factions_left"] = left
    return out
