"""The seat's own events and gold reserve.

Events. The game's AI answers an AI ruler's event inside the turn, in the same call
that fires it: nothing waits for an answer. So a
seat answers IN ADVANCE: `do(intent="event_rule")` sets a standing rule the bridge's
event-option hook applies (bridge/include/event_rules.h). An event that has not come
to the seat, and a family of events, take a policy in general words alone: `decline`
(no option that takes gold) or `pay_up_to` (event_policy.py). An event that came takes
those too, and a rule by the options it was shown: `option` (always that option) or
`pay_if` (the named option when gold/prestige/piety covers `amount`, else the other).
No rule = the game's AI picks, unchanged. Every pick the
game makes for a watched ruler is recorded (event, options, the AI's own pick, the
option applied, gold at the pick) and shown in observe's news as `events_answered`.

Gold reserve. `do(intent="gold_reserve", args={"amount": N})` sets the ruler's AI
reserved-gold maximum (the game's `set_reserved_gold_maximum`) and, with
`move: true`, moves the gold held now into it (`move_budget_gold`). Income fills the
reserve first; the AI's budget-aware spending sees the other buckets. Forced charges
(an event option's price, a title's price, upkeep) still take reserved gold, last.

Windows: the event-option hook is refused there (the hook-target review), so
set_event_rule answers event_hook_not_installed.

AI veto. The game's AI posts four of its decisions for an AI-run ruler as
commands through one dispatch funnel: creating a title,
changing a law, hiring mercenaries, starting a construction. `do(intent="ai_veto",
args={"op": "set", "what": "create_title"})` makes the bridge drop that kind for the
seat's ruler before the game runs it; `clear` lets it through again. Every such post for a
controlled ruler is recorded with his gold at that moment and, for titles and laws, the
price the game reads for him; news shows the dropped ones (`ai_vetoed`, with the call that
does it yourself) and the ones that went through (`ai_acted`, with their price).

Two more kinds. `ally_call`: the AI's call_ally_interaction for the ruler (each ally who
joins a war you attack in costs prestige by his tier); the bridge tells its own sends (the
seat's do call_ally) from the AI's by the dispatch's return address and never drops them.
`perk`: the AI's lifestyle perk pick, so the points accumulate for do(intent="lifestyle",
args={"perk": key}) (the bridge's unlock_perk: the ruler's own point, the game's check).

And `decision`: the AI's decisions for the ruler (CExecuteDecisionCommand, posted by the
game's Decisions pass and its decision goal). In both run-eight arms the AI took
convert_to_local_culture_decision for the seat's ruler at 1,000 prestige. `keys` names the
decisions to drop (at most 8); none named drops every decision, which also drops the free
stress-relief decisions (stress_loss_*: 14 in the game's files, none with a cost) the AI uses to
keep its ruler's stress down, so the toolkit's own warning names the key. The seat's own
do take_decision is never dropped (the bridge marks its own post). Each row is priced from the
decision's cost block in the files (event_prices.decision_price), `unknown` where it is computed.
"""
from __future__ import annotations

import asyncio
import functools
import os
import re
from pathlib import Path
from typing import Any, Optional

import event_policy as _pol
import event_twins as _twins
import game_facts
import game_text as _GT
import reopened as _reopened

#: the ops and answers the bridge's set_event_rule takes (factions.cpp do_set_event_rule)
EVENT_RULE_OPS = ("set", "clear", "watch", "list")
EVENT_ANSWERS = ("option", "decline", "pay_if", "pay_up_to")
EVENT_CURRENCIES = ("gold", "prestige", "piety")
#: picks shown by op=list (the bridge keeps 64)
LIST_PICKS = 10
#: the bridge's refusal codes and their gates (the shared table resolves the rest)
REFUSALS = {
    "event_rules_disabled": "experimental_write_disabled",
    "event_hook_not_installed": "bridge_fault",
    "event_required": "missing_required_argument",
    "option_required": "missing_required_argument",
    "amount_required": "missing_required_argument",
    "bad_event_key": "invalid_argument",
    "bad_option_key": "invalid_argument",
    "option_not_for_a_player": "invalid_argument",
    "bad_option_index": "invalid_argument",
    "bad_currency": "invalid_argument",
    "bad_amount": "invalid_argument",
    "answer_must_be_option_decline_or_pay_if": "invalid_argument",
    "op_must_be_set_clear_watch_or_unwatch": "invalid_argument",
    "option_and_option_index_both_given": "invalid_argument",
    "too_many_seated": "watchlist_full",
    "too_many_rules": "watchlist_full",
    "no_rule_for_event": "already_in_that_state",
    "event_not_found": "name_not_found",
    "needs_two_options": "invalid_argument",     # Decline/pay_if on a 3+ option event
    "names_an_option": "invalid_argument",
    "policy_takes_no_option": "invalid_argument",
    "option_not_shown": "invalid_argument",
    "bad_else_option_key": "invalid_argument",
    "else_pays_gold": "invalid_argument",
    "rule_not_taken": "invalid_argument",
    "event_files_unread": "engine_unreachable",
    "letter_floor_unread": "engine_unreachable",
    "pays_letter_into_debt": "invalid_argument",
    "bad_reserve_amount": "invalid_argument",
    "bad_move": "invalid_argument",
    "no_ai_budget": "engine_unreachable",
    "no_core_data": "engine_unreachable",
}
# The bridge's set_ai_veto refusals (redesign._RAW_GATE mirrors them)
REFUSALS.update({
    "ai_veto_disabled": "experimental_write_disabled",
    "ai_veto_hook_not_installed": "bridge_fault",
    "what_required": "missing_required_argument",
    "what_must_be_create_title_law_mercenary_or_construction": "invalid_argument",
    "op_must_be_set_or_clear": "invalid_argument",
    "too_many_rulers": "watchlist_full",
    "not_a_controlled_character": "actor_not_claimed",
    "what_must_be_a_veto_kind": "invalid_argument",
    # A kind whose command vtable has no Windows anchor (legacy, faction); never on Linux
    "not_on_windows": "not_on_this_platform",
    "call_ally_interaction_unresolved": "engine_unreachable",
    "offer_vassalization_interaction_unresolved": "engine_unreachable",
    "declare_war_interaction_unresolved": "engine_unreachable",
    "call_in_interactions_unresolved": "engine_unreachable",
    "scheme_interactions_unresolved": "engine_unreachable",
    "revoke_title_interaction_unresolved": "engine_unreachable",
    "prisoner_interactions_unresolved": "engine_unreachable",
    "bad_spare_title_ids": "invalid_argument",
    "spare_keys_only_with_set_activity": "invalid_argument",
    "bad_spare_keys": "invalid_argument",
    "too_many_spare_titles": "invalid_argument",
    "keys_only_with_set_decision": "invalid_argument",
    "bad_decision_keys": "invalid_argument",
    "unknown_decision_key": "invalid_argument",
    "keys_would_narrow_every_decision": "invalid_argument",
    "too_many_decision_keys": "invalid_argument",
})
#: the ops the seat sends, and the kinds the bridge's table holds (bridge/include/ai_veto.h)
AI_VETO_OPS = ("set", "clear", "list")
AI_VETO_WHATS = ("create_title", "law", "mercenary", "construction", "ally_call", "perk", "decision", "vassal_offer",
                 "men_at_arms", "war", "court_type", "faction", "legacy", "call_in", "activity", "scheme",
                 "revoke_title", "prisoner")
#: (the seat set six vetoes on turn one and left out mercenary, which the notes listed; the AI hired a
#: company for about 149 gold in 1093 and the run ended 75 gold short of the kingdom): one call sets the kinds whose
#: drop costs the seat nothing but the AI's own pick. Each is something the game's AI does for the ruler that the seat
#: can do itself, and every Munster and Dublin run's evidence shows it spent gold or prestige, or (vassal_offer) gave
#: the realm away: law (crown authority, -140 to -502 prestige), mercenary (149-193 gold), construction (132-167
#: gold), create_title (a duchy into debt), men_at_arms (a mangonel regiment), vassal_offer (an
#: answered offer makes the ruler a vassal).
#: The interactions by which the game's AI gives a ruler's titles away (00_grant_titles_interaction.txt)
AI_GRANT_INTERACTIONS = ("grant_titles_interaction", "grant_vassal_interaction")
#: (at West Francia 867 the AI changed the court type for 500 prestige on the day it passed
#: crown_authority_1 for 792; prestige 986 -> -305 in three games): court_type joins the preset
#: (a seated run, West Francia 867: the AI bought two dynasty legacies for Charles, 867.04 and 885.10,
#: renown 1,578 -> 240; renown is what disinherit, denounce and legitimize cost): legacy joins the preset. Unlike the
#: other kinds the seat cannot buy a legacy itself (no call posts one): with the preset set none is bought until the
#: seat clears it (do ai_veto op=clear what=legacy), and the AI then picks the legacy
#: (1070.05.20: the AI took take_vow_of_poverty_decision for Murchad at -86 gold, -20% income for
#: the 18 years of debt that followed; the preset left decisions out): decision joins the preset, narrowed to the
#: decisions that cost gold (their cost block names gold: the bridge reads it at the post, gold_cost) and the two
#: decisions in the game's files that cost income and nothing else (SPENDING_DECISION_KEYS); the free stress-relief
#: decisions and the rest still pass
#: (1075.10-1076.02 and 1085: about 280 gold spent by activities the game's AI started for Brian, a
#: pilgrimage among them, while the kingdom waited only on gold): activity joins the preset. Every activity type in the
#: game's files (common/activities/activity_types) has a gold cost but the gruesome festival (prestige) and the
#: nomad's hunt (herd); the seat's own host_activity goes through the same AI pass, so the type it names is spared
AI_VETO_PRESETS = {"spending": ("law", "mercenary", "construction", "men_at_arms", "create_title", "vassal_offer",
                                "court_type", "legacy", "decision", "activity")}
#: The decisions the spending preset names beside the bridge's own gold rule. Which they are, and why, is this
#: server's own choice from the game's files and is not told to the seat (own_decision_keys)
SPENDING_DECISION_KEYS = ("take_vow_of_poverty_decision", "provide_for_the_poor_oath_decision",
                          "isolate_family_decision", "stress_loss_improvident_decision",
                          "stress_loss_profligate_decision")
SPENDING_DECISIONS = ("the decisions whose price is in gold, and a few this server adds of its own; a veto can be set "
                      "on any other decision by its key (what=decision, keys=[...])")
#: ruler -> the decision keys the seat named itself
_KEYS_ASKED: dict = {}


def own_decision_keys(me, keys) -> list:
    """The decision keys of a veto as the seat may read them: not those the preset added by itself."""
    mine = _KEYS_ASKED.get(me) or set()
    return [k for k in keys or [] if k not in SPENDING_DECISION_KEYS or k in mine]


#: The kinds the preset leaves out, and why (the reply and the news say it)
AI_VETO_LEFT_OUT = {
    "ally_call": "drops the AI's calls in your defensive wars too, which cost nothing (a defender's call has "
                 "prestige_if_joined 0); it saves prestige only in wars you attack",
    "perk": "spends lifestyle points, not gold or prestige; held points wait for do lifestyle perk=<key>",
    # A war is not spending; in a conquest goal the AI's own wars may be welcome
    "war": "drops the wars your ruler's AI declares on its own; your own declare_war is never dropped",
    # A faction costs nothing; a faction he leads declares its war as his (the Lorraine goal)
    "faction": "drops your ruler's AI joining or starting a faction; your own do faction is never dropped",
    # (an ally's two overseas wars, 1076-79 and 1082-85, joined by the AI, drained the purse)
    "scheme": "drops the schemes your ruler's AI starts on its own, which a player's ruler never does; your own are never dropped",
    "revoke_title": "drops your ruler's AI taking a title back from a vassal; your own are never dropped",
    "prisoner": ("drops what your ruler's AI does with a prisoner: a pardon, a release, a ransom, an execution, a harm; "
                 "your own are never dropped"),
    "call_in": "the toolkit keeps this veto closed: a player must answer a call to war, and pays to refuse it",
}
#: vassal_offer is ANOTHER ruler's offer of vassalage to yours (offer_vassalization_interaction: the AI may take
#: 5 to 10 days, ai_min_reply_days and ai_max_reply_days, and one was seen answered at once; no event reaches the seat); the veto drops the offer as it is sent
VASSAL_OFFER_SENT_BY = ("offered by another ruler's AI; your ruler's AI answers it itself (no letter "
                        "reaches you); with the veto set, later offers never reach him")
