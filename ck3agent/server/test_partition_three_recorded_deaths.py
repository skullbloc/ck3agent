"""Three kings under confederate partition watched to their deaths in a recorded game: the forecast before, the game after.

The record (fixtures/three_kings_partition_deaths.json; its `_provenance` says what each part is):
  * Iziaslav of Ruthenia (31269), d. 1076-77. Last forecast: Mstislav `leaves_realm` with k_white_rus, Sviatopolk
    `may_leave_realm`; the search reached 23 of his 39 counties (in 1066: 15 of 31). After: Mstislav independent king of
    k_galicia-volhynia (19 counties), Sviatopolk independent with k_white_rus. k_galicia-volhynia was never checked:
    in 1066 all 11 of its counties were his vassals' (the census of his realm, `cover_1066`), the title unheld.
  * Somesvara of Karnata (28053), d. 1074.09.16. Last forecast (1074.07.10): Jayasimha `leaves_realm` with k_telingana
    (6 of 7 counties); k_maharastra 6 of 17, under the bar, not listed. After: the title histories read BOTH kingdoms
    "created" by Somesvara on the day of his death; the primary heir holds k_telingana, Jayasimha k_maharastra with
    c_kondana, c_ashmaka and c_naldurg. The per-title heir read of 1074.07.10 had put c_kondana with Jayasimha.
  * Haraldr of Norway (29767), d. 1083. Every forecast: the search missed 2 counties (c_sutherland, c_caithness, under
    k_scotland, held by another king). After: intact, as the last forecast said.

The bridge replies below are the recorded rows in the bridge's shapes: query titles rows as query_title_hierarchy (a
county's own row from its duchy's sub_titles; an empire's from its kingdoms' de_jure_parent_id), query realm rows as
query_realm's elements (the batched character_ids form returns the same rows in a `realms` list), query development
rows as query_development_growth. query_dejure_progress for the 1066 reads is counted from those rows (the de jure
counties of the title, and the counties the realm's holders hold); where the run read it too, the counts agree
(test_0). For the 1074 Karnata read, it is the forecast's own recorded `checked` rows. No game.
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

REC = json.loads((HERE / "fixtures" / "three_kings_partition_deaths.json").read_text())
T = {int(k): v for k, v in REC["titles_1066"].items()}
REALM = {int(k): v for k, v in REC["realm_1066"].items()}
DEV = {int(k): v for k, v in REC["development_1066"].items()}
CHARS = {int(k): v for k, v in REC["characters_1066"].items()}
LAWS = ["confederate_partition_succession_law", "male_preference_law"]
IZIASLAV, MSTISLAV, SVIATOPOLK, YAROPOLK = 31269, 36181, 36922, 35350
SOMESVARA, SOMESVARA_JR, JAYASIMHA = 28053, 31443, 32314
HARALDR, MAGNUS, OLAFR = 29767, 36360, 36813
K_GALICIA, K_WHITE_RUS, K_MAHARASTRA, K_TELINGANA, K_SCOTLAND = 3389, 3661, 11274, 11531, 351
C_KONDANA = 11324


def run(c):
    return asyncio.run(c)


# ── the recorded rows as the bridge's replies ───────────────────────────────────────────────────────────────────────

def _county_rows() -> dict:
    """A county's own row, from the duchy row that lists it (its de jure parent is that duchy)."""
    out = {}
    for d in T.values():
        if d.get("tier") != 3:
            continue
        for c in d.get("sub_titles") or []:
            if c.get("tier") == 2:
                out[c["title_id"]] = {"title_id": c["title_id"], "key": c["key"], "tier": 2,
                                      "holder_id": c.get("holder_id"), "de_jure_parent_id": d["title_id"]}
    return out


COUNTY = _county_rows()


def dejure_counties(tid: int) -> list:
    t = T[tid]
    if t.get("tier") == 3:
        return [c["title_id"] for c in t["sub_titles"] if c.get("tier") == 2]
    return [c for d in t.get("sub_titles") or [] if d.get("tier") == 3 for c in dejure_counties(d["title_id"])]


