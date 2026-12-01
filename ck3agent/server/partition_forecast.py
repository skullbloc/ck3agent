"""Who takes land when a ruler under a partition law dies, by the game's own rule, and which
neighbour may vassalize the realm. Pure functions over reads the server already makes; nothing
here talks to the bridge. NOT RUN LIVE: no live game has yet produced the rows that would prove it.

Why this exists (re/findings/re_succession_survival.md, finding P1). The bridge's succession
simulation (do_query_succession_simulation, query_handlers.cpp) splits the realm among the first
entries of the PRIMARY TITLE's line of succession. That line runs depth-first through the whole
family: grandchildren, then brothers, cousins. The game divides partition land among the late
ruler's ELIGIBLE CHILDREN only ("all titles held by the late ruler will be divided amongst their
eligible children, with the player heir always being given the primary title",
localization/english/succession_laws_l_english.yml:7, partition_base_desc). Recorded misses:
one game read 1071.06-1082.01 named the granddaughter Duinsech 15819 as the breaker for eleven years;
at Murchad's death his adult son Donnchad 37528 took Athlone and Leinster and left the realm.
A test run named Murchad's BROTHER Enna 32805 as the breaker (a brother is never a
partition heir of a ruler who has children).

The rule as this module states it (grades in the findings):
  * the primary (player) heir is the game's own: the primary title's line, position 1;
  * every other living child of the ruler who is eligible takes a share:
      - not blocked by a trait with inheritance_blocker (common/traits/00_traits.txt:
        devoted 8304, order_member 9907, bastard 10088, bastard_founder 10276,
        disinherited 11094, gallivanter 11196, eunuch_1 6322, beardless_eunuch 6394);
      - allowed by the gender law (male_preference: daughters only when no eligible son);
  * a share of a count's land leaves the realm: a count cannot hold a count as vassal
    (redesign.GRANT_LEAVES_REALM; recorded in 1079.09 and in 1082.01);
  * a duke's or higher ruler's younger heirs get titles of the primary title's tier first
    (partition_base_desc), and confederate partition CREATES free duchies of that tier
    (create_primary_tier_titles, common/laws/00_succession_laws.txt:68 and the doc
    common/laws/_laws.info:271-276): a younger son given a created duchy ranks with his
    brother and leaves; one given only counties stays as a vassal.

What it does not decide (said in the reply, never guessed): which title of the primary tier each younger heir gets
(a son's verdict is a fate and a set of titles he may take; only the realm-level total is stated), and, where the
game's heir read does not list him, whether a DEAD child's own line takes a share (dead_child_lines).
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

PARTITION_LAWS = frozenset({"confederate_partition_succession_law", "partition_succession_law",
                            "high_partition_succession_law"})
CONFEDERATE = "confederate_partition_succession_law"

#: Traits whose inheritance_blocker keeps the holder out of every line (common/traits/00_traits.txt).
INHERITANCE_BLOCKING_TRAITS = frozenset({"devoted", "order_member", "bastard", "bastard_founder",
                                         "disinherited", "gallivanter", "eunuch_1", "beardless_eunuch"})

GENDER_LAWS = frozenset({"male_only_law", "male_preference_law", "equal_law",
                         "female_preference_law", "female_only_law"})

TIER_COUNT, TIER_DUCHY = 2, 3

RULE_SOURCE = ("partition among the late ruler's eligible children (succession_laws_l_english.yml:7 "
               "partition_base_desc); inheritance_blocker traits (00_traits.txt); a count cannot hold a "
               "count as vassal; confederate partition creates free titles of the primary tier "
               "(00_succession_laws.txt:68)")


#: A younger son whose share is below the primary title's tier (a county under a duke, a duchy under a king)
STAYS_BELOW_TIER = ("no title of your tier is left for him (none held beyond the primary one, and no unheld title of "
                    "your tier holds any of your realm's counties: every such title over your realm's counties was "
                    "checked, and the law creates only a title of your tier, duchy or kingdom): his share is below "
                    "your tier and he stays in the realm as your heir's vassal")

#: The share of an unheld title's de jure counties your realm holds at which confederate partition creates it at your
#: death (create_primary_tier_titles, common/laws/_laws.info: "all titles you can create of your primary tier"; the
#: game's files name no share for it). It is NOT the creation bar of a decision (redesign.GAME_DEJURE_SHARE, more than
#: half). Recorded kingdom-tier deaths, the realm's share of the title at the last forecast and what the game did:
#:   created:      7/7, 11/11, 6/7, 13/17 (several deaths), 6/17 (35.3%), 6/17 (35.3%)
#:   not created:  5/17 (29.4%), 4/14 (28.6%, though the realm held the whole of one of its de jure duchies), 3/24,
#:                 2/11, 1/13, 1/14
#: A confound the shares cannot separate: the two creations at 6/17 came at deaths with two or three younger sons to
#: provide for; the 5/17 title was left uncreated at a death with one younger son (who left with a created kingdom of
#: 11/11). Whether the share or the number of sons decided it is not read.
#: The cut lies between 5/17 and 6/17 and is not settled. The class bounds are those recorded fractions, compared
#: exactly (held * 17 against 6 * total), never a rounded percentage: at 6/17 and above a title is reported `created`
#: ("likely"), at 5/17 and below `not_expected` (still listed with its share), strictly between them `may_be_created`.
#: The evidence is all kingdoms: a duchy or an empire keeps the game's creation share (created at it, unknown under it).
PARTITION_CREATION_LIKELY = (6, 17)
PARTITION_CREATION_NOT_EXPECTED = (5, 17)
PARTITION_CREATION_TIERS = frozenset({4})


def _frac_words(frac: tuple) -> str:
    return f"{frac[0]}/{frac[1]} ({round(100 * frac[0] / frac[1], 1)}%)"


#: The bounds as shown, one decimal: 35.3 and 29.4.
PARTITION_CREATION_LIKELY_PCT = round(100 * PARTITION_CREATION_LIKELY[0] / PARTITION_CREATION_LIKELY[1], 1)
PARTITION_CREATION_NOT_EXPECTED_PCT = round(100 * PARTITION_CREATION_NOT_EXPECTED[0]
                                            / PARTITION_CREATION_NOT_EXPECTED[1], 1)
CREATION_LIKELY = (f"likely (a kingdom: created at every recorded death where your realm held "
                   f"{_frac_words(PARTITION_CREATION_LIKELY)} of its de jure counties or more)")
CREATION_MAYBE = (f"unknown (a kingdom between {_frac_words(PARTITION_CREATION_NOT_EXPECTED)} and "
                  f"{_frac_words(PARTITION_CREATION_LIKELY)}: no death recorded in this band)")
CREATION_NOT_EXPECTED = (f"not expected (a kingdom: at {_frac_words(PARTITION_CREATION_NOT_EXPECTED)} of its de jure "
                         "counties or less the law left every such title uncreated; the death at "
                         f"{PARTITION_CREATION_NOT_EXPECTED[0]}/{PARTITION_CREATION_NOT_EXPECTED[1]} had one younger "
                         "son to provide for)")
#: A duchy or an empire: the recorded shares above are a kingdom's; what is known is the game's own creation share.
CREATION_AT_GAME_SHARE = ("likely (your realm holds the game's creation share of its de jure counties, and the law "
                          "has created such titles at it)")
CREATION_UNDER_GAME_SHARE = ("unknown (your realm holds less than the game's creation share of its de jure counties: "
                             "the shares at which the law creates a title under it are recorded for kingdoms only)")

_TIER_OF_PREFIX = {"d_": 3, "k_": 4, "e_": 5}


def _kingdom_class(num: int, den: int) -> str:
    """The class of a kingdom's share num/den by PARTITION_CREATION_LIKELY / _NOT_EXPECTED, compared exactly."""
    if num * PARTITION_CREATION_LIKELY[1] >= PARTITION_CREATION_LIKELY[0] * den:
        return "created"
    if num * PARTITION_CREATION_NOT_EXPECTED[1] <= PARTITION_CREATION_NOT_EXPECTED[0] * den:
        return "not_expected"
    return "may_be_created"


