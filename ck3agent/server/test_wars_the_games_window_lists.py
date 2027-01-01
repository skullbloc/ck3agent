"""The claimants and titles of the game's own war window (the bridge's `offered`), where the toolkit had only the ruler's own
claims and its own rules for a title. Seen in the comparison of 1066.09.20: Munster's courtier claims two Irish counties, and
cbs, plan_war and declare_war knew of neither."""
from __future__ import annotations

import asyncio

import ai_terms
import pytest
import redesign as R

pytestmark = pytest.mark.real_war_answers

ME, HIM, COURTIER, VASSAL, MINE, FIRST, OTHER = 7, 90, 760, 761, 469, 485, 479


class GW:
    """The bridge as far as a war is asked: war_check answers `no` for the wars of NO and marks a conqueror."""
    health: dict = {}

    def __init__(self, cbs, claims=(), no=(), conqueror=False, unnamed=()):
        self.cbs, self.no, self.conqueror, self.unnamed, self.sent = cbs, set(no), conqueror, set(unnamed), []
        self.claims = {"claims": [{"title_id": t, "holder_id": HIM, "war_target_id": HIM} for t in claims]}

    def game(self):
        return {"date": "1067.01.01"}

    async def read(self, action, params=None, **_kw):
        if action == "query_cbs_for_target":
            return {"status": "ok", "target_state": {}, "cbs": self.cbs}
        if action == "query_character":
            i = (params or {}).get("character_id")
            return {"id": i, "name": f"n{i}", "gold": 500, "prestige": 1000, "piety": 100}
        return {"query_claims": self.claims}.get(action, {})


@pytest.fixture(autouse=True)
def script(monkeypatch):
    """The script door: what the war_check and cb_prices templates would write."""
    async def write(gw, template, params):
        gw.sent.append((template, params))
        if template == "war_check":
            marks = ["CONQUEROR"] if gw.conqueror else []
            for j, w in enumerate(params["wars"].split(",")):
                _cb, title, by = w.split(":")
                if int(by) not in gw.unnamed:
                    marks.append(f"W{j}_" + ("NO" if gw.conqueror or (int(by), int(title)) in gw.no else "YES"))
            return {"guard": "ran", "marks": marks}
        if template == "cb_prices":           # 64 for your own claim, 128 for another's
            bit = "I7" if params.get("claimant_id") else "I6"
            return {"guard": "ran", "marks": ["READ", f"C0P_{bit}", "C0P_SET", "C0Q_SET"]}
        return {}

    async def none(*_a, **_k):
        return None
    monkeypatch.setattr(R, "_script_write", write)
    monkeypatch.setattr(R, "defender_facts", none)
    monkeypatch.setattr(R, "_cbs_for_targets_batched", none)
    monkeypatch.setattr(GW, "write", lambda *_a: None, raising=False)
    R.drop_price_facts()
    R.CONQUERORS.clear()


def claim(title, by, *offered, **kw):
    return {"cb_key": "claim_cb", "family": "claim", "valid": True, "target_mode": 6, "cb_title_id": title, "claimant_id": by,
            "requirements_unmet": [], "notes": [], **({"claim_of_another": True} if by != ME else {}),
            "offered": [{"claimant_id": c, "titles": [{"id": t, "key": f"c_{t}"} for t in ts]} for c, ts in offered], **kw}


def options(gw):
    return asyncio.run(R.declarable_now(gw, ME, [HIM]))[HIM]


def cbs(gw):
    return asyncio.run(R.cbs_impl(gw, target_id=HIM, character_id=ME))


def test_a_courtiers_claim_is_a_war_of_yours_said_to_be_his_and_priced_as_his():
    gw = GW([claim(FIRST, COURTIER, (COURTIER, [FIRST]))])
    (o,) = cbs(gw)["result"]["valid_options"]
    assert o["declare_args"] == {"target_id": HIM, "cb": "claim_cb", "cb_title_id": FIRST, "claimant_id": COURTIER}
    assert o["claim_of_another"] == R.CLAIM_OF_ANOTHER and o["claimant_name"] == f"n{COURTIER}"
    assert o["cost_prestige"] == 128 and "offered" not in o
    assert [p["claimant_id"] for t, p in gw.sent if t == "cb_prices"] == [COURTIER]


