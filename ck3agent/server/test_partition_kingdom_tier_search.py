"""A king's younger son and the kingdom confederate partition creates for him, from a recorded game.

The record (fixtures/sardinia_partition_at_a_queens_death.json, verbatim excerpts of the game's trajectory):
  * succession_plan, 1098.09.30: Queen Matilda (38187), confederate partition; Robert 41363 `stays_vassal`, takes
    c_cagliari, c_gallura, c_logudoro, "the law creates only a duchy whose counties your realm holds more than half of";
  * observe on the turn of her death, 1109.02.21: breaker Robert `stays_vassal`, takes [2100, 2329];
  * the next turn's news: c_cagliari "left_realm", holder 41363; the realm 17 -> 12 counties, development 226 -> 171.
The game created k_sardinia (8 counties, 5 of them in her realm: the bar is 5) and Robert left the realm with it.

The hazard: a search that takes as the titles of the tier the law could create only the primary title's de jure
siblings, and only for a duke, gives a queen's list as her held kingdoms beyond k_sicily: none, so `tier_shares == []`
and partition_forecast.forecast() gives every younger son `stays_vassal` with the duchy text. k_sardinia is e_italy's,
k_sicily e_byzantium's: not even a sibling.

The bridge replies below are the recorded facts in the bridge's shapes (the run records tool replies, not bridge
reads); the de jure tree is the game's own file, its ids checked against the 14 ids the run recorded (_provenance).
No game.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import partition_forecast as PF  # noqa: E402
import redesign as R  # noqa: E402
from test_ireland_walk_replies import Gw  # noqa: E402

REC = json.loads((HERE / "fixtures" / "sardinia_partition_at_a_queens_death.json").read_text())
MATILDA, RANULF, ROBERT, DAUGHTER = 38187, 65534, 41363, 53753
DJ = REC["dejure"]
SARDINIA_COUNTIES = sorted(DJ["d_sardinia"]["counties"].values())
LAWS = REC["succession_plan_1098_09_30"]["levers.succession_laws"]


def run(c):
    return asyncio.run(c)


def _sim():
    """query_succession_simulation as the recorded replies name it on the death turn: the primary heir keeps k_sicily
    (and d_apulia, c_apulia, his 1098 keeps_titles), Robert takes the titles observe named (2100, 2329)."""
    keeps = REC["succession_plan_1098_09_30"]["primary_heir"]["keeps_titles"]
    takes = REC["observe_1109_02_21"]["succession"]["breaker"]["takes"]
    keys = {2100: "c_palermo", 2329: "c_cagliari"}
    return {"primary_title_id": DJ["k_sicily"]["title_id"], "partition_heir_basis": "children",
            "heirs": [{"character_id": RANULF, "titles": [{"title_id": t["title_id"], "tier": t["tier"],
                                                           "key": t["key"]} for t in keeps]},
                      {"character_id": ROBERT, "titles": [{"title_id": t, "tier": 2, "key": keys[t]} for t in takes]}]}


def _gw(*, sardinia_in_realm=5, realm_total=None, sicily_in_realm=None):
    """The bridge's replies for the death turn. realm_total defaults to the recorded 17 (metrics_step_159)."""
    realm_total = REC["metrics_step_159"]["realm_counties"] if realm_total is None else realm_total
    sicily_in_realm = (REC["metrics_step_159"]["realm_counties"] - 5) if sicily_in_realm is None else sicily_in_realm
    parent = {2140: 2139, 2139: 2098, 2100: 2099, 2099: 2098, 2329: 2328, 2328: 2317}
    keys = {2098: "k_sicily", 2099: "d_sicily", 2100: "c_palermo", 2139: "d_apulia", 2140: "c_apulia",
            2317: "k_sardinia", 2328: "d_sardinia", 2329: "c_cagliari"}

    def hier(p):
        tid = p.get("title_id")
        if tid not in keys:
            return {"error": "title_not_found"}
        # the bridge's title row (emit_title_info): de_jure_parent_id only when the title has a de jure parent here
        if tid in parent:
            return {"title": {"key": keys[tid], "tier": R.title_tier_of_key(keys[tid]),
                              "holder_id": MATILDA if tid != 2317 else 0, "de_jure_parent_id": parent[tid]}}
        # k_sicily (its e_byzantium not read here) and k_sardinia, uncreated before her death (the map read "0/8")
        return {"title": {"key": keys[tid], "tier": R.title_tier_of_key(keys[tid]),
                          "holder_id": 0 if tid == 2317 else MATILDA}}

    def prog(p):
        tid = p.get("title_id")
        if tid == 2098:
            return {"held": sicily_in_realm, "total": DJ["k_sicily"]["counties"]}
        if tid == 2317:
            out = {"held": sardinia_in_realm, "total": DJ["k_sardinia"]["counties"]}
            if p.get("verbose"):
                mine = SARDINIA_COUNTIES[:sardinia_in_realm]
                out["counties"] = [{"county_id": c, "you_control": c in mine}
                                   for c in SARDINIA_COUNTIES + sorted(DJ["d_corsica"]["counties"].values())]
            return out
        return {"error": "title_key_not_found"}

    people = {RANULF: {"id": RANULF, "name": "Ranulf", "alive": True, "is_female": False, "traits": []},
              ROBERT: {"id": ROBERT, "name": "Robert", "alive": True, "is_female": False, "traits": []},
              DAUGHTER: {"id": DAUGHTER, "alive": True, "is_female": True, "traits": []}}
    return Gw({"query_title_hierarchy": hier, "query_dejure_progress": prog,
               "query_realm": {"realm_total_counties": realm_total},
               "query_character": lambda p: people.get(p.get("character_id"), {})})


