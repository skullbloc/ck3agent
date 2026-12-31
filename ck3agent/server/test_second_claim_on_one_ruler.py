"""Two of the seat's claims in one ruler's realm: the bridge's casus-belli read names the first alone, and each reply
says of the other what the game answers, never that there is no war for it."""
from __future__ import annotations

import asyncio

import news as N
import pytest
import redesign as R
import title_table as T

ME, HIM, FIRST, OTHER = 7, 90, 469, 470


class GW:
    health: dict = {}

    def __init__(self, claims):
        self.claims = claims

    def game(self):
        return {"date": "1067.01.01"}

    async def read(self, action, params=None, **_kw):
        return {"query_claims": self.claims}.get(action, {})


def _raw(valid=True, **kw):
    return {"status": "ok", "target_state": {}, "cbs": [{"cb_key": "claim_cb", "family": "claim", "valid": valid, "target_mode": 6,
            "cb_title_id": FIRST, "claimant_id": ME, "requirements_unmet": [], "notes": [], **kw}]}


def _claims(*rows):
    return {"claims": [{"title_id": t, "holder_id": h, "war_target_id": w} for t, h, w in rows]}


@pytest.fixture
def game(monkeypatch):
    said = {}

    async def none(*_a, **_k):
        return {}

    async def answers(_gw, _me, _him, wars):
        return [said.get(w["cb_title_id"], True) for w in wars]

    async def batched(_gw, _me, ids):
        return {i: _raw(**said.get("raw", {})) for i in ids}
    for f in ("cb_game_prices", "defender_facts", "ruler_purse"):
        monkeypatch.setattr(R, f, none)
    monkeypatch.setattr(R, "war_answers", answers)
    monkeypatch.setattr(R, "_cbs_for_targets_batched", batched)
    return said


BOTH = _claims((FIRST, HIM, HIM), (OTHER, 91, HIM), (471, 55, 55), (472, ME, HIM))


def _options(gw):
    return asyncio.run(R.declarable_now(gw, ME, [HIM]))[HIM]


def test_the_other_claim_in_his_realm_has_an_option_of_its_own_and_no_one_elses_has(game):
    assert [(o["cb_title_id"], R.cb_option_declarable(o)) for o in _options(GW(BOTH))] == [(FIRST, True), (OTHER, True)]


def test_the_game_is_asked_for_each_and_its_no_stays_with_the_title_it_was_for(game):
    game[FIRST] = False
    assert [R.cb_option_declarable(o) for o in _options(GW(BOTH))] == [False, True]


def test_every_claim_on_him_is_among_the_wars_the_other_replies_read(game, monkeypatch):
    """Prince Iziaslav, 1066: twenty-odd claims in his realm, of which the map, the war targets and the news knew twelve and called the rest none."""
    many = [500 + i for i in range(R.CLAIMS_BESIDE + R.CLAIMS_BY_CALL + 3)]
    opts = _options(GW(_claims((FIRST, HIM, HIM), *((t, 91, HIM) for t in many))))
    asked = many[:R.CLAIMS_BESIDE + R.CLAIMS_BY_CALL]
    assert {o["cb_title_id"] for o in opts if R.cb_option_declarable(o)} == {FIRST, *asked}
    past = [o for o in opts if o["cb_title_id"] in set(many) - set(asked)]
    assert len(past) == 3 and {o["blocked_by"][0]["condition"] for o in past} == {"not_asked"}


def test_what_rules_out_every_war_on_him_rules_out_this_one(game):
    game["raw"] = {"valid": False, "cull_reason": "target_in_truce"}
    assert not any(R.cb_option_declarable(o) for o in _options(GW(BOTH)))


def test_the_title_table_and_the_news_give_the_war_for_the_second_claim(game):
    rows = [{"title_id": OTHER, "realm_ruler_id": HIM, "your_claim": "unpressed"}]
    asyncio.run(T._next_calls(GW(BOTH), ME, rows))
    assert rows[0]["next_call"]["args"]["declare_args"] == {"target_id": HIM, "cb": "claim_cb", "cb_title_id": OTHER, "claimant_id": ME}
    war: dict = {}
    call = asyncio.run(N._claim_next(GW(BOTH), ME, {"title_id": OTHER, "war_target_id": HIM}, war))
    assert call["tool"] == "declare_war" and war["declarable_now"] is True