def realm_members(ruler: int) -> list:
    seen = [ruler]
    for m in seen:
        seen += [v["id"] for v in REALM[m]["vassals"] if v["id"] not in seen]
    return seen


def realm_counties(ruler: int) -> set:
    return {c["title_id"] for m in realm_members(ruler) for c in DEV.get(m, [])}


def hier(p):
    """query_title_hierarchy: the recorded title row as the bridge writes it, `holder_id` inside `title` (and inside
    each sub_titles row) and only for a held title (emit_title_info)."""
    tid = p.get("title_id")
    if tid in T:
        return {"title": dict(T[tid])}
    if tid in COUNTY:
        return {"title": COUNTY[tid]}
    kids = [k for k in T.values() if k.get("tier") == 4 and k.get("de_jure_parent_id") == tid]
    if kids:   # an empire: its kingdoms, the rows that name it as their de jure parent
        return {"title": {"title_id": tid, "tier": 5, "sub_titles": [
            {"title_id": k["title_id"], "key": k["key"], "tier": 4, **({"holder_id": k["holder_id"]}
                                                                         if k.get("holder_id") else {})} for k in kids]}}
    return {"error": "title_not_found"}


def gw_1066(ruler: int) -> Gw:
    mine = realm_counties(ruler)

    def prog(p):
        tid = p.get("title_id")
        if tid not in T or T[tid].get("tier") not in (3, 4):
            return {"error": "title_key_not_found"}
        cs = dejure_counties(tid)
        out = {"held": sum(1 for c in cs if c in mine), "total": len(cs)}
        if p.get("verbose"):
            out["counties"] = [{"county_id": c, "you_control": c in mine} for c in cs]
        return out

    def realm(p):
        if "character_ids" in p:
            return {"realms": [REALM[c] for c in p["character_ids"]]}
        return REALM[p.get("character_id")]

    def dev(p):
        if p.get("title_id"):
            return {}          # the per-county read was not recorded: unread, never 0
        return {"character_id": p.get("character_id"), "counties": DEV.get(p.get("character_id"), [])}

    def char(p):
        cid = p.get("character_id")
        if cid in CHARS:
            return CHARS[cid]
        # a daughter the recorded forecast excluded under male preference: her row is that fact
        return {"id": cid, "alive": True, "is_female": True, "traits": []}

    return Gw({"query_title_hierarchy": hier, "query_dejure_progress": prog, "query_realm": realm,
               "query_development_growth": dev, "query_character": char})


def sim_and_map(sp: dict) -> tuple:
    """query_succession_simulation as the recorded per-title map shares the titles (no partition basis: the map's
    per-title heir decides), and the map's rows."""
    rows = sp["per_title_map_titles"]
    prim = next(t["title_id"] for t in sp["primary_heir"]["keeps_titles"] if t["tier"] == 4)
    heirs: dict = {}
    for t in rows:
        heirs.setdefault(t["heir_id"], []).append({"title_id": t["title_id"], "tier": t["tier"], "key": t["key"]})
    sim = {"primary_title_id": prim, "heirs": [{"character_id": h, "titles": ts} for h, ts in heirs.items()]}
    return sim, rows


def forecast_1066(ruler: int):
    sp = REC["succession_plan_1066"][str(ruler)]
    sim, rows = sim_and_map(sp)
    gw = gw_1066(ruler)
    sect = dict(CHARS[ruler], id=ruler, ruler_tier=4)
    fc, _kids = run(R.partition_forecast_for(gw, sect, LAWS, {"primary": {"id": sp["primary_heir"]["id"]}}, sim,
                                             map_titles=rows))
    return fc, gw


SP74 = REC["succession_plan_28053_1074_07_10"]


