"""Two kings under confederate partition, their last forecast against what the game did at their deaths (a recorded game).

The record (fixtures/recorded_partition_deaths_1079.json; its `_provenance` says what each part is):
  * Somesvara of Karnata (28053), d. 1079.06.26. Last forecast (1079.03.09): Jayasimha `leaves_realm` with k_maharastra
    (by the game's per-title heir: his county c_kondana lies in it), Kirtivarman `leaves_realm` with one of k_telingana /
    k_gujarat; the dead sons Somesvara 31443 (father of the primary heir Jagadhekamalla) and Vikramaditya 31918 "not
    decided". After: k_maharastra and k_telingana both created at the death; Vikramaditya's son Chavundaraya 15697 holds
    k_maharastra, Jayasimha k_telingana (7 counties), Kirtivarman no land; the primary heir 15 of the realm's 36.
  * Iziaslav of Ruthenia (31269), d. 1079.04.30. Last forecast: Mstislav `leaves_realm` with k_galicia-volhynia (held),
    Sviatopolk `may_leave_realm` with one of k_white_rus 6/17, k_caucasus 1/14, k_moldavia 4/14. After: Mstislav king
    of k_galicia-volhynia, Sviatopolk of k_white_rus (created at the death), k_caucasus and k_moldavia not created; the
    primary heir 14 of the realm's 31.

The inputs below are the recorded reads as the forecast takes them: the checked titles and their land are the recorded
forecast's own `tier_search` and `tier_titles` rows (which titles were unheld is that forecast's read), the children are
the recorded reply's `levers.heirs` and `excluded_children`, a dead son's children the father_id of the characters read
after the death (Chavundaraya, Jagadhekamalla), and Chavundaraya's row the one read then. No game.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import partition_forecast as PF  # noqa: E402
import redesign as R  # noqa: E402

FX = json.loads((HERE / "fixtures" / "recorded_partition_deaths_1079.json").read_text())
REC1 = json.loads((HERE / "fixtures" / "three_kings_partition_deaths.json").read_text())
LAWS = ["confederate_partition_succession_law", "male_preference_law"]
SOMESVARA, IZIASLAV = 28053, 31269
JAGADHEKAMALLA, JAYASIMHA, KIRTIVARMAN, VIKRAMADITYA, CHAVUNDARAYA = 40447, 32314, 32765, 31918, 15697
YAROPOLK, MSTISLAV, SVIATOPOLK = 35350, 36181, 36922
K_MAHARASTRA, K_TELINGANA, K_GALICIA, K_WHITE_RUS = 11274, 11531, 3389, 3661


def run(c):
    return asyncio.run(c)


def sp(ruler: int) -> dict:
    return FX["succession_plan_1079_03_09"][str(ruler)]


# ── the recorded reads as the forecast's inputs ─────────────────────────────────────────────────────────────────────

def children(ruler: int) -> list:
    """Each child of the ruler as child_row reads him: the living ones from the recorded levers.heirs rows, the dead and
    the daughters the recorded excluded_children name, a dead son's children from the father_id read after the death."""
    rec = sp(ruler)
    heirs = {h["id"]: h for h in rec["levers"]["heirs"]}
    excl = {e["id"]: e["why"] for e in rec["partition_forecast"]["excluded_children"]}
    after = FX["character_after"]
    rows = []
    for cid in FX["character_1079_03_09"][str(ruler)]["children"]:
        if excl.get(cid) == "dead":
            rows.append({"id": cid, "alive": False, "is_female": False, "traits": [],
                         "children": sorted(int(k) for k, v in after.items() if v.get("father_id") == cid)})
        elif cid in excl:
            rows.append({"id": cid, "alive": True, "is_female": True, "traits": []})
        else:
            h = heirs[cid]
            rows.append({"id": cid, "alive": True, "is_female": h["is_female"], "traits": [], "name": h["name"]})
    return rows


