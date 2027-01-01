"""Who takes which title at the ruler's death, from the library's own split, and which neighbour may vassalize the
realm. Pure functions over reads the server already makes; nothing here talks to the bridge.

The split is query_succession_simulation's (bridge/include/partition_share.h: the game's sharing as read in the program). This module works out no share of its own: it takes each heir's titles from that
reply, says which of them leave the realm, and says what the reply leaves open.

  * a title of the reply with `settled` true goes to the heir it names; `titles_created` are titles the law makes at
    the death;
  * a title in `not_settled` or `may_be_created` is open: listed with the plain reason, never given to an heir;
  * `split_unread`, a child not read, a reply in an older library's form, or none: the forecast is refused, with the
    reason and what would have to change (`retry`);
  * a younger heir given a title of the ruler's own rank leaves the realm with his land (a count cannot hold a count as
    vassal); given lower titles only he stays as a vassal; while a title of that rank that may be his is open, his fate
    is unread.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

import order_effects as _oe
import send_options as _so

PARTITION_LAWS = frozenset((
    "confederate_partition_succession_law", "partition_succession_law", "high_partition_succession_law",
    "clan_antagonistic_partition_succession_law", "clan_competitive_partition_succession_law",
    "clan_impassive_partition_succession_law", "clan_friendly_partition_succession_law",
    "clan_harmonious_partition_succession_law"))

GENDER_LAWS = frozenset({"male_only_law", "male_preference_law", "equal_law",
                         "female_preference_law", "female_only_law"})

TIER_COUNT = 2
_TIER_OF_PREFIX = {"b": 1, "c": 2, "d": 3, "k": 4, "e": 5, "h": 6}

#: What the succession law's own window says it does (localization, succession_laws: partition_base_desc and each law's
#: _effects), in short
LAW_BASE = ("the law's own words: all titles you hold are divided among your eligible children; the player heir always gets "
            "the primary title, the realm capital and the de jure titles tied to it; younger children get titles of the "
            "primary title's rank first, lower ones when none are left")
_AT_LEAST = "; the player heir always gets at least {} of the titles"
_VASSAL_CLAIMS = "; vassals of your house gain a claim on your primary title"
LAW_WORDS = {"confederate_partition_succession_law": LAW_BASE + "; younger children have titles created for them, if enough "
                                                                "land is held",
             "partition_succession_law": LAW_BASE,
             "high_partition_succession_law": LAW_BASE + _AT_LEAST.format("half"),
             "clan_antagonistic_partition_succession_law": LAW_BASE + _VASSAL_CLAIMS,
             "clan_competitive_partition_succession_law": LAW_BASE + _VASSAL_CLAIMS,
             "clan_impassive_partition_succession_law": LAW_BASE + _AT_LEAST.format("a quarter"),
             "clan_friendly_partition_succession_law": LAW_BASE + _AT_LEAST.format("half"),
             "clan_harmonious_partition_succession_law": LAW_BASE + _AT_LEAST.format("three quarters")}

FATE_UNREAD = "unread"
LEAVES = "a title of your own rank goes to him: he ranks with your heir and leaves the realm with his land"
STAYS = "no title of your own rank goes to him: he stays in the realm as your heir's vassal"
OPEN_FATE = ("whether a title of your own rank goes to him is open (open_titles): with one he leaves the realm, without one "
             "he stays as your heir's vassal")
LANDED_ELSEWHERE = ("he holds land now and is not your direct vassal: whether what he gets here stays in the realm is not "
                    "read")

#: `retry` in the words of redesign's refusals
RETRY_NOW = "now"
RETRY_ONCE = "now, once: the same answer again means this library cannot read it"
RETRY_CLOSED = "not in this run"
RETRY_STATE = "when your titles, your heirs or your laws have changed"
WINDOW = "the game's succession window shows it"

#: {the library's `why` of an open title: (the plain reason, when reading again can settle it)}
OPEN_WORDS = {
    "the_games_stored_line_names_another": ("the split worked out today and the heir the game has written for this title are "
                                            "not the same man", RETRY_STATE),
    "hangs_on_a_title_the_law_may_create": ("who gets it hangs on another title the law may create at your death",
                                            RETRY_STATE),
    "its_creation_is_not_confirmed": ("the law can create it at your death, but the game has written no heir for it yet",
                                      RETRY_STATE),
    "hangs_on_his_legitimacy": ("whether the law creates it at your death hangs on your level of legitimacy, which is not "
                                "read; the rest is worked out without it",
                                "when your legitimacy or your realm's counties have changed"),
    "no_line_read": ("no heir was read for it", RETRY_ONCE),
    "not_read": ("its heir was not read", RETRY_ONCE),
}
#: {the library's `split_unread`: the same two}
SPLIT_WORDS = {
    "a_title_has_its_own_law": ("a title of yours has a succession law of its own, and which of your other titles go with it "
                                "is not read", "when that title's law or your titles have changed"),
    "scores_unread": ("a figure of the game's that the split needs was not read", RETRY_ONCE),
    "capital_unread": ("your realm capital was not read", RETRY_ONCE),
    "gender_law_unread": ("whether sons or daughters come first was not read", RETRY_ONCE),
    "a_title_unread": ("one of the titles was not read", RETRY_ONCE),
}
OLDER_LIBRARY = ("the library in the game answers in an older form that does not say which heir gets which title "
                 "for certain")

#: the most titles of one heir a sentence names
WORDS_TITLES = 6


class ForecastInputError(ValueError):
    """A read a function here needs is missing or malformed: refused, never defaulted."""


def _refused(why: str, retry: str, code: str) -> dict:
    return {"refused": f"{why}; {WINDOW}", "retry": retry, "refused_by": code, "takers": "unknown"}


def _tier(t: dict) -> Optional[int]:
    if isinstance(t.get("tier"), int):
        return t["tier"]
    key = str(t.get("key") or "")
    return _TIER_OF_PREFIX.get(key[:1]) if key[1:2] == "_" else None


def _title(t: dict) -> str:
    return str(t.get("key") or t.get("name") or t.get("title_id"))


def _counties(t: dict) -> dict:
    have, of = t.get("counties_held"), t.get("counties_total")
    return {"counties": {"in_your_realm": have, "of": of}} if isinstance(have, int) and isinstance(of, int) else {}


def child_row(sect: Any, cid: int) -> dict:
    """One query_character reply as an heir's row: what the levers and the heir reads take from it."""
    s = sect if isinstance(sect, dict) else {}
    row: dict = {"id": cid}
    for k in ("alive", "is_female"):
        if isinstance(s.get(k), bool):
            row[k] = s[k]
    row["traits"] = s.get("traits") if isinstance(s.get("traits"), list) else []
    for k in ("name", "age", "faith_id", "dynasty_id", "liege_id", "ruler_tier", "has_realm", "father_id",
              "mother_id", "culture_key"):
        if k in s:
            row[k] = s[k]
    if isinstance(s.get("children"), list):
        row["children"] = [c for c in s["children"] if isinstance(c, int) and c > 0]
    return row


