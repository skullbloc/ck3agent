"""A refusal in the bridge is final, a victory goes out only on a player's terms, and an empty seat's task is not available:
the real MCP server over a recording stand-in bridge, and the bridge's source."""
import asyncio
import os
import re
import sys
from pathlib import Path

import pytest

from test_ai_terms import HIM, ME, Rig

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bridge/scripts"))
import cpp_strip  # noqa: E402
import mcp_server as M
import redesign as R

HOOK = (Path(__file__).resolve().parents[2] / "bridge/src/ai_eval_hook.cpp").read_text(encoding="utf-8", errors="replace")
GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
WAR = 16777282


@pytest.fixture(autouse=True)
def _no_waits(monkeypatch):
    async def instant(_s=0):
        return None
    monkeypatch.setattr(R, "_SLEEP", instant)


def test_after_a_refusal_of_a_named_send_nothing_else_is_tried():
    """execute_direct_dispatch: from the pipeline's failure to the AI's own choice there is no way on."""
    hook = cpp_strip.strip(HOOK, keep_strings=True)
    body = hook[hook.index("bool tls_result = execute_tls_pipeline_dispatch(intent, character, interaction);"):]
    refused = body[body.index("DISPATCH: TLS pipeline failed"):body.index("    if (intent->target_id != 0) {")]
    code = refused
    assert code.count("return false;") == 2 and "if (is_direct_dispatch_interaction(" in code
    first = code[:code.index("return false;")]
    assert "\n        if (!intent->rejection_reason[0])" in first and first.count("if (") == 1      # no refusal is let through


@pytest.mark.parametrize("args", [
    {"interaction": "imprison_interaction", "target_id": HIM},
    {"interaction": "revoke_title_interaction", "target_id": HIM, "title_id": 5},
    {"interaction": "hof_ask_for_claim_interaction", "target_id": HIM, "title_id": 5},
])
def test_the_server_leaves_these_refusals_to_the_bridge(monkeypatch, args):
    """Nothing before the bridge stops the three calls whose refusal falls back to an AI pool of targets."""
    rig = Rig(monkeypatch)
    rig.do("interact", args)
    assert "send_interaction" in rig.writes()


def _war_rig(monkeypatch, score, marks=("LEADS",), attacker=ME):
    rig = Rig(monkeypatch)
    rig.asked = []
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        if action == "query_wars":
            rig.sent.append((action, dict(params or {})))
            return {"success": True, "wars": [{"war_id": WAR, "name": "War", "primary_attacker": ME, "primary_defender": HIM,
                                               "attackers": [ME], "defenders": [HIM], "is_attacker": True,
                                               "war_score": score, "war_score_source": "computed"}]}
        if action == "script_action" and params.get("template") == "end_war":
            rig.asked.append(dict(params))
            return {"success": True, "guard": "ran" if marks else "unseen", "marks": list(marks), "token": "" }
        if action == "get_active_wars":
            return {"success": True, "wars": [{"war_id": WAR, "attacker_id": attacker, "defender_id": HIM if attacker == ME else ME}]}
        if action == "query_war_score_breakdown":
            rig.sent.append((action, dict(params or {})))
            return {"success": True, "war_id": WAR, "total_warscore": score, "total_warscore_source": "engine_cached"}
        return await plain(state, action, params, timeout)
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


CALLS = [("end_war", {"enemy_id": HIM, "terms": "we_win"}), ("make_peace", {"war_id": WAR, "terms": "enforce_demands"}),
         ("interact", {"interaction": "end_war_attacker_victory_interaction", "target_id": HIM})]


@pytest.mark.parametrize("intent,args", CALLS)
def test_a_victory_at_score_100_is_sent(monkeypatch, intent, args):
    rig = _war_rig(monkeypatch, 100)
    rig.do(intent, args)
    assert "send_interaction" in rig.writes()


@pytest.mark.parametrize("marks", [("LEADS", "CONQUEROR_FOLDS"), ()])
@pytest.mark.parametrize("intent,args", CALLS)
def test_a_victory_the_game_gives_an_ai_attacker_is_not_sent_nor_one_it_did_not_answer_for(monkeypatch, intent, args, marks):
    rig = _war_rig(monkeypatch, 5, marks)
    said = rig.do(intent, args)
    assert "send_interaction" not in rig.writes() and rig.asked and not any("terms" in a for a in rig.asked)
    assert said["ok"] is False and ("conqueror" in str(said) if marks else "did not answer" in str(said))


