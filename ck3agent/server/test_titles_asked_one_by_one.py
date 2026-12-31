"""A casus belli fought for a title the read does not name is asked title by title: what the game passed is offered, and a
title with no answer is never told as refused."""
import asyncio
import copy

import pytest
import redesign as R
import test_declaration_price_and_strength as D

ME, HIM = 7, 90
CB = "individual_county_de_jure_cb"


def _option():
    return {"cb": CB, "valid": True, "dispatch_supported": True, "needs_cb_title_id": True, "cb_title_id": 0}


@pytest.fixture
def said(monkeypatch):
    answers: dict = {}

    async def titles(*_a, **_k):
        return {"titles": [{"cb_title_id": t} for t in answers]}

    async def war(_gw, _me, _him, wars):
        return [answers[w["cb_title_id"]] for w in wars]

    async def none(*_a, **_k):
        return None
    monkeypatch.setattr(R, "title_rows", titles)
    monkeypatch.setattr(R, "war_answers", war)
    monkeypatch.setattr(R, "price_titles", none)
    return answers


@pytest.mark.parametrize("order", [[(1, None), (2, False)], [(2, False), (1, None)]])
def test_one_title_without_an_answer_makes_the_whole_no_refusal(said, order):
    said.update(order)
    o = _option()
    assert asyncio.run(R.ask_wars(None, ME, HIM, [o])) == []
    (b,) = o["blocked_by"]
    assert b["condition"] == "not_asked" and "no answer for [1]" in b["fix"] and R.WAR_REFUSED not in b["fix"]


def test_all_refused_is_a_refusal_and_one_passed_is_a_war(said):
    said.update({1: False, 2: False})
    o = _option()
    asyncio.run(R.ask_wars(None, ME, HIM, [o]))
    assert o["blocked_by"][0]["condition"] == "game_refuses"
    said.update({1: None, 2: True})
    o = _option()
    assert asyncio.run(R.ask_wars(None, ME, HIM, [o])) == [o]
    assert (o["titles_passed"], o["titles_unanswered"]) == ([2], [1]) and not o.get("blocked_by")


@pytest.mark.parametrize("own,want", [
    ({"titles_passed": [6], "titles_unanswered": [5], "titles_asked": [5, 6]}, None),
    ({"titles_passed": [6], "titles_unanswered": [], "titles_asked": [6]}, None),
    ({"titles_passed": [6], "titles_unanswered": [], "titles_asked": [5, 6]}, False),
    ({"titles_passed": [5], "titles_unanswered": [], "titles_asked": [5, 6]}, True)])
def test_the_target_list_says_refused_of_a_title_only_when_the_game_said_so(monkeypatch, own, want):
    async def now(_gw, _me, _ids):
        return {HIM: [{**_option(), **own}]}
    monkeypatch.setattr(R, "declarable_now", now)
    gw = D.Gw({"query_valid_war_targets": {"targets": [{"target_char_id": HIM, "title_id": 5, "title_key": "c_x", "cb_type": CB}]}})
    env = D.run(R.war_targets_impl(gw, actor_id=ME))
    row = next(r for r in env["result"]["targets"] if r["title_id"] == 5)
    assert row["declarable"] is want and ("blocked" in row) is (want is False), row


def test_plan_war_names_the_title_the_game_passed_for_a_war_by_right(monkeypatch):
    """The added row for a war by right beside another casus belli: its title is one the game passed, and the last check asks for it."""
    gw = D._plan_gw([])
    raw = copy.deepcopy(gw.replies["query_cbs_for_target"])
    rows = raw["cbs"]
    rows[0].update(cb_title_id=0)
    rows.append({"cb_key": "county_conquest_cb", "family": "conquest", "valid": True, "scope": "county", "cb_title_id": D.PW.C_VENAISSIN,
                 "needs_cb_title_id": True, "target_mode": 1, "cost_prestige": 100, "cost_piety": 0, "affordable": True})
    gw.replies["query_cbs_for_target"] = raw
    rc = gw.replies["query_conquest_targets"]["duchies"][0]["remaining_counties"][0]
    rc["declare"]["casus_belli"] = "county_conquest_cb"

    async def titles(*_a, **_k):
        return {"titles": [{"cb_title_id": 71}, {"cb_title_id": 72}]}
    asked = []

    async def check(_gw, _me, args):
        asked.append((args["cb"], args["cb_title_id"]))
        return {"passed": True, "excluded": False, "summary": ""}

    async def war(_gw, _me, _him, wars):
        return [w["cb"] != CB or w["cb_title_id"] == 72 for w in wars]
    monkeypatch.setattr(R, "title_rows", titles)
    monkeypatch.setattr(R, "war_answers", war)
    monkeypatch.setattr(R, "_declare_check", check)
    env = D.run(R.plan_war_impl(gw, character_id=D.PW.CHARLES, goal_scoped=False, ally_free_only=False))
    mine = [t for t in env["result"]["targets"] if t["declare_args"]["cb"] == CB]
    assert [t["declare_args"]["cb_title_id"] for t in mine] == [72], env["result"]
    assert mine[0]["ready_to_declare"] is True and (CB, 72) in asked


def test_a_war_for_a_vassals_county_names_the_ruler_it_is_on(monkeypatch):
    """The conquest read names the county's holder; the war is on his top liege, and it is he whom the row names."""
    for holder, name in ((D.PW.LOTHAR + 500, "Lothar the liege"), (D.PW.LOTHAR, "Holder")):
        monkeypatch.setattr(R._news, "_NAMES", {D.PW.LOTHAR: "Lothar the liege"})
        gw = D._plan_gw([])
        rc = gw.replies["query_conquest_targets"]["duchies"][0]["remaining_counties"][0]
        rc.update(holder_id=holder, holder_name="Holder", holder_top_liege_id=D.PW.LOTHAR, war_target_id=D.PW.LOTHAR)
        env = D.run(R.plan_war_impl(gw, character_id=D.PW.CHARLES, goal_scoped=False, ally_free_only=False))
        (row,) = env["result"]["targets"]
        assert (row["declare_args"]["target_id"], row["target_name"]) == (D.PW.LOTHAR, name)


def test_an_option_named_by_how_it_went_says_that_its_name_does_not(monkeypatch):
    import seat_events as S
    import shown
    body = [("name", [("text", "x.1.b.success"), ("trigger", [])]), ("name", [("text", "x.1.b.failure"), ("trigger", [])])]
    monkeypatch.setattr(shown, "_option_bodies", lambda _e: [("x.1.b.success", body), ("x.1.a", [("name", "x.1.a")])])
    row = S.pick_row({"character_id": ME, "event": "x.1", "options": ["x.1.a", "x.1.b.success"], "applied": {"index": 1, "key": "x.1.b.success"}})
    assert row["applied"] == "x.1.b.success" and row["names"] == S.NAMES_BY_OUTCOME
    assert shown.named_by_outcome("x.1", "x.1.b.success") and not shown.named_by_outcome("x.1", "x.1.a")
    monkeypatch.setattr(shown, "_option_bodies", lambda _e: [("x.1.a", [("name", "x.1.a")])])
    assert "names" not in S.pick_row({"character_id": ME, "event": "x.1", "options": ["x.1.a"], "applied": {"index": 0, "key": "x.1.a"}})
