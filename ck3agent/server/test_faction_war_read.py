"""The faction-war read (faction_war_read): a faction over its demand threshold, its backers, their soldiers and
opinions, the levers with their calls; observe's first-page `faction_line`, and its row in observe(depth="news").

Fixtures: the query_factions reply of fixtures/francia867_crown_loss_replies.json `t53_query_factions` (a West
Francia 867 reply as recorded: claimant_faction 75 at power 107.38 with three members and their soldiers). The
query_faction_threat, query_vassal_loyalty and query_opinion_breakdown replies are built from the keys their
handlers emit (bridge/src/query_handlers.cpp: do_query_faction_threat, do_query_vassal_loyalty,
do_query_opinion_breakdown; test_the_handlers_emit_the_keys_the_read_takes reads them there); the
loyalty rows keep the shape of fixtures/vassal_loyalty_867.json. The observe rows run observe_impl on test_law_line_reads.munster_gw's replies
with those faction replies added.

Controls: the line rows run beside a control that varies the one input the row is about (power under the
threshold, a read that did not answer, FIRST_LINES without the line) and asserts the check fails there. The control
labelled NON-DISCRIMINATING (observe with no faction reply at all) has no line for every reason alike.
"""
import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import do_intent_args  # noqa: E402
import faction_letters as FL  # noqa: E402
import faction_war_read as W  # noqa: E402
import redesign as R  # noqa: E402
import reply_fit as F  # noqa: E402
import test_law_line_reads as T  # noqa: E402
from succession_reads import VERDICT_RE, strings_of  # noqa: E402

_REC = json.loads((HERE / "fixtures" / "francia867_crown_loss_replies.json").read_text())["t53_query_factions"]
#: the recorded query_factions reply (the calls file's turn and call numbers left out)
FACTIONS = {k: v for k, v in _REC.items() if k not in ("turn", "call")}
LIEGE = FACTIONS["factions"][0]["target_character_id"]
_F75 = next(f for f in FACTIONS["factions"] if f["faction_id"] == 75)
LEADER = _F75["leader_character_id"]
BACKER, THIRD = [m["id"] for m in _F75["member_rows"] if not m["is_leader"]]


def threat(power=107.38, discontent=8.0, **more):
    """query_faction_threat in do_query_faction_threat's keys, the recorded faction's own values."""
    row = {"faction_id": 75, "type": "claimant_faction", "leader_id": LEADER, "discontent": discontent,
           "power_ratio": power, "power_pct_of_liege": power, "member_count": 3, "county_count": 0,
           "at_war": False, "ultimatum": "none", "cooldown_active": False, "ultimatum_progress_pct": 0.0,
           "ultimatum_active": False, "can_fire_ultimatum": False, "threat_level": "medium", "power_threshold": 80.0, **more}
    other = {"faction_id": 57, "type": "independence_faction", "leader_id": 13990, "discontent": 0.0,
             "power_ratio": 43.86, "power_pct_of_liege": 43.86, "member_count": 2, "county_count": 0,
             "at_war": False, "ultimatum": "none", "threat_level": "low", "power_threshold": 80.0}
    return {"character_id": LIEGE, "discontent_threshold_pct": 100.0, "factions": [other, row],
            "faction_count": 2, "critical_threats": 0, "high_threats": 0}


def loyalty():
    """query_vassal_loyalty in do_query_vassal_loyalty's keys: the three members, the third left out (not a
    direct vassal)."""
    rows = [{"id": LEADER, "name": "Arnaud", "military_strength": 1787, "opinion_of_me": -41},
            {"id": BACKER, "name": "Hugo", "military_strength": 1395, "opinion_of_me": -60}]
    return {"action": "query_vassal_loyalty", "ruler_id": LIEGE, "vassal_count": 2, "count_disloyal": 2,
            "count_in_faction": 2,
            "vassals": [dict(r, in_faction=True, faction_type="claimant_faction", faction_id=75) for r in rows]}


def breakdown(p):
    """query_opinion_breakdown in do_query_opinion_breakdown's keys (actor the backer, target the liege)."""
    mods = {BACKER: [{"value": -15, "base_value": -15, "modifier": "revoked_title_opinion", "decaying": True,
                      "start_date": None, "end_date": None},
                     {"value": -25, "base_value": -25, "modifier": "imprisoned_me_opinion", "decaying": False,
                      "start_date": None, "end_date": None}],
            LEADER: [{"value": 10, "base_value": 10, "modifier": "gift_opinion", "decaying": True,
                      "start_date": None, "end_date": None}]}.get(p["actor_id"], [])
    total = {BACKER: -60, LEADER: -41}.get(p["actor_id"], 0)
    return {"action": "query_opinion_breakdown", "actor_id": p["actor_id"], "target_id": p["target_id"],
            "total_opinion": total, "active_modifiers": mods}