def creation_class(held: Any, total: Any, tier: Any, game_need: Optional[int] = None) -> Optional[str]:
    """'created' / 'may_be_created' / 'not_expected' for an unheld title of the ruler's tier holding `held` of its
    `total` de jure counties in his realm (PARTITION_CREATION_LIKELY / _NOT_EXPECTED for a kingdom; the game's
    creation share `game_need` for another tier, under it 'may_be_created'). None when no county of it is in the realm
    or a count is unread."""
    if not isinstance(held, int) or not isinstance(total, int) or total <= 0 or held <= 0:
        return None
    if tier in PARTITION_CREATION_TIERS:
        return _kingdom_class(held, total)
    if isinstance(game_need, int) and held >= game_need:
        return "created"
    return "may_be_created"


def share_pct(held: int, total: int, tier: Any = None) -> float:
    """100 * held / total as shown: one decimal, and for a kingdom as many more as it takes for the shown number to
    class as the exact share does (a share just above 5/17 shows as 29.42, not as 5/17's 29.4), so two titles showing
    one share never carry two classes. Another tier classes by the game's more-than-a-share rule (more than half for a
    duchy, more than 80% for an empire): at one decimal a share at or under it shows at or under it, and one above it
    shows above it for any title of under a thousand counties."""
    v = round(100 * held / total, 1)
    if tier not in PARTITION_CREATION_TIERS:
        return v
    want = _kingdom_class(held, total)
    for nd in range(1, 8):
        v = round(100 * held / total, nd)
        if _kingdom_class(round(v * 10 ** nd), 100 * 10 ** nd) == want:
            return v
    return v


def creation_words(cls: Optional[str], tier: Any = None) -> Optional[str]:
    """The words for a class, keyed on tier: a kingdom's are the recorded partition shares (PARTITION_CREATION_*); a
    duchy's or an empire's what is known of the game's creation share (created at it, unknown under it). None for a
    tier not read."""
    if tier in PARTITION_CREATION_TIERS:
        return {"created": CREATION_LIKELY, "may_be_created": CREATION_MAYBE,
                "not_expected": CREATION_NOT_EXPECTED}.get(cls or "")
    if tier in (3, 5):
        return {"created": CREATION_AT_GAME_SHARE, "may_be_created": CREATION_UNDER_GAME_SHARE}.get(cls or "")
    return None


def _tier_of(ts: Any, t: Any) -> Any:
    """The tier of the search (tier_search.tier), else the title key's prefix (d_, k_, e_)."""
    if isinstance(ts, dict) and isinstance(ts.get("tier"), int):
        return ts["tier"]
    key = t.get("title") if isinstance(t, dict) else None
    return _TIER_OF_PREFIX.get(key[:2]) if isinstance(key, str) else None


def tier_candidates(unheld: Iterable[dict], tier: Any, game_need: Any = None) -> tuple:
    """(created, may_be_created, not_expected): the unheld titles of the ruler's tier with counties in his realm, each a
    tier_search `checked` row {title, title_id, in_your_realm, of}, classed by creation_class. `game_need(total)` is the
    game's creation share for a tier the partition evidence does not cover. Each row: title, title_id, share_pct,
    creation, counties {in_your_realm, of}; a created one `created: True`, a may-be one `may_be_created: True`."""
    created, may, unlikely = [], [], []
    for r in unheld:
        if not isinstance(r, dict):
            continue
        held, total = r.get("in_your_realm"), r.get("of")
        cls = creation_class(held, total, tier, game_need(total) if callable(game_need) and total else None)
        if cls is None:
            continue
        base = {"title": r.get("title"), "title_id": r.get("title_id"), "share_pct": share_pct(held, total, tier),
                "creation": cls, "counties": {"in_your_realm": held, "of": total}}
        if cls == "created":
            created.append(dict(base, created=True))
        elif cls == "may_be_created":
            may.append(dict(base, created=None, may_be_created=True))
        else:
            unlikely.append(dict(base, created=False))
    return created, may, unlikely


MAY_LEAVE_BELOW_BAR = ("no title of your tier the law is expected to create or that you hold is left for him, but an "
                       "unheld title of your tier holds a share of your realm's counties between the shares the law "
                       "has been seen to create and to leave uncreated (tier_search.may_be_created): given one he "
                       "ranks with your heir and leaves the realm. Unknown, not 'stays'")

#: (A recorded death, 1109.02.21: Matilda, Queen of Sicily, confederate partition; every read from 1091 said Robert
#: 41363 `stays_vassal` with the text above, which then named "only a duchy"; at her death the law created k_sardinia,
#: 5 of its 8 counties in her realm, and Robert left with it. Another recorded death, 1145.08.05: Wymund
#: `stays_vassal`, and he left with a newly created k_africa, 17 counties.) The search for titles of your tier the law can create covered only part of your
#: realm's counties, or a read it needs did not answer: a son past the listed titles may still be given one and leave.
MAY_LEAVE_UNSEARCHED = ("no title of your tier was found for him, but the search did not cover your whole realm (see "
                        "tier_search): the law creates a title of your tier, duchy or kingdom, where your realm holds "
                        "enough of its de jure counties, and a son given one ranks with your heir and leaves the realm "
                        "with its counties. Unknown, not 'stays'")


def below_tier_fate(tier_search: Optional[dict]) -> tuple:
    """(fate, why) for a younger son past every title of your tier the law certainly gives. `tier_search` is the
    server's record of that search ({complete: True/False/None, may_be_created: [...], ...}); None means the caller
    asserts tier_shares is the whole list (the pure-function contract the recorded duchy cases were graded on)."""
    if tier_search is None:
        return "stays_vassal", STAYS_BELOW_TIER
    if tier_search.get("complete") is not True:
        return "may_leave_realm", MAY_LEAVE_UNSEARCHED
    if tier_search.get("may_be_created"):
        return "may_leave_realm", MAY_LEAVE_BELOW_BAR
    return "stays_vassal", STAYS_BELOW_TIER


class ForecastInputError(ValueError):
    """A read this forecast needs is missing or malformed: refused, never defaulted."""


def _trait_names(traits: Any) -> set:
    out = set()
    for t in traits or []:
        if isinstance(t, dict):
            name = t.get("name")
        else:
            name = t
        if isinstance(name, str) and name:
            out.add(name)
    return out


def _gender_filter(children: list, gender_law: str) -> list:
    sons = [c for c in children if c.get("is_female") is False]
    daughters = [c for c in children if c.get("is_female") is True]
    if gender_law == "male_only_law":
        return sons
    if gender_law == "female_only_law":
        return daughters
    if gender_law == "male_preference_law":
        return sons or daughters
    if gender_law == "female_preference_law":
        return daughters or sons
    return sons + daughters          # equal_law


