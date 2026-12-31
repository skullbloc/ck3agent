"""What the game's program and the bridge write for programmers does not reach a seat.

A bridge reply carries, beside its values, sentences: the message of a function of the game's program ("Took decision. ..."
with the number the game's AI gave it), its debug log, the bridge's own notes on how a call was made. None of them is on a
window, and any may hold a number no window shows. This module is the one rule for them, at the bridge door
(`mcp_server._send_and_wait`) and once more at the last door (`shown.clean`):

* an id passes: a text without a blank (a key, a code, a date, a number);
* a name passes, under a key that holds a name the game's windows show (`is_name`);
* the window's own words pass, under the keys the bridge writes a tooltip into (`WINDOW_WORDS`): the reason the game shows
  beside a greyed-out button. Who reads them cleans the markup (redesign.engine_text);
* a few sentences of the bridge that tell the player something are said in our words (`SAID`);
* a refusal's reason in the program's words becomes its code (`REASONS`), or `REFUSED`;
* any other sentence is left out, whatever its key is called, and written to the server's own log.

A new key needs no entry: what this module does not know is left out. test_program_text.py reads the bridge's source for
every key that is written with a text and holds each against this rule.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

log = logging.getLogger("ck3agent.program_text")

#: Never told, whatever the text looks like
CLOSED = frozenset(("engine_result", "result_raw", "console_output", "script", "missing_anchor", "site",
                    "enabled_writes_file"))
#: The lines the game's log holds of a script: this server reads them (script_verdict, end_war_reading) and tells none
LOG_LINES = frozenset(("errors", "marks"))
LOG_ACTIONS = frozenset(("script_action", "query_script_log"))
#: Tooltip texts of the game's windows
WINDOW_WORDS = frozenset(("engine_reason", "engine_reasons", "game_reason", "answer_text"))
#: The replies whose `detail` is the window's sentence on an interaction (the bridge's list of what was sent)
SENT_ACTIONS = frozenset(("query_intent_results", "query_dispatch_result", "query_interaction_check", "send_interaction"))
NOT_A_WINDOW = frozenset(("decision", "war_declare"))
#: Keys beside `*_name` that hold a name or a line of a window
NAMES = frozenset((
    "name", "label", "text", "culture", "faith", "current_culture", "current_faith", "previous_culture", "previous_faith",
    "fascination", "bonus_fascination", "title", "house", "dynasty", "holder", "who_presses", "press_again_reason", "traits",
    "option", "options", "target_title", "target_titles", "modifier"))
#: The keys that say why a call was refused: their text becomes a code
WHY = frozenset(("reason", "error", "rejection_reason", "reject_reason", "refused_by", "block_reason", "outcome_reason",
                 "not_backable_reason", "underlying", "failed_check", "cull_reason", "outer_reason"))
#: Of the interactions open here, those whose answer can be a "maybe" (ai_maybe in the game's file): a sum above 0 and below
#: 100 is then a chance in 100, not a yes
AI_MAYBE = frozenset(("demand_conversion_interaction", "imprison_interaction", "liege_dismiss_entrenched_regency_interaction",
                      "revoke_title_interaction", "take_vows_interaction"))
REFUSED = "refused_in_program_words"
#: What a reply of the bridge did not read or cut (read_gaps.h), and why the game was not asked: the bridge's own fixed words,
#: by their form; and how long a scheme takes, as the window counts it. Nothing else passes under these keys
OWN_WORDS = {"unread": re.compile(r"[a-z][a-z' ,-]{0,80}\Z"),
             "cut": re.compile(r"[a-z][a-z' ,-]{0,80}: the first \d{1,6}(?: of \d{1,6})?\Z"),
             "takes": re.compile(r"(?:(?:, | and |, and )?\d{1,4} (?:day|week|month|year)s?){1,3}\Z"),
             "not_asked": re.compile(r"the game was (?:not asked|asked and gave no answer in time)\b[^\d]{0,120}\Z")}
#: The game program's sentences on a decision, by what they say, and our code for each
REASONS = (("does not fulfill ai_potential", "ai_potential_not_met"), ("cannot afford decision", "cannot_afford"),
           ("cannot take decision", "decision_unavailable"),
           ("must not act as the human player", "actor_is_the_human_player"))
#: A decision taken as the player's window takes it (CK3_BRIDGE_PLAYED_ACTS): its code, then the options open now by key, or
#: the game's words for the conditions not met. The bridge cuts a reason at 250 characters.
OPTIONS_OPEN = re.compile(r"(?:decision_option_(?:required|not_open): the options open now|decision_no_option_open: shown but not open now)"
                          r": [\w.-]+(?:, ?[\w.-]*)*\Z")
NOT_MET = "decision_conditions_not_met: "
REASON_CUT = 250
#: What the bridge's reads say when they find nothing, word for word: fixed words that hold nothing of the game
NOT_FOUND = frozenset((
    "actor not found", "target not found", "character not found", "character_a not found", "character_b not found",
    "dynasty not found", "missing actor_id or target_id", "missing character_id_a or character_id_b",
    "missing dynasty_id and no controlled character dynasty", "county not found or navigation failed", "no title realm data",
    "building type DB not found", "CHARACTER_DB not available", "character is unlanded", "no held titles", "the held titles did not read",
    "no primary title found", "no heirs found on primary title", "missing interaction_type",
    "could not resolve capital for character_a", "could not resolve capital for character_b"))
#: The bridge's sentences that tell a player something, by how they begin, and how they are said
SAID = (
    ("This council task targets a title", "this council task needs a county: pass target_title_id "
                                          "(do action_class='fabricate_targets' lists those for a claim)"),
    ("The seat's councillor is DEAD or the seat is EMPTY", "nobody sits on this council seat, so the task would do nothing; "
                                                           "the game's AI fills the seat: set the task again then"),
    ("Seat is VACANT", "nobody sits on this council seat, so the task would do nothing; the game's AI fills the seat: set the "
                       "task again then"),
    ("executor council seat is VACANT", "nobody sits on the council seat this task belongs to"),
    ("this library does not change a realm law", "no realm law is changed through this toolkit while your ruler is at war: the "
                                                 "toolkit's own rule, not the game's. Ask again when his wars are over"),
    ("the game's seat swap", "the two councillors trade seats; your ruler's AI may move them again"),
    ("the AI's move orders for this army are dropped until then", "the AI's move orders for this army are dropped until then; "
     "the AI may still split, merge or disband it, and it besieges an enemy holding it stands on but does not march to one"),
    ("an independent ruler has no liege", "an independent ruler has no liege, so there is no faction to create or join"),
    ("bordering_realms: counties adjacent", "bordering_realms: the counties next to your realm (yours and your vassals') that "
     "others hold, by their top liege; `neighbors` is for the county asked about"),
    ("Conquest targets by de-jure duchy", "by duchy: the counties still to take, each with its holder and the ruler a war for it is "
     "declared on (war_target_id); without toward, the duchies you partly hold and those next to your realm. conquerable_now is the "
     "game's own check of a conquest war, null where the game was not asked (not_asked says why); kinship bars no war"),
    ("est_days_to_full: at least about", "est_days_to_full: at least about that many days at the game's base rate, 10% of its full "
     "strength a month; modifiers are not read. No window gives such a time for levies"),
    ("cost is null: the hire price", "the hire price is worked out by the game for each ruler; the hire checks it "
                                     "as it is sent"),
    ("Whether the ruler's culture/innovations unlock", "whether your culture has a type open is decided by the game as you recruit; "
     "fielded_regiments above 0 means your realm fields it already"),
    ("candidates only: declarable here", "candidates, marked by the bridge from your wars, claims, alliances and truces; whether the game "
     "takes the war is asked by cbs(target_id)"),
    ("your government buys regiments with prestige", "your government buys regiments with prestige: the price is twice the "
                                                     "type's buy cost; upkeep is gold"),
    ("your government buys regiments with gold", "your government buys regiments with gold"),
    ("your government was not read", "your government was not read: whether the price is gold or prestige is not known"),
    ("the ruler's government was not read", "your government was not read: whether the price is gold or prestige is not known, so "
                                            "nothing was bought"),
    ("this build of the bridge has no Windows address", "this call does not work on Windows; nothing was sent to the game"),
    ("this build has no Windows address", "this does not work on Windows; nothing was set"),
    ("the uncosted law setter has no Windows address", "this call does not work on Windows; nothing was sent to the game"),
    ("the pre-validation did not run", "the game did not answer in time; nothing was sent"),
    ("This session has spent its decision budget", "this session has spent its budget of decisions for this game year; reads go "
                                                   "on, and orders again next year"),
    ("character is unlanded", "this character holds no land"), ("Character is unlanded", "this character holds no land"),
    ("Character has no landed titles", "this character holds no landed title"),
    ("Character holds no titles", "this character holds no title"),
    ("title_id must be a county", "title_id must be a county's"),
    ("axis values must be integers", "each value is a whole number from -100 to 100; nothing was written"),
    ("refused: others_in_counties", "refused: others_in_counties takes county title ids, comma separated, at most 64"),
    ("the bridge's reads: a focus, a point", "read here: a focus, a point in the perk's lifestyle, that you do not have the perk, "
     "and that you have every perk before it; the game asks the rest as the perk is taken"),
)
#: Marks of the program's own talk inside a text that stands under a window's key
PROGRAM = re.compile(r"\bai_\w+|\b\w+::\w+|\b0x[0-9a-fA-F]{4,}|\b\w+\(\)|\bCanExecute\b|\bExecute\b|\bSIG[A-Z]{3,}\b|^\s*[{\[]")
_ID = re.compile(r'[^\s{}"]{0,200}\Z')
_ANSWER = re.compile(r"\Aai_accept (-?\d+(?:\.\d+)?)(?:: ?(.*))?\Z", re.S)
_PRICE = re.compile(r"\Acurrency=(\w+) cost=(-?\d+) have=(-?\d+)\Z")
_LOGGED = re.compile(r"cannot be sent\. Reason: *(.+?)[\s\]]*\Z", re.S)
_GONE = object()


def is_name(key: str) -> bool:
    return key in NAMES or key.endswith(("_name", "_names"))


def said(text: str) -> Optional[str]:
    """One of the bridge's few sentences to a player, in our words, else None."""
    return next((ours for start, ours in SAID if text.startswith(start)), None)


