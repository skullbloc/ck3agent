"""Replies and texts that told the ruler something false about his own position: a price read lost, a regiment nobody asked
the game about, the share a duchy takes, an own claim not pressed, which call ends which regency."""
import json
from pathlib import Path

import pytest

import notes
import redesign as R
from test_ai_terms import ME, Rig

ROOT = Path(__file__).resolve().parents[2]


def _with(monkeypatch, replies):
    import mcp_server as M
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        return dict(replies[action]) if action in replies else await plain(state, action, params)
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


LAND = {"held": 8, "total": 14, "fraction": 0.571}


@pytest.mark.parametrize("lost", [{"success": False, "error": "game_thread_timeout"}, {"error": "timeout"},
                                  {"success": False, "reason": "check_crashed"}], ids=["thread", "wire", "crash"])
@pytest.mark.parametrize("call", [{"action_class": "formable_titles", "candidates": ["k_ireland"]},
                                  {"intent": "mint_title", "args": {"title_key": "k_ireland"}}], ids=["list", "send"])
def test_a_price_that_did_not_read_once_is_not_called_impossible_for_the_episode(monkeypatch, call, lost):
    rig = _with(monkeypatch, {"query_dejure_progress": LAND, "query_create_title_cost": lost})
    said = json.dumps(rig.call("do", {"character_id": ME, **call}))
    assert "could not be read" in said
    assert R.NOT_POSSIBLE not in said


def test_the_munster_note_gives_the_games_share_for_a_duchy():
    text = next(n["text"] for n in notes.derive(notes.load(), "munster1066once")["notes"] if n["id"] == "ai-may-create-title")
    assert R.game_dejure_need(4, 3) == 3 and R.game_dejure_need(2, 3) == 2       # d_munster, d_leinster: half is not enough
    assert "once you control half its counties" not in text


@pytest.mark.parametrize("name,words", [("CLAUDE.md", "offered only on a pressed claim"), ("CLAUDE-desktop.md", "press the claim first")])
def test_the_shipped_protocol_does_not_bar_an_own_unpressed_claim(name, words):
    overlay, shipped = (ROOT / d / "ck3agent/protocol" / name for d in ("release/overlay", "."))
    assert words not in (overlay if overlay.is_file() else shipped).read_text()


@pytest.mark.parametrize("kind,innovations", [("armored_footmen", {"success": False, "error": "game_thread_timeout"}), ("house_guard", {"success": True})])
def test_a_regiment_whose_unlock_did_not_read_is_not_called_refused_by_the_game(monkeypatch, kind, innovations):
    rig = _with(monkeypatch, {"query_innovation_progress": innovations, "query_maa_types": {
        "success": True, "gold": 500, "currency": "gold", "government": "feudal_government", "regiment_refs": {"personal": 1},
        "types": [{"maa_type": kind, "recruit_cost": 50, "affordable": True}]}})
    row = rig.call("do", {"character_id": ME, "action_class": "men_at_arms"})["result"]["unavailable"][0]
    assert "read" in row["blocked"]["summary"]
    assert "rejected by the game" not in row["blocked"]["why"]
    assert (row["blocked"]["retry"] == R.RETRY_CLOSED) is (kind == "house_guard")       # its unlock is never read here


def test_a_price_the_bridge_cannot_make_stays_out_of_reach(monkeypatch):
    rig = _with(monkeypatch, {"query_dejure_progress": LAND, "query_create_title_cost": {"success": True, "price": {"known": False, "reason": "price_fn_unmapped"}}})
    env = rig.call("do", {"character_id": ME, "intent": "mint_title", "args": {"title_key": "d_munster"}})
    assert env["blocked"]["gate"] in ("mint_cost_unverified", "dejure_threshold_unmet"), env["blocked"]


def test_the_note_on_a_regent_says_which_regency_its_call_ends():
    import diarchy
    n = diarchy.lever_note(7)
    assert n["end_call"]["args"]["args"]["interaction"] == diarchy.DISMISS_TEMPORARY
    assert diarchy.DISMISS_ENTRENCHED in n["end_call_is_for"] and "temporary" in n["end_call_is_for"]


def test_yielding_is_not_called_open_whatever_the_war_is():
    assert "always" not in R.END_WAR_TERM_NEEDS["we_yield"] and "casus belli" in R.END_WAR_TERM_NEEDS["we_yield"]
    assert "always open" not in R.GATE_WHY["peace_terms_not_open"]


@pytest.mark.parametrize("args,said", [({"event": "court_chaplain_task.0301", "option": 0}, True), ({"op": "list"}, False)])
def test_a_rule_without_an_answer_says_that_nothing_was_set(monkeypatch, args, said):
    rig = _with(monkeypatch, {"query_event_rules": {"success": True, "rules": [], "picks": []}})
    got = rig.call("do", {"character_id": ME, "intent": "event_rule", "args": args})
    assert ("not_set" in got["result"]) is said