def gw_karnata_1074() -> Gw:
    checked = {r["title_id"]: r for r in SP74["partition_forecast"]["tier_search"]["checked"]}
    tel = SP74["partition_forecast"]["younger_shares"][0]["takes_title"]
    assert tel["title"] == "k_telingana"

    def prog(p):
        r = checked.get(p.get("title_id"))
        if r is None:
            return {"error": "title_key_not_found"}
        out = {"held": r["in_your_realm"], "total": r["of"]}
        if p.get("verbose") and r["title_id"] == K_TELINGANA:
            # the counties the reply named in the realm; k_telingana's 7th (c_mahur) outside it
            out["counties"] = [{"county_id": c, "you_control": c in tel["counties"]["county_ids"]}
                               for c in dejure_counties(K_TELINGANA)]
        return out

    kids = {SOMESVARA_JR: {"id": SOMESVARA_JR, "alive": True, "is_female": False, "name": "Somesvara"},
            JAYASIMHA: {"id": JAYASIMHA, "alive": True, "is_female": False, "name": "Jayasimha"},
            31918: {"id": 31918, "alive": False, "is_female": False}, 32765: {"id": 32765, "alive": False,
                                                                                "is_female": False}}
    return Gw({"query_title_hierarchy": hier, "query_dejure_progress": prog,
               "query_realm": {"realm_total_counties": SP74["partition_forecast"]["tier_search"]["realm_counties"]},
               "query_character": lambda p: kids.get(p.get("character_id"), {})})


def forecast_karnata_1074():
    sim, rows = sim_and_map(SP74)
    sect = {"id": SOMESVARA, "ruler_tier": 4, "children": [SOMESVARA_JR, 31918, JAYASIMHA, 32765]}
    fc, _ = run(R.partition_forecast_for(gw_karnata_1074(), sect, LAWS, {"primary": {"id": SOMESVARA_JR}}, sim,
                                         map_titles=rows))
    return fc


def _son(fc, sid):
    return next(s for s in fc["younger_shares"] if s["id"] == sid)


# ── the record ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_0_the_record():
    d = REC["deaths"]
    # Iziaslav: the forecast's k_white_rus went to the other son, and Mstislav left with a kingdom never checked
    iz = d[str(IZIASLAV)]
    assert iz["forecast"]["younger"][0]["takes_title"] == "k_white_rus"
    assert iz["forecast"]["tier_search"]["complete"] is False
    now = {s["id"]: s for s in iz["sons_now"]}
    assert now[MSTISLAV]["primary_title"] == "k_galicia-volhynia" and now[MSTISLAV]["liege_id"] == 0
    assert now[SVIATOPOLK]["primary_title"] == "k_white_rus" and now[SVIATOPOLK]["liege_id"] == 0
    rec66 = REC["succession_plan_1066"][str(IZIASLAV)]["partition_forecast"]["tier_search"]
    assert K_GALICIA not in {r["title_id"] for r in rec66["checked"]} and rec66["realm_counties_covered"] == 15
    # Somesvara: k_telingana forecast for Jayasimha; both kingdoms created at the death, the other way round
    so = d[str(SOMESVARA)]
    assert so["forecast"]["younger"][0]["takes_title"] == "k_telingana"
    assert {s["id"]: s["primary_title"] for s in so["sons_now"]} == {SOMESVARA_JR: "k_karnata",
                                                                     JAYASIMHA: "k_maharastra"}
    assert so["forecast_titles_now"] == [{"title": "k_telingana", "holder_id": SOMESVARA_JR,
                                          "holder_name": "Somesvara"}]
    for k in ("11274", "11531"):
        created = [e for e in REC["title_history_after"][k]["entries"] if e["event_type"] == "created"]
        assert created == [{"date": "1074.09.16", "daycount": 53214432, "event_type": "created", "event_type_raw": 7,
                            "char_id": SOMESVARA, "char_name": "Somesvara"}]
    # k_maharastra read 6 of 17 two months before; the realm did not change: 25 counties then, 22 + 3 after
    checked = {r["title"]: r for r in SP74["partition_forecast"]["tier_search"]["checked"]}
    assert (checked["k_maharastra"]["in_your_realm"], checked["k_maharastra"]["of"]) == (6, 17)
    assert sum(r["in_your_realm"] for r in checked.values()) == 25 == SP74["partition_forecast"]["tier_search"][
        "realm_counties"]
    assert sum(s["realm_total_counties"] for s in so["sons_now"]) == 25
    assert R.dejure_need(17, 4) == 9           # the bar it was under
    # the per-title heir read of that day put c_kondana with Jayasimha, and he holds it after
    assert {"title_id": C_KONDANA, "heir_id": JAYASIMHA} == {k: next(t for t in SP74["per_title_map_titles"]
                                                                      if t["title_id"] == C_KONDANA)[k]
                                                             for k in ("title_id", "heir_id")}
    assert "('c_kondana', 11)" in REC["son_counties_after"][0] and REC["son_counties_after"][0].startswith("SON 32314")
    # the zero-county title listed as checked
    assert {"title": "k_bene_israel", "title_id": 11273, "in_your_realm": 0, "of": 0} in SP74["partition_forecast"][
        "tier_search"]["checked"]
    # Haraldr: 2 counties never covered; the last forecast intact, and intact it was
    ha = d[str(HARALDR)]
    assert ha["forecast"]["tier_search"]["complete"] is False and ha["forecast"]["younger"] == []
    assert [s["primary_title"] for s in ha["sons_now"]] == ["k_norway"]


