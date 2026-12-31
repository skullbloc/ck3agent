"""Rows of a played game (867, Charles of West Francia): the faction read, and what reaches the seat of it."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ── defect 2: the faction read ────────────────────────────────────────────────
import faction_letters as FL  # noqa: E402
import faction_threshold as FT  # noqa: E402
from test_faction_letters import fac, game, snap, threat  # noqa: E402,F401

GAME = os.environ.get("CK3_GAME_DIR") or os.path.expanduser(
    "~/.local/share/Steam/steamapps/common/Crusader Kings III/game")      # the game's `game/` folder, as seat_events.game_dir


def _karling_faction(**kw):
    # a recorded game step 50, 886.08: claimant faction 171.4 % of the ruler's power, discontent 38, bridge "medium"
    return fac(fid=60, level="medium", discontent=38.0, power=171.4, type="claimant_faction", **kw)


def test_2_a_faction_stronger_than_the_ruler_gives_its_power_and_its_clock(game):
    (row,) = FL.news_part(snap(threat([])), snap(threat([_karling_faction()])))["factions_against_you"]
    assert "threat_level" not in row and row["power_pct"] == 171.4
    assert row["over_demand_threshold"] is True
    # the game's rule: +3 base, +min(10, round(3 x 4 x 91.4 / 80)) = +13 a month: (100 - 38) / 13 -> 5 months
    assert row["demand_in"].startswith("about 5 months") and "days" not in row["demand_in"]
    assert not {"if_war_lost", "if_accepted"} & set(row) and row["wants"].startswith("wants a title")
    assert any("imprison" in x for x in row["levers"]) and any("gift" in x for x in row["levers"])
    # its power moves no reply of ours toward an answer: no ready call stands beside any faction
    assert "next" not in row and "refuse_call" not in row
    (row,) = FL.news_part(snap(threat([])), snap(threat([_karling_faction(at_war=True)])))["factions_against_you"]
    assert "takes the claimed titles" in row["if_war_lost"]


def test_2_a_weak_faction_has_no_ready_answer_and_reads_no_demand(game):
    (row,) = FL.news_part(snap(threat([])), snap(threat([fac(power=60.0)])))["factions_against_you"]
    assert row["over_demand_threshold"] is False and "its discontent falls" in row["demand_in"] and "not while" not in row["demand_in"]
    assert "next" not in row and "refuse_call" not in row


def test_2_crossing_the_threshold_is_news(game):
    s1 = snap(threat([fac(power=70.0, level="low", discontent=10.0)]))
    s2 = snap(threat([fac(power=95.0, level="low", discontent=10.0)]))
    (row,) = FL.news_part(s1, s2)["factions_against_you"]
    assert row["shown_because"].startswith("it now has the power its demand needs")


def test_2_the_clock_constants_are_the_game_files():
    d = os.path.join(GAME, "common", "defines", "00_defines.txt")
    if not os.path.exists(d):
        pytest.skip("the game's files are not installed here")
    txt = open(d, encoding="utf-8-sig").read()

    def val(text, name):
        line = next(x for x in text.splitlines() if x.strip().startswith(name + " "))
        return float(line.split("=")[1].split("#")[0])
    assert val(txt, "DISCONTENT_THRESHOLD") == FL.DISCONTENT_THRESHOLD
    assert val(txt, "DEFAULT_POWER_THRESHOLD") == FT.BASE
    sv = open(os.path.join(GAME, "common", "script_values", "00_faction_values.txt"), encoding="utf-8-sig").read()
    assert val(sv, "base_discontent_progress") == FT.BASE_PROGRESS
    block = sv.split("faction_discontent_for_extra_power")[1].split("\n}")[0]
    assert f"multiply = {FT.EXTRA_FACTOR}" in block and f"max = {FT.EXTRA_MAX}" in block
    fx = open(os.path.join(GAME, "common", "factions", "00_factions.txt"), encoding="utf-8-sig").read()
    claimant = fx.split("claimant_faction = {")[1].split("power_threshold")[1][:40]
    assert "base = 80" in claimant
    # every faction type of the game: the ones that need no power, and the base of the others
    import re
    folder = os.path.join(GAME, "common", "factions")
    seen = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".txt"):
            continue
        body = open(os.path.join(folder, name), encoding="utf-8-sig").read()
        for t, rest in re.findall(r"^(\w+) = \{(.*?)^\}", body, re.S | re.M):
            m = re.search(r"power_threshold = \{\s*(?:#[^\n]*\s*)*(?:base|value) = (\w+)", rest) or re.search(r"power_threshold = (\d+)", rest)
            seen[t] = m and m.group(1)
    assert {t for t, b in seen.items() if b == "0"} == set(FT.NO_POWER_NEEDED), seen
    assert {t for t, b in seen.items() if b == "80"} == set(FT.LOWERED_BY), seen
    assert {t: int(b) for t, b in seen.items() if b not in ("0", "80")} == FT.OWN_BASE, seen
    row = {"type": "burgher_autonomy_faction", "power_ratio": 30.0, "discontent": 10.0}
    assert FT.over(row) is True and FT.needs_word(row) == "25" and FT.per_month(row) is None


# ── defect 3: a liege change in the step a lost war ended ─────────────────────
import news as N  # noqa: E402

#: A recorded game, step 61 (889.02.03), the news rows as recorded (ids and keys only)
KARLING_61 = {"wars_ended": [{"attacker_id": 11403, "defender_id": 14577, "end_date": "0889.01.28",
                              "my_side": "defender", "name": "War for Prince Louis' Claim on the Kingdom of West Francia",
                              "outcome": "attacker_victory", "war_id": 150995015}],
              "titles_lost": [{"how": "war 150995015 ended attacker_victory", "key": "k_france", "title_id": 7052}]}


def test_3_the_vassalisation_is_attributed_to_the_war_lost_in_the_same_step():
    out = N.liege_cause({"from": 0, "to": 16710}, dict(KARLING_61), {}, {"date": "0889.02.03"})
    assert out["cause"] == "war" and "150995015" in out["how"] and "k_france" in out["how"]
    assert "closes_it" not in out and "cause_unread" not in out


def test_3_a_won_war_is_not_the_cause():
    won = {"wars_ended": [dict(KARLING_61["wars_ended"][0], outcome="defender_victory")], "titles_lost": []}
    out = N.liege_cause({"from": 0, "to": 16710}, won, {}, {"date": "0889.02.03"})
    assert "cause_unread" in out


# ── defect 4: titles gained and lost, direction and cause ─────────────────────
import test_ai_veto as TV  # noqa: E402
from test_ireland_walk_replies import run  # noqa: E402

DUB = {"title_id": 463, "key": "c_dublin"}
ATH = {"title_id": 469, "key": "c_athlone"}


def _war(wid=16777240):
    return {"war_id": wid, "name": "Claim on Athlone", "attacker_id": TV.ME, "defender_id": 29585,
            "is_attacker": True, "cb_type": "claim_cb"}


def test_4_a_county_won_by_war_and_then_granted_is_not_lost_by_that_war():
    """A recorded game, step 6: c_nantes listed lost 'how: war 16777240 ended attacker_victory', the war that won it."""
    N.reset()
    hist = {"wars": [{"war_id": 16777240, "outcome": "attacker_victory", "end_date": "0869.08.20",
                      "target_titles": [469]}]}
    gw = TV.Gw({"query_war_history": hist})
    s1 = TV.snap("0869.06.01", [], wars={"wars": [_war()]}, held={"held_titles": [DUB]})
    s2 = TV.snap("0869.08.24", [], wars={"wars": []}, held={"held_titles": [DUB, ATH]})
    s3 = TV.snap("0869.12.22", [], wars={"wars": []}, held={"held_titles": [DUB]})
    run(N.block(gw, 0, s1, offers_served=False))
    out2 = run(N.block(gw, 0, s2, offers_served=False))
    assert out2["titles_gained"][0]["how"] == "war 16777240 ended attacker_victory"
    out3 = run(N.block(gw, 0, s3, offers_served=False))
    (lost,) = out3["titles_lost"]
    assert "16777240" not in str(lost["how"]) and lost["how"] is not None
    if lost["how"] == "unknown":
        assert lost["how_reason"] == "no_record_in_step"
    N.reset()


def test_4_a_title_whose_war_was_declared_and_ended_between_reads_names_it():
    """A recorded game, step 20: c_rennes gained how null; its claim war was declared and won inside the step."""
    N.reset()
    s1 = TV.snap("0874.08.24", [], held={"held_titles": [DUB]})
    N.note_act(TV.ME, "0874.08.24", "declared war 83886112 (claim_cb)", cost_known=True, prestige=-100.0,
               war_id=83886112, war_title_id=469)
    s2 = TV.snap("0875.01.21", [], held={"held_titles": [DUB, ATH]})
    run(N.block(TV.Gw({}), 0, s1, offers_served=False))
    out = run(N.block(TV.Gw({}), 0, s2, offers_served=False))
    (g,) = out["titles_gained"]
    assert "83886112" in g["how"] and g.get("by") == "you"
    N.reset()


def test_4_a_title_gained_with_no_record_is_unknown_with_a_reason_never_null():
    N.reset()
    out = TV.two(TV.snap("0887.03.15", [], held={"held_titles": [DUB]}),
                 TV.snap("0887.06.13", [], held={"held_titles": [DUB, ATH]}))
    (g,) = out["titles_gained"]
    assert g["how"] == "unknown" and g["how_reason"] == "no_record_in_step"
    assert N.compact(out)["titles_gained"][0]["how_reason"] == "no_record_in_step"
    N.reset()


def test_4_titles_a_new_ruler_brings_are_the_succession():
    N.reset()
    s1 = TV.snap("0875.01.21", [], held={"held_titles": [DUB]})
    s2 = TV.snap("0875.06.09", [], held={"held_titles": [DUB, ATH]}, actor_id=TV.ME + 1)
    out = TV.two(s1, s2)
    (g,) = out["titles_gained"]
    assert g["how"].startswith("at the succession")
    N.reset()


# ── defect 6: the cap on the bytes the seat receives ──────────────────────────
import gzip  # noqa: E402

import reply_fit as RF  # noqa: E402

OVER = json.load(gzip.open(os.path.join(HERE, "fixtures", "francia867_over_cap.json.gz")))["rows"]


def _delivered_size(env, tool):
    return RF.size({"tool_name": tool, "ok": True, "result": env, "error": None})


def test_6_the_recorded_over_cap_replies_are_the_ones_the_seat_got():
    assert len(OVER) == 9 and max(r["delivered_bytes"] for r in OVER) == 8630
    for r in OVER:
        assert _delivered_size(r["env"], r["tool"]) == r["delivered_bytes"]
    # the replies carry the public tool prefix, shorter than the recording's: two rows fell
    # just under the cap, so the fit test below is a real cut on these seven, stated here
    assert sum(r["delivered_bytes"] > RF.CAP for r in OVER) == 7


def test_6_replayed_through_the_delivered_cap_each_fits_and_keeps_every_list():
    for r in OVER:
        out = RF.delivered(r["env"], r["tool"], r["args"])
        assert _delivered_size(out, r["tool"]) <= RF.CAP, (r["tool"], _delivered_size(out, r["tool"]))
        res = out.get("result") if isinstance(out.get("result"), dict) else out
        r_in = r["env"].get("result") if isinstance(r["env"].get("result"), dict) else r["env"]
        # a cut the recorded (older) tree already made to 0 rows stays said; this pass cuts none to 0
        old0 = {x["list"] for x in (r_in.get("truncated") or {}).get("lists") or [] if x.get("shown") == 0}
        for row in (res.get("truncated") or {}).get("lists") or []:
            assert row["list"] in old0 or row["shown"] >= min(RF.MIN_ROWS, row["of"]), row


def test_6_a_second_pass_keeps_the_first_pass_cuts_said():
    r = next(x for x in OVER if x["tool"] == "plan_war")
    first = (r["env"]["result"]["truncated"])
    out = RF.delivered(r["env"], r["tool"], r["args"])
    t = out["result"]["truncated"]
    assert t["why"].startswith(first["why"]) and len(t.get("dropped") or []) >= len(first.get("dropped") or [])


def test_6_writes_are_still_sent_whole():
    big = {"ok": True, "result": {"x": "y" * 9000}}
    assert RF.delivered(big, "do", {"intent": "interact"}) is big


def test_6_plan_war_rows_say_the_precheck_rule_once():
    row = {"target_name": "a", "cb_options": [1], "precheck": {"passed": True, "as_of": "0867.01.01",
                                                               "limit": "L", "not_checked": ["g"]}}
    res: dict = {}
    out = RF._plan_row(row, res)
    assert out["precheck"] == {"passed": True, "as_of": "0867.01.01"} and "cb_options" not in out
    assert res["precheck_rule"] == {"limit": "L", "not_checked": ["g"]}


# ── defect 7: cancel_pending on an id a reply gave ────────────────────────────
import redesign as R  # noqa: E402


def test_7_a_write_the_game_already_ran_is_refused_in_plain_words():
    """A recorded game, turn 11 (0871.08.29): call_ally answered pending (drains_when clock_advances, intent_id
    si_12015_1700_22999); cancel_pending on that id read 'the name given does not exist in the game's database'."""
    from test_surface_contract import Gw as SGw  # noqa: PLC0415
    gw = SGw(write_reply={"success": False, "action": "cancel_intent", "reason": "not_found_or_already_consumed",
                          "intent_request_id": "si_12015_1700_22999"})
    env = run(R.do_impl(gw, intent="cancel_pending", args={"request_id": "si_12015_1700_22999"}))
    b = env["blocked"]
    assert env["verdict"] == "rejected" and "already ran" in b["why"] and "database" not in b["why"]
    assert b["next"] == {"tool": "inspect", "args": {"subject": "pending"}}