#: The decision veto's key list (bridge/include/ai_veto.h kMaxDecisionKeys, key characters)
DECISION_KEYS_MAX = 8
_DECISION_KEY_RE = re.compile(r"^[a-z0-9_]{1,63}$")
#: attempts shown by op=list (the bridge keeps 128 for every watched ruler)
LIST_ATTEMPTS = 10
#: what the seat does instead, per kind (the toolkit's own calls)
AI_VETO_YOURSELF = {
    "create_title": lambda key: {"tool": "do", "args": {"intent": "mint_title", "args": {"title_key": key}}},
    "law": lambda key: {"tool": "do", "args": {"intent": "change_law", "args": {"law": key}}},
    "perk": lambda key: {"tool": "do", "args": {"intent": "lifestyle", "args": {"perk": key}}},
    "decision": lambda key: {"tool": "do", "args": {"intent": "take_decision", "args": {"decision": key}}},
    "men_at_arms": lambda key: {"tool": "do", "args": {"intent": "men_at_arms", "args": {"action": "recruit",
                                                                                         "maa_type": key}}},
    # The three types host_activity puts to the AI (activities.ACTIVITIES); another type has no call
    "activity": lambda key: ({"tool": "do", "args": {"intent": "host_activity", "args": {"activity": key[9:]}}}
                             if key in ("activity_feast", "activity_hunt", "activity_pilgrimage") else None),
}
#: The bridge's cap on spared activity types per ruler (ai_veto.h kMaxActivitySpares)
ACTIVITY_SPARES_MAX = 4
ACTIVITY_SPARED = ("the activity veto lets {key} through: you put it to your ruler's AI (host_activity goes through "
                   "the same pass the veto watches); every other activity its AI starts is dropped")


async def activity_spare_params(gw, me: int, add: Optional[str] = None) -> dict:
    """The activity types the activity veto spares now (read back), with `add`, as set_ai_veto's spare_keys; {}
    when none. A set of the activity kind without them would forget the seat's own host_activity."""
    R = _R()
    cur = _veto_ruler(_d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me}))), me) or {}
    keys = [k for k in cur.get("activity_spare_keys") or [] if isinstance(k, str) and k]
    if add and add not in keys:
        keys = (keys + [add])[-ACTIVITY_SPARES_MAX:]
    return {"spare_keys": ",".join(keys)} if keys else {}


def call_ally_call(war_id, ally_id) -> dict:
    """The seat's own call of an ally the AI's call was dropped for."""
    return {"tool": "do", "args": {"intent": "call_ally", "args": {"war_id": war_id, "ally_id": ally_id}}}
AI_VETO_APPLIES = ("from now on, every time the game's AI sends this for your ruler, the bridge drops it before "
                   "the game runs it (as the game drops a refused command; nothing is paid). You can still do it "
                   "yourself: do mint_title for a title, do change_law for a law, do call_ally for an ally (your "
                   "own call is never dropped), do lifestyle perk=<key> for a perk, do take_decision for a "
                   "decision, do men_at_arms for a regiment, declare_war for a war. news ai_vetoed lists each "
                   "attempt with the price and "
                   "your gold then")
#: What a decision veto without keys drops
DECISION_ALL_NOTE = ("no keys: every decision of the game's AI for your ruler is dropped, whatever it costs or "
                     "brings; keys=[...] drops only those")
#: What a dropped perk pick leaves (re_lifestyle_perks.md §3: the AI spends a point some weeks after it appears: live)
PERK_VETO_NOTE = ("the game's AI spends a perk point on its own; with this veto the points stay "
                  "for you: do lifestyle perk=<key> (query lifestyle lists unlockable_now)")
#: What a dropped legacy leaves (no call of the toolkit buys one)
LEGACY_VETO_NOTE = ("the renown stays with your dynasty (disinherit, denounce and legitimize are paid from it); no "
                    "call buys a legacy yourself: do ai_veto op=clear what=legacy lets the game's AI buy its pick")
#: What the bridge does not price for these two kinds (the news prices a hired company
#: from its own read where it can: mercenary_price_estimate)
ACTED_PRICE_NOTE = {
    "mercenary": "the bridge does not read a hire's price; gold_at_attempt is your gold when the AI sent it",
    "construction": "the bridge does not read a building's price; gold_at_attempt is your gold when the AI sent it",
    "men_at_arms": "the regiment type was not read; gold_at_attempt is your gold when the AI sent it",
    "war": "the casus belli the AI picked is not read; target_id is the ruler it declared on",
    "faction": "nothing is paid; a faction he leads declares its war as his",
    "scheme": "what the scheme costs is not read; target_id is whom it aims at",
    "revoke_title": "what it costs is not read; target_id is whose title it takes",
    "prisoner": "what it brings or costs is not read; target_id is whom it is done to",
    "activity": ("the game charges an activity's gold when it starts; the purse reads it from gold_at_attempt to the "
                 "next read (in_this_step)"),
}
#: A court type's price is its cost block in the game's files (prestige add = 500 for most
#: types); the bridge names the type, the toolkit reads the price
COURT_TYPES_FILE = ("common", "court_types", "00_court_types.txt")


def court_type_price(key: Any) -> Optional[dict]:
    """{"prestige": N} from the court type's `cost = { prestige = { add = N } }` in the game's files; None unread."""
    root = game_dir()
    p = root.joinpath(*COURT_TYPES_FILE) if root else None
    if not isinstance(key, str) or not key or p is None or not p.is_file():
        return None
    text = _GT.read(p)
    m = re.search(rf"(?m)^{re.escape(key)}\s*=\s*\{{", text)
    if not m:
        return None
    nxt = re.search(r"(?m)^[a-z_]+\s*=\s*\{", text[m.end():])
    body = text[m.end(): m.end() + nxt.start()] if nxt else text[m.end():]
    c = re.search(r"cost\s*=\s*\{\s*prestige\s*=\s*\{\s*add\s*=\s*(-?\d+(?:\.\d+)?)", body)
    return {"prestige": float(c.group(1))} if c else None
#: (0869.05.07: the spending veto dropped the AI's creation of k_sweden at 152.73 gold, the title the
#: task counts when the game's AI creates it for the seat): the goal title, named by whoever starts this server (a
#: harness, from its task's target title), is never dropped by the create_title veto: the bridge lets that one title's
#: creation through (set_ai_veto spare_title_id). Unset: no title is spared, as before.
GOAL_TITLE_ENV = "CK3_GOAL_TITLE"
GOAL_SPARED = ("the game's AI may still create {key}, your goal title, for you: the create_title veto never drops it "
               "(every other title's creation is dropped)")
#: (1071.05-1072.05: the AI's d_leinster dropped three times at 191, 191 and 169 gold, the duchy
#: k_ireland's tier rule needed; it was never bought): the titles the goal's creation still needs are spared too
CHAIN_SPARED = ("the game's AI may still create {key}, your goal title, and {keys}, which its creation still needs "
                "({rule}): the create_title veto never drops them (every other title's creation is dropped)")
CHAIN_NOT_SPARED = ("this bridge spares one title only: the AI's creation of {keys}, which {goal} still needs, is "
                    "dropped (do mint_title creates them yourself)")
CHAIN_DROPPED = ("{key} is a title {goal}, your goal title, still needs ({rule}); this bridge's veto dropped the "
                 "AI's creation of it: do mint_title creates it yourself")
GOAL_DROPPED = ("the game's AI tried to create {key}, your goal title, for you and the create_title veto dropped it "
                "(this bridge does not spare it); do mint_title creates it yourself")
GOAL_PASSED = "the game's AI for your ruler: {key} is your goal title, which the create_title veto never drops"
GOAL_NOT_SPARED = ("this bridge cannot spare {key}, your goal title: the create_title veto drops the AI's creation of "
                   "it too (do mint_title creates it yourself)")


def goal_title() -> Optional[str]:
    """The goal title's key (CK3_GOAL_TITLE), or None."""
    k = (os.environ.get(GOAL_TITLE_ENV) or "").strip()
    return k if re.fullmatch(r"[a-z]_[a-z0-9_]+", k) else None


#: The bridge's cap on spared titles per ruler (ai_veto.h kMaxSpareTitles): the goal and 7 of its chain
SPARE_TITLES_MAX = 8
#: The last chain this server spared, per ruler id ({"key", "ids"}): the news re-sends it when it changes
SPARED_CHAIN: dict = {}
#: Every title this server has spared as the goal's chain, per ruler id (a post that passed while spared is
#: named so even after the chain was sent again: the creation itself meets the rule and empties the chain)
SPARED_EVER: dict = {}
CHAIN_PASSED = ("the game's AI for your ruler: {key} is a title {goal}, your goal title, needed (the create_title veto "
                "spared it)")


async def _goal_spare(gw, me: int = 0) -> Optional[dict]:
    """{key, title_id} of the goal title to spare, {key, unread} when its id did not read, None when none.
    With `chain` [{title_key, title_id}]: the titles the goal's creation still needs (redesign.goal_chain:
    the game's own tier rule, the goal's de-jure children of that tier not held), and `rule` its words."""
    key = goal_title()
    if key is None:
        return None
    import title_refs as _trefs  # noqa: PLC0415
    tid, _row, blk = await _trefs.resolve(gw, key)
    if not tid or blk is not None:
        return {"key": key, "unread": "its title id did not read"}
    out: dict = {"key": key, "title_id": tid, "chain": []}
    if me:
        ch = await _R().goal_chain(gw, me, key)
        out["chain"] = [{"title_key": t["title_key"], "title_id": t["title_id"]}
                        for t in ch.get("titles") or []][:SPARE_TITLES_MAX - 1]
        if ch.get("option"):
            o = ch["option"]
            out["rule"] = f"the game's tier rule asks {o['need']} {o['tier']} titles, you hold {o['have']}"
        if ch.get("unread"):
            out["chain_unread"] = ch["unread"]
    return out


def spare_params(spare: Optional[dict]) -> dict:
    """The set_ai_veto params that spare the goal title and its chain ({} when nothing is spared)."""
    if not (spare or {}).get("title_id"):
        return {}
    ids = [t["title_id"] for t in spare.get("chain") or [] if t.get("title_id")]
    return {"spare_title_id": spare["title_id"], **({"spare_title_ids": ",".join(str(i) for i in ids)} if ids else {})}


def _goal_spare_result(spare: Optional[dict], ruler: Optional[dict], me: int = 0) -> Optional[dict]:
    """The reply's words on the goal title, from the readback (spare_title_id); and its chain
    (spare_title_ids)."""
    if spare is None:
        return None
    got = (ruler or {}).get("spare_title_id")
    if not (spare.get("title_id") and got == spare["title_id"]):
        return {"title_key": spare["key"], "spared": False, "why": GOAL_NOT_SPARED.format(key=spare["key"]),
                **({"unread": spare["unread"]} if spare.get("unread") else {})}
    out = {"title_key": spare["key"], "title_id": got, "spared": True, "why": GOAL_SPARED.format(key=spare["key"])}
    chain = spare.get("chain") or []
    if chain:
        ids = (ruler or {}).get("spare_title_ids")
        back = set(ids) if isinstance(ids, list) else set()
        yes = [t["title_key"] for t in chain if t["title_id"] in back]
        no = [t["title_key"] for t in chain if t["title_id"] not in back]
        out["chain"] = {"spared": yes, **({"not_spared": no} if no else {})}
        if yes:
            out["why"] = CHAIN_SPARED.format(key=spare["key"], keys=", ".join(yes), rule=spare.get("rule") or "its tier rule")
        if no:
            out["chain"]["why"] = CHAIN_NOT_SPARED.format(keys=", ".join(no), goal=spare["key"])
        if me and yes:
            SPARED_CHAIN[me] = {"key": spare["key"], "ids": sorted(t["title_id"] for t in chain if t["title_id"] in back),
                                "keys": yes, "rule": spare.get("rule")}
            SPARED_EVER.setdefault(me, set()).update(yes)
    elif me:
        SPARED_CHAIN[me] = {"key": spare["key"], "ids": [], "keys": [], "rule": None}
    if spare.get("chain_unread"):
        out["chain_unread"] = spare["chain_unread"]
    return out


def chain_title_of(key: Any, me: Any) -> Optional[dict]:
    """The spared-chain record when `key` is a title the goal's creation still needs (as last spared)."""
    c = SPARED_CHAIN.get(me) if me else None
    return c if c and isinstance(key, str) and key in (c.get("keys") or []) else None


RESERVE_MAX = 100000      # script_templates.h kReserveMax
RESERVE_NOTE = ("a setting this toolkit gives the AI that runs your ruler, in no window of the game: income fills the reserve "
                "first, up to the amount set. Forced charges (an event option's price, a title's price, "
                "upkeep) still take reserved gold, last. Not a stop on the AI's purchases (it can hire a "
                "company while the reserve is set above the gold held); do ai_veto what=spending drops them")


def _R():
    import redesign  # noqa: PLC0415 — redesign imports this module
    return redesign


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _int(v) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    return None


# ── the game's event files ────────────────────────────────────────────────────
@functools.lru_cache(maxsize=8)
def _of_this_version(game: str) -> bool:
    return game_facts.version_of(Path(game)) in (None, game_facts.FACTS_FOR)