LAWS = {"active_laws": [{"name": "crown_authority_1", "group_name": "crown_authority", "level": 1, "max_level": 3},
                        {"name": "partition_succession_law", "group_name": "succession_order_laws", "level": 0}]}
NO_GROUNDS = {"do_call": {"intent": "interact", "args": {"interaction": "imprison_interaction", "target_id": LEADER}},
              "grounds": [], "blocked": {"gate": "precondition_unmet",
                                         "summary": "the game will not let you send it now: You have no reason "
                                                    "to imprison them"}}


def rows(**kw):
    args = dict(threat=threat(), factions_reply=FACTIONS, loyalty=loyalty(),
                breakdowns={i: breakdown({"actor_id": i, "target_id": LIEGE}) for i in (LEADER, BACKER)},
                laws_reply=LAWS, innovations={"innovation_plenary_assemblies"}, realm_counties=40, learning=8,
                prestige=900.0, imprison={LEADER: NO_GROUNDS})
    args.update(kw)
    return W.war_read(**args)


def no_verdicts(obj):
    bad = [s for s in strings_of(obj) if VERDICT_RE.search(s)]
    assert not bad, bad


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.delenv(F.PAGES_ENV, raising=False)
    F.reset_pages()
    yield
    F.reset_pages()


# ── the bridge emits the keys the read takes ───────────────────────────────────────────
def _handler(src: str, name: str) -> str:
    i = src.index(f"bool {name}(")
    return src[i:src.index("\nbool ", i + 10)]


def test_the_handlers_emit_the_keys_the_read_takes():
    src = (HERE.parents[1] / "bridge" / "src" / "query_handlers.cpp").read_text()
    for name, keys in (("do_query_factions", ("member_rows", "military_strength", "is_leader", "leader_name")),
                       ("do_query_faction_threat", ("leader_id", "discontent", "member_count")),
                       ("do_query_vassal_loyalty", ("opinion_of_me", "vassals")),
                       ("do_query_opinion_breakdown", ("total_opinion", "active_modifiers", "modifier", "value",
                                                       "decaying", "end_date"))):
        seg = _handler(src, name)
        for k in keys:
            assert f'r.key("{k}")' in seg, (name, k)
    # power and threshold: the one emitter, for both faction reads
    power = (HERE.parents[1] / "bridge" / "src" / "factions.cpp").read_text().split("double emit_faction_power(")[1].split("\n}")[0]
    assert 'r.key("power_ratio")' in power and 'r.key("power_threshold")' in power
    assert "faction_v2::POWER_RATIO)" in power and "faction_v2::POWER_THRESHOLD)" in power       # not the tick's scratch copies
    assert all("emit_faction_power(r, fo)" in _handler(src, n) for n in ("do_query_factions", "do_query_faction_threat"))


# ── the read ───────────────────────────────────────────────────────────────────────────
def test_the_read_names_the_backers_their_soldiers_and_the_strength():
    rs = rows()
    assert [r["faction_id"] for r in rs] == [75, 57]       # every faction, the strongest first
    r = rs[0]
    assert r["over_threshold"] is True and r["leader"] == {"id": LEADER, "name": "Arnaud"}
    assert r["claimant"] == W.CLAIMANT_UNREAD
    assert [b["id"] for b in r["backers"]] == [LEADER, BACKER, THIRD]      # by soldiers
    st = r["strength"]
    assert st["power_pct"] == 107.38 and st["threshold"] == 80
    assert st["backers_soldiers"] == 1787 + 1395 + 1285
    assert st["your_side_without_them"] == round(4467 * 100 / 107.38)
    assert r["demand"].startswith("about 14 months")    # (100 - 8) / (3 + 4) a month
    # what its war would cost him is the war's window's: no war, no word of it anywhere in the row
    assert "if_war_lost" not in str(rs) and "loses" not in str(rs) and r["wants"] == FL.WANTS["claimant_faction"]
    no_verdicts(rs)


def test_each_backers_opinion_and_its_modifiers_or_why_unread():
    b = {x["id"]: x for x in rows()[0]["backers"]}
    assert b[BACKER]["opinion_of_your_ruler"] == -60
    mods = b[BACKER]["opinion_modifiers"]
    assert [m["modifier"] for m in mods["modifiers"]] == ["imprisoned_me_opinion", "revoked_title_opinion"]
    assert mods["total"] == -60 and mods["not_itemized"] == -20
    assert b[THIRD]["opinion_of_your_ruler"] == W.NOT_A_DIRECT_VASSAL
    assert b[THIRD]["opinion_modifiers"] == W.MODIFIERS_NOT_READ
    # a read that did not answer is said so, never a number
    b2 = {x["id"]: x for x in rows(loyalty={}, breakdowns={BACKER: {}})[0]["backers"]}
    assert b2[BACKER]["opinion_of_your_ruler"] == W.LOYALTY_UNREAD
    assert b2[BACKER]["opinion_modifiers"] == W.BREAKDOWN_UNREAD
    assert rows(factions_reply={})[0]["backers"].startswith("unread")


