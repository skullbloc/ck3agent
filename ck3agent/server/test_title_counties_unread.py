"""A title to create whose counties did not read, or that has none, is not one that can be created now. Through the real MCP
server with a recording stand-in bridge. The game's own check passes a kingdom or empire at no counties
(bridge/src/intent_dispatch.cpp), so the counties are the bridge's own bar, and it refuses."""
import asyncio

import pytest

import mcp_server as M
import redesign as R
from test_ai_terms import ME, Rig

COST = {"success": True, "engine_valid": True, "engine_reasons": [],
        "price": {"known": True, "currency": "gold", "cost": 300.0, "have": 500.0, "affordable": True}}
#: What query_dejure_progress can answer when it has no count; the last is the bridge's own reply (query_handlers.cpp)
NOT_READ = {
    "nothing": {},
    "refused": {"success": False, "error": "boom"},
    "late": {"error": "timeout"},
    "degraded": {"success": True, "degraded": True, "held": 0, "total": 0},
    "ruler unresolved": {"title_id": -1, "held": 0, "total": 0, "fraction": 0.0, "error": "character_unresolved"},
}
TITULAR = {"character_id": ME, "title_id": 13, "held": 0, "total": 0, "fraction": 0.0}


def world(monkeypatch, counties):
    rig = Rig(monkeypatch)
    base = M._send_raw

    async def raw(state, action, params, timeout=0):
        if action == "query_create_title_cost":
            return dict(COST)
        if action == "query_dejure_progress":
            return dict(counties)
        return await base(state, action, params, timeout)
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


def listed(rig, key):
    res = rig.call("do", {"action_class": "formable_titles", "character_id": ME, "candidates": [key]})["result"]
    return [where for where in ("available", "unchecked", "unavailable") if res.get(where)], res


@pytest.mark.parametrize("held,where", [(30, "available"), (3, "unavailable")])
def test_control_the_counties_decide_when_they_are_read(monkeypatch, held, where):
    got, _ = listed(world(monkeypatch, {"success": True, "held": held, "total": 33}), "k_ireland")
    assert got == [where]


@pytest.mark.parametrize("key", ["k_ireland", "e_britannia"])
@pytest.mark.parametrize("why", sorted(NOT_READ))
def test_a_title_whose_counties_did_not_read_is_not_available(monkeypatch, key, why):
    got, _ = listed(world(monkeypatch, NOT_READ[why]), key)
    assert "available" not in got


def test_a_title_with_no_counties_which_the_bridge_always_refuses_is_not_available(monkeypatch):
    got, _ = listed(world(monkeypatch, TITULAR), "k_danelaw")
    assert "available" not in got


@pytest.mark.parametrize("why", sorted(NOT_READ))
def test_observe_does_not_call_it_creatable_now(monkeypatch, why):
    world(monkeypatch, NOT_READ[why])
    block = asyncio.run(R.next_title_block(M._get_gateway(), ME, {"primary_title_key": "d_meath"},
                                           {"held_titles": [{"key": "d_meath", "de_jure_parent_key": "k_ireland"}]}))
    assert block["title"] == "k_ireland" and block["creatable_now"] is not True
