"""An event the game shows to no player is told to no seat; a call a reply gives is one the toolkit takes; a chaplain moved to
another county is a change."""
import json

import pytest

import faction_letters as FL
import ruler_health as H
from test_ready_calls_asked import GAME, HIM, ME, Rig

needs_game = pytest.mark.skipif(not GAME.is_dir(), reason="the game is not installed here")


def _find(v, want):
    if isinstance(v, dict):
        if want(v):
            yield v
        for x in v.values():
            yield from _find(x, want)
    elif isinstance(v, list):
        for x in v:
            yield from _find(x, want)


def _news(monkeypatch, later):
    """The second `observe` of a game in which `later` (action -> reply) is new since the first."""
    world = {"get_active_wars": {"success": True, "wars": []},
             "query_event_rules": {"success": True, "hook_installed": True, "last_seq": 0, "picks": [],
                                   "seats": [{"character_id": ME, "rules": []}]},
             "query_faction_threat": {"success": True, "factions": []}, "query_factions": {"success": True, "factions": []}}
    month = [0]
    world["get_tick_info"] = lambda p: {"success": True, "tick": 100 + 720 * month[0],
                                        "game_date": f"1070.0{1 + month[0]}.10", "paused": True}
    rig = Rig(monkeypatch, world)
    rig.call("observe", {"depth": "news"})
    month[0] = 1
    world.update(later)
    return rig, rig.call("observe", {"depth": "news"})


def _pick(event, options):
    ref = {"index": 0, "key": options[0]}
    return {"query_event_rules": {"success": True, "hook_installed": True, "last_seq": 1,
                                  "seats": [{"character_id": ME, "rules": []}], "picks": [
                                      {"seq": 1, "date": "1070.02.05", "character_id": ME, "event": event, "options": options,
                                       "ai_pick": ref, "applied": ref, "rule": None, "gold": 500.0}]}}


# -- LEAK ---------------------------------------------------------------------------------------------------------------

@needs_game
def test_the_event_is_one_the_game_shows_to_no_player():
    """The control. intrigue_dread.4010 runs on a freed prisoner and only if his gaoler had marked him for torture."""
    assert FL.window_shut("intrigue_dread.4010") == "the game shows this event to no player"


@needs_game
@pytest.mark.parametrize("how", ["news", "list"])
def test_an_event_no_player_sees_is_not_told(monkeypatch, how):
    rig, said = _news(monkeypatch, _pick("intrigue_dread.4010", [""]))
    if how == "list":
        said = rig.call("do", {"intent": "event_rule", "args": {"op": "list"}})
    assert "intrigue_dread" not in json.dumps(said)


def test_two_events_told_by_one_name_have_one_list_of_options(monkeypatch):
    """The spy found a councillor honest (5021), or found nothing (5022): one title and one text in the window."""
    lists = []
    for event, options in (("yearly.5021", ["yearly.5021.a", "yearly.5021.b.b", "yearly.5021.c"]),
                           ("yearly.5022", ["yearly.5022.a", "yearly.5021.b.b"])):
        with pytest.MonkeyPatch.context() as mp:
            _, said = _news(mp, _pick(event, options))
        row = next(_find(said, lambda v: v.get("event") == "yearly.5021"))
        lists.append({k: v for k, v in row.items() if k != "next"})
    assert lists[0] == lists[1]


# -- READY --------------------------------------------------------------------------------------------------------------

def test_the_health_page_offers_no_closed_decision_when_the_evaluation_did_not_run(monkeypatch):
    def me(p):
        return {"success": True, "id": int(p.get("character_id") or ME), "alive": True, "name": "N", "age": 30, "stress": 180,
                "traits": [{"name": "athletic"}, {"name": "drunkard"}]}
    said = Rig(monkeypatch, {"query_character": me, "list_decisions_annotated": {"success": True, "decisions": []}}).call(
        "inspect", {"subject": "health", "character_id": ME})
    assert "stress_loss_drunkard_decision" in json.dumps(said)      # the page does offer the open one
    assert "stress_loss_athletic_decision" in H.STRESS_DECISIONS
    assert "stress_loss_athletic_decision" not in json.dumps(said)