def test_claims_that_did_not_read_give_no_verdict_on_the_second(game):
    rows = [{"title_id": OTHER, "realm_ruler_id": HIM, "your_claim": "unpressed"}]
    asyncio.run(T._next_calls(GW({}), ME, rows))
    assert rows[0]["next_call"] == {"tool": "cbs", "args": {"target_id": HIM}}
    war: dict = {}
    asyncio.run(N._claim_next(GW({}), ME, {"title_id": OTHER, "war_target_id": HIM}, war))
    assert war["declarable_now"] is None and "not put to the game" in war["unread"]


def test_a_county_the_game_passed_for_a_war_by_right_is_not_sent_to_a_claim(monkeypatch):
    async def said(_gw, _me, _ids):
        return {HIM: [{"cb": "individual_county_de_jure_cb", "valid": True, "dispatch_supported": True, "needs_cb_title_id": True,
                       "cb_title_id": 0, "titles_passed": [OTHER]}]}
    monkeypatch.setattr(R, "declarable_now", said)
    rows = [{"title_id": OTHER, "realm_ruler_id": HIM}, {"title_id": FIRST, "realm_ruler_id": HIM}]
    asyncio.run(T._next_calls(GW({}), ME, rows))
    assert rows[0]["next_call"]["args"]["declare_args"]["cb_title_id"] == OTHER
    assert rows[1]["next_call"]["args"]["action_class"] == "fabricate_targets"


# ── the news of neighbours ──────────────────────────────────────────────────
def _threats(monkeypatch, rows):
    async def read(_gw, me):
        N._threats._LAST[me] = {r["id"]: list(r["grounds"]) for r in rows}
        return {"you": {"strength": 100}, "attackers": rows}
    monkeypatch.setattr(N._threats, "read", read)
    monkeypatch.setattr(N._threats, "not_read", lambda _r: None)
    for d in (N._THREAT_READ, N._THREAT_SEEN):
        d.clear()


def _row(cid, *grounds):
    return {"id": cid, "grounds": list(grounds), "name": f"n{cid}", "strength": 220, "x_yours": 2.2}


def _news(snap):
    return asyncio.run(N.threat_rows(GW({}), {"actor_id": ME, "date": "1066.09.15", **snap}, "t"))


def test_the_first_reading_names_who_has_a_claim_and_who_is_at_war(monkeypatch):
    _threats(monkeypatch, [_row(1, "claim"), _row(2, "at_war"), _row(3)])
    assert [a["id"] for a in _news({})["attackers"]] == [1, 2]
    _threats(monkeypatch, [_row(3)])
    assert _news({})["attackers"] == "none"


def test_a_veto_that_is_set_is_not_offered(monkeypatch):
    _threats(monkeypatch, [_row(1, N._threats.HIGHER_RANK)])
    assert "by_offer" in _news({})
    _threats(monkeypatch, [_row(1, N._threats.HIGHER_RANK)])
    assert "by_offer" not in _news({"ai_vetoes": ["vassal_offer"]})


def test_a_county_the_rulers_own_ai_gave_away_says_who_has_it_and_who_did_it():
    row = {"title_id": 5, "key": "c_x", "how": "granted_to_vassal", "holder_id": 9, "still_yours": True, "sent_by": "your ruler's AI"}
    assert N.compact({"titles_lost": [row]})["titles_lost"] == [row]


# ── plan_war and the declaration know the second claim too ──────────────────
def test_plan_war_offers_the_claim_the_game_passes_when_it_refuses_the_one_the_read_names(monkeypatch, game):
    game[FIRST] = False
    asked: list = []

    async def check(_gw, _me, args):
        asked.append(args)
        return {"excluded": not game.get(args["cb_title_id"], True), "passed": game.get(args["cb_title_id"], True), "summary": "no"}
    monkeypatch.setattr(R, "_declare_check", check)
    gw = GW(BOTH)
    replies = {"query_claims": BOTH, "query_character": {"id": ME, "alive": True, "liege_id": 0, "top_liege_id": ME, "prestige": 500.0},
               "query_conquest_targets": {"duchies": []}, "get_active_wars": {"wars": []},
               "query_valid_war_targets": {"targets": [{"target_char_id": HIM, "target_name": "Him", "title_id": FIRST, "cb_type": "claim"}]},
               "query_cb_validity_strict": {"results": [{"cb_name": "claim_cb", "target_mode": "claim", "outer_status": "pass",
                                                         "inner_status": "pass", "declarable": True, "cb_title_id": FIRST}]},
               "query_alliances": {"own_military_strength": 900, "total_callable_strength": 0, "alliances": []}}

    async def read(action, params=None, **_kw):
        return replies.get(action, {})
    gw.read, gw.actor_gate = read, None

    async def gate():
        return None
    gw.actor_gate = gate
    env = asyncio.run(R.plan_war_impl(gw, character_id=ME))
    rows = env["result"]["targets"]
    assert [r["declare_args"] for r in rows] == [{"target_id": HIM, "cb": "claim_cb", "cb_title_id": OTHER, "claimant_id": ME}], env["result"]
    assert asked[0]["cb_title_id"] == OTHER


