"""do(intent='end_war'), the script layer's peace, and the three
fixes beside it (the war-declaration arguments, the council task's character
target).

end_war with terms sends make_peace's own interaction; without terms the bridge's
end_war template (bridge/include/script_templates.h) only reads the war. Its guards are the game's and are logged beside the write as the
token's marks (LEADS, OPEN_<TERMS>, SCORE_GE_<n>); the server turns them into
the reading. The terms are named from the ruler's side; the words that read
from either side are refused by name.

The fakes answer in the EMITTER's keys: script_action / query_script_log
(action_handlers.cpp do_script_action: guard, marks, read_only; do_query_script_log:
guard, marks), query_wars (query_handlers.cpp:4657 primary_attacker,
primary_defender), query_cb_validity_strict (query_handlers.cpp do_query_cb_validity_strict:
cb_name, target_mode "none"|"claim"|"title", declarable).
"""
import asyncio
import re
from pathlib import Path

import pytest

import redesign as R
from test_script_actions import Gw, ran, scripts_sent, ME, FOE, COURTIER, HEADER

WAR = 41


@pytest.fixture(autouse=True)
def _instant(monkeypatch):
    async def instant(_s=0):
        return None
    monkeypatch.setattr(R, "_SLEEP", instant)


def run(c):
    return asyncio.run(c)


def _war(wid=WAR, atk=ME, dfn=FOE):
    return {"war_id": wid, "name": "Claim on Meath", "primary_attacker": atk, "primary_defender": dfn,
            "attackers": [atk], "defenders": [dfn]}


class WarGw(Gw):
    """Gw plus the war list (query_wars all/verbose) and the war-end ledger."""

    async def read(self, action, params=None):
        if action == "query_wars":
            self.reads.append((action, dict(params or {})))
            if self.state.get("wars_unread"):
                return {"success": False, "reason": "read_timeout"}
            return {"success": True, "wars": [dict(w) for w in self.state["war_list"]]}
        if action == "query_war_history":
            self.reads.append((action, dict(params or {})))
            return {"wars": [w for w in self.state.get("ended", []) if w["war_id"] == params.get("war_id")]}
        if action == "query_script_log" and "token" in (params or {}):
            r = await super().read(action, params)
            r["marks"] = self.state.get("late_marks", [])
            return r
        return await super().read(action, params)


def gw_with(reply, marks=(), wars=None, on_write=None, **state):
    st = {"war_list": [_war()] if wars is None else wars}
    st.update(state)
    if isinstance(reply, dict):
        reply = dict(reply, marks=list(marks))
    return WarGw(reply, state=st, on_write=on_write)


def end(gw, **args):
    return run(R.do_impl(gw, intent="end_war", character_id=ME, args=args))


# ── the terms ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("word", ["surrender", "victory", "enforce_demands", "Surrender"])
def test_a_word_that_reads_from_either_side_is_refused_by_name_and_nothing_is_sent(word):
    gw = gw_with(ran("end_war"))
    env = end(gw, enemy_id=FOE, terms=word)
    assert env["verdict"] == "rejected" and env["blocked"]["gate"] == "invalid_argument", env
    assert env["blocked"]["raw_reason"] == "ambiguous_peace_terms"
    for t in ("we_win", "we_yield"):
        assert t in env["blocked"]["summary"], env["blocked"]["summary"]
    assert env["blocked"]["fix"]["accepted"] == ["we_win", "we_yield"]
    assert scripts_sent(gw) == []


@pytest.mark.parametrize("word", ["peace", "attacker", 3, ["we_win"]])
def test_any_other_word_is_refused_unknown_naming_the_three(word):
    gw = gw_with(ran("end_war"))
    env = end(gw, enemy_id=FOE, terms=word)
    assert env["blocked"]["raw_reason"] == "unknown_peace_terms", env
    assert "we_yield" in env["blocked"]["summary"] and scripts_sent(gw) == []


