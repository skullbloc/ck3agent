"""Player parity for the reads: what another ruler's read may say is limited to a list.

One module, called at both seat entry points that serve these reads (mcp_server.query and
redesign inspect), so the two cannot disagree.

Schemes: the bridge marks each scheme `is_secret` (its type) and `exposed` (known to its target).
A player sees every scheme he runs. Of anyone else's he has one list, the discovered secret
schemes against him (gui/window_intrigue.gui GetKnownSchemes): what is plotted, not who plots it.
The rest are dropped, and nothing in the reply says that one was.

Hooks: the bridge has no "known" flag for a hook. A player sees the hooks he holds and the
hooks held on him; another character's hooks are dropped (and the reply says so), except a
row between that character and the seat's own ruler.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable, Optional

import event_twins as _twins
import opinion_text as _optext
import reply_fields as _rf
import reopened as _reopened

SCHEME_DOMAINS = ("schemes", "incoming_schemes")
HOOK_DOMAINS = ("hooks",)
PARITY_DOMAINS = SCHEME_DOMAINS + HOOK_DOMAINS

# on every scheme reply, whether or not a row was dropped: a count, or a note only when one was, would tell the seat
# that an unexposed plot exists
HIDDEN_SCHEMES_NOTE = ("only secret schemes against you that were found out are listed, as in the game: neither one nobody "
                       "has exposed, nor an open one (a sway, a courtship), nor who is behind any of them; an empty list is no proof of safety")
FOREIGN_SCHEMES_NOTE = "another ruler's schemes, and those against him, are not shown to a player; your own against him are"
FOREIGN_HOOKS_NOTE = ("another character's hooks are not shown (a player sees only the hooks he holds and "
                      "those held on him; the game gives no 'known' mark for others)")


def _i(v: Any) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _seen(row: dict) -> bool:
    """Is this scheme against the seat on its list of discovered ones? Exposed is "known to the target"
    (SCHEME_WINDOW_EXPOSED_TOOLTIP); the list is headed Discovered secret schemes, so an open one is on none."""
    return row.get("exposed") is True and row.get("is_secret") is not False


#: What the game shows of a found-out scheme (reply_fields.TABLE's entry of this name): never who runs it: the discovery
#: event says "we do not yet know who" (hostile_scheme_discovery.2001.intro), and its owner is named only when the scheme is
#: broken (.1002). Not its agents: the game lists the DISCOVERED ones (SCHEME_WINDOW_MEMBER_LIST), and the bridge writes every
#: filled slot. Nor `invalidated`: it counts ended schemes, secret too.
DISCOVERED = "query_incoming_schemes, discovered"
#: Nor that a part did not read: it can be a plot nobody has found out that did not.
SCHEMES_UNSAID = ("degraded", "fault_count", "truncated", "note", "hint", "retryable", "incomplete", "unread", "cut")
#: On every reply about another's schemes, whether or not one has agents.
AGENTS_NOTE = "its agents are not listed: this toolkit cannot tell a discovered one from the rest"


def filter_reply(domain: str, reply: Any, asked_id: int, seat_ids: Iterable[int]) -> Any:
    """The reply as a player would see it. `asked_id` is the character the read is about (0 =
    the seat's own); `seat_ids` the rulers this seat holds (empty when unread: then a nonzero
    asked id is treated as foreign, the restrictive direction)."""
    if domain not in PARITY_DOMAINS or not isinstance(reply, dict):
        return reply
    seat = {_i(x) for x in seat_ids if _i(x) > 0}
    asked = _i(asked_id) or _i(reply.get("character_id"))
    own = _i(asked_id) == 0 or asked in seat
    out = dict(reply)
    if domain in SCHEME_DOMAINS:
        key = "incoming_schemes" if domain == "incoming_schemes" else "schemes"
        rows = reply.get(key)
        if not isinstance(rows, list) or (own and domain == "schemes"):
            return reply
        rows = [r for r in rows if isinstance(r, dict)]
        if own:
            kept = [_rf.cut(DISCOVERED, r) for r in rows if _seen(r)]
        elif domain == "incoming_schemes":           # the seat's own schemes against him: its own window lists them
            kept = [r for r in rows if _own(r.get("schemer_id"), {x & _ID24 for x in seat})]
        else:                                        # even one against the seat: the ruler asked about would be the answer
            kept = []
        out = {**_rf.cut(DISCOVERED, {k: v for k, v in out.items() if k != key and k not in SCHEMES_UNSAID}), key: kept}
        if "count" in out:
            out["count"] = len(kept)
        if "dangerous_count" in out:
            out["dangerous_count"] = sum(1 for r in kept if r.get("dangerous") is True)
        # a read cut short is not said here: it can be a plot nobody has found out that did not read
        out["parity_note"] = f"{HIDDEN_SCHEMES_NOTE}; {AGENTS_NOTE}" if own else FOREIGN_SCHEMES_NOTE
        return out
    rows = reply.get("hooks")
    if own or not isinstance(rows, list):
        return reply
    out["hooks"] = [r for r in rows if isinstance(r, dict) and _i(r.get("other_id")) in seat]
    for k in ("count", "hook_count", "total"):
        if k in out:
            out[k] = len(out["hooks"])
    out["parity_note"] = FOREIGN_HOOKS_NOTE
    return out


# ── the one gate every seat read passes (mcp_server call_tool) ───────────────────────────
#
# DENY BY DEFAULT. A read about another ruler answers only when its route is listed OPEN here; a route that is not
# listed (a domain, subject or listing added later) answers about the seat's own rulers and nobody else's. Of a
# character read only CHARACTER_FIELDS pass, so a field the bridge adds later is hidden until it is listed. What
# may never be shown of another character is dropped from every reply, whichever tool composed it (SCRUBBED).

#: OPEN routes, by what the game's own interface shows. TRACED: the interface file that shows it. UNTRACED: open
#: because the game is known to show it, not yet traced to an interface file.
_SCHEMES = "gui/window_intrigue.gui GetKnownSchemes: the seat's own, and those against it that were found out"
TRACED = {
    "query:character": "gui/window_character.gui (CHARACTER_FIELDS only)",
    "inspect:character": "gui/window_character.gui (CHARACTER_FIELDS only)",
    "query:realm": "gui/window_character.gui (without income)", "inspect:realm": "gui/window_character.gui (without income)",
    "query:wars": "gui/window_war_overview.gui", "inspect:wars": "gui/window_war_overview.gui",
    "query:war_score": "gui/window_war_overview.gui", "inspect:war_score": "gui/window_war_overview.gui",
    "query:election": "gui/window_title_election.gui",
    # filtered by filter_reply
    "query:schemes": "the seat's own only", "inspect:schemes": "the seat's own only",
    "query:incoming_schemes": "gui/window_intrigue.gui GetKnownSchemes", "inspect:incoming_schemes": "gui/window_intrigue.gui GetKnownSchemes",
    "query:hooks": "own and those held on the seat only", "inspect:hooks": "own and those held on the seat only",
}
_CHAR, _COUNTY, _TITLE = "gui/window_character.gui", "gui/window_county_view.gui", "gui/window_title.gui"
_DIPLO = f"{_CHAR} GetDiplomacyItems and its tooltip (realm_window_l_english.yml)"
_OPINION = f"gui/shared/cooltip.gui (his opinion of the player), {_CHAR} (his opinion of his own liege)"
_NO_RULER = "the game's own rules, about no ruler"
_OWN_ROWS = "the seat's own rows only"
#: Traced field by field in docs/parity-traces.md; what a player does not see is dropped at the door (`received`).
for _names, _why in (
        (("query:alliances", "inspect:diplomacy", "query:relations", "inspect:relations"), _DIPLO),
        (("query:claimants", "inspect:claimants"), "gui/window_title_claimants.gui"),
        (("query:claims", "inspect:claims"), f"{_CHAR} GetClaims"),
        (("query:county", "inspect:county", "query:development", "inspect:development"), _COUNTY),
        (("query:de_jure", "query:titles", "inspect:title", "inspect:title_hierarchy"), _TITLE),
        (("query:dynasty", "inspect:dynasty"), "gui/window_dynasty_house.gui, window_dynasty_legacy.gui"),
        (("query:laws", "inspect:laws"), f"{_TITLE} GetSuccessionDescription (the succession and gender laws only), gui/window_my_realm.gui GetOverlord"),
        (("query:opinion", "inspect:opinion", "query:opinion_breakdown", "inspect:opinion_breakdown"), _OPINION),
        (("query:succession", "inspect:succession", "query:title_succession", "inspect:title_succession"),
         f"{_TITLE} GetLineOfSuccession (how many heirs it draws: not known)"),
        (("query:title_history",), "gui/window_title_history.gui"),
        (("query:marriage_candidates", "inspect:marriage"), "gui/interaction_marriage.gui"),
        (("query:heir_education", "inspect:heir_education"), f"{_CHAR} open_focus_button"),
        (("query:characters", "inspect:guardian_candidates"), f"{_CHAR}, gui/window_character_finder.gui"),
        (("query:diplomatic_range",), "gui/interaction_menu_window.gui OutsideDiplomaticRange (of the player only)"),
        (("query:war_declarations",), "gui/window_war_overview.gui, each war (no count of the world's)"),
        (("query:traits", "query:trait_compatibility", "query:law_groups", "query:buildings"), _NO_RULER),
        (("query:scheme_inits", "query:council_tasks", "inspect:pending"), _OWN_ROWS),
        (("query:adjacency", "query:map_graph", "query:neighbors"),
         f"the map; of a ruler only who holds a county and under whom, its faith, culture, development, control: {_COUNTY}, {_CHAR}"),
        (("query:event_log", "inspect:more"), "made of replies already limited")):
    TRACED.update(dict.fromkeys(_names, _why))
UNTRACED: frozenset = frozenset()
#: The arguments that name whose view a read takes, per tool; `target_id` names the other party and is no view.
VIEW_ARGS = {"query": ("character_id",), "inspect": ("character_id",), "discover": ("actor_id", "character_id"),
             "observe": ("character_id",), "plan_war": ("character_id",), "succession_plan": ("character_id",),
             "cbs": ("character_id",), "do": ("character_id",)}
#: Tools that act as a ruler: they answer (a read-back, a price, a pre-check, a list) before the bridge refuses the
#: write, so one asked as a ruler this seat does not hold runs nothing. session is not one: it takes a ruler.
ACT_ARGS = {"set_phase": ("character_id",), "steer": ("character_id",), "pass_turn": ("character_id",),
            "declare_war": ("character_id",)}
#: What a character read may say of another ruler.
CHARACTER_FIELDS = frozenset((
    "id", "character_id", "name", "house_name", "dynasty_name", "house_id", "dynasty_id", "culture", "culture_key",
    "culture_id", "faith", "faith_key", "faith_id", "alive", "death_date", "death_reason", "age", "birth_date",
    "is_female", "gold", "prestige", "piety", "monthly_change", "dread", "merit", "is_imprisoned", "imprisoner_id",
    "is_kin", "same_house", "same_dynasty", "relation", "skills", "traits", "spouses", "spouse_id", "primary_spouse_unread", "betrothed",
    "father_id", "mother_id", "children", "liege_id", "top_liege_id", "has_realm",
    "domain_size", "realm_size", "vassal_count", "military_strength", "is_ai", "primary_title", "tier",
    "primary_title_id", "primary_title_idx", "primary_title_key", "primary_title_name", "ruler_tier",
    # the reply's own words
    "request_id", "tick", "game_date", "action", "success", "error", "reason", "detail", "code", "played_line",
    "personality_in_words", "health_in_words", "name_pending", "note", "subject", "more", "titles_named", "raw_name"))
#: Never shown of another character, in any reply: the AI's personality numbers and exact health (the game
#: words both: `in_words` gives its words instead), exact stress, what he earns and spends. A health number is shown of nobody,
#: the seat's own ruler included (`_walk`).
SCRUBBED = ("personality", "engine", "stress", "health", "income_breakdown")
#: words that carry a scrubbed number
SCRUBBED_WITH = {"health": ("warning",)}
#: never shown of anyone: what an AI leader's chance to press his demand is (the bridge writes it under both names)
NEVER_SHOWN = ("ai_press_chance_pct", "ultimatum_progress_pct")
#: his realm's money, and how many vassals he may have (gui/window_my_realm.gui, the player's own realm only)
_REALM_HIDDEN = ("income", "income_breakdown", "expenses", "vassal_limit")
NOT_SHOWN_NOTE = "not shown of another ruler (limited to what a player is known to see)"
_ID24 = 0xFFFFFF


#: The game's words for an AI character's personality (localization ai_personality_l_english.yml, the bold words of
#: each <axis>[_strong][_neg]_explanation; energy and sociability have none) and its two cut-offs
#: (common/defines/00_defines.txt MINIMUM_ and STRONG_VALUE_FOR_PERSONALITY_DESCRIPTION).
PERSONALITY_WORDS = {"honor": ("honorable", "dishonorable"), "greed": ("greedy", "generous"),
                     "rationality": ("rational", "irrational"), "boldness": ("bold", "cowardly"),
                     "zeal": ("zealous", "cynical"), "vengefulness": ("vengeful", "forgiving"),
                     "compassion": ("compassionate", "cruel")}
WORD_MIN, WORD_STRONG = 25, 75
#: The game's health words by level (common/defines/00_defines.txt HEALTH_STATE_LEVELS_VALUES and _TEXTS). A level belongs to the
#: word below it: the program takes the first level that is not under the value (3.0 itself is still "Poor").
HEALTH_WORDS = ((0.0, "Dying"), (1.0, "Near death"), (3.0, "Poor"), (5.0, "Fine"), (7.0, "Good"))
HEALTH_TOP = "Excellent"


def health_word(health: float) -> str:
    """The character window's word for a health number."""
    return next((w for lim, w in HEALTH_WORDS if health <= lim), HEALTH_TOP)