def test_a_refused_claim_is_followed_by_the_other_claimants_own(monkeypatch):
    asked: list = []

    async def check(_gw, _me, args):
        asked.append((args["cb_title_id"], args["claimant_id"]))
        return {"excluded": args["claimant_id"] != 55, "passed": True, "summary": "no"}
    monkeypatch.setattr(R, "_declare_check", check)
    opt = {"cb": "claim_cb", "needs_claimant": True, "needs_cb_title_id": True}
    row = {"declare_args": {"target_id": HIM, "cb": "claim_cb", "cb_title_id": FIRST, "claimant_id": ME},
           "_others": [(dict(opt, cb_title_id=OTHER, claimant_id=ME), OTHER),
                       (dict(opt, cb_title_id=FIRST, claimant_id=55, claim_of_another=True), FIRST)]}
    asyncio.run(R.another_war_on_him(GW({}), ME, row, [row], {"excluded": True, "summary": "no"}))
    assert asked == [(OTHER, ME), (FIRST, 55)]
    assert row["declare_args"]["claimant_id"] == 55 and row["claim_of_another"]


def test_a_row_lists_three_claims_whole_and_the_calls_of_the_rest():
    opts = [{"cb": "claim_cb", "needs_claimant": True, "needs_cb_title_id": True, "cb_title_id": t, "claimant_id": ME} for t in range(5)]
    told = R._options_told([{"cb": "county_conquest_cb"}, *opts], HIM)
    assert len(told) == 5 and [a["cb_title_id"] for a in told[-1]["more_claims_passed"]] == [3, 4]


@pytest.mark.parametrize("prestige, gate", [(300.0, None), (-5.0, "insufficient_prestige")])
def test_another_titles_price_does_not_bar_the_declaration_for_this_one(monkeypatch, prestige, gate):
    """The kingdom's claim costs more than is held; the county's does not, and is refused only by a purse that pays nothing."""
    async def opts(_gw, _me, _ids, ask=True):
        return {HIM: [{"cb": "claim_cb", "valid": True, "needs_claimant": True, "needs_cb_title_id": True, "cb_title_id": FIRST, "claimant_id": ME,
                       "blocked_by": [{"condition": "prestige", "gate": "insufficient_prestige", "fix": "dear"}]}]}

    async def purse(*_a):
        return {"prestige": prestige, "piety": 0.0, "gold": 10.0}

    async def none(*_a, **_k):
        return {}
    for name, f in (("declarable_now", opts), ("ruler_purse", purse), ("cb_game_prices", none), ("defender_facts", none)):
        monkeypatch.setattr(R, name, f)
    gw = GW(BOTH)
    replies = {"query_character": {"id": ME, "alive": True, "liege_id": 0, "top_liege_id": ME}, "get_active_wars": {"wars": []},
               "query_cb_validity_strict": {"results": [{"cb_name": "claim_cb", "target_mode": "claim", "outer_status": "pass",
                                                         "inner_status": "pass", "declarable": True}]}}

    async def read(action, params=None, **_kw):
        return replies.get(action, {})

    async def gate_():
        return None

    async def write(*_a, **_k):
        return {"error": "the send"}
    gw.read, gw.actor_gate, gw.write = read, gate_, write
    env = asyncio.run(R.declare_war_impl(gw, character_id=ME, target_id=HIM, cb="claim_cb", cb_title_id=OTHER, claimant_id=ME))
    assert ((env["blocked"] or {}).get("gate") == "insufficient_prestige") is (gate is not None), env["blocked"]