def sim_and_map(ruler: int) -> tuple:
    rec = sp(ruler)
    prim = next(t["title_id"] for t in rec["primary_heir"]["keeps_titles"] if t["tier"] == 4)
    rows = (rec.get("per_title_map") or {}).get("titles")
    heirs: dict = {}
    if rows:
        for t in rows:
            heirs.setdefault(t["heir_id"], []).append({"title_id": t["title_id"], "tier": t["tier"], "key": t["key"]})
    else:       # page 3 of this reply was not read: the primary heir's kept titles are the simulation's
        heirs[rec["primary_heir"]["id"]] = [{"title_id": t["title_id"], "tier": t["tier"], "key": t["key"]}
                                            for t in rec["primary_heir"]["keeps_titles"]]
    sim = {"primary_title_id": prim, "heirs": [{"character_id": h, "titles": ts} for h, ts in heirs.items()]}
    return sim, [{"title_id": t["title_id"], "heir_id": t["heir_id"], "tier": t["tier"], "key": t["key"]}
                 for t in rows or []]


def tier_inputs(ruler: int) -> tuple:
    """(tier_shares, tier_search) from the recorded forecast's checked titles, classed by the partition creation share
    (PF.tier_candidates); unheld is what that forecast read (its tier_titles rows other than `held`)."""
    pf = sp(ruler)["partition_forecast"]
    ts = pf["tier_search"]
    rows = {r["title_id"]: r for r in pf["tier_titles"]["titles"]}
    land = {r["title_id"]: r for r in (ts.get("may_be_created") or [])}
    unheld = [c for c in ts["checked"] if rows.get(c["title_id"], {}).get("state") in ("created", "may_be_created")]
    created, may, unlikely = PF.tier_candidates(unheld, 4)
    for t in created + may + unlikely:
        t["counties"]["development"] = rows[t["title_id"]]["development"]
        if t["title_id"] in land:
            t["counties"]["county_ids"] = land[t["title_id"]]["counties"]["county_ids"]
    held = [{"title": r["title"], "title_id": r["title_id"], "held": True,
             "counties": {"in_your_realm": r["counties_in_your_realm"], "development": r["development"]}}
            for r in rows.values() if r["state"] == "held"]
    search = {"tier": 4, "checked": ts["checked"], "complete": True, "realm_counties": ts["realm_counties"],
              "realm_counties_covered": ts["realm_counties_covered"]}
    if may:
        search["may_be_created"] = may
    if unlikely:
        search["not_expected"] = unlikely
    return held + created, search


def forecast_1079(ruler: int) -> dict:
    rows = children(ruler)
    sim, map_titles = sim_and_map(ruler)
    primary = sp(ruler)["partition_forecast"]["primary_heir_id"]
    grand = {int(k): PF.child_row(v, int(k)) for k, v in FX["character_after"].items()
             if any(int(k) in (r.get("children") or []) for r in rows)}
    game_ids = {h["character_id"] for h in sim["heirs"]} | {t["heir_id"] for t in map_titles}
    lines = PF.dead_child_lines(rows, grand, "male_preference_law", primary, game_ids)
    shares, search = tier_inputs(ruler)
    return PF.forecast_from_reads(ruler={"id": ruler, "ruler_tier": 4}, law_names=LAWS, children=rows, sim=sim,
                                  primary_heir_id=primary, map_titles=map_titles, tier_shares=shares,
                                  tier_search=search, title_of={}, lines=lines)


def _son(fc, sid):
    return next(s for s in fc["younger_shares"] if s["id"] == sid)


def _lost(ruler: int, primary: int) -> int:
    """The realm's counties at the last forecast less the primary heir's realm after the death."""
    return sp(ruler)["partition_forecast"]["tier_search"]["realm_counties"] - \
        FX["realm_after"][str(primary)]["realm_total_counties"]