def health_shown(row: Any) -> Optional[str]:
    """The window's word for a character's health, whoever he is, the seat's own ruler too: the one reading of it. The bridge
    door gives the word already (`health_in_words`); a row that still has the number is worded here. None: not read, or dead."""
    if not isinstance(row, dict) or row.get("alive") is False:
        return None
    h = row.get("health")
    if _n(h) and h != 0:                                          # 0.0: the bridge could not read it
        return health_word(h)
    w = row.get("health_in_words")
    return w if isinstance(w, str) and w else None


#: The words of a health a modifier adds or takes (common/defines/00_defines.txt NModifier HEALTH_VALUE_FORMAT_THRESHOLDS and
#: _KEYS, modifier_value_format_l_english.yml): the game prints these in place of the number. As above, a threshold
#: belongs to the word below it: 0.25 is a small boost.
HEALTH_CHANGE_WORDS = ((-6, "The Reaper Approaches"), (-4.5, "Catastrophic Penalty"), (-3, "Critical Penalty"), (-1, "Severe Penalty"),
                       (-0.75, "Major Penalty"), (-0.5, "Moderate Penalty"), (-0.25, "Minor Penalty"), (0, "Tiny Penalty"),
                       (0.09, "Tiny Boost"), (0.25, "Small Boost"), (0.5, "Medium Boost"), (0.75, "Significant Boost"),
                       (1, "Huge Boost"), (2, "Massive Boost"))
HEALTH_CHANGE_TOP = "Godlike Boost"
#: The modifiers the game words so (common/modifier_definition_formats/00_definitions.txt: "has custom code overwrite"). Every
#: other kind is printed as a number, or not at all.
HEALTH_MODIFIERS = frozenset(("health", "child_health", "adult_health", "elderly_health", "negate_health_penalty_add"))


def health_change_words(amount: float) -> str:
    """The words the game prints for a health of `amount` in a modifier."""
    return next((w for lim, w in HEALTH_CHANGE_WORDS if amount <= lim), HEALTH_CHANGE_TOP)