def test_the_levers_are_calls_the_toolkit_takes():
    lv = rows()[0]["levers"]
    by = {x["lever"]: x for x in lv}
    assert by["gift"]["call"] == {"tool": "do", "args": {"intent": "interact", "args": {
        "interaction": "gift_interaction", "target_id": BACKER}}}
    assert by["sway"]["call"]["args"]["args"]["interaction"] == "sway_interaction"
    imp = [x for x in lv if x["lever"] == "imprison"]
    assert imp[0]["target"]["id"] == LEADER and imp[0]["state"].startswith("blocked")
    assert imp[1]["target"]["id"] == BACKER and imp[1]["state"].startswith("unread")
    assert by["revoke a title"]["state"].startswith("allowed by crown authority 1")
    known = set(R.DIRECT_DISPATCH_INTERACTIONS) | {k[1] for k in R.SCRIPT_ROUTES}
    for x in lv:
        for call in [x.get("call")] + list(x.get("calls") or []):
            if not isinstance(call, dict):
                continue
            a = call["args"]
            assert call["tool"] == "do"
            if "intent" in a:
                assert a["intent"] in R.INTENTS, a
                assert do_intent_args.unknown_args(a["intent"], a["args"])[0] == [], a
                if a["intent"] == "interact":
                    assert a["args"]["interaction"] in known, a
            else:
                assert a["action_class"] in R.ACTION_CLASSES, a
    # the council seat, the levies, the allies before a war and the claim: no call, each with why
    assert [n["lever"] for n in rows()[0]["not_through_the_toolkit"]] == [n["lever"] for n in W.NOT_THROUGH_TOOLKIT]
    assert not any("scheme" in json.dumps(x.get("call")) for x in lv)
    no_verdicts(lv)


def test_crown_authority_reads_the_games_requirements():
    ca = rows()[0]["levers"]
    ca = next(x for x in ca if x["lever"] == "raise crown authority")
    assert ca["law"] == "crown_authority_2" and ca["call"]["args"] == {"intent": "change_law",
                                                                     "args": {"law": "crown_authority_2"}}
    assert ca["requires"]["innovation"] == "innovation_royal_prerogative"
    assert ca["state"] == W.MISSING + "innovation_royal_prerogative not known"
    open_ = W.crown_authority(LAWS, {"innovation_royal_prerogative"}, 40, 8, 900.0)
    assert open_["state"].startswith("open by the reads") and open_["requires"]["prestige_price"] == 500.0
    short = W.crown_authority(LAWS, {"innovation_royal_prerogative"}, 40, 8, 100.0)
    assert short["state"] == W.MISSING + "400 prestige short"
    unread = W.crown_authority(LAWS, None, None, None, None)
    assert unread["requires"]["innovation_known"].startswith("unread") and unread["state"].startswith("unread")
    top = {"active_laws": [{"name": "crown_authority_3", "group_name": "crown_authority", "level": 3,
                            "max_level": 3}]}
    assert W.crown_authority(top, set())["state"].startswith("crown authority is at its max")
    assert W.crown_authority({}, set())["state"].startswith("unread")
    zero = {"active_laws": [{"name": "crown_authority_0", "group_name": "crown_authority", "level": 0,
                             "max_level": 3}]}
    rv = next(x for x in rows(laws_reply=zero)[0]["levers"] if x["lever"] == "revoke a title")
    assert rv["state"].startswith("crown authority 0 gives no right of revocation") and "at the send" in rv["state"]


def test_the_demand_timing_follows_the_bridges_demand_state():
    assert W.demand_when(threat(ultimatum="ai_may_press", ai_press_chance_pct=25.0)["factions"][1]) \
        == "its leader can send the demand at any time"      # his chance is not said
    assert W.demand_when(threat(discontent=100.0)["factions"][1]).startswith("its discontent is at 100")
    assert W.demand_when(threat(power=60.0)["factions"][1]) .startswith("its power is under what it needs, so its discontent falls")
    assert W.demand_when({"power_ratio": 90.0}).startswith("not told")


# ── the first-page line ───────────────────────────────────────────────────────────────
def test_the_line_says_the_faction_in_one_line():
    line = W.first_page_line(rows())
    assert line.startswith("Faction: claimant_faction 75, leader Arnaud") and line.endswith(
        "Full read: " + W.FULL_READ)
    for part in ("claimant unread", "3 backers, 4467 soldiers",
                 "power 107 vs your 100 without them (threshold 80; about 1424 more of your soldiers puts it under)",
                 "demand in ~14 months", "strongest backer Hugo opinion -60 (largest: imprisoned_me_opinion -25)",
                 "levers: soldiers: mercenaries or men-at-arms", "gift Hugo"):
        assert part in line, (part, line)
    assert len(line) <= W.LINE_MAX and "\n" not in line
    no_verdicts(line)


