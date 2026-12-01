"""Three kings under confederate partition played to their deaths: the last forecast before each, the realm after.

The record (fixtures/three_kings_to_their_deaths.json; its `_provenance` says what each part is):
  * Somesvara of Karnata (28053), last forecast 1074.05.06, died 1075. Forecast: three sons `may_leave_realm`, land
    0-13 counties each; the realm 19 counties / 196 development (k_maharastra 13 of 17, k_telingana 6 of 7, both
    expected to be created). After: both created; Vikramaditya left with k_maharastra and 16 counties, Jayasimha with
    k_telingana and 6, Kirtivarman stayed as his brother's vassal: 22 counties / 232 development left.
  * Haraldr of Norway (29767), last forecast 1085.07.05, died 1085. Forecast: Olafr stays as a vassal, nothing leaves
    (k_sapmi 3 of 24 not expected). After: as forecast.
  * Iziaslav of Ruthenia (31269), last forecast 1090.08.22, died 1090. Forecast: Mstislav leaves with one of
    k_galicia-volhynia (11 of 11) and k_white_rus (5 of 17, shown 29% and classed `may_be_created`), 11 counties / 95
    development. After: k_galicia-volhynia created, k_white_rus and k_novgorod (2 of 11) not; Mstislav left with 16
    counties / 110 development.

Each forecast is rebuilt here from its own recorded inputs (the tier search's checked rows, the titles' development, the
younger heirs, the dead children's lines) through tier_candidates and tier_verdict, the functions the server calls. No
game.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import partition_forecast as PF  # noqa: E402
import redesign as R  # noqa: E402

REC = json.loads((HERE / "fixtures" / "three_kings_to_their_deaths.json").read_text())
SOMESVARA, HARALDR, IZIASLAV = "28053", "29767", "31269"
VIKRAMADITYA, JAYASIMHA, KIRTIVARMAN, MSTISLAV = 31918, 32314, 32765, 36181


def rebuild(rid: str, tier: int = 4) -> dict:
    """The forecast from its recorded inputs: the unheld titles of the tier it listed (tier_titles), their recorded
    checked rows and development, classed again by tier_candidates; then tier_verdict over the recorded younger heirs
    and dead children's lines."""
    f = copy.deepcopy(REC["kings"][rid]["forecast"])
    ts = f["tier_search"]
    listed = {r["title_id"]: r for r in f["tier_titles"]["titles"]}
    unheld = [dict(r) for r in ts["checked"] if r["title_id"] in listed]
    created, may, unlikely = PF.tier_candidates(unheld, tier)
    for row in created + may + unlikely:
        d = listed[row["title_id"]].get("development")
        if d is not None:
            row["counties"]["development"] = d
    search = {k: ts[k] for k in ("tier", "checked", "census_counties", "realm_counties", "realm_counties_covered",
                                 "complete") if k in ts}
    if may:
        search["may_be_created"] = may
    if unlikely:
        search["not_expected"] = unlikely
    fc = {"partition": True, "takers": f["takers"], "tier_search": search,
          "younger_shares": [{k: s[k] for k in ("id", "name", "fate", "takes") if k in s} for s in f["younger_shares"]]}
    lines = [{k: v for k, v in ln.items() if not k.startswith("_")} for ln in f.get("dead_child_lines") or []]
    PF.tier_verdict(fc, created, lines)
    return fc


def left(rid: str) -> dict:
    """{son id: (counties, development)} for each younger heir independent after the death (liege 0)."""
    k = REC["kings"][rid]
    primary = k["forecast"]["primary_heir_id"]
    return {t["id"]: (t["counties"], t["development"]) for t in k["after"]["takers_now"]
            if t["id"] != primary and t["liege_id"] == 0}


def son(fc: dict, sid: int) -> dict:
    return next(s for s in fc["younger_shares"] if s["id"] == sid)


