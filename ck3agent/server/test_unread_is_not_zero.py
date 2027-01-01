"""What a row did not carry is null, not 0; a county is not "not conquerable" when only some causes of war were asked."""
import asyncio

import pytest

import mcp_server as M
import program_text as PT
import redesign as R
from test_ready_calls_asked import HIM, ME, Rig


def test_a_courtier_whose_skills_did_not_come_reads_as_unread(monkeypatch):
    court = {"success": True, "characters": [{"id": 77, "name": "Brian"},
                                             {"id": 78, "name": "Aed", "age": 30, "skills": {"martial": 5, "learning": 5}}]}
    said = Rig(monkeypatch, {"search_characters": lambda p: court if p.get("court_of") else {"success": True, "characters": []}}).call(
        "inspect", {"subject": "guardian_candidates"})
    rows = {c["id"]: c for c in said["result"]["in_court_candidates"]}
    assert [rows[77][k] for k in ("martial", "learning", "age", "is_adult")] == [None] * 4
    # and no score of ours stands beside anyone
    assert not any("guardian_score" in r for r in rows.values()) and rows[78]["martial"] == 5


@pytest.mark.parametrize("why,now", [("engine_cb_invalid", None), ("already_at_war_opposing", False)])
def test_a_county_refused_for_one_cause_is_not_called_out_of_reach(why, now):
    reply = {"ruler_id": ME, "conquerable_count": 0, "duchies": [{"remaining_counties": [
        {"county_id": 5, "holder_id": HIM, "conquerable_now": False, "block_reason": why}]}]}
    row = asyncio.run(R.ask_conquests(None, reply))["duchies"][0]["remaining_counties"][0]
    assert row["conquerable_now"] is now and ("next_call" in row) is (now is None)


def _asked(monkeypatch, answer, **county):
    async def answers(gw, me, him, wars):
        return [answer] * len(wars)
    monkeypatch.setattr(R, "war_answers", answers)
    war = {"casus_belli": "county_conquest_cb", "target_id": 900, "cb_title_id": 5}
    reply = {"ruler_id": ME, "conquerable_count": 0, "duchies": [{"remaining_counties": [
        {"county_id": 5, "holder_id": HIM, "war_target_id": 900, "conquerable_now": None, "not_asked": "the game was not asked: few",
         "declare_options": [war], **county}]}]}
    return asyncio.run(R.ask_conquests(None, reply))["duchies"][0]["remaining_counties"][0]


def test_a_county_the_bridge_did_not_ask_about_is_asked(monkeypatch):
    row = _asked(monkeypatch, True)
    assert row["conquerable_now"] is True and row["declare"]["target_id"] == 900 and "not_asked" not in row
    row = _asked(monkeypatch, None)
    assert row["conquerable_now"] is None and row["not_asked"].startswith("the game was not asked") and "declare_options" not in row
    row = _asked(monkeypatch, False)
    assert row["conquerable_now"] is None and row["next_call"]["args"] == {"target_id": 900}     # the ruler a war is on, not the vassal


@pytest.mark.parametrize("fact,why", R.TOOLKIT_SENDS_NONE)
def test_a_war_the_toolkit_sends_none_of_says_so(monkeypatch, fact, why):
    row = _asked(monkeypatch, True, **{fact: True})
    assert row["conquerable_now"] is False and row["block_reason"] == why and "declare" not in row


def test_kin_bars_no_war(monkeypatch):
    assert _asked(monkeypatch, True, is_kin=True)["conquerable_now"] is True


def test_what_a_read_did_not_see_is_told_with_the_reply():
    got = M._GAPS.set([])
    try:
        M._note_gaps("query_claims", {"incomplete": True, "unread": ["the claims"], "cut": ["the wars: the first 50 of 60"]})
        M._note_gaps("query_incoming_schemes", {"incomplete": True, "unread": ["the schemes"]})
        said = M._say_unread({"ok": True, "result": {}}, [])
    finally:
        M._GAPS.reset(got)
    (w,) = said["warnings"]
    assert w["code"] == "reads_incomplete" and w["reads"] == ["the claims (did not read)", "the wars: the first 50 of 60 (cut)"]


def test_the_words_of_a_gap_pass_the_door():
    reply = {"claims": [], "incomplete": True, "unread": ["the claims"], "note": "a sentence for a programmer"}
    assert PT.at_the_door("query_claims", reply) == {"claims": [], "incomplete": True, "unread": ["the claims"]}


def test_a_total_not_known_favours_nobody():
    (w,) = R.wars_with_totals({"wars": [{"war_id": 1, "war_score": 12, "favored_side": "attacker",
                                         "war_score_source": "computed_fallback", "is_attacker": True}]})["wars"]
    assert w["war_score"] is None and w["favored_side"] is None and w["battle_and_ticking"] == 12
