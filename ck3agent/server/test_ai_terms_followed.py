"""What two readings of the game's files found an AI ruler gets that a player does not, further down than an act's own terms
(an event it sets off, a price at the send, an answer to his standing), and that none of it goes out: the real MCP server over a
recording stand-in bridge."""
import asyncio
import json
import pathlib
import re

import pytest

import mcp_server as M
import redesign as R
import ai_terms as A
from test_ai_terms import FOURTH, GAME, HIM, ME, THIRD, Rig, _blocks, _files, needs_game

TEMPLATES = pathlib.Path(__file__).resolve().parents[2] / "bridge/include/script_templates.h"
REPO_MOD = (pathlib.Path(__file__).resolve().parents[1]
            / "policy_mod/ck3agent_policies/events/ck3agent_policy_events.txt")


def _event(name):
    for f in sorted((GAME / "events").rglob("*.txt")):
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        if re.search(rf"(?m)^{re.escape(name)}\s*=\s*\{{", text):
            return " ".join(_blocks(text)[name].split())
    raise AssertionError(name)


def _file(folder, name):
    return " ".join(_files(folder)[name].split())


# -- ACT: two open decisions whose price the game waives for an AI ruler who has not got it ------------------------------

@needs_game
def test_the_game_charges_a_player_what_it_waives_for_an_ai_ruler():
    assert "is_ai = no prestige > medium_prestige_value } } add_prestige = medium_prestige_loss" in _event("stress_trait_coping_decisions.2501")
    assert "is_ai = no short_term_gold >= low_skill_court_physician_cost } } pay_treasury_or_gold" in _event("health.3001")
    assert "on_action = stress_loss_reclusive" in _file("decisions", "stress_loss_reclusive_decision")
    assert "health.3001" in _file("decisions", "recruit_court_position_decision")


@pytest.mark.parametrize("decision", ["stress_loss_reclusive_decision", "recruit_court_position_decision"])
def test_a_decision_whose_event_is_free_for_an_ai_ruler_is_not_sent(monkeypatch, decision):
    rig = Rig(monkeypatch)
    rig.do("take_decision", {"decision": decision})
    assert "send_decision" not in rig.writes()


# -- ACT: the standing policy enters a liege's holy war of attack, which the button refuses a vassal -----------------------

class PolicyRig(Rig):
    def __init__(self, monkeypatch):
        super().__init__(monkeypatch)
        plain = M._send_raw

        async def raw(state, action, params, timeout=0):
            if action in ("query_script_log", "script_action"):
                self.sent.append((action, dict(params or {})))
                return {"success": True, "mod_enabled": True, "guard": "ran", "token": "SACT_1", "marks": [], "errors": [],
                        "policies": {"join_liege_wars": True}, "script_log_channel": {"state": "open"}}
            return await plain(state, action, params, timeout)
        monkeypatch.setattr(M, "_send_raw", raw)


@needs_game
def test_the_button_asks_a_vassal_that_his_liege_defends_in_a_holy_war():
    pick = " ".join(_blocks(_files("character_interactions")["join_war_interaction"])["can_be_picked"].split())
    holy = pick[pick.index("limit = { is_religious_war = yes }"):]
    assert "join_war_interaction_recipient_not_def_GHW" in holy and "any_war_defender = { this = scope:recipient }" in holy


def test_the_policy_is_not_switched_on_and_may_be_switched_off(monkeypatch):
    """The mod's event asks two of the button's conditions only, so no seat sets it; a save that holds it can drop it."""
    text = re.sub(r"#.*", "", REPO_MOD.read_text(encoding="utf-8-sig"))
    assert "is_religious_war" not in text
    rig = PolicyRig(monkeypatch)
    said = rig.do("set_policy", {"policy": "join_liege_wars", "on": True})
    assert said["ok"] is False and "join_war" in str(said) and not [a for a, _ in rig.sent if a == "script_action"]
    rig.do("set_policy", {"policy": "join_liege_wars", "on": False})
    assert [p for a, p in rig.sent if a == "script_action"][0]["template"] == "clear_policy"


# -- ACT: a revocation or an arrest every AI vassal accepts from an AI ruler who is a conqueror or the Great Khan ----------

@needs_game
@pytest.mark.parametrize("name,who", [("revoke_title_interaction", "ai_should_get_conqueror_bonuses = yes"),
                                      ("imprison_interaction", "has_trait = greatest_of_khans")])
def test_the_game_makes_the_answer_yes_for_an_ai_ruler_only(name, who):
    accept = " ".join(_blocks(_files("character_interactions")[name])["ai_accept"].split())
    m = re.search(r"scope:puppet_or_actor = \{ is_ai = yes OR = \{([^}]*)\} \} scope:recipient = \{ is_ai = yes \} add = 500", accept)
    assert m and who in m[1]