def test_0_the_record():
    assert left(SOMESVARA) == {VIKRAMADITYA: (16, 177), JAYASIMHA: (6, 55)}
    assert left(IZIASLAV) == {MSTISLAV: (16, 110)}
    assert left(HARALDR) == {}
    old = {rid: REC["kings"][rid]["forecast"]["leaves_on_death"] for rid in (SOMESVARA, IZIASLAV)}
    assert (old[SOMESVARA]["counties"], old[SOMESVARA]["development"]) == (19, 196)
    assert (old[IZIASLAV]["counties"], old[IZIASLAV]["development"]) == (11, 95)
    assert {s["id"]: s["land"]["counties"] for s in REC["kings"][SOMESVARA]["forecast"]["younger_shares"]} == {
        VIKRAMADITYA: [0, 13], JAYASIMHA: [0, 13], KIRTIVARMAN: [0, 13]}


# ── 1: the land is a floor inside the titles, never a maximum ───────────────────────────────────────────────────────

def _no_maximum(land: dict) -> None:
    assert "counties" not in land and "development" not in land, land
    assert not any(isinstance(v, list) for v in land.values()), land


def test_1_RED_a_leaving_son_is_never_given_a_maximum_his_land_exceeded():
    """Red on the earlier tree: each Karnata son read 0-13 counties; Vikramaditya left with 16."""
    for rid in (SOMESVARA, IZIASLAV):
        fc = rebuild(rid)
        for sid, (c, d) in left(rid).items():
            land = son(fc, sid)["land"]
            _no_maximum(land)
            assert land["counties_at_least"] <= c and land["development_at_least"] <= d, (sid, land, c, d)
            assert land["why"] == PF.LAND_SON_WHY and "no upper end" in land["why"]


def test_1_RED_the_realm_total_is_a_floor_and_the_bottom_line_says_so():
    """Red on the earlier tree: 19 counties / 196 development read as what leaves; 22 / 232 left. 11 / 95; 16 / 110."""
    for rid, sure in ((SOMESVARA, 2), (IZIASLAV, 1)):
        fc = rebuild(rid)
        leave = fc["leaves_on_death"]
        _no_maximum({k: v for k, v in leave.items() if k in ("counties", "development", "counties_at_least",
                                                               "development_at_least")})
        lost_c = sum(c for c, _d in left(rid).values())
        lost_d = sum(d for _c, d in left(rid).values())
        assert leave["heirs_leaving"] == sure
        assert leave["counties_at_least"] <= lost_c and leave["development_at_least"] <= lost_d
        assert leave["bottom_line"].startswith(f"at least {leave['counties_at_least']} counties / "
                                               f"{leave['development_at_least']} development leave")
        assert "outside" in leave["bottom_line"] and "may leave the realm" not in leave["bottom_line"]
        pv = R.partition_verdict(fc, as_of=REC["kings"][rid]["as_of"])
        assert pv["bottom_line"] == leave["bottom_line"]
        assert pv["leaves_on_death"]["counties_at_least"] == leave["counties_at_least"]
        assert "counties" not in pv["leaves_on_death"]
    assert rebuild(SOMESVARA)["leaves_on_death"]["counties_at_least"] == 19
    assert rebuild(IZIASLAV)["leaves_on_death"]["counties_at_least"] == 11


def test_1_RED_the_why_states_the_observed_overshoot_as_observed():
    """The texts carry the recorded numbers, forecast against what left, and say no upper end is stated."""
    for rid in (SOMESVARA, IZIASLAV):
        old = REC["kings"][rid]["forecast"]["leaves_on_death"]
        lost_c = sum(c for c, _d in left(rid).values())
        lost_d = sum(d for _c, d in left(rid).values())
        assert f"{lost_c} / {lost_d} where they held {old['counties']} / {old['development']}" in PF.LAND_LEAVING_WHY \
            or f"{lost_c} counties / {lost_d} development left where the titles held {old['counties']} / " \
               f"{old['development']}" in PF.LAND_LEAVING_WHY, (rid, PF.LAND_LEAVING_WHY)
    assert "no upper end is stated" in PF.LAND_LEAVING_WHY


