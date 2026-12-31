"""The writes the bridge carries out without the game's own check are held to a player's rules here, before anything is sent:
regiments (type and number), laws, a child's education, a regiment's place, and a guard whose own read failed."""
import asyncio
import pathlib
import re

import pytest

import maa_rules as Rules
import redesign as R

ME = 31762
ALL = ("innovation_mustering_grounds", "innovation_house_soldiers", "innovation_men_at_arms", "innovation_standing_armies")


class Gw:
    def __init__(self, gov="feudal_government", tier=3, have=0, known=(), wars=None, title_tier=2):
        self.gov, self.tier, self.have, self.known, self.wars, self.title_tier = gov, tier, have, known, wars, title_tier
        self.writes, self.health = [], "ok"

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        p = params or {}
        if action == "query_character":
            return {"id": p.get("character_id") or ME, "alive": True, "name": "x", "gold": 900.0, "age": 30, "ruler_tier": self.tier}
        if action == "query_maa_types":
            return {"gold": 900.0, "government": self.gov, "note": "decided by the game at recruit",
                    "regiment_refs": {"personal": self.have, "title": 0} if self.have is not None else None,
                    "types": [{"maa_type": t, "recruit_cost": 75.0, "affordable": True, "fielded_regiments": 0}
                              for t in ("bowmen", "onager", "torch_bearers")]}
        if action == "query_innovation_progress":
            return {} if self.known is None else {"innovations": [{"name": n, "is_known": True} for n in self.known]
                                                  + [{"name": "innovation_catapult", "is_known": False}]
                                                  * ("innovation_catapult" not in self.known)}
        if action == "query_available_law_changes":
            return {"groups": [{"group_name": "crown_authority", "current_law": "crown_authority_0", "options": [{"name": "crown_authority_1"}]},
                               {"group_name": "gender_laws", "current_law": "male_preference_law", "options": [{"name": "equal_law"}]}]}
        if action == "get_active_wars":
            return self.wars or {"wars": []}
        if action == "query_title_hierarchy":
            return {"title": {"title_id": 9, "key": "c_x", "tier": self.title_tier}} if self.title_tier else {"error": "timeout"}
        if action == "query_trigger_result":
            return {"results": [{"slot": 0, "result": True}]}
        return {}

    async def read_many(self, specs):
        return [await self.read(a, p) for a, p in specs]

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        return {"success": True, "status": "applied"}

    def game(self):
        return {"tick": 1, "date": "1070.01.01", "paused": True}


def do(gw, intent, **a):
    env = asyncio.run(R.do_impl(gw, intent=intent, args=a))
    return (env.get("blocked") or {}).get("raw_reason") or (env.get("blocked") or {}).get("gate"), [w[0] for w in gw.writes]


def recruit(kind, **k):
    return do(Gw(**k), "men_at_arms", action="recruit", maa_type=kind)


@pytest.mark.parametrize("kind", ["light_footmen", "bowmen", "light_horsemen", "pikemen_unit"])
@pytest.mark.parametrize("gov", ["feudal_government", "tribal_government", "clan_government"])
def test_a_plain_type_is_recruited(kind, gov):
    assert recruit(kind, gov=gov) == (None, ["maa_recruit"])


def test_a_type_waits_for_its_innovation():
    assert recruit("onager") == ("maa_locked", [])
    assert recruit("onager", known=("innovation_catapult",)) == (None, ["maa_recruit"])


@pytest.mark.parametrize("kind", ["torch_bearers", "huscarl", "house_guard", "accolade_maa_archers", "Bowmen", "no_such_type"])
def test_a_type_whose_unlock_is_not_read_is_refused(kind):
    # a recorded game was sold torch_bearers, which only a nomad may have
    assert recruit(kind, known=ALL) == ("maa_locked", [])


@pytest.mark.parametrize("tier, known, most", [(2, (), 2), (3, (), 3), (4, ALL[:2], 6), (5, ALL, 9)])
def test_the_number_is_left_to_the_games_own_check(tier, known, most):
    """A legacy, a perk or a house can allow one more than is counted here: the bridge asks the game before it recruits."""
    assert recruit("bowmen", tier=tier, known=known, have=most - 1) == (None, ["maa_recruit"])
    assert recruit("bowmen", tier=tier, known=known, have=most) == (None, ["maa_recruit"])