def test_0_the_derived_counts_agree_with_the_recorded_reads():
    """The 1066 progress counts here are counted from the recorded rows; where the run's own forecast read the same
    title, the two agree (and the census totals equal the realm's own count)."""
    for ruler in (IZIASLAV, HARALDR):
        mine = realm_counties(ruler)
        assert len(mine) == REALM[ruler]["realm_total_counties"]
        for r in REC["succession_plan_1066"][str(ruler)]["partition_forecast"]["tier_search"]["checked"]:
            cs = dejure_counties(r["title_id"])
            assert (sum(1 for c in cs if c in mine), len(cs)) == (r["in_your_realm"], r["of"]), r


# ── 1: the search climbs from every county of the realm ─────────────────────────────────────────────────────────────

def test_1_RED_iziaslav_the_kingdom_under_his_vassals_land_is_found_and_created():
    """Red on the earlier tree: the climb from his own titles reached 15 of 31 counties and never k_galicia-volhynia."""
    fc, _gw = forecast_1066(IZIASLAV)
    ts = fc["tier_search"]
    assert ts["complete"] is True and ts["realm_counties"] == 31 and ts["realm_counties_covered"] == 31
    assert ts["census_counties"] == 31
    got = {r["title"]: (r["in_your_realm"], r["of"]) for r in ts["checked"]}
    assert got["k_galicia-volhynia"] == (11, 11)
    rows = {r["title"]: r for r in fc["tier_titles"]["titles"]}
    assert rows["k_galicia-volhynia"]["state"] == "created" and rows["k_galicia-volhynia"]["counties_in_your_realm"] == 11
    # the census gave each county's development: no per-county read, none unread
    g = next(t for t in R_shares(fc) if t["title"] == "k_galicia-volhynia")
    assert g["counties"]["development"] == sum(c["development"] for m in realm_members(IZIASLAV)
                                               for c in DEV.get(m, []) if c["title_id"] in
                                               set(dejure_counties(K_GALICIA)))
    assert "development_unread" not in g["counties"]


def R_shares(fc):
    return [t for t in (fc.get("_inputs") or {}).get("tier_shares") or []]