def test_1_CONTROL_haraldr_nothing_leaves_and_says_so():
    """Not discriminating (green on the earlier tree too): Olafr stays as a vassal, no land leaves, as the game did."""
    fc = rebuild(HARALDR)
    assert son(fc, 36813)["fate"] == "stays_vassal" and "land" not in son(fc, 36813)
    leave = fc["leaves_on_death"]
    assert leave["heirs_leaving"] == 0 and leave["counties"] == 0
    assert leave["bottom_line"] == "no title of your tier leaves the realm at your death"


# ── 2: a duchy's words are a duchy's ────────────────────────────────────────────────────────────────────────────────

def _duchy_rows(rows: list) -> list:
    created, may, unlikely = PF.tier_candidates(rows, 3, lambda total: R.dejure_need(total, 3))
    fc = {"partition": True, "takers": [1, 2], "tier_search": {"tier": 3, "complete": True, "may_be_created": may},
          "younger_shares": [{"id": 2, "fate": "may_leave_realm"}]}
    PF.tier_verdict(fc, created, [])
    return fc["tier_titles"]["titles"]


def test_2_RED_a_duchy_under_the_game_share_is_not_given_the_kingdom_band():
    """A recorded duchy (1088.06.03: d_leinster, 1 of its 2 counties in the realm, not created) and a duchy at 20%:
    both `may_be_created`. Red on the earlier tree: each read "unknown (between 29% and 35% ...)", a kingdom's band."""
    for held, total in ((1, 2), (1, 5)):
        (row,) = _duchy_rows([{"title": "d_x", "title_id": 9, "in_your_realm": held, "of": total}])
        assert row["state"] == "may_be_created"
        assert not any(n in row["creation"] for n in ("29", "35", "%")), row
        assert row["creation"] == PF.CREATION_UNDER_GAME_SHARE


def test_2_RED_a_duchy_at_the_game_share_and_a_kingdom_keep_their_own_words():
    """A recorded duchy created at the game's share (d_calabria, 3 of 3) reads the game's share; a kingdom keeps the
    recorded partition shares."""
    (row,) = _duchy_rows([{"title": "d_calabria", "title_id": 9, "in_your_realm": 3, "of": 3}])
    assert row["state"] == "created" and "%" not in row["creation"], row
    assert row["creation"] == PF.CREATION_AT_GAME_SHARE
    rows = {r["title"]: r for r in rebuild(IZIASLAV)["tier_titles"]["titles"]}
    assert rows["k_galicia-volhynia"]["creation"] == PF.CREATION_LIKELY
    assert PF.creation_words("may_be_created", 3) == PF.CREATION_UNDER_GAME_SHARE
    assert PF.creation_words("may_be_created", 4) == PF.CREATION_MAYBE
    assert PF.creation_words("created", None) is None


# ── 3: the share shown cannot contradict the class; the evidence and the bounds ─────────────────────────────────────

def test_3_RED_the_recorded_titles_class_as_the_game_did():
    """Red on the earlier tree: k_white_rus, 5 of 17, classed `may_be_created`; the game left it uncreated."""
    seen = {}
    for rid in (SOMESVARA, HARALDR, IZIASLAV):
        listed = {r["title"] for r in REC["kings"][rid]["forecast"]["tier_titles"]["titles"]}
        for c in REC["kings"][rid]["after"]["creation"]:
            if c["title"] in listed:
                seen[c["title"]] = (c["n"], c["N"], any(e[1] == "created" for e in c["events"]))
    assert seen == {"k_maharastra": (13, 17, True), "k_telingana": (6, 7, True), "k_sapmi": (3, 24, False),
                    "k_galicia-volhynia": (11, 11, True), "k_white_rus": (5, 17, False),
                    "k_novgorod": (2, 11, False)}
    for title, (n, total, created) in seen.items():
        assert PF.creation_class(n, total, 4) == ("created" if created else "not_expected"), title