def game_dir() -> Optional[Path]:
    """The game's `game/` folder: CK3_GAME_DIR, else the Steam default; None when neither has an events folder. A
    folder that says it is another version than the rules here are for (game_facts.FACTS_FOR) is passed over: its
    prices are not the running game's."""
    for p in (os.environ.get("CK3_GAME_DIR"),
              str(Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game"),
              str(Path(os.environ.get("ProgramFiles(x86)") or "", "Steam", "steamapps", "common", "Crusader Kings III", "game"))):
        if p and (Path(p) / "events").is_dir() and _of_this_version(p):
            return Path(p)
    return None


_EVENT_CACHE: dict = {}
#: game folder -> {event: file}, read whole by the first rule (event_policy.warm)
_EVENT_INDEX: dict = {}


def index_events(root: Path) -> None:
    """Which file defines which event, for every event of the game at once."""
    out: dict = {}
    for f in sorted((root / "events").rglob("*.txt")):
        for m in re.finditer(r"^\s*([A-Za-z_]\w*\.[\w.]+)\s*=\s*\{", _GT.read(f), re.M):
            out.setdefault(m.group(1), f.relative_to(root).as_posix())
    _EVENT_INDEX[root] = out


def event_in_files(event: str) -> tuple[Optional[bool], str]:
    """(True, file) when an events/*.txt defines `event = {`; (False, "") when the
    files were read and none does; (None, why) when they could not be read."""
    if event in _EVENT_CACHE:
        return _EVENT_CACHE[event]
    root = game_dir()
    if root is None:
        return None, "the game's event files are not readable here (set CK3_GAME_DIR to the game/ folder)"
    if root in _EVENT_INDEX:
        where = _EVENT_INDEX[root].get(event)
        return (True, where) if where else (False, "")
    pat = re.compile(r"^\s*" + re.escape(event) + r"\s*=\s*\{", re.M)
    try:
        for f in sorted((root / "events").rglob("*.txt")):
            if pat.search(_GT.read(f)):
                _EVENT_CACHE[event] = (True, f.relative_to(root).as_posix())
                return _EVENT_CACHE[event]
    except OSError as e:
        return None, f"the game's event files could not be read ({type(e).__name__})"
    _EVENT_CACHE[event] = (False, "")
    return _EVENT_CACHE[event]


# ── reply shapes ──────────────────────────────────────────────────────────────
def _opt(ref: Any) -> Any:
    """{index, key} -> the key, else the index; None stays None."""
    if not isinstance(ref, dict):
        return None
    return ref.get("key") if ref.get("key") else ref.get("index")


#: Why a rule the seat holds did not answer an event that came
RULE_NOT_USED = "your rule was not used on this event; why is not told"
RULE_OPTION_NOT_OFFERED = "the game did not offer that option to your ruler"
EARLIER_RULE = "a rule set before this server started"
APPLIED_BY_AI = "the game's AI"
APPLIED_BY_ELSE = "your rule's else option"


#: An option the game names by how the event went has a name for each way; the bridge reads the first in the file alone
NAMES_BY_OUTCOME = ("an option here has several names, one for each way the event can go, and its first is given whichever way it "
                    "went: a name that speaks of success, failure or a fact does not say what happened")


def pick_row(p: dict) -> dict:
    """One recorded pick as the seat reads it, with the call that sets a rule for it. Whether a rule of the seat's was used is
    said here, in its own words and by the options shown."""
    import faction_letters as FL  # noqa: PLC0415 - faction_letters imports this module
    import shown as _sh  # noqa: PLC0415
    me, event = p.get("character_id"), p.get("event")
    _sh.note_picks({"picks": [p]})
    row = {"date": p.get("date"), "event": event,
           "options": _sh.tell(me, event, p.get("options"), _opt(p.get("applied"))),
           "applied": _opt(p.get("applied")), "rule": None}
    if _twins.is_twin(event):
        row["options_not_told"] = "the options and effects of this event are not told by this toolkit"
    elif any(_sh.named_by_outcome(event, k) for k in row["options"]):
        row["names"] = NAMES_BY_OUTCOME
    # of two events in the same words the one name told is asked for, or a rule on the other's would say which it was
    held = _sh.rule_on(me, _twins.TOLD_AS.get(event, event))
    used = _rule_used(p, held, row["options"], row)
    if p.get("by_faction_demand"):
        row["by"] = "faction_demand_response"
    if isinstance(p.get("gold"), (int, float)):
        row["gold_at_pick"] = round(float(p["gold"]), 2)
    cheaper = _priced_pick(row)
    # the call that answers it by name the next time: only where the seat was shown more than one option to choose between
    if used is not True and not p.get("rule") and event and len(row["options"]) >= 2:
        # A faction's demand is granted or refused: no ready call stands for one of the two
        row["next"] = {"tool": "do", "args": {"intent": "event_rule", "args": {
            "op": "set", "event": event, "answer": "option", "option": row["options"][0]}}}
        if any(FL.is_refuse_key(k) for k in row["options"]):
            row.pop("next")
            row["refusing"] = FL.REFUSE_MEANS
        elif family_of(event) in GUARD_FAMILIES and isinstance(row.get("applied"), str) and _shown_gold(event, row["applied"]):
            # an answer that took gold is said so, and the call guards the event's whole family
            row["applied_takes_gold"] = True
            row["next"] = guard_call(event)
            row["next_does"] = FAMILY_RULE
        elif cheaper is not None:
            # The rule that
            # takes the option costing the least prestige next time this event fires
            row["next"]["args"]["args"]["option"] = cheaper
        # an option the rule's own check does not take is offered as any other: a call left out would tell of the check
    return row


def _shown_gold(event: str, option: Any) -> bool:
    """Whether the option's tooltip, as told, takes gold from the ruler who answers."""
    import shown as _sh  # noqa: PLC0415
    return any(e.get("effect") in _TAKES_GOLD and e["on"] == "you" for e in _sh.option_shown(event, option))


def _rule_used(p: dict, held: Optional[tuple], options: list, row: dict) -> Optional[bool]:
    """Write into `row` whether a rule answered this pick: the rule in the seat's own words, rule_used, and when it was not
    used who answered. None when the seat held none and none was there."""
    import shown as _sh  # noqa: PLC0415
    if held is None and not p.get("rule"):
        return None
    name, rule = held or (None, None)
    row["rule"] = _sh.say(_sh.word(p.get("character_id"), name), rule) if held else EARLIER_RULE
    by = p.get("answered_by") if p.get("rule") else "ai"
    if by not in ("ai", "event_rule_else"):
        row["rule_used"] = True                  # its option, or the same as the AI's own pick, which is not told
        if held and rule.get("answer") == "pay_if" and "covered" in p:
            row["covered"] = p.get("covered")
        if p.get("covered") is False and held and rule["answer"] not in _pol.POLICIES \
                and _FLOORED.get((p.get("character_id"), p.get("event"))) is not None:
            # An always-pay rule declined the letter at fire time: the gold was below the top of its price
            g = round(float(p["gold"]), 2) if isinstance(p.get("gold"), (int, float)) else "unread"
            row["payment_refused"] = (f"your rule did not pay: it pays when your gold covers the most the letter can ask, and yours ({g}) "
                                      "did not, so it took "
                                      "the free option instead of paying into debt; args.debt=true pays at any gold")
        return True
    if held and rule["answer"] in _pol.POLICIES and by == "event_rule_else":
        row["rule_used"] = True                  # a policy names no option, so its second choice is as good as its first
        return True
    row["rule_used"] = False
    row["applied_by"] = APPLIED_BY_ELSE if by == "event_rule_else" else APPLIED_BY_AI
    row["why"] = RULE_NOT_USED
    if held and name == p.get("event") and rule.get("option") in options and rule["answer"] not in _pol.POLICIES:
        row["rule_wanted"] = rule["option"]
        if p.get("why") == "option_not_available" and rule["answer"] == "option":
            row["why"] = RULE_OPTION_NOT_OFFERED
    return False


def rule_answer_row(row: dict) -> dict:
    """A pick_row on which the seat held a rule, as the news' short row: who answered (your rule; its else option; the
    game's AI) and with which option."""
    out = {"date": row.get("date"), "event": row.get("event"), "applied": row.get("applied")}
    if row.get("rule_used"):
        out["by"] = "your rule"
    else:
        out["by"] = row.get("applied_by") or APPLIED_BY_AI
        out["why"] = row.get("why")
        if row.get("rule_wanted") is not None:
            out["rule_wanted"] = row["rule_wanted"]
    return out


def _priced_pick(row: dict) -> Optional[str]:
    """The prestige the applied option gives or takes (from the event's file), and, when it
    takes prestige, the option of the same event that takes the least (None when no other is cheaper or
    the files do not say). Only what the option's tooltip names whatever the moment (shown.option_shown)."""
    import shown as _sh  # noqa: PLC0415
    ev, applied, opts = row.get("event"), row.get("applied"), row.get("options") or []
    if not isinstance(ev, str) or not isinstance(applied, str):
        return None

    def prestige(o) -> Optional[float]:
        """The option's prestige by its tooltip; 0 when it names none, None when it names no amount."""
        ns = [e.get("amount") for e in _sh.option_shown(ev, o) if e["effect"] == "add_prestige" and e["on"] == "you"]
        return None if any(not isinstance(n, (int, float)) for n in ns) else sum(ns)
    mine = prestige(applied)
    if mine:
        row["prestige"] = mine
    if mine is None or mine >= 0:
        return None
    best, best_amount = None, mine
    for o in opts:
        n = prestige(o) if isinstance(o, str) and o != applied else None
        if n is not None and n > best_amount:
            best, best_amount = o, n
    if best is not None:
        row["cheaper_option"] = {"option": best, "prestige": best_amount,
                                 "basis": "prestige as each option's tooltip names it; nothing else is compared"}
    return best


#: the effects that take gold from the ruler who answers
_TAKES_GOLD = ("remove_short_term_gold", "remove_long_term_gold", "pay_short_term_gold", "pay_long_term_gold")


def _rules_of(raw: dict, me: int) -> Optional[list]:
    for s in raw.get("seats") or []:
        if isinstance(s, dict) and s.get("character_id") == me:
            return [r for r in s.get("rules") or [] if isinstance(r, dict)]
    return None


def _picks_of(raw: dict, me: int) -> list:
    return [p for p in raw.get("picks") or [] if isinstance(p, dict) and p.get("character_id") == me]


#: (a gold rule on court_chaplain_task.0301 left its 3-option variant 0302 to the AI, which paid
#: 90 gold at 48.85 on 1078.11.06): events that are one letter in several variants. A rule set on one is set on each,
#: the option matched by what it does (option_effects), never by its index
EVENT_VARIANTS = (("court_chaplain_task.0301", "court_chaplain_task.0302"),)
#: an option's statements that are not what it does (its name, the AI's weights, tooltips, conditional branches)
_NOT_EFFECTS = frozenset({"name", "ai_chance", "custom_tooltip", "trigger", "show_as_tooltip", "flavor",
                          "stress_impact", "stress_and_fulfillment_impact", "exclusive", "highlight_portrait", "clicksound", "fallback",
                          "show_as_unavailable", "if", "else", "else_if", "random", "random_list", "hidden_effect",
                          "trigger_event"})


def option_effects(event: str) -> Optional[list]:
    """[(option key, its unconditional effects as a sorted tuple)] in file order; None when the files cannot say.
    An option with no effect (a decline) has an empty tuple."""
    import faction_letters as FL  # noqa: PLC0415
    found, where = event_in_files(event)
    root = game_dir()
    if not found or root is None:
        return None
    try:
        tree = FL._parsed(root / where)
    except OSError:
        return None
    for k, v in tree:
        if k == event and isinstance(v, list):
            return [(FL._name_key(o), tuple(sorted((kk, FL._flat(vv) if isinstance(vv, list) else str(vv))
                                                   for kk, vv in o if kk not in _NOT_EFFECTS)))
                    for k2, o in v if k2 == "option" and isinstance(o, list)]
    return None


#: (a test run, 1073.05.27: pay_if gold>=87 on court_chaplain_task.0302 with else=0302.b, the duchy claim
#: letter, accepted with no warning; it paid 87 at 27.53 gold and 87 at -91.79): a statement in an option's body that
#: takes gold. The whole body is read (its `if` branches and hidden effects too): an option that pays only sometimes
#: still counts as paying
_PAYS_GOLD = re.compile(r"(?:remove|pay|charge|spend)\w*gold|\badd_gold\s*=\s*(?:-|\{[^{}]*?(?:multiply\s*=\s*-|"
                        r"subtract\s*=|value\s*=\s*-))")


def option_bodies(event: str) -> Optional[list]:
    """[(option key, its whole body as script text)] in file order; None when the files cannot say."""
    import faction_letters as FL  # noqa: PLC0415
    found, where = event_in_files(event)
    root = game_dir()
    if not found or root is None:
        return None
    try:
        tree = FL._parsed(root / where)
    except OSError:
        return None
    for k, v in tree:
        if k == event and isinstance(v, list):
            import event_prices as _ep  # noqa: PLC0415
            return [(_ep.option_key(o), FL._flat(o)) for k2, o in v if k2 == "option" and isinstance(o, list)]
    return None


def option_pays_gold(event: str, option: Any) -> Optional[bool]:
    """Whether `option` (its key, or its index) of `event` takes gold anywhere in its body; None when the files
    cannot say or the event has no such option."""
    bodies = option_bodies(event)
    if bodies is None:
        return None
    oi = _int(option)
    if oi is not None:
        body = bodies[oi][1] if 0 <= oi < len(bodies) else None
    else:
        body = next((b for k, b in bodies if k == option), None)
    return None if body is None else bool(_PAYS_GOLD.search(body))


def free_option(event: str) -> Optional[str]:
    """The one option of `event` that does nothing (pays nothing, takes nothing: a decline), else None."""
    eff = option_effects(event) or []
    free = [k for k, e in eff if not e and k]
    return free[0] if len(free) == 1 else None


def same_effect_option(event: str, option: Any, other: str) -> Optional[str]:
    """The option of `other` that does what `option` of `event` does (its unconditional effects), else None."""
    mine = dict(option_effects(event) or [])
    if not isinstance(option, str) or option not in mine:
        return None
    hits = [k for k, e in option_effects(other) or [] if e == mine[option] and k]
    return hits[0] if len(hits) == 1 else None


def variants_of(event: str) -> tuple:
    return next((tuple(e for e in fam if e != event) for fam in EVENT_VARIANTS if event in fam), ())


def variant_rule(event: str, other: str, rule: dict) -> Optional[dict]:
    """The rule `rule` (set_event_rule's params for `event`) as it reads on the variant `other`, its options
    matched by effect; None when an option has no match there."""
    out = {k: v for k, v in rule.items() if k not in ("event", "option", "option_index", "else")}
    out["event"] = other
    ans = rule.get("answer")
    if ans == "decline":
        # the other option of a two-option letter is its one free option: on the variant, that option by name
        fo = free_option(other)
        named = rule.get("option")
        if fo is None or (named is not None and named == free_option(event)):
            return None
        return dict(out, answer="option", option=fo)
    opt = rule.get("option")
    if opt is None and "option_index" in rule:
        eff = option_effects(event) or []
        oi = rule["option_index"]
        opt = eff[oi][0] if isinstance(oi, int) and 0 <= oi < len(eff) else None
    if opt is None and ans == "pay_if":
        eff = option_effects(event) or []
        opt = eff[0][0] if eff else None
    m = same_effect_option(event, opt, other)
    if m is None:
        return None
    out["option"] = m
    if ans == "pay_if":
        els = rule.get("else")
        e2 = same_effect_option(event, els, other) if els else free_option(other)
        if e2 is None:
            return None
        if len(option_effects(other) or []) != 2 or els:
            out["else"] = e2
    elif rule.get("else"):
        e2 = same_effect_option(event, rule["else"], other)
        if e2:
            out["else"] = e2
    return out


#: (ruler, event) -> the amount an always-pay rule was floored at (pick_row says so when it declines)
_FLOORED: dict = {}


def shut_rule(p: dict) -> Optional[str]:
    """Why an option a set_event_rule write can take is shut to a player, None when none is. What the bridge must do for them,
    with its switch on (faction_letters.window_terms), goes into the write as `needs`."""
    import faction_letters as FL  # noqa: PLC0415
    ev = p["event"]
    named = p.get("option") or p.get("option_index") or 0
    opts, _ = FL.letter_options(ev)
    takes = [named] if p.get("answer") == "option" else [o["index"] for o in opts or []] \
        if len(opts or []) == 2 else [named]
    p.pop("needs", None)
    for o in takes + ([p["else"]] if p.get("else") not in (None, "", "ai") else []):
        why, needs = FL.window_terms(ev, o)
        if why:
            return f"{o}: {why}"
        if needs and p.get("needs") != "later":
            p["needs"] = needs
    return None


async def _pays_claim_letter(event: str, option: Any) -> bool:
    """`option` of a chaplain's claim letter takes gold (its body, by the event file; the files unread, the
    first option, as letter_cost_warning reads it)."""
    import news as _N  # noqa: PLC0415
    if event not in _N.CLAIM_LETTERS:
        return False
    fp = option_pays_gold(event, option)
    if fp is None and option_bodies(event) is not None:
        return False                             # no option of this letter: nothing to floor, and the game's AI answers
    return fp if fp is not None else ((isinstance(option, str) and option.endswith(".a")) or _int(option) == 0)


# ── a guard over an event family (event="<namespace>.*") ──────────────────────
#: The bridge answers by event key only, so a rule protects gold only after its event has fired once and been
#: named. A family rule sets, before any of them fires, one rule on each event of a namespace whose options include
#: one that takes gold and one that does not (in a seated game the stress events stress_threshold.1001, .2311 and
#: .1721 each fired once, each a new key, and the game's AI answered each with the option that pays gold)
FAMILY_RE = re.compile(r"^([a-z][a-z0-9_]*)\.\*$")
#: The rules a seat may hold: its own, a family counted as one. (The bridge's table has the same number of places, which
#: event_policy fills from them: how many a family takes there is not told)
RULES_MAX = 32
#: The families whose gold-paying answer the news meets with the family guard's call: the stress events, whose
#: gold options buy nothing but a coping trait (any namespace can be guarded by the call itself)
GUARD_FAMILIES = ("stress_threshold.*",)
FAMILY_RULE = ("on each event of the family that has both an option that takes gold and one that does not: the first option in "
               "the window's order that takes no gold and that a player is offered, taken at every firing until the "
               "rule is cleared; when the game does not offer it then, the next such option. When it offers neither, "
               "the game's AI answers, and may pay. A rule of yours already on an event is kept. Which "
               "events these are is not told: news events_answered shows each when it comes")
_NAMESPACE_EVENTS: dict = {}


def namespace_events(ns: str) -> Optional[list]:
    """The events of namespace `ns` the game's events/ files define (`ns.<id> = {`), in file order; None when the
    files are not readable."""
    if ns in _NAMESPACE_EVENTS:
        return _NAMESPACE_EVENTS[ns]
    root = game_dir()
    if root is None:
        return None
    if root in _EVENT_INDEX:
        return [e for e in _EVENT_INDEX[root] if e.startswith(ns + ".")]
    pat = re.compile(r"^(" + re.escape(ns) + r"\.[a-z0-9_]+)\s*=\s*\{", re.M)
    out: list = []
    try:
        for f in sorted((root / "events").rglob("*.txt")):
            for m in pat.finditer(_GT.read(f)):
                if m.group(1) not in out:
                    out.append(m.group(1))
                    _EVENT_CACHE.setdefault(m.group(1), (True, f.relative_to(root).as_posix()))
    except OSError:
        return None
    _NAMESPACE_EVENTS[ns] = out
    return out


def gold_guard_choice(event: str) -> Optional[dict]:
    """What the policy "take no option that takes gold" is on one event, as the bridge's rule (event_policy.choice); None when
    there is nothing to guard or no rule can."""
    return _pol.choice(event, {"answer": "decline"})


def family_of(event: Any) -> Optional[str]:
    """The family call's event for an event whose namespace has a gold guard to set (`stress_threshold.*`), else
    None."""
    if not isinstance(event, str) or "." not in event:
        return None
    return event.split(".", 1)[0] + ".*"


def guard_call(event: Any) -> Optional[dict]:
    """The call that sets the gold guard on `event`'s family. Whether the event has a free option does not change it."""
    fam = family_of(event)
    if fam is None:
        return None
    return {"tool": "do", "args": {"intent": "event_rule", "args": {"op": "set", "event": fam, "answer": "decline"}}}


#: What the spending preset leaves to the event rules
SPENDING_EVENTS_ROW = {
    "not_covered": ("the game's AI answers your ruler's events itself, and some options take gold: a veto drops a "
                    "command, and an event's option is no command. An event_rule answers an event in advance; "
                    "event=\"<family>.*\" with answer=decline guards a whole family of events, met or not (the part "
                    "of an event's name before the dot, news events_answered)"),
    "guard_does": FAMILY_RULE,
}


# ── do(intent="event_rule") ───────────────────────────────────────────────────
#: Said of a rule with an option, an index, an else or another coin on an event that has not come, or on a family: by the
#: form of the call alone, in the same words whatever the name is
NAMES_AN_OPTION = ("an event that has not come to you, and a family of events, take a rule in general words alone, whatever the "
                   "name: answer=decline (take no option that takes gold), or answer=pay_up_to with amount=<the most gold to "
                   "pay> and keep=<the gold the purse must still hold after it> (0 when left out). No option, no else, no other "
                   "coin. When the event has come, news events_answered shows its options, and a rule may name one of them. "
                   "Nothing was set")
POLICY_TAKES_NO_OPTION = ("decline and pay_up_to take no option, no else and no coin but gold: they are rules in general words. "
                          "answer=option or answer=pay_if names an option of an event that has come. Nothing was set")
NOT_AN_OPTION_SHOWN = "that is not an option this event has shown you, by name or by place"
NOT_TAKEN = ("no rule was set: this toolkit does not take this one for the event. Why is not told, since it does not rest on "
             "anything the event has shown you")
NO_FREE_OPTION_SHOWN = "every option this event has shown takes gold, so there is none this rule could take. Nothing was set"
NOTHING_HELD = ("you hold no rule under that name, so none of yours was cleared. A rule set before this server started is "
                "cleared by this call too")


async def do_event_rule(gw, a: dict, character_id: int, actor) -> dict:
    """op=set {event, answer, option, else, currency, amount, keep}; op=clear {event}; op=watch
    (record every pick, no rule); op=list (the rules and the last picks). `event` is an event's key, a family,
    `<namespace>.*`, or a plain name (shown.PLAIN_NAMES). What is said of a rule on an event that has not come rests on the form of the call alone."""
    R = _R()
    import shown as _sh  # noqa: PLC0415
    import news as _N  # noqa: PLC0415
    me = character_id or R._as_int((actor or {}).get("id"))
    op = str(a.get("op") or ("set" if a.get("answer") else "list"))
    event, plain = _sh.named(a.get("event"))
    said_as = plain or event            # every reply names the event as the call did
    answer, option, else_ = a.get("answer"), a.get("option"), a.get("else")    # else: "ai" (default) or a second option
    currency, amount, keep = a.get("currency"), a.get("amount"), a.get("keep")

    def refuse(code: str, summary: str, fields=None, result=None):
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate=REFUSALS.get(code, "invalid_argument"), raw_reason=code,
                                                  summary=summary,
                                                  fix={"rejected_fields": fields} if fields else None),
                          bridge_health=gw.health)

    def done(result: dict) -> dict:
        return R.envelope("do", verdict="applied", actor=actor, game=gw.game(), bridge_health=gw.health,
                          result={"intent": "event_rule", "op": op, **result})

    if op not in EVENT_RULE_OPS:
        return refuse("op_must_be_set_clear_watch_or_unwatch", f"args.op is one of {', '.join(EVENT_RULE_OPS)}",
                      ["op"])
    if op == "list":
        raw = _d(R._unwrap_reply(await gw.read("query_event_rules", {"character_id": me})))
        if raw.get("success") is not True:
            return R.envelope("do", ok=False, actor=actor, game=gw.game(),
                              blocked=R.why_blocked("read_timeout", summary="query_event_rules did not answer",
                                                    raw_reason=str(raw.get("reason") or "no_reply")),
                              bridge_health=gw.health)
        picks = _picks_of(raw, me)
        return R.envelope("do", actor=actor, game=gw.game(), bridge_health=gw.health, result={
            "intent": "event_rule", "op": "list", "watched": _rules_of(raw, me) is not None, "rules": _sh.rules(me),
            "earlier_rules": _sh.EARLIER_NOTE,
            **({"not_set": "a read: no rule was set or changed. args.answer names what to answer"} if event else {}),
            "picks": [pick_row(p) for p in picks[-LIST_PICKS:]], "picks_total": len(picks),
            **({"options_note": _sh.OPTIONS_NOTE} if picks else {}),
            **({"event_shown": _sh.event_shown(me, event) or _sh.NOT_MET} if event else {}),
            "hook_installed": raw.get("hook_installed"),
            **({"disabled_by_env": True} if raw.get("disabled_by_env") else {})})

    # ── what the form of the call decides, whatever the event ──
    if op != "watch" and not event:
        return refuse("event_required", "args.event is an event's key, a family of events (<family>.*), or one of the plain names "
                      f"{_sh.PLAIN_NAMES_SAID}", ["event"])
    rule: dict = {}
    if op == "set":
        if answer not in EVENT_ANSWERS:
            return refuse("answer_must_be_option_decline_or_pay_if",
                          f"args.answer is one of {', '.join(EVENT_ANSWERS)}", ["answer"])
        rule["answer"] = answer
        if answer in ("pay_if", "pay_up_to"):
            if _int(amount) is None:
                return refuse("amount_required", f"{answer} needs args.amount (whole gold"
                              + (", prestige or piety)" if answer == "pay_if" else ", the most to pay)"), ["amount"])
            kept = 0 if keep is None or answer == "pay_if" else _int(keep)
            if kept is None or not 0 <= _int(amount) <= _pol.AMOUNT_MAX or not 0 <= kept <= _pol.AMOUNT_MAX:
                return refuse("bad_amount", f"args.amount and args.keep are whole numbers from 0 to {_pol.AMOUNT_MAX}",
                              ["amount", "keep"])
            rule["amount"] = _int(amount)
            if answer == "pay_up_to":
                rule["keep"] = kept
        if event_in_files(_N.CLAIM_LETTERS[0])[0] is None:
            # the files are not readable at all: said of every event alike
            return refuse("event_files_unread", "the game's event files did not read, so no rule can be checked, whichever the "
                          "event. Nothing was set; ask again", ["event"])
        if _sh.twin_met(me, event):
            return refuse("option_not_for_a_player", f"{_twins.SAME_WORDS}. Nothing was set", ["event"])
        policy, came = answer in _pol.POLICIES, _sh.met(me, event)
        named = option is not None or else_ not in (None, "", "ai") or (policy or not came) and (
            currency not in (None, "", "gold") or a.get("debt") is True)
        if not came and (named or not policy):
            return refuse("names_an_option", NAMES_AN_OPTION, ["event", "answer", "option", "else", "currency", "debt"])
        if policy and named:
            return refuse("policy_takes_no_option", POLICY_TAKES_NO_OPTION, ["option", "else", "currency", "debt"])
        if event not in _sh.own_rules_of(me) and len(_sh.own_rules_of(me)) >= RULES_MAX:
            return refuse("too_many_rules", f"you hold {RULES_MAX} rules, a family counted as one, which is the most. Nothing "
                          "was set; op=clear gives one up", ["event"])

    # ── what the bridge can do for this ruler, asked before anything is looked up ──
    code = await _pol.watch(gw, me)
    if code:
        return refuse(code, f"the bridge refused: {code}",
                      result={"intent": "event_rule", "op": op, "raw": {"success": False, "reason": code}})
    if op == "watch":
        return done({"rules": _sh.rules(me)})
    await asyncio.to_thread(_pol.warm)
    if op == "clear":
        held = _sh.forget_asked(me, event)
        _pol.drop_explicit(me, event)
        for ev in (event,) + variants_of(event):
            _FLOORED.pop((me, ev), None)
        await _pol.put(gw, me, cleared=event)
        if not held:
            return refuse("no_rule_for_event", NOTHING_HELD, ["event"], result={"intent": "event_rule", "op": op,
                                                                                "rules": _sh.rules(me)})
        return done({"cleared": said_as, "rules": _sh.rules(me)})
    if policy:
        if came:
            # he has seen its options: what cannot be kept on them is said now
            if _pol.guards(event) and _pol.choice(event, rule) is None:
                seen = _sh.seen(me, event)
                all_gold = bool(seen) and all(_shown_gold(event, o) for o in seen)
                return refuse(*(("else_pays_gold", NO_FREE_OPTION_SHOWN) if all_gold else ("rule_not_taken", NOT_TAKEN)),
                              ["answer"], result={"intent": "event_rule", "event_shown": _sh.event_shown(me, event)})
        for ev in (event,) + variants_of(event):
            _FLOORED.pop((me, ev), None)
        _pol.drop_explicit(me, event)
        _sh.note_asked(me, event, rule, plain)
        await _pol.put(gw, me)
        return done({"event": said_as, "rule": _sh.say(said_as, rule), "does": _sh.POLICY_DOES[answer], "told": _sh.POLICY_TOLD,
                     "rules": _sh.rules(me), **({"event_shown": _sh.event_shown(me, event)} if came else {})})
    return await _rule_by_option(gw, a, me, event, rule, refuse, done, plain)