def code(text: Any) -> str:
    """A refusal's reason as an id: itself when it is one, the code of the program's sentence, else REFUSED."""
    s = str(text or "").strip()
    if _ID.match(s) or s in NOT_FOUND:
        return s
    if OPTIONS_OPEN.match(s):
        return s if len(s) < REASON_CUT else s.rsplit(",", 1)[0] + ", and more"
    if s.startswith(NOT_MET) and window(s[len(NOT_MET):]):
        return s
    low = s.lower()
    hit = next((c for needle, c in REASONS if needle in low), None)
    if hit:
        return hit
    m = re.match(r"([a-z][a-z0-9]*(?:_[a-z0-9]+)+):", s)      # scheme_call_crashed: <what the program said>
    return m.group(1) if m else REFUSED


def window(text: str, interaction: Any = None) -> Optional[str]:
    """A window's sentence, with the recipient's sum and a title's price said in words; None for the program's talk. What
    the sum means is said where `interaction` is known, and not of a sum that the rule would call no refusal."""
    m = _ANSWER.match(text)
    if m:
        words = (m.group(2) or "").strip()
        rule = ("" if not interaction or float(m.group(1)) > 0 else
                "; 0 to 100 is a chance in 100, from 100 a yes" if interaction in AI_MAYBE else "; above 0 is a yes")
        head = f"he would refuse (his answer's sum is {m.group(1)}{rule})"
        return head + (f": {words}" if words and not PROGRAM.search(words) else "")
    m = _PRICE.match(text)
    if m:
        cur, cost, have = m.group(1), int(m.group(2)) / 100000, int(m.group(3)) / 100000
        return f"the price is {cost:g} {cur}, you hold {have:g}"
    return None if PROGRAM.search(text) else text