def _forecast(gw):
    ruler = {"id": MATILDA, "ruler_tier": 4, "children": [RANULF, ROBERT, DAUGHTER]}
    sv = {"primary": {"id": RANULF}}
    fc, _rows = run(R.partition_forecast_for(gw, ruler, list(LAWS), sv, _sim()))
    return fc


def _robert(fc):
    return next(s for s in fc["younger_shares"] if s["id"] == ROBERT)


# ── the record ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_0_the_record_said_stays_with_the_duchy_text_and_he_left():
    rec = REC["succession_plan_1098_09_30"]["partition_forecast"]["younger_shares"][0]
    assert rec["id"] == ROBERT and rec["fate"] == "stays_vassal" and "only a duchy" in rec["why"]
    assert REC["observe_1109_02_21"]["succession"]["breaker"]["fate"] == "stays_vassal"
    lost = REC["news_1109_08_20"]["titles_lost"][0]
    assert lost["holder_id"] == ROBERT and lost["key"] == "c_cagliari" and "outside your realm" in lost["left_realm"]
    # the text now names both tiers it covers and the search behind it
    assert PF.STAYS_BELOW_TIER != rec["why"] and "only a duchy" not in PF.STAYS_BELOW_TIER


# ── the fix ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_1_RED_the_queens_younger_son_leaves_with_the_kingdom_the_law_creates():
    """Red on the earlier tree (stays_vassal): k_sardinia, 5 of its 8 counties in the realm, is created for him."""
    fc = _forecast(_gw())
    r = _robert(fc)
    assert r["fate"] == "leaves_realm", r
    tt = r["takes_title"]
    assert tt["title"] == "k_sardinia" and tt["created"] is True
    assert tt["counties"]["in_your_realm"] == 5 and tt["counties"]["of"] == 8
    assert tt["counties"]["county_ids"] == SARDINIA_COUNTIES
    # the recorded run read no per-county development: said unread, never 0
    assert tt["counties"]["development"] is None and tt["counties"]["development_unread"] == 5
    ts = fc["tier_search"]
    assert ts["complete"] is True and ts["realm_counties"] == 17 and ts["realm_counties_covered"] == 17
    assert {c["title"] for c in ts["checked"]} == {"k_sicily", "k_sardinia"}


def test_1_RED_the_verdict_and_the_brief_name_the_kingdom():
    fc = _forecast(_gw())
    sv = PF.apply({"primary": {"id": RANULF}}, fc)
    assert sv["outcome"] == "splits" and sv["breaker"]["id"] == ROBERT and sv["breaker"]["fate"] == "leaves_realm"
    brief = R._forecast_brief(fc)
    assert brief["leaves_realm"] == [ROBERT]
    (lw,) = brief["leaves_with"]
    assert lw["takes"] == "k_sardinia" and lw["created_by_the_law"] is True and lw["counties"]["of"] == 8


