"""A type of men-at-arms stands as open, refused or not asked by the game's own check of the recruit."""
import asyncio

import pytest

import redesign as R
from test_declaration_price_and_strength import Gw, ME

TYPES = {"success": True, "government": "feudal_government", "currency": "gold", "gold": 10, "regiment_refs": {"personal": 0},
         "types": [{"maa_type": t, "recruit_cost": 50.0, "price": 50.0, "currency": "gold", "affordable": False, "fielded_regiments": 0}
                   for t in ("bowmen", "armored_footmen", "huscarl", "light_footmen", "pikemen_unit")]}


def row(t, yes, words=""):
    return {"maa_type": t, "success": True, "recruitable": yes, "game_reason": words}


CHECK = {"success": True, "rows": [row("bowmen", True), row("armored_footmen", True), row("huscarl", True), row("light_footmen", False, "Missing gold 40"),
                                   {"maa_type": "pikemen_unit", "success": False, "reason": "check_crashed"}]}


def listed(check):
    res = asyncio.run(R.do_impl(Gw({"query_maa_types": TYPES, "query_maa_check": check}), action_class="men_at_arms", character_id=ME))["result"]
    return {r["do_call"]["args"]["args"]["maa_type"]: (part, r) for part in ("available", "unchecked", "unavailable") for r in res.get(part) or []}


def test_three_states_and_no_fourth():
    got = listed(CHECK)
    assert {t: p for t, (p, _r) in got.items()} == {"bowmen": "available", "armored_footmen": "available", "huscarl": "unavailable",
                                                     "light_footmen": "unavailable", "pikemen_unit": "unchecked"}
    assert "Missing gold 40" in str(got["light_footmen"][1]["blocked"]) and "the game refuses" in str(got["light_footmen"][1]["blocked"])
    assert "own check passes it" in str(got["huscarl"][1]["blocked"])


@pytest.mark.parametrize("check", [None, {"success": False, "reason": "x"}, dict(CHECK, degraded=True)])
def test_a_check_that_did_not_answer_is_no_no_of_the_games(check):
    got = listed(check)
    assert "the game refuses" not in str(got) and got["light_footmen"][0] == "unchecked"


@pytest.mark.parametrize("mt, sent, words", [("bowmen", True, ""), ("armored_footmen", True, ""), ("huscarl", False, "check passes it"),
                                            ("light_footmen", False, "Missing gold 40")])
def test_the_send_is_judged_by_the_same_check(mt, sent, words):
    got = asyncio.run(R._unchecked_lever_guard(Gw({"query_maa_types": TYPES, "query_maa_check": CHECK}), "men_at_arms", ME, {"maa_type": mt}))
    assert (got is None) is sent and words in str(got)
