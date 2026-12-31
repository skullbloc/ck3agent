"""Every reply passes the door's rules: a rule must not depend on a list of the actions that need it."""
import asyncio
import json

import mcp_server
import parity_reads as P
import redesign as R
import pytest

ME, HIM = 31762, 40000
WARS = [{"war_id": 11}, {"war_id": 12}, {"war_id": 13}]


def _replies(action, params):
    if action == "get_active_wars":
        return {"success": True, "wars": [{"war_id": 12}]}
    if action == "query_character":
        return {"id": params.get("character_id"), "liege_id": 0}
    return {}


def door(monkeypatch, action, params, reply):
    async def raw(state, a, p, timeout=15.0):
        return reply if a == action else _replies(a, p or {})

    async def held(state, fresh=False):
        return [ME]
    monkeypatch.setattr(mcp_server, "_send_raw", raw)
    monkeypatch.setattr(mcp_server, "_held_rulers", held)
    return asyncio.run(mcp_server._send_and_wait(mcp_server.BridgeState(), action, params))


def test_how_many_wars_the_world_holds_is_in_no_reply(monkeypatch):
    got = door(monkeypatch, "query_war_declarations", {}, {"declarations": [], "active_war_count": 407, "known_wars": 407,
                                                          "total_recorded": 407, "count": 0})
    assert "407" not in json.dumps(got)
    three = {"success": True, "count": 407, "breakdowns": [{"war_id": w["war_id"], "total": 5} for w in WARS]}
    for p in ({}, {"war_id": 0}, {"war_id": "0"}, None):
        got = door(monkeypatch, "query_war_score_breakdown", p, three)
        assert got["breakdowns"] == [{"war_id": 12, "total": 5}] and got["count"] == 1 and "407" not in json.dumps(got), p
    one = {"success": True, "war_id": 13, "found": True, "total_warscore": 20}
    assert door(monkeypatch, "query_war_score_breakdown", {"war_id": 13}, one)["total_warscore"] == 20


@pytest.mark.parametrize("params", [{"title_id": 77}, {"title_key": "k_x"}])
def test_a_line_reads_the_same_whether_or_not_an_heir_was_designated(monkeypatch, params):
    line = {"success": True, "title_id": 77, "current_holder_id": HIM, "heir_count": 12,
            "heirs": [{"id": 500 + i} for i in range(12)]}
    plain = door(monkeypatch, "query_title_succession", params, line)
    named = door(monkeypatch, "query_title_succession", params, {**line, "designated_heir_id": 501})
    assert plain == named and len(plain["heirs"]) == 5 and "heir_count" not in plain


def test_another_dynastys_renown_is_whole_as_its_window_gives_it(monkeypatch):
    # gui/window_dynasty_legacy.gui DYNASTY_VIEW_SHOW_RENOWN, opened from any house's window with no condition
    got = door(monkeypatch, "query_dynasty", {"dynasty_id": 9}, {"success": True, "dynasty_id": 9, "head_character_id": HIM,
                                                                 "renown": 1234.5})
    assert got["renown"] == 1234 and "hidden_from_player" not in got


def test_no_action_is_exempt():
    assert all(P.needs_seat(a, {}, {"success": True}) for a in ("query_anything_new", *P.OPEN_ACTIONS))


def test_a_landless_mans_dread_is_not_on_his_window_and_a_landed_ones_is_whole():
    def of(title):
        return P.received("query_character", {"character_id": HIM}, {"id": HIM, "dread": 30.95, "primary_title_id": title}, [ME])
    assert of(77)["dread"] == 31 and "dread" not in of(-1) and "dread" not in of(0)


def _landed(monkeypatch, paid, got):
    async def purses(gw, p):
        return {"sender": 500.0 - paid, "recipient": got, "sender_date": "1070.1.1", "recipient_date": "1070.1.1"}
    monkeypatch.setattr(R, "_purses", purses)
    before = {"sender": 500.0, "recipient": 100, "sender_date": "1070.1.1", "recipient_date": "1070.1.1"}
    return asyncio.run(R._gift_landed(None, {}, before))