# ── the record ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_0_the_record():
    so = sp(SOMESVARA)["partition_forecast"]
    j = _son(so, JAYASIMHA)
    assert j["takes_title"]["title"] == "k_maharastra" and j["title_by"]["source"] == "per_title_heir"
    assert _son(so, KIRTIVARMAN)["fate"] == "leaves_realm"
    assert "whether a dead younger child's own line takes a share" in so["not_decided"]
    assert so["takers"] == [JAGADHEKAMALLA, JAYASIMHA, KIRTIVARMAN]
    # after: Jayasimha holds k_telingana, Kirtivarman no realm, Vikramaditya's son k_maharastra
    assert FX["realm_after"][str(JAYASIMHA)]["primary_title_key"] == "k_telingana"
    assert FX["realm_after"][str(KIRTIVARMAN)]["has_realm"] is False
    ch = FX["character_after"][str(CHAVUNDARAYA)]
    assert ch["father_id"] == VIKRAMADITYA and ch["primary_title_id"] == K_MAHARASTRA
    assert FX["character_after"][str(JAGADHEKAMALLA)]["father_id"] == 31443
    created = {c["title"]: c["created_at_death"] for c in FX["deaths"][str(SOMESVARA)]["creation"]}
    assert created["k_maharastra"] and created["k_telingana"] and not created["k_gujarat"]
    # the game's heir read never named Chavundaraya
    sim, map_titles = sim_and_map(SOMESVARA)
    assert CHAVUNDARAYA not in {h["character_id"] for h in sim["heirs"]} | {t["heir_id"] for t in map_titles}
    iz = sp(IZIASLAV)["partition_forecast"]
    assert _son(iz, SVIATOPOLK)["fate"] == "may_leave_realm"
    created = {c["title"]: c["created_at_death"] for c in FX["deaths"][str(IZIASLAV)]["creation"]}
    assert created["k_white_rus"] and not created["k_moldavia"] and not created["k_caucasus"]
    assert {FX["realm_after"][str(s)]["primary_title_key"] for s in (MSTISLAV, SVIATOPOLK)} == {
        "k_galicia-volhynia", "k_white_rus"}
    # the duchy of k_moldavia the realm held whole, and the title still not created
    assert "('d_bukovina', 4, 4)" in next(ln for ln in FX["duchies_of_titles"] if "k_moldavia" in ln)


# ── forecast before, the game after ─────────────────────────────────────────────────────────────────────────────────

def test_1_RED_somesvara_no_son_is_named_a_title_and_the_realm_total_is_the_two_titles_created():
    """Red on the earlier tree (Jayasimha named k_maharastra; he took k_telingana; Kirtivarman named `leaves_realm`, he
    took no land). Now: neither son is named a title; both `may_leave_realm` (a dead son's line may take one of the two);
    the realm-level total names exactly the two kingdoms the game created."""
    fc = forecast_1079(SOMESVARA)
    for sid in (JAYASIMHA, KIRTIVARMAN):
        s = _son(fc, sid)
        assert s["fate"] == "may_leave_realm" and s["takes_title"] is None, s
        assert s["may_take"] == ["k_maharastra", "k_telingana"]
        assert s["land"] == {"counties_at_least": 7, "development_at_least": 71, "why": PF.LAND_SON_WHY}
        assert all(isinstance(t, int) for t in s.get("takes") or []), s
    leave = fc["leaves_on_death"]
    after = {c["title"] for c in FX["deaths"][str(SOMESVARA)]["creation"] if c["created_at_death"]}
    assert set(leave["titles_leaving"]) == after == {"k_maharastra", "k_telingana"}
    assert leave["heirs_leaving"] == 2 and leave["counties_at_least"] == 13 + 7
    assert leave["development_at_least"] == 144 + 71
    # the game: 21 left (one county more than the titles held, as LAND_LEAVING_WHY says)
    assert _lost(SOMESVARA, JAGADHEKAMALLA) == 21 and "21 where 20" in PF.LAND_LEAVING_WHY
    assert leave["bottom_line"].startswith("at least 20 counties / 215 development leave")
    # k_gujarat, 1 of 13, still listed with its share
    gu = next(t for t in fc["tier_titles"]["titles"] if t["title"] == "k_gujarat")
    assert gu["state"] == "not_expected" and gu["share_pct"] == 7.7 and gu["creation"] == PF.CREATION_NOT_EXPECTED


