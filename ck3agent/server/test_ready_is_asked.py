"""A call is offered as ready only when the game's own full check of it said yes: claims, and the war reads beside cbs."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402
from test_ai_terms import HIM, ME, Rig  # noqa: E402


def _rig(monkeypatch, *, eligible, assignable, seat_vacant=False):
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        r = await plain(state, action, params, timeout)
        if action == "query_dejure_progress":
            return {"success": True, "character_id": ME, "held": 0, "total": 1, "fraction": 0.0,
                    "counties": [{"county_id": 5, "holder_id": HIM, "top_liege_id": HIM, "you_control": False}]}
        if action == "query_de_jure":
            return {"success": True, "title": {"title_id": 5, "key": "c_athlone", "name": "Athlone", "tier": 2, "holder_id": HIM},
                    "de_jure_children": []}
        if action == "query_claims":
            return {"success": True, "claims": []}
        if action == "query_realm":
            return {"success": True, "realms": [{"character_id": HIM}]}
        if action in ("query_cbs_for_target", "query_cbs_for_targets"):
            return ({"success": True, "cbs": []} if action == "query_cbs_for_target" else
                    {"success": True, "targets": [{"target_id": HIM, "cbs": []}]})
        if action == "query_county_neighbors":
            return {"success": True, "neighbors": [{"title_id": 6, "realm_ruler_id": ME}]}
        if action == "query_fabricate_targets":
            return {"success": True, "target_scope": "county_province", "seat_vacant": seat_vacant, "targets": [],
                    "eligible_count": int(eligible), "assignable_count": int(assignable),
                    "verdict": {"title_id": 5, "holder_id": HIM, "target_province_id": 9, "eligible": eligible,
                                "assignable": assignable}}
        return r
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


def test_the_control_a_county_the_full_check_passes_is_available(monkeypatch):
    rig = _rig(monkeypatch, eligible=True, assignable=True)
    said = rig.call("do", {"action_class": "fabricate_targets", "character_id": ME, "args": {"within": "c_athlone"}})
    assert [r["title_id"] for r in said["result"]["available"]] == [5]


def test_a_county_whose_full_check_says_no_is_not_available(monkeypatch):
    """verdict.assignable false: nobody holds the seat, or the councillor may not take the task."""
    rig = _rig(monkeypatch, eligible=True, assignable=False)
    said = rig.call("do", {"action_class": "fabricate_targets", "character_id": ME, "args": {"within": "c_athlone"}})
    assert said["result"]["available"] == [], json.dumps(said["result"]["available"])[:600]


def test_inspect_title_offers_no_fabrication_the_game_refuses(monkeypatch):
    rig = _rig(monkeypatch, eligible=False, assignable=False)
    said = rig.call("inspect", {"subject": "title", "title_key": "c_athlone", "character_id": ME})
    asked = [a for a, _p in rig.sent if a == "query_fabricate_targets"]
    text = json.dumps(said)
    assert asked or "task_fabricate_claim" not in text, text[:1500]


#: One county next door whose holder the bridge did not put to any casus-belli check (it checks 3 holders a call and
#: answers the rest from relations and the map: query_handlers.cpp do_query_conquest_targets, `heuristic_now`).
UNCHECKED_COUNTY = {
    "county_id": 5, "county_name": "Athlone", "holder_id": HIM, "holder_top_liege_id": HIM, "is_independent": True,
    "adjacent": True, "conquerable_now": True, "conquerable_now_source": "heuristic",
    "declare": {"type": "war", "method": "steered", "casus_belli": "county_conquest_cb", "target_id": HIM, "cb_title_id": 5}}
WAR_READS = {
    "get_controlled_roster": {"success": True, "roster": [ME]},
    "query_conquest_targets": {"success": True, "ruler_id": ME, "duchy_count": 1, "conquerable_count": 1, "target_count": 1,
                               "engine_checks_done": 3, "engine_checks_truncated": True,
                               "duchies": [{"duchy_id": 9, "duchy_name": "Meath", "remaining_counties": [UNCHECKED_COUNTY]}]},
    "query_valid_war_targets": {"success": True, "declarable_count": 1, "targets": [
        {"target_char_id": HIM, "title_id": 5, "title_key": "c_athlone", "cb_type": "county_conquest_cb", "declarable": True,
         "declarable_authoritative": False}]},
    "query_cb_validity_strict": {"success": True, "status": "ok", "declarable_count": 1, "summary": {"inner_valid": 1},
                                 "gates_unchecked": ["valid_to_start"], "results": [
        {"cb_name": "county_conquest_cb", "outer_status": "pass", "inner_status": "pass", "declarable": True}]},
    "pre_validate_war": {"success": True, "valid": True, "conditions": [
        {"id": "A1", "name": "no_sworn_peace", "pass": True, "detail": "unchecked"}]},
}


@pytest.mark.real_war_answers
@pytest.mark.parametrize("tool,args,ready", [
    ("query", {"domain": "conquest_targets", "character_id": ME}, '"conquerable_now": true'),
    ("discover", {"what": "targets", "action": "war", "actor_id": ME}, '"declarable": true'),
    ("discover", {"what": "valid_cbs_strict", "target_id": HIM, "actor_id": ME}, '"declarable": true'),
    ("discover", {"what": "war_validity", "target_id": HIM, "actor_id": ME}, '"valid": true'),
])
def test_no_war_is_called_ready_that_the_game_was_not_asked_about(monkeypatch, tool, args, ready):
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        r = await plain(state, action, params, timeout)
        return json.loads(json.dumps(WAR_READS.get(action, r)))
    monkeypatch.setattr(M, "_send_raw", raw)
    said = rig.call(tool, args)
    if not said["ok"]:
        pytest.skip(f"the call was refused, so it shows nothing: {said['blocked']}")
    asked = [a for a, p in rig.sent if "war_check" in json.dumps([a, p]) or "declare_check" in json.dumps([a, p])]
    assert asked or ready not in json.dumps(said["result"]), json.dumps(said["result"])[:900]
