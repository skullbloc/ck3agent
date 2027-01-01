"""A reply hands over a ready call only when its condition was read and holds: a war's victory by the game's own check, the
medicine focus by the wait since the last, a mercenary company never as read to be hireable. Through the real MCP server with a
recording stand-in bridge. And greed is not steered above 0: the game sizes gifts to a ruler by it."""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402

GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
ME, HIM, OTHER = 39445, 38660, 70001
DAY = 43800000 + 24 * (1069 * 365 + 334)            # 1069.12.01 as the game counts it


class Rig:
    def __init__(self, monkeypatch, replies):
        self.sent = []

        async def raw(state, action, params, timeout=0):
            p = dict(params or {})
            self.sent.append((action, p))
            if action in replies:
                r = replies[action]
                return json.loads(json.dumps(r(p) if callable(r) else r))
            if action == "get_bridge_state":
                return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            if action == "get_controlled_roster":
                return {"success": True, "roster": [ME]}
            if action == "get_tick_info":
                return {"success": True, "tick": 100, "game_date": "1070.01.10", "paused": True}
            if action == "query_character":
                who = int(p.get("character_id") or ME)
                return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "age": 30, "house_id": 7,
                        "primary_title_id": who % 1000, "has_realm": True, "liege_id": 0, "top_liege_id": who}
            return {"success": True}
        state = M.BridgeState()
        state.connected = True
        state._client = type("Client", (), {"session_id": "s"})()
        monkeypatch.setattr(M, "_send_raw", raw)
        monkeypatch.setattr(M, "_get_state", lambda: state)

    def call(self, tool, args):
        out = asyncio.run(M.mcp.call_tool(tool, args))
        return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))


def _calls(v):
    if isinstance(v, dict):
        for k, x in v.items():
            if k == "next_call":
                yield x
            yield from _calls(x)
    elif isinstance(v, list):
        for x in v:
            yield from _calls(x)


def _war(leader):
    w = {"war_id": 77, "attacker_id": leader, "defender_id": HIM, "is_attacker": True, "attackers": sorted({leader, ME}),
         "defenders": [HIM], "war_score": 100, "cb_type": "claim_cb", "target_titles": [5], "name": "War"}
    return {"get_active_wars": {"success": True, "wars": [w]},
            "query_war_score_breakdown": {"success": True, "total_warscore": 100, "total_warscore_source": "engine_cached",
                                          "breakdowns": [{"war_id": 77, "total": 100, "cached_tick": 3}]}}


VIEWS = [("observe", {}), ("inspect", {"subject": "war_score"}), ("plan_war", {})]


@pytest.mark.parametrize("tool,args", VIEWS)
def test_no_victory_is_offered_in_a_war_another_leads(monkeypatch, tool, args):
    assert list(_calls(Rig(monkeypatch, _war(OTHER)).call(tool, args))) == []


@pytest.mark.parametrize("tool,args", VIEWS)
def test_no_victory_is_offered_that_the_game_s_check_did_not_open(monkeypatch, tool, args):
    """The stand-in's end_war check answers without opening we_win; news.we_win_rows then offers nothing, these three do."""
    assert list(_calls(Rig(monkeypatch, _war(ME)).call(tool, args))) == []


def _focus():
    return {"query_lifestyle": {"success": True, "current_focus": "martial_strategy_focus", "focus_date_set": DAY,
                                "game_date": "1070.01.10", "perks": []},
            "query_maa_types": {"success": True, "government": "feudal_government", "types": []}}


def test_the_medicine_focus_is_refused_a_month_after_the_last(monkeypatch):
    said = Rig(monkeypatch, _focus()).call("do", {"intent": "lifestyle", "args": {"focus": "learning_medicine_focus"}})
    assert said["blocked"]["raw_reason"] == "focus_cooldown"


def test_the_health_page_says_the_focus_must_wait(monkeypatch):
    lever = Rig(monkeypatch, _focus()).call("inspect", {"subject": "health"})["result"]["levers"]["medicine_focus"]
    assert lever.get("blocked") or lever.get("not_checked")


@pytest.mark.skipif(not (GAME / "common/script_values").is_dir(), reason="no game files here")
def test_a_gift_to_a_greedy_ruler_is_a_larger_one():
    """What `steer` writes is not only what the AI chooses by: the coin a gift brings its receiver grows with his greed."""
    text = (GAME / "common/script_values/00_scheme_values.txt").read_text(encoding="utf-8-sig")
    body = re.sub(r"\s+", " ", text[text.index("\ngift_value = {"):][:900])
    assert "scope:recipient.ai_greed > 0 } add = { value = scope:recipient.ai_greed divide = 4 }" in body


