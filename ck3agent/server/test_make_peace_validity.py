"""make_peace check=true runs the game's own validity of the terms (a seated run: seven white-peace checks in a
claimant faction's war read only an acceptance number; the send was refused "Does not have a valid Casus Belli;
NOT_is_white_peace_possible_trigger"). Built, not proven live: the bridge's query_interaction_check runs the
send's CTX_VALIDATE for end_war_attacker_white_peace_interaction, which needs a game to prove."""
from __future__ import annotations

import asyncio
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

R = pytest.importorskip("redesign")

ME, FOE, WAR = 36303, 34580, 268435540
GAME_WORDS = "Does not have a valid Casus Belli; NOT_is_white_peace_possible_trigger"


class Gw:
    """A gateway that answers reads from `replies` and records every read and write."""

    def __init__(self, replies=None):
        self.replies = dict(replies or {})
        self.reads, self.writes = [], []
        self.health = "ok"

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        self.reads.append((action, dict(params or {})))
        r = self.replies.get(action, {})
        return r(params) if callable(r) else r

    async def read_many(self, calls):
        return [await self.read(a, p) for a, p in calls]

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        return {"success": True}

    async def confirmed_write(self, action, params, **_kw):
        self.writes.append((action, dict(params or {})))
        return {"sent": False, "raw": {"success": False, "reason": "recipient_refuses"},
                "refused": "recipient_refuses"}

    def game(self):
        return {"tick": 1, "date": "0870.03.01", "paused": True}


def _gw(check_reply):
    """The seat defends a claimant faction's war (FOE attacks ME)."""
    return Gw({"query_wars": {"wars": [{"war_id": WAR, "name": "Claimant War", "primary_attacker": FOE,
                                        "primary_defender": ME, "attackers": [FOE], "defenders": [ME]}]},
               "get_active_wars": {"wars": [{"war_id": WAR, "attacker_id": FOE, "defender_id": ME,
                                             "cb_type": "claimant_faction_war", "target_titles": []}]},
               "query_character": {"id": ME, "gold": 120.0, "prestige": 300.0,
                                   "income_breakdown": {"total_monthly": 3.9}},
               "query_war_score_breakdown": {"total_warscore": 20, "total_warscore_source": "engine_cached"},
               "query_interaction_check": check_reply})


def _row(**kw):
    return {"success": True, "result": {"interaction": "end_war_attacker_white_peace_interaction",
                                        "actor_id": ME, "results": [dict({"target_id": FOE}, **kw)]}}


def _check(gw, terms="white_peace"):
    return asyncio.run(R.do_impl(gw, intent="make_peace", character_id=ME,
                                 args={"war_id": WAR, "terms": terms, "check": True}))


def _checks(gw):
    return [p for a, p in gw.reads if a == "query_interaction_check"]


def test_a_refused_validity_says_not_possible_in_this_war_with_the_games_words_and_sends_nothing():
    gw = _gw(_row(sendable=False, refused_by="interaction_not_valid_for_target", engine_reason=GAME_WORDS))
    env = _check(gw)
    res = env["result"]
    assert gw.writes == []
    assert _checks(gw) == [{"actor_id": ME, "interaction_type": "end_war_attacker_white_peace_interaction",
                            "target_id": FOE}]
    assert res["sent"] is False and res["possible"] is False
    assert res["not_possible"].startswith("not possible in this war") and GAME_WORDS in res["not_possible"]
    assert res["validity"]["game_words"] == GAME_WORDS and res["send"] is None
    codes = {w["code"]: w["detail"] for w in env["warnings"]}
    assert GAME_WORDS in codes["peace_terms_not_possible"]


def test_an_allowed_validity_keeps_the_acceptance_reading():
    gw = _gw(_row(sendable=True, answer="no", accept_score=-14.0))
    res = _check(gw)["result"]
    assert gw.writes == []
    assert res["possible"] is True and res["validity"]["validity"] == "passed"
    assert res["validity"]["answer"] == "no" and res["validity"]["accept_score"] == -14.0
    assert "not_possible" not in res and res["send"]["args"]["args"] == {"war_id": WAR, "terms": "white_peace"}
    assert "term_needs" in res and res["your_war_score"] == -20


def test_an_unread_validity_says_so_and_never_implies_the_term_is_open():
    gw = _gw({"success": False, "reason": "read_timeout"})
    env = _check(gw)
    res = env["result"]
    assert gw.writes == []
    assert res["possible"] == "unread"
    assert res["validity"]["validity"].startswith("validity unread: ") and "read_timeout" in res["validity"]["validity"]
    assert any(w["code"] == "peace_validity_unread" for w in env["warnings"])


def test_a_surrender_the_game_refuses_is_not_possible():
    gw = _gw(_row(sendable=False, refused_by="interaction_not_valid_for_target",
                  engine_reason="Does not have a valid Casus Belli"))
    res = _check(gw, terms="surrender")["result"]
    assert gw.writes == [] and res["possible"] is False and "send_routes_to" not in res


def test_his_refusal_is_not_the_wars_refusal():
    gw = _gw(_row(sendable=False, refused_by="target_would_reject", engine_reason="he will not",
                  answer="no", accept_score=-38.0))
    res = _check(gw)["result"]
    assert res["possible"] is True and res["validity"]["send_refused_by"] == "target_would_reject"
    assert "not_possible" not in res