def laws_of(names: Iterable[str]) -> tuple[str, str]:
    """(succession law, gender law) among the realm's active law names; '' for one not read."""
    names = [str(n) for n in names or []]
    succ = next((n for n in names if n.endswith("_succession_law")), "")
    gender = next((n for n in names if n in GENDER_LAWS), "")
    return succ, gender


def younger_heirs(sim: Any) -> list:
    """The heirs beside the player heir who share, in the library's order."""
    ids = sim.get("partition_heirs") if isinstance(sim, dict) else None
    ph = sim.get("player_heir") if isinstance(sim, dict) else None
    first = ph.get("character_id") if isinstance(ph, dict) else None
    return [h for h in ids if isinstance(h, int) and h > 0 and h != first] if isinstance(ids, list) else []


def _reply_fault(sim: Any) -> Optional[dict]:
    """Why no forecast can be made from this reply, as a refusal; None when it can."""
    if not isinstance(sim, dict) or not sim or sim.get("error"):
        err = str((sim or {}).get("error") or "") if isinstance(sim, dict) else ""
        if "no heirs found" in err:
            return _refused("the read of your primary title's line found no heir", RETRY_STATE, "no_heir")
        return _refused("the split at your death was not read" + (f" ({err})" if err else ""), RETRY_NOW, "no_answer")
    ph = sim.get("player_heir")
    if (not isinstance(ph, dict) or not isinstance(ph.get("is_partition"), bool)
            or not isinstance(sim.get("partition_heirs"), list) or not isinstance(sim.get("not_settled"), list)
            or any(not isinstance(t.get("settled"), bool) for h in sim.get("heirs") or [] if isinstance(h, dict)
                   for t in (h.get("titles") or []) + (h.get("titles_created") or []) if isinstance(t, dict))):
        return _refused(OLDER_LIBRARY, RETRY_CLOSED, "older_library")
    if not ph["is_partition"]:
        return None
    if sim.get("children_unread"):
        return _refused("a child of yours was not read, so who shares is not known", RETRY_ONCE, "child_unread")
    code = sim.get("split_unread")
    if code:
        why, retry = SPLIT_WORDS.get(str(code), (f"the split was not read ({code})", RETRY_ONCE))
        return dict(_refused(why, retry, str(code)), who_shares=list(sim["partition_heirs"]))
    return None