@pytest.mark.parametrize("tool,args", VIEWS)
def test_a_victory_the_game_s_check_opens_is_offered(monkeypatch, tool, args):
    async def opens(_gw, me, enemy):
        return {"open_terms": ["we_win"]} if (me, enemy) == (ME, HIM) else None
    monkeypatch.setattr(M.redesign, "end_war_open_terms", opens)
    assert [c["args"]["args"]["terms"] for c in _calls(Rig(monkeypatch, _war(ME)).call(tool, args))]


def test_greed_is_not_written_above_zero(monkeypatch):
    rig = Rig(monkeypatch, {})
    for tool, args in (("steer", {"personality": {"greed": 1}}), ("set_phase", {"overrides": {"greed": 40}})):
        said = rig.call(tool, args)
        assert said["ok"] is False and "greed" in said["blocked"]["summary"], said
    assert not [a for a, _p in rig.sent if a == "set_ai_personality"]
    rig.call("steer", {"personality": {"greed": -40, "honor": 60}})
    assert [p["greed"] for a, p in rig.sent if a == "set_ai_personality"] == [-40]
    assert rig.call("steer", {"personality": {"greed": 0}})["ok"] is False


def test_a_company_is_never_listed_as_read_to_be_hireable(monkeypatch):
    rig = Rig(monkeypatch, {"query_hireable_mercenaries": {"success": True, "count": 1, "companies": [
        {"company_id": 5, "in_range": True, "troops": 300, "regiments": [{"maa_type": "levies", "men": 300}]}]},
        "query_realm": {"success": True, "realm_total_counties": 3}})
    said = rig.call("do", {"action_class": "mercenaries"})["result"]
    assert said["available"] == [] and [r["company_id"] for r in said["unchecked"]] == [5], said


@pytest.mark.parametrize("own,held", ((40, -1), (0, -1), (-35, -35), (None, -1)))
def test_any_steer_holds_greed_below_zero(monkeypatch, own, held):
    """Greed and boldness both at 0 or above let the game make an AI ruler a conqueror (yearly_on_actions.txt)."""
    engine = {} if own is None else {"engine": {"greed": own, "boldness": -10}}
    rig = Rig(monkeypatch, {"get_ai_personality": {"success": True, **engine}})
    rig.call("steer", {"personality": {"boldness": 50}})
    assert [(p["boldness"], p["greed"]) for a, p in rig.sent if a == "set_ai_personality"] == [(50, held)]


@pytest.mark.skipif(not (GAME / "common/scripted_effects").is_dir(), reason="no game files here")
def test_the_game_s_two_weights_for_a_conqueror():
    text = (GAME / "common/scripted_effects/00_ai_value_effects.txt").read_text(encoding="utf-8-sig")
    body = text[text.index("\nai_chance_to_become_conqueror_effect = {"):][:900]
    assert "ai_boldness >= 0" in body and "ai_greed >= 0" in body


@pytest.mark.parametrize("wars,reason", (([{"war_id": 1, "cb_type": "fp3_free_house_member_cb"}], "execution_in_house_war"),
                                         ([{"war_id": 1}], None), (None, None)))
def test_no_execution_pays_by_a_steered_honor(monkeypatch, wars, reason):
    rig = Rig(monkeypatch, {"get_active_wars": {"success": wars is not None, "wars": wars}})
    said = rig.call("do", {"intent": "interact", "args": {"interaction": "execute_prisoner_interaction", "target_id": HIM}})
    assert said["ok"] is False and said["blocked"].get("raw_reason") == reason, said
    assert not [a for a, _p in rig.sent if a in ("send_interaction", "send_player_interaction", "script_action")]


def test_an_execution_in_another_war_goes_on_to_the_game(monkeypatch):
    rig = Rig(monkeypatch, {"get_active_wars": {"success": True, "wars": [{"war_id": 1, "cb_type": "claim_cb"}]},
                            "query_character": {"success": True, "id": ME, "alive": True, "faith_key": "catholic", "traits": []}})
    rig.call("do", {"intent": "interact", "args": {"interaction": "execute_prisoner_interaction", "target_id": HIM}})
    assert [p for _a, p in rig.sent if "execute_prisoner" in json.dumps(p)]