def eligible_children(children: Iterable[dict], gender_law: str) -> dict[str, Any]:
    """The ruler's children who can take a share: {eligible: [...], excluded: [{id, why}]}.

    Each child row is query_character's shape: id, alive, is_female, traits. A row without
    `alive` or `is_female` is refused (ForecastInputError): an unread sex or life is not a son."""
    if gender_law not in GENDER_LAWS:
        raise ForecastInputError(f"gender law {gender_law!r} is not one of {sorted(GENDER_LAWS)}")
    living, excluded = [], []
    for c in children:
        if not isinstance(c, dict) or not isinstance(c.get("id"), int):
            raise ForecastInputError(f"child row without an integer id: {c!r}")
        if not isinstance(c.get("alive"), bool) or not isinstance(c.get("is_female"), bool):
            raise ForecastInputError(f"child {c['id']}: alive and is_female must both be read")
        if not c["alive"]:
            excluded.append({"id": c["id"], "why": "dead"})
            continue
        bars = sorted(_trait_names(c.get("traits")) & INHERITANCE_BLOCKING_TRAITS)
        if bars:
            excluded.append({"id": c["id"], "why": f"trait {', '.join(bars)} blocks inheritance"})
            continue
        living.append(c)
    kept = _gender_filter(living, gender_law)
    kept_ids = {c["id"] for c in kept}
    for c in living:
        if c["id"] not in kept_ids:
            excluded.append({"id": c["id"], "why": f"{gender_law}: a {'daughter' if c['is_female'] else 'son'} "
                                                   "inherits only when no eligible child of the other sex lives"})
    return {"eligible": kept, "excluded": excluded}


def forecast(*, ruler_tier: int, succession_law: str, gender_law: str, primary_heir_id: Optional[int],
             children: list, sim_heir_ids: Iterable[int] = (), held_counties: Optional[int] = None,
             tier_shares: Optional[list] = None, tier_search: Optional[dict] = None,
             lines: Optional[list] = None) -> dict[str, Any]:
    """Who takes land at this ruler's death and whether it leaves the realm.

    ruler_tier: query_character.ruler_tier; succession_law / gender_law: the realm's laws
    (query_realm_laws); primary_heir_id: the primary title's line position 1 (the game's own);
    children: query_character rows for each id in the ruler's `children`; sim_heir_ids: the ids
    the bridge simulation names as heirs, primary first (to flag the ones the game cannot use); lines: dead_child_lines'
    rows (a line whose heir the game's read lists takes a share after the living children, `line_of` its dead child)."""
    if not isinstance(succession_law, str) or not succession_law:
        raise ForecastInputError("the realm's succession law was not read")
    if succession_law not in PARTITION_LAWS:
        return {"law": succession_law, "partition": False, "takers": [primary_heir_id] if primary_heir_id else [],
                "note": "not a partition law: the primary heir takes the realm's partitionable titles"}
    if not isinstance(ruler_tier, int) or ruler_tier < TIER_COUNT:
        raise ForecastInputError(f"ruler_tier {ruler_tier!r}: a landed ruler's tier (2 count .. 5 empire) is needed")
    if not isinstance(primary_heir_id, int) or primary_heir_id <= 0:
        return {"law": succession_law, "partition": True, "takers": [], "undetermined":
                "no primary heir read (the primary title's line is empty)"}
    el = eligible_children(children, gender_law)
    child_ids = [c["id"] for c in children]
    younger = [c for c in el["eligible"] if c["id"] != primary_heir_id]
    younger += [{"id": ln["heir_id"], "line_of": ln["dead_child"]} for ln in lines or []
                if isinstance(ln, dict) and ln.get("state") == "takes" and isinstance(ln.get("heir_id"), int)
                and ln["heir_id"] != primary_heir_id and ln["heir_id"] not in {c["id"] for c in younger}]
    no_land = []
    # The younger children share the counties beyond the primary heir's (a count's own county; a
    # duke's or king's capital county, which goes with the primary title); with fewer counties than heirs the
    # later ones take nothing. Live: Murchad held Dublin alone in 1066, three sons: intact (every run); a duke
    # holding 2 counties with 6 sons (a live check, 1077.11): one younger son took one county, four took none
    if not isinstance(held_counties, int) or held_counties < 1:
        return {"law": succession_law, "partition": True, "takers": "unknown",
                "refused": "the counties you hold were not read: how many shares exist is unknown"}
    # (1089.02 and a live read of the 1089 save: a duke of 9 counties holding d_munster, d_ulster and 2 counties
    # of his own, two younger sons; the forecast gave one share by the counties held and excluded the other; the
    # game gave d_ulster to one and CREATED d_leinster for the other, 9 counties -> 5): under confederate partition a
    # duke's younger sons take the titles of his tier beyond the primary one, held or created by the law
    # (create_primary_tier_titles: every duchy he can create), one each, before any county
    room = max(0, held_counties - 1)
    if tier_shares is not None and succession_law == CONFEDERATE and ruler_tier >= TIER_DUCHY:
        room = max(room, len(tier_shares))
        if tier_search is not None:
            # (Somesvara, 1079: three younger lines for two kingdoms; the one left without land was a living son
            # ranked before the line that took a kingdom) which heir is left out is not read: every one is a taker
            # here, and tier_verdict says which may leave
            room = len(younger)
    no_land = younger[room:]
    younger = younger[:room]
    el["excluded"] += [{"id": c["id"], "why": ("no share left for him: younger children share the titles of your "
                                               "tier beyond the primary one (held or created by the law), then the "
                                               "counties beyond the primary heir's")
                        if tier_shares else "no county left for him: younger children share the counties "
                                            "beyond the primary heir's"} for c in no_land]
    primary_is_child = primary_heir_id in child_ids
    takers = [primary_heir_id] + [c["id"] for c in younger]
    shares = []
    for c in younger:
        if ruler_tier == TIER_COUNT:
            fate, why = "leaves_realm", ("a county is the primary title's tier and a count cannot hold a count "
                                         "as vassal: his share leaves with him as an independent realm")
        elif succession_law != CONFEDERATE:
            fate, why = "stays_vassal", ("a county or other title below your tier given to him stays in the "
                                         "realm as his vassal holding (a duke's younger son given a county stays "
                                         "as his brother's vassal)")
        elif succession_law == CONFEDERATE:
            fate, why = "may_leave_realm", ("confederate partition creates free titles of your tier for younger "
                                            "heirs when enough land is held: given one he ranks with your heir "
                                            "and leaves; given only lower titles he stays as a vassal")
        else:
            fate, why = "may_leave_realm", ("a title of your tier given to him leaves with him; lower titles stay "
                                            "as his vassal holdings")
        row = {"id": c["id"], "fate": fate, "why": why, **({"line_of": c["line_of"]} if c.get("line_of") else {})}
        k = len(shares)
        if tier_shares and k < len(tier_shares) and succession_law == CONFEDERATE and ruler_tier >= TIER_DUCHY:
            t = tier_shares[k]
            row.update(fate="leaves_realm", takes_title=t,
                       why=("a title of your tier is his share: he ranks with your heir and leaves the realm with "
                            "its counties" + (" (the law creates it at your death)" if t.get("created") else "")))
        elif tier_shares is not None and succession_law == CONFEDERATE and ruler_tier >= TIER_DUCHY:
            # (1088.06.03: forecast "leaves_realm" with d_leinster; the law could not create it, 1 of
            # its 2 counties held, and Donnchad took c_ennis as his brother's vassal): every title of your tier the law
            # gives is listed in tier_shares; a younger son past them takes titles below your tier and stays, when
            # the search for them covered the realm (below_tier_fate); otherwise he may leave
            fate, why = below_tier_fate(tier_search)
            row.update(fate=fate, why=why)
        shares.append(row)
    sim = [int(h) for h in sim_heir_ids if isinstance(h, int)]
    not_takers = [h for h in sim if h not in takers]
    out: dict[str, Any] = {
        "law": succession_law, "partition": True,
        "primary_heir_id": primary_heir_id,
        "primary_heir_is_child": primary_is_child,
        "takers": takers,
        "younger_shares": shares,
        "intact": not younger,
        "excluded_children": el["excluded"],
        "rule": RULE_SOURCE,
        "not_decided": ["which title of your tier each younger heir receives (only the realm-level total is stated)"]
        + ([] if lines is not None else ["whether a dead younger child's own line takes a share"]),
    }
    if tier_search is not None:
        out["tier_search"] = tier_search
    if not primary_is_child and not younger and not no_land:
        # No eligible child of the ruler takes a share and the line's head is not his child
        # (a sibling, a grandchild of a dead child, a cousin): whether the game then shares the
        # land among others of the line is not read anywhere (re_succession_survival.md section 6)
        out["intact"] = None
        out["undecided"] = ("you have no living eligible child; your primary heir is not your child, "
                            "and whether the game then shares partition land among others of his line "
                            "(siblings, cousins) is not read: unknown, not intact")
    elif not primary_is_child:
        out["primary_heir_note"] = ("your primary heir is not your child (a dead child's line): every "
                                    "living eligible child of yours takes a share besides him")
    if not_takers:
        out["simulation_disagrees"] = {
            "named_but_not_partition_heirs": not_takers,
            "why": ("the bridge simulation splits among the primary title's line (grandchildren, "
                    "siblings, cousins); the game splits among your eligible children"),
        }
    if lines is not None:
        out["dead_child_lines"] = [ln for ln in lines if ln.get("state") != "primary_line"]
        if not out["dead_child_lines"]:
            out.pop("dead_child_lines")
    dead = [c["id"] for c in children if c.get("alive") is False]
    if dead and lines is None:
        # the primary heir's own parent is one of them when he is a grandchild; whether the
        # other dead children's lines take a share is not decided here
        out["dead_children_lines_unknown"] = dead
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
            "source": "casus_belli_types/00_vassalization.txt:10-92, script_values/00_war_values.txt:680-720"}


