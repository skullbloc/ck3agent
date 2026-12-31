"""With CK3_BRIDGE_PLAYED_ACTS on: the decisions, wars, laws, answers to events and menu entries the bridge has asked as for a
played ruler reach it, and what it cannot ask that way stays closed. Without it: test_reopened.py."""
import asyncio
import json
import pathlib
import re

import pytest

import ai_terms as A
import do_intent_args as D
import faction_letters as FL
import mcp_server as M
import parity_reads as P
import redesign as R
import reopened
import seat_events as SE
from test_ai_terms import ME, Rig
from test_event_window import EFFECTS, FILE
from test_parity_own_ai_and_release import HIM, Bridge, ask

INCLUDE = pathlib.Path(__file__).resolve().parents[2] / "bridge" / "include"


@pytest.fixture(autouse=True)
def acts(monkeypatch):
    for w, v in reopened.ENV.items():
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv(reopened.ENV[reopened.ACTS], "1")


def _table(header, name):
    text = (INCLUDE / header).read_text()
    body = text[text.index(name + "[] = {"):]
    return body[:body.index("};")]


def test_the_bridge_and_the_server_keep_the_same_lists():
    assert set(re.findall(r'"(\w+)"', _table("script_templates.h", "kPlayedCbs"))) == A.PLAYED_CBS
    assert set(re.findall(r'"(\w+)"', _table("played_acts.h", "kPlayedDecisions"))) == A.PLAYED_DECISIONS
    assert set(re.findall(r'"(\w+)"', _table("played_acts.h", "kLaterDecisions"))) == A.LATER_DECISIONS
    assert set(re.findall(r'\{"(\w+)", "(\w+)"\}', _table("played_acts.h", "kClosedChoices"))) == \
        {(d, c) for d, cs in A.CLOSED_CHOICES.items() for c in cs}
    rows = dict(re.findall(r'\{"(\w+_interaction)", (true|false),', (INCLUDE / "asked_as_played.h").read_text()))
    asked = {k for k, v in rows.items() if v == "true"}
    three = set(reopened.SCHEMES)
    assert asked == P.ASKED_AS_PLAYED and three <= asked
    assert set(rows) - three <= P.open_interactions() and not three & P.open_interactions()


@pytest.mark.parametrize("decision", sorted(A.PLAYED_DECISIONS | A.LATER_DECISIONS))
def test_one_the_bridge_has_asked_as_played_goes_to_the_bridge(monkeypatch, decision):
    rig = Rig(monkeypatch)
    rig.do("take_decision", {"decision": decision, "option": "some_choice"})
    assert [p for a, p in rig.sent if a == "send_decision"][0]["option"] == "some_choice"
    assert R._decision_row({"id": decision, "available": True})["blocked"] is None
    cannot = R._decision_row({"id": decision, "available": False, "failures": ["asked_as_played_unavailable"]})
    assert cannot["blocked"]["raw_reason"] == "asked_as_played_unavailable"


def test_the_choice_is_an_argument_by_the_switch_and_not_by_what_was_asked_first(monkeypatch):
    """One process, the switch off, on and off again: a table kept from the first call refused the choice for good."""
    word = reopened.ENV[reopened.ACTS]
    for value, unknown in (("0", ["option"]), ("1", []), ("0", ["option"])):
        monkeypatch.setenv(word, value)
        assert D.unknown_args("take_decision", {"decision": "x", "option": "y"})[0] == unknown


@pytest.mark.parametrize("decision", sorted(A.CLOSED_DECISIONS - A.PLAYED_DECISIONS - A.LATER_DECISIONS)[::5])
def test_CONTROL_one_it_cannot_ask_so_stays_closed(monkeypatch, decision):
    rig = Rig(monkeypatch)
    assert rig.do("take_decision", {"decision": decision})["blocked"]["raw_reason"] == "decision_terms_for_ai" and rig.writes() == []


def test_a_choice_whose_end_the_bridge_does_not_follow_is_not_sent(monkeypatch):
    rig = Rig(monkeypatch)
    said = rig.do("take_decision", {"decision": "recruit_court_position_decision", "option": "invite_a_linguist_self"})
    assert said["blocked"]["raw_reason"] == "decision_terms_for_ai" and rig.writes() == []


def test_the_bridges_words_for_a_decision_it_did_not_take_are_known():
    for code, gate in (("decision_option_required: the options open now: a, b", "missing_required_argument"),
                       ("decision_option_not_open", "target_ineligible"), ("decision_has_no_options", "invalid_argument"),
                       ("decision_choice_unlisted", "engine_unreachable"),
                       ("decision_conditions_not_met: You must be Landed", "decision_unavailable"),
                       ("asked_as_played_unavailable", "engine_unreachable")):
        said = R.map_raw_reason(code)
        assert said["gate"] == gate and said["summary"] == code