async def _rule_by_option(gw, a: dict, me: int, event: str, rule: dict, refuse, done, plain=None) -> dict:
    """op=set answer=option | pay_if on an event that came: only the options it was shown exist here, by name or by their
    place among those shown. A refusal gives its reason when what was shown holds it, and says that it is not told when not."""
    R = _R()
    import shown as _sh  # noqa: PLC0415
    import news as _N  # noqa: PLC0415
    answer, currency = rule["answer"], a.get("currency") or "gold"
    seen, shown_now = _sh.seen(me, event), {"intent": "event_rule", "event_shown": _sh.event_shown(me, event)}

    def one(x: Any) -> Optional[str]:
        i = _int(x)
        if i is not None:
            return seen[i] if 0 <= i < len(seen) else None
        return x if isinstance(x, str) and x in seen else None
    said = f"; the options shown: {', '.join(seen) or 'none'}. Nothing was set"
    if answer == "option" and a.get("option") in (None, ""):
        return refuse("option_required", f"answer=option names one of the options shown{said}", ["option"], shown_now)
    if a.get("option") in (None, ""):
        gold = [o for o in seen if _shown_gold(event, o)]
        option = gold[0] if len(gold) == 1 else seen[0] if seen else None
    else:
        option = one(a.get("option"))
    if option is None:
        return refuse("option_not_shown", NOT_AN_OPTION_SHOWN + said, ["option"], shown_now)
    given_else = a.get("else") if a.get("else") not in (None, "", "ai") else None
    els = one(given_else) if given_else is not None else None
    if given_else is not None and els is None:
        return refuse("option_not_shown", NOT_AN_OPTION_SHOWN + said, ["else"], shown_now)
    if els == option:
        return refuse("bad_else_option_key", f"args.else is 'ai' (the default) or another option than the rule's own{said}",
                      ["else"], shown_now)
    if answer == "pay_if":
        if currency not in EVENT_CURRENCIES:
            return refuse("bad_currency", f"args.currency is one of {', '.join(EVENT_CURRENCIES)}", ["currency"])
        rule["currency"] = currency
    given = {**rule, "option": option, **({"else": els} if els else {})}
    params = dict(given)
    floored = price_unread = False
    if event in _N.CLAIM_LETTERS:
        got = await _letter_rule(gw, me, event, params, a.get("debt") is True, refuse)
        if "ok" in got:
            return got
        params, floored, price_unread = got["params"], got["floored"], got["price_unread"]
    elif answer == "pay_if":
        others = [o for o in seen if o != option]
        if els is None and len(others) != 1:
            return refuse("needs_two_options", "pay_if takes one option when the amount is held and another when it is not: "
                          + ("only one is shown" if not others else "name the other with args.else") + said, ["else"], shown_now)
        els = params["else"] = els or others[0]
        if _shown_gold(event, els):
            return refuse("else_pays_gold", f"{els} takes gold too: a pay_if rule takes it when you hold less than the "
                          f"amount, so it would pay from less, into debt ({DEBT_FORBIDS}). Nothing was set", ["else"], shown_now)
        if _pol.key_takes_gold(event, els):
            return refuse("rule_not_taken", NOT_TAKEN, ["option", "else"], shown_now)
    row = await asyncio.to_thread(_pol.by_key, event, params)
    if row is None or any(shut_option(event, params[k]) for k in ("option", "else") if params.get(k)):
        return refuse("rule_not_taken", NOT_TAKEN, ["option", "else"] if params.get("else") else ["option"], shown_now)
    rows = {event: row}
    own = _sh.own_rules_of(me)
    for other in variants_of(event):
        # The same rule on the letter's other form, its options matched by effect
        vr = variant_rule(event, other, params) if other not in own else None
        if vr is None or any(shut_option(other, vr[k]) for k in ("option", "else") if vr.get(k)) or (
                vr.get("answer") == "pay_if" and vr.get("else") and _pol.key_takes_gold(other, vr["else"])):
            continue
        vrow = _pol.by_key(other, vr)
        if vrow is not None:
            rows[other] = vrow
    before, before_plain = own.get(event), _sh.word(me, event)
    _sh.note_asked(me, event, given, plain)
    why = await _pol.send(gw, me, event, row)
    if why and why not in ("too_many_rules", "bad_option_key", "bad_option_index", "bad_else_option_key", "bad_event_key",
                           "else_is_the_rules_own_option", "option_required"):
        _sh.forget_asked(me, event)
        return refuse(why, f"the bridge refused: {why}",
                      result={"intent": "event_rule", "op": "set", "raw": {"success": False, "reason": why}})
    if why:
        _sh.forget_asked(me, event)
        if before is not None:
            _sh.note_asked(me, event, before, before_plain if before_plain != event else None)
        _pol._LOG.warning("event rules of %s: set %s was not taken: %s", me, event, why)
        return refuse("rule_not_taken", NOT_TAKEN, ["option"], shown_now)
    _pol.explicit(me, event, rows)
    for ev in (event,) + variants_of(event):
        # The rule now set on the letter pays only a purse that covers it, or not
        if floored:
            _FLOORED[(me, ev)] = params["amount"]
        else:
            _FLOORED.pop((me, ev), None)
    await _pol.put(gw, me)
    now = await _pol._table(gw, me)
    result = {"event": plain or event, "rule": _sh.say(plain or event, given), "rules": _sh.rules(me),
              "readback": {"via": "query_event_rules", "read": now is not None}, **_sh.rule_reply(me, event, given.get("else"))}
    if price_unread:
        result["warning"] = _sh.CLAIM_PRICE_UNREAD
    if now is not None and event not in now:
        return R.envelope("do", ok=False, verdict="rejected", actor=None, game=gw.game(),
                          result={"intent": "event_rule", "op": "set", **result},
                          blocked=R.write_blocked(gate="write_not_applied", raw_reason="readback_disagrees",
                                                  summary="the bridge's table does not hold the rule just set"),
                          bridge_health=gw.health)
    return done(result)