# --------------------------------------------------------------------------------------------
# Wiring: the forecast from the server's reads, and the verdict it corrects
# --------------------------------------------------------------------------------------------

def child_row(sect: Any, cid: int) -> dict:
    """One query_character reply as the forecast's child row (id, alive, is_female, traits, and
    what the levers read: name, age, landed, faith_id, dynasty_id, liege_id). A reply that did not
    answer keeps alive/is_female absent, so forecast() refuses it rather than guess."""
    s = sect if isinstance(sect, dict) else {}
    row: dict = {"id": cid}
    for k in ("alive", "is_female"):
        if isinstance(s.get(k), bool):
            row[k] = s[k]
    row["traits"] = s.get("traits") if isinstance(s.get("traits"), list) else []
    for k in ("name", "age", "faith_id", "dynasty_id", "liege_id", "ruler_tier", "has_realm", "father_id",
              "mother_id"):
        if k in s:
            row[k] = s[k]
    if isinstance(s.get("children"), list):
        # a dead child's own children are his line (dead_child_lines); absent means unread, [] means none
        row["children"] = [c for c in s["children"] if isinstance(c, int) and c > 0]
    return row


# --------------------------------------------------------------------------------------------
# A dead child's line
# --------------------------------------------------------------------------------------------

#: (a recorded game, Somesvara of Karnata, d. 1079.06.26: his sons Somesvara 31443 and Vikramaditya 31918 were dead;
#: the game's heir reads, every one up to the last forecast, named Jagadhekamalla 40447 (31443's son) as primary heir
#: and the living sons Jayasimha and Kirtivarman as the other takers, and never named Vikramaditya's son Chavundaraya
#: 15697. At the death Chavundaraya took k_maharastra, created that day, Jayasimha k_telingana, and Kirtivarman no land.)
#: A dead child's line takes a share in his place; the game's heir read does not always list its heir.
LINE_UNLISTED = ("a dead child's line takes a share in his place; this heir of the line is eligible by your laws and "
                 "the game's heir read does not list him, so whether he takes one of your titles is not read: every "
                 "title of your tier in tier_titles may go to him")
LINE_UNREAD = ("a dead child's line takes a share in his place; who heads it was not read (his children, or theirs, "
               "did not answer or are all dead): every title of your tier in tier_titles may go to that line")
LINE_LISTED = "a dead child's line takes a share in his place, and the game's heir read lists this heir of it"


def dead_child_lines(children: list, grandchildren: dict, gender_law: str, primary_heir_id: Optional[int],
                     game_heir_ids: Iterable[int]) -> list:
    """Each dead child's line as {dead_child, name, state, heir_id, why}: `primary_line` (the primary heir is of it),
    `takes` (its eligible heir is listed by the game's heir read: a taker), `may_take` (its eligible heir is not
    listed), `unread` (the line's head was not read), `empty` (no descendant can take: no child, or none eligible).

    children: the ruler's child rows (child_row; a dead one carries his `children` when read). grandchildren: {id:
    child_row} for the dead children's children. The line is ranked by the gender law like a living child: under a
    preference law a dead daughter's line yields to a living eligible son (and a dead son's line to a living eligible
    daughter under female preference); the line's own heir is its first eligible child by the same law. A line whose
    head is itself dead (a dead grandchild) is `unread`: its next generation is not read."""
    listed = {int(h) for h in game_heir_ids if isinstance(h, int)}
    dead = [c for c in children if isinstance(c, dict) and c.get("alive") is False]
    living_sexes = {c.get("is_female") for c in children if isinstance(c, dict) and c.get("alive") is True
                    and not (_trait_names(c.get("traits")) & INHERITANCE_BLOCKING_TRAITS)}
    out = []
    for c in dead:
        row: dict = {"dead_child": c["id"], **({"name": c["name"]} if c.get("name") else {})}
        kids = c.get("children")
        if isinstance(primary_heir_id, int) and isinstance(kids, list) and primary_heir_id in kids:
            out.append(dict(row, state="primary_line", heir_id=primary_heir_id))
            continue
        fem = c.get("is_female")
        if ((gender_law == "male_only_law" and fem is True) or (gender_law == "female_only_law" and fem is False)
                or (gender_law == "male_preference_law" and fem is True and False in living_sexes)
                or (gender_law == "female_preference_law" and fem is False and True in living_sexes)):
            out.append(dict(row, state="empty", heir_id=None, why=f"{gender_law}: his or her line yields"))
            continue
        if not isinstance(kids, list):
            out.append(dict(row, state="unread", heir_id=None, why=LINE_UNREAD))
            continue
        if not kids:
            out.append(dict(row, state="empty", heir_id=None, why="no child of his: the line holds no one"))
            continue
        rows = [grandchildren.get(k) for k in kids]
        if any(r is None for r in rows):
            out.append(dict(row, state="unread", heir_id=None, why=LINE_UNREAD))
            continue
        try:
            el = eligible_children(rows, gender_law)
        except ForecastInputError:
            out.append(dict(row, state="unread", heir_id=None, why=LINE_UNREAD))
            continue
        if not el["eligible"]:
            if any(r.get("alive") is False for r in rows):
                out.append(dict(row, state="unread", heir_id=None, why=LINE_UNREAD))   # a dead grandchild's line
            else:
                out.append(dict(row, state="empty", heir_id=None, why="no child of his is eligible"))
            continue
        h = el["eligible"][0]
        listed_now = h["id"] in listed
        out.append(dict(row, state="takes" if listed_now else "may_take", heir_id=h["id"],
                        **({"heir_name": h["name"]} if h.get("name") else {}),
                        why=LINE_LISTED if listed_now else LINE_UNLISTED))
    return out