def test_a_choice_the_bridge_cannot_list_is_refused_and_not_left_to_the_game():
    # a take without it sent the AI's own pick: 30 gold for a courtier the ruler never named
    d = {"name": "gdp_sponsor_merchant_company_decision", "shown": True, "valid": True, "cost_ok": True, "failures": []}
    for available in (True, None):
        row = R._decision_row({**d, "available": available, "choice": "unlisted"})
        assert row["blocked"]["raw_reason"] == "decision_choice_unlisted" and "choose a person" in row["blocked"]["summary"]
    row = R._decision_row({**d, "available": True, "choice": "option"})
    assert row["blocked"] is None and "option='list' takes nothing" in row["options"]
    assert "options" not in R._decision_row({**d, "available": True})
    assert R._decision_row({**d, "available": True})["blocked"] is None
    said = R._decision_row({**d, "available": False, "valid": False, "failures": ["is_landed"], "choice": "unlisted"})["blocked"]
    assert said.get("raw_reason") != "decision_choice_unlisted" and "is_landed" in said["summary"]


def test_the_door_refuses_the_rest_whatever_tool_asks(monkeypatch):
    rig = Rig(monkeypatch)
    for action, params in (("send_decision", {"character_id": ME, "decision_type": "council_of_toledo_decision"}),
                           ("send_decision", {"character_id": ME, "decision_type": "recruit_court_position_decision",
                                              "option": "invite_a_linguist_liege"}),
                           ("script_action", {"actor_id": ME, "template": "declare_war", "cb": "mpo_nomad_invasion_cb"}),
                           ("declare_war", {"actor_id": ME, "casus_belli": "mpo_nomad_invasion_cb"})):
        assert asyncio.run(M._send_and_wait(rig.state, action, params))["error"] == "not_a_player_action"
    assert rig.writes() == []


# -- answers to events ------------------------------------------------------------------------------------------------

LATER = """
zz.8 = { option = { name = zz.8.a trigger_event = { id = zz.7 days = 3 } }
         option = { name = zz.8.b inner_effect = yes trigger_event = { on_action = asking days = 3 } } }
zz.9 = { immediate = { inner_effect = yes } option = { name = zz.9.a outer_effect = yes } option = { name = zz.9.b plain_effect = yes } }
"""


@pytest.fixture
def files(tmp_path, monkeypatch):
    for d, n, text in (("events", "zz.txt", FILE + LATER), ("common/scripted_effects", "e.txt", EFFECTS),
                       ("common/on_action", "o.txt", "asking = { effect = { inner_effect = yes } }")):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
        (tmp_path / d / n).write_text(text)
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path))
    monkeypatch.setattr(SE, "_EVENT_CACHE", {})


@pytest.mark.parametrize("option,shut,needs", [
    ("zz.1.a", False, ""), ("zz.1.b", True, ""), (1, True, ""), ("zz.1.c", False, ""), ("zz.2.a", True, ""),
    ("zz.3.b", True, ""), ("zz.4.b", True, ""), ("zz.5.a", True, ""), ("zz.6.a", False, "played"), ("zz.6.b", False, ""),
    ("zz.6.c", False, "played"), ("zz.6.d", False, ""), ("zz.6.e", False, "played"), ("zz.7.a", False, "played"),
    ("zz.7.b", False, "played"), ("zz.7.c", False, ""), ("zz.7.d2", False, ""), ("zz.7.e", False, "played"),
    ("zz.7.none", True, ""), ("zz.8.a", False, "later"), ("zz.8.b", True, ""), ("zz.9.a", True, ""), ("zz.9.b", False, "")])
def test_what_the_window_would_not_let_a_player_choose(files, option, shut, needs):
    event = "zz.1" if option == 1 else option.rsplit(".", 1)[0]
    why, got = FL.window_terms(event, option)
    assert (bool(why), got) == (shut, needs)


def test_a_rule_says_what_the_bridge_must_do_for_its_options(files):
    for option, els, needs in (("zz.7.a", None, "played"), ("zz.7.c", None, None), ("zz.7.c", "zz.7.b", "played"),
                               ("zz.8.a", None, "later")):
        rule = {"event": option[:4], "answer": "option", "option": option, "needs": "stale", **({"else": els} if els else {})}
        assert SE.shut_rule(rule) is None and rule.get("needs") == needs


# -- menu entries -----------------------------------------------------------------------------------------------------

class Secret(Bridge):
    """The script's is_ai branch: the bridge's own check and send ask as for a played ruler; every other read asks as for an
    AI's, and there the hidden fact answers."""
    def __init__(self, hidden, shown=True):
        super().__init__()
        self.hidden, self.shown = hidden, shown

    def answer(self, a, p):
        if a == "query_interaction_check":
            self.asked.append((a, p))
            row = {"target_id": HIM, "sendable": self.shown, **({"answer": "yes", "accept_score": 100.0} if self.shown else
                   {"refused_by": "interaction_not_valid_for_target", "failed_check": "is_shown"})}
            return {"action": a, "success": True, "result": {"results": [row]}}
        if a == "query_trigger_result":
            self.asked.append((a, p))
            return {"action": a, "success": True, "results": [{"slot": s, "present": True, "result": not (s and self.hidden)} for s in range(5)]}
        if a in ("query_interaction_acceptance", "scheme_action"):
            self.asked.append((a, p))
            return {"action": a, "success": True, "valid": not self.hidden, "result": {"valid": not self.hidden}}
        return super().answer(a, p)


