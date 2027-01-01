"""partition_forecast: who gets which title at a partition succession, from the library's own split
(query_succession_simulation), what stays open and why, and vassalization exposure. No game.

`library` is the reply's shape for every test that needs a split: the bridge's keys (do_query_succession_simulation)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import partition_forecast as PF  # noqa: E402
import redesign as R  # noqa: E402

CONF = "confederate_partition_succession_law"
BRIAN, DONNCHAD, TADC = 36303, 66915, 71992
MUNSTER, THOMOND, ULSTER, OSSORY = ((518, "d_munster", 3), (519, "c_thomond", 2), (473, "d_ulster", 3),
                                    (513, "c_ossory", 2))


def library(sim, *, sharers=None, partition=True, not_settled=(), may_be_created=(), created=None, tier=None, **more):
    """`sim` ({primary_title_id, heirs: [{character_id, name, titles}]}, the player heir first) as this library answers:
    every title settled but those of `not_settled`; `created` {heir id: [title rows]}; `sharers` the heirs who share."""
    opened = {t["title_id"] for t in not_settled}
    heirs = [dict(h, titles=[dict(t, settled=t["title_id"] not in opened) for t in h.get("titles") or []],
                  titles_created=[dict(t, settled=t["title_id"] not in opened, created_at_death=True)
                                  for t in (created or {}).get(h["character_id"], [])]) for h in sim["heirs"]]
    first = heirs[0]["character_id"]
    out = dict(sim, heirs=heirs, partition_heirs=list(sharers or [h["character_id"] for h in heirs]),
               player_heir={"character_id": first, "name": heirs[0].get("name"), "is_partition": partition},
               not_settled=list(not_settled), primary_title_tier=tier or max(
                   [t.get("tier") or 0 for h in heirs for t in h["titles"]] or [2]), **more)
    if may_be_created:
        out["may_be_created"] = list(may_be_created)
    return out


def row(t):
    return {"title_id": t[0], "key": t[1], "tier": t[2]}


def heir(i, name, *titles):
    return {"character_id": i, "name": name, "titles": [row(t) for t in titles]}


def duke(*others, **kw):
    return library({"primary_title_id": 518, "heirs": [heir(BRIAN, "Brian", MUNSTER, THOMOND), *others]}, **kw)


def forecast(sim, **kw):
    return PF.forecast_from_reads(sim=sim, law_names=kw.pop("laws", [CONF, "male_preference_law"]), ruler_id=31762, **kw)


LEGIT = {"title_id": 473, "key": "d_ulster", "counties_held": 2, "counties_total": 5, "why": "hangs_on_his_legitimacy"}


# ── the four answers a seat reads ───────────────────────────────────────────────────────────────

def test_safe_every_title_goes_to_the_heir():
    fc = forecast(duke(sharers=[BRIAN, DONNCHAD]), heirs=[{"id": DONNCHAD, "name": "Donnchad"}])
    assert fc["intact"] is True and fc["takers"] == [BRIAN] and fc["younger_shares"] == []
    assert fc["get_nothing"] == [{"id": DONNCHAD, "name": "Donnchad"}]
    assert fc["bottom_line"] == "If you died today, as the toolkit works out the split: every title you hold goes to Brian."


def test_split_names_each_heirs_titles_and_who_leaves():
    made = dict(row(ULSTER), counties_held=3, counties_total=3)
    fc = forecast(duke({"character_id": DONNCHAD, "name": "Donnchad", "titles": []}, heir(TADC, "Tadc", OSSORY),
                       created={DONNCHAD: [made]}))
    d, t = fc["younger_shares"]
    assert (d["fate"], d["takes"], d["created_for_him"]) == (
        "leaves_realm", [], [{"title": "d_ulster", "counties": {"in_your_realm": 3, "of": 3}}])
    assert (t["fate"], t["takes"]) == ("stays_vassal", ["c_ossory"])
    assert fc["intact"] is False and fc["takers"] == [BRIAN, DONNCHAD, TADC]
    assert fc["bottom_line"] == ("If you died today, as the toolkit works out the split: Donnchad gets d_ulster, which the law creates for him, and leaves the "
                                 "realm. Tadc gets c_ossory and stays as a vassal. Brian gets the rest.")
    assert PF.apply({"outcome": "intact"}, fc)["breaker"] == {
        "id": DONNCHAD, "name": "Donnchad", "fate": "leaves_realm", "takes": ["d_ulster"], "source": "partition_forecast"}


def test_open_a_title_the_law_may_create_is_listed_with_its_reason_and_given_to_nobody():
    fc = forecast(duke(sharers=[BRIAN, DONNCHAD], may_be_created=[LEGIT]), heirs=[{"id": DONNCHAD, "name": "Donnchad"}])
    (s,) = fc["younger_shares"]
    assert s["fate"] == "unread" and s["may_take"] == ["d_ulster"] and s["takes"] == []
    (o,) = fc["open_titles"]
    assert o["title"] == "d_ulster" and "legitimacy" in o["why"] and "legitimacy" in o["retry"]
    assert fc["intact"] is None and fc["takers"] == [BRIAN]
    assert fc["bottom_line"].startswith("If you died today, as the toolkit works out the split: Brian gets every title that is not open. Open: d_ulster: whether")
    v = PF.apply({"outcome": "intact", "passes_intact": True, "breaker": None}, fc)
    assert v["outcome"] == "undetermined" and v["passes_intact"] is None and "d_ulster" in v["undetermined_reason"]


@pytest.mark.parametrize("code,said,retry", [
    ("a_title_has_its_own_law", "a succession law of its own", "law or your titles have changed"),
    ("scores_unread", "a figure of the game's", "now, once"),
    ("something_new", "something_new", "now, once")])
def test_unread_a_split_the_library_did_not_read_is_refused_with_its_reason(code, said, retry):
    fc = forecast(duke(heir(DONNCHAD, "Donnchad", OSSORY), split_unread=code))
    assert fc["takers"] == "unknown" and said in fc["refused"] and retry in fc["retry"]
    assert fc["who_shares"] == [BRIAN, DONNCHAD] and "younger_shares" not in fc
    v = PF.apply({"outcome": "splits", "passes_intact": False, "breaker": {"id": DONNCHAD}}, fc)
    assert v["outcome"] == "undetermined" and v["breaker"] is None and v["undetermined_reason"] == fc["refused"]


# ── what is not guessed ─────────────────────────────────────────────────────────────────────────

def test_an_older_librarys_reply_is_refused_not_read_as_a_split():
    whole = duke(heir(DONNCHAD, "Donnchad", OSSORY))
    for gone in ("partition_heirs", "not_settled", "player_heir"):
        fc = forecast({k: v for k, v in whole.items() if k != gone})
        assert fc["refused_by"] == "older_library" and fc["retry"] == PF.RETRY_CLOSED == R.RETRY_CLOSED, gone
    bare = json.loads(json.dumps(whole))
    del bare["heirs"][1]["titles"][0]["settled"]
    assert forecast(bare)["refused_by"] == "older_library"


def test_no_reply_a_child_not_read_and_nobody_in_line():
    assert forecast({})["refused_by"] == forecast(None)["refused_by"] == "no_answer"
    assert forecast({"error": "no heirs found on primary title"})["refused_by"] == "no_heir"
    assert "a child of yours was not read" in forecast(duke(children_unread=[9]))["refused"]
    kept = {"outcome": "splits", "breaker": {"id": 1}}         # the verdict of the per-title map stands
    assert PF.apply(kept, forecast({})) is kept


def test_an_unsettled_title_is_open_for_the_two_men_named_and_given_to_neither():
    row_open = {"title_id": 473, "key": "d_ulster", "why": "the_games_stored_line_names_another", "heir_id": BRIAN,
                "stored_line_heir_id": DONNCHAD}
    fc = forecast(library({"primary_title_id": 518, "heirs": [heir(BRIAN, "Brian", MUNSTER, ULSTER),
                                                              heir(TADC, "Tadc", OSSORY)]},
                          sharers=[BRIAN, DONNCHAD, TADC], not_settled=[row_open]))
    by = {s["id"]: s for s in fc["younger_shares"]}
    assert by[DONNCHAD]["fate"] == "unread" and by[DONNCHAD]["may_take"] == ["d_ulster"]
    assert by[TADC]["fate"] == "stays_vassal"                    # the title is not between him and another
    assert fc["open_titles"][0]["between"] == [BRIAN, DONNCHAD]
    rows = PF.title_fates([{"title_id": 518}, {"title_id": 473}, {"title_id": 513}], fc)
    assert [r["splits_away"] for r in rows] == [False, None, False] and rows[2]["heir_id"] == TADC


def test_an_open_county_leaves_nobodys_fate_open_under_a_duke():
    o = {"title_id": 513, "key": "c_ossory", "why": "hangs_on_a_title_the_law_may_create"}
    fc = forecast(duke(heir(TADC, "Tadc", (531, "c_desmond", 2)), not_settled=[o]))
    assert fc["younger_shares"][0]["fate"] == "stays_vassal" and fc["open_titles"][0]["title"] == "c_ossory"


def test_a_count_cannot_hold_a_count_so_any_share_leaves():
    fc = forecast(library({"primary_title_id": 463, "heirs": [heir(1, "Domnall", (463, "c_dublin", 2)),
                                                              heir(2, "Enna", (508, "c_leinster", 2))]}))
    assert fc["younger_shares"][0]["fate"] == "leaves_realm"


def test_an_heir_who_rules_elsewhere_is_not_called_a_vassal():
    sim = duke(heir(TADC, "Tadc", OSSORY))
    row_of = {"id": TADC, "has_realm": True, "ruler_tier": 2}
    assert forecast(sim, heirs=[dict(row_of, liege_id=99)])["younger_shares"][0]["fate"] == "unread"
    assert forecast(sim, heirs=[dict(row_of, liege_id=31762)])["younger_shares"][0]["fate"] == "stays_vassal"


def test_single_heir_law_is_not_a_partition():
    fc = forecast(duke(partition=False), laws=["single_heir_succession_law"])
    assert fc["partition"] is False and fc["takers"] == [BRIAN] and fc["intact"] is True


def test_each_partition_law_says_its_own_words_and_no_other_figure():
    assert set(PF.LAW_WORDS) == PF.PARTITION_LAWS
    assert PF.LAW_WORDS["clan_friendly_partition_succession_law"].endswith("at least half of the titles")
    assert "at least a quarter" in PF.LAW_WORDS["clan_impassive_partition_succession_law"]
    for law in ("partition_succession_law", "clan_competitive_partition_succession_law", CONF):
        assert "at least" not in PF.LAW_WORDS[law]
    assert forecast(duke(), laws=["clan_harmonious_partition_succession_law"])["rule"].endswith(
        "at least three quarters of the titles")


def test_nothing_private_leaves_and_the_short_form_names_the_same():
    fc = forecast(duke(heir(DONNCHAD, "Donnchad", ULSTER, OSSORY)))
    assert not [k for k in PF.public(fc) if k.startswith("_")] and "_owner" in fc
    json.dumps(PF.public(fc))
    assert R._forecast_brief(fc) == {
        "takers": [BRIAN, DONNCHAD], "intact": False, "bottom_line": fc["bottom_line"], "leaves_realm": [DONNCHAD],
        "leaves_with": [{"id": DONNCHAD, "name": "Donnchad", "takes": ["d_ulster", "c_ossory"]}]}
    v = R.partition_verdict(fc, "1074.09.23")
    assert v["younger"][0]["takes"] == ["d_ulster", "c_ossory"] and v["bottom_line"] == fc["bottom_line"]


def test_every_reason_the_library_gives_has_its_words():
    src = HERE.parents[1] / "bridge" / "src" / "query_handlers.cpp"
    if not src.exists():
        pytest.skip("the bridge's source is not in this tree")
    text = src.read_text()
    import re
    assert set(re.findall(r'why_open = "(\w+)"', text)) <= set(PF.OPEN_WORDS)
    assert set(re.findall(r's\.unread = "(\w+)"', text)) == set(PF.SPLIT_WORDS)


# ── vassalization exposure ──────────────────────────────────────────────────────────────────────

def test_vassalization_limit_and_exposure():
    assert PF.vassalization_size_limit([]) == 4
    assert PF.vassalization_size_limit(["innovation_casus_belli"]) == 7
    assert PF.vassalization_size_limit(PF.VASSALIZE_SIZE_INNOVATIONS) == 16
    # a recorded game 1084.01: a 3-county count against a king who declared the CB
    v = PF.vassalization_exposure(my_tier=2, my_sub_realm_counties=3, attacker_tier=4,
                                  attacker_innovations=["innovation_casus_belli"], attacker_unlocked=True)
    assert v["verdict"] == "open" and v["counties_to_close"] == 5
    big = PF.vassalization_exposure(my_tier=3, my_sub_realm_counties=8, attacker_tier=4,
                                    attacker_innovations=["innovation_casus_belli"], attacker_unlocked=True)
    assert big["verdict"] == "closed" and big["counties_to_close"] is None
    king = PF.vassalization_exposure(my_tier=4, my_sub_realm_counties=3, attacker_tier=4,
                                     attacker_innovations=[], attacker_unlocked=True)
    assert king["verdict"] == "closed"
    unread = PF.vassalization_exposure(my_tier=2, my_sub_realm_counties=3, attacker_tier=4,
                                       attacker_innovations=[], attacker_unlocked=None)
    assert unread["verdict"] == "open_if_unlocked"
    with pytest.raises(PF.ForecastInputError):
        PF.vassalization_exposure(my_tier=2, my_sub_realm_counties=None, attacker_tier=4,
                                  attacker_innovations=[], attacker_unlocked=True)