def laws_of(names: Iterable[str]) -> tuple[str, str]:
    """(succession law, gender law) among the realm's active law names; '' for one not read."""
    names = [str(n) for n in names or []]
    succ = next((n for n in names if n.endswith("_succession_law")), "")
    gender = next((n for n in names if n in GENDER_LAWS), "")
    return succ, gender


def sim_distribution(sim: Any) -> dict:
    """query_succession_simulation's per-title recipients {title_id: heir_id}, and whether the
    bridge already shares partitions among the ruler's children (it says partition_heir_basis;
    an older bridge does not, and its recipients come from the whole line)."""
    sim = sim if isinstance(sim, dict) else {}
    out: dict = {}
    for h in sim.get("heirs") or []:
        if not isinstance(h, dict):
            continue
        hid = h.get("character_id")
        for t in h.get("titles") or []:
            if isinstance(t, dict) and isinstance(t.get("title_id"), int):
                out[t["title_id"]] = hid
    return {"by_title": out, "basis": sim.get("partition_heir_basis")}


def held_counties_of(sim: Any, titles: Any = None) -> Optional[int]:
    """The counties the ruler holds: the simulation's titles of tier 2 (it lists every held title of
    tier 2 or more among its heirs), else the per-title map's rows; None when neither was read."""
    ids = set()
    for h in ((sim or {}).get("heirs") or []) if isinstance(sim, dict) else []:
        for t in (h.get("titles") or []) if isinstance(h, dict) else []:
            if isinstance(t, dict) and t.get("tier") == TIER_COUNT and isinstance(t.get("title_id"), int):
                ids.add(t["title_id"])
    if not ids and isinstance(titles, list):
        ids = {t.get("title_id") for t in titles if isinstance(t, dict) and t.get("tier") == TIER_COUNT}
    return len(ids) or None


#: (a test run: from 1086.12 to 1088.01 every read gave Donnchad d_ulster, c_ulster and c_ossory; at the
#: death, 1089.06, the game gave him d_ulster and c_ulster and kept c_ossory, de jure in neither duchy, with the
#: primary heir): a son's `takes` is the per-title reads of today, not the game's split at the death
TAKES_LIMIT = ("takes: the per-title heir reads of today, before the death; the game splits the land of that day "
               "and has kept with your primary heir a county named here outside the de jure land of the son's duchy")


def forecast_from_reads(*, ruler: dict, law_names: Iterable[str], children: list, sim: Any,
        primary_heir_id: Optional[int], held_counties: Optional[int] = None, map_titles: Any = None,
        tier_shares: Optional[list] = None, tier_search: Optional[dict] = None,
        title_of: Optional[dict] = None, lines: Optional[list] = None) -> dict:
    """forecast() from the server's reads, or {refused: why} naming the unread fact.

    title_of: {county or lower title id: the title of the ruler's tier it lies under} from the tier search. Given (the
    server's path), each younger son's verdict is tier_verdict's: a fate, the titles he may take and a land floor, and
    the realm-level total; no title is named for one son unless it is the only one and he the only heir who may take it.
    Without it the list order stands (reconcile_tier_titles, the pure contract). lines: dead_child_lines' rows.
    A son's `takes` is always title ids: the game's per-title heir's titles for him."""
    succ, gender = laws_of(law_names)
    if held_counties is None:
        held_counties = held_counties_of(sim)
    sim_ids = [h.get("character_id") for h in ((sim or {}).get("heirs") or []) if isinstance(h, dict)]
    try:
        if not succ:
            raise ForecastInputError("the realm's succession law was not read (query_realm_laws)")
        if "partition" in succ and succ not in PARTITION_LAWS:
            # a live read: clan_impassive_partition_succession_law (a clan realm) read as "not a partition"
            raise ForecastInputError(f"{succ} is a partition law this forecast does not model")
        if succ in PARTITION_LAWS and not gender:
            raise ForecastInputError("the realm's gender law was not read (query_realm_laws)")
        kw = dict(ruler_tier=ruler.get("ruler_tier"), succession_law=succ, gender_law=gender or "equal_law",
                  primary_heir_id=primary_heir_id, children=children, held_counties=held_counties,
                  tier_shares=tier_shares, tier_search=tier_search, lines=lines)
        fc = forecast(**kw, sim_heir_ids=sim_ids)
    except ForecastInputError as e:
        return {"refused": str(e), "takers": "unknown"}
    fc["_inputs"] = kw          # for lever_rows' forecast-after; callers pop it before replying
    names = {c["id"]: c.get("name") for c in children if isinstance(c, dict)}
    names.update({ln["heir_id"]: ln.get("heir_name") for ln in lines or [] if isinstance(ln, dict)
                  and ln.get("heir_id") and ln.get("heir_name")})
    for s in fc.get("younger_shares") or []:
        if names.get(s["id"]):
            s["name"] = names[s["id"]]
    dist = sim_distribution(sim)
    if fc.get("partition") and fc.get("younger_shares"):
        takers = set(fc["takers"]) if isinstance(fc.get("takers"), list) else set()
        # the engine's own per-title heir (query_title_succession_map) where it names a younger taker. In a live game
        # the duke's county c_naddula went to the son the map named, which the simulation kept
        # with the primary heir (it pre-assigns the primary title's de jure counties)
        by_map = {t.get("title_id"): t.get("heir_id") for t in (map_titles or []) if isinstance(t, dict)}
        younger_ids = {sh["id"] for sh in fc["younger_shares"]}
        map_named = {t: h for t, h in by_map.items() if h in younger_ids}
        if (dist["basis"] and set(dist["by_title"].values()) <= takers) or map_named:
            # (1071.01.12: both younger sons listed taking [469, 508]: the simulation
            # gave both to Énna, the engine's map both to Donnchad, and each share took the union): one
            # title, one taker. The engine's per-title heir decides where it names a younger child; where
            # the two sources name different younger children the title says so.
            owner: dict = (dict(dist["by_title"]) if dist["basis"] and set(dist["by_title"].values()) <= takers
                           else {})
            disagree = sorted(t for t, h in map_named.items() if owner.get(t) not in (None, h)
                              and owner.get(t) in younger_ids)
            owner.update(map_named)
            for sh in fc["younger_shares"]:
                sh["takes"] = sorted(t for t, h in owner.items() if h == sh["id"])
            if title_of is None:
                reconcile_tier_titles(fc, tier_shares, owner)
                _takes_from_title(fc)
            else:
                tier_verdict(fc, tier_shares, lines)
            if disagree:
                fc["titles_disagree"] = {"titles": disagree, "kept": "the engine's per-title heir "
                                         "(query_title_succession_map) over the simulation's"}
            fc["titles_by"] = ("the bridge's simulation shared among these heirs (its de jure scoring), and the "
                               "engine's per-title heir where it names a younger child")
            if any(len(sh.get("takes") or []) > 1 for sh in fc["younger_shares"]):
                fc["takes_limit"] = TAKES_LIMIT
        else:
            if title_of is not None:
                tier_verdict(fc, tier_shares, lines)
            else:
                _takes_from_title(fc)
            fc["titles_by"] = None
            fc["titles_unread"] = ("which titles each younger heir takes is not read: the bridge's simulation "
                                   "shares among another set of heirs" if dist["by_title"] else
                                   "which titles each younger heir takes is not read")
    return fc


def _takes_from_title(fc: dict) -> None:
    """(1081: `takes: []` read as "takes nothing" for 8 years; the law created a duchy for him) the pure contract's
    title of his tier, by id, in an empty `takes`."""
    for sh in fc.get("younger_shares") or []:
        tt = sh.get("takes_title")
        if not sh.get("takes") and isinstance(tt, dict) and isinstance(tt.get("title_id"), int):
            sh["takes"] = [tt["title_id"]]