def _open_rows(sim: dict) -> list:
    rows = []
    for t, kind in [(t, "not_settled") for t in sim["not_settled"]] + \
            [(t, "may_be_created") for t in sim.get("may_be_created") or []]:
        if not isinstance(t, dict):
            continue
        why, retry = OPEN_WORDS.get(str(t.get("why")), (f"not read ({t.get('why')})", RETRY_ONCE))
        between = [h for h in dict.fromkeys((t.get("heir_id"), t.get("stored_line_heir_id"))) if isinstance(h, int)] \
            if t.get("why") == "the_games_stored_line_names_another" else []
        rows.append({"title": _title(t), "why": why, "retry": retry, **({"between": between} if between else {}),
                     **(_counties(t) if kind == "may_be_created" else {}), "_tier": _tier(t), "_kind": kind})
    return rows


def forecast_from_reads(*, sim: Any, law_names: Iterable[str] = (), ruler_id: Any = None, heirs: Iterable[dict] = ()) -> dict:
    """The library's split as the seat reads it, or {refused, retry} naming what was not read.

    sim: query_succession_simulation; heirs: child_row rows of the younger heirs (names, whether one holds land
    elsewhere). Keys that start with '_' are for the callers here and leave no reply (public)."""
    fault = _reply_fault(sim)
    if fault is not None:
        return fault
    succ, _gender = laws_of(law_names)
    first = sim["player_heir"].get("character_id")
    rows = {r["id"]: r for r in heirs if isinstance(r, dict) and r.get("id")}
    by = {h.get("character_id"): h for h in sim.get("heirs") or [] if isinstance(h, dict)}

    def name(i: Any) -> Any:
        return (by.get(i) or {}).get("name") or (rows.get(i) or {}).get("name")
    if not sim["player_heir"]["is_partition"]:
        return {"law": succ or "unread", "partition": False, "takers": [first] if first else [],
                "intact": not [i for i, h in by.items() if i != first and h.get("titles")] and not sim["not_settled"],
                "note": "not a partition law: each title goes whole to the first of its own line"}
    rank = sim.get("primary_title_tier") if isinstance(sim.get("primary_title_tier"), int) else None
    if rank is None:
        prim = [t for h in by.values() for t in h.get("titles") or [] if t.get("title_id") == sim.get("primary_title_id")]
        rank = _tier(prim[0]) if prim else None
    if rank is None:
        return _refused("the rank of your primary title was not read", RETRY_ONCE, "rank_unread")
    open_rows = _open_rows(sim)
    owner: dict = {}
    ids: dict = {}
    shares, nothing = [], []
    order = younger_heirs(sim)
    order += [i for i in by if i and i != first and i not in order]
    for i in order:
        h = by.get(i) or {}
        held = [t for t in h.get("titles") or [] if t["settled"]]
        made = [t for t in h.get("titles_created") or [] if t["settled"]]
        may = [o for o in open_rows if (o["_tier"] or rank) >= rank and (i in o["between"] if o.get("between") else True)]
        if any((_tier(t) or 0) >= rank for t in held + made):
            fate, why = "leaves_realm", LEAVES
        elif may:
            fate, why = FATE_UNREAD, OPEN_FATE
        elif not held and not made and not any(i in (o.get("between") or [i]) for o in open_rows):
            nothing.append({"id": i, **({"name": name(i)} if name(i) else {})})
            continue
        else:
            fate, why = "stays_vassal", STAYS
            r = rows.get(i) or {}
            liege = r.get("liege_id")
            if (r.get("has_realm") is True or r.get("ruler_tier")) and isinstance(liege, int) and ruler_id \
                    and liege != ruler_id:
                fate, why = FATE_UNREAD, LANDED_ELSEWHERE
        share = {"id": i, **({"name": name(i)} if name(i) else {}), "fate": fate, "why": why,
                 "takes": [_title(t) for t in held]}
        if made:
            share["created_for_him"] = [{"title": _title(t), **_counties(t)} for t in made]
        mine = [o["title"] for o in (may if fate == FATE_UNREAD else [])]
        if mine:
            share["may_take"] = mine
        shares.append(share)
        for t in held + made:
            owner[t.get("title_id")] = share
            ids[_title(t)] = t.get("title_id")
    landed = [s for s in shares if s["takes"] or s.get("created_for_him")]
    fc: dict = {"law": succ or "unread", "partition": True, "primary_heir_id": first,
                "takers": [first] + [s["id"] for s in landed], "younger_shares": shares,
                "intact": False if landed else None if open_rows else True}
    if open_rows:
        fc["open_titles"] = [{k: v for k, v in o.items() if not k.startswith("_")} for o in open_rows]
    if nothing:
        fc["get_nothing"] = nothing
    if fc["intact"] is None:
        fc["undecided"] = "; ".join(_open_words(fc["open_titles"]))
    fc["bottom_line"] = bottom_line(fc, name(first))
    if succ in LAW_WORDS:
        fc["rule"] = LAW_WORDS[succ]
    fc.update(_owner=owner, _ids=ids, _open_ids={t.get("title_id") for t in sim["not_settled"] if isinstance(t, dict)})
    return fc


