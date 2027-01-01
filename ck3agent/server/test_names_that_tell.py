"""What a KEY tells the seat where the game's own text tells a player less. Real MCP server, recording
stand-in bridge; each world pair differs only in what no screen shows."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402

ME, HIS_VASSAL, NEIGHBOUR = 39445, 38660, 70001


def _call(monkeypatch, tool, args, answers):
    async def raw(state, action, params, timeout=0):
        p = dict(params or {})
        if action == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        if action == "query_character":
            who = int(p.get("character_id") or ME)
            liege = NEIGHBOUR if who == HIS_VASSAL else 0
            return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "primary_title_id": who % 1000,
                    "has_realm": True, "age": 30, "liege_id": liege, "top_liege_id": liege or who}
        if action not in answers:
            return {"success": True}
        return answers[action]
    state = M.BridgeState()
    state.connected = True
    state._client = type("Client", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: state)
    out = asyncio.run(M.mcp.call_tool(tool, args))
    return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))


def _picks(event):
    """The carpet as the bridge records it. Both events name the same two options (intrigue_scheme_ongoing.5015.a/.b)."""
    return {"query_event_rules": {"success": True, "hook_installed": True, "seats": [{"character_id": ME, "rules": []}], "picks": [
        {"seq": 1, "date": "1070.3.1", "character_id": ME, "event": event, "ai_pick": {"index": 0, "option": "intrigue_scheme_ongoing.5015.a"},
         "applied": {"index": 0, "option": "intrigue_scheme_ongoing.5015.a"},
         "options": ["intrigue_scheme_ongoing.5015.a", "intrigue_scheme_ongoing.5015.b"]}]}}


def test_the_gift_of_a_carpet_does_not_say_whether_a_murder_scheme_sent_it(monkeypatch):
    """intrigue_scheme_ongoing.5015 is the murderer's carpet, yearly.4051 the honest one, with the same title, text and options:
    "triggered here so you can't know for sure if someone has a scheme towards you" (common/on_action/yearly_on_actions.txt:2728)."""
    args = {"intent": "event_rule", "character_id": ME, "args": {"op": "list"}}
    honest = _call(monkeypatch, "do", args, _picks("yearly.4051"))["result"]
    murder = _call(monkeypatch, "do", args, _picks("intrigue_scheme_ongoing.5015"))["result"]
    assert honest["picks"] and murder["picks"]
    assert honest["picks"] == murder["picks"]


@pytest.mark.parametrize("key,shown", [("lover_abandoned_me_opinion", "Abandoned Me"), ("murder_partner_opinion", "Mischievous")])
def test_a_vassals_reason_does_not_say_more_than_its_text(monkeypatch, key, shown):
    """A foreign vassal's opinion of his own liege, which his window shows: the tooltip prints the reason's text, the reply its key."""
    said = _call(monkeypatch, "query", {"domain": "opinion_breakdown", "character_id": HIS_VASSAL, "target_id": NEIGHBOUR}, {
        "query_opinion_breakdown": {"success": True, "total_opinion": -20, "modifier_count": 1, "active_modifiers": [
            {"value": -20, "base_value": -30, "modifier": key, "decaying": True, "start_date": "1069.1.1", "end_date": "1079.1.1"}]}})
    text = json.dumps(said)
    assert "-20" in text
    assert key not in text, f"a player reads only {shown!r}"