def _tier_id(t: Any) -> Any:
    return t.get("title_id") if isinstance(t, dict) else None


def reconcile_tier_titles(fc: dict, tier_shares: Optional[list], owner: dict) -> dict:
    """A recorded case (two Carinthia test runs, 1066.09.15: Berthold jr `takes_title d_verona` beside `takes [982]` (d_krain),
    Gebhard `takes_title d_krain` beside d_verona's counties): forecast() hands the tier titles out in list order,
    the per-title map names who takes which. One answer: a son's `takes_title` is the tier title in his `takes`;
    a son whose `takes` holds none gets, in order, a tier title no one is named for; a son left with none takes
    titles below your tier and stays (STAYS_BELOW_TIER). `owner` is {title_id: heir_id} as read. The pure contract
    (no tier search); the server's path is tier_verdict."""
    shares = [t for t in (tier_shares or []) if isinstance(t, dict)]
    if not shares:
        return fc
    by_id = {_tier_id(t): t for t in shares if _tier_id(t) is not None}
    named = {t for t in by_id if t in owner}
    free = [t for t in shares if _tier_id(t) not in named]
    for sh in fc.get("younger_shares") or []:
        mine = [by_id[t] for t in sh.get("takes") or [] if t in by_id]
        if mine:
            t = mine[0]
        elif sh.get("takes_title") is not None or sh.get("fate") == "leaves_realm":
            t = free.pop(0) if free else None
        else:
            continue
        if t is not None:
            sh["takes_title"] = t
            sh["fate"] = "leaves_realm"
            sh["why"] = ("a title of your tier is his share: he ranks with your heir and leaves the realm with its "
                         "counties" + (" (the law creates it at your death)" if t.get("created") else ""))
        elif sh.get("takes_title") is not None:
            sh.pop("takes_title", None)
            fate, why = below_tier_fate(fc.get("tier_search"))
            sh.update(fate=fate, why=why)
    return fc


#: (recorded deaths: the per-title heir's county put Jayasimha in k_maharastra at Somesvara's 1074 death, and he took
#: it; at Somesvara's 1079 death the same read named k_maharastra for him and he took k_telingana; list order named
#: k_white_rus for the wrong son of Iziaslav.) The game hands the titles of your tier out by its own score
#: (00_defines.txt PARTITION_SCORE_PER_OWN_COUNTY, PARTITION_SCORE_PER_OTHER_COUNTY) and has given a created title to
#: the primary heir: which son takes which title is not read, only the set and the realm-level total.
WHICH_TITLE_UNREAD = ("which title of your tier is his is not read: the game hands them out by its own score "
                      "(00_defines.txt PARTITION_SCORE_PER_OWN_COUNTY, PARTITION_SCORE_PER_OTHER_COUNTY), and the "
                      "game's per-title heir has named the wrong one: he may take any of may_take (land: at least "
                      "the smallest of them inside your realm)")
LEAVES_ENOUGH_TITLES = ("your realm holds, or the law is expected to create, at least as many titles of your tier "
                        "beyond the primary one as there may be younger heirs (dead children's lines counted): each "
                        "takes one, ranks with your heir and leaves the realm. " + WHICH_TITLE_UNREAD)
MAY_LEAVE_FEWER_TITLES = ("there may be more younger heirs (dead children's lines counted) than titles of your tier "
                          "held or expected to be created, or a title may or may not be created: some heirs leave "
                          "with one, the rest stay as your heir's vassals or take no land, and which is not read. "
                          + WHICH_TITLE_UNREAD)
LEAVES_ONLY_TITLE = ("the one title of your tier beyond the primary one, and he the one younger heir who may take it: he "
                     "ranks with your heir and leaves the realm with it")
#: The land: the counties of your realm inside the leaving titles' de jure land, which is a floor and never a range.
#: A leaving heir also takes counties outside his title, and how many is not read; the realm's county count bounds it
#: only trivially. Recorded deaths, counted inside the titles at the last forecast against what left:
#:   Iziaslav 1079:   17 counties against 17;   Somesvara 1079: 21 against 20;
#:   Somesvara 1075:  22 counties / 232 development against 19 / 196 (the son whose title held 13 took 16);
#:   Iziaslav 1090:   16 counties / 110 development against 11 / 95.
#: Once fewer: at Somesvara's 1074 death the primary heir kept most of a created title's counties (a title the
#: forecast had not listed).
LAND_OUTSIDE = ("a leaving heir also takes land outside his title, and how much is not read (recorded: 22 counties / "
                "232 development left where the titles held 19 / 196, 16 / 110 where they held 11 / 95, 21 where 20, "
                "17 where 17), so no upper end is stated")
LAND_LEAVING_WHY = ("usually at least the counties and development of your realm inside the titles that leave: the "
                    "fewest heirs certain to leave, each with the smallest title he may take. " + LAND_OUTSIDE[0].upper()
                    + LAND_OUTSIDE[1:] + ". In one recorded death a leaving heir took fewer, because the primary heir "
                    "kept counties of the new title")
LAND_SON_WHY = ("if he leaves, at least your realm's land inside the smallest title of your tier he can count on (one "
                "you hold or the law is expected to create; where there is none, the smallest he may take); a leaving "
                "heir also takes land outside his title, and how much is not read: no upper end is stated")


def _land(t: dict) -> tuple:
    """(counties in your realm, development) of a title row; None for one not read."""
    land = t.get("counties") if isinstance(t.get("counties"), dict) else {}
    c = land.get("in_your_realm")
    d = None if land.get("development_unread") else land.get("development")
    return (c if isinstance(c, int) else None, d if isinstance(d, int) else None)


def _range_sum(rows: list, n: int, largest: bool, i: int) -> Optional[int]:
    if n <= 0:
        return 0
    vals = [_land(t)[i] for t in rows]
    if any(v is None for v in vals) or n > len(vals):
        return None
    return sum(sorted(vals, reverse=largest)[:n])


def _band(lo: Any, hi: Any) -> Any:
    return lo if lo == hi else [lo, hi]