def test_the_check_of_it_says_the_same(monkeypatch):
    rig = _war_rig(monkeypatch, 5, ("LEADS", "CONQUEROR_FOLDS"))
    said = asyncio.run(M._send_and_wait(rig.state, "query_interaction_check", {
        "actor_id": ME, "target_id": HIM, "interaction_type": "end_war_attacker_victory_interaction"}))
    assert said["error"] == "not_a_player_action"


def _check(rig, **who):
    return asyncio.run(M._send_and_wait(rig.state, "query_interaction_check", {
        "actor_id": ME, "interaction_type": "end_war_attacker_victory_interaction", **who}))


def test_the_check_that_lists_him_asks_about_him(monkeypatch):
    """discover(what="acceptance") names him in `candidates`: he was read as nobody, and every such check answered "the game
    did not answer ... ask again", 72 of 72 in one run, a war at score 100 and a man he has no war with alike."""
    said = _check(_war_rig(monkeypatch, 5, ("LEADS", "CONQUEROR_FOLDS")), candidates=[HIM])
    assert "below 100" in said["detail"]
    rig = _war_rig(monkeypatch, 100, ("LEADS",))
    assert _check(rig, candidates=[HIM]).get("error") != "not_a_player_action" and [a["target_id"] for a in rig.asked] == [HIM]
    said = _check(_war_rig(monkeypatch, 5, ()), candidates=[HIM])                    # the control: no answer is no yes
    assert "did not answer" in said["detail"]
    said = _check(_war_rig(monkeypatch, 5, ("LEADS", "CONQUEROR_FOLDS")), candidates=[HIM + 1, HIM])
    assert said["error"] == "not_a_player_action"


def test_a_man_he_has_no_war_with_is_left_to_the_games_own_refusal(monkeypatch):
    rig = _war_rig(monkeypatch, 5, ("NO_WAR",), attacker=99)
    assert _check(rig, candidates=[HIM]).get("error") != "not_a_player_action"
    # the control: the war list has the war, so the script's "none" is not believed
    said = _check(_war_rig(monkeypatch, 5, ("NO_WAR",)), candidates=[HIM])
    assert "did not answer" in said["detail"]


def test_a_defender_s_surrender_goes_out_without_the_script_s_answer(monkeypatch):
    rig = _war_rig(monkeypatch, 5, (), attacker=HIM)
    asyncio.run(M._send_and_wait(rig.state, "send_interaction", {
        "actor_id": ME, "target_id": HIM, "interaction_type": "end_war_attacker_victory_interaction"}))
    assert "send_interaction" in rig.writes()


@pytest.mark.skipif(not (GAME / "common").is_dir(), reason="no game files here")
def test_the_game_gives_that_victory_only_to_an_ai_attacker():
    src = (GAME / "common/character_interactions/00_war.txt").read_text(encoding="utf-8-sig")
    body = src[src.index("\nend_war_attacker_victory_interaction = {"):]
    body = " ".join(re.sub(r"#.*", "", body[:body.index("\n}\n")]).split())
    assert re.search(r"auto_accept = \{ trigger_if = \{ limit = \{ OR = \{ .*?scope:war\.casus_belli = \{ primary_attacker = \{ "
                     r"is_ai = yes current_military_strength >= scope:recipient\.fifty_percent_more_of_current_military_strength \} "
                     r"primary_defender = \{ is_ai = yes has_variable = conqueror this = scope:recipient \}", body)


def test_a_task_for_an_empty_seat_is_not_available(monkeypatch):
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        if action == "query_fabricate_targets":
            return {"success": True, "task": "task_fabricate_claim", "task_seat": "councillor_court_chaplain", "task_seats": [],
                    "target_scope": "county_province", "assignable_count": 1, "eligible_count": 1, "seat_vacant": True,
                    "seat_warning": "executor council seat is VACANT",
                    "targets": [{"title_id": 5, "title_key": "c_athlone", "holder_id": HIM, "assignable": True}]}
        return await plain(state, action, params, timeout)
    monkeypatch.setattr(M, "_send_raw", raw)
    said = rig.call("do", {"action_class": "council_tasks", "character_id": ME})
    assert "available" in said["result"]
    assert said["result"]["available"] == [] or "vacant" in str(said).lower()