def test_3_RED_iziaslav_the_forecast_rebuilt_names_the_title_that_left():
    """Red on the earlier tree ("1 of k_galicia-volhynia, k_white_rus"): k_white_rus at 5/17 is not expected, so the
    one title and the one son: Mstislav leaves with k_galicia-volhynia, as he did."""
    fc = rebuild(IZIASLAV)
    states = {r["title"]: (r["state"], r["share_pct"]) for r in fc["tier_titles"]["titles"]}
    assert states == {"k_galicia-volhynia": ("created", 100.0), "k_white_rus": ("not_expected", 29.4),
                      "k_novgorod": ("not_expected", 18.2)}
    m = son(fc, MSTISLAV)
    assert m["fate"] == "leaves_realm" and m["takes_title"]["title"] == "k_galicia-volhynia"
    assert fc["leaves_on_death"]["titles_leaving"] == ["k_galicia-volhynia"]
    after = {t["id"]: t["primary_title"] for t in REC["kings"][IZIASLAV]["after"]["takers_now"]}
    assert after[MSTISLAV] == "k_galicia-volhynia"


def test_3_RED_one_shown_share_never_carries_two_classes():
    """Red on the earlier tree: 4/14 (28.6%) and 5/17 (29.4%) both showed 29, classed differently."""
    _c, may, unlikely = PF.tier_candidates([{"title": "k_a", "title_id": 1, "in_your_realm": 4, "of": 14},
                                            {"title": "k_b", "title_id": 2, "in_your_realm": 5, "of": 17}], 4)
    shown = {r["title"]: (r["share_pct"], r["creation"]) for r in may + unlikely}
    assert shown == {"k_a": (28.6, "not_expected"), "k_b": (29.4, "not_expected")}
    by_shown: dict = {}
    for total in range(1, 121):
        for held in range(1, total + 1):
            cls = PF.creation_class(held, total, 4)
            v = PF.share_pct(held, total, 4)
            assert by_shown.setdefault(v, cls) == cls, (held, total, v, cls, by_shown[v])
    # a share just above 5/17 is shown with the decimals it takes to read above it
    assert PF.creation_class(48, 163, 4) == "may_be_created" and PF.share_pct(48, 163, 4) > 29.4


def test_3_RED_the_bounds_the_words_and_the_evidence_agree():
    """The class bounds are the recorded fractions; the words carry them; the evidence block lists the observations."""
    assert PF.PARTITION_CREATION_LIKELY == (6, 17) and PF.PARTITION_CREATION_NOT_EXPECTED == (5, 17)
    assert (PF.PARTITION_CREATION_LIKELY_PCT, PF.PARTITION_CREATION_NOT_EXPECTED_PCT) == (35.3, 29.4)
    assert PF.creation_class(6, 17, 4) == "created" and PF.creation_class(5, 17, 4) == "not_expected"
    assert PF.creation_class(7, 20, 4) == "may_be_created"          # 35.0%: under 6/17
    assert "6/17 (35.3%)" in PF.CREATION_LIKELY and "6/17 (35.3%)" in PF.CREATION_MAYBE
    assert "5/17 (29.4%)" in PF.CREATION_MAYBE and "5/17 (29.4%)" in PF.CREATION_NOT_EXPECTED
    for w in (PF.CREATION_LIKELY, PF.CREATION_MAYBE, PF.CREATION_NOT_EXPECTED):
        assert "29%" not in w and "35%" not in w, w
    src = (HERE / "partition_forecast.py").read_text()
    block = src[src.index("#: The share of an unheld title's de jure counties"):src.index("PARTITION_CREATION_LIKELY =")]
    for obs in ("11/11", "13/17 (several deaths)", "5/17 (29.4%)", "3/24", "2/11", "one younger son",
                "two or three younger sons"):
        assert obs in block, obs
