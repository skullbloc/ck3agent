"""What the seat is told of factions, of wars he joined and of prices, against the game's own rules."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import faction_letters as FL  # noqa: E402
import faction_threshold as FT  # noqa: E402
import news as N  # noqa: E402
import redesign as R  # noqa: E402
import test_ai_veto as TV  # noqa: E402
from test_ireland_walk_replies import run  # noqa: E402

ME, ALLY, FOE = TV.ME, 4001, 4002


def _f(kind, power, **kw):
    return {"faction_id": kw.pop("fid", 1), "type": kind, "power_ratio": power, "discontent": 10.0, "at_war": False, **kw}


def _marked(*rows, hard_rule=False):
    return FT.mark({"factions": list(rows)}, hard_rule)["factions"]


# ── a faction's power, by its own type's rule ────────────────────────────────
def test_peasants_need_no_power_and_are_never_told_as_too_weak_to_demand():
    (f,) = _marked(_f("peasant_faction", 3.0))
    assert f["power_threshold"] == 0 and FT.over(f) is True and FT.per_month(f) > 0
    assert "falls" not in FL.demand_when(f) and "within" in FL.demand_when(f)


def test_the_perk_raises_a_factions_threshold_and_other_factions_lower_it():
    assert _marked(_f("liberty_faction", 90.0))[0]["power_threshold"] == 80
    assert _marked(_f("liberty_faction", 90.0), hard_rule=True)[0]["power_threshold"] == 100
    a, b = _marked(_f("liberty_faction", 74.0), _f("claimant_faction", 20.0, fid=2))
    assert a["power_threshold"] == 75 == b["power_threshold"] and FT.over(a) is False
    a, _b = _marked(_f("liberty_faction", 74.0), _f("claimant_faction", 20.0, fid=2, at_war=True))
    assert a["power_threshold"] == 60 and FT.over(a) is True


def test_a_perk_not_read_gives_a_range_and_no_verdict_inside_it():
    (f,) = _marked(_f("liberty_faction", 90.0), hard_rule=None)
    assert f["power_threshold"] == [80, 100] and FT.over(f) is None and "did not read" in FT.needs_word(f)


def test_full_discontent_can_demand_whatever_the_power():
    (f,) = _marked(_f("liberty_faction", 5.0, discontent=100.0))
    assert FL.demand_when(f) == "its discontent is at 100: it can send its demand at any time"


def test_the_bridges_own_number_is_believed():
    assert _marked(_f("liberty_faction", 90.0, power_threshold=65.0))[0]["power_threshold"] == 65.0
    # a 0 where the type never has one is a faction the game has not worked out yet; for peasants it is the number
    assert _marked(_f("liberty_faction", 90.0, power_threshold=0.0))[0]["power_threshold"] == 80
    assert _marked(_f("peasant_faction", 5.0, power_threshold=0.0))[0]["power_threshold"] == 0


# ── a war he joined is its leader's ──────────────────────────────────────────
def _war(leader, attacker=True, wid=31):
    ids = {"attacker_id": leader, "defender_id": FOE} if attacker else {"attacker_id": FOE, "defender_id": leader}
    return {"war_id": wid, "name": "Claim on Athlone", **ids, "is_attacker": attacker, "cb_type": "claim_cb"}


def _started(war):
    N.reset()
    s1 = TV.snap("1080.01.01", [], wars={"wars": []})
    s2 = TV.snap("1080.03.01", [], wars={"wars": [war]})
    run(N.block(TV.Gw({}), 0, s1, offers_served=False))
    out = run(N.block(TV.Gw({}), 0, s2, offers_served=False))
    N.reset()
    return out["wars_started"][0]


@pytest.mark.parametrize("attacker", [True, False])
def test_a_war_he_joined_names_its_leader_and_one_he_leads_does_not(attacker):
    assert _started(_war(ALLY, attacker))["joined_war_led_by"] == ALLY
    assert "joined_war_led_by" not in _started(_war(ME, attacker))


def _ended(war, outcome):
    N.reset()
    gw = TV.Gw({"query_war_history": {"wars": [{"war_id": war["war_id"], "outcome": outcome, "end_date": "1080.02.20",
                                                "target_titles": []}]}})
    s1 = TV.snap("1080.01.01", [], wars={"wars": [war]})
    s2 = TV.snap("1080.03.01", [], wars={"wars": []})
    run(N.block(gw, 0, s1, offers_served=False))
    out = run(N.block(gw, 0, s2, offers_served=False))
    N.reset()
    return out["wars_ended"][0]


def test_the_end_of_a_war_he_joined_puts_no_price_on_him():
    joined, led = _ended(_war(ALLY), "defender_victory"), _ended(_war(ME), "defender_victory")
    assert joined["joined_war_led_by"] == ALLY and "joined_war_led_by" not in led
    assert "its price is not his" in N.war_end_prestige(dict(joined, _cb="claim_cb"))["basis"]
    assert "its price is not his" not in str(N.war_end_prestige(dict(led, _cb="claim_cb")))


def test_a_lost_war_of_his_ally_is_not_why_he_has_a_liege_unless_his_title_went_with_it():
    row = {"attacker_id": FOE, "defender_id": ALLY, "my_side": "defender", "outcome": "attacker_victory", "war_id": 31,
           "name": "W", "end_date": "1080.02.20", "joined_war_led_by": ALLY}
    out = N.liege_cause({"from": 0, "to": FOE}, {"wars_ended": [row], "titles_lost": []}, {}, {"date": "1080.03.01"})
    assert "cause_unread" in out
    lost = [{"how": "war 31 ended attacker_victory", "key": "k_x", "title_id": 1}]
    out = N.liege_cause({"from": 0, "to": FOE}, {"wars_ended": [row], "titles_lost": lost}, {}, {"date": "1080.03.01"})
    assert out["cause"] == "war" and f"led by {ALLY}" in out["how"]


def test_the_open_wars_count_as_his_offensives_only_when_he_leads():
    assert R.joined_war(_war(ALLY), ME) == {"joined_war_led_by": ALLY}
    assert R.joined_war(_war(ME), ME) == {} == R.joined_war({}, ME)


# ── prices and shares, with what moves them ──────────────────────────────────
def test_the_land_a_creation_needs_says_what_lowers_it():
    t = R.MINT_DEJURE_RULE
    assert "high legitimacy needs 15, 20 or 25 points less" in t and "what the game asks of yours now" in t and len(t) < 300