def test_a_lever_the_game_refuses_leaves_the_line_before_an_open_one():
    """Both refused levers (imprison, crown authority) are in the full read; on a long line they go first."""
    rs = rows()
    states: dict = {}
    for x in rs[0]["levers"]:
        states.setdefault(x["lever"], str(x.get("state")))  # the first imprison row is the leader's
    assert states["imprison"].startswith("blocked") and states["raise crown authority"].startswith(W.MISSING)
    line = W.first_page_line(rs)
    assert "imprison Arnaud" not in line and "raise crown authority" not in line
    assert "gift Hugo" in line and "soldiers: mercenaries or men-at-arms" in line


def test_one_strong_backer_reads_the_soldiers_that_put_it_under_the_threshold():
    """One backer at 142: the line keeps the shortfall in soldiers and the soldiers lever though the opinion is unread."""
    t = {"factions": [{"faction_id": 29, "type": "claimant_faction", "leader_id": 7, "discontent": 0.0, "power_threshold": 80.0,
                       "power_ratio": 142.18, "member_count": 1, "at_war": False, "ultimatum": "none"}]}
    fr = {"factions": [{"faction_id": 29, "leader_name": "C",
                        "member_rows": [{"id": 7, "name": "C", "military_strength": 1504, "is_leader": True}]}]}
    rs = W.war_read(threat=t, factions_reply=fr)
    st = rs[0]["strength"]
    assert st["your_side_without_them"] == 1058 and st["your_soldiers_to_under_threshold"] == 823
    assert 1504 * 100 / (1058 + 823) < 80 <= 1504 * 100 / (1058 + 822)
    line = W.first_page_line(rs)
    assert "about 823 more of your soldiers puts it under" in line and "soldiers: mercenaries or men-at-arms" in line
    assert len(line) <= W.LINE_MAX


def test_the_line_control_under_the_threshold():
    """Control: the same faction at 79.9 (under the threshold, near it) is in the full read and has no line."""
    rs = rows(threat=threat(power=79.9))
    assert rs and rs[0]["over_threshold"] is False
    assert W.first_page_line(rs) is None
    assert W.over_threshold(threat(power=79.9)) is False and W.over_threshold(threat()) is True
    assert W.over_threshold(threat(at_war=True)) is False       # its war is the wars block's


def test_the_line_says_each_unread_value_in_words():
    line = W.first_page_line(W.war_read(threat=threat()))
    for part in ("backers unread", "strongest backer unread", "raise crown authority: unread"):
        assert part in line, (part, line)
    line2 = W.first_page_line(rows(loyalty={}, breakdowns={}))
    assert "opinion unread (the loyalty read did not answer)" in line2
    assert "None" not in line and "None" not in line2


# ── observe ────────────────────────────────────────────────────────────────────────────
def faction_gw(power=107.38):
    gw = T.munster_gw()
    me = T.MURCHAD
    gw.chars = {**gw.chars, me: {**gw.chars[me], "prestige": 900.0, "skills": {"learning": 8}, "culture_id": 7}}
    th = copy.deepcopy(threat(power))
    th["character_id"] = me
    gw.replies = {**gw.replies, "query_faction_threat": th, "query_factions": FACTIONS,
                  "query_vassal_loyalty": loyalty(), "query_opinion_breakdown": breakdown,
                  "query_realm": {"realm_total_counties": 40},
                  "query_innovation_progress": {"innovations": [{"name": "innovation_plenary_assemblies",
                                                                 "is_known": True}]},
                  "query_imprisonment_reasons": {"has_imprisonment_reason": False, "reasons": []},
                  "query_interaction_check": {"success": True, "result": {"interaction": "imprison_interaction",
                                                                          "results": []}}}
    return gw


def test_observe_carries_the_faction_line_on_its_first_page():
    env = run(R.observe_impl(faction_gw(), character_id=T.MURCHAD))
    assert env["ok"], env
    line = env["result"]["faction_line"]
    assert line.startswith("Faction: claimant_faction 75") and "4467 soldiers" in line
    out = F.delivered(F.sent(copy.deepcopy(env), "observe", {"depth": "brief"}), "observe", {"depth": "brief"})
    assert out["result"]["faction_line"] == line and "succession_line" in out["result"]
    assert F.size(out) <= F.CAP