def test_a_gift_of_a_fraction_is_seen_to_land_in_a_purse_of_whole_coins(monkeypatch):
    assert _landed(monkeypatch, 56.73, 157) and _landed(monkeypatch, 56.73, 156)
    assert _landed(monkeypatch, 56.73, 100) is None and _landed(monkeypatch, 56.73, 160) is None
    assert _landed(monkeypatch, 56.73, 155.2) is None        # an exact reading is held to the exact amount


def test_odds_say_him_alone_and_with_every_ally_and_nothing_between():
    da = {"his_own": 600, "with_allies": 1600}
    assert R.war_verdict(1000, da) == "outnumbered_if_all_his_allies_join"
    assert R.war_verdict(500, da) == "outnumbered_by_him_alone"
    assert R.war_verdict(1700, da) == "stronger_than_him_and_all_his_allies"


def test_what_the_bridge_could_not_read_is_given_no_word():
    got = P.received("query_character", {"character_id": HIM}, {"id": HIM, "personality": {}, "health": 0.0, "alive": True}, [ME])
    assert "personality_in_words" not in got and "health_in_words" not in got


def test_the_seats_own_designation_stays(monkeypatch):
    line = {"success": True, "title_id": 77, "current_holder_id": ME, "designated_heir_id": 501, "heirs": [{"id": 501}]}
    assert door(monkeypatch, "query_title_succession", {"title_id": 77}, line)["designated_heir_id"] == 501


def test_a_session_that_holds_nobody_has_nobodys_own():
    got = P.received("query_character", {"character_id": 0}, {"id": HIM, "stress": 80, "personality": {"boldness": 90}}, [])
    assert "stress" not in got and "personality" not in got


class _Gw:
    """Alliances only: `his` is the defender's reply."""
    def __init__(self, his):
        self.his = his

    async def read(self, action, params):
        if action == "query_alliances":
            return self.his if params.get("character_id") == HIM else {"alliances": [], "own_military_strength": 1000}
        return {"id": params.get("character_id") or params.get("actor_id")}


def test_allies_past_the_eighth_are_counted_with_their_strength():
    many = {"own_military_strength": 800, "total_callable_strength": 800 + 8 * 50 + 2 * 5000,
            "alliances": [{"ally_id": 900 + i, "military_strength": 50 if i < 8 else 5000} for i in range(10)]}
    got = asyncio.run(R.defender_allies(_Gw(many), HIM, attacker_id=ME))
    assert got["more_allies"] == {"count": 2, "strength": 10000}
    assert R.war_verdict(2000, got) == "outnumbered_if_all_his_allies_join"


@pytest.mark.parametrize("his,read", [({"success": False, "error": "x"}, False), ({}, False),
                                      ({"success": True, "own_military_strength": 400}, True)])
def test_a_strength_that_did_not_read_is_no_verdict(monkeypatch, his, read):
    async def q(state, action, params, timeout=0):
        if action == "query_faction_threat":
            return {"success": True, "factions": []} if read else {"success": False, "error": "x"}
        return his if params["character_id"] == HIM else {"success": True, "own_military_strength": 1000}
    monkeypatch.setattr(mcp_server, "_query_bridge", q)
    got, errors, _ = asyncio.run(mcp_server._query_relative_power(None, ME, HIM))
    assert "Infinity" not in json.dumps(got)
    if read:
        assert got["offensive_ratio"] == 2.5 and "factions_unread" not in got and not errors
    else:
        assert got["target_strength"] == "unread" and got["offensive_ratio"] is None and errors
        assert got["factions_unread"]


def test_an_heirs_health_word_is_under_a_name_the_door_lets_through():
    import succession_reads as S
    got = P.received("query_character", {"character_id": HIM}, {"id": HIM, "age": 20, "health": 1.0, "alive": True}, [ME])
    facts = S.heir_facts(got)
    assert facts["health_in_words"] == got["health_in_words"] and facts["weak"] is True and "health" not in facts