def shut_option(event: str, option: Any) -> bool:
    """Whether a player's window would not let him choose the option as this ruler can (faction_letters.window_shut)."""
    import faction_letters as FL  # noqa: PLC0415
    return FL.window_shut(event, option) not in (None, FL.NOT_ITS_OPTION)


async def _letter_rule(gw, me: int, event: str, params: dict, debt: bool, refuse) -> dict:
    """The rule on the chaplain's claim letter so that it never pays from a purse that does not cover it, unless debt is
    asked for: {params, floored, price_unread}, or a refusal's envelope."""
    import news as _N  # noqa: PLC0415
    params = dict(params)
    option, fo = params["option"], free_option(event)
    pays = await _pays_claim_letter(event, option)
    out = {"params": params, "floored": False, "price_unread": False}
    if params["answer"] == "option" and (debt or not pays):
        return out
    if params["answer"] == "pay_if" and params.get("currency", "gold") != "gold":
        return refuse("pays_letter_into_debt",
                      "a claim letter is paid in gold: a rule that watches another coin would pay it into "
                      f"debt ({DEBT_FORBIDS}). Nothing was set; args.currency=gold", ["currency"])
    if not pays:
        # the option named pays nothing: taken at any gold
        return dict(out, params={"answer": "option", "option": option})
    if fo is None:
        return refuse("rule_not_taken", NOT_TAKEN, ["option"])
    lv = await _N.chaplain_learning(gw, await gw.read("query_council", {"character_id": me}))
    cost = letter_price_high(lv, option)
    params["else"] = fo                              # short of gold: the option that costs nothing
    if params["answer"] == "option":
        # An always-pay claim-letter rule pays only from a purse that covers the letter, unless args.debt is
        # true: it is set as pay_if at the letter's price with the free option as its else, so the bridge declines
        # when the gold is short, and refresh_letter_floors keeps the amount at the price as it moves
        if cost is None:
            return refuse("letter_floor_unread",
                          "a letter rule pays only from a purse that covers the letter, and what it will ask "
                          f"was not read. Nothing was set; args.debt=true pays at any gold, into debt ({DEBT_FORBIDS})",
                          ["answer"])
        params.update(answer="pay_if", currency="gold", amount=int(-(-cost // 1)))
    elif cost is None:
        out["price_unread"] = True
    elif params["amount"] < cost:
        params["amount"] = int(-(-cost // 1))
    return dict(out, params=params, floored=True)


#: What a purse below 0 costs, said where a rule could leave one
DEBT_FORBIDS = "the game refuses every war declaration while gold is below 0"


def letter_price_high(learning: Any, option: Any) -> Optional[float]:
    """The gold the chaplain's letter charges for `option` at this learning: the duchy letter
    or the county letter (claim_letter_price). None without the learning."""
    import news as _N  # noqa: PLC0415
    pr = _N.claim_letter_price(learning, option == _N.CLAIM_DUCHY_OPTION)
    return None if pr is None else pr["gold"]


async def refresh_letter_floors(gw, me: int, learning: Any) -> int:
    """A recorded case (a gold>=78 rule set at a 78-gold letter paid a 90-gold one at 83.54 two years later): at
    each read, every pay_if gold rule of the ruler on a claim letter whose amount is below the letter's price now is set
    again at that price, and a pay_up_to rule on it is worked out again (event_policy.choice). How many were raised: a count for this server alone, since a raise tells that the next
    letter's price moved, which no window shows before it comes."""
    import news as _N  # noqa: PLC0415
    import shown as _sh  # noqa: PLC0415
    if not me or not isinstance(learning, (int, float)) or isinstance(learning, bool):
        return 0
    raw = _d(_R()._unwrap_reply(await gw.read("query_event_rules", {"character_id": me})))
    rules = _rules_of(raw, me) if raw.get("success") is True else None
    raised = 0
    by_policy = {}
    for ev in _N.CLAIM_LETTERS if rules is not None else ():
        name, rule = _sh.rule_on(me, ev) or (None, {})
        if rule.get("answer") == "pay_up_to":
            by_policy[ev] = c = _pol.choice(ev, rule, learning)
            had = next((r for r in rules if r.get("event") == ev), None)
            if c is not None and had is not None and _pol._row(had) != _pol._row(c):
                await _pol._write(gw, me, "set", ev, c)
    for r in rules or []:
        if r.get("event") in by_policy:
            continue
        if r.get("event") not in _N.CLAIM_LETTERS or r.get("answer") != "pay_if" \
                or r.get("currency") not in (None, "gold") or _int(r.get("amount")) is None:
            continue
        cost = letter_price_high(learning, r.get("option"))
        if cost is None or _int(r["amount"]) >= cost:
            continue
        need = int(-(-cost // 1))
        params = {"character_id": me, "op": "set", "event": r["event"], "answer": "pay_if", "currency": "gold",
                  "amount": need}
        if _int(r.get("option")) is not None:
            params["option_index"] = _int(r["option"])
        elif r.get("option"):
            params["option"] = r["option"]
        if r.get("else") not in (None, "", "ai"):
            params["else"] = r["else"]
        if _reopened.on(_reopened.ACTS):
            shut_rule(params)                              # adds what the write must say of its options
        w = _d(_R()._unwrap_reply(await gw.write("set_event_rule", params)))
        raised += w.get("success") is True
        _pol.raise_amount(me, r["event"], need)
    return raised


# ── do(intent="gold_reserve") ─────────────────────────────────────────────────
def budget_row(raw: Any) -> Optional[dict]:
    """What do(intent="gold_reserve") set and holds, or None when it did not read. How the game's AI divides the rest of
    his gold is on no window, so none of it is told."""
    raw = _d(raw)
    b = raw.get("buckets")
    if raw.get("success") is not True or not isinstance(b, dict):
        return None
    row = {"reserved": round(float(b["reserved"]), 2)} if isinstance(b.get("reserved"), (int, float)) else {}
    row["reserved_max"] = raw.get("reserved_max")
    if raw.get("buckets_sum_to_gold") is False:
        row["layout_check"] = "the read is suspect: its sums do not come to the gold you hold"
    return row


def free_gold(raw: Any) -> Optional[dict]:
    """{short_term, reserved_max}: what an activity his AI hosts is paid from. For the check in activities.py; no reply
    gives short_term."""
    raw = _d(raw)
    b = raw.get("buckets")
    if raw.get("success") is not True or not isinstance(b, dict):
        return None
    return {"short_term": b.get("short_term"), "reserved_max": raw.get("reserved_max")}


async def debt_row(gw, me: int) -> dict:
    """{"debt": sentence} when the ruler's gold is below 0, else {} (also when unread)."""
    import declare_gates as _dg  # noqa: PLC0415
    p = _dg.purse_of(await gw.read("query_character", {"character_id": me})) or {}
    g = p.get("gold")
    return {"debt": _dg.debt_words(g, p.get("monthly_income"))} if isinstance(g, (int, float)) and g < 0 else {}


async def do_gold_reserve(gw, a: dict, character_id: int, actor) -> dict:
    """args {amount (whole gold, 0 releases), move}: no amount = read the reserve."""
    R = _R()
    me = character_id or R._as_int((actor or {}).get("id"))
    amount = a.get("amount")
    move = a.get("move", False)
    before = budget_row(await gw.read("query_ai_budget", {"character_id": me}))
    debt = await debt_row(gw, me)
    if amount is None:
        return R.envelope("do", actor=actor, game=gw.game(), bridge_health=gw.health,
                          result={"intent": "gold_reserve", "budget": before, **debt,
                                  **({} if before else {"budget_unread": "the reserve did not read"}),
                                  "note": RESERVE_NOTE})
    n = _int(amount)
    if n is None or n < 0 or n > RESERVE_MAX or not isinstance(move, bool):
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(),
                          blocked=R.write_blocked(gate="invalid_argument", raw_reason="bad_reserve_amount",
                                                  summary=f"args.amount is whole gold 0..{RESERVE_MAX}, "
                                                          "args.move true or false",
                                                  fix={"rejected_fields": ["amount", "move"]}),
                          bridge_health=gw.health)
    sent = await R._script_write(gw, "gold_reserve", {"actor_id": me, "amount": n, "move": move})

    async def landed(_gw, _b):
        got = budget_row(await gw.read("query_ai_budget", {"character_id": me}))
        # A read whose buckets do not sum to the gold field is suspect (on Windows the budget
        # layout is the Linux one, unmeasured), so it cannot say the maximum did NOT change: unread
        if got is None or "layout_check" in got:
            return R.UNREAD
        return got if got.get("reserved_max") == n else None
    v = await R.script_verdict(gw, sent, landed=landed, before=None, what="the reserved-gold maximum",
                               guard_gate="write_not_applied", guard_reason="reserve_not_set",
                               error_gate="engine_refused")
    v["result"] = dict(v["result"], intent="gold_reserve", budget_before=before, note=RESERVE_NOTE, **debt)
    return R._script_envelope("do", v, actor, gw)


# ── do(intent="ai_veto") ──────────────────────────────────────────────────────
def price_of(rec: dict) -> Optional[dict]:
    """A record's price, its non-zero currencies only ({"gold": 212.5}); None when not read."""
    p = rec.get("price")
    if rec.get("priced") != "yes" or not isinstance(p, dict):
        return None
    return {k: round(float(p[k]), 2) for k in ("gold", "prestige", "piety", "renown")
            if isinstance(p.get(k), (int, float)) and abs(float(p[k])) >= 0.005}


def attempt_row(rec: dict) -> dict:
    """One recorded AI post as the seat reads it."""
    row = {"date": rec.get("date"), "what": rec.get("what"), "dropped": rec.get("dropped") is True}
    if rec.get("key"):
        row["key"] = rec["key"]
    elif rec.get("decision_key"):
        row["key"] = rec["decision_key"]
    for k in ("title_id", "company_id", "laamp_id", "location_id", "ally_id", "war_id", "offered_by", "regiment",
              "regiment_id", "target_id", "faction_post", "faction_id", "recipient_id", "called_by"):
        if k in rec:
            row[k] = rec[k]
    pr = price_of(rec)
    if pr is None and rec.get("what") == "court_type":
        pr = court_type_price(rec.get("key"))
        if pr is not None:
            row["price_source"] = "the court type's price before any discount"
    if pr is not None:
        row["price"] = pr
    elif rec.get("priced") == "no":
        row["price_unread"] = rec.get("unpriced_why") or "not read"
    else:
        row["price_unread"] = "pending: priced on the next game day"
    if isinstance(rec.get("gold"), (int, float)):
        row["gold_at_attempt"] = round(float(rec["gold"]), 2)
        row["prestige_at_attempt"] = round(float(rec.get("prestige") or 0), 2)
    return row


#: The decisions this server has named to its seat: those its own texts name, and what discover(what="decisions") listed.
#: A mistyped key is answered with the nearest of these only.
DECISIONS_NAMED: set = {"convert_to_local_culture_decision", "commission_epic_decision", "sale_of_titles_decision",
                        "renounce_vow_of_poverty_decision"}


def _ep_decision_keys():
    import event_prices as _ep  # noqa: PLC0415
    return _ep.decision_keys()


def _veto_ruler(raw: dict, me: int) -> Optional[dict]:
    for r in raw.get("rulers") or []:
        if isinstance(r, dict) and r.get("character_id") == me:
            return r
    return None


def _veto_records(raw: dict, me: int) -> list:
    return [r for r in raw.get("records") or [] if isinstance(r, dict) and r.get("character_id") == me]


def _listed(rec: dict, me: int) -> dict:
    """An attempt as op=list shows it; a decision priced from its files as in the news (not
    decision_cost_in_files, the bridge's word for "the toolkit prices it")."""
    row = attempt_row(rec)
    decision_row_price(row, {"actor_id": me})
    return row


async def _ai_veto_list(gw, me: int, actor) -> dict:
    """op=list: the vetoes, the counts, the last attempts (a read only)."""
    R = _R()
    back = _d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me})))
    if back.get("success") is not True:
        return R.envelope("do", ok=False, actor=actor, game=gw.game(),
                          blocked=R.why_blocked("read_timeout", summary="query_ai_veto did not answer",
                                                raw_reason=str(back.get("reason") or "no_reply")),
                          bridge_health=gw.health)
    ruler = _veto_ruler(back, me) or {}
    recs = _veto_records(back, me)
    result = {"intent": "ai_veto", "op": "list", "vetoes": list(ruler.get("vetoes") or []),
              "dropped": ruler.get("dropped") or {}, "passed": ruler.get("passed") or {},
              "attempts": [_listed(r, me) for r in recs[-LIST_ATTEMPTS:]], "attempts_held": len(recs),
              "hook_installed": back.get("hook_installed")}
    if "decision" in result["vetoes"]:
        held = list(ruler.get("decision_keys") or [])
        result["decision_keys"] = (own_decision_keys(me, held) or SPENDING_DECISIONS) if held or \
            ruler.get("decision_gold_cost") is True else "every decision"
    if back.get("disabled_by_env"):
        result["disabled_by_env"] = True
    return R.envelope("do", actor=actor, game=gw.game(), bridge_health=gw.health, result=result)


GOLD_RULE_ABSENT = ("this bridge did not read back the gold rule: only the decisions named in keys are dropped, not "
                    "those that cost gold")


def spending_unset(vetoes) -> Optional[dict]:
    """The preset's kinds not vetoed now and the one call that sets them; None when every one is set,
    {"unread": ...} when the vetoes were not read."""
    if not isinstance(vetoes, list):
        return {"unread": "query_ai_veto did not answer: which kinds are vetoed is not known"}
    left = [w for w in AI_VETO_PRESETS["spending"] if w not in vetoes]
    if not left:
        return None
    return {"not_vetoed": left, "one_call": {"tool": "do", "args": {"intent": "ai_veto", "args": {
        "op": "set", "what": "spending"}}}}


async def _ai_veto_preset(gw, a: dict, me: int, op: str, preset: str, actor, refuse) -> dict:
    """Op=set|clear what=spending: each kind of the preset written to the bridge, then the table read back
    once. Applied only when every kind reads as asked; otherwise rejected, naming the kinds that did not take."""
    R = _R()
    if a.get("keys") not in (None, []):
        return refuse("keys_only_with_set_decision", "args.keys goes with op=set what=decision only", ["keys"])
    kinds = AI_VETO_PRESETS[preset]
    refused: dict = {}
    spare = await _goal_spare(gw, me) if op == "set" and "create_title" in kinds else None
    dec_keys = None
    for w in kinds:
        params = {"character_id": me, "op": op, "what": w}
        if w == "create_title":
            params.update(spare_params(spare))                               # The goal and its chain pass
        if w == "activity" and op == "set":
            params.update(await activity_spare_params(gw, me))               # The seat's own host_activity
        if w == "decision" and op == "set":
            # The decisions that cost gold (the bridge's gold rule) and those that cut income, added to the keys
            # the seat holds; a decision veto that drops every decision already is left as it is
            cur = _veto_ruler(_d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me}))), me) or {}
            had = list(cur.get("decision_keys") or [])
            if "decision" in (cur.get("vetoes") or []) and not had and not cur.get("decision_gold_cost"):
                continue
            dec_keys = had + [k for k in SPENDING_DECISION_KEYS if k not in had]
            params.update(keys=",".join(dec_keys[:DECISION_KEYS_MAX]), gold_cost=1)
        raw = _d(R._unwrap_reply(await gw.write("set_ai_veto", params)))
        if raw.get("success") is not True:
            refused[w] = str(raw.get("reason") or "no_reply")
    back = _d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me})))
    ruler = _veto_ruler(back, me) if back.get("success") is True else None
    vetoes = list((ruler or {}).get("vetoes") or [])
    result = {"intent": "ai_veto", "op": op, "what": preset, "kinds": list(kinds), "vetoes": vetoes,
              "left_out": dict(AI_VETO_LEFT_OUT), "readback": {"via": "query_ai_veto", "read": ruler is not None}}
    if op == "set":
        result["applies_to"] = AI_VETO_APPLIES
        gs = _goal_spare_result(spare, ruler, me)
        if gs is not None:
            result["goal_title"] = gs
        if ruler is not None and "decision" in kinds:
            result["decisions"] = {"drops": SPENDING_DECISIONS, "keys": own_decision_keys(me, ruler.get("decision_keys")),
                                   "by_gold_cost": ruler.get("decision_gold_cost") is True}
            if dec_keys is not None and ruler.get("decision_gold_cost") is not True:
                result["decisions"]["gold_cost_unread"] = GOLD_RULE_ABSENT
        result["events"] = SPENDING_EVENTS_ROW
    if refused:
        result["refused"] = refused
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate=REFUSALS.get(next(iter(refused.values())), "invalid_argument"),
                                                  raw_reason=next(iter(refused.values())),
                                                  summary="the bridge refused " + ", ".join(
                                                      f"{w} ({c})" for w, c in refused.items())
                                                  + "; the other kinds were written"),
                          bridge_health=gw.health)
    if ruler is None:
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate="write_unconfirmed", raw_reason="readback_absent",
                                                  summary="query_ai_veto did not answer after the writes"),
                          bridge_health=gw.health)
    wrong = [w for w in kinds if (w in vetoes) != (op == "set")]
    if wrong:
        result["not_as_asked"] = wrong
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate="write_not_applied", raw_reason="readback_disagrees",
                                                  summary="the bridge's veto table does not read as just set for "
                                                          + ", ".join(wrong)),
                          bridge_health=gw.health)
    return R.envelope("do", verdict="applied", actor=actor, game=gw.game(), result=result, bridge_health=gw.health)