def test_1_RED_iziaslav_both_titles_his_sons_left_with_are_in_the_forecast():
    """After his death Mstislav held k_galicia-volhynia and Sviatopolk k_white_rus: both are titles the forecast lists,
    and both younger sons leave (k_white_rus, 6 of 17, is at the partition creation share)."""
    fc, _gw = forecast_1066(IZIASLAV)
    titles = {r["title"] for r in fc["tier_titles"]["titles"]}
    after = {s["primary_title"] for s in REC["deaths"][str(IZIASLAV)]["sons_now"] if s["id"] != YAROPOLK}
    assert after <= titles, (after, titles)
    assert _son(fc, MSTISLAV)["fate"] == "leaves_realm"
    assert _son(fc, SVIATOPOLK)["fate"] == "leaves_realm"
    assert fc["leaves_on_death"]["titles_leaving"] == ["k_galicia-volhynia", "k_white_rus"]


def test_1_RED_haraldr_the_two_scottish_counties_are_covered():
    """Red on the earlier tree (complete False, 22 of 24): k_scotland is checked, held by another king, so not a title
    the law creates; the search is whole."""
    fc, _gw = forecast_1066(HARALDR)
    ts = fc["tier_search"]
    assert ts["complete"] is True and ts["realm_counties_covered"] == 24 == ts["realm_counties"]
    assert {"title": "k_scotland", "title_id": K_SCOTLAND, "in_your_realm": 2, "of": 26} in ts["checked"]
    assert "may_be_created" not in ts and not fc.get("tier_titles")
    # the whole realm searched and no unheld title of his tier holds any of it: his younger son stays
    assert _son(fc, OLAFR)["fate"] == "stays_vassal"


def test_1_CONTROL_the_census_is_taken_only_when_the_climb_leaves_counties_out():
    """Karnata 1074: the climb from his titles covered all 25 counties; no census read is made."""
    gw = gw_karnata_1074()
    sim, rows = sim_and_map(SP74)
    run(R.partition_forecast_for(gw, {"id": SOMESVARA, "ruler_tier": 4,
                                      "children": [SOMESVARA_JR, 31918, JAYASIMHA, 32765]},
                                 LAWS, {"primary": {"id": SOMESVARA_JR}}, sim, map_titles=rows))
    assert not any("character_ids" in p for a, p in gw.reads if a == "query_realm")


def test_1_the_reads_are_bounded():
    """The reads one forecast makes for a realm that needs the census (26 characters in 4 levels, 14 of them holding
    counties, 31 counties): 64, issued in 14 batches (the earlier code: 19 reads one by one, 16 round trips)."""
    _fc, gw = forecast_1066(IZIASLAV)
    by: dict = {}
    for a, _p in gw.reads:
        by[a] = by.get(a, 0) + 1
    holders = sum(1 for m in realm_members(IZIASLAV) if REALM[m].get("domain_size"))
    assert by["query_development_growth"] == holders == 14, by
    assert by["query_realm"] == 1 + 4, by          # his own count, then one batched read per level of the tree
    assert sum(by.values()) <= 70, by


# ── 2: a title under the decision bar is one the law may create ─────────────────────────────────────────────────────

def test_2_RED_karnata_k_maharastra_under_the_bar_is_in_the_forecast():
    """Red on the earlier tree: k_maharastra, 6 of 17 (under the decision bar, 9), was silently left out; the game
    created it. At 35% it is at the partition creation share: `created`, likely."""
    fc = forecast_karnata_1074()
    created = {t["title"]: t for t in R_shares(fc) if t.get("created")}
    m = created["k_maharastra"]
    assert m["counties"]["in_your_realm"] == 6 and m["counties"]["of"] == 17 and m["share_pct"] == 35.3
    assert m["creation"] == "created" and "k_maharastra" not in {t["title"] for t in
                                                                 fc["tier_search"].get("may_be_created") or []}
    rows = {r["title"]: r for r in fc["tier_titles"]["titles"]}
    assert rows["k_maharastra"]["creation"] == PF.CREATION_LIKELY


# ── 3: which son gets which title ──────────────────────────────────────────────────────────────────────────────────