def test_2_RED_a_search_that_misses_part_of_the_realm_is_not_stays():
    """The realm holds counties under a kingdom the climb never reached (a vassal's land under a duchy she does not
    hold): no kingdom found the law would create (k_sardinia 2 of 8, 25%, not expected), and the forecast says he may
    leave. (At 4 of 8, 50%, the partition creation share expects k_sardinia created: test_3.)"""
    fc = _forecast(_gw(sardinia_in_realm=2, realm_total=24))
    r = _robert(fc)
    assert r["fate"] == "may_leave_realm" and r["why"] == PF.MAY_LEAVE_UNSEARCHED
    ts = fc["tier_search"]
    assert ts["complete"] is False and "10 of your realm's 24 counties" in ts["not_covered"]  # 24 - (12 + 2)
    assert R._forecast_brief(fc)["tier_search"]["complete"] is False


def test_2_RED_an_unread_realm_count_is_not_stays():
    fc = _forecast(_gw(sardinia_in_realm=2, realm_total=0))
    assert _robert(fc)["fate"] == "may_leave_realm" and fc["tier_search"]["complete"] is None
    assert any("realm_total_counties" in u for u in fc["tier_search"]["unread"])


def test_3_a_covered_realm_with_a_kingdom_at_half_its_counties_leaves_with_it():
    """The whole realm searched, k_sardinia 4 of 8. Recorded deaths had the law create kingdoms at 35% of their
    counties (test_partition_deaths_1079), so at 50% it is expected created: the one title and the one younger son."""
    fc = _forecast(_gw(sardinia_in_realm=4, realm_total=16))
    r = _robert(fc)
    assert r["fate"] == "leaves_realm" and r["why"].startswith(PF.LEAVES_ONLY_TITLE)
    assert "may_be_created" not in fc["tier_search"]
    tt = r["takes_title"]
    assert tt["title"] == "k_sardinia" and tt["created"] is True and tt["share_pct"] == 50
    assert tt["counties"] == {"in_your_realm": 4, "of": 8, "county_ids": SARDINIA_COUNTIES[:4],
                              "development": None, "development_unread": 4}
    assert r["title_by"] == {"source": "the_only_title_and_heir"} and r["takes"] == [2100, 2329]   # ids, as read


def test_3_a_covered_realm_with_a_kingdom_under_the_creation_share_stays():
    """k_sardinia 2 of 8 (25%), the realm searched whole: not expected created, still listed with its share; he
    stays."""
    fc = _forecast(_gw(sardinia_in_realm=2, realm_total=14))
    r = _robert(fc)
    assert fc["tier_search"]["complete"] is True and r["fate"] == "stays_vassal"
    (ne,) = fc["tier_search"]["not_expected"]
    assert ne["title"] == "k_sardinia" and ne["share_pct"] == 25
    assert fc["leaves_on_death"]["bottom_line"] == "no title of your tier leaves the realm at your death"


def test_3_CONTROL_a_covered_realm_with_no_unheld_title_holding_its_counties_stays():
    """Non-discriminating control (green on both trees): the whole realm searched, no county of it under an unheld
    title of the tier: he takes counties below the tier and stays."""
    fc = _forecast(_gw(sardinia_in_realm=0, realm_total=12))
    r = _robert(fc)
    assert fc["tier_search"]["complete"] is True and "may_be_created" not in fc["tier_search"]
    assert r["fate"] == "stays_vassal" and r["why"] == PF.STAYS_BELOW_TIER


def test_3_the_covered_search_is_stated():
    fc = _forecast(_gw(sardinia_in_realm=4, realm_total=16))
    assert fc["tier_search"]["complete"] is True and fc["tier_search"]["realm_counties_covered"] == 16


def test_3_CONTROL_the_pure_forecast_keeps_its_contract_without_a_search():
    """forecast() called with a tier_shares list and no search record: the caller asserts the list is whole."""
    kids = [{"id": RANULF, "alive": True, "is_female": False}, {"id": ROBERT, "alive": True, "is_female": False}]
    f = PF.forecast(ruler_tier=4, succession_law=PF.CONFEDERATE, gender_law="male_preference_law",
                    primary_heir_id=RANULF, children=kids, held_counties=3, tier_shares=[])
    assert f["younger_shares"][0]["fate"] == "stays_vassal" and "tier_search" not in f