def test_1_RED_iziaslav_both_sons_leave_and_the_realm_loses_the_two_titles():
    """Red on the earlier tree (Sviatopolk `may_leave_realm` under the more-than-half bar): k_white_rus at 6 of 17 is
    created by the evidence, two titles for two sons: both leave; the realm loses k_galicia-volhynia and k_white_rus,
    17 counties, and the game's realm after lost exactly 17."""
    # the server's own search over the recorded 1066 reads of his realm (k_white_rus 6 of 17 then too)
    gw = _iziaslav_1066_gw()
    rec = REC1["succession_plan_1066"][str(IZIASLAV)]
    sim = gw.replies["query_succession_simulation"]
    fc66, _ = run(R.partition_forecast_for(gw, dict(REC1["characters_1066"][str(IZIASLAV)], ruler_tier=4), LAWS,
                                           {"primary": {"id": rec["primary_heir"]["id"]}}, sim,
                                           map_titles=[{"title_id": t["title_id"], "heir_id": t["heir_id"],
                                                        "tier": t["tier"], "key": t["key"]}
                                                       for t in rec["per_title_map_titles"]]))
    assert {s["id"]: s["fate"] for s in fc66["younger_shares"]} == {MSTISLAV: "leaves_realm",
                                                                    SVIATOPOLK: "leaves_realm"}
    assert next(t for t in fc66["tier_titles"]["titles"] if t["title"] == "k_white_rus")["state"] == "created"
    fc = forecast_1079(IZIASLAV)
    for sid in (MSTISLAV, SVIATOPOLK):
        s = _son(fc, sid)
        assert s["fate"] == "leaves_realm" and s["takes_title"] is None
        assert s["may_take"] == ["k_galicia-volhynia", "k_white_rus"]
        assert s["land"] == {"counties_at_least": 6, "development_at_least": 35, "why": PF.LAND_SON_WHY}
    leave = fc["leaves_on_death"]
    assert leave["titles_leaving"] == ["k_galicia-volhynia", "k_white_rus"] and leave["counties_at_least"] == 17
    assert _lost(IZIASLAV, YAROPOLK) == 17
    states = {t["title"]: (t["state"], t.get("share_pct")) for t in fc["tier_titles"]["titles"]}
    assert states == {"k_galicia-volhynia": ("held", None), "k_white_rus": ("created", 35.3),
                      "k_caucasus": ("not_expected", 7.1), "k_moldavia": ("not_expected", 28.6)}


# ── a dead son's line ───────────────────────────────────────────────────────────────────────────────────────────────

def test_2_RED_the_grandson_through_a_dead_son_is_named_and_every_title_says_it_may_go_to_his_line():
    """Red on the earlier tree (the takers never held a grandson through a dead son, and the texts spoke as if no line
    took a share): Vikramaditya's son Chavundaraya is eligible by line and the game's heir read does not list him, so
    he is not a taker but each title of the tier says it may go to that line; Somesvara 31443's line is the primary
    heir's own."""
    fc = forecast_1079(SOMESVARA)
    lines = {ln["dead_child"]: ln for ln in fc["dead_child_lines"]}
    assert 31443 not in lines                       # the primary heir's line
    v = lines[VIKRAMADITYA]
    assert v["state"] == "may_take" and v["heir_id"] == CHAVUNDARAYA and v["why"] == PF.LINE_UNLISTED
    assert CHAVUNDARAYA not in fc["takers"]
    for t in fc["tier_titles"]["titles"]:
        if t["state"] != "not_expected":
            assert t["may_go_to_line_of"] == [VIKRAMADITYA], t
    assert fc["leaves_on_death"]["dead_child_lines_unplaced"] == [VIKRAMADITYA]
    assert "whether a dead younger child's own line takes a share" not in fc["not_decided"]
    # the game gave him k_maharastra
    assert FX["character_after"][str(CHAVUNDARAYA)]["primary_title_id"] == K_MAHARASTRA