async def do_ai_veto(gw, a: dict, character_id: int, actor) -> dict:
    """op=set|clear {what}; op=list (the vetoes, the counts, the last attempts)."""
    R = _R()
    me = character_id or R._as_int((actor or {}).get("id"))
    op = str(a.get("op") or ("set" if a.get("what") else "list"))
    what = a.get("what")
    if op == "list":
        return await _ai_veto_list(gw, me, actor)

    def refuse(code: str, summary: str, fields=None, result=None):
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate=code if code == "not_a_player_action" else
                                                  REFUSALS.get(code, "invalid_argument"), raw_reason=code,
                                                  summary=summary,
                                                  fix={"rejected_fields": fields} if fields else None),
                          bridge_health=gw.health)

    if op not in AI_VETO_OPS:
        return refuse("op_must_be_set_or_clear", f"args.op is one of {', '.join(AI_VETO_OPS)}", ["op"])
    if not what or not isinstance(what, str):
        return refuse("what_required", f"args.what is one of {', '.join(AI_VETO_WHATS)}", ["what"])
    if what in AI_VETO_PRESETS:
        return await _ai_veto_preset(gw, a, me, op, str(what), actor, refuse)
    if what not in AI_VETO_WHATS:
        return refuse("what_must_be_a_veto_kind",
                      f"args.what is one of {', '.join(AI_VETO_WHATS + tuple(AI_VETO_PRESETS))}", ["what"])
    if what == "call_in" and op == "set":
        import ai_terms  # noqa: PLC0415
        return refuse("not_a_player_action", ai_terms.CALL_IN_NOTE, ["what"])
    keys = a.get("keys")
    if isinstance(keys, str):
        keys = [k.strip() for k in keys.split(",")]
    if keys is not None and keys != []:
        if what != "decision" or op != "set":
            return refuse("keys_only_with_set_decision", "args.keys goes with op=set what=decision only", ["keys"])
        if (not isinstance(keys, list) or len(keys) > DECISION_KEYS_MAX
                or not all(isinstance(k, str) and _DECISION_KEY_RE.match(k) for k in keys)):
            return refuse("bad_decision_keys", f"args.keys is a list of at most {DECISION_KEYS_MAX} decision keys "
                                               "(lower-case letters, digits, _)", ["keys"])
        # (a seated game, 1071.09.22: `convert_to_local_culture` was taken and the keyed culture veto lost for 25
        # years): every key must be a decision the game's files define; the nearest one
        # this seat was told of is named
        known = _ep_decision_keys()
        if known is not None:
            bad = [k for k in keys if k not in known]
            if bad:
                import difflib  # noqa: PLC0415
                near = {k: (difflib.get_close_matches(k, sorted(known & DECISIONS_NAMED), n=1, cutoff=0.6) or [None])[0] for k in bad}
                return refuse("unknown_decision_key", "no decision file defines " + "; ".join(
                    f"{k} (nearest: {near[k]})" if near[k] else k for k in bad)
                    + ". discover(what='decisions', decisions=[a part of the name]) lists names", ["keys"],
                    result={"intent": "ai_veto", "unknown": bad, "nearest": near})
    if keys:
        _KEYS_ASKED.setdefault(me, set()).update(keys)
    params = {"character_id": me, "op": op, "what": what}
    replace = a.get("replace") is True
    merged_from = None
    if keys and not replace:
        # Set ADDS to the keys already vetoed (replace: true rewrites the list)
        cur = _d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me})))
        cr = _veto_ruler(cur, me) if cur.get("success") is True else None
        if cr is None:
            return refuse("no_reply", "query_ai_veto did not answer: the keys already set are unknown, so "
                                      "nothing was changed (send replace: true to set exactly these)")
        had = list(cr.get("decision_keys") or [])
        if cr.get("decision_gold_cost") is True:
            params["gold_cost"] = 1               # The spending preset's gold rule stays with the keys added
        if "decision" in (cr.get("vetoes") or []) and not had and cr.get("decision_gold_cost") is not True:
            return refuse("keys_would_narrow_every_decision", "the decision veto drops every decision now; "
                          "send replace: true to drop only these", ["keys"])
        merged_from = had
        keys = had + [k for k in keys if k not in had]
        if len(keys) > DECISION_KEYS_MAX:
            return refuse("too_many_decision_keys", "with those already set (the spending preset adds some of its "
                          f"own) that is more than {DECISION_KEYS_MAX}; send replace: true with the list to keep", ["keys"])
    if keys:
        params["keys"] = ",".join(keys)
    spare = await _goal_spare(gw, me) if what == "create_title" and op == "set" else None
    params.update(spare_params(spare))                                       # The goal and its chain pass
    if what == "activity" and op == "set":
        params.update(await activity_spare_params(gw, me))                   # The seat's own host_activity
    raw = _d(R._unwrap_reply(await gw.write("set_ai_veto", params)))
    if raw.get("success") is not True:
        code = str(raw.get("reason") or "no_reply")
        return refuse(code, f"the bridge refused: {code}", result={"intent": "ai_veto", "op": op, "raw": raw})
    back = _d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me})))
    ruler = _veto_ruler(back, me) if back.get("success") is True else None
    vetoes = list((ruler or {}).get("vetoes") or [])
    result = {"intent": "ai_veto", "op": op, "vetoes": vetoes,
              "dropped": (ruler or {}).get("dropped") or {}, "passed": (ruler or {}).get("passed") or {}}
    result["readback"] = {"via": "query_ai_veto", "read": ruler is not None}
    if op == "set":
        result["applies_to"] = AI_VETO_APPLIES
        gs = _goal_spare_result(spare, ruler, me)
        if gs is not None:
            result["goal_title"] = gs
    if what == "decision" and ruler is not None:
        got = list(ruler.get("decision_keys") or [])
        result["decision_keys"] = own_decision_keys(me, got)
        if merged_from is not None:
            result["keys_added_to"] = own_decision_keys(me, merged_from)
        if op == "set" and not keys:
            result["note"] = DECISION_ALL_NOTE
        if op == "set" and sorted(got) != sorted(keys or []):
            return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                              blocked=R.write_blocked(gate="write_not_applied", raw_reason="readback_disagrees",
                                                      summary="the bridge's decision keys do not read as just set"),
                              bridge_health=gw.health)
    if ruler is not None and (what in vetoes) != (op == "set"):
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), result=result,
                          blocked=R.write_blocked(gate="write_not_applied", raw_reason="readback_disagrees",
                                                  summary="the bridge's veto table does not read as just set"),
                          bridge_health=gw.health)
    return R.envelope("do", verdict="applied", actor=actor, game=gw.game(), result=result,
                      bridge_health=gw.health)