def test_observe_faction_line_control():
    """Control: the same observe with the faction under its threshold has no line; NON-DISCRIMINATING: with no
    faction read at all (munster_gw's own replies) neither."""
    assert "faction_line" not in run(R.observe_impl(faction_gw(power=60.0), character_id=T.MURCHAD))["result"]
    assert "faction_line" not in run(R.observe_impl(T.munster_gw(), character_id=T.MURCHAD))["result"]


def test_observe_news_leads_with_the_faction_line():
    """observe(depth="news"), the per-turn hand-off a harness gives the seat: the line is its first row."""
    env = run(R.observe_impl(faction_gw(), character_id=T.MURCHAD, depth="news"))
    news = env["result"]["news"]
    assert list(news)[0] == "faction_line" and news["faction_line"].startswith("Faction: ")
    assert "nothing_new" not in news
    ctl = run(R.observe_impl(faction_gw(power=60.0), character_id=T.MURCHAD, depth="news"))["result"]["news"]
    assert "faction_line" not in ctl


def test_inspect_factions_carries_the_war_read():
    gw = faction_gw()
    gw.replies["query_council"] = {"council": []}
    env = run(R.inspect_impl(gw, "factions", character_id=T.MURCHAD))
    assert env["ok"], env
    wr = env["result"]["war_read"]
    assert [r["faction_id"] for r in wr] == [75, 57] and wr[0]["strength"]["backers_soldiers"] == 4467
    checks = [p for a, p in gw.reads if a == "query_interaction_check"]
    # liege_view judges every faction's leader; the war read judges each faction's strongest other backer
    assert [p["candidates"] for p in checks] == [[13990, LEADER], [BACKER, 43591]]
    no_verdicts(wr)


# ── the page ───────────────────────────────────────────────────────────────────────────
FRANCIA = json.loads((HERE / "fixtures" / "observe_francia_over_cap.json").read_text())["env"]


def _paths(o, pre=()):
    out = set()
    for k, v in o.items():
        if k == "more" and not pre:
            continue
        if isinstance(v, dict) and v:
            out |= _paths(v, pre + (k,))
        else:
            out.add(".".join(pre + (k,)) + (f"[{len(v)}]" if isinstance(v, list) else ""))
    return out


def _with_lines(env, faction=True):
    e = copy.deepcopy(env)
    e["result"] = {"succession_line": "Succession: " + "x" * 210, **e["result"]}
    if faction:
        e["result"] = {"faction_line": W.first_page_line(rows()), **e["result"]}
    return e


def _deliver(env):
    F.reset_pages()
    return F.delivered(F.sent(env, "observe", {"depth": "brief"}), "observe", {"depth": "brief"})


def _moved(env_lines, env_base):
    """The blocks (a news row by its key) page one held without the faction line and does not hold with it."""
    gone = _paths(_deliver(env_base)["result"]) - _paths(_deliver(env_lines)["result"])
    return {".".join(p.split(".")[:2]) if p.startswith("news.") else p.split(".")[0] for p in gone}


def test_the_faction_line_keeps_page_ones_blocks():
    """The recorded West Francia reply, its first page full to 8 bytes, with a succession line of the Munster
    observe's length and the faction line: both lines are on page one within the cap, every block and every news
    row the goal reads first (NEWS_FIRST) stays there; one later news row gives way (the two lines are about 690 bytes
    and the `more` reserve 600)."""
    out = _deliver(_with_lines(FRANCIA))
    assert "faction_line" in out["result"] and "succession_line" in out["result"]
    assert F.size(out) <= F.CAP
    moved = _moved(_with_lines(FRANCIA), _with_lines(FRANCIA, faction=False))
    assert all(m.startswith("news.") and m.split(".")[1] not in F.NEWS_FIRST for m in moved), moved
    assert moved == {"news.map_changes"}


def test_the_faction_line_keeps_page_ones_blocks_control(monkeypatch):
    """Control: with the line's bytes taken from the page's room (FIRST_LINES without it), page one loses more."""
    moved = _moved(_with_lines(FRANCIA), _with_lines(FRANCIA, faction=False))
    monkeypatch.setattr(F, "FIRST_LINES", {"observe": ("succession_line",)})
    more = _moved(_with_lines(FRANCIA), _with_lines(FRANCIA, faction=False))
    assert more > moved, (more, moved)


# ── a refused crown authority change: the read-back names the conditions ─────────────────────
def _refused():
    return {"verdict": "rejected", "blocked": {"gate": "cannot_afford", "raw_reason": "not_allowed_or_unaffordable",
                                              "summary": "the game refused it"}}


def _ca_gw(innov_known: bool, prestige: float, level: int = 1):
    from test_ireland_walk_replies import Gw
    return Gw({"query_realm_laws": {"active_laws": [{"name": f"crown_authority_{level}", "group_name": "crown_authority",
                                                     "level": level, "max_level": 3}]},
               "query_character": {"id": 5, "prestige": prestige, "culture_id": 3, "skills": {"learning": 8}},
               "query_realm": {"realm_total_counties": 40},
               "query_innovation_progress": {"innovations": [{"name": "innovation_royal_prerogative",
                                                              "is_known": innov_known}]}})