def game_log_words(errors: Any) -> list:
    """Of the lines the game's log holds of a script, the sentences a window shows: why an interaction cannot be sent."""
    out = []
    for e in errors or []:
        m = _LOGGED.search(e) if isinstance(e, str) else None
        if m and not PROGRAM.search(m.group(1)) and m.group(1).strip() not in out:
            out.append(m.group(1).strip())
    return out


def _text(action: str, key: str, s: str, row: dict, interaction: Any = None) -> Any:
    if key in WINDOW_WORDS or (key == "detail" and action in SENT_ACTIONS and row.get("action_name") not in NOT_A_WINDOW
                               and not _ID.match(s)):
        return next((w for w in (window(s, row.get("action_name") or interaction),) if w is not None), _GONE)
    if _ID.match(s) or is_name(key) or key in OWN_WORDS and OWN_WORDS[key].match(s):
        return s
    if key in WHY:
        return code(s)
    ours = said(s)
    return _GONE if ours is None else ours


def told(action: str, reply: Any, *, own_log: bool = False) -> Any:
    """A bridge reply with only ids, names, the window's words and our own sentences in it. `own_log` keeps a script's log
    lines, for this server's own reading of them."""
    gone: set = set()

    def walk(x: Any, key: str, row: dict) -> Any:
        if isinstance(x, dict):
            out = {}
            for k, y in x.items():
                k = str(k)
                if k in LOG_LINES and own_log:
                    out[k] = y
                    continue
                z = _GONE if k in CLOSED or (k in LOG_LINES and y) else walk(y, k, x)
                if z is _GONE:
                    gone.add(k)
                else:
                    out[k] = z
            if x.get("action_name") == "decision" and isinstance(x.get("detail"), str) and "failed_check" not in out \
                    and x.get("status") == "rejected":
                out["rejection_reason"] = code(x["detail"])
            return out
        if isinstance(x, (list, tuple)):
            rows = [walk(y, key, row) for y in x]
            if any(r is _GONE for r in rows):
                gone.add(key)
            return [r for r in rows if r is not _GONE]
        return _text(action, key, x, row, about) if isinstance(x, str) else x
    about = reply.get("interaction") if isinstance(reply, dict) else None
    out = walk(reply, "", {}) if isinstance(reply, (dict, list)) else reply
    if gone:
        log.info("%s: the program's own text left out: %s", action, ", ".join(sorted(gone)))
    return out


def at_the_door(action: str, reply: Any) -> Any:
    """The bridge door's call: every reply a tool's work starts from."""
    return told(action, reply, own_log=action in LOG_ACTIONS)