def public(fc: dict) -> dict:
    """The forecast as a reply shows it."""
    return {k: v for k, v in fc.items() if not k.startswith("_")}


def gets(share: dict) -> list:
    """Every title of one share: held ones and the ones the law creates for him."""
    return list(share.get("takes") or []) + [t["title"] for t in share.get("created_for_him") or []]


def _some(titles: list) -> str:
    return ", ".join(titles[:WORDS_TITLES]) + (f" and {len(titles) - WORDS_TITLES} more" if len(titles) > WORDS_TITLES
                                               else "")


def _open_words(rows: list) -> list:
    """One sentence per reason, its titles together."""
    by: dict = {}
    for o in rows:
        by.setdefault(o["why"], []).append(o["title"])
    return [f"{_some(t)}: {why}" for why, t in by.items()]


def bottom_line(fc: dict, heir_name: Any = None) -> str:
    """Which titles go to whom if the ruler died today, and which are open, in short sentences."""
    heir = str(heir_name or "your heir")
    out = []
    for s in fc.get("younger_shares") or []:
        if not gets(s):
            continue
        who = str(s.get("name") or s["id"])
        bits = ([f"gets {_some(s['takes'])}"] if s["takes"] else []) + (
            [f"gets {_some([t['title'] for t in s['created_for_him']])}, which the law creates for him,"]
            if s.get("created_for_him") else [])
        end = {"leaves_realm": " and leaves the realm", "stays_vassal": " and stays as a vassal"}.get(
            s["fate"], "; whether he leaves the realm is open")
        said = " and ".join(bits)
        out.append(f"{who} {said.rstrip(',') if end.startswith(';') else said}{end}.")
    opened = fc.get("open_titles") or []
    head = "If you died today, as the toolkit works out the split: "
    if not out:
        out.append(f"every title you hold goes to {heir}." if not opened else f"{heir} gets every title that is not open.")
    else:
        out.append(f"{heir[:1].upper()}{heir[1:]} gets the rest.")
    out += [f"Open: {w}." for w in _open_words(opened)]
    return head + " ".join(out)


def apply(sv: dict, fc: dict) -> dict:
    """The succession verdict (succession_verdict.verdict) with the forecast in place of its own count of the reply's
    titles (a copy). Not a partition, or no reply at all: unchanged. Refused with a reply in hand: undetermined, the
    refusal its reason, for a count over titles that are not settled is not a verdict."""
    if not isinstance(fc, dict):
        return sv
    if fc.get("refused"):
        if fc.get("refused_by") in ("no_answer", "no_heir"):
            return sv
        return dict(sv, outcome="undetermined", passes_intact=None, breaker=None, undetermined_reason=fc["refused"])
    if not fc.get("partition"):
        return sv
    out = dict(sv, eligible_heir_count=len(fc["takers"]))
    if fc["intact"] is None:
        out.update(outcome="undetermined", passes_intact=None, breaker=None, undetermined_reason=fc["undecided"])
        return out
    out.pop("undetermined_reason", None)
    if fc["intact"]:
        out.update(outcome="intact", passes_intact=True, breaker=None)
        return out
    s = next(x for x in fc["younger_shares"] if gets(x))
    out.update(outcome="splits", passes_intact=False,
               breaker={"id": s["id"], "name": s.get("name"), "fate": s["fate"], "takes": gets(s),
                        "source": "partition_forecast"})
    return out


def title_fates(titles: Any, fc: dict) -> Any:
    """per_title_map's rows with the forecast's heir: splits_away True on a title that leaves the realm with a younger
    heir, False on one that stays, None (`fate` unread) on an open one or where his fate is unread."""
    if not isinstance(titles, list) or not isinstance(fc, dict) or not fc.get("partition"):
        return titles
    out = []
    for t in titles:
        if not isinstance(t, dict):
            out.append(t)
            continue
        r = dict(t)
        s = fc["_owner"].get(t.get("title_id"))
        if t.get("title_id") in fc["_open_ids"]:
            r["splits_away"], r["fate"] = None, FATE_UNREAD
        elif s is not None:
            r.update(heir_id=s["id"], heir_name=s.get("name"), fate=s["fate"],
                     splits_away={"leaves_realm": True, "stays_vassal": False}.get(s["fate"]))
        else:
            r["splits_away"] = False
        out.append(r)
    return out