def test_a_faction_whose_power_did_not_read_is_not_called_safe(monkeypatch):
    said = Rig(monkeypatch, {
        "query_alliances": lambda p: {"success": True, "own_military_strength": 1000, "alliances": []},
        "query_faction_threat": {"success": True, "factions": [{"faction_id": 1, "type": "independence_faction",
                                                                "discontent": 90}]}}).call(
        "query", {"domain": "relative_power", "character_id": ME, "target_id": HIM})
    assert said["result"]["largest_faction_power_pct"] == "unread" and said["result"]["factions_unread"]


# -- A write that landed -----------------------------------------------------------------------------------------------

def _chaplain(monkeypatch, before, after):
    """The chaplain works on `before`; the seat sends him to 463; the bridge, which compares the task's name, says no change."""
    import mcp_server as M
    monkeypatch.setattr(M, "_REFUSALS", type(M._REFUSALS)())
    at = [before]

    def seats(p):
        return {"success": True, "character_id": ME, "seats": [{"position_key": "councillor_court_chaplain", "task_name": "task_develop_county",
                "target_province_id": at[0] + 1000, "target_title_id": at[0], "target_title_key": f"c_{at[0]}"}]}

    def move(p):
        at[0] = after
        return {"success": False, "action": "set_council_task", "requested": "task_develop_county", "assignable": True,
                "applied": False, "unchanged": True, "reason": "no_change_already_set"}
    return Rig(monkeypatch, {"query_council_tasks": seats, "set_council_task": move}).call(
        "do", {"intent": "council_task", "args": {"task": "task_develop_county", "target_title_id": 463}})


def test_the_same_task_moved_to_another_county_is_applied(monkeypatch):
    said = _chaplain(monkeypatch, 2399, 463)
    assert said["verdict"] == "applied" and said["result"]["raw"]["moved_from_title_id"] == 2399


@pytest.mark.parametrize("before,after", [(463, 463), (2399, 2399)])
def test_a_task_that_did_not_move_is_no_change(monkeypatch, before, after):
    said = _chaplain(monkeypatch, before, after)
    assert said["verdict"] == "rejected"
    # on the same county it is held back before the send; a task the game was given again is not called untouched
    assert said["blocked"]["raw_reason"] == ("council_task_already_set" if before == 463 else "council_task_set_again")
    assert "no-op" not in json.dumps(said) and "restart" in json.dumps(said)


@pytest.mark.parametrize("seat,args,held", [
    ({"task_name": "task_collect_taxes"}, {"task": "task_collect_taxes"}, True),
    ({"task_name": "task_collect_taxes"}, {"task": "task_collect_taxes", "seat": "steward"}, True),
    ({"task_name": "task_collect_taxes"}, {"task": "task_collect_taxes", "seat": "marshal"}, False),
    ({"task_name": "task_collect_taxes_minister"}, {"task": "task_collect_taxes", "seat": "steward"}, True),
    ({"task_name": "task_collect_taxes_minister"}, {"task": "task_collect_taxes"}, False),
    ({"task_name": "task_other", "target_province_id": 9}, {"task": "task_other"}, False),              # a target that did not read
    ({"task_name": "task_develop_county", "target_province_id": 9}, {"task": "task_develop_county", "target_title_id": 463}, False),
    ({"task_name": "task_develop_county"}, {"task": "task_develop_county"}, False),
    ({"task_name": "task_collect_taxes", "vacant": True}, {"task": "task_collect_taxes"}, False)])
def test_a_task_set_again_is_held_back_only_where_task_and_target_read(seat, args, held):
    import asyncio
    import redesign as R

    class Gw:
        async def read(self, action, params=None):
            return {"success": True, "character_id": ME, "seats": [{"position_key": "councillor_steward", **seat}]}
    blk = asyncio.run(R._council_task_already_set(Gw(), {"actor_id": ME, **args}))
    assert (blk is not None) is held
    if held:
        assert "does not send it. Nothing was sent" in blk["summary"]


@needs_game
def test_the_list_of_hidden_events_is_the_files():
    """The files are asked for each event of the list; the whole list is taken from them by the maintainers' sweep."""
    import event_twins as ET
    assert all(FL.window_shut(e) == "the game shows this event to no player" for e in ET.HIDDEN)
