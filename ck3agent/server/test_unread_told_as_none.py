"""A war, a faction, an interaction or a company that did not read is not told as none; the wars, ids and bridge are test_unread_and_pairs'."""
import asyncio
import json

import pytest

import mcp_server as M
import proposals as P
import redesign as R
import test_proposals as TP
import test_unread_and_pairs as T

ME, HIM = T.ME, T.HIM
seat_env = TP.seat_env                      # the proposals fixture (autouse there, asked for by name here)
WAR = {"war_id": 3, "name": "w", "active": True, "cb_type": "county_conquest_cb", "primary_attacker": ME,
       "primary_defender": HIM, "attackers": [ME], "defenders": [HIM], "target_titles": [77]}


def _silent(_p):
    raise TimeoutError("no reply")


def _ask(world, args, monkeypatch):
    bridge, state = T.Bridge(world), M.BridgeState()
    state.connected, state._client = True, type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", bridge.raw)
    monkeypatch.setattr(M, "_get_state", lambda: state)
    monkeypatch.setattr(M, "_REFUSALS", type(M._REFUSALS)())
    monkeypatch.setattr(R, "DRAIN_SCHEDULE_S", (0.0,))
    out = asyncio.run(M.mcp.call_tool("do", args))
    parts = out[0] if isinstance(out, tuple) else out
    return json.loads("".join(getattr(c, "text", "") for c in parts)), bridge.sent


def _world(**over):
    return {"get_bridge_state": {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]},
            "get_controlled_roster": {"success": True, "roster": [ME]},
            "get_tick_info": {"success": True, "tick": 1, "game_date": "1070.1.1", "paused": True},
            "query_character": lambda p: {"success": True, "id": p.get("character_id"), "name": "N", "alive": True},
            **over}


FAILED = [pytest.param(_silent, id="silent"), pytest.param(dict(T.FAULT), id="fault")]


@pytest.mark.parametrize("args", [{"war_id": 3, "terms": "white_peace"}, {"war_id": 3, "terms": "white_peace", "check": True}])
def test_a_war_list_that_reads_finds_the_war(args, monkeypatch):
    env, _ = _ask(_world(query_wars={"success": True, "wars": [WAR]}),
                  {"intent": "make_peace", "character_id": ME, "args": args}, monkeypatch)
    assert (env.get("blocked") or {}).get("gate") != "war_not_found"


@pytest.mark.parametrize("failed", FAILED)
@pytest.mark.parametrize("intent,args", [("make_peace", {"war_id": 3, "terms": "white_peace"}),
                                         ("call_ally", {"war_id": 3, "ally_id": T.THIRD})])
def test_an_unread_war_list_is_not_told_as_no_war(intent, args, failed, monkeypatch):
    env, sent = _ask(_world(query_wars=failed), {"intent": intent, "character_id": ME, "args": args}, monkeypatch)
    assert "query_wars" in [a for a, _ in sent]
    blocked = env.get("blocked") or {}
    assert "no active war" not in str(blocked.get("summary")) and blocked.get("retry") != "never"


def test_an_accepted_peace_is_not_applied_on_an_unread_war_list():
    class Gw:
        async def read(self, action, params=None):
            return {}                       # what mcp_server's gateway answers for a read that timed out
    item = {"class": P.CLASS_PEACE, "actor_id": HIM, "_war": {"war_id": 3}}
    assert asyncio.run(P._accept_landed(Gw(), item, ME)) is R.UNREAD


def test_an_unread_faction_list_is_not_told_as_no_faction(monkeypatch):
    env, _ = _ask(_world(query_joinable_factions=_silent),
                  {"intent": "faction", "character_id": ME, "args": {"action": "join", "faction_id": 4}}, monkeypatch)
    assert (env.get("blocked") or {}).get("raw_reason") != "not_your_faction"


@pytest.mark.parametrize("failed", FAILED)
def test_an_unread_interaction_list_is_said(failed, monkeypatch):
    env, _ = _ask(_world(list_interactions=failed), {"action_class": "interactions", "character_id": ME}, monkeypatch)
    assert env.get("warnings") or env.get("errors") or not env.get("ok")


def test_a_company_without_a_regiment_read_has_no_price(monkeypatch):
    purse = lambda p: {"success": True, "id": p.get("character_id"), "name": "N", "alive": True, "gold": 0.0,
                       "ruler_tier": 3,
                       "income_breakdown": {"total_monthly": 1.0}}
    env, _ = _ask(_world(query_character=purse, query_realm={"success": True, "realm_total_counties": 5},
                       query_maa_types={"success": True, "types": []}, query_hireable_mercenaries={
        "success": True, "actor_id": ME, "companies": [{"company_id": 9, "label": "Merc", "troops": 1000, "regiments": [],
                                                        "hired_by": None, "cost": None, "in_range": True}], "count": 1}),
        {"action_class": "mercenaries", "character_id": ME}, monkeypatch)
    (row,) = env["result"].get("available") or env["result"].get("unchecked")
    assert row["troops"] == 1000 and (row["price_estimate"], row["affordable"]) != (0.0, True)
