"""A war's stance is told only as what the seat has set itself: none here, so "not set by you".

What the game's AI means to do with the ruler's armies is on no window. The view neither asks the bridge for it nor says
that the AI has planned or not; what a player sees on the map, the sieges and the occupation, stays.
"""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
R = pytest.importorskip("redesign")
import army_orders as AO  # noqa: E402
import reply_fields as F  # noqa: E402

ME, ENEMY, WAR = 12015, 10465, 10


def view(occupation=0, sieges=(), mine=ME):
    asked = []

    class GW:
        async def read(self, verb, params):
            asked.append(verb)
            if verb == "get_active_wars":
                return {"wars": [{"war_id": WAR, "name": "W", "is_attacker": True,
                                  "attacker_id": ME, "defender_id": ENEMY, "war_score": 0}]}
            if verb == "query_war_score_breakdown":
                return {"occupation_atk": occupation}
            if verb == "query_wars":
                return {"wars": [{"war_id": WAR, "sieges": list(sieges)}]}
            if verb == "query_war_stance":
                return {"wars": [{"war_id": WAR, "stance": "attacker_offensive", "stance_known": True, "will_siege": True}]}
            return {}

        async def read_many(self, reqs):
            return [await self.read(a, p) for a, p in reqs]

        def game(self):
            return {"tick": 1}
    return asyncio.run(R._war_stance_view(GW(), mine)), asked


def test_the_plan_of_his_ai_is_not_asked_and_not_told():
    for occupation in (0, 40):
        got, asked = view(occupation)
        row = got["wars"][0]
        assert row["stance"] == R.STANCE_NOT_SET == "not set by you"
        assert "query_war_stance" not in asked
        said = json.dumps(got)
        for word in ("will_siege", "stance_source", "stance_unread", "attacker_offensive", "attacker_not_sieging", "planned"):
            assert word not in said, word


def test_the_bridges_reply_on_it_loses_the_plan_too():
    got = F.cut("query_war_stance", {"success": True, "ai_enabled": True, "wars": [
        {"war_id": WAR, "stance": "attacker_offensive", "will_siege": True, "stuck": False, "advice": "wait"}]})
    assert got == {"success": True, "ai_enabled": True, "wars": [{"war_id": WAR}]}


def test_a_siege_of_his_now_is_told():
    siege = {"holding_title_id": 470, "besieger_side": "attacker", "status": "progressing", "eta_days": 90,
             "progress_needed_max": 100.0}
    row = view(0, [siege])[0]["wars"][0]
    assert row["sieges"][0]["holding_title_id"] == 470
    assert "no_siege_lever" not in [x["code"] for x in row["limitations"]]


@pytest.mark.parametrize("orders,hold,has,has_not", [
    ("", "", "no lever here makes it", "action=move"),
    ("1", "", "off again within a day", "no lever here"),
    ("1", "1", "action=hold", "no lever here"),
    ("", "1", "no lever here makes it", "action=move")])
def test_no_siege_says_what_the_army_switches_let_him_do(monkeypatch, orders, hold, has, has_not):
    monkeypatch.setenv(AO.ENV_ORDERS, orders)
    monkeypatch.setenv(AO.ENV_HOLD, hold)
    row = view()[0]["wars"][0]
    said = next(x["detail"] for x in row["limitations"] if x["code"] == "no_siege_lever")
    assert has in said and has_not not in said and "call_ally" in said


def test_who_commands_and_who_moves_follow_the_switches():
    off, on = {}, {AO.ENV_ORDERS: "1"}
    assert "not commanded directly" in AO.who_moves(off) and "do intent army" not in AO.who_commands(off)
    for said in (AO.who_moves(on), AO.who_commands(on)):
        assert "disband" in said and "move it" in said and "raiding" in said and "not commanded directly" not in said
        assert "drops the AI's own move orders" not in said
    assert "drops the AI's own move orders" in AO.who_moves({AO.ENV_ORDERS: "1", AO.ENV_HOLD: "1"})
