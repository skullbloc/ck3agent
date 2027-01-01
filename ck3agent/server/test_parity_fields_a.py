"""docs/parity-fields-a.md: two worlds that differ only in a value a player is not shown give the same reply."""
import asyncio

import pytest

import faction_letters as F
import mcp_server as M
import parity_reads as P

ME, HIM = 5000, 31549


def _faction(discontent=100.0, power=120.0, chance=0.0, **kw):
    """The bridge's own row (query_handlers.cpp query_faction_threat): the verdicts follow the hidden chance."""
    may = chance > 0
    level = "critical" if may else "high" if discontent >= 80 and power >= 80 else \
        "medium" if discontent >= 50 or power >= 100 else "low"
    return {"faction_id": 7, "type": "liberty_faction", "leader_id": HIM, "discontent": discontent, "power_ratio": power,
            "at_war": False, "ultimatum": "ai_may_press" if may else "none", "cooldown_active": False,
            "ultimatum_progress_pct": chance, "ultimatum_active": may, "can_fire_ultimatum": may,
            "threat_level": level, **({"ai_press_chance_pct": chance} if may else {}), **kw}


def _threat(row):
    return {"character_id": ME, "discontent_threshold_pct": 100.0, "factions": [row], "faction_count": 1,
            "critical_threats": int(row["threat_level"] == "critical"), "high_threats": int(row["threat_level"] == "high")}


def _door(monkeypatch, action, params, reply):
    async def raw(state, act, p, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        return reply
    monkeypatch.setattr(M, "_send_raw", raw)
    st = M.BridgeState()
    st.connected, st._client = True, type("C", (), {"session_id": "s"})()
    return asyncio.run(M._send_and_wait(st, action, params))


@pytest.mark.parametrize("discontent, power, word", [
    (100.0, 120.0, "ai_may_press"), (100.0, 60.0, "ai_may_press"), (85.0, 120.0, "none")])
def test_a_leader_who_would_never_press_reads_like_one_who_would(monkeypatch, discontent, power, word):
    a, b = (_door(monkeypatch, "query_faction_threat", {"character_id": ME}, _threat(_faction(discontent, power, c)))
            for c in (0.0, 35.0))
    assert a == b
    row = a["factions"][0]
    assert row["ultimatum"] == word and "ultimatum_progress_pct" not in row
    assert "threat_level" not in row and "critical_threats" not in a and "high_threats" not in a


def test_the_same_in_the_other_two_faction_reads(monkeypatch):
    for action, wrap in (("query_factions", lambda d: {"factions": [{"discontent_pct": 100.0, "power_ratio": 90.0, **d}]}),
                         ("query_joinable_factions", lambda d: {"factions": [
                             {"faction_id": 7, "demand": {"discontent": 100.0, "discontent_threshold": 100.0, **d}}]})):
        a, b = (_door(monkeypatch, action, {"actor_id": ME, "character_id": ME}, wrap(d)) for d in (
            {"ultimatum": "none"}, {"ultimatum": "ai_may_press", "ai_press_chance_pct": 12.0}))
        assert a == b and "ai_may_press" in str(a), action


def test_a_cooldown_or_a_war_is_no_ultimatum_and_an_unread_discontent_is_said():
    f = lambda **k: P.visible_demand(_threat(_faction(**k)))["factions"][0]      # noqa: E731
    assert f(demand_cooldown_until="1070.01.01", cooldown_active=True)["ultimatum"] == "none"
    assert f(at_war=True)["ultimatum"] == "none"
    un = P.visible_demand(_threat({**_faction(), "discontent": None}))["factions"][0]
    assert un["ultimatum"] == "unread" and un["can_fire_ultimatum"] is None


def test_an_option_whose_file_hides_an_effect_reads_like_one_without_it(monkeypatch):
    import event_prices as E
    import shown as SH
    seen = [("scope:sender", [("add_opinion", "x")]), ("add_prestige", "10")]
    secret = [("hidden_effect", [("scope:sender", [("add_hook", "x"), ("add_gold", "50")])]), ("trigger_event", "plot.1")]

    def brief(extra):
        got = E.read_effects(seen + extra, effects={})
        monkeypatch.setattr(E, "option_effects_read", lambda *a: dict(got, file="events/x.txt"))
        return SH.option_shown("x.1", "a")
    assert brief(secret) == brief([]) and len(brief([])) == 2


def test_the_slots_only_the_games_ai_has_are_not_in_an_interactions_check(monkeypatch):
    slot = lambda n, name, ok: {"slot": n, "name": name, "present": True, "result": ok}      # noqa: E731
    a, b = (_door(monkeypatch, "query_trigger_result", {"actor_id": ME, "target_id": HIM}, {
        "results": [slot(0, "is_valid", True), slot(5, "auto_accept", ok), slot(6, "on_auto_accept", ok)]})
        for ok in (True, False))
    assert a == b and [r["slot"] for r in a["results"]] == [0]


@pytest.mark.parametrize("action", P.CHECK_ACTIONS)
def test_the_answer_to_what_only_the_games_ai_sends_is_not_given(action):
    def ask(name, yes):
        row = {"target_id": HIM, "sendable": yes, "answer": "yes" if yes else "no", "accept_score": 40.0 if yes else -40.0,
               **({} if yes else {"refused_by": "target_would_reject"})}
        return P.received(action, {"actor_id": ME, "interaction_type": name, "target_id": HIM},
                          {"interaction": name, "actor_id": ME, "would_accept": yes, "results": [row]} if action == "query_interaction_check" else {"actor_id": ME, "valid": True, "would_accept": yes}, [ME])
    for name in ("ask_for_conversion_interaction", "ai_make_concubine_interaction"):
        assert ask(name, True) == ask(name, False) and (action != "query_interaction_check" or ask(name, True)["results"][0]["hidden_from_player"])
    assert action != "query_interaction_check" or ask("marriage_interaction", True) != ask("marriage_interaction", False)


def test_who_else_hired_a_company_is_not_named():
    def rows(who):
        return P.received("query_hireable_mercenaries", {"actor_id": ME},
                          {"companies": [{"company_id": 1, "hired_by": who}]}, [ME])["companies"][0]["hired_by"]
    assert rows(HIM) == rows(HIM + 1) == P.HIRED_BY_ANOTHER and rows(ME) == ME and rows(None) is None