def test_a_revocation_asks_first_whether_the_ruler_is_a_conqueror(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("interact", {"interaction": "revoke_title_interaction", "target_id": HIM, "title_id": 5})
    asked = [json.dumps(p) for a, p in rig.sent if a in ("script_action", "query_trigger_result")]
    assert "send_interaction" not in rig.writes() or asked


# -- READY: designate_heir "available" with an elective title and a co-rulership unread ------------------------------------

class HeirRig(Rig):
    KID = 70009

    def __init__(self, monkeypatch):
        super().__init__(monkeypatch)
        plain = M._send_raw

        async def raw(state, action, params, timeout=0):
            out = await plain(state, action, params, timeout)
            if action == "query_character":
                who = int((params or {}).get("character_id") or ME)
                out.update(prestige=2000.0, house_id=3, dynasty_id=3, traits=[], children=[self.KID] if who == ME else [],
                           ruler_tier=4)
            if action == "query_realm_laws":
                out["active_laws"] = [{"name": "crown_authority_3", "group_name": "crown_authority"}]
            if action == "query_succession":
                out.update(primary_heir_id=self.KID)
            return out
        monkeypatch.setattr(M, "_send_raw", raw)


@needs_game
def test_the_game_asks_more_of_a_designation_than_the_lever_reads():
    d = _file("character_interactions", "designate_heir_interaction")
    assert "has_title_law_flag = elective_succession_law" in d and "diarchy_is_co_rulership" in d


def test_designate_heir_is_not_called_available_unasked(monkeypatch):
    rig = HeirRig(monkeypatch)
    lever = rig.call("succession_plan", {"character_id": ME})["result"]["levers"]["designate_heir"]
    asked = [p for a, p in rig.sent if a == "query_interaction_check" and p.get("interaction_type") == "designate_heir_interaction"]
    assert lever["available"] is not True or asked or lever["unread"], lever


# -- the ruler's standing, the promise, the range ------------------------------------------------------------------------

def flat(rel: str) -> str:
    text = (GAME / rel).read_text(encoding="utf-8-sig")
    return " ".join(re.sub(r"#.*", "", text).split())


@needs_game
def test_the_game_charges_an_ai_for_a_wedding_promise_at_the_send_and_frees_his_wedding_options():
    f = flat("common/character_interactions/00_marriage_interactions.txt")
    assert re.search(r"is_ai = yes [^}]*\} (?:scope:actor = \{ )?remove_short_term_gold = ai_wedding_promise_gold_actor", f) \
        or "remove_short_term_gold = ai_wedding_promise_gold_actor" in f
    w = flat("common/activities/activity_types/wedding.txt")
    assert len(re.findall(r"limit = \{ (?:root = \{ )?is_ai = yes \}(?: \})? multiply = 0", w)) >= 8


@pytest.mark.parametrize("options", [["grand_wedding_promise"], "grand_wedding_promise"])
def test_a_grand_wedding_promise_is_not_sent(monkeypatch, options):
    rig = Rig(monkeypatch)
    rig.do("interact", {"interaction": "arrange_marriage_interaction", "target_id": HIM, "secondary_actor_id": THIRD,
                        "secondary_recipient_id": FOURTH, "send_options": options})
    sent = [p for a, p in rig.sent if a == "send_interaction"]
    assert not any("grand_wedding_promise" in str(p) for p in sent)


@needs_game
def test_the_game_lets_a_great_khan_of_the_ai_revoke_and_imprison_without_refusal():
    for f in ("00_revoke_title_interaction.txt", "00_prison_interactions.txt"):
        text = flat(f"common/character_interactions/{f}")
        at = [m.start() for m in re.finditer(r"has_character_modifier = the_great_khan_modifier", text)]
        assert any("is_ai = yes" in text[i - 300:i + 300] and "add = 500" in text[i - 600:i + 600] for i in at), f


@needs_game
def test_the_game_gives_a_godking_of_the_ai_a_quarter_of_a_pilgrimage_s_price():
    assert re.search(r"has_variable = mandala_godking is_ai = yes \} multiply = 0\.25",
                     _file("script_values", "pilgrimage_activity_cost_value"))
    assert flat("common/activities/activity_types/pilgrimage.txt").count("add = pilgrimage_activity_cost_value") == 2


def test_the_bridge_asks_a_pilgrimage_what_it_asks_the_three_wars_with_the_same_discount():
    src = TEMPLATES.read_text(encoding="utf-8")
    body = src[src.index("activity_guard("):]
    assert "mandala_godking" in body[:body.index("\n}")]


@pytest.mark.parametrize("asked", [{"character_id": HIM, "target_id": 0}, {"character_id": 0, "target_id": HIM}])
def test_a_range_without_its_other_side_is_of_the_seat_s_ruler_not_of_character_0(monkeypatch, asked):
    rig = Rig(monkeypatch)
    rig.call("query", {"domain": "diplomatic_range", **asked})
    sent = [p for a, p in rig.sent if a == "query_diplomatic_range"]
    assert sent and all({p["character_id_a"], p["character_id_b"]} == {ME, HIM} for p in sent)




def test_the_same_0_is_put_right_for_an_opinion(monkeypatch):
    rig = Rig(monkeypatch)
    asyncio.run(M._send_and_wait(rig.state, "query_opinion", {"actor_id": HIM, "target_id": 0}))
    assert [p["target_id"] for a, p in rig.sent if a == "query_opinion"] == [ME]


def _standing(monkeypatch, marks):
    rig = Rig(monkeypatch)
    plain = M._send_raw

    async def raw(state, action, params, timeout=0):
        if action == "script_action" and params.get("template") == "own_standing":
            return {"success": True, "guard": "ran" if marks else "unseen", "marks": list(marks), "token": ""}
        return await plain(state, action, params, timeout)
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig


@pytest.mark.parametrize("args", [{"interaction": "revoke_title_interaction", "target_id": HIM, "title_id": 5},
                                  {"interaction": "imprison_interaction", "target_id": HIM}])
def test_a_plain_ruler_s_goes_out_and_a_conqueror_s_a_khan_s_and_an_unread_one_s_do_not(monkeypatch, args):
    rig = _standing(monkeypatch, ("READ",))
    rig.do("interact", args)
    assert "send_interaction" in rig.writes()
    for marks in (("CONQUEROR", "READ"), ("KHAN", "READ"), ()):
        rig = _standing(monkeypatch, marks)
        said = rig.do("interact", args)
        assert "send_interaction" not in rig.writes() and said["ok"] is False
        assert "Nothing was sent" in str(said)


def test_no_war_goes_out_from_a_conqueror():
    src = TEMPLATES.read_text(encoding="utf-8")
    guard = src[src.index("inline std::string declare_guard("):]
    assert "NOT = { has_variable = conqueror }" in guard[:guard.index("\n}")]
    assert "CONQUEROR_PRICE" in R.DECLARE_WHY


@needs_game
def test_every_decision_that_sets_off_something_asking_who_runs_its_ruler_is_closed_or_was_read():
    import faction_letters as F
    import seat_events as S
    root, found = S.game_dir(), set()
    asks = F.ai_effects(root)
    for p in sorted((root / "common/decisions").rglob("*.txt")):
        for name, body in F.parse(p.read_text(encoding="utf-8-sig", errors="replace")):
            does = F._unsaid([(k, v) for k, v in body if k == "effect"]) if isinstance(body, list) else []
            if does and (F._asks_ai(does) or set(F._words(does)) & asks):
                found.add(name)
    assert len(found) > 140
    assert found - A.SHUT_DECISIONS == {"sale_of_titles_decision", "commission_epic_decision", "found_kingdom_decision",
                                          "convert_to_local_culture_decision"} <= set(A.OPEN_DECISIONS)


# -- marrying one of no house ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("side", ["secondary_recipient_id", "secondary_actor_id"])
@pytest.mark.parametrize("house,sent", [({"house_id": 7, "dynasty_id": 8}, True), ({"house_id": None, "dynasty_id": None}, False),
                                        ({}, False)])
def test_the_ruler_himself_marries_no_one_of_no_house(monkeypatch, side, house, sent):
    rig = Rig(monkeypatch)
    raw, her = M._send_raw, 70003

    async def one(state, action, params, timeout=0):
        out = await raw(state, action, params, timeout)
        if action == "query_character" and int((params or {}).get("character_id") or 0) == her:
            out = {k: v for k, v in out.items() if k not in ("house_id", "dynasty_id")} | house
        return out
    monkeypatch.setattr(M, "_send_raw", one)
    other = "secondary_actor_id" if side == "secondary_recipient_id" else "secondary_recipient_id"
    said = rig.do("interact", {"interaction": R.PAIR_INTERACTION, "target_id": HIM, other: ME, side: her})
    assert ("send_interaction" in rig.writes()) is sent and (said["ok"] or "house" in str(said))


def test_what_an_option_starts_is_followed_and_a_word_that_tests_for_it_is_not():
    import faction_letters as F
    started = lambda text: {w for w in F._words(F.parse(text)) if w.startswith("start:")}      # noqa: E731
    assert started("create_story = story_x") == {"start:story_x"}
    assert started("start_scheme = { type = murder target_character = root }") == {"start:murder"}
    assert started("start_war = { casus_belli = some_cb target = root }") == {"start:some_cb"}
    assert started("has_activity_type = activity_feast") == set()