def test_a_peace_check_that_broke_off_is_no_yes():
    R = M.redesign

    class Gw:
        def __init__(self, code):
            self.code = code

        async def read(self, action, params=None, **kw):
            return {"success": True, "result": {"results": [{"target_id": HIM, "sendable": False, "refused_by": self.code}]}}
    ask = lambda code: asyncio.run(R.peace_validity(Gw(code), ME, "white_peace_interaction", HIM))["possible"]   # noqa: E731
    assert [ask(c) for c in ("tls_pipeline_SIGSEGV", "tls_guard_unreadable", "unknown", None)] == [None] * 4
    assert ask("target_would_reject") is True and ask("send_conditions_not_met") is False


@pytest.mark.skipif(not (GAME / "common/men_at_arms_types").is_dir(), reason="no game files here")
def test_every_other_condition_of_a_regiment_type_is_named():
    """can_recruit beside the innovation and the two governments: each type with more is in ALSO_ASKED, and no other."""
    import maa_rules
    text = "\n".join(re.sub(r"#.*", "", f.read_text(encoding="utf-8-sig")) for f in (GAME / "common/men_at_arms_types").glob("*.txt"))
    more = set()
    for t in (*maa_rules.FREE_TYPES, *maa_rules.BY_INNOVATION):
        m = re.search(rf"(?ms)^{t} = \{{(.*?)^\}}", text)
        if m and re.search(r"heritage_|_eastern_siege_weapons_|_ban\b", m[1]):
            more.add(t)
    assert more == set(maa_rules.ALSO_ASKED)
    t = (GAME / "common/scripted_triggers/10_tgp_triggers.txt").read_text(encoding="utf-8-sig")
    east = t[t.index("culture_uses_eastern_siege_weapons_trigger = {"):].split("\n}")[0]
    said = {"viet": "Vietnamese"}
    named = re.findall(r"has_cultural_pillar = heritage_(\w+)", east)
    assert named and all(said.get(h, h.capitalize()) in maa_rules.ALSO_ASKED["onager"] for h in named)


def _merc_world():
    faction = {"faction_id": 75, "type": "claimant_faction", "leader_id": HIM, "leader_character_id": HIM,
               "leader_name": "Hugo", "discontent": 20.0, "power_ratio": 107.0, "power_pct_of_liege": 107.0,
               "member_count": 1, "county_count": 0, "at_war": False, "ultimatum": "none", "members": [HIM],
               "member_rows": [{"id": HIM, "name": "Hugo", "is_leader": True, "military_strength": 1100}]}
    threat = {"success": True, "character_id": ME, "discontent_threshold_pct": 100.0, "factions": [faction], "faction_count": 1}
    return {"query_faction_threat": threat, "query_factions": threat, "query_lifestyle": {"success": True, "perks": []},
            "query_hireable_mercenaries": {"success": True, "count": 1, "companies": [
                {"company_id": 12, "label": "Band", "troops": 900, "regiments": [{"maa_type": "levies", "men": 900}]}]},
            "query_realm": {"success": True, "realm_total_counties": 3, "character_id": ME},
            "query_maa_types": {"success": True, "government": "feudal_government", "types": []},
            "query_levy_readiness": {"success": True, "military_current": 1000},
            "query_character": {"success": True, "id": ME, "alive": True, "name": "N", "gold": 900.0,
                                "income_breakdown": {"total_monthly": 10.0}, "ruler_tier": 3, "age": 30,
                                "has_realm": True, "liege_id": 0}}


def test_every_reply_that_offers_a_company_says_the_hire_is_not_checked(monkeypatch):
    import faction_war_read as W
    page = Rig(monkeypatch, _merc_world()).call("inspect", {"subject": "factions", "character_id": ME})["result"]
    hire = page["war_read"][0]["strength"]["closing_hire"]
    assert hire["company_id"] == 12 and hire["not_checked"] == W.HIRE_NOT_CHECKED
    line = Rig(monkeypatch, _merc_world()).call("observe", {"character_id": ME})["result"]["faction_line"]
    assert "hire Band" in line and "hire not checked" in line
    asked = Rig(monkeypatch, _merc_world())
    got = asked.call("do", {"intent": "hire_merc", "character_id": ME, "args": {"company_id": 12, "check": True}})["result"]
    assert got["affordable"] is True and got["not_checked"] == W.HIRE_NOT_CHECKED
    assert "hire_mercenary" not in [a for a, _p in asked.sent]