# ── observe's news ─────────────────────────────────────────────────────────────
#: The rulers this server put in the bridge's event table to record their answered events
WATCHED_BY_SERVER: dict = {}


async def news_reads(gw, actor_id: int) -> tuple[Optional[dict], Optional[dict], Optional[dict]]:
    """(query_event_rules, query_ai_budget, query_ai_veto) for the news snapshot; None when unread.
    A ruler with no event table is watched (set_event_rule op=watch: the bridge records
    the game's picks for him, changes none), so the news can name every event the AI answers for him
    and its price; without it, events answered before the seat's first rule were never recorded
    (-300 prestige in four answered events read from telemetry, not from the news)."""
    if not actor_id:
        return None, None, None
    got = await gw.read_many([("query_event_rules", {"character_id": actor_id}),
                              ("query_ai_budget", {"character_id": actor_id}),
                              ("query_ai_veto", {"character_id": actor_id})])
    ev, bud, veto = (list(got) + [None, None, None])[:3]
    ev = ev if isinstance(ev, dict) and ev.get("success") is True else None
    if ev is not None and _rules_of(ev, actor_id) is None and actor_id not in WATCHED_BY_SERVER:
        w = await gw.write("set_event_rule", {"character_id": actor_id, "op": "watch"})
        WATCHED_BY_SERVER[actor_id] = isinstance(w, dict) and w.get("success") is True
        again = await gw.read("query_event_rules", {"character_id": actor_id})
        if isinstance(again, dict) and again.get("success") is True:
            ev = again
    bud = bud if isinstance(bud, dict) and bud.get("success") is True else None
    veto = veto if isinstance(veto, dict) and veto.get("success") is True else None
    return ev, bud, veto


def snapshot_part(actor_id, event_rules: Optional[dict], ai_budget: Optional[dict],
                  ai_veto: Optional[dict] = None) -> dict:
    """The snapshot keys news diffs: the watched flag, the picks, the budget."""
    if not isinstance(event_rules, dict):
        ev = {"event_watched": None, "event_picks": None, "event_rule_events": None}
    else:
        rules = _rules_of(event_rules, actor_id)
        ev = {"event_watched": rules is not None,
              "event_picks": _picks_of(event_rules, actor_id),
              # The events a rule of the seat's decides
              "event_rule_events": sorted({str(r.get("event")) for r in rules or [] if r.get("event")})}
    veto = ({"ai_veto_records": _veto_records(ai_veto, actor_id),
             "ai_vetoes": list((_veto_ruler(ai_veto, actor_id) or {}).get("vetoes") or []),
             # The decisions the decision veto names (carried to a new ruler with it)
             "ai_veto_decision_keys": list((_veto_ruler(ai_veto, actor_id) or {}).get("decision_keys") or [])}
            if isinstance(ai_veto, dict) else {"ai_veto_records": None, "ai_vetoes": None,
                                               "ai_veto_decision_keys": None})
    # (1070.03, 1071.04: Ulster and Athlone became the seat's vassals with no war and no row saying
    # how): the AI's offers of vassalage for this ruler, from the bridge's census of its interactions
    offers = None
    if isinstance(ai_veto, dict) and isinstance(ai_veto.get("interactions"), list):
        offers = [{"count": x.get("count"), "last": x.get("last")} for x in ai_veto["interactions"]
                  if isinstance(x, dict) and x.get("interaction") == "offer_vassalization_interaction"
                  and (x.get("character_id") in (None, actor_id))]
    # The AI's grants of titles for this ruler, from the same census (counted, never dropped)
    grants = None
    if isinstance(ai_veto, dict) and isinstance(ai_veto.get("interactions"), list):
        grants = [{"interaction": x.get("interaction"), "count": x.get("count"), "last": x.get("last")}
                  for x in ai_veto["interactions"]
                  if isinstance(x, dict) and x.get("interaction") in AI_GRANT_INTERACTIONS
                  and (x.get("character_id") in (None, actor_id))]
    # The AI's posts of command classes no veto kind classifies, by class (a newer bridge only)
    uncl = None
    if isinstance(ai_veto, dict) and isinstance(ai_veto.get("unclassified_commands"), list):
        uncl = [{"class": x.get("class"), "vtable_rva": x.get("vtable_rva"), "count": x.get("count"), "last": x.get("last")}
                for x in ai_veto["unclassified_commands"]
                if isinstance(x, dict) and (x.get("character_id") in (None, actor_id))]
    return {**ev, "ai_budget": budget_row(ai_budget), **veto, "ai_vassal_offers_sent": offers,
            "ai_grants_sent": grants, "ai_unclassified": uncl}


def unclassified_in_step(prev: dict, snap: dict) -> Optional[list]:
    """The commands no veto kind classifies that the game's AI posted for the ruler since the previous read ({posts, last}
    of each kind; the program's own names of them stay here), None when the bridge does not send the census."""
    now = snap.get("ai_unclassified")
    if not isinstance(now, list):
        return None
    before = {x.get("vtable_rva"): x.get("count") or 0 for x in prev.get("ai_unclassified") or [] if isinstance(x, dict)}
    return [{"posts": (x.get("count") or 0) - before.get(x.get("vtable_rva"), 0),
             "last": x.get("last")} for x in now
            if isinstance(x, dict) and (x.get("count") or 0) > before.get(x.get("vtable_rva"), 0)]


def new_veto_records(prev: dict, snap: dict) -> list:
    """The AI posts recorded since the previous read (by the bridge's sequence)."""
    recs = snap.get("ai_veto_records")
    if not isinstance(recs, list):
        return []
    last = max([r.get("seq") or 0 for r in prev.get("ai_veto_records") or [] if isinstance(r, dict)] or [0])
    return [r for r in recs if isinstance(r, dict) and (r.get("seq") or 0) > last]