def tier_verdict(fc: dict, tier_shares: Optional[list], lines: Optional[list] = None) -> dict:
    """The verdict per younger heir and for the realm, never one son's title from list order or the per-title heir.

    The titles: `tier_shares` (held beyond the primary one, or `created`: expected at PARTITION_CREATION_LIKELY) and
    tier_search.may_be_created. The heirs: every younger share (living sons and listed lines), and one more for each
    dead child's line the read cannot place (dead_child_lines `may_take` / `unread`). A son `leaves_realm` when the
    titles held or expected cover the most heirs there may be; `may_leave_realm` when they do not, or a title may or
    may not be created; `stays_vassal` only when no title is held, expected or may be created (below_tier_fate: the
    search must have covered the realm). Each son: `may_take` (the titles' keys) and `land`, at least the smallest of
    them inside your realm if he leaves (no upper end: LAND_OUTSIDE); `takes_title` only for the one title with the one
    heir who may take it. The realm: tier_titles (each title, its state and share, the dead children's lines it may go
    to) and leaves_on_death (how many heirs leave, which titles, at least how many counties and how much development
    inside them, the bottom line)."""
    ts = fc.get("tier_search") if isinstance(fc.get("tier_search"), dict) else {}
    firm = [t for t in (tier_shares or []) if isinstance(t, dict) and _tier_id(t) is not None]
    maybe = [t for t in ts.get("may_be_created") or [] if isinstance(t, dict) and _tier_id(t) is not None]
    shares = [s for s in fc.get("younger_shares") or [] if isinstance(s, dict)]
    open_lines = [ln for ln in lines or [] if isinstance(ln, dict) and ln.get("state") in ("may_take", "unread")]
    n_min, n_max = len(shares), len(shares) + len(open_lines)
    tf, tm = len(firm), len(maybe)
    every = firm + maybe
    for sh in shares:
        for k in ("takes_title", "title_by", "may_take", "land"):
            sh.pop(k, None)
        if tf + tm == 0:
            sh["fate"], sh["why"] = below_tier_fate(ts or None)
        elif n_max <= tf:
            sh["fate"], sh["why"] = "leaves_realm", LEAVES_ENOUGH_TITLES
        else:
            sh["fate"], sh["why"] = "may_leave_realm", MAY_LEAVE_FEWER_TITLES
        if sh["fate"] not in ("leaves_realm", "may_leave_realm") or not every:
            continue
        sh["takes_title"] = None
        sh["may_take"] = [t.get("title") for t in every]
        # (a recorded death: forecast 0-13 counties for each of three sons, and one took 16) the land inside a title
        # is a floor for the son who leaves with it, never a maximum: he also takes land outside it (LAND_OUTSIDE)
        pool = firm if sh["fate"] == "leaves_realm" else every
        lo = [None if any(_land(t)[i] is None for t in pool) else min(_land(t)[i] for t in pool) for i in (0, 1)]
        sh["land"] = {"counties_at_least": lo[0], "development_at_least": lo[1], "why": LAND_SON_WHY}
    if len(every) == 1 and n_max == 1 and shares and shares[0].get("may_take"):
        sh, t = shares[0], every[0]
        sh["takes_title"] = t
        sh["title_by"] = {"source": "the_only_title_and_heir"}
        if sh["fate"] == "leaves_realm":
            words = creation_words("created", _tier_of(ts, t))
            sh["why"] = LEAVES_ONLY_TITLE + (f" (the law is expected to create it: {words})"
                                             if t.get("created") and words else
                                             " (the law is expected to create it)" if t.get("created") else "")
        sh.pop("may_take")
    line_ids = [ln["dead_child"] for ln in open_lines]
    rows = []
    for t in every + [t for t in ts.get("not_expected") or [] if isinstance(t, dict)]:
        land = t.get("counties") if isinstance(t.get("counties"), dict) else {}
        state = ("held" if t.get("held") else "not_expected" if t.get("creation") == "not_expected"
                 else "created" if t.get("created") else "may_be_created")
        words = creation_words(state, _tier_of(ts, t)) if state != "held" and t.get("share_pct") is not None else None
        rows.append({"title": t.get("title"), "title_id": _tier_id(t), "state": state,
                     **({"share_pct": t["share_pct"]} if "share_pct" in t else {}),
                     **({"creation": words} if words else {}),
                     "counties_in_your_realm": land.get("in_your_realm"),
                     **({"development": land.get("development")} if "development" in land else {}),
                     **({"may_go_to_line_of": line_ids} if line_ids and state != "not_expected" else {})})
    if not rows:
        if shares and all(s.get("fate") == "stays_vassal" for s in shares):
            leave0 = {"heirs_leaving": 0, "titles_leaving": [], "counties": 0, "development": 0}
            fc["leaves_on_death"] = dict(leave0, bottom_line=bottom_line(leave0))
        elif shares:
            leave0 = {"heirs_leaving": [0, len(shares)], "titles_leaving": "not read: no title of your tier was found, "
                      "and the search did not cover your realm (tier_search)", "counties_at_least": None,
                      "development_at_least": None}
            fc["leaves_on_death"] = dict(leave0, bottom_line=bottom_line(leave0))
        return fc
    fc["tier_titles"] = {"titles": rows}
    l_min, l_max = min(n_min, tf), min(n_max, tf + tm)
    if not any(s.get("fate") in ("leaves_realm", "may_leave_realm") for s in shares):
        l_min = l_max = 0
    leave: dict = {"heirs_leaving": _band(l_min, l_max)}
    if l_max == 0:
        leave["titles_leaving"] = []
    elif l_min == l_max == len(every):
        leave["titles_leaving"] = [t.get("title") for t in every]
    else:
        leave["titles_leaving"] = (f"{l_min}-{l_max}" if l_min != l_max else str(l_min)) + " of " + \
            ", ".join(str(t.get("title")) for t in every)
    # (recorded deaths: forecast 19 counties / 196 development, 22 / 232 left; 11 / 95, 16 / 110 left) the land inside
    # the titles is a floor, never a maximum: a leaving heir also takes land outside his title (LAND_OUTSIDE)
    if l_max == 0:
        leave["counties"] = leave["development"] = 0
    else:
        leave["counties_at_least"] = _range_sum(firm, l_min, False, 0)
        leave["development_at_least"] = _range_sum(firm, l_min, False, 1)
        leave["why"] = LAND_LEAVING_WHY
    if line_ids:
        leave["dead_child_lines_unplaced"] = line_ids
    leave["bottom_line"] = bottom_line(leave)
    fc["leaves_on_death"] = leave
    return fc


def _words_band(v: Any) -> str:
    if isinstance(v, list):
        return f"{'?' if v[0] is None else v[0]}-{'?' if v[1] is None else v[1]}"
    return "?" if v is None else str(v)


def bottom_line(leave: dict) -> str:
    """'at least N counties / D development leave the realm on your death (titles) ...' from leaves_on_death: a floor
    inside the titles, never a maximum (LAND_OUTSIDE)."""
    heirs = leave.get("heirs_leaving")
    if heirs == 0:
        return "no title of your tier leaves the realm at your death"
    t = leave.get("titles_leaving")
    what = ", ".join(t) if isinstance(t, list) else str(t)
    c, d = leave.get("counties_at_least"), leave.get("development_at_least")
    sure = heirs[0] if isinstance(heirs, list) else heirs
    if isinstance(sure, int) and sure > 0 and isinstance(c, int):
        return (f"at least {c} counties / {'?' if d is None else d} development leave the realm on your death "
                f"({what}): your realm's land inside those titles; a leaving heir also takes land outside them, "
                "how much is not read")
    return (f"{_words_band(heirs)} heirs may leave the realm on your death ({what}), each with at least your realm's "
            "land inside his title and land outside it, how much is not read")


def takes_title_consistent(fc: Any) -> list:
    """The contradictions between each younger share's `takes_title` and the `takes` lists (empty when none): a
    HELD takes_title missing from his own non-empty takes (a held title is on the per-title map, so his takes
    would name it), and a takes list naming another son's takes_title. A created title is not on the map: only
    the second applies to it. Used by the test over every recorded forecast."""
    bad = []
    rows = [s for s in (fc or {}).get("younger_shares") or [] if isinstance(s, dict)] if isinstance(fc, dict) else []
    tt = {s.get("id"): _tier_id(s.get("takes_title")) for s in rows if isinstance(s.get("takes_title"), dict)}
    for s in rows:
        takes = s.get("takes") if isinstance(s.get("takes"), list) else None
        mine = tt.get(s.get("id"))
        if takes is None:
            continue
        t = s.get("takes_title") if isinstance(s.get("takes_title"), dict) else {}
        if (mine is not None and t.get("held") is True and takes and mine not in takes
                and t.get("title") not in takes):
            bad.append({"id": s.get("id"), "takes_title": mine, "takes": takes})
        for other, t in tt.items():
            if other != s.get("id") and t is not None and t in takes:
                bad.append({"id": s.get("id"), "takes_other_sons_title": t, "of": other})
    return bad


