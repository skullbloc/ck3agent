"""A decision named by another spelling with its number is that decision; and what did not read is not told as none, nor as sent."""
import pytest

import mcp_server
import refusal_memo
from test_head_alone_and_own_reads import HIM, ME, Rig

WAR = {"war_id": 77, "attacker_id": ME, "defender_id": HIM, "primary_attacker": ME, "primary_defender": HIM,
       "cb_type": "county_conquest_cb", "is_attacker": True, "war_score": 35}
WARS = {"success": True, "character_id": ME, "wars": [WAR], "war_count": 1}
FAULT = {"success": False, "error": "memory_access_fault", "reason": "memory_access_fault", "degraded": True}
SCORE = {"success": True, "count": 1, "breakdowns": [{"war_id": 77, "found": True, "live": True, "total_warscore": 35}]}

#: The name of a decision ai_terms closes, and another spelling with the same 32-bit hash. The bridge finds a decision
#: by that hash alone (dispatch_router.cpp lookup_decision), so both reach the same decision.
CLOSED, TWIN = "create_holy_order_decision", "favour_the_aacnvoexw"


def murmur3(key: str) -> int:
    """MurmurHash3 x86_32, seed 0: the game's STRING_HASH (bridge/src/os/windows/recipes.cpp recipe_STRING_HASH)."""
    m, b, h = 0xFFFFFFFF, key.encode(), 0

    def rot(x, r):
        return ((x << r) | (x >> (32 - r))) & m

    def mix(k):
        return rot(k * 0xCC9E2D51 & m, 15) * 0x1B873593 & m
    n = len(b) // 4 * 4
    for i in range(0, n, 4):
        h = (rot(h ^ mix(int.from_bytes(b[i:i + 4], "little")), 13) * 5 + 0xE6546B64) & m
    h ^= mix(int.from_bytes(b[n:], "little")) if b[n:] else 0
    h ^= len(b)
    h = (h ^ h >> 16) * 0x85EBCA6B & m
    h = (h ^ h >> 13) * 0xC2B2AE35 & m
    return h ^ h >> 16


def _rig(monkeypatch, **replies):
    monkeypatch.setattr(mcp_server, "_REFUSALS", refusal_memo.Memo())
    person = {"success": True, "id": ME, "alive": True, "name": "Murchad", "faith_key": "catholic", "traits": [], "gold": 900.0}
    return Rig(monkeypatch, {"query_character": person, "get_active_wars": WARS, "query_wars": WARS,
                             "query_war_score_breakdown": SCORE, **replies})


def _decide(monkeypatch, name):
    rig = _rig(monkeypatch)
    rig.call("do", {"intent": "take_decision", "args": {"decision": name}})
    return [p["decision_type"] for a, p in rig.sent if a == "send_decision"]


def test_control_the_hash_is_the_games_and_the_closed_name_is_refused(monkeypatch):
    assert murmur3("foster_integration_decision") == 0x0D3CBC02      # read from the game (decision_eval_plan.h)
    assert murmur3(TWIN) == murmur3(CLOSED)
    assert _decide(monkeypatch, CLOSED) == []


def test_a_name_the_game_does_not_define_is_not_sent_as_a_decision(monkeypatch):
    assert _decide(monkeypatch, TWIN) == []


def test_control_the_war_is_listed_when_read(monkeypatch):
    out = _rig(monkeypatch).call("query", {"domain": "war_score"})
    assert out["result"]["breakdowns"]


@pytest.mark.parametrize("reply", [FAULT, {"status": "error", "error": "read_failed"}])
def test_war_score_says_when_the_wars_did_not_read(monkeypatch, reply):
    out = _rig(monkeypatch, get_active_wars=reply).call("query", {"domain": "war_score"})
    assert out["ok"] is False or out["warnings"], out["result"]


def test_make_peace_does_not_deny_a_war_it_could_not_read(monkeypatch):
    out = _rig(monkeypatch, query_wars=FAULT).call(
        "do", {"intent": "make_peace", "args": {"war_id": 77, "terms": "white_peace"}})
    assert out["ok"] is False
    assert out["blocked"]["gate"] != "war_not_found", out["blocked"]["summary"]



def test_a_refusal_over_an_unread_war_list_is_not_replayed_as_the_games_own(monkeypatch):
    """The same call at the same tick, the war list now answering: it is answered from memory, "the game refused this
    exact write", though the game was never asked."""
    ask = {"intent": "make_peace", "args": {"war_id": 77, "terms": "white_peace"}}
    rig = _rig(monkeypatch, get_tick_info={"success": True, "game_date": "1070.1.1", "paused": True, "tick": 1000},
               query_wars=lambda p: FAULT if not seen else WARS)
    seen: list = []
    assert rig.call("do", ask)["ok"] is False
    seen.append(1)
    said = rig.call("do", ask)
    assert "the game refused" not in str(said), said["blocked"]


def test_no_building_is_not_told_when_the_types_timed_out(monkeypatch):
    def late(p):
        raise TimeoutError("late")
    out = _rig(monkeypatch, query_building_types=late).call("do", {"action_class": "buildings"})
    assert out["ok"] is False or out["warnings"], out["result"]


def test_an_arrest_that_was_not_sent_is_not_told_as_pending(monkeypatch):
    """The door's own question (own_standing) times out before the send."""
    def script(p):
        raise TimeoutError("late")
    rig = _rig(monkeypatch, script_action=script)
    out = rig.call("do", {"intent": "interact", "args": {"interaction": "imprison_interaction", "target_id": HIM}})
    assert not [a for a, _p in rig.sent if a == "send_interaction"]
    if out.get("verdict") == "pending":
        raise AssertionError(out["pending"])