def test_2_a_grandson_the_game_lists_is_a_taker():
    """The same line with the game's heir read naming Chavundaraya: he takes a share (line_of his dead father), and
    with three heirs for two titles every younger heir may leave."""
    rows = children(SOMESVARA)
    grand = {CHAVUNDARAYA: PF.child_row(FX["character_after"][str(CHAVUNDARAYA)], CHAVUNDARAYA)}
    lines = PF.dead_child_lines(rows, grand, "male_preference_law", JAGADHEKAMALLA, {CHAVUNDARAYA})
    v = next(ln for ln in lines if ln["dead_child"] == VIKRAMADITYA)
    assert v["state"] == "takes" and v["why"] == PF.LINE_LISTED
    sim, map_titles = sim_and_map(SOMESVARA)
    shares, search = tier_inputs(SOMESVARA)
    fc = PF.forecast_from_reads(ruler={"id": SOMESVARA, "ruler_tier": 4}, law_names=LAWS, children=rows, sim=sim,
                                primary_heir_id=JAGADHEKAMALLA, map_titles=map_titles, tier_shares=shares,
                                tier_search=search, title_of={}, lines=lines)
    assert CHAVUNDARAYA in fc["takers"]
    c = _son(fc, CHAVUNDARAYA)
    assert c["line_of"] == VIKRAMADITYA and c["fate"] == "may_leave_realm"


def test_2_unread_and_empty_lines():
    kids = [{"id": 1, "alive": True, "is_female": False}, {"id": 2, "alive": False, "is_female": False},
            {"id": 3, "alive": False, "is_female": False, "children": []},
            {"id": 4, "alive": False, "is_female": True, "children": [9]}]
    out = {ln["dead_child"]: ln["state"] for ln in PF.dead_child_lines(kids, {}, "male_preference_law", 1, {1})}
    # 2: his children were not read; 3: none; 4: a dead daughter's line yields to a living son
    assert out == {2: "unread", 3: "empty", 4: "empty"}


# ── the creation share ──────────────────────────────────────────────────────────────────────────────────────────────

def _recorded_creations() -> list:
    """(n, N, created) for every unheld kingdom of the tier with realm counties in a last forecast, both rounds."""
    out = []
    for ruler in (SOMESVARA, IZIASLAV):
        unheld = {r["title"] for r in sp(ruler)["partition_forecast"]["tier_titles"]["titles"] if r["state"] != "held"}
        for c in FX["deaths"][str(ruler)]["creation"]:
            if c["title"] in unheld:
                out.append((c["n"], c["N"], c["created_at_death"]))
    # the earlier recorded game: Somesvara's k_maharastra, 6 of 17 two months before his death, created at it (the title history)
    mah = {r["title"]: r for r in REC1["succession_plan_28053_1074_07_10"]["partition_forecast"]["tier_search"]["checked"]}
    assert any(e["event_type"] == "created" for e in REC1["title_history_after"]["11274"]["entries"])
    out.append((mah["k_maharastra"]["in_your_realm"], mah["k_maharastra"]["of"], True))
    return out


def test_3_RED_the_threshold_table():
    """Every recorded creation: created at 35% and above, not created at 29% and below, the band between unsettled.
    Red on the earlier tree (no partition creation share: the more-than-half bar)."""
    rows = sorted(_recorded_creations())
    assert rows == [(1, 13, False), (1, 14, False), (4, 14, False), (6, 17, True), (6, 17, True), (7, 7, True),
                    (13, 17, True)]
    for n, total, created in rows:
        assert PF.creation_class(n, total, 4) == ("created" if created else "not_expected"), (n, total)
    assert PF.creation_class(4, 13, 4) == "may_be_created"         # 30.8%: no death observed in the band
    assert PF.creation_class(5, 14, 4) == "created"                # 35.7%
    assert PF.creation_class(0, 14, 4) is None
    # the decision bar is not this share, and stays as it was
    assert R.GAME_DEJURE_SHARE[4] == (True, 1, 2) and R.dejure_need(17, 4) == 9
    # a duchy keeps the game's creation share: d_leinster 1 of 2 was not created (may be), d_calabria 3 of 3 was
    assert PF.creation_class(1, 2, 3, R.dejure_need(2, 3)) == "may_be_created"
    assert PF.creation_class(3, 3, 3, R.dejure_need(3, 3)) == "created"


