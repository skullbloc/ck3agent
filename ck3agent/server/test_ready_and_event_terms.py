"""Nothing is called ready with a condition nobody read, and no standing answer takes an option on an AI ruler's terms: the
real MCP server over a recording stand-in bridge."""
import pytest

import event_twins
import mcp_server as M
import redesign as R
import shown as SH
from test_ai_terms import HIM, ME, Rig, needs_game
from test_event_rule_attacker import told  # noqa: E402

KID = 70009


def rig_with(monkeypatch, replies):
    rig = Rig(monkeypatch)
    base = M._send_raw

    async def raw(state, action, params, timeout=0):
        r = await base(state, action, params, timeout)
        e = replies.get(action, r)
        return e(params) if callable(e) else e
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


def listing(rig, action_class):
    said = rig.call("do", {"action_class": action_class, "character_id": ME})
    return said["result"]


# -- READY: rows under `available` (or `declarable: true`) with a condition nobody read ---------------------------------

LISTED = {
    "interactions": {"list_interactions": lambda p: {"success": True, "interactions": [
        {"name": n} for n in sorted(R._pr_open_interactions())]}},
    "buildings": {"query_building_types": {"success": True, "building_types": [{"name": "castle_walls_01", "level": 1}]}},
    "income_levers": {},
    "mercenaries": {"query_hireable_mercenaries": {"success": True, "count": 1, "companies": [
        {"company_id": 5, "label": "x", "troops": 1000}]}},
    "men_at_arms": {"query_maa_types": {"success": True, "government": "feudal_government",
                                        "types": [{"maa_type": "light_footmen"}]}},
}


@pytest.mark.parametrize("action_class", sorted(LISTED))
def test_the_listing_does_give_these_rows(monkeypatch, action_class):
    """The control: the stand-in's rows reach the listing at all."""
    r = listing(rig_with(monkeypatch, LISTED[action_class]), action_class)
    assert r["available"] or r.get("unchecked")


@pytest.mark.parametrize("action_class", sorted(LISTED))
def test_a_row_whose_conditions_nobody_read_is_not_available(monkeypatch, action_class):
    assert listing(rig_with(monkeypatch, LISTED[action_class]), action_class)["available"] == []


def _ruler(**mine):
    def reply(p):
        who = int(p.get("character_id") or ME)
        return {"success": True, "id": who, "alive": True, "name": "N", "age": 30 if who == ME else 12, "ruler_tier": 3,
                "culture_id": 4, "faith_key": "catholic", "primary_title_id": 5, "has_realm": True, "house_id": 3,
                "dynasty_id": 2, "traits": [], **({"children": [KID], **mine} if who == ME else {})}
    return reply


LAWS = {
    "query_realm_laws": {"success": True, "active_laws": [
        {"name": "crown_authority_3", "group_name": "crown_authority"},
        {"name": "confederate_partition_succession_law", "group_name": "succession_order_laws"}]},
    "query_maa_types": {"success": True, "government": "feudal_government", "types": []},
    "query_innovation_progress": {"success": True, "innovations": [{"name": "innovation_hereditary_rule", "is_known": True}]},
    "query_available_law_changes": {"success": True, "groups": [
        {"group_name": "crown_authority", "current_law": "crown_authority_3", "options": []},
        {"group_name": "succession_order_laws", "current_law": "confederate_partition_succession_law",
         "options": [{"name": "partition_succession_law"}]}]},
    "query_succession": {"success": True, "heirs": [{"id": KID}]},
}


def test_a_succession_law_of_500_prestige_is_not_available_with_none(monkeypatch):
    rig = rig_with(monkeypatch, {**LAWS, "query_character": _ruler(prestige=0.0)})
    assert listing(rig, "laws")["available"] == []


def test_designating_an_heir_is_not_available_when_the_prestige_did_not_read(monkeypatch):
    rig = rig_with(monkeypatch, {**LAWS, "query_character": _ruler()})
    said = rig.call("succession_plan", {"character_id": ME})
    assert said["result"]["levers"]["designate_heir"]["available"] is not True


CB = {"success": True, "attacker_id": ME, "target_id": HIM, "target_state": {}, "cbs": [
    {"cb_key": "county_conquest_cb", "cb_name": "county_conquest_cb", "valid": True, "target_mode": 4, "cb_title_id": 2101}]}