def _n(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def in_words(row: dict) -> dict:
    """What the character window says of the numbers `scrub` drops: his personality as at most two tendencies (the
    game names two; that they are the two largest is inferred, no file says it) and his health's word."""
    out: dict = {}
    p = row.get("personality")
    if isinstance(p, dict) and p and row.get("is_ai") is not False:       # the game words no player's personality
        big = sorted(((abs(p[k]), k) for k in PERSONALITY_WORDS if _n(p.get(k)) and abs(p[k]) >= WORD_MIN),
                     key=lambda t: (-t[0], t[1]))[:2]
        out["personality_in_words"] = ", ".join(sorted(
            ("very " if a >= WORD_STRONG else "somewhat ") + PERSONALITY_WORDS[k][p[k] < 0] for a, k in big)) or "balanced"
    w = health_shown(row)
    if w:
        out["health_in_words"] = w
    return out


def as_shown(row: dict) -> dict:
    """Another ruler's purse as his window prints it (gui/window_character.gui, core_l_english.yml
    PRESTIGE_WITH_BALANCE_TOOLTIP): whole coins, the monthly balance to one decimal, and not which part of the balance
    is the bridge's own `prestige_tail`."""
    out = {k: round(row[k]) for k in ("gold", "prestige", "piety", "dread") if isinstance(row.get(k), float)}
    m = row.get("monthly_change")
    if isinstance(m, dict):
        out["monthly_change"] = {k: round(v, 1) if isinstance(v, float) else v for k, v in m.items() if k != "prestige_tail"}
    return out


def _own(v: Any, seat: set) -> bool:
    return (_i(v) & _ID24) in seat


#: rows asked of the bridge beyond the number wanted when the browser sorts by a purse: the bridge cuts its list by the exact
#: value, and which of two purses that read the same is the fuller no window tells. The bridge's own most is 500
SEARCH_BEYOND, SEARCH_MOST = 100, 500


def rows_to_ask(params: Any) -> Optional[int]:
    """How many rows the character browser asks of the bridge, None where its own number stands (a sort by whole numbers)."""
    p = params if isinstance(params, dict) else {}
    n = _i(p.get("max_results"))
    return min(SEARCH_MOST, n + SEARCH_BEYOND) if p.get("sort") == "gold" and n > 0 else None


def ties_by_name(reply: dict, wanted: int = 0, asked: Optional[int] = None) -> dict:
    """The character browser's rows sorted by their value as shown, equal ones by name: the program sorts by the exact value,
    and which of two purses that read the same is the fuller no window tells. A row without the value counts as equal. With
    `asked` rows asked for `wanted`, the cut is made here on the shown value: when the bridge's list was cut too, the rows
    that read as its last one does are left out whole, because the cut chose among them by the exact value."""
    rows, key = reply.get("characters"), str(reply.get("sort") or "military")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return reply
    low = reply.get("sort_order") == "asc"

    def place(r: dict) -> tuple:
        v = r.get(key) if key in r else (r.get("skills") or {}).get(key) if isinstance(r.get("skills"), dict) else None
        n = round(v) if _n(v) else None
        return (n is None, 0 if n is None else n if low else -n, str(r.get("name") or ""), _i(r.get("id")))
    rows, out = sorted(rows, key=place), dict(reply)
    if asked and wanted > 0:
        if len(rows) >= asked:
            edge = place(rows[-1])[:2]
            whole = [r for r in rows if place(r)[:2] != edge]
            if len(whole) < wanted:
                out["left_out"] = f"those whose {key} reads the same as the next in order: more than one list holds"
            rows = whole
        rows = rows[:wanted]
        if "returned" in out:
            out["returned"] = len(rows)
    return {**out, "characters": rows}


#: The bridge's feeds of every ruler's doings: the lists each reply may hold, the key that names whose a row is, and
#: the param that limits it. Only the seat's rows leave the bridge door, and no count of the rest.
WORLD_FEEDS = {
    "query_scheme_inits": (("scheme_inits",), "owner_id", "limit"),
    "query_council_tasks": (("assignments", "hook_assignments"), "ruler_id", "limit"),
    "query_intents": (("pending", "completed"), "actor_id", None),
    "query_intent_results": (("results", "completed"), "actor_id", "max_count"),
}
FEED_MAX = 64
#: The lists the bridge gives oldest first (intent_queue.cpp completed_snapshot): a limit keeps their end. The others come
#: newest first, or are a queue in its order.
NEWEST_LAST = frozenset((("query_intent_results", "results"), ("query_intent_results", "completed"), ("query_intents", "completed")))
_FEED_COUNTS = ("count", "pending_count", "completed_count", "total_recorded", "total", "event_count")


def own_feed(action: str, reply: Any, seat_ids: Iterable[int], limit: int) -> Any:
    """A world feed cut to the seat's rows where it is read, before anything counts, limits or cuts it."""
    if not isinstance(reply, dict):
        return reply
    keys, whose, _ = WORLD_FEEDS[action]
    seat = {_i(x) & _ID24 for x in seat_ids if _i(x) > 0}
    out = {k: v for k, v in reply.items() if k not in _FEED_COUNTS}
    for k in keys:
        if isinstance(reply.get(k), list):
            rows = [r for r in reply[k] if isinstance(r, dict) and _own(r.get(whose), seat)]
            n = limit if 0 < limit <= FEED_MAX else FEED_MAX
            out[k] = rows[-n:] if (action, k) in NEWEST_LAST else rows[:n]
    first = next((k for k in keys if isinstance(out.get(k), list)), None)
    if first is not None:
        out.update({c: len(out[first]) for c in ("count",) if c in reply})
    return out


def _count_of(v: dict, kept: dict) -> None:
    """A row count beside a list that lost rows says the rows shown; one that cannot be put right leaves."""
    lost = [(len(x), len(kept[k])) for k, x in v.items() if isinstance(x, list) and isinstance(kept.get(k), list)
            and len(kept[k]) < len(x)]
    for c in ("count", "event_count", "total", "total_count", "returned"):
        if lost and _n(v.get(c)):
            if len(lost) == 1 and v[c] == lost[0][0]:
                kept[c] = lost[0][1]
            else:
                kept.pop(c, None)


def _routes(tool: str, args: dict) -> list:
    if tool == "query":
        ds = args.get("domains") if isinstance(args.get("domains"), list) and args.get("domains") else [args.get("domain")]
        return [f"query:{d}" for d in ds]
    if tool == "inspect":
        return [f"inspect:{args.get('subject')}"]
    return [tool]


def acts(tool: str, args: Any) -> bool:
    """Does this call act as the ruler it names (so only one the seat holds may be named)?"""
    return tool in ACT_ARGS or (tool == "do" and isinstance(args, dict) and bool(args.get("intent")))


def foreign_views(tool: str, args: Any) -> list:
    """The nonzero ids this call names as the ruler it reads or acts as ([] for a call about the seat).
    `args` are the call's arguments as its tool will receive them (mcp_server coerces them by the tool's own schema
    first: "38660.0" and "+38660" reach the tool as 38660). A spelling left here that is no plain integer is read as
    one where it can be and is another's (-1) where it cannot, never the seat's."""
    a = args if isinstance(args, dict) else {}
    out = []
    for k in VIEW_ARGS.get(tool) or ACT_ARGS.get(tool, ()):
        v = a.get(k)
        if v is None or v == "":
            continue
        if not isinstance(v, int):                   # bool is an int: True reaches a tool as 1
            try:
                v = int(float(str(v).strip()))
            except (ValueError, OverflowError):
                v = -1
        if int(v) != 0:                              # a negative id wraps to a real one in 32 bits
            out.append(int(v))
    return out


def refused_routes(tool: str, args: Any, seat_ids: Iterable[int]) -> list:
    """The routes of this call that are not open about another ruler ([] when it may run)."""
    seat = {_i(x) & _ID24 for x in seat_ids if _i(x) > 0}
    if all(_own(v, seat) for v in foreign_views(tool, args)):
        return []
    if acts(tool, args):
        return [tool]
    return [r for r in _routes(tool, args) if r not in TRACED and r not in UNTRACED]


def refusal_text(routes: list, own_read: bool = True, act: bool = False) -> str:
    if not own_read:
        return ("which rulers are yours did not read, so whether this one is could not be told, and it answers about "
                "your own ruler only. Nothing was read; ask again, or with character_id 0")
    if act:
        return f"{routes[0]} acts as a ruler this session holds, and it does not hold this one. Nothing was read or sent"
    return (f"{', '.join(r.replace(':', ' ') for r in routes)} answers about your own ruler only. Nothing was read")


def _scheme_start(row: dict) -> bool:
    """A scheme-start feed row: it says who began which scheme and not whether it is secret."""
    return "scheme_type" in row and "owner_id" in row and "is_secret" not in row


def _hidden_row(row: Any, seat: set) -> bool:
    if not isinstance(row, dict):
        return False
    if _scheme_start(row):
        return not _own(row.get("owner_id"), seat)
    return "task_type_ref" in row and "ruler_id" in row and not _own(row.get("ruler_id"), seat)


def _walk(v: Any, own: bool, seat: set) -> Any:
    if isinstance(v, list):
        return [_walk(x, own, seat) for x in v if not _hidden_row(x, seat)]
    if not isinstance(v, dict):
        return v
    who = next((v[k] for k in ("id", "character_id") if _i(v.get(k)) > 0), None)
    if who is not None:
        own = _own(who, seat)
    drop: set = {k for k in NEVER_SHOWN if k in v}
    if not own:
        drop |= {k for k in SCRUBBED if k in v}
        drop |= {w for k in tuple(drop) for w in SCRUBBED_WITH.get(k, ()) if w in v}
    if who is not None and not own:
        v = {**v, **as_shown(v)}
        if "dread" in v and "primary_title_id" in v and _i(v["primary_title_id"]) in (0, -1, _ID24):
            v = {k: x for k, x in v.items() if k != "dread"}      # his window gives the dread of a ruler with land only
    if isinstance(v.get("scheme_inits"), list):      # how many schemes the whole world began
        drop.add("total_recorded")
    word = health_shown(v) if own and _n(v.get("health")) else None
    out = {k: _walk(x, own, seat) for k, x in v.items() if k not in drop and not (k == "health" and _n(x))}
    if word:
        out["health_in_words"] = word                # his own ruler's too: the character window prints the word
    drop.discard("total_recorded")
    _count_of(v, out)
    if drop:
        words = {w for ws in SCRUBBED_WITH.values() for w in ws}      # that a warning was there says the health is poor
        if drop - words:
            out["hidden_from_player"] = sorted({*(drop - words), *(v.get("hidden_from_player") or ())})
        if not own:
            out.update(in_words(v))
    return out


def scrub(tool: str, args: Any, env: Any, seat_ids: Iterable[int]) -> Any:
    """The reply as the seat may see it: every tool's, reads and writes, before it is cut to size."""
    if not isinstance(env, dict):
        return env
    seat = {_i(x) & _ID24 for x in seat_ids if _i(x) > 0}
    a = args if isinstance(args, dict) else {}
    own = all(_own(v, seat) for v in foreign_views(tool, a))
    out = _walk(_rf.not_told(env), own, seat)
    if own or tool not in ("query", "inspect") or not isinstance(out.get("result"), dict):
        return out
    res = out["result"]
    many = tool == "query" and isinstance(a.get("domains"), list) and len(a["domains"]) > 0
    for r in _routes(tool, a):
        name = r.split(":", 1)[1]
        part = res.get(name) if many else res
        if not isinstance(part, dict) or name not in ("character", "realm"):
            continue
        gone = sorted(k for k in part if (k not in CHARACTER_FIELDS and k != "hidden_from_player" if name == "character"
                                          else k in _REALM_HIDDEN))
        if gone:
            part = {**{k: x for k, x in part.items() if k not in gone},
                    "hidden_from_player": sorted(set(gone) | set(part.get("hidden_from_player") or [])), "hidden_why": NOT_SHOWN_NOTE}
            if many:
                res[name] = part
            else:
                out["result"] = part
    return out


def has_foreign_material(env: Any) -> bool:
    """Does this reply carry anything `scrub` could drop (so the seat's ids must be read)?"""
    if isinstance(env, list):
        return any(has_foreign_material(x) for x in env)
    if not isinstance(env, dict):
        return False
    return any(k in env for k in SCRUBBED + NEVER_SHOWN + DESIGNATED) or _scheme_start(env) or "task_type_ref" in env or \
        any(has_foreign_material(x) for x in env.values() if isinstance(x, (dict, list)))


#: The slots of query_trigger_result only the game's AI has (ai_eval_hook.cpp g_trigger_slots 5 and 6, by their header
#: names IS_VALID_TRIGGER_AI and HAS_VALID_TARGET_AI): a player's interaction menu runs without them.
AI_TRIGGER_SLOTS = (5, 6)
#: The replies that carry a faction's demand state.
FACTION_READS = ("query_factions", "query_faction_threat", "query_joinable_factions")
#: The bridge's own grades of the factions: a row's word and the two counts of a reply
FACTION_GRADES = ("threat_level", "critical_threats", "high_threats")


def visible_demand(reply: Any) -> Any:
    """The demand state of every faction row as the factions screen gives it. The bridge says `ai_may_press` when the
    AI leader's own chance to press is over 0; the chance is dropped (NEVER_SHOWN), and a verdict made from it tells
    the same. The screen says "Can send an Ultimatum at any time" at full discontent, whatever the faction's power is by
    then (gui/window_factions.gui, factions_view_l_english.yml: "Too weak to send an Ultimatum" stands only while the
    discontent is short of full and does not rise), and whatever the leader means to do: that is what `ultimatum`, its older
    names mean here. The bridge's
    own grade of each faction (low to critical) and its counts are no reading of the game's and are taken out."""
    if not isinstance(reply, dict):
        return reply
    top = reply.get("discontent_threshold_pct")

    def ready(row: dict) -> Optional[bool]:
        have = row.get("discontent") if _n(row.get("discontent")) else row.get("discontent_pct")
        need = next((x for x in (row.get("discontent_threshold"), row.get("discontent_threshold_pct"), top)
                     if _n(x) and x > 0), 100.0)
        if not _n(have):
            return None
        return bool(have >= need
                    and not row.get("at_war") and not row.get("cooldown_active") and not row.get("demand_cooldown_until"))

    def walk(v: Any) -> Any:
        if isinstance(v, list):
            return [walk(x) for x in v]
        if not isinstance(v, dict):
            return v
        if "ultimatum" not in v:
            return {k: walk(x) for k, x in v.items() if k not in NEVER_SHOWN and k != "threat_level"}
        out = {k: walk(x) for k, x in v.items() if k not in _FACTION_HIDDEN and k != "threat_level"}
        out["hidden_from_player"] = sorted(_FACTION_HIDDEN)
        r = ready(v)
        out["ultimatum"] = "unread" if r is None else "ai_may_press" if r else "none"
        for k in ("ultimatum_active", "can_fire_ultimatum"):
            if k in v:
                out[k] = r
        return out
    out = walk(reply)
    for k in FACTION_GRADES:
        out.pop(k, None)
    return out


#: What an offer would be answered, for an interaction the game marks hidden and no window opens: only its AI sends these,
#: so no screen gives a player the answer. (Hidden ones with a screen of their own, such as terms of peace, stay.)
CHECK_ACTIONS = ("query_interaction_check", "query_interaction_acceptance")
CHECK_ANSWER = frozenset({"sendable", "refused_by", "engine_reason", "failed_check", "answer", "answer_text", "accept_score",
                          "chance_pct", "acceptance", "acceptance_score", "would_accept"})
AI_ONLY_INTERACTIONS = frozenset({
    "request_culture_conversion", "ai_cultural_hybridization", "ai_make_concubine", "ask_for_conversion",
    "grant_title_to_new_random_character", "hof_redirect_great_holy_war", "feudalize_nomadic_holding",
    "feudalize_herder_holding", "request_great_project_contribution", "tribute_mission_gold", "tribute_mission_herd",
    "tribute_mission_artifact", "tribute_mission_concubine", "tribute_mission_eunuch", "tribute_mission_bunga_mas"})
#: In place of the id of another ruler who hired a mercenary company: the hire window says only that it is hired.
HIRED_BY_ANOTHER = "another ruler"


def _bare(name: Any) -> str:
    return str(name or "").strip().lower().removesuffix("_interaction")


def _no_answer(v: Any) -> Any:
    """A check's reply without its answer, wherever the bridge nests the rows (`results`, `result.results`)."""
    out = {k: v[k] for k in v if k not in CHECK_ANSWER}
    if isinstance(v.get("result"), dict):
        out["result"] = _no_answer(v["result"])
    if isinstance(v.get("results"), list):
        out["results"] = [{**{k: x for k, x in r.items() if k not in CHECK_ANSWER}, "hidden_from_player":
                           ["the answer: a player has no menu entry for this interaction"]}
                          for r in v["results"] if isinstance(r, dict)]
    return out


#: Schemes a seat neither checks nor starts. For a ruler the game's AI plays (the seat's is one) their start condition reads
#: of the target what no screen shows, so any yes or no would tell it (common/schemes/scheme_types, `allow`, is_ai = yes):
#: befriend_scheme.txt (is someone else befriending him), seduce_scheme.txt (how many lovers he has, secret ones counted),
#: court_scheme.txt (his courting_cooldown flag). A call that names one is never sent, so nothing can be learned from it.
CLOSED_SCHEMES = frozenset({"befriend", "seduce", "courting"})
CLOSED_SCHEME_NOTE = ("the befriend, seduce and courting schemes are closed to you, to check and to start: for a ruler like "
                      "yours the game's own condition also asks of the target what a player is not shown (another's scheme, "
                      "a secret lover), so its yes or no would tell it. It was not sent, whoever the target. sway is open")
#: The same while the menu entry of one of them is open (reopened.py): by this call all three stay closed.
SCHEME_ROUTE_NOTE = ("the befriend, seduce and courting schemes are closed to you by this call, to check and to start: here the "
                     "game's condition would also ask of the target what a player is not shown. It was not sent, whoever the "
                     "target. A player starts one from the character's menu, and so do you, for {open}: "
                     "do(intent='interact', args={{'interaction': '{first}', 'target_id': <him>}}); "
                     "discover(what='acceptance', interaction_type='{first}', target_id=<him>) checks it first and tells what "
                     "its window shows. {shut}sway is open")

#: Interactions whose conditions read of their sender whether the game's AI plays him, and then what no screen shows
#: (befriend, seduce, court: above; 00_vassal_interactions.txt grant_vassal `ai_should_not_transfer`), or give an AI ruler
#: less than a player (03_fp2_interactions.txt purchase_truce's dearer terms). The bridge answers that one question as for
#: a played ruler, in its own check and its own send only (asked_as_played.h kRules; a test compares the two), so only those two
#: actions may carry them: every other read of an interaction asks as for an AI's. Each is open by its switch (reopened.py).
ASKED_AS_PLAYED = frozenset({"befriend_interaction", "seduce_interaction", "court_interaction", "grant_vassal_interaction",
                             "purchase_truce_interaction"})
AS_PLAYED_ACTIONS = frozenset({"query_interaction_check", "send_interaction"})
_SCHEME_KEYS = frozenset(("scheme", "scheme_type", "template"))


def closed_scheme_note() -> str:
    names = _reopened.schemes()
    if not names:
        return CLOSED_SCHEME_NOTE
    shut = [n for n in _reopened.SCHEMES if n not in names]
    return SCHEME_ROUTE_NOTE.format(open=", ".join(names), first=names[0],
                                    shut=f"{', '.join(shut)}: closed by every call. " if shut else "")

#: What a text may hold beside a plain control character that no reader sees: delete, the C1 controls, and the signs that
#: join, part or turn letters without showing (zero width, direction, byte order mark).
_UNSEEN = frozenset(map(chr, (0x7F, *range(0x80, 0xA0), 0xAD, 0x61C, *range(0x200B, 0x2010), *range(0x2028, 0x202F),
                              *range(0x2060, 0x2070), 0xFEFF)))


def unprintable(v: Any) -> bool:
    """Does a text or a key hold a control character other than a line's, or one that does not show? The bridge reads a name up to the first NUL, so a
    name behind one would pass the lists here as something else."""
    if isinstance(v, str):
        return any(c < " " and c not in "\t\n\r" or c in _UNSEEN for c in v)
    if isinstance(v, dict):
        return any(unprintable(x) for kv in v.items() for x in kv)
    return isinstance(v, (list, tuple, set)) and any(unprintable(x) for x in v)


PADDED_NOTE = "a name in this call has a blank before or after it, or a line break: what the bridge would find by it is another thing. It was not sent"


def padded(v: Any) -> bool:
    """Does a text begin or end with a blank, or hold a tab or a line break? No name the bridge looks up does."""
    if isinstance(v, str):
        return v != v.strip() or any(c in "\t\n\r" for c in v)
    if isinstance(v, dict):
        return any(padded(x) for kv in v.items() for x in kv)
    return isinstance(v, (list, tuple, set)) and any(padded(x) for x in v)


#: The bridge reads a text argument up to this many bytes and drops the rest (json_helpers json_get_string).
TEXT_MAX = 255
TOO_LONG_NOTE = f"a text in this call is longer than {TEXT_MAX} bytes; the rest would be lost on the way and another thing asked. It was not sent"


def too_long(params: Any) -> bool:
    return isinstance(params, dict) and any(isinstance(v, str) and len(v.encode("utf-8", "replace")) > TEXT_MAX for v in params.values())


#: Refusals that say which of two things a number is: one no ruler of the seat's has, or none at all. Both are told alike.
NOT_YOURS = {"army_not_found": "not_your_army", "army_unit_unread": "not_your_army", "company_not_found": "rejected_or_unaffordable"}


def one_answer(reply: Any) -> Any:
    """A refusal about a number that is not the seat's, in the one wording that does not say whether it exists."""
    if not isinstance(reply, dict):
        return reply
    code = next((NOT_YOURS[str(reply.get(k))] for k in ("reason", "error") if str(reply.get(k)) in NOT_YOURS), None)
    if code is None:
        return reply
    return {**{k: v for k, v in reply.items() if k in ("action", "success", "request_id", "id", "type", "tick", "game_date", "actor_id")},
            "reason": code}


UNPRINTABLE_NOTE = "a text in this call holds a control character or one that does not show. It was not sent"


def _closed_name(v: Any, key: str = "") -> bool:
    t = str(v).strip().lower()
    if key not in _SCHEME_KEYS and v in _reopened.schemes():
        return False                    # the menu's own entry, open: closed_interaction and asked_as_ai judge it
    return t == "court_interaction" or \
        t.removesuffix("_interaction").removesuffix("_scheme").removeprefix("start_") in CLOSED_SCHEMES


def closed_scheme(params: Any, key: str = "") -> bool:
    """Does this call, a bridge action's params or a tool's arguments, name a closed scheme (or its interaction) for
    anything but ending one? Every text in it is looked at, not a list of keys: a send names it `scheme`,
    `interaction_type` or `template` by its route."""
    if isinstance(params, str):
        if not params.lstrip().startswith(("{", "[")):
            return _closed_name(params, key)
        try:
            params = json.loads(params)
        except ValueError:
            return False
    if isinstance(params, (list, tuple)):
        return any(closed_scheme(x, key) for x in params)
    if not isinstance(params, dict) or str(params.get("action") or "").strip().lower() == "cancel":
        return False
    return any(closed_scheme(v, str(k)) for k, v in params.items())


#: The interactions a seat may check and send: those the bridge sends to the one named (ai_eval_hook.cpp direct_list) but the
#: closed schemes. Any other goes through the choice of the ruler's own AI, whose yes or no rests on what that AI weighs and
#: on conditions of the script a player never reaches (blackmail_interaction's `is_valid` finds a secret nobody told him of).
OPEN_INTERACTIONS = frozenset({
    "arrange_marriage_interaction", "buy_claim_interaction", "call_ally_interaction", "demand_conversion_interaction",
    "designate_heir_interaction", "disinherit_interaction", "divorce_character_interaction",
    "divorce_character_rel_head_interaction", "elope_interaction", "end_war_attacker_defeat_interaction",
    "end_war_attacker_victory_interaction", "end_war_attacker_white_peace_interaction",
    "execute_prisoner_interaction", "fabricate_hook_interaction", "gift_interaction", "grant_titles_interaction",
    "hof_ask_for_claim_interaction", "hof_ask_for_gold_interaction", "imprison_interaction", "join_war_interaction",
    "learn_language_interaction", "liege_dismiss_entrenched_regency_interaction",
    "liege_dismiss_temporary_regency_interaction", "negotiate_alliance_interaction",
    "offer_vassalization_interaction", "ransom_interaction", "release_from_prison_interaction",
    "revoke_title_interaction", "start_abduct", "start_murder_interaction", "sway_interaction",
    "take_vows_interaction",
    # Not on the bridge's list, so his own AI decides it, and it rests on nothing hidden of another: his own holy war, zeal,
    # boldness, tier, realm and traits, the war score, and both faiths with their fervor, which the game shows
    # (00_religious_interactions.txt). It ends a holy war; redesign._convert_at_war_guard keeps that AI to the one named.
    "convert_at_war_interaction"})
#: A player's menu entries the bridge sends to the one named by a rule of its own (asked_as_played.h kRules), closed until their
#: switch is on: the five above, and these, none of whose gates asks who runs the sender.
OTHER_REOPENED = frozenset({
    "call_dynasty_member_to_war_interaction", "call_house_member_to_war_interaction", "demand_payment_interaction",
    "educate_child_interaction", "grant_independence_interaction", "invite_to_court_interaction",
    "kick_from_court_interaction", "move_to_dungeon_interaction", "move_to_house_arrest_interaction",
    "offer_fealty_interaction", "pay_ransom_interaction", "ransom_me_interaction", "recruit_guest_interaction",
    "request_excommunication_interaction", "share_known_secrets_interaction", "vassal_claim_liege_title_interaction"})


def reopened_interactions() -> frozenset:
    return frozenset(n for n in ASKED_AS_PLAYED | OTHER_REOPENED if _reopened.interaction_on(n))


def open_interactions() -> frozenset:
    """What a seat may check and send now: the list, and what a switch opens beside it."""
    return OPEN_INTERACTIONS | reopened_interactions()


#: Names a check takes that are no interaction of the script: the casus belli read behind them has its own rules.
NOT_AN_INTERACTION = frozenset({"declare_war"})
CLOSED_INTERACTION_NOTE = ("{name} is not open to you, to check or to send, or there is none by that name: this toolkit "
                           "sends only these, and the answer about any other would tell what a player is "
                           "not shown. Nothing was sent. Open: {open}. War is declared with declare_war")
_INTERACTION_KEYS = ("interaction", "interaction_type", "interaction_name")


def closed_interaction(params: Any) -> str:
    """The interaction this call names that is not open to a seat, else ""."""
    if isinstance(params, str) and params.lstrip().startswith("{"):
        try:
            params = json.loads(params)
        except ValueError:
            return ""
    if not isinstance(params, dict):
        return ""
    now = open_interactions()
    for k in _INTERACTION_KEYS:
        # as it is written: the bridge finds an interaction by its name's number, which blanks after the name change
        n = str(params.get(k) or "")
        if n and n not in NOT_AN_INTERACTION and n not in now and f"{n}_interaction" not in now:
            return n
    return closed_interaction(params.get("args"))


ASKED_AS_AI_NOTE = ("this read would ask {name} as for a ruler the game's AI plays, and its answer would tell what a player is not "
                    "shown. Nothing was sent. discover(what='acceptance', interaction_type='{name}', target_id=...) asks it as "
                    "for a played ruler")


def asked_as_ai(action: str, params: Any) -> str:
    """The reopened interaction of ASKED_AS_PLAYED this bridge action would ask as for an AI's ruler, else "". One that is
    closed is refused before this (closed_scheme, closed_interaction)."""
    if action in AS_PLAYED_ACTIONS or not isinstance(params, dict) or \
            (action == "script_action" and params.get("template") == "scheme_window"):      # reads as a player's window does
        return ""
    now = ASKED_AS_PLAYED & reopened_interactions()
    for k in _INTERACTION_KEYS if now else ():
        n = str(params.get(k) or "").strip()
        n = n if n in now else f"{n}_interaction"
        if n in now:
            return n
    return ""


def closed_interaction_note(name: str) -> str:
    return CLOSED_INTERACTION_NOTE.format(name=name[:80], open=", ".join(sorted(open_interactions())))


def closed_interaction_reply(action: str, name: str) -> dict:
    return {**not_sent(action), "detail": closed_interaction_note(name)}


#: The slots of query_trigger_result by the script's own names (ck3_offsets.h interaction_def); the bridge's are older.
TRIGGER_SLOTS = {0: "is_shown", 1: "is_valid_showing_failures_only", 2: "has_valid_target", 3: "can_send_despite_rejection",
                 4: "can_be_picked"}
NOT_SHOWN = "the game does not offer this interaction on him, so a player reads nothing more of it"


def in_menu_order(reply: dict, wordless: Iterable[int] = (1, 2, 3, 4)) -> dict:
    """query_trigger_result as a player's menu asks: an interaction that is not shown has no other answer, and without that
    first answer none is given. What only the AI has is left out. This read has no words of the game's, so where one of
    the `wordless` slots says no, which it was is not told (WORDLESS)."""
    rows = [{**r, "name": TRIGGER_SLOTS[r["slot"]]} for r in reply["results"] if isinstance(r, dict) and r.get("slot") in TRIGGER_SLOTS]
    first = next((r for r in rows if r["slot"] == 0), None)
    if any(r["slot"] in wordless and r.get("present") is not False and r.get("result") is False
           for r in (rows if first is not None and (first.get("present") is False or first.get("result") is True) else [first or {"slot": -1}])):
        return {**reply, "results": [*([first] if first is not None and 0 not in wordless else []),
                                     {"name": UNWORDED, "present": True, "result": False}]}
    if first is not None and (first.get("present") is False or first.get("result") is True):
        return {**reply, "results": rows}
    return {**{k: v for k, v in reply.items() if k in _ALL_WARS_KEYS}, "results": [first] if first is not None else [],
            "note": NOT_SHOWN if first is not None else "whether the game offers it was not asked, so nothing more is told"}


def checked_in_menu_order(v: Any) -> Any:
    """A send check's rows: one refused because the interaction is not shown keeps no answer and no price of it."""
    if isinstance(v, list):
        return [checked_in_menu_order(x) for x in v]
    if not isinstance(v, dict):
        return v
    if v.get("sendable") is False and v.get("failed_check") == "is_shown":
        return {k: x for k, x in v.items() if k not in ("answer", "answer_text", "accept_score", "engine_cost")}
    return {k: checked_in_menu_order(x) if k in ("result", "results") else x for k, x in v.items()}


#: The stages of a send's validity that say no without a word. Which of them it was can turn on what the game asks only of a ruler
#: its AI runs, or on a mark no screen shows (that she was just offered as a concubine to another ruler), so they are told as one.
WORDLESS = frozenset({"hardcoded", "is_valid_showing_failures_only", "is_valid", "unattributed"})
UNWORDED = "unworded"


def unworded(v: Any, stages: frozenset = WORDLESS) -> Any:
    """The same rows with a wordless refusal's stage told as one of several, and no answer beside it."""
    if isinstance(v, list):
        return [unworded(x, stages) for x in v]
    if not isinstance(v, dict):
        return v
    said = str(v.get("engine_reason") or v.get("detail") or "")
    if "has_been_offered" in said or "flag" in said.lower():      # a mark's name is no word of the game's to its player
        v = {k: x for k, x in v.items() if k not in ("engine_reason", "detail")}
        said = ""
    if v.get("failed_check") in stages and not said:
        return {**{k: x for k, x in v.items() if k not in ("answer", "answer_text", "accept_score", "engine_cost")}, "failed_check": UNWORDED}
    return {k: unworded(x, stages) if isinstance(x, (dict, list)) else x for k, x in v.items()}


def closed_scheme_reply(action: str) -> dict:
    return {**not_sent(action), "detail": closed_scheme_note()}


def _hired_by_another(v: Any, seat: set) -> Any:
    if isinstance(v, list):
        return [_hired_by_another(x, seat) for x in v]
    if not isinstance(v, dict):
        return v
    return {k: (HIRED_BY_ANOTHER if k == "hired_by" and x is not None and not _own(x, seat) else
                _hired_by_another(x, seat)) for k, x in v.items()}


# ── the bridge door (mcp_server._send_and_wait, the hook's BridgePuller.query) ───────────
#
# Every call to the bridge passes here, whichever tool makes it and why. The rule: the ruler a bridge call is about is
# one this session holds, or the action is listed below as open for others; anything else is not sent, a write and an
# action nobody listed alike. What comes back about another ruler has lost the hidden values already, so no tool can
# show them or reckon with them. The gate above stays for its plain early refusal.

#: Bridge params that name the other party of a call, never whose view it takes.
OTHER_PARTY = frozenset(("secondary_actor_id", "secondary_recipient_id", "target_character_id", "character_id_b",
                         "claimant_id", "recipient_id", "target_id", "target_ids", "defender_id", "vassal_id"))
#: Bridge params ending in _id that name no character.
NO_CHARACTER = frozenset(("title_id", "cb_title_id", "target_title_id", "toward_title_id", "spare_title_id",
                          "spare_title_ids", "location_id", "province_id", "culture_id", "faith_id", "dynasty_id", "war_id",
                          "army_id", "regiment_id", "scheme_id", "faction_id", "company_id", "trait_id", "cb_type_id",
                          "position_id", "proposal_id", "dispatch_id", "request_id", "intent_request_id", "session_id",
                          "episode_id", "message_id"))
#: A call that acts as actor_id upon character_id.
ACTOR_UPON = frozenset(("appoint_councillor",))
#: The session's own binding: it takes a ruler by design and is refused by its own rules (session, the bridge).
BINDING = frozenset(("set_controlled_character", "release_character"))
#: The bridge actions behind the open query routes (tools.QUERY_DOMAIN_MAP; a test keeps the two equal).
OPEN_ACTIONS = frozenset((
    "query_character", "query_realm", "query_wars", "query_war_score_breakdown", "query_election_state", "query_schemes",
    "query_incoming_schemes", "query_hooks", "query_province_adjacency", "query_alliances", "query_title_claimants",
    "query_claims", "query_county_details", "query_de_jure", "query_development_growth", "query_diplomatic_range",
    "query_dynasty", "query_realm_laws", "query_map_graph", "query_county_neighbors", "query_opinion",
    "query_opinion_breakdown", "query_relations", "query_succession", "query_title_history", "query_title_succession",
    "query_title_hierarchy", "query_trait_compatibility", "query_trait_db", "query_marriage_candidates",
    "query_heir_education", "query_building_types", "query_law_groups", "search_characters", "query_war_declarations"))
#: Read about another ruler by a composed tool and shown by no route of its own: why.
COMPOSED_ACTIONS = {
    "get_active_wars": "his wars, as query wars shows them",
    "query_factions": "your liege's factions, those you may join or are in",
    "query_dejure_progress": "how many counties of a title he holds, as the title's screen counts them",
    "query_ai_veto": "what this toolkit itself set for a ruler you held", "query_event_rules": "the same",
}
_FILTERED = {"query_schemes": "schemes", "query_incoming_schemes": "incoming_schemes", "query_hooks": "hooks"}


def _names_character(key: Any) -> bool:
    """Is this argument a character's id (or ids), the seat's own or another's?"""
    k = str(key)
    return k == "candidates" or k in OTHER_PARTY or (k not in NO_CHARACTER and not k.endswith("_key") and (
        k.endswith(("_id", "_ids")) or k == "id" or any(w in k for w in ("character", "actor", "ruler", "owner"))))


def _plain_id(x: Any) -> Any:
    if isinstance(x, (list, tuple)):
        return [_plain_ids_in(y) if isinstance(y, dict) else _plain_id(y) for y in x]
    if isinstance(x, str) and "," in x:
        return ",".join(str(_plain_id(y)) for y in x.split(","))
    try:
        n = int(x) if not isinstance(x, (bool, float)) or (isinstance(x, float) and x == int(x)) else 0
    except (TypeError, ValueError, OverflowError):
        return x
    return type(x)(n & _ID24) if n > _ID24 and n & 0xFFFFFFFF != 0xFFFFFFFF else x


def _plain_ids_in(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _plain_id(x) if _names_character(k) and not isinstance(x, dict) else _plain_ids_in(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain_ids_in(x) for x in v]
    if isinstance(v, str) and v.lstrip()[:1] in ("{", "["):
        try:
            read = json.loads(v)
        except ValueError:
            return v
        plain = _plain_ids_in(read)
        return v if plain == read else json.dumps(plain)
    return v


NO_SUCH_ID_NOTE = ("an id in this call is no one's (below 0, or the game's own mark for none). Leave the field out to leave it "
                   "open. It was not sent")


def no_such_id(v: Any, key: str = "") -> bool:
    """Does the call carry an id that can be nobody's? The bridge takes one for a field left out and fills in its own, so a rule
    that looked at the id in the call would have asked about somebody else."""
    if isinstance(v, dict):
        return any(no_such_id(x, str(k)) for k, x in v.items())
    if isinstance(v, (list, tuple, set)):
        return any(no_such_id(x, key) for x in v)
    if isinstance(v, str) and v.lstrip()[:1] in ("{", "["):
        try:
            return no_such_id(json.loads(v), key)
        except ValueError:
            return False
    if not (key == "id" or key.endswith(("_id", "_ids"))) or isinstance(v, bool) or v is None:
        return False
    if isinstance(v, str) and "," in v:
        return any(no_such_id(x, key) for x in v.split(","))
    try:
        n = int(float(v))
    except (TypeError, ValueError, OverflowError):
        return False                                                # not a number: other rules' to read
    return n < 0 or n >= 0xFFFFFFFF or n == _ID24 or (n > _ID24 and not n & _ID24 and _names_character(key))


#: Reads that say whether something may be done. One the bridge marks `degraded` (a part of it did not read) is no answer.
VERDICT_READS = frozenset((
    "query_hooks", "query_joinable_factions", "query_fabricate_targets", "construction_check", "query_building_types",
    "query_interaction_check", "query_create_title_cost", "query_maa_check", "query_dejure_progress", "query_maa_types", "query_cb_validity_strict",
    "query_cbs_for_target", "query_cbs_for_targets", "query_conquest_targets", "query_valid_war_targets", "list_decisions_annotated", "list_valid_decisions",
    "query_available_law_changes", "query_council_tasks", "query_hireable_mercenaries", "query_imprisonment_reasons", "query_trigger_result"))


def whole_or_nothing(action: str, reply: Any) -> Any:
    if action not in VERDICT_READS or not isinstance(reply, dict) or not reply.get("degraded"):
        return reply
    return {**{k: v for k, v in reply.items() if k in _ALL_WARS_KEYS}, "success": False, "degraded": True, "error": "degraded",
            "reason": "degraded", "detail": "a part of this did not read, so none of it is taken: ask again"}


#: The skill of each council seat (gui/window_council.gui shows it beside the councillor)
SEAT_SKILL = {"chancellor": "diplomacy", "marshal": "martial", "steward": "stewardship", "spymaster": "intrigue",
              "court_chaplain": "learning"}


def seat_skill(row: dict) -> tuple:
    """(the skill of a councillor's own seat, his number in it) of a query_council row, None for what is not known."""
    seat = str(row.get("position") or row.get("position_name") or "").lower().removeprefix("councillor_").replace(" ", "_")
    named, skills = SEAT_SKILL.get(seat), row.get("skills")
    return named, skills.get(named) if named and isinstance(skills, dict) else None


#: The ruler's own claims: the bridge works out for itself whether a war for one could be declared, and asks the game nothing.
CLAIM_NOTE = ("no war was put to the game here: `block_reason` says what the claim or the war's target rules out by what is read here, and cbs(target_id) and plan_war say whether a "
              "war can be declared")


def _claims_unasked(reply: dict) -> dict:
    """`declarable` true becomes null. A county of his duchies in another's hands keeps the fact, not the claim: the bridge calls one
    pressed when he has any claim on its holder's realm."""
    out = dict(reply)
    if isinstance(reply.get("claims"), list):
        out["claims"] = [{**c, "declarable": None} if isinstance(c, dict) and c.get("declarable") is True else c for c in reply["claims"]]
    if isinstance(reply.get("de_jure_claims"), list):
        out["de_jure_claims"] = [{k: v for k, v in c.items() if k not in ("pressed", "declarable", "block_reason")} if isinstance(c, dict) else c
                                 for c in reply["de_jure_claims"]]
    return {**out, "not_settled": CLAIM_NOTE}


def _claimants_unasked(v: Any) -> Any:
    if isinstance(v, list):
        return [_claimants_unasked(x) for x in v]
    return {k: None if k == "backable_by_attacker" and x is True else _claimants_unasked(x) for k, x in v.items()} if isinstance(v, dict) else v


#: The ids an order names its people and things by. One that cannot be read as a number (or, for a title, as its key) would be left
#: out on the way, and another act than the one meant sent.
ORDER_IDS = frozenset({"target_id", "target_character_id", "secondary_actor_id", "secondary_recipient_id", "regiment_id", "title_id",
                       "target_title_id", "cb_title_id", "vassal_id", "councillor_id", "enemy_id", "war_id", "company_id"})
ID_UNREADABLE_NOTE = ("{key} reads {value}, which is no id: give a whole number (a title may be given by its key, such as c_dublin). "
                      "Nothing was sent")


def unreadable_id(v: Any) -> str:
    """The first order id in this call that is no whole number and no title's key, in words, else ""."""
    if isinstance(v, str) and v.lstrip()[:1] in ("{", "["):
        try:
            v = json.loads(v)
        except ValueError:
            return ""
    if isinstance(v, (list, tuple)):
        return next((w for w in map(unreadable_id, v) if w), "")
    if not isinstance(v, dict):
        return ""
    for k, x in v.items():
        if k in ORDER_IDS and x is not None and x != "":
            ok = type(x) is int or isinstance(x, float) and x.is_integer()
            if isinstance(x, str):
                ok = bool(re.fullmatch(r"\s*-?[0-9]+\s*|[a-z]_[\w'-]+", x, re.A))
            if not ok:
                return ID_UNREADABLE_NOTE.format(key=k, value=repr(x)[:60])
        elif isinstance(x, (dict, list, tuple, str)):
            w = unreadable_id(x)
            if w:
                return w
    return ""


def plain_ids(params: Any) -> Any:
    """The same call with every character id as the game reads it: its low 24 bits. The bridge drops what stands above
    them, so an id written with more is the same person, and a rule that compares ids must see him."""
    return _plain_ids_in(params)


def subjects(action: str, params: Any) -> list:
    """The nonzero ids of the rulers a bridge call is about: every id it carries that is not listed as the other party
    or as no character's, so a new name for one is a subject until it is listed."""
    out = []
    for k, v in (params or {}).items() if isinstance(params, dict) else ():
        if isinstance(v, dict):
            out += subjects(action, v)
            continue
        if k in OTHER_PARTY or k in NO_CHARACTER or k.endswith("_key") or not (
                k.endswith(("_id", "_ids")) or k == "id" or any(w in k for w in ("character", "actor", "ruler", "owner"))):
            continue
        if action in ACTOR_UPON and k == "character_id":
            continue
        for x in v if isinstance(v, (list, tuple)) else str(v).split(",") if isinstance(v, str) else [v]:
            try:
                n = int(float(x)) if x not in (None, "") else 0
            except (TypeError, ValueError, OverflowError):
                n = -1
            if n:
                out.append(n)
    return out


def may_send(action: str, params: Any, seat_ids: Iterable[int]) -> bool:
    seat = {_i(x) & _ID24 for x in seat_ids if _i(x) > 0}
    return action in BINDING or action in OPEN_ACTIONS or action in COMPOSED_ACTIONS or \
        all(_own(n, seat) for n in subjects(action, params))


def not_sent(action: str) -> dict:
    """What a tool gets for a call the door kept: a refusal in the bridge's own shape."""
    return {"action": action, "success": False, "error": "not_visible_to_player", "reason": "not_visible_to_player",
            "detail": "this call is about a ruler this session does not hold, and it is not on the list of those that "
                      "may be. It was not sent"}


def needs_seat(action: str, params: Any, reply: Any) -> bool:
    """Must this reply go through `received`? Every one: a list of the actions that need it can lack one that has a
    rule there, and a call that names a title, a dynasty or nothing says something about rulers all the same."""
    return isinstance(reply, dict) and action not in BINDING


#: Lists every war of the world when the call names none.
ALL_WARS_ACTION = "query_war_score_breakdown"


def lists_all_wars(action: str, params: Any) -> bool:
    """Is this the score of every war there is? Then only the seat's own leave the door."""
    if action != ALL_WARS_ACTION:
        return False
    try:
        return int(float((params or {}).get("war_id") or 0)) <= 0
    except (TypeError, ValueError, OverflowError):
        return True


def own_wars(reply: Any, war_ids: Iterable[int]) -> Any:
    """The score of every war, cut to the seat's: neither the others nor how many there are."""
    if not isinstance(reply, dict) or not isinstance(reply.get("breakdowns"), list):
        return reply
    mine = {_i(x) for x in war_ids if _i(x)}
    rows = [b for b in reply["breakdowns"] if isinstance(b, dict) and _i(b.get("war_id")) in mine]
    return {**{k: v for k, v in reply.items() if k in _ALL_WARS_KEYS}, "breakdowns": rows, "count": len(rows)}


#: The great pox in its first months: the game shows it, on everyone, as lover's pox, by name, words and picture
#: (00_traits.txt early_great_pox). The events that open in another's words are event_twins'.
def undisclosed(v: Any, events: bool = True) -> Any:
    """`v` with the disguised illness told as the game shows it, and each event that opens in another's words by one name. A row about an
    event the game shows to no player is left out. A trait's row of either pox keeps its name only: its number and its flags differ between the two. An event of its own words keeps its
    options' names: many are written with another event's name (`events` False inside its row)."""
    if isinstance(v, str):
        v = v.replace("early_great_pox", "lovers_pox")
        return _twins.told(v) if events else v
    if isinstance(v, list):
        return [undisclosed(x, events) for x in v if not (isinstance(x, dict) and x.get("event") in _twins.HIDDEN)]
    if isinstance(v, dict):
        if v.get("name") in ("early_great_pox", "lovers_pox") and ("flags" in v or "category" in v):
            return {"name": "lovers_pox", "category": "health"}
        if isinstance(v.get("event"), str):
            events = _twins.is_twin(v["event"])
            if events:
                v = {k: x for k, x in v.items() if k not in ("options", "ai_pick", "applied")}
        return {undisclosed(k, events): undisclosed(x, events) for k, x in v.items()}
    return v


def graph_without_distances(text: str) -> str:
    """query_map_graph's text without its map distances, which no window measures: an edge keeps its neighbour and what
    lies between ("c_clare:s" = over a strait)."""
    head, sep, edges = text.replace(" dist=px", "", 1).partition("# EDGES")
    return head + sep + re.sub(r"(?<=[^\s:]):\d+(?=[:\s]|$)", "", edges)


def received(action: str, params: Any, reply: Any, seat_ids: Iterable[int], lieges: Optional[dict] = None) -> Any:
    """The bridge's reply without what the session may not know. `lieges`: {character: his liege} for the characters
    `whose_liege` named; one that is missing hides."""
    if not isinstance(reply, dict):
        return reply
    reply = _rf.cut(action, reply)                        # first the fields a reply may carry, then whose it is
    if action != "query_trait_db":                        # the list of every trait there is, about nobody
        reply = undisclosed(reply)
    ids = [_i(x) for x in seat_ids if _i(x) > 0]
    lieges = {_i(k) & _ID24: _i(v) & _ID24 for k, v in (lieges or {}).items() if _i(v) > 0}
    if action in BETWEEN_TWO and _between_others(action, params, {x & _ID24 for x in ids}):
        a, b = (_party(action, params, k) for k in BETWEEN_TWO[action][:2])
        of_his_liege = action in OPINION_ACTIONS and lieges.get(a, 0) == b != 0
        gone = sorted(k for k in (("reverse_opinion",) if of_his_liege else BETWEEN_TWO[action][2]) if k in reply)
        if of_his_liege and action == "query_opinion_breakdown":
            reply = _reasons_in_words(_opinion_rows(reply, between=True))
        return _mark(reply, gone, BETWEEN_NOTE) if gone else reply
    if action == "query_trigger_result" and isinstance(reply.get("results"), list):
        reply = in_menu_order(reply, (0, 1, 2, 3, 4) if isinstance(params, dict) and _bare(params.get("interaction_type")) == "arrange_marriage"
                              else (1, 2, 3, 4))
    if action == "query_interaction_check":
        reply = checked_in_menu_order(reply)
        if isinstance(params, dict) and _bare(params.get("interaction_type")) == "arrange_marriage":
            reply = unworded(reply, WORDLESS | {"is_shown"})
    if action in ("query_dispatch_result", "query_intent_results", "query_intents", "send_interaction"):
        reply = unworded(reply)
    if action == "query_trigger_result" and isinstance(params, dict) and _bare(params.get("interaction_type")) in AI_ONLY_INTERACTIONS:
        reply = _mark({k: v for k, v in reply.items() if k in _ALL_WARS_KEYS}, ("the answer: a player has no menu entry for this interaction",))
    if action in CHECK_ACTIONS and isinstance(params, dict) and \
            _bare(params.get("interaction_type") or params.get("interaction")) in AI_ONLY_INTERACTIONS:
        reply = _no_answer(reply)
    if action == "query_interaction_acceptance":
        reply = _without(reply, ("would_accept",), False, set())
    if action == "query_map_graph" and isinstance(reply.get("text"), str):
        reply = {**reply, "text": graph_without_distances(reply["text"])}
    if action == "query_hireable_mercenaries":
        reply = _hired_by_another(reply, {x & _ID24 for x in ids})
    if action in WORLD_FEEDS:
        reply = own_feed(action, reply, ids, _i((params or {}).get(WORLD_FEEDS[action][2])))
    asked = subjects(action, params)
    if action in FACTION_READS:
        reply = _wait_known(reply)
    if action in _FILTERED:
        reply = filter_reply(_FILTERED[action], reply, asked[0] if asked else 0, ids)
    seat = {x & _ID24 for x in ids}
    own = bool(seat) and all(_own(n, seat) for n in asked)      # a session that holds nobody is about nobody's own
    if action in FACTION_ACTIONS:
        reply = visible_demand(reply)
    if action in CULTURE_HIDDEN:
        reply = _culture_reply(action, reply)
    if not own and action == "query_wars":
        reply = _wars_of_others(reply, seat)
    if action == "query_opinion_breakdown" and not all(_own(n, seat) for n in subjects(action, {"actor_id": (params or {}).get("actor_id")})):
        reply = _opinion_rows(reply)
    if action in ("query_opinion_breakdown", "query_imprisonment_reasons"):
        reply = _reasons_in_words(reply)
        if isinstance(reply.get("active_modifiers"), list):
            reply["reasons_note"] = REASONS_NOTE
    reply = _walk(reply, own, seat)
    if not own and action in HIDDEN_ROWS:
        reply = _said(_without(reply, HIDDEN_ROWS[action], own, seat), HIDDEN_ROWS[action])
    if own and action == "query_claims" and not reply.get("error"):
        reply = _claims_unasked(reply)
    if own and action == "query_title_claimants" and not reply.get("error"):
        reply = {**_claimants_unasked(reply), "not_settled": CLAIM_NOTE}
    if not own and action in HIDDEN_WHEN_ASKED:
        reply = _said(_without(reply, HIDDEN_WHEN_ASKED[action], False, set()), HIDDEN_WHEN_ASKED[action])
    if not own and action == "query_realm_laws":
        overlord = bool(asked) and all((n & _ID24) in {lieges.get(x) for x in seat} for n in asked)
        reply = _shown_laws(reply, SHOWN_LAW_GROUPS + (OVERLORD_LAW_GROUPS if overlord else ()))
    if action == "search_characters":
        reply = ties_by_name(reply, _i((params or {}).get("max_results")), rows_to_ask(params))
    if action == "query_dynasty":       # gui/window_dynasty_legacy.gui, opened from any house's window: whole numbers
        reply = {k: round(v) if k in ("renown", "renown_accumulated", "prestige") and isinstance(v, float) else v
                 for k, v in reply.items()}
    if (not own and action == "query_succession") or (
            action == "query_title_succession" and not _own(reply.get("current_holder_id"), seat)):
        reply = _shown_line(reply)
    if action in BY_TITLE:
        return reply if _own(reply.get("current_holder_id"), seat) else _without(reply, DESIGNATED, False, set())
    return _without(reply, DESIGNATED, own and bool(asked), seat)


#: Replies with a rule below that a call naming no ruler still needs.
FACTION_ACTIONS = frozenset(FACTION_READS)
#: What a culture's reply says that its window does not. `innovation_progress`: the engine's exposure counters (the
#: window gives the progress and the time left).
#: `research_speed`: the rates, which no window gives as such; the bridge's door has dropped them (reply_fields).
CULTURE_HIDDEN = {"query_innovation_progress": ("exposure_count", "current_count"), "query_research_speed": ()}
RESEARCH_NOTE = "how fast a culture learns is not read here; innovation_progress gives how far each innovation is"
_ALL_WARS_KEYS = frozenset(("action", "success", "error", "reason", "detail", "status", "request_id", "tick", "current_tick",
                            "game_date"))
#: A faction row's fields no screen has: the AI leader's chance to press (both names), the discontent's own base, and
#: the engine's `disabled` mark. Said on every row, whether or not the bridge wrote them.
_FACTION_HIDDEN = ("ai_press_chance_pct", "ultimatum_progress_pct", "base_discontent_pct", "disabled")
SIEGES_NOTE = "the sieges of a war none of your rulers is in are not shown: whether a player sees them on the map is not known"


def _mark(row: dict, gone: Iterable[str], why: str = NOT_SHOWN_NOTE) -> dict:
    """`row` with `gone` named as hidden; the same words whether or not a value stood there."""
    return {**{k: v for k, v in row.items() if k not in gone},
            "hidden_from_player": sorted(set(gone) | set(row.get("hidden_from_player") or [])), "hidden_why": why}


def _said(reply: dict, gone: Iterable[str]) -> dict:
    return {k: v for k, v in reply.items() if k not in gone} if reply.get("error") else _mark(reply, gone)


def _culture_reply(action: str, reply: dict) -> dict:
    gone = CULTURE_HIDDEN[action]
    if action == "query_research_speed":
        return reply if reply.get("error") else {**reply, "note": RESEARCH_NOTE}
    rows = reply.get("innovations")
    if not isinstance(rows, list):
        return reply
    return _mark({**reply, "innovations": [{k: x for k, x in r.items() if k not in gone} if isinstance(r, dict) else r
                                           for r in rows]}, gone, "the game's screens do not show these")


def _in_war(w: dict, seat: set) -> bool:
    ids = [w.get("primary_attacker"), w.get("primary_defender")]
    for k in ("attackers", "defenders"):
        for x in w.get(k) if isinstance(w.get(k), list) else ():
            ids.append(x if not isinstance(x, dict) else next((x[i] for i in ("character_id", "id") if i in x), 0))
    return any(_own(x, seat) for x in ids)


def _wars_of_others(reply: dict, seat: set) -> dict:
    if not isinstance(reply.get("wars"), list):
        return reply
    return {**reply, "wars": [w if not isinstance(w, dict) or _in_war(w, seat) else _mark(w, ("sieges",), SIEGES_NOTE)
                              for w in reply["wars"]]}


#: Of the line to another ruler's title the tooltip names five (common/defines/00_defines.txt
#: MAX_HEIRS_IN_LINE_OF_SUCCESSION_TOOLTIP). The title window has a list too (gui/window_title.gui GetLineOfSuccession);
#: how many the engine puts in it has not been seen.
LINE_SHOWN = 5
LINE_NOTE = f"only the first {LINE_SHOWN} of a line are given, as the title's tooltip does; whether more follow is not said"


def _shown_line(v: Any) -> Any:
    if isinstance(v, list):
        return [_shown_line(x) for x in v]
    if not isinstance(v, dict):
        return v
    if not isinstance(v.get("heirs"), list):
        return {k: _shown_line(x) for k, x in v.items()}
    return {**{k: x for k, x in v.items() if k not in ("heir_count", "heir_cache")}, "heirs": v["heirs"][:LINE_SHOWN], "line_note": LINE_NOTE}


#: A relation that can be a secret of the two (common/scripted_relations/00_scripted_relations.txt `secret = secret_lover`).
#: Whether the tooltip names it to a third is the engine's and has not been seen, so it is not said.
_SECRET_RELATIONS = ("lover", "soulmate")
AFFAIR_NOTE = ("a love affair between the two is not named, and traits, culture, faith and rank count in the total and are not among "
               "the reasons, so they may not add up to it")


#: The bridge reads the listed modifiers and relations; the total is the game's own.
REASONS_NOTE = "traits, culture, faith and rank count in the total and are not among the reasons, so they may not add up to it"


def _reasons_in_words(reply: dict) -> dict:
    """Each reason of an opinion, or of an imprisonment, by the words the tooltip prints; the script's name can say more."""
    def told(rows: Any) -> Any:
        return [{**r, "modifier": _optext.words(r["modifier"])} if isinstance(r, dict) and isinstance(r.get("modifier"), str) else r
                for r in rows] if isinstance(rows, list) else rows
    return {k: told(v) if k in ("active_modifiers", "reasons") else v for k, v in reply.items()}


def _opinion_rows(reply: dict, between: bool = False) -> dict:
    """The opinion tooltip gives each reason's value now and until when (OPINION_REASON_UNTIL), not what it was worth at
    first nor since when. `between`: his opinion of his own liege, neither of them the seat."""
    rows, gone = reply.get("active_modifiers"), ("base_value", "start_date")
    if not isinstance(rows, list):
        return reply
    if between:
        rows = [r for r in rows if not (isinstance(r, dict) and r.get("modifier") in _SECRET_RELATIONS)]
        reply = {**{k: v for k, v in reply.items() if k != "modifier_count"}, "reasons_note": AFFAIR_NOTE}
    return _mark({**reply, "active_modifiers": [{k: v for k, v in r.items() if k not in gone} if isinstance(r, dict) else r
                                                for r in rows]}, gone, "the game's opinion tooltip does not show these")


#: Answers about two characters which the game gives for the player's own side only: the param of each, and what leaves
#: when neither is a ruler the session holds. A character's window also shows his opinion of his own liege: that stays,
#: when the door read that the other party is his liege (his liege's opinion of him does not).
_OPINION_KEYS = ("opinion", "reverse_opinion", "total_opinion", "active_modifiers", "modifier_count")
BETWEEN_TWO = {
    "query_opinion": ("actor_id", "target_id", _OPINION_KEYS),
    "query_opinion_breakdown": ("actor_id", "target_id", _OPINION_KEYS),
    "query_diplomatic_range": ("character_id_a", "character_id_b", ("in_range",)),
}
OPINION_ACTIONS = ("query_opinion", "query_opinion_breakdown")
BETWEEN_NOTE = "a player sees this between himself and another, or a man's opinion of his own liege; not between two others"
def _wait_known(v: Any, known: bool = False) -> Any:
    """A faction read without how long its next demand waits, except of a faction the seat's ruler leads: the date is
    on the leader's own button (FACTION_WINDOW_PRESS_DEMANDS_TT_CANT_DATE) and nowhere else. The ruler it is aimed at reads
    only that an ultimatum can come at any time (gui/window_factions.gui). The game sets the date when the demand is
    pressed and brings its letter five days later (common/factions), so the date would announce the letter."""
    if isinstance(v, list):
        return [_wait_known(x, known) for x in v]
    if not isinstance(v, dict):
        return v
    known = known or v.get("is_leader") is True
    return {k: _wait_known(x, known) for k, x in v.items() if known or k not in ("demand_cooldown_until", "cooldown_active")}


#: The laws a title's screen names of another ruler; his crown authority and the rest are on his own realm screen.
SHOWN_LAW_GROUPS = ("succession_order_laws", "succession_gender_laws")
#: The one more a player sees of his own overlord: the icon beside that name is the law whose group carries the flag
#: `realm_law` (gui/window_my_realm.gui; the groups are those of common/laws/00_realm_laws.txt).
OVERLORD_LAW_GROUPS = ("crown_authority", "tribal_authority", "camp_purpose", "imperial_bureaucracy", "nomadic_authority",
                       "celestial_bureaucracy", "meritocratic_bureaucracy", "japanese_bureaucracy", "crowned_laws")


def both_named(action: str, params: Any, me: Any) -> Any:
    """An opinion or diplomatic range read whose one side is left out is about the seat's ruler: it goes to the bridge with his id, since the
    bridge takes a 0 there for character number 0, whoever that is."""
    if action not in BETWEEN_TWO or not _i(me) or not isinstance(params, dict):
        return params
    return {**params, **{k: _i(me) for k in BETWEEN_TWO[action][:2] if params.get(k) in (None, "", 0, "0")}}


def _between_others(action: str, params: Any, seat: set) -> bool:
    """Neither party is the session's. An id of 0 or none is its own ruler; one that is no number is another's."""
    p = params if isinstance(params, dict) else {}
    sides = [subjects(action, {"actor_id": p.get(k)}) for k in BETWEEN_TWO[action][:2]]
    return all(ids and not all(_own(n, seat) for n in ids) for ids in sides)


def _party(action: str, params: Any, key: str) -> int:
    ids = subjects(action, {"actor_id": (params if isinstance(params, dict) else {}).get(key)})
    return ids[0] & _ID24 if len(ids) == 1 and ids[0] > 0 else 0


def whose_liege(action: str, params: Any, seat_ids: Iterable[int]) -> list:
    """The characters whose liege decides what `received` may keep: the man asked for his opinion of another, and the
    session's own rulers when another's laws are asked (a player's realm screen shows his overlord's)."""
    seat = {_i(x) & _ID24 for x in seat_ids if _i(x) > 0}
    if action in OPINION_ACTIONS and _between_others(action, params, seat):
        return [n for n in (_party(action, params, BETWEEN_TWO[action][0]),) if n]
    if action == "query_realm_laws" and not all(_own(n, seat) for n in subjects(action, params)):
        return sorted(seat)
    return []


def _shown_laws(reply: dict, groups: tuple) -> dict:
    rows = reply.get("active_laws")
    if not isinstance(rows, list):
        return reply
    kept = [r for r in rows if isinstance(r, dict) and r.get("group_name") in groups]
    out = {**reply, "active_laws": kept, "note": "his other laws are not shown (crown authority only of your own liege)",
           "hidden_from_player": sorted({"other_laws", *(() if set(OVERLORD_LAW_GROUPS) <= set(groups) else ("crown_authority",))})}
    if "law_count" in out:
        out["law_count"] = len(kept)
    return out


#: Fields of one action's reply that are not shown of another ruler: his realm's money, and whether he could press a
#: claim this day.
HIDDEN_ROWS = {"query_realm": _REALM_HIDDEN, "query_county_details": ("legitimacy", "ordered_by"), "query_claims": ("declarable", "block_reason")}
#: Whom a ruler designated his heir: the game marks that in the ruler's own window only. Dropped from every reply that
#: is not about a ruler the session holds, a read by title too: it names no ruler, so nothing says it is the seat's.
#: The heir he has (primary_heir_id) is on his character window and stays.
DESIGNATED = ("designated_heir_id", "designated_heir_name", "designated_heir_name_key")
#: Answers about a title's holder, whichever ruler the call names beside it.
BY_TITLE = frozenset(("query_title_succession",))
#: Left out of every row of a call that asks as another ruler, whoever the row is about: whether HE could press the
#: claim. (The facts it follows from, his truces, alliances, wars and claims, are shown.)
HIDDEN_WHEN_ASKED = {"query_title_claimants": ("backable_by_attacker", "not_backable_reason")}
#: The bridge's own bookkeeping, dropped from every reply without a word: how many writes every session has queued, and
#: which secret stands behind a hook, and who a man's real father is where that is not his father in law (a secret, and
#: from the man himself too: observation.cpp writes it of the seat's ruler).
#: `total_recorded`: how many wars, schemes, tasks or marriages the whole world began since the game was loaded.
WIRE_ONLY = ("pending_count", "pending_intents", "backing_secret_ref", "real_father_id", "total_recorded")


def without_wire_only(v: Any) -> Any:
    if isinstance(v, list):
        return [without_wire_only(x) for x in v]
    return {k: without_wire_only(x) for k, x in v.items() if k not in WIRE_ONLY} if isinstance(v, dict) else v


def _without(v: Any, keys: tuple, own: bool, seat: set) -> Any:
    """`v` without `keys` in every row about another ruler (a row naming a character is about him, else its parent's)."""
    if isinstance(v, list):
        return [_without(x, keys, own, seat) for x in v]
    if not isinstance(v, dict):
        return v
    who = next((v[k] for k in ("character_id", "id") if _i(v.get(k)) > 0), None)
    own = own if who is None else _own(who, seat)
    return {k: _without(x, keys, own, seat) for k, x in v.items() if own or k not in keys}