def test_the_terms_are_the_bridges():
    src = HEADER.read_text()
    m = re.search(r"kPeaceTerms\[\] = \{([^}]*)\}", src)
    assert m and re.findall(r'"([a-z_]+)"', m.group(1)) == list(R.END_WAR_TEMPLATE_TERMS)
    # The seat's terms are the template's less the refused ones (player parity)
    assert list(R.END_WAR_TERMS) == [t for t in R.END_WAR_TEMPLATE_TERMS if t not in R.END_WAR_REFUSED_TERMS]
    assert re.search(r'\{"end_war", Template::kEndWar\}', src)
    assert not set(R.END_WAR_AMBIGUOUS) & set(R.END_WAR_TERMS)


def test_an_enemy_is_required():
    gw = gw_with(ran("end_war"))
    env = end(gw, terms="we_yield")
    assert env["blocked"]["gate"] == "missing_required_argument" and scripts_sent(gw) == []
    assert env["blocked"]["fix"]["rejected_fields"] == ["enemy_id"]


# ── the write ────────────────────────────────────────────────────────────────

def _peace(row, refused=None, **replies):
    import test_war_intents as W
    done = {"intent_id": "si_100_1_1", "status": "rejected" if refused else "completed",
            **({"rejection_reason": refused} if refused else {})}
    gw = W.WarGateway(replies={"query_wars": W._active(*([row] if row else [])), "query_intent_results": {"results": [done]},
                               **replies})
    return W, gw


@pytest.mark.parametrize("side", ["attacker", "defender"])
@pytest.mark.parametrize("terms", ["we_win", "we_yield"])
def test_the_terms_go_by_the_peace_screens_own_interaction(terms, side):
    import test_war_intents as W
    row = W._war_row() if side == "attacker" else W._war_row(atk=W.ENEMY, dfn=W.ME)
    W, gw = _peace(row, refused="interaction_not_valid_for_target")
    env = run(R.do_impl(gw, intent="end_war", character_id=W.ME, args={"enemy_id": W.ENEMY, "terms": terms}))
    won = "victory" if (terms == "we_win") == (side == "attacker") else "defeat"
    (act, p), = gw.writes
    assert act == "send_interaction" and p["interaction_type"] == f"end_war_attacker_{won}_interaction"
    assert p["target_id"] == W.ENEMY and p["actor_id"] == W.ME
    assert env["verdict"] == "rejected" and env["result"]["asked"] == {"intent": "end_war", "terms": terms}


def test_no_war_led_against_that_enemy_sends_nothing():
    W, gw = _peace(None)
    env = run(R.do_impl(gw, intent="end_war", character_id=W.ME, args={"enemy_id": W.ENEMY, "terms": "we_yield"}))
    assert env["blocked"]["raw_reason"] == "no_war_led_against_enemy" and gw.writes == []


def test_an_unread_war_list_sends_nothing():
    gw = gw_with(ran("end_war"), wars_unread=True)
    env = end(gw, enemy_id=FOE, terms="we_yield")
    assert env["blocked"]["raw_reason"] == "wars_unread" and gw.writes == []


# ── the read-only form ───────────────────────────────────────────────────────

def test_no_terms_reads_the_war_the_score_and_the_open_terms():
    gw = gw_with(ran("end_war", read_only=True),
                 marks=["LEADS", "OPEN_WHITE_PEACE", "OPEN_WE_YIELD", "SCORE_GE_50", "SCORE_GE_25", "SCORE_GE_0",
                        "SCORE_GE_M25", "SCORE_GE_M50", "SCORE_GE_M100"])
    env = end(gw, enemy_id=FOE)
    assert scripts_sent(gw) == [{"actor_id": ME, "target_id": FOE, "template": "end_war"}], "no terms sent"
    assert env["ok"] is True and env.get("verdict") not in ("applied", "rejected"), env
    r = env["result"]
    assert r["check"] is True and r["reading"]["leads_war_against_enemy"] is True
    assert r["reading"]["our_war_score"]["at_least"] == 50 and r["reading"]["our_war_score"]["below"] == 100
    assert set(r["ends_with"]) == {"we_yield"}
    assert r["wars_between_you"][0]["war_id"] == WAR


