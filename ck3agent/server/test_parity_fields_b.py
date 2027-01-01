"""docs/parity-fields-b.md: each field the `query` tool's bridge reads carry that a player does not see leaves at the
bridge door. Two bridge replies that differ in the hidden value alone come out the same, and the shown value beside it
still tells two replies apart (the control)."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import opinion_text  # noqa: E402
import mcp_server as M  # noqa: E402
import parity_reads as P  # noqa: E402

ME, HIM, OTHER = 39445, 38660, 36529


@pytest.fixture
def door(monkeypatch):
    """ask(action, params, reply): what a tool gets when the bridge answers `reply`."""
    def ask(action, params, reply, liege=0):
        async def raw(state, act, p, timeout=0):
            if act == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            if act == "query_character" and act != action:
                return {"id": p.get("character_id"), "liege_id": liege}
            return json.loads(json.dumps(reply))
        monkeypatch.setattr(M, "_send_raw", raw)
        st = M.BridgeState()
        st.connected, st._client = True, type("C", (), {"session_id": "s"})()
        return asyncio.run(M._send_and_wait(st, action, params))
    return ask


def scheme(**k):
    return {"scheme_id": 7, "type": "sway", "is_secret": False, "exposed": False, "schemer_id": HIM, "target_id": OTHER,
            "success_chance": 55, "start_date": "1070.01.01", **k}


def faction(**k):
    return {"faction_id": 1, "type": "independence_faction", "discontent": 100.0, "power_ratio": 90.0, "at_war": False,
            "ultimatum": "ai_may_press", "ultimatum_active": True, "can_fire_ultimatum": True, "threat_level": "critical",
            "ultimatum_progress_pct": 40.0, "ai_press_chance_pct": 40.0, **k}


QUIET = dict(ultimatum="none", ultimatum_active=False, can_fire_ultimatum=False, threat_level="high", ultimatum_progress_pct=0.0)


def quiet():
    f = faction(**QUIET)
    del f["ai_press_chance_pct"]
    return f


def threat(f):
    return {"factions": [f], "critical_threats": int(f["threat_level"] == "critical"), "high_threats": int(f["threat_level"] == "high")}


def realm(**k):
    return {"character_id": HIM, "domain_limit": 5, "vassal_count": 9, "vassal_limit": 60, **k}


def war(sieges, a=HIM, d=OTHER, **k):
    return {"wars": [{"war_id": 3, "primary_attacker": a, "primary_defender": d, "war_score": 20, "sieges": sieges, **k}]}


SIEGE = {"siege_id": 5, "besieger_id": HIM, "men": 900, "garrison": 300, "eta_days": 40}


def mood(**k):
    return {"total_opinion": -9, "active_modifiers": [{"modifier": "angry", "value": -9, "base_value": -20, "start_date": "1069.01.01",
                                                 "end_date": None, "decaying": True, **k}]}


def innov(**k):
    return {"innovations": [{"name": "innovation_x", "progress_pct": 40.0, "exposure_count": 1, "current_count": 2, **k}]}


def purse(**k):
    return {"id": HIM, "gold": 100.2, "prestige": 50.1, "piety": 7.3, "monthly_change": {"prestige": 1.23, "prestige_tail": 0.4}, **k}


ABOUT = {"character_id": HIM}
#: (why, action, params, reply, the same with only the hidden value changed, the same with a shown value changed or None)
CASES = [
    ("his open scheme on another", "query_schemes", ABOUT, {"character_id": HIM, "schemes": [scheme()], "count": 1},
     {"character_id": HIM, "schemes": [], "count": 0},
     None),                                       # not even one on the seat: that would say who is behind it
    ("his found-out plot on another", "query_schemes", ABOUT,
     {"character_id": HIM, "schemes": [scheme(is_secret=True, exposed=True)], "count": 1},
     {"character_id": HIM, "schemes": [], "count": 0}, None),
    ("a scheme of another against him", "query_incoming_schemes", ABOUT,
     {"character_id": HIM, "incoming_schemes": [scheme(schemer_id=OTHER, target_id=HIM, exposed=True)], "count": 1},
     {"character_id": HIM, "incoming_schemes": [], "count": 0},
     {"character_id": HIM, "incoming_schemes": [scheme(schemer_id=ME, target_id=HIM)], "count": 1}),
    ("an open scheme on the seat not found out", "query_incoming_schemes", {"character_id": 0},
     {"character_id": ME, "incoming_schemes": [scheme(target_id=ME)], "count": 1},
     {"character_id": ME, "incoming_schemes": [], "count": 0},
     {"character_id": ME, "incoming_schemes": [scheme(target_id=ME, is_secret=True, exposed=True)], "count": 1}),
    ("when a found-out scheme began", "query_incoming_schemes", {"character_id": ME},
     {"character_id": ME, "incoming_schemes": [scheme(target_id=ME, is_secret=True, exposed=True)]},
     {"character_id": ME, "incoming_schemes": [scheme(target_id=ME, is_secret=True, exposed=True, start_date="1071.05.05")]},
     {"character_id": ME, "incoming_schemes": [scheme(target_id=ME, is_secret=True, exposed=True, success_chance=10)]}),
    ("that the AI will not press", "query_faction_threat", {"character_id": ME}, threat(faction()), threat(quiet()),
     threat(faction(discontent=60.0, **QUIET))),
    ("the same, his factions", "query_factions", {"character_id": 0}, {"factions": [faction()]}, {"factions": [quiet()]},
     {"factions": [faction(at_war=True)]}),
    ("the same, those he may join", "query_joinable_factions", {"character_id": ME}, {"factions": [faction()]},
     {"factions": [quiet()]}, {"factions": [faction(is_leader=True, demand_cooldown_until="1090.01.01")]}),
    ("the base of a discontent", "query_factions", {"character_id": 0}, {"factions": [faction(base_discontent_pct=10.0)]},
     {"factions": [faction(base_discontent_pct=90.0, disabled=True)]}, {"factions": [faction(power_ratio=10.0)]}),
    ("how many vassals he may have", "query_realm", ABOUT, realm(), realm(vassal_limit=20), realm(domain_limit=4)),
    ("the sieges of a war between others", "query_wars", ABOUT, war([SIEGE]), war([]), war([SIEGE], war_score=30)),
    ("what a mood was at first", "query_opinion_breakdown", {"actor_id": HIM, "target_id": ME}, mood(),
     mood(base_value=-40, start_date="1050.01.01"), mood(value=-8)),
    ("the same of his own liege", "query_opinion_breakdown", {"actor_id": HIM, "target_id": OTHER}, mood(),
     mood(base_value=-40, start_date="1050.01.01"), mood(value=-8)),
    ("the exposure counters", "query_innovation_progress", {"culture_id": 9}, innov(), innov(exposure_count=8, current_count=9),
     innov(progress_pct=50.0)),
    ("a culture's rate", "query_research_speed", {"culture_id": 9}, {"culture_id": 9, "research_speed_modifier": 0.1},
     {"culture_id": 9, "research_speed_modifier": 0.4}, {"culture_id": 8}),
    ("the part of his prestige's balance", "query_character", ABOUT, purse(),
     purse(monthly_change={"prestige": 1.23, "prestige_tail": 0.9}), purse(monthly_change={"prestige": 2.0})),
    ("the coins behind the point", "query_character", ABOUT, purse(), purse(gold=99.8, prestige=49.9, piety=7.1), purse(gold=120.0)),
    ("the same in the character browser", "search_characters", {"filter": "rulers"}, {"characters": [{"id": HIM, "gold": 100.2}]},
     {"characters": [{"id": HIM, "gold": 99.9}]}, {"characters": [{"id": HIM, "gold": 98.0}]}),
]


@pytest.mark.parametrize("why, action, params, one, two, shown", CASES, ids=[c[0] for c in CASES])
def test_two_replies_that_differ_in_the_hidden_value_come_out_the_same(door, why, action, params, one, two, shown):
    assert one != two
    a, b = door(action, params, one, OTHER), door(action, params, two, OTHER)
    assert a == b, why
    assert shown is None or door(action, params, shown, OTHER) != a


def test_the_seats_own_replies_keep_these_fields(door):
    assert door("query_realm", {"character_id": ME}, realm(character_id=ME))["vassal_limit"] == 60
    assert door("query_character", {"character_id": ME}, purse(id=ME)) == purse(id=ME)
    assert door("query_wars", {"character_id": ME}, war([SIEGE], a=ME)) == war([SIEGE], a=ME)
    assert door("query_wars", ABOUT, war([SIEGE], attackers=[HIM, ME])) == war([SIEGE], attackers=[HIM, ME])
    assert door("query_opinion_breakdown", {"actor_id": ME, "target_id": HIM}, mood()) == \
        {**mood(modifier=opinion_text.UNREAD), "reasons_note": P.REASONS_NOTE}
    assert door("query_research_speed", {"culture_id": 0}, {"research_speed_modifier": 0.1}) == {"note": P.RESEARCH_NOTE}
    own = {"character_id": ME, "schemes": [scheme(schemer_id=ME, agents=[1])]}
    assert door("query_schemes", {"character_id": ME}, own) == own


def test_a_field_left_out_is_named_and_never_a_zero(door):
    for action, params, reply, field in (
            ("query_realm", ABOUT, realm(), "vassal_limit"),
            ("query_opinion_breakdown", {"actor_id": HIM, "target_id": ME}, mood(), "base_value"),
            ("query_innovation_progress", {"culture_id": 9}, innov(), "exposure_count")):
        out = door(action, params, reply)
        assert field not in json.dumps({k: v for k, v in out.items() if k != "hidden_from_player"})
        assert field in out.get("hidden_from_player", ()), (action, out)
    w = door("query_wars", ABOUT, war([SIEGE]))["wars"][0]
    assert "sieges" not in w and w["hidden_from_player"] == ["sieges"] and "not shown" in w["hidden_why"]
    assert "not shown to a player" in door("query_schemes", ABOUT, {"character_id": HIM, "schemes": []})["parity_note"]


@pytest.mark.parametrize("params", [{"character_id": 0}, {"character_id": ME}])
def test_a_plot_whose_owner_did_not_read_is_not_taken_for_the_seats_own(door, params):
    plot = {"scheme_id": 1, "type": "murder", "is_secret": True, "exposed": False}
    assert door("query_incoming_schemes", params, {"incoming_schemes": [plot]})["incoming_schemes"] == []


def test_the_bridges_grades_of_a_threat_are_not_passed_on(door):
    r = door("query_faction_threat", {"character_id": ME}, threat(quiet()))
    assert r["factions"][0]["ultimatum"] == "ai_may_press"
    assert not {"critical_threats", "high_threats"} & set(r) and "threat_level" not in r["factions"][0]


def test_no_query_route_is_open_without_its_screen_named():
    assert P.UNTRACED == frozenset() and all(P.TRACED[r] for r in P.TRACED if r.startswith("query:"))


def test_two_purses_shown_equal_stand_by_name_and_not_by_which_is_fuller(door):
    """query(characters, sort=gold): the program sorts by the exact purse, the window prints whole coins."""
    rows = [{"id": 1, "name": "Zed", "gold": 100.4}, {"id": 2, "name": "Abe", "gold": 99.6}, {"id": 3, "name": "Bo", "gold": 7.0}]
    out = door("search_characters", {"sort": "gold"}, {"characters": rows, "sort": "gold", "sort_order": "desc"})
    assert [r["name"] for r in out["characters"]] == ["Abe", "Zed", "Bo"]
    up = P.ties_by_name({"characters": rows[::-1], "sort": "gold", "sort_order": "asc"})
    assert [r["name"] for r in up["characters"]] == ["Bo", "Abe", "Zed"]
    # a value the rows do not show orders nobody
    hid = P.ties_by_name({"characters": [{"id": 1, "name": "B"}, {"id": 2, "name": "A"}], "sort": "age"})
    assert [r["name"] for r in hid["characters"]] == ["A", "B"]
    # CONTROL: values that differ as shown keep the game's order
    keep = [{"id": 1, "name": "Z", "skills": {"martial": 9}}, {"id": 2, "name": "A", "skills": {"martial": 3}}]
    assert P.ties_by_name({"characters": keep, "sort": "martial"})["characters"] == keep
