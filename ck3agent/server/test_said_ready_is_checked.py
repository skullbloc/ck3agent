"""What a reply calls open rests on a check that was made, and read whole."""
import json
import pathlib
import re

import pytest

import parity_reads as PR
from test_every_name_is_asked import ME, Rig, person
from test_ai_terms import needs_game  # noqa: E402

REGISTRY = pathlib.Path(__file__).resolve().parents[2] / "bridge/src/action_registry.inc"
PART = {"degraded": True, "fault_count": 1}                 # what the bridge's FaultScope adds to a reply (mark_reply_degraded)


def world(degraded=(), prestige=5000.0, silent=()):
    def answer(action, p):
        if action in silent:
            return {"success": False, "error": "timeout", "reason": "timeout"}
        out = {
            "query_character": {**person(int(p.get("character_id") or ME)), "gold": 5000.0, "prestige": prestige, "culture_id": 1,
                                "skills": {"learning": 8}},
            "query_building_types": {"building_types": [{"name": "farm_estates_01", "level": 1}]},
            "construction_check": {"gold": 5000.0, "rows": [
                {"building": b, "success": True, "buildable": True, "location_id": 486, "price": {"gold": 100.0}}
                for b in p.get("buildings") or ["farm_estates_01"]]},
            "query_county_details": {"character_id": ME, "county_count": 1, "counties": [
                {"title_id": 487, "key": "c_y", "holdings": [{"barony_title_id": 486, "holding_type": "castle_holding",
                                                              "building_slots_total": 4, "building_slots_used": 1, "buildings": []}]}]},
            "list_decisions_annotated": {"valid_only": False, "partial": False, "unmatched": [], "decisions": [
                {"name": n, "shown": True, "valid": True, "ai_potential": True, "cost_ok": True, "afford_ok": True,
                 "available": True, "failures": [], "cost": {}} for n in p.get("decisions") or []]},
            "query_maa_types": {"government": "feudal_government", "types": []},
            "query_realm": {"character_id": ME, "realm_total_counties": 9},
            "query_realm_laws": {"active_laws": [{"law_id": 1, "name": "crown_authority_1", "group_name": "crown_authority",
                                                  "level": 1, "max_level": 3}]},
            "query_innovation_progress": {"innovations": [{"name": "innovation_hereditary_rule", "is_known": True},
                                                          {"name": "innovation_royal_prerogative", "is_known": False}]},
            "query_available_law_changes": {"character_id": ME, "groups": [
                {"group_name": "crown_authority", "current_law": "crown_authority_1", "options": [{"name": "crown_authority_2"}]},
                {"group_name": "succession_order_laws", "current_law": "confederate_partition_succession_law",
                 "options": [{"name": "partition_succession_law"}]}]},
            "query_create_title_cost": {"engine_valid": True, "engine_reasons": [],
                                        "price": {"known": True, "currency": "gold", "cost": 300.0, "have": 5000.0, "affordable": True}},
            "query_dejure_progress": {"character_id": ME, "title_id": 446, "held": 3, "total": 4, "fraction": 0.75},
        }.get(action, {})
        return {"success": True, **out, **(PART if action in degraded else {})}
    return answer


def available(rig, args):
    return (rig.call("do", args).get("result") or {}).get("available")


LISTED = {"construction_check": {"action_class": "buildings", "args": {"location_id": 486}},
          "list_decisions_annotated": {"action_class": "decisions", "candidates": ["break_with_the_old_ways_decision"]}}


# ── 1. a check that was read in part ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("read", [pytest.param(r, marks=needs_game) if "decisions" in r else r for r in LISTED])
def test_control_the_whole_check_lists_the_act(monkeypatch, read):
    assert available(Rig(monkeypatch, world()), LISTED[read])


@pytest.mark.parametrize("read", LISTED)
def test_a_check_read_in_part_is_not_called_available(monkeypatch, read):
    assert not available(Rig(monkeypatch, world(degraded=(read,))), LISTED[read])


def test_control_a_listed_verdict_read_in_part_is_no_answer():
    assert PR.whole_or_nothing("query_create_title_cost", {"success": True, "engine_valid": True, **PART})["success"] is False


def test_every_verdict_read_is_an_action_the_bridge_has():
    names = set(re.findall(r'"([a-z_0-9]+)"', REGISTRY.read_text(encoding="utf-8")))
    assert len(names) > 100
    assert sorted(PR.VERDICT_READS - names) == []


# ── 2. inspect(subject="laws") ───────────────────────────────────────────────────────────────────────────────────────

SAYS = ("not_checked", "not_read", "missing", "requirement", "unread")


def test_control_the_listing_of_laws_puts_them_under_unchecked(monkeypatch):
    res = Rig(monkeypatch, world(prestige=0.0)).call("do", {"action_class": "laws"})["result"]
    assert res["available"] == [] and len(res["unchecked"]) == 2


def test_the_laws_page_calls_no_change_possible_that_nobody_checked(monkeypatch):
    """No prestige of the 500 the change costs, the powerful vassals not asked, and for the crown an innovation that read as not
    known and a wait of 20 years nobody read."""
    env = Rig(monkeypatch, world(prestige=0.0)).call("inspect", {"subject": "laws"})
    rows = env["result"]["succession_and_crown"]["changes"]
    assert {r["to"] for r in rows} == {"crown_authority_2", "partition_succession_law"} and not env["warnings"]
    assert [r["to"] for r in rows if r.get("possible") is True or r.get("blocked", 0) is None and not any(k in r for k in SAYS)] == []


# ── 3. a duchy whose counties did not read ───────────────────────────────────────────────────────────────────────────

DUCHY = {"action_class": "formable_titles", "candidates": ["d_meath"]}


def test_control_a_read_count_is_given(monkeypatch):
    assert "3/4" in available(Rig(monkeypatch, world()), DUCHY)[0]["label"]


def test_counties_that_did_not_read_are_not_told_as_land_met(monkeypatch):
    said = json.dumps(Rig(monkeypatch, world(silent=("query_dejure_progress",))).call("do", DUCHY)["result"])
    assert "land met" not in said and "0/0" not in said