# ── defect 5: claim_gained in the wake and claims_gained in the news ──────────
#: a recorded game's control-session query_claims replies for the ruler 14577 (ids and types only), 889.01.04 (the
#: step's start) and 889.02.03 (its end): k_france 7052 arrived pressed when the claimant war took the title
CLAIMS_0104 = [(998, "unpressed"), (2189, "pressed"), (2256, "unpressed"), (2268, "unpressed"), (7096, "pressed"),
               (7179, "unpressed"), (7259, "pressed"), (7472, "unpressed"), (7480, "unpressed")]
CLAIMS_0203 = sorted(CLAIMS_0104 + [(7052, "pressed")])


def _claims(rows):
    return {"claims": [{"title_id": t, "type": ty, "title_name": str(t), "holder_id": 16710} for t, ty in rows]}


def test_5_the_cap_never_empties_the_claims_row_the_wake_fired_on():
    """The recorded disagreement: the step's news was over 8 KB and a cap with no MIN_ROWS could cut
    any list to 0 rows, its own `truncated` list too (the record shows `truncated.dropped` 0 of 5)."""
    big = {"ok": True, "result": {"news": {"claims_gained": [{"title_id": 7052, "pad": "x" * 300}],
                                           "purse": {"x": "y" * 9000}}, "pad": ["z" * 400] * 4}}
    out = RF.delivered(big, "observe", {})
    assert [c["title_id"] for c in out["result"]["news"]["claims_gained"]] == [7052]