@pytest.mark.parametrize("bad", [dict(gov=None), dict(gov="nomad_government")])
def test_what_did_not_read_refuses(bad):
    reason, went = recruit("bowmen", **bad)
    assert reason and went == []


def test_a_type_that_waits_for_an_innovation_is_refused_when_the_innovations_did_not_read():
    assert recruit("onager", known=None)[1] == []


def test_the_listing_says_what_may_be_recruited_and_how_many():
    env = asyncio.run(R.do_impl(Gw(have=1), action_class="men_at_arms"))
    assert [r["do_call"]["args"]["args"]["maa_type"] for r in env["result"]["available"]] == ["bowmen"]
    assert "regiments 1, at most 3" in str(env["warnings"]) and "decided by the game at recruit" not in str(env)
    assert asyncio.run(R.do_impl(Gw(have=3), action_class="men_at_arms"))["result"]["available"] == []


@pytest.mark.parametrize("law", ["equal_law", "male_only_law", "crowned_king", "province_war_law_3"])
def test_a_law_the_bridge_sets_free_is_not_sent(law):
    assert do(Gw(), "change_law", law=law) == ("law_not_checked", [])


@pytest.mark.parametrize("law", ["crown_authority_1", "tribal_authority_2", "partition_succession_law"])
def test_a_law_the_game_checks_is_sent(law):
    assert do(Gw(), "change_law", law=law)[1] == ["change_realm_law"]


def test_the_law_rule_is_the_bridges():
    src = (pathlib.Path(__file__).parents[2] / "bridge/src/action_handlers.cpp").read_text()
    body = src[src.index("static bool is_high_stakes_law("):][:1800]
    words = set(re.findall(r'strstr\(law_name, "(\w+)"\)', body))
    assert words == {"crown_authority", "tribal_authority", "succession"}
    assert all(R.law_is_checked(k) for k in ("crown_authority_1", "tribal_authority_3", "single_heir_succession_law"))
    assert not any(R.law_is_checked(k) for k in ("male_only_law\0succession", "male_only_law", "male_only_law succession",
                                                 "male_only_law\nsuccession", "", None))


def test_the_law_listing_offers_only_those():
    env = asyncio.run(R.do_impl(Gw(), action_class="laws"))
    assert [r["group"] for r in env["result"]["unchecked"]] == ["crown_authority"] and "gender_laws" in str(env["warnings"])


@pytest.mark.parametrize("row,where", [
    ({"possible": True}, "unchecked"), ({"possible": True, "not_read": ["x"]}, "unchecked"), ({}, "unchecked"),
    ({"possible": None, "missing": ["your culture's x (unread)"]}, "unchecked"),
    ({"possible": False, "missing": ["y"]}, "unavailable")])
def test_a_law_is_never_called_available_its_price_and_opponents_are_asked_when_it_is_sent(row, where):
    got = "unavailable" if R._row_fails(row) else "unchecked" if R._row_unchecked(row, "laws") else "available"
    assert got == where


@pytest.mark.parametrize("focus", ["education_martial", " Education_Martial"])
def test_an_education_focus_never_lands_on_the_ruler(focus):
    assert do(Gw(), "lifestyle", focus=focus) == ("education_focus_closed", [])


@pytest.mark.parametrize("intent", ["set_education_focus", "appoint", "set_obligation", "move_capital"])
def test_a_write_past_the_games_check_is_closed_and_not_offered(intent):
    a = {"focus": "education_martial", "seat": "councillor_steward", "councillor_id": 7, "vassal_id": 8, "obligation": "x",
         "level": 0, "title_id": 9}
    assert do(Gw(), intent, **a) == (f"{intent}_retired", []) and intent not in R.INTENTS


def raw(y, day=0):
    return 43800000 + (y * 365 + day) * 24


@pytest.mark.parametrize("focus_set, today, sent", [
    (53144328, "1066.09.15", True),                  # the start of a game: a player's first pick (a recorded number)
    (53144328, "1070.09.18", False),                 # a recorded game changed it here, 48 months on
    (53144328, "1071.09.14", False), (53144328, "1071.09.15", True), (raw(1081, 10), "1081.01.11", False),
    (None, "1080.01.01", False), (raw(1000), "", False)])