def test_3_a_son_stays_only_when_no_title_is_created_or_may_be():
    kids = [{"id": 1, "alive": True, "is_female": False}, {"id": 2, "alive": True, "is_female": False}]
    created, may, unlikely = PF.tier_candidates([{"title": "k_x", "title_id": 10, "in_your_realm": 4, "of": 14}], 4)
    assert (created, may) == ([], []) and unlikely[0]["share_pct"] == 28.6
    search = {"complete": True, "not_expected": unlikely}
    f = PF.forecast_from_reads(ruler={"ruler_tier": 4}, law_names=LAWS, children=kids, sim={}, primary_heir_id=1,
                               held_counties=5, tier_shares=created, tier_search=search, title_of={})
    assert f["younger_shares"][0]["fate"] == "stays_vassal"
    assert f["tier_titles"]["titles"][0]["state"] == "not_expected"
    _c, may, _u = PF.tier_candidates([{"title": "k_x", "title_id": 10, "in_your_realm": 4, "of": 13}], 4)
    f = PF.forecast_from_reads(ruler={"ruler_tier": 4}, law_names=LAWS, children=kids, sim={}, primary_heir_id=1,
                               held_counties=5, tier_shares=[], tier_search={"complete": True, "may_be_created": may},
                               title_of={})
    s = f["younger_shares"][0]
    # the one title and the one younger heir: named, and still only `may` (30.8%, in the unsettled band)
    assert s["fate"] == "may_leave_realm" and s["takes_title"]["title"] == "k_x" and s["land"]["counties_at_least"] == 4
    assert s["title_by"] == {"source": "the_only_title_and_heir"}


# ── observe reads no census; the verdict on page 1 ─────────────────────────────────────────────────────────────────

def _iziaslav_1066_gw():
    """The recorded 1066 reads of Iziaslav's realm (test_partition_three_recorded_deaths.gw_1066) with the reads observe
    and succession_plan make of the ruler: his row, his laws, the simulation and the per-title map as recorded."""
    import test_partition_three_recorded_deaths as T1
    gw = T1.gw_1066(IZIASLAV)
    rec = REC1["succession_plan_1066"][str(IZIASLAV)]
    sim, rows = T1.sim_and_map(rec)
    char = gw.replies["query_character"]
    gw.replies.update({
        "query_character": lambda p: dict(T1.CHARS[IZIASLAV], ruler_tier=4) if p.get("character_id") == IZIASLAV
        else char(p),
        "query_realm_laws": {"active_laws": [{"name": n} for n in LAWS]},
        "query_succession_simulation": {"primary_title_id": sim["primary_title_id"], "heirs": sim["heirs"]},
        "query_title_succession_map": {"primary_title_id": sim["primary_title_id"], "primary_heir_id": YAROPOLK,
                                       "titles": [{"title_id": t["title_id"], "title_key": t["key"], "tier": t["tier"],
                                                   "succession_law": "confederate_partition_succession_law",
                                                   "projected_heir_id": t["heir_id"]} for t in rows]},
    })
    return gw


CENSUS = (("query_realm", "character_ids"), ("query_development_growth", None), ("query_dejure_progress", None))


def _census_reads(gw) -> int:
    return sum(1 for a, p in gw.reads for act, key in CENSUS if a == act and (key is None or key in p))