def test_a_refused_crown_authority_change_names_the_unread_cooldown_when_the_reads_pass():
    import asyncio
    import redesign as R
    env = _refused()
    asyncio.run(R._explain_law_refusal(_ca_gw(True, 5000.0), env, "crown_authority_2", 5))
    b = env["blocked"]
    assert "named no condition" in b["summary"] and "cooldown" in b["summary"]
    assert b["checked"]["innovation_known"] is True and b["not_checked"] == [W.CA_COOLDOWN]
    no_verdicts(b["summary"])


def test_a_refused_crown_authority_change_names_the_failing_condition_as_read():
    import asyncio
    import redesign as R
    env = _refused()
    asyncio.run(R._explain_law_refusal(_ca_gw(False, 5000.0), env, "crown_authority_2", 5))
    b = env["blocked"]
    assert "innovation_royal_prerogative not known" in b["summary"] and b["missing"] == ["innovation_royal_prerogative not known"]


def test_refusal_control_a_named_reason_or_another_law_is_left_as_the_game_said():
    import asyncio
    import redesign as R
    env = {"verdict": "rejected", "blocked": {"gate": "at_war", "raw_reason": "at_war", "summary": "at war"}}
    asyncio.run(R._explain_law_refusal(_ca_gw(True, 5000.0), env, "crown_authority_2", 5))
    assert env["blocked"]["summary"] == "at war"
    env = _refused()
    asyncio.run(R._explain_law_refusal(_ca_gw(True, 5000.0), env, "crown_authority_3", 5))  # not the next level
    assert env["blocked"]["summary"] == "the game refused it"


# ── the claimant a claimant faction presses for ──────────────────────────────────────────────
def _claimant_rows(special: dict, succession, claimant, ruler_dyn=2044):
    t = {"factions": [{"faction_id": 29, "power_threshold": 80.0, "type": "claimant_faction", "leader_id": 7, "discontent": 0.0,
                       "power_ratio": 142.18, "member_count": 1, "at_war": False, "ultimatum": "none"}]}
    fr = {"factions": [{"faction_id": 29, "leader_name": "C", **special,
                        "member_rows": [{"id": 7, "name": "C", "military_strength": 1504, "is_leader": True}]}]}
    return W.war_read(threat=t, factions_reply=fr, ruler={"id": 5, "dynasty_id": ruler_dyn},
                      claimants={29: {"succession": succession, "character": claimant}})


SPECIAL = {"special_character_id": 40369, "special_character_name": "Lathir",
           "special_title_id": 461, "special_title_key": "k_ireland"}


def test_a_claimant_of_your_dynasty_in_the_title_line_is_named_on_the_line():
    rs = _claimant_rows(SPECIAL, {"heirs": [{"position": 1, "character_id": 75661}, {"position": 2, "character_id": 40369}]},
                        {"id": 40369, "dynasty_id": 2044})
    c = rs[0]["claimant"]
    assert c["id"] == 40369 and c["title"] == {"id": 461, "key": "k_ireland"}
    assert c["of_your_dynasty"] is True and c["in_the_title_line"] == 2
    line = W.first_page_line(rs)
    assert "claimant Lathir (40369), your dynasty, heir 2 to k_ireland" in line and len(line) <= W.LINE_MAX
    no_verdicts(line)


def test_a_claimant_of_another_dynasty_outside_the_line_says_so():
    rs = _claimant_rows(SPECIAL, {"heirs": [{"position": 1, "character_id": 75661}]}, {"id": 40369, "dynasty_id": 77})
    c = rs[0]["claimant"]
    assert c["of_your_dynasty"] is False and c["in_the_title_line"].startswith("not among the first 1")
    assert "claimant Lathir (40369), another dynasty, not among the first 1 heirs of k_ireland" in W.first_page_line(rs)


def test_claimant_control_a_bridge_without_the_fields_reads_unread_and_unread_reads_are_said():
    rs = _claimant_rows({}, None, None)
    assert rs[0]["claimant"] == W.CLAIMANT_UNREAD and "claimant unread" in W.first_page_line(rs)
    rs = _claimant_rows(SPECIAL, None, None)
    c = rs[0]["claimant"]
    assert c["of_your_dynasty"] == "unread" and c["in_the_title_line"].startswith("unread")
    assert "dynasty unread, place in k_ireland's line unread" in W.first_page_line(rs)