def apply(sv: dict, fc: dict) -> dict:
    """The succession verdict (succession_verdict.verdict) with the forecast's partition heirs in
    place of the simulation's line (a copy). Not a partition, or a refused forecast: unchanged.
    The simulation's own breaker stays under `breaker_simulation` when it names someone else."""
    if not isinstance(fc, dict) or fc.get("refused") or not fc.get("partition"):
        return sv
    out = dict(sv)
    old = sv.get("breaker")
    if fc.get("undecided"):
        out.update(outcome="undetermined", passes_intact=None, breaker=None,
                   undetermined_reason=fc["undecided"], eligible_heir_count=1)
    elif fc.get("younger_shares"):
        s = fc["younger_shares"][0]
        out.update(outcome="splits", passes_intact=False, eligible_heir_count=len(fc["takers"]),
                   breaker={"id": s["id"], "name": s.get("name"), "fate": s["fate"],
                            "takes": s.get("takes") if s.get("takes") is not None else "unread",
                            "source": "partition_forecast"})
        out.pop("undetermined_reason", None)
    else:
        if (old or {}).get("source") == "per_title_map":
            return sv          # a crown title the engine's own cache gives away: kept as read
        out.update(outcome="intact", passes_intact=True, breaker=None, eligible_heir_count=1)
        out.pop("undetermined_reason", None)
    if old and (out.get("breaker") or {}).get("id") != old.get("id"):
        out["breaker_simulation"] = {"id": old.get("id"), "name": old.get("name"),
                                     "why_not": "named from the title's line, which holds grandchildren, "
                                                "siblings and cousins who take no partition share"}
    return out


def title_fates(titles: Any, fc: dict) -> Any:
    """per_title_map's rows with splits_away from the forecast: True on a title a younger heir takes
    and leaves the realm with, False on the primary heir's, None (with `fate`) where the forecast
    cannot say (a duke's younger share may stay as a vassal; titles not assigned)."""
    if not isinstance(titles, list) or not isinstance(fc, dict) or not fc.get("partition") or fc.get("refused"):
        return titles
    owner: dict = {}
    for s in fc.get("younger_shares") or []:
        for t in s.get("takes") or []:
            owner[t] = s
    out = []
    for t in titles:
        if not isinstance(t, dict):
            out.append(t)
            continue
        r = dict(t)
        s = owner.get(t.get("title_id"))
        if fc.get("undecided"):
            r["splits_away"], r["fate"] = None, "unknown"
        elif s is not None:
            r["heir_id"], r["heir_name"] = s["id"], s.get("name")
            r["splits_away"] = (True if s["fate"] == "leaves_realm" else False if s["fate"] == "stays_vassal"
                                else None)
            r["fate"] = s["fate"]
        elif fc.get("younger_shares") and fc.get("titles_by") is None:
            r["splits_away"], r["fate"] = None, "unassigned"
        else:
            r["splits_away"] = False
        out.append(r)
    return out


# --------------------------------------------------------------------------------------------
# The levers that take a son out of the split
# --------------------------------------------------------------------------------------------

#: ask_to_take_vows_piety_cost (common/script_values/02_religion_values.txt:4323-4343):
#: medium_piety_value 100 + major_piety_value 250 for your child or one of your title's 3 first heirs
VOWS_PIETY_CHILD = 350
VOWS_SOURCE = ("take_vows_interaction (00_religious_interactions.txt:3882): your courtier, not your court "
               "chaplain, 10 or older, not married or betrothed matri/patrilineally; piety "
               "ask_to_take_vows_piety_cost (02_religion_values.txt:4323) = 100 + 250 for your child; his AI "
               "answers in 4-9 days (ai_maybe) unless you spend a strong hook; once in 10 years per son; the "
               "piety is taken at the send and given back if he refuses")
#: The son answers a vows ask (ai_maybe, VOWS_SOURCE): "allowed now" is the game letting it be sent, not his yes
VOWS_HE_DECIDES = "he decides: the game lets you send it; his AI answers in 4-9 days and may refuse"
#: disinherit_interaction cost (00_dynast_interactions.txt:176-255; 00_basic_values.txt:995-1005, 1485-1521)
DISINHERIT_SOURCE = ("disinherit_interaction (00_dynast_interactions.txt): you are the dynasty's head; price prestige "
                     "150, +750 if he is landed, +150 if landless and heir of any title (any_heir_title: under "
                     "partition a younger son is heir of the titles he takes); renown 75, +150 landed, +75 landless "
                     "heir, x the era factor; renown is paid from the dynasty's SPENDABLE renown, not the total its "
                     "level counts. game_check is the game's own price and verdict for that son")
#: scale_dynasty_prestige_by_era for an early medieval culture (00_basic_values.txt:1505-1521); the era is not read
ERA_FACTOR_EARLY = 2


def _without(fc_inputs: dict, cid: int, trait: str) -> dict:
    kids = [dict(c, traits=list(c.get("traits") or []) + [{"name": trait}]) if c.get("id") == cid else c
            for c in fc_inputs["children"]]
    try:
        f = forecast(**{**fc_inputs, "children": kids})
    except ForecastInputError as e:
        return {"refused": str(e)}
    return {"takers": f.get("takers"), "intact": f.get("intact"),
            "leaves_realm": [s["id"] for s in f.get("younger_shares") or [] if s["fate"] == "leaves_realm"]}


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
                          "culture line, Mystical Ancestors, pass or fail); the others: your dynasty's renown at "
                          "least 150 unless he is a bastard, no strong hook of his on you, he is not your diarch")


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


def _game_check(chk: Any, held: dict) -> Optional[dict]:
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


def lever_rows(fc: dict, fc_inputs: dict, *, ruler: dict, dynasty: Any, children: list,
               checks: Optional[dict] = None, title_heirs: Optional[set] = None) -> Optional[dict]:
    """{vows: [...], disinherit: [...]}: for each younger heir of a split, the price against what is
    held, whether the game allows it now, the ready call, and the forecast after. None when nothing
    splits.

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
    head = dyn.get("head_character_id")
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
                   "interaction": "take_vows_interaction", "target_id": s["id"]}}},
               "after": _without(fc_inputs, s["id"], "devoted")}
        gc = _game_check(checks.get(("take_vows_interaction", s["id"])), held)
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
        dwhy = []
        if head is not None and head != rid:
            dwhy.append(f"you are not your dynasty's head ({head} is): only the head can disinherit")
        if head is None:
            dwhy.append("the dynasty's head was not read")
        if c.get("dynasty_id") is not None and ruler.get("dynasty_id") is not None and c["dynasty_id"] != ruler["dynasty_id"]:
            dwhy.append("he is not of your dynasty")
        if renown is not None and renown < r_price:
            dwhy.append(f"spendable renown {int(renown)} < {r_price}")
        if isinstance(prestige, (int, float)) and prestige < p_price:
            dwhy.append(f"prestige {int(prestige)} < {p_price}")
        row = {"son_id": s["id"], "name": s.get("name"),
               "price": {"prestige": p_price, "renown": r_price,
                         "era_factor": f"{e} (early medieval; the era is not read)"},
               "you_hold": {"prestige": prestige, "renown_spendable": renown},
               "allowed_now": (False if dwhy else True if head == rid and renown is not None else None),
               "why_not": dwhy or (None if renown is not None else ["the dynasty's spendable renown was not read"]),
               "call": {"tool": "do", "args": {"intent": "interact", "args": {
                   "interaction": "disinherit_interaction", "target_id": s["id"]}}},
               "after": _without(fc_inputs, s["id"], "disinherited")}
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
    return {"vows": vows, "disinherit": dis, "vows_rule": VOWS_SOURCE, "disinherit_rule": DISINHERIT_SOURCE}