def test_4_RED_observe_issues_no_census_reads():
    """Red on the earlier tree: observe ran the whole-realm search and its census (64 reads for this realm). Now observe
    reads the children and shows that the whole-realm verdict is unread, naming succession_plan."""
    gw = _iziaslav_1066_gw()
    env = run(R.observe_impl(gw, character_id=IZIASLAV))
    assert _census_reads(gw) == 0, [r for r in gw.reads if r[0] in ("query_realm", "query_development_growth",
                                                                     "query_dejure_progress")]
    pf = env["result"]["succession"]["partition_forecast"]
    assert pf["whole_realm"]["verdict"] == "unread" and pf["whole_realm"]["read_by"]["tool"] == "succession_plan"
    assert pf["takers"] == [YAROPOLK, MSTISLAV, SVIATOPOLK]


def test_4_observe_shows_succession_plans_forecast_with_its_date():
    gw = _iziaslav_1066_gw()
    plan = run(R.succession_plan_impl(gw, character_id=IZIASLAV))
    n_plan = len(gw.reads)
    assert plan["result"]["partition_forecast"]["reads"]["bridge_reads"] <= 70
    gw.reads.clear()
    env = run(R.observe_impl(gw, character_id=IZIASLAV))
    assert _census_reads(gw) == 0
    wr = env["result"]["succession"]["partition_forecast"]["whole_realm"]
    assert wr == {"verdict": "succession_plan's", "as_of": "1066.09.15", "computed_today": True,
                  "bottom_line": plan["result"]["partition_verdict"]["bottom_line"]}
    # a later date: the same forecast, said to be of its own date
    gw.date = "1067.01.01"
    env = run(R.observe_impl(gw, character_id=IZIASLAV))
    wr = env["result"]["succession"]["partition_forecast"]["whole_realm"]
    assert wr["as_of"] == "1066.09.15" and wr["computed_today"] is False and "not today" in wr["note"]
    # the realm changed (a county more): no forecast shown for it
    realm = gw.replies["query_realm"]
    gw.replies["query_realm"] = lambda p: (dict(realm(p), realm_total_counties=32) if p.get("character_id") == IZIASLAV
                                           else realm(p))
    env = run(R.observe_impl(gw, character_id=IZIASLAV))
    assert env["result"]["succession"]["partition_forecast"]["whole_realm"]["verdict"] == "unread"
    # succession_plan again on the same date reuses its forecast: no search reads
    gw = _iziaslav_1066_gw()                 # the recorded realm again, on the plan's date
    again = run(R.succession_plan_impl(gw, character_id=IZIASLAV))
    assert _census_reads(gw) == 0 and len(gw.reads) < n_plan
    assert again["result"]["partition_verdict"]["bottom_line"] == plan["result"]["partition_verdict"]["bottom_line"]
    assert "reused" in again["result"]["partition_forecast"]["reads"]


def test_5_RED_the_verdict_per_son_and_the_bottom_line_are_on_page_one(monkeypatch):
    """Red on the earlier tree: the forecast went whole to page 2 for a three-son king. Page 1 carries each younger
    heir's fate, may_take and land, and the realm's bottom line."""
    import reply_fit
    monkeypatch.delenv("CK3_REPLY_PAGES", raising=False)
    reply_fit.reset_pages()
    gw = _iziaslav_1066_gw()
    env = run(R.succession_plan_impl(gw, character_id=IZIASLAV))
    # the recorded reply's levers and per-title map beside it, as a king's reply carries them
    env = copy.deepcopy(env)
    env["result"]["levers"] = copy.deepcopy(sp(SOMESVARA)["levers"])
    page1 = reply_fit.paginate(env, "succession_plan")
    reply_fit.reset_pages()
    res = page1["result"]
    assert res["more"]["page"].endswith("of 2") or res["more"]["page"].endswith("of 3"), res["more"]
    pv = res["partition_verdict"]
    assert {s["id"]: s["fate"] for s in pv["younger"]} == {MSTISLAV: "leaves_realm", SVIATOPOLK: "leaves_realm"}
    for s in pv["younger"]:
        assert s["may_take"] == ["k_galicia-volhynia", "k_white_rus"] and s["land"]["counties_at_least"] == 6
    assert pv["bottom_line"].startswith("at least 17 counties / ")
    assert "partition_forecast" not in res or "tier_search" not in res.get("partition_forecast", {})