def test_3_RED_karnata_no_son_is_named_a_title_by_the_per_title_heir():
    """Red on the earlier tree (k_telingana by list order), and on the next one (k_maharastra by the per-title heir's
    county c_kondana: right at this death, wrong at the next recorded one, test_partition_deaths_1079). Two
    kingdoms, the younger son and two dead sons' lines this read does not place: he may leave, with either; the
    realm loses one or two of them. After: he left with k_maharastra and 3 counties (the primary heir kept the rest,
    as LAND_LEAVING_WHY says)."""
    fc = forecast_karnata_1074()
    j = _son(fc, JAYASIMHA)
    assert j["fate"] == "may_leave_realm" and j["takes_title"] is None and "title_by" not in j
    assert j["may_take"] == ["k_maharastra", "k_telingana"] and j["takes"] == [C_KONDANA]
    assert {ln["dead_child"]: ln["state"] for ln in fc["dead_child_lines"]} == {31918: "unread", 32765: "unread"}
    leave = fc["leaves_on_death"]
    assert leave["heirs_leaving"] == [1, 2] and leave["counties_at_least"] == 6
    after = {s["id"]: s for s in REC["deaths"][str(SOMESVARA)]["sons_now"]}
    assert after[JAYASIMHA]["primary_title"] in j["may_take"] and after[JAYASIMHA]["realm_total_counties"] == 3


def test_3_RED_iziaslav_no_title_is_asserted_for_a_son_the_game_does_not_place():
    """Both younger sons' per-title heir counties lie in k_ruthenia, the primary heir's: no title of the tier is
    attributable to either (the list order named the wrong one at the death); the set and the land are given, and the
    realm-level total."""
    fc, _gw = forecast_1066(IZIASLAV)
    for sid in (MSTISLAV, SVIATOPOLK):
        s = _son(fc, sid)
        assert s["takes_title"] is None and "k_galicia-volhynia" in s["may_take"], s
        assert s["why"] == PF.LEAVES_ENOUGH_TITLES and s["land"]["counties_at_least"] == 6
    leave = fc["leaves_on_death"]
    assert leave["heirs_leaving"] == 2 and leave["counties_at_least"] == 11 + 6       # galicia 11, white_rus 6
    brief = R._forecast_brief(fc)
    assert brief["leaves_with"][0]["takes"] == [3499, 3515] and "k_galicia-volhynia" in brief["leaves_with"][0][
        "may_take"]
    assert brief["bottom_line"] == leave["bottom_line"]


# ── 4 and the levers ───────────────────────────────────────────────────────────────────────────────────────────────

def test_4_RED_a_title_with_no_county_is_not_listed_as_checked():
    fc = forecast_karnata_1074()
    assert "k_bene_israel" not in {r["title"] for r in fc["tier_search"]["checked"]}
    assert all(r["of"] > 0 for r in fc["tier_search"]["checked"])


def test_5_RED_a_son_who_may_leave_gets_the_rows_that_keep_him():
    fc = forecast_karnata_1074()
    rows = {"disinherit": [{"son_id": JAYASIMHA, "allowed_now": False, "price": {"prestige": 300}}],
            "vows": [{"son_id": JAYASIMHA, "allowed_now": True, "price": {"piety": 350}}]}
    ps = {r["son_id"]: r for r in R.prevent_split_rows(fc, rows)}
    assert ps[JAYASIMHA]["fate"] == "may_leave_realm" and ps[JAYASIMHA]["why"] == R.PREVENT_SPLIT_WHY_MAY
    assert ps[JAYASIMHA]["vows"]["allowed_now"] is True
    fc, _gw = forecast_1066(IZIASLAV)
    ps = {r["son_id"]: r for r in R.prevent_split_rows(fc, {"disinherit": [], "vows": []})}
    assert ps[MSTISLAV]["fate"] == "leaves_realm" and ps[MSTISLAV]["why"] == R.PREVENT_SPLIT_WHY