# --------------------------------------------------------------------------------------------
# Vassalization exposure (common/casus_belli_types/00_vassalization.txt)
# --------------------------------------------------------------------------------------------

#: script_values/00_war_values.txt:680-720: vassalize_default_size 4, +3 per innovation below.
VASSALIZE_DEFAULT_SIZE = 4
VASSALIZE_GROWTH_PER_INNOVATION = 3
VASSALIZE_SIZE_INNOVATIONS = ("innovation_casus_belli", "innovation_chronicle_writing",
                              "innovation_divine_right", "innovation_rightful_ownership")


def vassalization_size_limit(attacker_innovations: Iterable[str]) -> int:
    """The most counties a realm may hold and still be the target of this attacker's
    vassalization_cb (the CB is refused when the defender's sub-realm has MORE than this)."""
    have = set(attacker_innovations)
    return VASSALIZE_DEFAULT_SIZE + VASSALIZE_GROWTH_PER_INNOVATION * sum(
        1 for i in VASSALIZE_SIZE_INNOVATIONS if i in have)


def vassalization_exposure(*, my_tier: int, my_sub_realm_counties: int, attacker_tier: int,
                           attacker_innovations: Iterable[str], attacker_unlocked: Optional[bool]) -> dict:
    """Whether one attacker's vassalization_cb can be declared on this independent realm.

    attacker_unlocked: the CB's allowed_for_character (forced_vassalage_perk, a struggle phase, or
    the conqueror variable): True / False when read, None when not read (then the verdict says so).
    The AI pre-filters this CB to neighbours (ai_only_against_neighbors); that is not checked here."""
    for k, v in (("my_tier", my_tier), ("my_sub_realm_counties", my_sub_realm_counties),
                 ("attacker_tier", attacker_tier)):
        if not isinstance(v, int) or v < 0:
            raise ForecastInputError(f"{k} must be a read non-negative integer, got {v!r}")
    limit = vassalization_size_limit(attacker_innovations)
    gates = []
    if attacker_tier <= my_tier:
        gates.append(f"attacker tier {attacker_tier} is not above yours ({my_tier})")
    if my_sub_realm_counties > limit:
        gates.append(f"your realm holds {my_sub_realm_counties} counties, above his limit {limit}")
    if attacker_unlocked is False:
        gates.append("he has neither forced_vassalage_perk, a struggle phase, nor the conqueror variable")
    if gates:
        verdict = "closed"
    elif attacker_unlocked is None:
        verdict = "open_if_unlocked"
    else:
        verdict = "open"
    return {"verdict": verdict, "limit": limit, "closed_by": gates,
            "counties_to_close": (None if my_sub_realm_counties > limit else limit + 1 - my_sub_realm_counties),
            "source": "what the war asks of both realms"}


# --------------------------------------------------------------------------------------------
# The levers that take a son out of the split
# --------------------------------------------------------------------------------------------

#: ask_to_take_vows_piety_cost (common/script_values/02_religion_values.txt:4323-4343):
#: medium_piety_value 100 + major_piety_value 250 for your child or one of your title's 3 first heirs
VOWS_PIETY_CHILD = 350
VOWS_HEAD_ONLY = ("only for the head of your own faith while it has no monastic order; any other ruler's vows go through "
                  "take_monastic_vows_interaction to such an order, which this toolkit does not send")
VOWS_SOURCE = ("take_vows_interaction: " + VOWS_HEAD_ONLY + "; your courtier, not your court chaplain, 10 or older, not married or betrothed "
               "matri/patrilineally; piety 350 for your child (half with the oblate patron modifier); he answers some days later unless you spend a strong "
               "hook; once in 10 years per son; the piety is taken at the send and given back if he refuses; legitimacy "
               "is lost once he has taken them")
#: The son answers a vows ask (ai_maybe, VOWS_SOURCE): "allowed now" is the game letting it be sent, not his yes
VOWS_HE_DECIDES = "he decides: the game lets you send it; he answers some days later and may refuse"
#: disinherit_interaction cost (00_dynast_interactions.txt:176-255; 00_basic_values.txt:995-1005, 1485-1521)
DISINHERIT_SOURCE = ("disinherit_interaction: you are the dynasty's head; it costs prestige and renown, more for a son who is "
                     "landed or heir of a title, and legitimacy; renown is paid from the dynasty's SPENDABLE renown, not the total its "
                     "level counts. game_check is the game's own price and verdict for that son")
AFTER_LEVER = ("disinherited, or once he has taken vows, he takes no share; call succession_plan again then to read "
               "the new split")
#: scale_dynasty_prestige_by_era for an early medieval culture (00_basic_values.txt:1505-1521); the era is not read
ERA_FACTOR_EARLY = 2