def test_your_own_claims_and_each_of_theirs_have_a_row_and_the_games_no_stays_with_its_own():
    gw = GW([claim(MINE, ME, (ME, [MINE]), (COURTIER, [FIRST, MINE]), (VASSAL, [OTHER]))], claims=[MINE], no=[(VASSAL, OTHER)])
    got = {(o["claimant_id"], o["cb_title_id"]): (R.cb_option_declarable(o), o["cost_prestige"]) for o in options(gw)}
    assert got == {(ME, MINE): (True, 64), (COURTIER, FIRST): (True, 128), (COURTIER, MINE): (True, 128), (VASSAL, OTHER): (False, 128)}


def test_an_unpriced_war_for_another_is_not_given_the_price_of_your_own(monkeypatch):
    async def no_price(*_a, **_k):
        return {}
    monkeypatch.setattr(R, "cb_game_prices", no_price)
    (o,) = options(GW([claim(FIRST, COURTIER, (COURTIER, [FIRST]), scope="county")]))
    assert o["cost_prestige"] is None


def test_past_the_rows_the_games_answer_and_the_call_are_given_not_a_silence():
    many = list(range(1000, 1020))
    gw = GW([claim(many[0], ME, (ME, many))], claims=many, no=[(ME, 1019)])
    env = cbs(gw)
    assert len(env["result"]["valid_options"]) == 1 + R.CLAIMS_BESIDE
    (w,) = [w for w in env["warnings"] if w["code"] == "more_claims_on_him"]
    assert [x["declare_args"]["cb_title_id"] for x in w["wars"]] == many[13:19] and "7 more claim wars" in w["detail"]


def test_a_claimant_who_cannot_be_named_is_not_called_refused_by_the_game():
    gw = GW([claim(FIRST, COURTIER, (COURTIER, [FIRST]))], unnamed=[COURTIER])
    (o,) = options(gw)
    assert not R.cb_option_declarable(o) and o["blocked_by"][0]["fix"] == R.CLAIMANT_UNASKED


@pytest.mark.parametrize("cb", ["county_conquest_cb", "clan_invasion_war", "minor_religious_war"])
def test_a_cause_with_no_rule_here_has_the_titles_the_game_lists(cb):
    row = {"cb_key": cb, "family": "conquest", "valid": True, "target_mode": 5, "cb_title_id": 0, "requirements_unmet": [], "notes": [],
           "offered": [{"titles": [{"id": FIRST, "key": "c_oriel"}]}, {"titles": [{"id": OTHER, "key": "c_louth"}]}]}
    res = cbs(GW([row], no=[(0, OTHER)]))["result"]
    (o,) = res["valid_options"]
    assert [(t["title"], t["cb_title_id"]) for t in o["by_title"]] == [("c_oriel", FIRST)] and o["title_rule"] == R.GAME_LISTS_TITLES
    row.pop("offered")                      # a library without the list: as before, the title is asked for
    assert "no title rule for" in str(cbs(GW([row]))["result"]) or cb in R.TITLE_RULES


def test_a_conqueror_is_told_why_he_declares_no_war_and_not_that_the_game_refuses():
    (o,) = options(GW([claim(MINE, ME, (ME, [MINE]))], claims=[MINE], conqueror=True))
    assert o["blocked_by"] == [{"condition": "conqueror", "gate": "not_a_player_action", "fix": ai_terms.CONQUEROR_NOTE}]
    (o,) = options(GW([claim(MINE, ME, (ME, [MINE]))], claims=[MINE], no=[(ME, MINE)]))
    assert o["blocked_by"][0]["fix"].startswith(R.WAR_REFUSED)


def test_a_war_of_independence_names_no_title():
    assert R._is_mode0_cb("independence_war") and R._is_mode0_cb("tributary_independence_war")
    assert not ai_terms.closed_cb("independence_war")


@pytest.mark.parametrize("why", sorted(R.CLAIMANT_NOT_NAMED))
def test_the_declaration_says_of_a_claimant_it_cannot_name_that_the_game_was_not_asked(monkeypatch, why):
    async def write(_gw, _template, _params):
        return {"raw": {"success": False, "reason": why}, "guard": None, "marks": [], "errors": []}
    gw = GW([claim(FIRST, COURTIER, (COURTIER, [FIRST]))])
    read = gw.read

    async def wars(action, params=None, **kw):
        return {"wars": []} if action == "get_active_wars" else await read(action, params, **kw)
    gw.read = wars
    monkeypatch.setattr(R, "_script_write", write)
    env = asyncio.run(R._declare_war_impl(gw, character_id=ME, declare_args={
        "target_id": HIM, "cb": "claim_cb", "cb_title_id": FIRST, "claimant_id": COURTIER}))
    assert env["ok"] is False and env["blocked"]["summary"] == R.CLAIMANT_NOT_NAMED[why]