def test_check_true_with_terms_is_still_a_read():
    gw = gw_with(ran("end_war", read_only=True), marks=["LEADS", "OPEN_WE_YIELD"])
    env = end(gw, enemy_id=FOE, terms="we_win", check=True)
    assert "terms" not in scripts_sent(gw)[0] and env["result"]["check"] is True


def test_a_read_whose_marks_were_never_seen_is_a_read_failure():
    gw = gw_with(ran("end_war", guard="unseen", read_only=True))
    env = end(gw, enemy_id=FOE)
    assert env["ok"] is False and env["blocked"]["gate"] == "read_timeout", env


def test_end_war_is_an_intent_with_its_args_documented():
    import do_intent_args
    assert "end_war" in R.INTENTS
    assert set(do_intent_args.extract_dedicated()["end_war"]) >= {"enemy_id", "terms", "check"}
    assert "end_war" in R.SCRIPT_NOT_MOVED["make_peace"], "make_peace (the offer) names the script route"


# ── the native council task cannot carry a character target ─────────────────

def test_a_council_task_goes_native():
    gw = Gw({"success": True, "action": "set_council_task"})
    run(R.do_impl(gw, intent="council_task", character_id=ME, args={"task": "task_collect_taxes"}))
    assert [a for a, _ in gw.writes] == ["set_council_task"]


# ── the war-declaration arguments ────────────────────────────────────────────

def _strict(*rows):
    return {"results": [dict(r) for r in rows]}


class StrictGw(Gw):
    def __init__(self, strict, **kw):
        super().__init__(**kw)
        self.strict = strict

    async def read(self, action, params=None):
        if action == "query_cb_validity_strict":
            self.reads.append((action, dict(params or {})))
            return self.strict
        return await super().read(action, params)


def test_a_casus_belli_group_name_is_refused_before_any_guard():
    """discover(what='war_targets') prints cb_type "claim" on its claim rows; a
    group name satisfies has_cb_on but never can_declare_war. Red without the rule:
    the script was sent (and its guard could only say no)."""
    gw = StrictGw(_strict({"cb_name": "claim_cb", "target_mode": "claim", "declarable": True},
                          {"cb_name": "county_conquest_cb", "target_mode": "title", "declarable": False}),
                  script_reply=ran("declare_war"))
    env = run(R.declare_war_impl(gw, ME, target_id=FOE, cb="claim", cb_title_id=1141))
    assert scripts_sent(gw) == [], gw.writes
    assert env["blocked"]["gate"] == "invalid_argument"
    assert env["blocked"]["raw_reason"] == "cb_not_a_casus_belli_type"


def test_CONTROL_an_empty_strict_read_still_declares():
    """No rows read is not a reading that the name is unknown (refuse only on a
    read that lists the types)."""
    gw = StrictGw({"results": []}, script_reply=ran("declare_war"))
    run(R.declare_war_impl(gw, ME, target_id=FOE, cb="claim_cb", cb_title_id=1141))
    assert len(scripts_sent(gw)) == 1


def test_a_war_only_an_event_starts_is_refused_with_nothing_sent():
    """norman_conquest_cb (group event, can_only_start_via_script): nobody declares it. It is also the one claim-targeted
    kind besides claim_cb."""
    gw = StrictGw(_strict({"cb_name": "norman_conquest_cb", "target_mode": "claim", "declarable": True}),
                  script_reply=ran("declare_war"))
    env = run(R.declare_war_impl(gw, ME, target_id=FOE, cb="norman_conquest_cb", cb_title_id=1141))
    assert scripts_sent(gw) == [] and "never declared" in env["blocked"]["summary"]


def test_CONTROL_a_title_cb_still_takes_no_claimant():
    gw = StrictGw(_strict({"cb_name": "duchy_conquest_cb", "target_mode": "title", "declarable": True}),
                  script_reply=ran("declare_war"))
    run(R.declare_war_impl(gw, ME, target_id=FOE, cb="duchy_conquest_cb", cb_title_id=1141,
                           claimant_id=ME))
    (p,) = scripts_sent(gw)
    assert p["claimant_id"] == 0