#: query_interaction_check's refusal codes as a player reads them
_CHECK_WORDS = {"send_cost_unaffordable": "you cannot pay its price",
                "interaction_not_valid_for_target": "the game does not allow it",
                "send_conditions_not_met": "the game will not let you send it now",
                "target_would_reject": "he would refuse"}


#: (a test run: "your culture has the Mystical Ancestors tradition" on its first turn, 1066.09.15, only the
#: price on turns 16 to 44). One reading takes the game's sentence "Culture does not have the Mystical Ancestors Tradition." as the
#: condition the send FAILS. The bridge log's raw text of that first check shows otherwise: the game's tooltip prints
#: disinherit_interaction's is_valid line (00_dynast_interactions.txt: the culture has no cannot_disherit parameter)
#: with its PASS marker ("trigger_pass_inactive") beside the line that failed, with its fail marker ("warning_icon X":
#: "Dal gCais Dynasty does not have 150 Renown", is_valid_showing_failures_only: dynasty_prestige >=
#: medium_dynasty_prestige_value, 75 x the era's 2). The bridge's cleaned words keep both lines and drop the markers.
#: Irish culture has no such tradition and cannot pick it (00_goidelic.txt traditions; 00_ritual_traditions.txt
#: tradition_mystical_ancestors can_pick: an ancestor culture had it). So this line is printed whether it holds or
#: not, and is never the reason by itself: the other lines are; alone, the failing condition gave no words.
MYSTICAL_ANCESTORS_WORDS = "Mystical Ancestors"
MYSTICAL_ANCESTORS_WHY = ("the game does not allow it and its words name no failing condition (it prints its "
                          "culture line, Mystical Ancestors, pass or fail)")


def engine_why(reason: Any) -> tuple:
    """(the game's refusal words without its always-printed culture line, whether that line was there)."""
    parts = [p.strip() for p in str(reason or "").split(";") if p.strip()]
    kept = [p for p in parts if MYSTICAL_ANCESTORS_WORDS not in p]
    return "; ".join(kept), len(kept) < len(parts)


def disinherit_allowed(head: Any, ruler_id: Any, gc: Optional[dict]) -> tuple:
    """A recorded case (the GOAL line's lever said disinherit not allowed, by the game's check, while
    succession_plan's levers.disinherit said available, by the dynasty-head rule alone): THE disinherit verdict for
    one son, (allowed_now, why_not), for every reader (succession_plan's levers.disinherit, take_out_of_split, the
    death forecast's levers). The game's own check of the send decides when it was read (it holds the culture's
    Mystical Ancestors bar, the renown, a strong hook, the diarchy); without it the head rule can only refuse."""
    if head is not None and ruler_id is not None and head != ruler_id:
        return False, [f"you are not your dynasty's head ({head} is): only the head can disinherit"]
    if gc is not None:
        return gc["sendable"], ([gc["refused"]["why"]] if "refused" in gc else None)
    if head is None:
        return None, ["the dynasty's head was not read"]
    return None, ["the game's check of the send was not read (you are the dynasty's head, which it needs)"]


def vows_verdict(static_why: list, gc: Optional[dict]) -> dict:
    """A recorded case (two test runs, turns 23 and 46: a vows row read `allowed_now false`, "younger than 10",
    `game_check.sendable false` AND "he decides: the game lets you send it"): THE vows verdict for one son, one
    computation for `allowed_now`, `why_not`, `he_decides` and the pre-answer. The game's own check of the send
    decides when it was read; "he decides" only when that check says the ask can be sent. Without the check the
    script's own bars can only refuse, and nothing says the game lets it be sent."""
    if gc is None:
        return {"allowed_now": False if static_why else None, "why_not": list(static_why) or None}
    out: dict = {"allowed_now": gc["sendable"], "why_not": [gc["refused"]["why"]] if "refused" in gc else None}
    if gc["sendable"] is True:
        out["he_decides"] = VOWS_HE_DECIDES
        out.update({k: gc[k] for k in ("answer", "accept_score", "chance_pct") if k in gc})
    return out


def disinherit_summary(head: Any, ruler_id: Any, gcs: Iterable) -> tuple:
    """(available, why_not) over the candidate sons, by disinherit_allowed: available when the game allows it for
    one of them; the first son's reason otherwise."""
    return disinherit_by_son(head, ruler_id, [(None, gc) for gc in gcs])[:2]