WAR = {"query_cbs_for_target": CB, "query_cbs_for_targets": {"success": True, "targets": [CB]},
       "query_armies": {"success": False, "error": "busy"},
       "query_valid_war_targets": {"success": True, "targets": [
           {"target_char_id": HIM, "title_id": 2101, "title_key": "c_x", "cb_type": "county_conquest_cb"}]}}


@pytest.mark.real_war_answers
def test_a_war_is_not_declarable_true_with_the_armies_the_prestige_and_the_truce_unread(monkeypatch):
    said = rig_with(monkeypatch, WAR).call("discover", {"what": "war_targets", "actor_id": ME})
    assert said["result"]["targets"][0]["declarable"] is not True


@pytest.mark.real_war_answers
def test_cbs_says_which_conditions_of_a_valid_option_did_not_read(monkeypatch):
    said = rig_with(monkeypatch, WAR).call("cbs", {"target_id": HIM, "character_id": ME})
    assert said["result"]["valid_options"] == [] and said["result"]["best"] is None
    assert "did not answer" in str(said["result"]["blocked_now"])


@pytest.mark.real_war_answers
@pytest.mark.parametrize("mark,yes", [("W0_YES", True), ("W0_NO", False)])
def test_every_door_says_what_the_game_said_of_the_war(monkeypatch, mark, yes):
    def script(p):
        return {"success": True, "guard": "ran", "marks": [mark] if p.get("template") == "war_check" else ["READ"]}
    rig = rig_with(monkeypatch, {**WAR, "script_action": script})
    cbs = rig.call("cbs", {"target_id": HIM, "character_id": ME})["result"]
    assert bool(cbs["valid_options"]) is yes and ("refuses it now" in str(cbs.get("blocked_now"))) is not yes
    (row,) = rig.call("discover", {"what": "war_targets", "actor_id": ME})["result"]["targets"]
    assert row["declarable"] is yes and ("declare_args" in row) is yes
    asked = [p for a, p in rig.sent if a == "script_action" and p["template"] == "war_check"]
    assert {p["wars"] for p in asked} == {"county_conquest_cb:2101:0"} and "declare_war" not in {
        p["template"] for a, p in rig.sent if a == "script_action"}


@pytest.mark.parametrize("results,valid", [([], None), ([{"slot": 0, "present": True}], None),
                                           ([{"slot": 0, "present": True, "result": True}], None),
                                           ([{"slot": 0, "present": True, "result": False}], False)])
def test_a_condition_with_no_answer_is_not_a_yes(results, valid):
    import tools
    slot = sorted(tools._INTERACTION_HARD_GATE_SLOTS)[0]
    got = tools._shape_trigger_result_validity({"interaction": "gift"}, {"results": [dict(r, slot=slot) for r in results]})
    assert got["valid"] is valid


# -- ACT: event options ---------------------------------------------------------------------------------------------------

def _rule(monkeypatch, event, option):
    """The rules the bridge was given for an option of an event that came. The refusal says that why is not told."""
    SH.reset()
    rig = Rig(monkeypatch)
    told(event, [option], ME)
    said = rig.do("event_rule", {"op": "set", "event": event, "answer": "option", "option": option})
    if event_twins.is_twin(event):           # told so once it came: another event opens in the same words
        assert said["blocked"]["raw_reason"] == "option_not_for_a_player", said
    else:
        assert said["blocked"]["raw_reason"] == "rule_not_taken" and "is not told" in said["blocked"]["summary"], said
    SH.reset()
    return [p for a, p in rig.sent if a == "set_event_rule" and p["op"] == "set"]


@needs_game
@pytest.mark.parametrize("event,option", [
    ("coronation_events.0205", "coronation_events.0205.e"),      # major_gold_value for an AI ruler, massive for a player
    ("coronation_events.0205", "coronation_events.0205.f"),      # major stress for massive
    ("coronation_events.0100", "coronation_events.0100.peace"),  # +10 county opinion for 20 years, an AI ruler's only
])
def test_an_option_the_game_eases_for_an_ai_ruler_is_not_taken(monkeypatch, event, option):
    assert not _rule(monkeypatch, event, option)


@needs_game
@pytest.mark.parametrize("event", ["feast.2501", "spymaster_task.0344"])
def test_a_hidden_option_named_by_its_place_is_refused(monkeypatch, event):
    assert not _rule(monkeypatch, event, 0)


@needs_game
@pytest.mark.parametrize("event", ["feast.2501", "spymaster_task.0344"])
def test_the_same_option_named_by_its_text_is_refused_too(monkeypatch, event):
    assert not _rule(monkeypatch, event, event + ".a")
