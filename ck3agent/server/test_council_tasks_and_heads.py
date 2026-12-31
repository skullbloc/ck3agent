"""Council tasks and an execution whose terms the game eases for a ruler its AI plays, through the real MCP server."""
import re

import pytest

import redesign as R
from test_ai_terms import _blocks, _files, needs_game
from test_ready_calls_asked import HIM, ME, Rig


def _sent(monkeypatch, intent, args, **who):
    rig = Rig(monkeypatch, {"query_character": lambda p: {"success": True, "id": int(p.get("character_id") or ME), "alive": True, "age": 40,
                                                          "faith_key": "catholic", "traits": [{"name": "brave"}], **who},
                            "get_active_wars": {"success": True, "wars": []}})
    rig.call("do", {"intent": intent, "args": args})
    return [a for a, _p in rig.sent if a in ("set_council_task", "send_interaction")]


@pytest.mark.parametrize("task", ["task_foreign_affairs", "task_domestic_affairs", "task_religious_relations", "task_manage_guards", " Task_Foreign_Affairs "])
def test_a_task_that_pays_at_once_is_not_set(monkeypatch, task):
    assert _sent(monkeypatch, "council_task", {"task": task}) == []


def test_other_tasks_are_set_and_only_a_county_task_takes_a_title(monkeypatch):
    assert _sent(monkeypatch, "council_task", {"task": "task_collect_taxes"}) == ["set_council_task"]
    assert _sent(monkeypatch, "council_task", {"task": "task_disrupt_schemes", "target_title_id": 470}) == []


@needs_game
def test_the_two_lists_are_the_games():
    tasks = {k: str(v) for k, v in _files("council_tasks").items() if k.startswith("task_")}
    assert len(tasks) > 60
    for k, body in tasks.items():
        if k == "task_culture_minister":        # its kurultai version is on the list, and a seat's name turns the one into the other
            assert "task_kurultai_culture_1" in body and R.EASED_TASKS.fullmatch(k)
            continue
        assert bool(re.search(r"liege\s*\??\s*=\s*\{\s*is_ai\s*=\s*no\s*\}", body)) == bool(R.EASED_TASKS.fullmatch(k)), k
        if re.search(r"task_type\s*=\s*task_type_county", body):
            assert R.TITLE_TASKS.fullmatch(k), k
        elif "task_type_" in body:
            assert not R.TITLE_TASKS.fullmatch(k), k


@needs_game
def test_the_narrowed_tasks_are_the_games_and_no_others():
    """Both ways: a county task with a condition on is_ai = yes has its words here, and one without has none."""
    triggers = _files("scripted_triggers")
    for k, body in {k: str(v) for k, v in _files("council_tasks").items() if k.startswith("task_")}.items():
        asks = _blocks(body).get("potential_county", "")
        asks += "".join(str(triggers.get(t)) for t in re.findall(r"(\w+_trigger)\s*=\s*yes", asks))
        own = re.search(r"\bis_ai\s*=\s*yes", asks) is not None
        cloned = re.search(r"clone\s*=\s*task_develop_county", body) is not None
        assert bool(R.narrowed_task(k)) == (own or cloned), k
        court = "task_type_court" in body or re.search(r"clone\s*=\s*task_bestow_royal_favor", body) is not None
        assert bool(R.COURT_TASKS.fullmatch(k)) == court, k


@pytest.mark.parametrize("task,sent", [("task_find_secrets", False), ("task_bestow_royal_favor", False), ("Task_Find_Secrets ", False),
                                       ("task_disrupt_schemes", True)])
def test_a_task_on_a_court_is_never_sent(monkeypatch, task, sent):
    assert bool(_sent(monkeypatch, "council_task", {"seat": "spymaster", "task": task})) is sent


@pytest.mark.parametrize("task,said", [("task_develop_county", "capital county"), ("task_increase_control", None)])
def test_a_refused_county_says_the_rule_may_be_the_ais(monkeypatch, task, said):
    rig = Rig(monkeypatch, {"set_council_task": {"success": False, "action": "set_council_task", "requested": task, "task_used": task,
                                                 "assignable": False, "applied": False, "reason": "target_rejected"}})
    out = rig.call("do", {"intent": "council_task", "args": {"seat": "steward", "task": task, "target_title_id": 470}})
    text = str(out.get("blocked"))
    assert out["ok"] is False and ("rulers the game's AI plays" in text) is bool(said) and (said or "") in text


@pytest.mark.parametrize("cost", [{}, {"gold": 45.0}])
def test_an_acceptance_without_a_price_says_it_is_not_read(cost):
    out = R._acceptance_fields({"sendable": True, "answer": "yes", "accept_score": 1.0, "engine_cost": cost})
    assert out.get("price") == (cost or None) and ("price_not_read" in out) is (not cost)


@pytest.mark.parametrize("who,options,sent", [
    ({}, None, True), ({"faith_key": "tengri_pagan"}, None, False), ({"faith_key": "tengri_pagan"}, ["execution_public"], False),
    ({"faith_key": "tengri_pagan"}, ["execution_beheaded"], True), ({"traits": [{"name": "nomadic_philosophy"}]}, None, False),
    ({"faith_key": None}, None, False), ({"traits": None}, None, False)])
def test_the_head_is_kept_only_as_the_way_chosen(monkeypatch, who, options, sent):
    args = {"interaction": "execute_prisoner_interaction", "target_id": HIM, **({"send_options": options} if options else {})}
    assert bool(_sent(monkeypatch, "interact", args, **who)) is sent