# ── player parity: no white peace by script ─────────────────────────────────

@pytest.mark.parametrize("word", ["white_peace", "White_Peace "])
def test_white_peace_by_script_is_refused_pointing_to_make_peace_and_nothing_is_sent(word):
    """end_war white_peace ended a war without asking the enemy (kEndWar); a player can only
    offer it. Refused at the seat's entry, with make_peace as the route."""
    gw = gw_with(ran("end_war"), marks=["LEADS", "OPEN_WHITE_PEACE"])
    env = end(gw, enemy_id=FOE, terms=word)
    b = env["blocked"]
    assert env["verdict"] == "rejected" and b["raw_reason"] == "white_peace_is_an_offer", env
    assert "make_peace" in b["summary"] and b["fix"]["next_call"]["args"]["intent"] == "make_peace"
    assert "white_peace" not in b["fix"]["accepted"]
    assert scripts_sent(gw) == []


@pytest.mark.parametrize("terms", ["white_peace", "we_win", "we_yield"])
def test_the_script_door_itself_ends_no_war(terms):
    """Every route to the template passes _script_write: with terms it writes nothing, whoever built the params."""
    gw = gw_with(ran("end_war"))
    sent = run(R._script_write(gw, "end_war", {"actor_id": ME, "target_id": FOE, "terms": terms}))
    assert sent["raw"]["reason"] == "end_war_terms_refused" and gw.writes == []


def test_the_do_schema_offers_no_white_peace_to_end_war():
    import do_intent_args as D
    assert D.arg_values()[("end_war", "terms")] == ("we_win", "we_yield")


# ── the enemy may yield below 100 ─────────────────────────────────────────────

def _check_gw(answer, marks=("LEADS", "OPEN_WE_YIELD", "SCORE_GE_50")):
    class G(WarGw):
        async def read(self, action, params=None):
            if action == "query_interaction_check":
                self.reads.append((action, dict(params)))
                return {"result": {"results": [dict(answer, target_id=FOE)]}} if answer else {}
            return await super().read(action, params)
    return G(dict(ran("end_war"), marks=list(marks)), state={"war_list": [_war()]})


def test_the_check_carries_the_enemys_own_answer_below_100():
    gw = _check_gw({"sendable": True, "answer": "yes", "accept_score": 4})
    res = end(gw, enemy_id=FOE)["result"]
    assert "we_win" not in res["reading"]["open_terms"]
    assert res["we_win_check"]["answer"] == "yes"
    assert res["next_call"]["args"]["args"] == {"enemy_id": FOE, "terms": "we_win"}
    asked = [p for a, p in gw.reads if a == "query_interaction_check"]
    assert asked[0]["interaction_type"] == "end_war_attacker_victory_interaction"


@pytest.mark.parametrize("answer", [{"sendable": True, "answer": "no"}, {"sendable": False, "refused_by": "x"}, None])
def test_CONTROL_no_ready_demand_where_he_does_not_say_yes(answer):
    assert "next_call" not in end(_check_gw(answer), enemy_id=FOE)["result"]


def test_join_war_with_no_ally_read_puts_both_leaders_to_the_games_check():
    import test_war_intents as W

    def check(p):
        return {"result": {"results": [{"target_id": p["target_id"], "sendable": p["target_id"] == W.ENEMY,
                                        "engine_reason": "not of his faith"}]}}
    other = 777
    gw = W.WarGateway(replies={"query_wars": W._active(W._war_row(atk=other, dfn=W.ENEMY)), "query_alliances": {},
                               "query_interaction_check": check})
    env = run(R.do_impl(gw, intent="join_war", character_id=W.ME, args={"war_id": W.WAR}))
    asked = env["blocked"]["measured"]["game_check"]
    assert env["blocked"]["gate"] == "missing_required_argument" and gw.writes == []
    assert asked == {str(other): "refused now: not of his faith", str(W.ENEMY): "open to you now"}
