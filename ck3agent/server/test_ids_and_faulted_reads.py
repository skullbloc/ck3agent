"""Ids that are nobody's, and reads the bridge marks as faulted, through the real MCP server with a recording stand-in bridge: neither
gets past a rule by leaving the bridge to fill in, or to skip, what the rule would have looked at."""
import pytest

import mcp_server as M
import refusal_memo

from test_ready_calls_asked import HIM, ME, Rig

LIEGE, LOWBORN = 41000, 70001
STRONG = {"other_id": LIEGE, "direction": "held_on_me", "is_strong": True}
OPTIONS = {"success": True, "actor_id": ME, "liege_id": LIEGE, "liege_name": "Eraq", "factions": [],
           "faction_types": [{"faction_type": "independence_faction", "can_create": True}]}


def _who(p):
    who = int(p.get("character_id") or ME)
    who = ME if who <= 0 else who                    # the bridge drops an id at or below 0 and answers about the ruler
    lowborn = who == LOWBORN
    return {"success": True, "id": who, "alive": True, "name": f"N{who}", "age": 30, "gold": 5000.0, "prestige": 5000.0,
            "house_id": 0 if lowborn else 7, "dynasty_id": 0 if lowborn else 8, "has_realm": not lowborn, "ruler_tier": 3,
            "primary_title_id": who % 1000, "liege_id": LIEGE if who == ME else 0, "top_liege_id": LIEGE if who == ME else who}


def _rig(monkeypatch, **replies):
    monkeypatch.setattr(M, "_REFUSALS", refusal_memo.Memo())          # no refusal of an earlier test
    return Rig(monkeypatch, {"query_character": _who, "query_joinable_factions": OPTIONS,
                             "query_hooks": {"success": True, "hooks": [STRONG]},
                             "script_action": {"success": True, "guard": "ran", "marks": ["READ"]}, **replies})


def _found(rig, **more):
    rig.call("do", {"intent": "faction", "args": {"action": "create", "faction_type": "independence_faction", **more}})
    return [p for a, p in rig.sent if a == "faction_action"]


def _labels(rig, action_class, **more):
    return [r.get("label") for r in rig.call("do", {"action_class": action_class, "character_id": ME, **more})["result"]["available"]]


# -- ACT 1: a faction founded although the liege holds a strong hook ----------------------------------------------------------
# factions.do_faction compares the hooks with the `liege_id` of the call; the bridge takes one at or below 0 for "not given" and
# aims the faction at the ruler's real liege (factions.cpp: target_raw > 0 ? .. : 0, then get_liege_id_from_addr). The game asks
# the hook in can_character_create_ui only (00_faction_triggers.txt base_faction_trigger), which the command does not run.

@pytest.mark.parametrize("more", [{}, {"liege_id": LIEGE}, {"liege_id": 0}])
def test_no_faction_is_founded_past_a_strong_hook(monkeypatch, more):
    assert _found(_rig(monkeypatch), **more) == []


@pytest.mark.parametrize("liege", [-1, -5, "-1", 2 ** 32 - 1])
def test_no_faction_is_founded_past_a_strong_hook_by_an_id_the_bridge_drops(monkeypatch, liege):
    assert _found(_rig(monkeypatch), liege_id=liege) == []


# -- READY 1: a hooks read the bridge itself marks as faulted is taken as whole -----------------------------------------------
# do_query_hooks steps over a relation whose pointer does not read (`continue`), and its FaultScope marks the reply `degraded`.

FAULTED = {"success": True, "hooks": [], "degraded": True, "fault_count": 1}


def test_a_hooks_read_that_failed_whole_founds_nothing(monkeypatch):
    rig = _rig(monkeypatch, query_hooks={"error": "character_not_found"})
    assert _found(rig) == [] and _labels(rig, "factions_to_join") == []


def test_a_faulted_hooks_read_lists_no_faction_as_open(monkeypatch):
    assert _labels(_rig(monkeypatch, query_hooks=FAULTED), "factions_to_join") == []


