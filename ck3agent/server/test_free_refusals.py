"""Two standing levers and an accepted offer that would spare the seat's ruler what a player in his place must bear: refused,
through the real MCP server with a recording stand-in bridge, with the game's own files that say so."""
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402
from test_ai_terms import GAME, HIM, ME, THIRD, Rig, _blocks, needs_game  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _block(path, key):
    return _blocks((GAME / path).read_text(encoding="utf-8-sig", errors="replace"))[key]


def _sent(rig, action):
    return [p for a, p in rig.sent if a == action]


# -- 1. a call to war dropped before it is answered ---------------------------------------------------------------------

def test_no_veto_drops_another_rulers_call_to_war(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("ai_veto", {"op": "set", "what": "call_in"})
    assert _sent(rig, "set_ai_veto") == []


def test_control_a_veto_of_his_own_ais_spending_is_sent(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("ai_veto", {"op": "set", "what": "mercenary"})
    assert [p["what"] for p in _sent(rig, "set_ai_veto")] == ["mercenary"]


def test_the_bridge_drops_the_call_of_an_ally_whose_recipient_is_the_seats_ruler():
    h = (ROOT / "bridge/include/ai_veto.h").read_text()
    keys = re.search(r"kCallInKeys\[kCallInCount\] = \{(.*?)\}", h, re.S)[1]
    assert set(re.findall(r'"(\w+)"', keys)) == {
        "call_ally_interaction", "call_house_member_to_war_interaction", "call_dynasty_member_to_war_interaction"}


@needs_game
def test_the_game_makes_a_player_pay_for_refusing_an_ally():
    call = _block("common/character_interactions/00_alliance.txt", "call_ally_interaction")
    no = _blocks(call)["on_decline"]
    assert "major_prestige_loss" in no and "massive_prestige_loss" in no
    assert "rejected_call_to_offensive_war" in no and "rejected_call_to_defensive_war" in no


# -- 2. the standing policy that keeps him out of factions ---------------------------------------------------------------

def test_no_policy_keeps_him_out_of_a_faction_a_hook_forces_him_into(monkeypatch):
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def with_the_mod(state, action, params, timeout=0):
        out = await plain(state, action, params, timeout)
        return {"success": True, "mod_enabled": True, "policies": {}} if action == "query_script_log" else out
    monkeypatch.setattr(M, "_send_raw", with_the_mod)
    rig.do("set_policy", {"policy": "stay_out_of_liege_factions", "on": True})
    assert [p for p in _sent(rig, "script_action") if p.get("template") == "set_policy"] == []


def test_the_policys_event_bars_him_and_leaves_without_asking_whether_he_may():
    ev = (ROOT / "ck3agent/policy_mod/ck3agent_policies/events/ck3agent_policy_events.txt").read_text(encoding="utf-8-sig")
    ev = re.sub(r"#.*", "", ev)
    assert "flag = joining_faction_block" in ev and "leave_faction = scope:ck3a_faction" in ev
    assert "is_forced_into_faction" not in ev and "faction_is_at_war" not in ev


@needs_game
def test_the_game_forces_a_player_whom_a_hook_binds_and_the_flag_bars_that():
    force = _block("common/character_interactions/00_faction_interactions.txt", "force_join_faction_interaction")
    assert re.search(r"auto_accept\s*=\s*yes", force) and "join_faction_forced" in force and "years = 10" in force
    assert "can_join_faction = scope:actor.joined_faction" in force
    rule = _block("common/scripted_rules/00_rules.txt", "passes_faction_hard_block")
    assert "NOT = { has_character_flag = joining_faction_block }" in rule
    words = (GAME / "localization/english/gui/factions_view_l_english.yml").read_text(encoding="utf-8-sig")
    assert "FACTION_CANT_LEAVE_FORCED" in words and "FACTION_CANT_LEAVE_AT_WAR" in words


# -- 3. an offered marriage to one of no house, accepted for the ruler himself -------------------------------------------

def _with_the_queue(monkeypatch):
    """The proposal queue declared and loaded, one marriage offer listed: the ruler himself to a character of no house."""
    import proposals as P
    monkeypatch.setenv(P.MOD_ENV, P.MOD_DECLARED)
    offer = {"id": 7, "kind": "arrange_marriage_interaction", "class": "marriage", "actor_id": HIM, "recipient_id": ME,
             "secondary_actor_id": THIRD, "secondary_recipient_id": ME}
    monkeypatch.setitem(P.state().last_list, ME, {7: offer})
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        out = await plain(state, action, params, timeout)
        if action == "query_script_log":
            return {"success": True, "mod_enabled": True, "proposal_mod_enabled": True, "policies": {}, "proposal_lines": []}
        if action == "query_character" and int(params.get("character_id") or 0) == THIRD:
            return {**out, "house_id": 0, "dynasty_id": 0}
        return out
    monkeypatch.setattr(M, "_send_raw", raw)


def test_control_the_same_match_sent_as_an_interaction_is_refused(monkeypatch):
    rig = Rig(monkeypatch)
    _with_the_queue(monkeypatch)
    said = rig.do("interact", {"interaction": "arrange_marriage_interaction", "target_id": HIM,
                               "secondary_actor_id": ME, "secondary_recipient_id": THIRD})
    assert _sent(rig, "send_interaction") == [] and "no house" in str(said)


def test_an_offered_match_with_one_of_no_house_is_not_accepted_for_the_ruler_himself(monkeypatch):
    rig = Rig(monkeypatch)
    _with_the_queue(monkeypatch)
    rig.do("answer_proposal", {"proposal_id": 7, "answer": "accept"})
    assert [p for p in _sent(rig, "script_action") if p.get("template") == "proposal_answer"] == []


@needs_game
def test_the_game_takes_far_less_legitimacy_from_an_ai_ruler_for_that_match():
    t = (GAME / "common/scripted_effects/00_marriage_interaction_effects.txt").read_text(encoding="utf-8-sig")
    body = " ".join(re.sub(r"#.*", "", _blocks(t)["marriage_interaction_on_accept_effect"]).split())
    for me, spouse, ruler in (("secondary_actor", "secondary_recipient", "puppet_or_actor"), ("secondary_recipient", "secondary_actor", "recipient")):
        his = body[body.index(f"this = scope:{me} scope:{spouse} = {{ is_lowborn = yes }}"):]
        his = his[:his.index("else_if")]
        assert re.search(rf"limit = \{{ is_ai = no \}}.{{0,200}}multiply = scope:{ruler}\.primary_title\.tier", his), me
        assert "lowborn_legitimacy_cooldown" in his, me


def test_control_an_offered_match_with_one_of_a_house_is_accepted(monkeypatch):
    import proposals as P
    rig = Rig(monkeypatch)
    _with_the_queue(monkeypatch)
    P.state().last_list[ME][7]["secondary_actor_id"] = HIM
    rig.do("answer_proposal", {"proposal_id": 7, "answer": "accept"})
    assert [p for p in _sent(rig, "script_action") if p.get("template") == "proposal_answer"]


@pytest.mark.parametrize("action,params", [
    ("set_ai_veto", {"character_id": ME, "op": "set", "what": "call_in"}),
    ("script_action", {"template": "set_policy", "actor_id": ME, "policy": "stay_out_of_liege_factions"}),
    ("script_action", {"template": "proposal_policy", "actor_id": ME, "class": "marriage", "answer": "accept"})])
def test_the_door_sends_none_of_them_whoever_asks(monkeypatch, action, params):
    import asyncio
    rig = Rig(monkeypatch)
    out = asyncio.run(M._send_and_wait(rig.state, action, params))
    assert out["reason"] == "not_a_player_action" and not _sent(rig, action)


def test_a_veto_of_calls_a_save_holds_can_be_taken_away_and_no_reply_offers_one(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("ai_veto", {"op": "clear", "what": "call_in"})
    assert [p["op"] for p in _sent(rig, "set_ai_veto")] == ["clear"]
    said = rig.do("set_policy", {"policy": "proposals", "class": "marriage", "answer": "accept"})
    assert said["ok"] is False


@pytest.mark.parametrize("what", ("set",))
def test_the_refusal_says_why(monkeypatch, what):
    said = Rig(monkeypatch).do("ai_veto", {"op": what, "what": "call_in"})
    assert said["blocked"]["gate"] == "not_a_player_action" and "a player must answer it" in str(said)