def test_6_the_server_caps_what_leaves_it_after_the_prefix(monkeypatch):
    """A read the tool body fit to 8,192 B that the prefix takes over: the server's call_tool fits it again. RED on
    a call_tool that applies the prefix after the body's fit and fits nothing after it."""
    import asyncio  # noqa: PLC0415

    import mcp_server as M  # noqa: PLC0415
    import tool_prefix as TP  # noqa: PLC0415
    srv = M._StrictArgumentsFastMCP("t")
    rows = [{"target_name": f"t{i}", "next": {"tool": "plan_war", "args": {}}, "pad": "p" * 120} for i in range(80)]

    @srv.tool()
    def plan_war(goal_scoped: bool = False) -> dict:
        return RF.sent({"ok": True, "tool": "plan_war", "result": {"targets": rows}}, "plan_war")

    def payload(r):
        blocks = r[0] if isinstance(r, tuple) else r
        return json.loads(blocks[0].text)
    monkeypatch.setenv(TP.ENV, "mcp__ck3__")
    got = payload(asyncio.run(srv.call_tool("plan_war", {})))
    assert got["result"]["targets"][0]["next"]["tool"] == "mcp__ck3__plan_war"
    assert _delivered_size(got, "plan_war") <= RF.CAP, _delivered_size(got, "plan_war")