def test_a_focus_changes_every_sixty_months(focus_set, today, sent):
    class G(Gw):
        async def read(self, action, params=None):
            if action == "query_lifestyle":
                return {"current_focus": "x_focus", "focus_date_set": focus_set, "game_date": today}
            return await super().read(action, params)

        def game(self):
            return {"tick": 1, "date": today, "paused": True}
    assert bool(do(G(), "lifestyle", focus="martial_strategy_focus")[1]) is sent


def test_a_ruler_with_no_focus_picks_one():
    class G(Gw):
        async def read(self, action, params=None):
            return {"current_focus": None} if action == "query_lifestyle" else await super().read(action, params)
    assert do(G(), "lifestyle", focus="martial_strategy_focus")[1]


def test_the_games_date_number():
    assert R.game_date_of(53144328) == (1066, 9, 15) and R.game_date_of(raw(867)) == (867, 1, 1) and R.game_date_of(0) is None


def test_a_regiment_is_not_stationed():
    assert do(Gw(), "men_at_arms", action="station", regiment_id=7, location_id=55) == ("station_closed", [])


@pytest.mark.parametrize("name", ["grant_titles_interaction", "grant_titles", " grant_titles_interaction "])
@pytest.mark.parametrize("k", [dict(tier=None), dict(title_tier=None), dict(title_tier=3)])
def test_a_grant_whose_ranks_did_not_read_or_that_leaves_the_realm_is_not_sent(name, k):
    assert do(Gw(**k), "interact", interaction=name, target_id=501, title_id=9)[1] == []


def test_a_partial_war_list_takes_no_faith():
    wars = {"wars": [{"war_id": 1, "attacker_id": 40, "defender_id": ME}], "degraded": True}
    assert do(Gw(wars=wars), "interact", interaction="convert_at_war_interaction", target_id=40)[1] == []


def test_the_types_and_the_number_follow_the_tables():
    assert Rules.cap(3, "feudal_government", set(ALL)) == 7 and Rules.cap(3, "administrative_government", set()) is None
    assert not set(Rules.FREE_TYPES) & set(Rules.BY_INNOVATION)


@pytest.mark.parametrize("action", ["station", "unstation", " Station"])
def test_no_regiment_is_moved(action):
    assert do(Gw(), "men_at_arms", action=action, regiment_id=3, location_id=4)[1] == []


def test_a_council_task_goes_to_the_games_check_and_never_to_the_script():
    g = Gw()
    assert "council_task" in [i for i in R.INTENTS] and ("council_task", "") not in R.SCRIPT_ROUTES
    sent = do(g, "council_task", task="task_collect_taxes", seat="councillor_steward")[1]
    assert sent and "script_action" not in str(sent)
    assert do(Gw(), "council_task", task="task_disrupt_schemes", target_character_id=9) == ("council_target_not_checked", [])
    assert do(Gw(), "council_task", task="task_find_secrets", target_character_id=9) == ("council_court_task_closed", [])


def test_a_guest_is_not_taken_out_of_an_activity():
    raw, sent = do(Gw(), "host_activity", activity="leave")
    assert raw == "bad_activity" and sent == []


@pytest.mark.parametrize("focus", ["martial_adventurer_focus", "wanderer_x_focus", "stewardship_domain", "x"])
def test_a_focus_of_no_landed_ruler_is_refused(focus):
    assert do(Gw(), "lifestyle", focus=focus) == ("focus_not_for_this_ruler", [])


@pytest.mark.parametrize("age", [15, 3, None])
def test_a_childs_focus_is_refused(age):
    class G(Gw):
        async def read(self, action, params=None):
            r = await super().read(action, params)
            return {**r, "age": age} if action == "query_character" else r
    assert do(G(), "lifestyle", focus="stewardship_domain_focus") == ("focus_needs_an_adult", [])


@pytest.mark.parametrize("opts, sent", [(None, False), ([], False), (["diarchy_ending_gift_cash"], True),
                                        (["diarchy_ending_gift_cash", "diarchy_ending_gift_hook"], False)])
def test_an_entrenched_regency_ends_with_one_parting_gift(opts, sent):
    out = do(Gw(), "interact", interaction="liege_dismiss_entrenched_regency_interaction", target_id=9,
             **({} if opts is None else {"send_options": opts}))
    assert bool(out[1]) == sent and (sent or out[0] == "parting_gift_not_named")