@pytest.mark.parametrize("name", sorted(P.ASKED_AS_PLAYED - set(reopened.SCHEMES)))
def test_a_hidden_fact_flips_and_no_answer_does(monkeypatch, name):
    short = name.removesuffix("_interaction")
    calls = [("discover", {"what": "acceptance", "interaction_type": name, "target_id": HIM}),
             ("discover", {"what": "trigger_result", "interaction_type": name, "target_id": HIM}),
             ("discover", {"what": "interaction_validity", "interaction": short, "target_id": HIM}),
             ("do", {"intent": "interact", "args": {"interaction": name, "target_id": HIM}})]
    for call in calls:
        a, b = Secret(False), Secret(True)
        outs = [json.loads(ask(x, call, monkeypatch=monkeypatch)[0]) for x in (a, b)]
        assert outs[0].get("blocked") == outs[1].get("blocked") and outs[0].get("result") == outs[1].get("result"), call
        assert not {x[0] for x in b.asked} & {"query_trigger_result", "query_interaction_acceptance", "scheme_action"}, call
    seen = [json.loads(ask(Secret(True, shown=s), calls[0], monkeypatch=monkeypatch)[0])["result"]["sendable"] for s in (True, False)]
    assert seen == [True, False]
    b = Secret(True)
    ask(b, calls[-1], monkeypatch=monkeypatch)
    assert [p for x, p in b.asked if x == "send_interaction" and p["interaction_type"] == name]


def test_what_a_send_needs_named_is_said():
    for code in ("secondary_actor_required", "secondary_recipient_required", "war_id_required", "title_id_required"):
        f = R._acceptance_fields({"sendable": False, "refused_by": code})
        assert f["refused"]["gate"] == "missing_required_argument" and "args." in f["refused"]["summary"]


# -- the list of decisions, as it reaches the seat ----------------------------------------------------------------------

def test_the_mark_of_a_choice_passes_the_door():
    # written by the bridge and dropped at the door: 521 rows without it, and a take that then refused
    import reply_fields as F
    row = {"name": "gdp_sponsor_merchant_company_decision", "shown": True, "choice": "unlisted", "ai_potential": True}
    for read in ("list_decisions_annotated", "list_valid_decisions"):
        kept = F.cut(read, {"decisions": [dict(row)]})["decisions"][0]
        assert kept["choice"] == "unlisted" and "ai_potential" not in kept


def test_a_long_list_of_decisions_is_cut_from_those_not_shown_and_names_the_rest():
    import reply_fit as F
    hid = [{"name": f"a_decision_the_game_does_not_show_{i}", "hash": i, "shown": False, "available": False,
            "blocked": "the game does not show it to you now"} for i in range(80)]
    his = {"name": "renounce_vow_of_poverty_decision", "hash": 1, "shown": True, "valid": True, "available": True, "cost": {}, "failures": []}
    for what in ("decisions_annotated", "valid_decisions"):
        sent = F.sent({"ok": True, "tool": "discover", "result": {"decisions": [*hid, his]}}, "discover", {"what": what})["result"]
        names = [r["name"] for r in sent["decisions"]]
        cut = sent["truncated"]["lists"][0]
        assert names[0] == his["name"] and 0 < len(names) < 81 and cut["of"] == 81 and cut["cut"] == 81 - len(names)
        assert "decisions" in json.dumps(cut) and "discover" in json.dumps(sent["truncated"])


def test_with_the_switch_off_no_choice_is_left_to_the_games_ai(monkeypatch):
    # the old way takes a decision by the game's AI call: its pick, the ruler's gold
    rig = Rig(monkeypatch)
    monkeypatch.delenv(R._reopened.ENV[R._reopened.ACTS], raising=False)
    d = {"name": "a_decision", "shown": True, "valid": True, "available": True, "failures": []}
    assert R._decision_row({**d, "choice": "option"})["blocked"]["raw_reason"] == "decision_option_unavailable"
    assert R._decision_row({**d, "choice": "unlisted"})["blocked"]["raw_reason"] == "decision_choice_unlisted"
    assert R._decision_row(dict(d))["blocked"] is None
    said = rig.do("take_decision", {"decision": "found_kingdom_decision", "option": "x"})
    assert said["blocked"]["gate"] == "unknown_argument" and rig.writes() == []


def test_both_ways_a_decision_is_sent_ask_for_its_choice_before_the_ai_call():
    src = pathlib.Path(__file__).resolve().parents[2] / "bridge/src"
    for f in ("action_handlers.cpp", "intent_dispatch.cpp"):
        text = (src / f).read_text()
        assert 0 < text.index("why = choice_left_to_the_ai(") < text.index("ai_try_decision(result_ptr, actor, decision)"), f