def decision_row_price(a: dict, snap: dict) -> None:
    """A decision row's price as the decision's window shows it: its cost, and the effects its tooltip names
    whatever the moment. What may follow from it (an event it fires, a hidden block) is neither told nor hinted."""
    import event_prices as _ep  # noqa: PLC0415
    import shown as _sh  # noqa: PLC0415
    key = a.get("key")
    if a.get("what") != "decision" or not key:
        return
    p = _ep.decision_price(key, snap.get("culture"), _ep.CAPITAL_CULTURE.get(snap.get("actor_id")),
                           snap.get("monthly_income"))
    a.pop("price_unread", None)
    if "unread" in p:
        a["price_unknown"] = p["unread"]
        return
    known = {c: v for c, v in p.items() if c != "basis" and isinstance(v, (int, float)) and not isinstance(v, bool)}
    unknown = {c: v for c, v in p.items() if c != "basis" and isinstance(v, str)}
    if known:
        a["price"] = known
    if unknown:
        a["price_unknown"] = unknown
    if not known and not unknown:
        a["price"] = _sh.NO_PRICE
    if (does := _sh.decision_shown(key)):
        a["effects_shown"] = does
    a["price_basis"] = _sh.DECISION_NOTE


#: (ally 36358's overseas wars 1076-79 and 1082-85, joined by Murchad's AI; the purse fell 136 -> 3.6
#: in the second): another ruler's call to war TO your ruler is answered by your ruler's AI inside the send
CALL_IN_SENT_BY = ("called by another ruler's AI into his war; your ruler's AI answered at once (no letter, no event)")
CALL_IN_DROPPED = ("the call never reached your ruler, so he did not join and no refusal was answered; do ai_veto "
                   "op=clear what=call_in lets the next call through")
#: The levy upkeep a month per man raised (news.GOLD_COST_PER_SOLDIER, 00_defines.txt)
CALL_IN_COST_BASIS = ("your raised armies now at 0.003 gold a man a month (the levies' upkeep); men-at-arms' raised upkeep is "
                      "not read")


def call_in_war(war_id: Any, snap: dict) -> dict:
    """The war a call is for, from the news's war list ({war, attacker_id, defender_id}), or why not."""
    w = (snap.get("wars") or {}).get(war_id) if isinstance(snap.get("wars"), dict) else None
    if not isinstance(w, dict):
        return {"war_unread": "the war is not in your wars read now (the call dropped, or the war not read)"}
    return {"war": w.get("name"), "attacker_id": w.get("attacker_id"), "defender_id": w.get("defender_id")}


def call_in_costs(snap: dict) -> dict:
    """What joining costs as read: the men raised now and their upkeep a month."""
    import news as _n  # noqa: PLC0415
    men = snap.get("armies_men")
    if not isinstance(men, int) or isinstance(men, bool):
        return {"unread": "your armies were not read"}
    return {"armies_raised_men": men, "upkeep_a_month": -round(men * _n.GOLD_COST_PER_SOLDIER, 2),
            "basis": CALL_IN_COST_BASIS}


def _news_creation_price(key: str, me: Any) -> Optional[dict]:
    """News._CREATION_PRICE's last read of a title's creation price for this ruler ({cost, currency, date})."""
    import news as _n  # noqa: PLC0415
    p = _n._CREATION_PRICE.get(key)
    if not isinstance(p, dict) or (me and p.get("actor_id") not in (None, me)):
        return None
    return {k: p[k] for k in ("cost", "currency", "date") if k in p}


def veto_news(prev: dict, snap: dict) -> dict:
    """ai_vetoed: the posts the bridge dropped since the last read, one row per (what, key) with the
    attempts, the price and the gold at the last one, and the call that does it yourself. ai_acted:
    the title and law posts that went through to the game, with their price."""
    out: dict = {}
    dropped: dict = {}
    acted = []
    for r in new_veto_records(prev, snap):
        if r.get("origin") not in (None, "game"):
            # A post the bridge made itself (the seat's own call_ally): not the AI's
            continue
        if r.get("dropped") is True:
            ally = r.get("what") == "ally_call"
            war = r.get("what") == "war"
            cin = r.get("what") == "call_in"
            k = (r.get("what"), (r.get("ally_id"), r.get("war_id")) if ally else r.get("target_id") if war else
                 (r.get("called_by"), r.get("war_id")) if cin else
                 (r.get("key") or r.get("title_id") or r.get("company_id") or r.get("location_id")))
            row = dropped.get(k)
            a = attempt_row(r)
            if row is None:
                row = dropped[k] = {"what": a["what"], **({"key": a["key"]} if "key" in a and not ally and not war
                                                          else {}),
                                    "attempts": 0, "first": a["date"]}
                if ally:
                    row.update(ally_id=a.get("ally_id"), war_id=a.get("war_id"),
                               next=call_ally_call(a.get("war_id"), a.get("ally_id")))
                mk = AI_VETO_YOURSELF.get(a["what"])
                if mk and a.get("key") and not ally and mk(a["key"]):
                    row["next"] = mk(a["key"])
                if a["what"] == "perk":
                    row["note"] = PERK_VETO_NOTE
                if a["what"] == "legacy":
                    row["note"] = LEGACY_VETO_NOTE
                if a["what"] == "create_title" and a.get("key") and a.get("key") == goal_title():
                    row["note"] = GOAL_DROPPED.format(key=a["key"])
                    row["goal_title"] = True
                elif a["what"] == "create_title" and chain_title_of(a.get("key"), snap.get("actor_id")):
                    c = chain_title_of(a.get("key"), snap.get("actor_id"))       # An old bridge's drop
                    row["note"] = CHAIN_DROPPED.format(key=a["key"], goal=c["key"], rule=c.get("rule") or "its tier rule")
                    row["goal_chain"] = True
                if a["what"] == "create_title":
                    # Every dropped creation names the title (its id when the key did not read)
                    row["title_id"] = a.get("title_id")
                    if not a.get("key"):
                        row["key_unread"] = "the bridge did not read the title's key; title_id names it"
                if cin:
                    row.update(called_by=a.get("called_by"), war_id=a.get("war_id"), note=CALL_IN_DROPPED,
                               **call_in_war(a.get("war_id"), snap))
                for x in ("company_id", "laamp_id", "target_id"):
                    # (a live check: three drops of company 58 read with no company named)
                    if x in a:
                        row[x] = a[x]
            row["attempts"] += 1
            row["last"] = a["date"]
            decision_row_price(a, snap)
            for x in ("price", "price_unread", "price_unknown", "price_basis", "gold_at_attempt", "prestige_at_attempt"):
                if x in a:
                    row[x] = a[x]
            if cin:
                row.pop("price_unread", None)
                row.pop("key", None)
            elif a["what"] == "create_title" and "price" not in row and a.get("key"):
                # A drop not yet priced by the bridge: the last creation price this server read for the title
                last = _news_creation_price(a["key"], snap.get("actor_id"))
                if last is not None:
                    row["price_last_read"] = last
        elif r.get("what") in AI_VETO_WHATS:
            # (1093: -212.9 gold unexplained beside a mercenary company the news named
            # but did not date): every kind the bridge records goes through here, mercenaries and
            # constructions too, each with the call that vetoes that kind
            a = attempt_row(r)
            a.pop("dropped", None)
            goal = a.get("what") == "create_title" and bool(a.get("key")) and a.get("key") == goal_title()
            chain = (a.get("what") == "create_title" and not goal and bool(a.get("key")) and goal_title() is not None
                     and a.get("key") in SPARED_EVER.get(snap.get("actor_id"), ()))
            # (live act, 1075.01.04: a pilgrimage the seat's host_activity put to the AI passed, spared, and read
            # "no veto set for it"): under the activity veto a passed activity is one the seat's host_activity spared
            spared = a.get("what") == "activity" and "activity" in (snap.get("ai_vetoes") or [])
            a["sent_by"] = (VASSAL_OFFER_SENT_BY if a.get("what") == "vassal_offer"
                            else ACTIVITY_SPARED.format(key=a.get("key") or "this type") if spared
                            else CALL_IN_SENT_BY if a.get("what") == "call_in"
                            else GOAL_PASSED.format(key=a["key"]) if goal       # Spared, not unvetoed
                            else CHAIN_PASSED.format(key=a["key"], goal=goal_title()) if chain
                            else "the game's AI for your ruler" + (
                                "" if a.get("what") in (snap.get("ai_vetoes") or []) else " (no veto set for it)"))
            if a.get("what") in ACTED_PRICE_NOTE and "price" not in a:
                a["price_unread"] = ACTED_PRICE_NOTE[a["what"]]
            decision_row_price(a, snap)
            a["veto"] = {"tool": "do", "args": {"intent": "ai_veto", "args": {
                "op": "set", "what": a["what"], **({"keys": [a["key"]]} if a.get("what") == "decision" and a.get("key")
                                                   else {})}}}
            if a.get("what") in ("ally_call", "vassal_offer", "call_in"):
                a.pop("price_unread", None)
                a.pop("key", None)
            if a.get("what") == "call_in":
                a.update(call_in_war(a.get("war_id"), snap), joining_costs=call_in_costs(snap))
            if a.get("what") == "war":
                a.pop("key", None)
            if goal or spared or a.get("what") == "call_in" or (
                    a.get("what") != "decision" and a.get("what") in (snap.get("ai_vetoes") or [])):
                a.pop("veto", None)
            if goal:
                a["goal_title"] = True
            if chain:
                a.pop("veto", None)
                a["goal_chain"] = True
            acted.append(a)
    if dropped:
        out["ai_vetoed"] = list(dropped.values())
    if acted:
        out["ai_acted"] = acted
        # Beside what the AI did, the spending kinds still not vetoed and the one call that sets them
        su = spending_unset(snap.get("ai_vetoes"))
        if su:
            out["ai_veto_spending"] = su
    return out


#: The prestige an ally's joining costs is the script's, by his primary title's tier and
#: your side of the war (redesign.call_ally_cost): read here for each ally_call row
ALLY_PRICE_WHEN = "if he accepts and joins: the game charges the war's attacker by the ally's tier"


async def enrich_news(gw, actor_id, out: dict, vetoes) -> None:
    """The prestige each ally call in ai_vetoed / ai_acted would cost (by the ally's tier and
    your side of that war), and, while the perk veto holds, the points that are waiting."""
    R = _R()
    rows = [r for k in ("ai_vetoed", "ai_acted") for r in out.get(k) or []
            if isinstance(r, dict) and r.get("what") == "ally_call"]
    wars = None
    for r in rows:
        if wars is None:
            try:
                wars = await R._all_wars(gw)
            except R.WarsUnread:
                wars = []
        w = R._war_pick(wars, r.get("war_id")) if r.get("war_id") is not None else None
        side = None
        if w is not None:
            side = "attacker" if w.get("attacker_id") == actor_id else (
                "defender" if w.get("defender_id") == actor_id else None)
        tier = R._tier_of(R._char_section(await gw.read("query_character", {"character_id": r.get("ally_id")})))
        c = R.call_ally_cost(tier or None, side)
        r["prestige_if_joined"] = c if c is not None else "unknown: " + (
            "the war was not found in the war list" if w is None else "his tier or your side was not read")
        r["when"] = ALLY_PRICE_WHEN
    if isinstance(vetoes, list) and "perk" in vetoes and actor_id:
        ls = _d(await gw.read("query_lifestyle", {"character_id": actor_id}))
        have = {x.get("lifestyle"): x.get("points") for x in ls.get("lifestyles") or []
                if isinstance(x, dict) and isinstance(x.get("points"), int) and x.get("points") > 0}
        if have:
            now = [p for p in ls.get("unlockable_now") or [] if isinstance(p, str)]
            row = {"points": have, "unlockable_now": now, "held_for_you": PERK_VETO_NOTE}
            if now:
                row["next"] = AI_VETO_YOURSELF["perk"](now[0])
            else:
                row["why_none"] = ("no perk of a lifestyle with a point has every parent held, or no focus is set: "
                                   "query lifestyle lists next_perks")
            out["perk_points"] = row


def news_part(prev: dict, snap: dict) -> dict:
    """events_answered: the picks recorded since the last read (watched rulers only);
    budget: the reserve when a reserve is set or holds gold."""
    out: dict = {}
    picks = snap.get("event_picks")
    if isinstance(picks, list) and snap.get("event_watched"):
        last = max([p.get("seq") or 0 for p in prev.get("event_picks") or [] if isinstance(p, dict)] or [0])
        new = [pick_row(p) for p in picks if isinstance(p, dict) and (p.get("seq") or 0) > last]
        if new:
            out["events_answered"] = new
            # The picks a rule of yours decided, one short row each, kept on the news' first page (reply_fit's
            # observe `keep`): events_answered is the first list a long reply cuts to a later page, and the purse
            # row of such a pick is there only when gold fell
            mine = [rule_answer_row(r) for r in new if r.get("rule")]
            if mine:
                out["rules_answered"] = mine
    elif picks is None and prev.get("event_watched"):
        out["events_answered_unread"] = "query_event_rules did not answer: the event picks are unknown, not none"
    bud = snap.get("ai_budget")
    if isinstance(bud, dict) and ((bud.get("reserved_max") or 0) > 0 or (bud.get("reserved") or 0) > 0):
        out["budget"] = bud
    out.update(veto_news(prev, snap))
    return out