def test_a_faulted_hooks_read_founds_nothing(monkeypatch):
    assert _found(_rig(monkeypatch, query_hooks=FAULTED)) == []


# -- DOUBT 2: a title whose game check did not answer is listed as one that can be created -----------------------------------

COST = {"success": True, "engine_valid": True, "engine_reasons": [],
        "price": {"known": True, "currency": "gold", "cost": 300.0, "have": 5000.0, "affordable": True}}
LAND = {"success": True, "held": 12, "total": 12, "fraction": 1.0}


def _titles(monkeypatch, cost, land=LAND):
    return _labels(_rig(monkeypatch, query_create_title_cost=cost, query_dejure_progress=land), "formable_titles",
                   candidates=["d_meath"])


def test_a_title_the_game_passes_is_listed(monkeypatch):
    assert _titles(monkeypatch, COST)


@pytest.mark.parametrize("cost", [{k: v for k, v in COST.items() if k != "engine_valid"}, {**COST, "engine_valid": None},
                                  {**COST, "degraded": True, "fault_count": 1}])
def test_a_title_whose_game_check_did_not_read_is_not_available(monkeypatch, cost):
    assert _titles(monkeypatch, cost) == []


# -- DOUBT 1: the rule against marrying one of no house, by an id the bridge drops -------------------------------------------
# _lowborn_match looks at pairs that name the ruler. With secondary_actor_id at or below 0 the bridge sets no first person, and the
# game's redirect puts the ruler himself there when he is betrothed to the one named (00_marriage_interactions.txt redirect).

def _married(monkeypatch, first):
    rig = _rig(monkeypatch)
    rig.call("do", {"intent": "interact", "args": {"interaction": "arrange_marriage_interaction", "target_id": LOWBORN,
                                                   "secondary_actor_id": first, "secondary_recipient_id": LOWBORN}})
    return [a for a, _p in rig.sent if a == "send_interaction"]


@pytest.mark.parametrize("first", [ME, 0])
def test_the_ruler_marries_nobody_of_no_house(monkeypatch, first):
    assert _married(monkeypatch, first) == []


def test_nor_by_leaving_himself_unnamed(monkeypatch):
    assert _married(monkeypatch, -1) == []


@pytest.mark.parametrize("bad", [-1, "-1", 2 ** 32 - 1, 2 ** 24, 2 ** 24 - 1])
def test_an_id_that_is_nobodys_is_not_sent(monkeypatch, bad):
    import parity_reads as PR
    assert PR.no_such_id({"target_id": bad}) and PR.no_such_id({"params": {"actor_id": bad}}) and PR.no_such_id({"target_ids": [ME, bad]})
    assert not PR.no_such_id({"target_id": ME, "title_id": 0, "war_id": None, "amount": bad})


@pytest.mark.parametrize("more,sent", [({}, [LIEGE]), ({"liege_id": LIEGE}, [LIEGE]), ({"liege_id": HIM}, [])])
def test_a_faction_is_founded_against_ones_own_liege_only(monkeypatch, more, sent):
    rig = _rig(monkeypatch, query_hooks={"success": True, "hooks": []})
    assert [p["target_id"] for p in _found(rig, **more)] == sent


def test_a_title_named_without_its_scope_changes_no_realm_law(monkeypatch):
    rig = _rig(monkeypatch, query_maa_types={"success": True, "government": "feudal_government"})
    rig.call("do", {"intent": "change_law", "args": {"law": "partition_succession_law", "title_id": 223}})
    assert [a for a, _p in rig.sent if a in ("change_realm_law", "change_title_law")] == []


def test_a_de_jure_county_carries_no_word_on_a_claim(monkeypatch):
    rig = _rig(monkeypatch, query_claims={"success": True, "character_id": ME, "claims": [], "claim_count": 0, "de_jure_claims": [
        {"title_id": 5, "holder_id": HIM, "type": "de_jure", "pressed": True, "declarable": True}]})
    row = rig.call("query", {"domain": "claims"})["result"]["de_jure_claims"][0]
    assert row == {"title_id": 5, "holder_id": HIM, "type": "de_jure"}