def test_the_bridge_emits_the_claimant_fields_it_is_read_for():
    src = (Path(__file__).resolve().parents[2] / "bridge/src/query_handlers.cpp").read_text()
    for k in ("special_character_id", "special_character_name", "special_title_id", "special_title_key"):
        assert f'r.key("{k}")' in src, k


# ── allies to call, and the hire that closes the gap ──────────────────────────────────────
_T1 = {"factions": [{"faction_id": 29, "power_threshold": 80.0, "type": "claimant_faction", "leader_id": 7, "discontent": 91.0,
                     "power_ratio": 142.18, "member_count": 1, "at_war": False, "ultimatum": "none"}]}
_FR1 = {"factions": [{"faction_id": 29, "leader_name": "C",
                      "member_rows": [{"id": 7, "name": "C", "military_strength": 1504, "is_leader": True}]}]}
_MERCS = [{"company_id": 3, "label": "Small Band", "troops": 400, "price_estimate": 90.0, "affordable": True},
          {"company_id": 58, "label": "Fianna", "troops": 835, "price_estimate": 240.0, "affordable": True},
          {"company_id": 9, "label": "Great Host", "troops": 2000, "price_estimate": 900.0, "affordable": False}]


def test_the_line_names_the_hire_that_covers_the_men_short_and_its_price_against_the_purse():
    rs = W.war_read(threat=_T1, factions_reply=_FR1, mercs=_MERCS, gold=271.1)
    h = rs[0]["strength"]["closing_hire"]
    assert h["company_id"] == 58 and h["covers_the_men_short"] is True and h["men_short"] == 823
    line = W.first_page_line(rs)
    assert "hire Fianna (835 men, ~240 of your 271 gold; hire not checked)" in line and len(line) <= W.LINE_MAX
    soldiers = next(x for x in rs[0]["levers"] if x["lever"] == "add soldiers now")
    assert soldiers["closing_hire"]["company_id"] == 58


def test_hire_control_none_large_enough_or_none_affordable_is_said_not_a_pick():
    small = [dict(_MERCS[0])]
    h = W.closing_hire(823, small, 271.1)
    assert h["covers_the_men_short"] is False and "is short of it" in W._hire_part(h)
    h = W.closing_hire(823, [dict(_MERCS[2])], 271.1)
    assert "company_id" not in h and h["cheapest"]["company_id"] == 9
    assert W._hire_part(h) == "; no company listed is priced within your gold, by the toolkit's estimate"
    assert W.closing_hire(823, "unread", 271.1)["state"].startswith("unread")
    # no listing passed: the line is as before (no hire clause)
    assert "hire " not in W.first_page_line(W.war_read(threat=_T1, factions_reply=_FR1))


def test_the_line_says_when_no_ally_can_be_called_and_names_who_can():
    two_courtiers = [{"id": 11, "name": "Aed", "callable": False, "why": "not a ruler", "strength": 0},
                     {"id": 12, "name": "Niall", "callable": False, "why": "not a ruler", "strength": 0}]
    line = W.first_page_line(W.war_read(threat=_T1, factions_reply=_FR1, allies=two_courtiers))
    assert "2 allied, by the toolkit's reading (the game checks a call in the war): Aed not a ruler, Niall not a ruler" in line
    one = [{"id": 13, "name": "Donnchad", "callable": True, "strength": 640}] + two_courtiers
    line = W.first_page_line(W.war_read(threat=_T1, factions_reply=_FR1, allies=one))
    assert "allies to call: Donnchad (640)" in line
    assert "no ally to call (you have no alliance)" in W.first_page_line(W.war_read(threat=_T1, factions_reply=_FR1,
                                                                                    allies=[]))


def test_allies_control_an_unanswered_character_read_is_unread_never_callable():
    al = {"alliances": [{"ally_id": 11, "military_strength": 300}, {"ally_id": 12, "military_strength": 500}]}
    rows = W.allies_row(al, {11: None, 12: {"relation": "not a ruler", "callable": False}}, {12: "Niall"})
    assert rows[0]["callable"] == "unread" and rows[1]["callable"] is False
    assert W._allies_part(rows) == "2 allied; 1 unread"
    assert W.allies_row(None, {}, {}).startswith("unread")
    assert W._allies_part("unread: x") == "allies unread"


