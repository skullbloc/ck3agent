"""No reply calls an act ready which nothing asked in full, through the real MCP server with a recording
stand-in bridge."""
import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402

GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
ME = 31762
#: prestige = { value = convert_to_local_culture_base_cost ... } (10_culture_conversion_decisions.txt); gold =
#: medium_gold_value and a cooldown (00_lifestyle_decisions.txt)
PRICED = ("convert_to_local_culture_decision", "commission_epic_decision")
EVENT, OPTION = "coronation_events.0100", "coronation_events.0100.alliances"


def _call(monkeypatch, tool, args):
    async def raw(state, action, params, timeout=0):
        p = params or {}
        if action == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME,
                                                   "claimed_character_ids": [ME]}]}
        if action == "query_character":
            return {"success": True, "id": ME, "name": "Murchad", "alive": True, "gold": 12.0, "prestige": 0.0}
        if action in ("list_decisions_annotated", "list_valid_decisions"):
            # what dv_read_cost (query_handlers.cpp) makes of a price given by a formula: the slot has parts
            # (count 3) and no literal default (0), so "no cost", affordable, available
            return {"success": True, "action": "list_decisions", "character_id": ME, "considered": 2, "partial": False, "unmatched": [],
                    "current": {"gold": 12.0, "piety": 5.0, "prestige": 0.0}, "count": len(p.get("decisions") or []),
                    "decisions": [{"name": n, "hash": 1, "shown": True, "valid": True, "ai_potential": True,
                                   "cost_ok": True, "afford_ok": True, "available": True, "failures": [], "cost": {}}
                                  for n in p.get("decisions") or []]}
        if action == "query_event_rules":
            one = {"index": 0, "key": OPTION}
            return {"success": True, "seats": [{"character_id": ME, "rules": []}],
                    "picks": [{"character_id": ME, "event": EVENT, "date": "1070.1.1", "ai_pick": one, "applied": one,
                               "options": [OPTION, "coronation_events.0100.opt_out"], "gold": 50.0}]}
        return {"success": True}
    state = M.BridgeState()
    state.connected, state._client = True, type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: state)
    out = asyncio.run(M.mcp.call_tool(tool, args))
    return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))


def test_a_decision_whose_price_nobody_read_is_not_available(monkeypatch):
    res = _call(monkeypatch, "do", {"action_class": "decisions", "character_id": ME, "candidates": list(PRICED)})["result"]
    ready = json.dumps([r for r in res["available"] if not r.get("not_checked")])
    assert [n for n in PRICED if n in ready] == []


def test_discover_calls_no_decision_available_whose_price_nobody_read(monkeypatch):
    res = _call(monkeypatch, "discover", {"what": "valid_decisions", "character_id": ME, "decisions": list(PRICED)})["result"]
    assert [d["name"] for d in res["decisions"] if d.get("available") is True] == []


@pytest.mark.skipif(not GAME.is_dir(), reason="needs the game's files")
def test_the_call_a_recorded_event_offers_is_one_this_toolkit_takes(monkeypatch):
    row = _call(monkeypatch, "do", {"intent": "event_rule", "character_id": ME, "args": {"op": "list"}})["result"]["picks"][0]
    offered = row.get("next")
    if offered:
        out = _call(monkeypatch, offered["tool"], {**offered["args"], "character_id": ME})
        assert (out.get("blocked") or {}).get("raw_reason") != "option_not_for_a_player"


@pytest.mark.skipif(not GAME.is_dir(), reason="needs the game's files")
def test_what_a_decisions_verdict_leaves_out_is_read_from_its_file():
    import event_prices as E
    import ruler_health as H
    for name in PRICED + tuple(H.STRESS_DECISIONS):
        assert E.decision_unasked(name)
    assert "wait" in E.decision_unasked("commission_epic_decision") and "pay" in E.decision_unasked("commission_epic_decision")
    assert E.decision_unasked("no_such_decision_at_all")                    # not read is not nothing
    said = {k: E.decision_unasked(k) for k in E.decision_keys()}
    print(sum(1 for v in said.values() if not v), "of", len(said), "are asked in full")
    assert 0 < sum(1 for v in said.values() if not v) < len(said)           # the control: some are asked in full


@pytest.mark.skipif(not GAME.is_dir(), reason="needs the game's files")
def test_control_a_decision_asked_in_full_is_available(monkeypatch):
    import ai_terms
    import event_prices as E
    full = [k for k in sorted(E.decision_keys()) if not E.decision_unasked(k) and not ai_terms.closed_decision(k)][:1]
    res = _call(monkeypatch, "do", {"action_class": "decisions", "character_id": ME, "candidates": full})["result"]
    assert full and [r["label"] for r in res["available"]] == full and not res.get("unchecked")


def test_a_feast_with_the_purse_unread_is_not_called_available():
    import activities as A
    marks = ["FEAST_CAN_HOST"]
    ready, _no, unchecked = A._rows(marks, None, 3)
    assert not ready and [r["activity"] for r in unchecked] == ["feast"] and "purse" in unchecked[0]["not_checked"]
    ready, _no, unchecked = A._rows(marks, {"short_term": 5000.0}, 3)
    assert [r["activity"] for r in ready] == ["feast"] and not unchecked


def test_a_host_order_with_the_purse_unread_still_goes_to_the_game():
    import activities as A
    import redesign as R

    class Gw:
        health = {}
        sent = []

        def game(self):
            return {}

        async def read(self, action, params=None):
            return {"error": "timeout"}

        async def write(self, action, params=None):
            self.sent.append((action, params))
            return {"success": True, "guard": "ran", "marks": ["FEAST_CAN_HOST"], "errors": [], "token": "t"}
    gw = Gw()
    out = asyncio.run(A.do_host_activity(gw, {"activity": "feast"}, ME, {"id": ME}))
    assert out["tool"] == "do" and gw.sent and R