def disinherit_by_son(head: Any, ruler_id: Any, pairs: Iterable) -> tuple:
    """(available, why_not, why_not_of, allowed_for) over [(son id, game check)], by disinherit_allowed for each son:
    `why_not_of` is the son whose reason `why_not` is (the sons' prices differ: a landed son's is the highest), and
    `allowed_for` the sons the game allows it for."""
    pairs = list(pairs)
    verdicts = [(son, disinherit_allowed(head, ruler_id, gc)) for son, gc in pairs] or \
        [(None, disinherit_allowed(head, ruler_id, None))]
    ok = [son for son, v in verdicts if v[0] is True]
    if ok:
        return True, None, None, [s for s in ok if s is not None]
    known = [x for x in verdicts if x[1][0] is False] or verdicts
    son, v = known[0]
    return v[0], "; ".join(v[1] or []) or None, son, []


def _game_check(chk: Any, held: dict, interaction: str = "") -> Optional[dict]:
    """The game's own check of one send, nothing sent (query_interaction_check): its verdict, its price for
    this son (engine_cost) and, for a price it refuses, each currency short against what is held."""
    if not isinstance(chk, dict) or "sendable" not in chk:
        return None
    out: dict = {"sendable": chk.get("sendable") is True}
    # (A seated game, turn 35: vows 65888 read "allowed now"; the bridge's check had scored it maybe, 25, and he
    # declined): the recipient's pre-answer and score, kept; a "maybe" in the band (0, 100) is the game's chance
    if chk.get("answer") in ("yes", "maybe", "no"):
        out["answer"] = chk["answer"]
        score = chk.get("accept_score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            out["accept_score"] = round(float(score), 2)
            if chk["answer"] == "maybe" and 0 < score < 100:
                out["chance_pct"] = round(float(score), 1)
    cost = chk.get("engine_cost") if isinstance(chk.get("engine_cost"), dict) else None
    if cost is not None:
        out["price"] = cost
    if chk.get("sendable") is not True:
        code = str(chk.get("refused_by") or "unknown")
        why = _CHECK_WORDS.get(code, code)
        words, culture_line = engine_why(chk.get("engine_reason"))
        if words:
            why += ": " + words[:160]
        if code == "target_would_reject" and isinstance(chk.get("accept_score"), (int, float)):
            why += f" (his answer {chk['accept_score']:+.0f})"
        if culture_line and not words:
            why = MYSTICAL_ANCESTORS_WHY
        out["refused"] = {"code": code, "why": why}
        if (plain := _so.plain_only(interaction, chk)):
            out["refused"]["asked_plain"] = plain
        import diarchy as _diarchy  # noqa: PLC0415 - the diarch block named as the reason
        if _diarchy.is_block_words(chk.get("engine_reason")):
            note = _diarchy.lever_note(chk.get("target_id"))
            out["refused"].update(blocked_by="diarchy", why=note["reason"] + " (" + why + ")", diarchy=note)
        if code == "send_cost_unaffordable" and cost:
            short = {k: round(v - held[k], 2) for k, v in cost.items()
                     if isinstance(held.get(k), (int, float)) and v > held[k]}
            if short:
                out["refused"]["short"] = short
    return out


def lever_rows(fc: dict, *, ruler: dict, dynasty: Any, children: list,
               checks: Optional[dict] = None, title_heirs: Optional[set] = None) -> Optional[dict]:
    """{vows: [...], disinherit: [...]}: for each younger heir of a split, the price against what is
    held, whether the game allows it now and the ready call. None when nothing splits.

    In a seated game (1077.08.16) disinherit was priced 150 prestige + 150 renown against 1,474 renown,
    `allowed_now: true`, and the game refused the send (send_cost_unaffordable). Two errors: under partition
    a younger son is heir of the titles he takes (any_heir_title: +150 prestige, +75 x era renown), and the
    renown read was the dynasty's ACCUMULATED total (its level), not the spendable renown a price is paid
    from (230 that day). `checks` {(interaction, son_id): query_interaction_check row} is the game's own
    check of each send with its own price: when present it decides `allowed_now` and the price; without it
    the price is computed from the script and the spendable renown (`dynasty.renown`)."""
    shares = [s for s in (fc or {}).get("younger_shares") or []]
    if not shares or fc.get("refused"):
        return None
    checks = checks or {}
    title_heirs = title_heirs or set()
    by_id = {c["id"]: c for c in children if isinstance(c, dict)}
    rid = ruler.get("id")
    piety, prestige = ruler.get("piety"), ruler.get("prestige")
    dyn = dynasty if isinstance(dynasty, dict) else {}
    head = dyn.get("head_character_id") or None
    # the spendable renown (query_dynasty.renown, dynasty+0x150); `prestige` is the accumulated total
    renown = dyn.get("renown") if isinstance(dyn.get("renown"), (int, float)) else None
    held = {"prestige": prestige, "piety": piety, "renown": renown}
    e = ERA_FACTOR_EARLY
    vows, dis = [], []
    for s in shares:
        c = by_id.get(s["id"], {})
        landed = bool(c.get("ruler_tier")) or c.get("has_realm") is True
        age = c.get("age")
        why = []
        if landed:
            why.append("he holds land (a courtier is asked, not a ruler)")
        if isinstance(age, (int, float)) and age < 10:
            why.append(f"he is {int(age)}: 10 or older")
        if c.get("faith_id") is not None and ruler.get("faith_id") is not None and c["faith_id"] != ruler["faith_id"]:
            why.append("another faith than yours")
        if isinstance(piety, (int, float)) and piety < VOWS_PIETY_CHILD:
            why.append(f"piety {int(piety)} < {VOWS_PIETY_CHILD}")
        row = {"son_id": s["id"], "name": s.get("name"), "price": {"piety": VOWS_PIETY_CHILD},
               "you_hold": {"piety": piety},
               "not_checked": "at your court, not your chaplain, his marriage type; and his answer (he may "
                              "refuse: discover(what='acceptance', interaction_type='take_vows_interaction', "
                              "target_id=<him>) reads his chance)",
               "call": {"tool": "do", "args": {"intent": "interact", "args": {
                   "interaction": "take_vows_interaction", "target_id": s["id"]}}}}
        gc = _game_check(checks.get(("take_vows_interaction", s["id"])), held, "take_vows_interaction")
        row["also_costs"] = _oe.son_losses("take_vows_interaction", ruler.get("ruler_tier"))
        row.update(vows_verdict(why, gc))
        if gc is not None:
            row["game_check"] = gc
            row["price"] = gc.get("price") or row["price"]
            row.pop("not_checked")
        vows.append(row)
        # any_heir_title: under partition each title has its own heir, and a younger son is heir of the titles
        # he takes (per_title_map heir_id); the eldest's landless brother with no title is priced 150 (live
        # A live check, 1066.09.15, one county)
        heir_term = (not landed) and s["id"] in title_heirs
        p_price = 150 + (750 if landed else 0) + (150 if heir_term else 0)
        r_price = (75 + (150 if landed else 0) + (75 if heir_term else 0)) * e
        dwhy, short_of = [], []        # a rule of the game that bars him, and what the estimated price finds short
        if head is not None and head != rid:
            dwhy.append(f"you are not your dynasty's head ({head} is): only the head can disinherit")
        if head is None:
            short_of.append("the dynasty's head was not read")
        if c.get("dynasty_id") is not None and ruler.get("dynasty_id") is not None and c["dynasty_id"] != ruler["dynasty_id"]:
            dwhy.append("he is not of your dynasty")
        if renown is not None and renown < r_price:
            short_of.append(f"spendable renown {int(renown)}, the price estimated {r_price}")
        if isinstance(prestige, (int, float)) and prestige < p_price:
            short_of.append(f"prestige {int(prestige)}, the price estimated {p_price}")
        row = {"son_id": s["id"], "name": s.get("name"),
               "price": {"prestige": p_price, "renown": r_price,
                         "era_factor": f"{e} (early medieval; the era is not read)"},
               "also_costs": _oe.son_losses("disinherit_interaction", ruler.get("ruler_tier")),
               "you_hold": {"prestige": prestige, "renown_spendable": renown},
               "allowed_now": False if dwhy else None,      # true only from the game's own check, below
               "why_not": dwhy + short_of + ([] if dwhy else ["the game's own check of the send was not read"]),
               "call": {"tool": "do", "args": {"intent": "interact", "args": {
                   "interaction": "disinherit_interaction", "target_id": s["id"]}}}}
        gc = _game_check(checks.get(("disinherit_interaction", s["id"])), held)
        if gc is not None:
            row["game_check"] = gc
            if gc.get("price"):
                row["price"] = gc["price"]
            row["allowed_now"], row["why_not"] = disinherit_allowed(head, rid, gc)
            if "he is not of your dynasty" in dwhy:
                # The game's check named another condition (the culture's); the dynasty
                # bars it first (is_shown)
                row["allowed_now"] = False
                row["why_not"] = ["he is not of your dynasty"] + (row["why_not"] or [])
        if row["allowed_now"] is False and isinstance(row.get("why_not"), list):
            short = ((gc or {}).get("refused") or {}).get("short") or {}
            if "renown" in short or any("renown" in w for w in row["why_not"]):
                row["to_allow"] = ("more spendable renown: your dynasty's members earn it each month, a "
                                   "legacy bought spends it")
        dis.append(row)
    return {"vows": vows, "disinherit": dis, "vows_rule": VOWS_SOURCE, "disinherit_rule": DISINHERIT_SOURCE, "after": AFTER_LEVER,
            "window_lists": {k: _oe.told("interaction", v, ruler.get("ruler_tier"), ("done", "refused"))
                             for k, v in (("vows", "take_vows_interaction"), ("disinherit", "disinherit_interaction"))}}