def test_gather_reads_the_allies_and_the_mercenaries_through_the_toolkits_own_judges():
    class G:
        health = {"ok": True}

        async def read(self, action, params=None):
            p = params or {}
            if action == "query_faction_threat":
                return _T1
            if action == "query_factions":
                return _FR1
            if action == "query_alliances":
                return {"character_id": 1, "alliances": [{"ally_id": 11, "military_strength": 0}]}
            if action == "query_character":
                cid = p.get("character_id")
                if cid == 11:
                    return {"id": 11, "name": "Aed", "has_realm": False}
                return {"id": cid, "name": "Me", "gold": 271.1, "income_breakdown": {"total_monthly": 3.0}, "culture_id": 5}
            if action == "query_hireable_mercenaries":
                return {"companies": [{"company_id": 58, "label": "Fianna", "troops": 835, "in_range": True,
                                       "regiments": [{"maa_type": "levies", "men": 835}]}]}
            return {}

        async def read_many(self, specs):
            return [await self.read(a, p) for a, p in specs]
    rs = run(W.gather(G(), 1, near=False))
    assert rs[0]["allies"][0]["callable"] is False and rs[0]["allies"][0]["why"] == "not a ruler"
    assert "closing_hire" in rs[0]["strength"]
    assert "1 allied, by the toolkit's reading (the game checks a call in the war): Aed not a ruler" in W.first_page_line(rs)


def test_a_loaded_game_before_its_first_tick_says_power_unread_never_nothing():
    """Live (claim-live-3): paused straight after a load the threat row read power_ratio 0.0 for a faction the save
    holds at 89; one day later 88.85. Every faction with backers at 0 is the unfilled cache: the line says so."""
    t = {"factions": [{"faction_id": 75, "type": "claimant_faction", "power_ratio": 0.0, "member_count": 1,
                       "discontent": 33.0, "at_war": False},
                      {"faction_id": 80, "type": "independence_faction", "power_ratio": 0.0, "member_count": 2,
                       "discontent": 12.0, "at_war": False}]}
    line = run(W.line_for(None, 1, threat=t))
    assert line.startswith("Faction: 2 factions against you, faction power unread until the next day")
    assert "claimant_faction 75 (discontent 33)" in line and len(line) <= W.LINE_MAX
    # control: one faction reads a number, so the 0 beside it is real, and under the threshold no line
    t2 = {"factions": [dict(t["factions"][0]), dict(t["factions"][1], power_ratio=40.0)]}
    assert run(W.line_for(None, 1, threat=t2)) is None
    # control: a faction with no backers at 0 is not the tell
    assert run(W.line_for(None, 1, threat={"factions": [dict(t["factions"][0], member_count=0)]})) is None


# ── what is in hand against the shortfall ────────────────────────────────────────────────
def _line(gold, levy, armies):
    return W.first_page_line(W.war_read(threat=_T1, factions_reply=_FR1, mercs=_MERCS, gold=gold, levy=levy,
                                        armies=armies))


def test_the_line_says_the_gold_and_the_soldiers_not_raised_beside_the_shortfall():
    line = _line(271.1, {"military_current": 900}, {"armies": [{"troop_count": 300}, {"troop_count": 100}]})
    assert "in hand: 271 gold, 500 soldiers not raised" in line and len(line) <= W.LINE_MAX


def test_in_hand_control_an_unread_part_is_unread_and_no_shortfall_has_no_clause():
    assert "in hand: 271 gold, unread soldiers not raised" in _line(271.1, {"military_current": 900}, None)
    assert "in hand: 271 gold, unread soldiers not raised" in _line(271.1, {}, {"armies": []})
    assert "in hand: 271 gold, unread soldiers" in _line(271.1, {"military_current": 900}, {"armies": [{}]})
    assert "in hand" not in _line(271.1, None, None)                     # not asked: the line as before
    assert W.in_hand(None, 271.1, {"military_current": 900}, {"armies": []}) is None


def test_a_hire_over_the_purse_says_into_debt():
    debt = {"covers_the_men_short": True, "company_id": 1, "label": "F", "men": 835, "price_estimate": 240.0, "gold": 100.0}
    assert "~240 of your 100 gold, into debt" in W._hire_part(debt)
    assert "debt" not in W._hire_part({**debt, "gold": 271.1})           # control


def test_no_reply_says_the_leaders_chance_to_press():
    f = {"ultimatum": "ai_may_press", "ai_press_chance_pct": 37.0}
    assert "37" not in W.demand_when(f) and "can send the demand at any time" in W.demand_when(f)
    import parity_reads as P
    env = {"result": {"factions": [{"faction_id": 1, **f}]}}
    assert P.has_foreign_material(env)
    assert P.scrub("query", {"domain": "factions"}, env, [1])["result"]["factions"][0]["ultimatum"] == "ai_may_press"
    assert "ai_press_chance_pct" not in P.scrub("query", {}, env, [1])["result"]["factions"][0]


def test_a_realm_without_a_crown_authority_law_is_not_told_that_a_read_failed():
    """A tribal ruler revokes under tribal_authority_2 (00_realm_laws.txt), not under a level of crown authority."""
    rv = next(x for x in W.levers({"leader_id": 5}, [{"id": 5, "soldiers": 10}], {}, None, None) if x["lever"] == "revoke a title")
    assert "another law" in rv["state"] and "judges" in rv["state"] and rv["call"]
