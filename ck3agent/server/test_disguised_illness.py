"""Two rules of what a reply may say.

1. One state of a character that the game shows under another's name and picture reaches the seat by its own key.

`early_great_pox` is the great pox in its first 60 to 150 days. The game shows it as lover's pox: the same name, the same
words, the same picture (common/traits/00_traits.txt "Great pox, but looks like lover's pox", localization
trait_early_great_pox "$trait_lovers_pox$", events/health_events.txt health.1009 "hidden as lover's pox"). Every trait list
names it. The tests below are the pair of worlds: a man with lover's pox, and the same man with the disguised one.

2. discover(what="acceptance") answers sendable, with the call to make, where do() refuses that call on a war it reads and
the other did not."""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402

GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
ME, HIM = 39445, 38660
#: What the bridge writes for each of the two (query_handlers.cpp, the profile's traits): ids, flags and chances as a live
#: read had them
POX = {"lovers_pox": {"id": 113, "name": "lovers_pox", "category": "health", "flags": 7204, "is_genetic": False, "inherit_chance": 10},
       "early_great_pox": {"id": 112, "name": "early_great_pox", "category": "health", "flags": 4132, "is_genetic": False, "inherit_chance": 0}}


def seen(monkeypatch, pox, tool, args):
    async def raw(state, action, params, timeout=0):
        p = dict(params or {})
        if action == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        if action == "query_character":
            who = int(p.get("character_id") or ME)
            return {"success": True, "id": who, "alive": True, "name": f"N{who}", "age": 30, "faith_key": "catholic", "has_realm": True,
                    "gold": 100.0, "liege_id": 0, "top_liege_id": who, "traits": [POX[pox]]}
        if action == "search_characters":
            return {"success": True, "scanned": 2, "matched": 1, "returned": 1,
                    "characters": [{"id": HIM, "name": "N", "is_dead": False, "is_ruler": True, "traits": [pox]}]}
        return {"success": True}
    state = M.BridgeState()
    state.connected = True
    state._client = type("Client", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: state)
    out = asyncio.run(M.mcp.call_tool(tool, args))
    return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))["result"]


@pytest.mark.parametrize("tool,args", [
    ("query", {"domain": "character", "character_id": HIM}),
    ("query", {"domain": "characters"}),
    ("inspect", {"subject": "character", "character_id": HIM}),
    ("query", {"domain": "character", "character_id": ME}),
])
def test_a_man_with_the_disguised_great_pox_reads_as_one_with_lovers_pox(monkeypatch, tool, args):
    assert seen(monkeypatch, "early_great_pox", tool, args) == seen(monkeypatch, "lovers_pox", tool, args)


@pytest.mark.skipif(not GAME.is_dir(), reason="no game files here")
def test_the_game_shows_the_two_under_one_name_and_no_other_pair_without_a_mark():
    """Enumerated over every trait: the traits that share a shown name are this pair and three inborn illnesses, and
    those the tooltip tells apart (`genetic = yes`, the line "This Trait is congenital")."""
    loc = dict(re.findall(r'^ (trait_\w+):\d* "(.*)"', (GAME / "localization/english/traits_l_english.yml").read_text("utf-8-sig"), re.M))
    text = re.sub(r"#.*", "", (GAME / "common/traits/00_traits.txt").read_text("utf-8-sig"))
    traits = dict(re.findall(r"^(\w+) = \{(.*?)^\}", text, re.M | re.S))
    same = {(k, m[1]) for k in traits for m in [re.fullmatch(r"\$trait_(\w+)\$", loc.get(f"trait_{k}", ""))]
            if m and m[1] in traits}          # $trait_track_...$ is the name of the trait's own track
    assert ("early_great_pox", "lovers_pox") in same
    assert {k for k, _ in same if "genetic = yes" not in traits[k]} == {"early_great_pox"}


@pytest.mark.parametrize("interaction,wars", [
    ("execute_prisoner_interaction", [{"war_id": 5, "cb_type": "fp3_free_house_member_cb", "attacker_id": HIM, "defender_id": ME}]),
    ("convert_at_war_interaction", [{"war_id": 5, "cb_type": "religious_war", "attacker_id": HIM, "defender_id": ME},
                                    {"war_id": 6, "cb_type": "religious_war", "attacker_id": 70001, "defender_id": ME}]),
])
def test_acceptance_does_not_call_sendable_what_the_send_refuses(monkeypatch, interaction, wars):
    asked = []

    async def raw(state, action, params, timeout=0):
        asked.append(action)
        if action == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        if action == "query_interaction_check":
            return {"success": True, "result": {"results": [{"target_id": HIM, "sendable": True, "answer": "yes"}]}}
        if action == "get_active_wars":
            return {"success": True, "wars": wars}
        if action == "query_trigger_result":
            return {"success": True, "results": [{"slot": 0, "result": True}]}
        return {"success": True}
    state = M.BridgeState()
    state.connected = True
    state._client = type("Client", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: state)

    def call(tool, args):
        out = asyncio.run(M.mcp.call_tool(tool, args))
        return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))
    told = call("discover", {"what": "acceptance", "interaction_type": interaction, "target_id": HIM, "character_id": ME})["result"]
    read_wars = "get_active_wars" in asked
    sent = call("do", {"intent": "interact", "character_id": ME, "args": {"interaction": interaction, "target_id": HIM}})
    if sent["ok"] or "send_interaction" in asked:
        pytest.fail("the send was not refused: this test no longer describes the toolkit")
    assert read_wars or not told.get("sendable")


def test_the_disguise_holds_in_any_text_and_on_the_event_that_starts_it():
    import faction_letters as FL
    import parity_reads as P
    said = P.received("query_event_rules", {}, {"success": True, "picks": [{"event": "health.1012", "options": ["health.1012.a", "health.10120"],
                                                                            "why": "x early_great_pox y"}]}, [ME])
    assert said["picks"] == [{"event": "health.1008", "why": "x lovers_pox y"}]
    assert FL.window_shut("health.1008") and FL.window_shut("health.1012")      # a rule on either would tell them apart
    whole = {"success": True, "traits": [POX["early_great_pox"], POX["lovers_pox"]]}
    rows = [{k: v for k, v in r.items() if k not in ("flags", "inherit_chance")} for r in whole["traits"]]
    assert P.received("query_trait_db", {}, whole, [ME])["traits"] == rows      # the list of every trait is about nobody
