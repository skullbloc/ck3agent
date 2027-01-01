"""The switches of reopened.py: with none on, every reply is what it was before them; each opens what is its own; and befriend,
court and seduce open through the menu entry alone, with what the window shows a player before he starts."""
import asyncio
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

import ai_terms as A
import mcp_server as M
import parity_reads as P
import redesign as R
import reopened
import scheme_window as W
import tool_text
from test_parity_own_ai_and_release import HIM, ME, Bridge, ask

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
INCLUDE = ROOT / "bridge" / "include"
THREE = tuple(reopened.SCHEMES)


@pytest.fixture(autouse=True)
def off(monkeypatch):
    for v in reopened.ENV.values():
        monkeypatch.delenv(v, raising=False)
    W._READ.clear()
    W._SHOWN.clear()


def switch(monkeypatch, *words):
    for w in words:
        monkeypatch.setenv(reopened.ENV[w], "1")


# -- off --------------------------------------------------------------------------------------------------------------

def probe(server, **env):
    clean = {k: v for k, v in os.environ.items() if k not in reopened.ENV.values()}
    out = subprocess.run([sys.executable, str(HERE / "test_lever_off_probe.py"), str(server)], env={**clean, **env}, check=True,
                         capture_output=True, text=True, timeout=300).stdout
    return out.strip().splitlines()[-1]


@pytest.fixture(scope="module")
def before(tmp_path_factory):
    """The replies of this server with every switch nailed shut in the code. (Until the rules and prices were made for
    1.21.2 this was the last commit without the switches, and the replies were the same.)"""
    d = tmp_path_factory.mktemp("before") / "ck3agent"
    shutil.copytree(HERE.parent, d, ignore=shutil.ignore_patterns("__pycache__", ".venv", "state", "lab", "test_*", "fixtures"))
    with open(d / "server" / "reopened.py", "a", encoding="utf-8") as f:
        f.write("\n\ndef on(*_a, **_k):\n    return False\n")
    return probe(d / "server")


def test_with_no_switch_every_reply_is_byte_for_byte_what_it_was(before):
    now = probe(HERE)
    same = now == before                     # not inside the assert: pytest's diff of two such texts takes minutes
    assert same, "the replies differ"
    said = json.loads(before)
    assert len(said["calls"]) > 280 and sum(c[2].get("ok") is True for c in said["calls"] if isinstance(c[2], dict)) > 20
    assert {a for c in said["calls"] for a, _p in c[3]} >= {"query_interaction_check", "send_interaction", "send_decision", "change_realm_law"}


@pytest.mark.parametrize("word", sorted(reopened.ENV))
def test_CONTROL_each_switch_is_seen_by_that_comparison(before, word):
    seen, other_word = probe(HERE, **{reopened.ENV[word]: "1"}) != before, probe(HERE, **{reopened.ENV[word]: "true"}) != before
    assert seen and not other_word          # on is "1" and nothing else


def test_the_bridge_reads_the_same_switches_and_names():
    h = (INCLUDE / "reopened.h").read_text()
    body = h[h.index("kEnv[] = {"):]
    assert re.findall(r'"(\w+)"', body[:body.index("};")]) == [reopened.ENV[w] for w in
                                                               (reopened.BEFRIEND, reopened.COURT, reopened.SEDUCE, reopened.ACTS)]
    assert re.findall(r'getenv\("(\w+)"\)', h) == re.findall(r'"(\w+)"', body[:body.index("};")])       # the reads, in the list's order
    assert dict(re.findall(r'strcmp\(interaction, "(\w+)"\)\) return Act::(\w+);', h)) == \
        {n: w.capitalize() for n, w in reopened.SCHEMES.items()}


def test_no_hook_and_no_new_question_in_the_bridge_without_a_switch():
    """Each place of the bridge that serves what the switches open asks one first."""
    src = {n: (ROOT / "bridge" / "src" / n).read_text() for n in
           ("ai_eval_hook.cpp", "action_handlers.cpp", "intent_dispatch.cpp", "seat_levers.cpp", "snapshot.cpp", "query_handlers.cpp")}
    a = src["ai_eval_hook.cpp"]
    assert "if (asked_as_played_ready() || !reopened::any_on()) return;" in a
    assert "played::rule_for(" not in a and a.count("played::open_rule_for(") == 3
    for name in ("act_as_played_ready(bool later)", "answers_ready()"):
        assert re.search(re.escape(f"bool {name} {{") + r"\s*return acts_reopened\(\) && ", a), name
    b = src["action_handlers.cpp"]
    assert re.search(r'if \(t == st::Template::kNone \|\| \(window && !any_scheme_reopened\(\)\) \|\| \(fact && !bridge::reopened::any_on\(\)\)\)'
                     r'\s*return refuse\("unknown_template"', b)
    for what in ("focus_by_order(actor", "capital_by_order(actor"):
        assert f"if (kWindowOrderAlways || acts_reopened()) return {what}" in b
    # Windows has no other way for these two; on Linux the switch still decides
    assert re.search(r"#if defined\(_WIN32\)\nconstexpr bool kWindowOrderAlways = true;\n#else\nconstexpr bool kWindowOrderAlways = false;", b)
    assert "return acts_reopened() ? law_name && law_name[0] : is_high_stakes_law(law_name);" in b
    assert src["snapshot.cpp"].count("acts_reopened() && strcmp(action_type, \"send_decision\") == 0") == 2


# -- each by itself ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mine", THREE)
def test_one_opens_without_the_others(monkeypatch, mine):
    switch(monkeypatch, reopened.SCHEMES[mine])
    assert reopened.schemes() == (mine,) and P.open_interactions() - P.OPEN_INTERACTIONS == {mine}
    for n in THREE:
        b = Window()
        out = json.loads(ask(b, check(n), monkeypatch=monkeypatch)[0])
        asked = [a for a, _p in b.asked if a in ("query_interaction_check", "script_action")]
        assert (asked == ["query_interaction_check", "script_action"]) is (n == mine), n
        assert (out.get("result") or {}).get("sendable", False) is (n == mine)
    assert not reopened.on(reopened.ACTS)


def test_seduce_is_not_opened_by_the_rest(monkeypatch):
    switch(monkeypatch, reopened.BEFRIEND, reopened.COURT, reopened.ACTS)
    assert "seduce_interaction" not in P.open_interactions()
    b = Window()
    ask(b, start("seduce_interaction"), monkeypatch=monkeypatch)
    assert not {a for a, _p in b.asked} & {"send_interaction", "script_action", "query_interaction_check"}


# -- through the menu entry alone -------------------------------------------------------------------------------------

def check(name):
    return "discover", {"what": "acceptance", "interaction_type": name, "target_id": HIM}


def start(name):
    return "do", {"intent": "interact", "args": {"interaction": name, "target_id": HIM}}


FAIR = ["PICKED", "READ", "ODDS_FROM_10", "ODDS_OVER_10", "ODDS_FROM_20", "ODDS_OVER_20", "P_OPINION_HELPS", "P_TIER_HURTS",
        "P_OWN_SKILL_HELPS", "P_THEIR_SKILL_HURTS", "P_MODIFIERS_HURTS", "OPEN"]


class Window(Bridge):
    """The check and the window's script as the bridge answers them; every other question of the three asks as for an AI's."""
    def __init__(self, marks=FAIR, sendable=True, **raw):
        super().__init__()
        self.marks, self.sendable, self.raw = marks, sendable, raw

    def answer(self, a, p):
        if a == "query_interaction_check":
            self.asked.append((a, p))
            row = {"target_id": HIM, "sendable": self.sendable,
                   **({"answer": "yes", "accept_score": 100.0} if self.sendable else
                      {"refused_by": "interaction_not_valid_for_target", "engine_reason": "Already your friend"})}
            return {"action": a, "success": True, "result": {"results": [row]}}
        if a == "script_action":
            self.asked.append((a, p))
            return {"action": a, "success": True, "guard": "ran", "marks": self.marks, "picked": 2, "target_id": HIM, "phase_days": 312, "takes": "10 months",
                    "replaces": None, **self.raw}
        if a == "send_interaction":
            self.asked.append((a, p))
            return {"action": a, "success": True, "status": "queued", "intent_request_id": "si_1", "dispatch_id": "si_1"}
        if a == "query_dispatch_result":
            return {"action": a, "success": True, "status": "success", "dispatch_id": "si_1"}
        return super().answer(a, p)


def sends(b):
    return [p for a, p in b.asked if a == "send_interaction"]


@pytest.mark.parametrize("name", THREE)
def test_the_check_tells_what_the_window_shows_and_the_start_goes_out(monkeypatch, name):
    switch(monkeypatch, *reopened.ENV)
    b = Window()
    got = json.loads(ask(b, check(name), monkeypatch=monkeypatch)[0])["result"]
    shown = got["before_you_start"]
    assert got["sendable"] is True and shown["predicted_difficulty"] == "Moderate" and shown["secret"] is False
    assert shown["because"] == {"helps": ["their opinion of you", f"your {W.SKILL[name]}"],
                                "hurts": ["their title's rank", f"their {W.SKILL[name]}", "Scheme Modifiers"]}
    assert (shown["takes"], shown["replaces"]) == ("10 months", "nothing: you run no personal scheme") and "costs" in shown
    [(_, p)] = [x for x in b.asked if x[0] == "script_action"]
    assert (p["template"], p["interaction_type"], p["target_id"], p["actor_id"]) == ("scheme_window", name, HIM, ME)
    b = Window()
    ask(b, start(name), monkeypatch=monkeypatch)
    assert [p["interaction_type"] for p in sends(b)] == [name]
    assert [a for a, _p in b.asked].index("script_action") < [a for a, _p in b.asked].index("send_interaction")


@pytest.mark.parametrize("raw", [dict(marks=[m for m in FAIR if m != "READ"]), dict(marks=[]), dict(picked=0), dict(picked=None),
                                 dict(guard="unseen"), dict(success=False, reason="scheme_files_changed"), dict(target_id=7),
                                 dict(marks=["PICKED", "READ", "ODDS_OVER_10"]), dict(marks=["PICKED", "READ", "ODDS_FROM_30"])])
def test_without_the_predicted_difficulty_it_does_not_open(monkeypatch, raw):
    switch(monkeypatch, *reopened.ENV)
    monkeypatch.setattr(R, "SCRIPT_POLLS", 0)
    b = Window(**raw)
    got = json.loads(ask(b, check("befriend_interaction"), monkeypatch=monkeypatch)[0])["result"]
    assert got["sendable"] is False and "before_you_start" not in got and "do_call" not in got
    assert got["refused"]["raw_reason"] == "scheme_window_unread" and "was not read" in got["refused"]["summary"]
    out = json.loads(ask(b, start("befriend_interaction"), monkeypatch=monkeypatch)[0])
    assert out["blocked"]["raw_reason"] == "scheme_window_unread" and sends(b) == []


def test_a_refusal_is_the_games_words_and_no_more(monkeypatch):
    switch(monkeypatch, *reopened.ENV)
    b = Window(sendable=False)
    got = json.loads(ask(b, check("befriend_interaction"), monkeypatch=monkeypatch)[0])["result"]
    assert got["sendable"] is False and "Already your friend" in json.dumps(got) and "before_you_start" not in got
    assert "script_action" not in [a for a, _p in b.asked]


def test_the_door_sends_none_whose_window_was_not_read(monkeypatch):
    switch(monkeypatch, *reopened.ENV)
    sent = []

    async def raw(state, action, params, timeout=0):
        if action == "send_interaction":
            sent.append(action)
        return Window().answer(action, dict(params or {}))
    monkeypatch.setattr(M, "_send_raw", raw)
    st = M.BridgeState()
    st.connected, st._client = True, type("C", (), {"session_id": "s"})()
    p = {"interaction_type": "befriend_interaction", "actor_id": ME, "target_id": HIM}
    M._WHOLE_READ.set(False)
    assert asyncio.run(M._send_and_wait(st, "send_interaction", p))["reason"] == "scheme_window_unread" and not sent
    W._READ[(ME, HIM, "befriend_interaction")] = "1080.6.1"
    asyncio.run(M._send_and_wait(st, "send_interaction", p))
    assert "send_interaction" in sent
    sent.clear()                                            # one reading, one start
    assert asyncio.run(M._send_and_wait(st, "send_interaction", p))["reason"] == "scheme_window_unread" and not sent
    W._READ[(ME, HIM, "befriend_interaction")] = "1080.6.1"
    other = {**p, "target_id": 40009}
    assert asyncio.run(M._send_and_wait(st, "send_interaction", other))["reason"] == "scheme_window_unread"
    assert not W.send_refused({**p, "interaction_type": "gift_interaction"})


@pytest.mark.parametrize("name", THREE)
def test_every_other_way_stays_closed(monkeypatch, name):
    switch(monkeypatch, *reopened.ENV)
    kind = W.TYPE[name]
    calls = [("discover", {"what": "scheme_targets", "scheme": kind, "target_id": HIM}),
             ("discover", {"what": "scheme_targets", "scheme": kind, "candidates": [HIM, 7]}),
             ("discover", {"what": "scheme_targets", "scheme": name, "target_id": HIM}),
             ("discover", {"what": "trigger_result", "interaction_type": name, "target_id": HIM}),
             ("discover", {"what": "interaction_validity", "interaction": name, "target_id": HIM}),
             ("discover", {"what": "interaction_validity", "interaction": kind, "target_id": HIM}),
             ("do", {"intent": "scheme", "args": {"action": "start", "scheme": kind, "target_id": HIM}}),
             ("do", {"intent": "scheme", "args": {"action": "start", "scheme": name, "target_id": HIM}})]
    for c in calls:
        b = Window()
        out = json.loads(ask(b, c, monkeypatch=monkeypatch)[0])
        assert out["blocked"]["gate"] == "not_visible_to_player", c
        assert not {a for a, _p in b.asked} & {"scheme_action", "query_trigger_result", "query_interaction_acceptance", "send_interaction"}, c
    for action in ("scheme_action", "query_trigger_result", "query_interaction_acceptance", "queue_intent", "execute_interaction"):
        assert P.asked_as_ai(action, {"interaction_type": name}) or P.closed_scheme({"scheme": name}), action
    assert not P.asked_as_ai("script_action", {"template": "scheme_window", "interaction_type": name})
    assert P.asked_as_ai("script_action", {"template": "sway", "interaction_type": name}) == name


def test_the_words_change_only_with_a_switch(monkeypatch):
    assert P.closed_scheme_note() == P.CLOSED_SCHEME_NOTE and tool_text.discover_schemes(reopened.schemes()) == ""
    switch(monkeypatch, reopened.COURT)
    note, more = P.closed_scheme_note(), tool_text.discover_schemes(reopened.schemes())
    assert "for court_interaction" in note and "befriend_interaction, seduce_interaction: closed by every call" in note
    assert "court_interaction" in more and "befriend" not in more and "seduce" not in more


# -- the window's words -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("total,word", [(0, "Very Hard"), (9.5, "Very Hard"), (10, "Very Hard or Hard"), (10.5, "Hard"), (20, "Hard or Moderate"),
                                        (29, "Moderate"), (30.5, "Easy"), (40, "Easy or Very Easy"), (41, "Very Easy"), (200, "Very Easy")])
def test_the_word_by_the_steps(total, word):
    marks = {"READ"} | {f"ODDS_FROM_{s}" for s in W.STEPS if total >= s} | {f"ODDS_OVER_{s}" for s in W.STEPS if total > s}
    assert W.likelihood(marks) == word


def test_no_number_and_no_reason_the_window_does_not_name():
    said = W.said("seduce_interaction", FAIR + ["SECRET", "RUNS_SWAY", "STRESS_CHASTE_MEDIUM", "STRESS_JUST_MINOR", "NO_LOVER", "WOULD_NOT_CHEAT"])
    assert said["secret"] == "not read"                     # secret and open both marked is no reading
    assert said["costs"] == ["medium stress, for you are chaste", "minor stress, for you are just"] and "sway" in said["replaces"]
    text = json.dumps(said)
    assert not re.search(r"\d", text) and "cheat" not in text.lower() and "faithful" not in text.lower()
    assert W.said("court_interaction", FAIR + ["SOULMATE"])["costs"] == ["you betray your promise to your soulmate, whose opinion of you falls"]
    assert W.said("sway_interaction", FAIR) is None


def test_how_long_is_the_games_words_or_no_number():
    got = W.said("court_interaction", FAIR, {"phase_days": 287, "takes": "9 months"})
    assert got["takes"] == "9 months" and "287" not in json.dumps(got)              # the window rounds: the days are not told
    for raw in ({}, {"phase_days": 287}, {"takes": ""}, {"takes": None}, {"takes": 287}, {"takes": "MONTHS_COUNT_PLURAL"}):
        got = W.said("court_interaction", FAIR, raw)["takes"]
        assert got.startswith("not read") and not re.search(r"\d", got), raw


ONE = {"scheme_id": 77, "type": "sway", "target_id": 5012, "target_name": "Diarmait"}


def test_the_scheme_that_ends_is_named_as_the_warning_names_it():
    ends = lambda raw, *runs: W.said("befriend_interaction", FAIR + [f"RUNS_{r.upper()}" for r in runs], raw)["replaces"]   # noqa: E731
    got = ends({"replaces": ONE}, "sway", "learn_language")
    assert (got["scheme"], got["target_id"], got["target_name"]) == ("sway", 5012, "Diarmait") and "scheme_id" not in got
    assert ends({"replaces": None}) == "nothing: you run no personal scheme"
    assert ends({"replaces": None}, "learn_language") == "nothing: none of the schemes you run ends"
    # not answered, no such kind among those he runs, no target: not read, the kinds he runs, and no name
    for raw in ({}, {"replaces": {**ONE, "type": "elope"}}, {"replaces": {k: v for k, v in ONE.items() if k != "target_id"}}, {"replaces": 5}):
        got = ends(raw, "sway")
        assert isinstance(got, str) and got.startswith("not read") and "sway" in got and "Diarmait" not in got, raw
    assert ends({}) == "nothing: you run no personal scheme"                 # he runs none: nothing can end
    assert ends({"replaces": ONE}).startswith("not read")                    # one that ends and none that runs contradict each other


def test_a_scheme_that_would_end_is_told_through_the_check(monkeypatch):
    switch(monkeypatch, *reopened.ENV)
    b = Window(marks=FAIR + ["RUNS_SWAY"], replaces=ONE, takes="11 months")
    shown = json.loads(ask(b, check("seduce_interaction"), monkeypatch=monkeypatch)[0])["result"]["before_you_start"]
    assert shown["takes"] == "11 months" and shown["replaces"]["target_id"] == 5012


@pytest.mark.parametrize("raw", [dict(replaces=ONE), {"replaces": "unread"}, dict(replaces=5)])
def test_a_start_that_may_end_a_running_scheme_is_held_until_it_is_confirmed(monkeypatch, raw):
    switch(monkeypatch, *reopened.ENV)
    b = Window(marks=FAIR + ["RUNS_SWAY"], **raw)
    out = json.loads(ask(b, start("befriend_interaction"), monkeypatch=monkeypatch)[0])
    no = out["blocked"]
    assert out["ok"] is False and sends(b) == [] and no["raw_reason"] == "ends_running_scheme" and "confirm_ends_scheme" in no["summary"]
    assert "sway" in json.dumps(no["measured"]["before_you_start"]["replaces"])
    # the call the refusal hands out, and the one the check hands out, both start it; the reply says what a player saw
    checked = json.loads(ask(b, check("befriend_interaction"), monkeypatch=monkeypatch)[0])["result"]["do_call"]["args"]
    for call in (no["fix"]["args"], checked.get("args") and checked):
        b.asked.clear()
        out = json.loads(ask(b, ("do", call), monkeypatch=monkeypatch)[0])
        assert len(sends(b)) == 1 and "sway" in json.dumps(out["result"]["before_you_start"]["replaces"]), out


def test_what_the_game_refuses_is_refused_before_the_ruler_is_asked_to_give_up_a_scheme(monkeypatch):
    switch(monkeypatch, *reopened.ENV)
    b = Window(marks=FAIR + ["RUNS_SWAY"], sendable=False, replaces=ONE)
    out = json.loads(ask(b, start("befriend_interaction"), monkeypatch=monkeypatch)[0])
    assert out["ok"] is False and sends(b) == [] and "Already your friend" in out["blocked"]["summary"]
    assert "ends_running_scheme" not in json.dumps(out) and "confirm_ends_scheme" not in json.dumps(out)


def test_a_start_that_ends_nothing_goes_out_and_says_what_the_window_showed(monkeypatch):
    switch(monkeypatch, *reopened.ENV)
    b = Window()
    ask(b, check("befriend_interaction"), monkeypatch=monkeypatch)                       # read, and then something else is sent him
    assert "before_you_start" not in ask(b, start("gift_interaction"), monkeypatch=monkeypatch)[0]
    b.asked.clear()
    out = json.loads(ask(b, start("befriend_interaction"), monkeypatch=monkeypatch)[0])
    assert len(sends(b)) == 1 and out["result"]["before_you_start"]["replaces"].startswith("nothing") and not W._SHOWN


def test_the_bridge_leaves_out_what_it_did_not_read():
    """One key for each, written only when the game answered; the game's functions of that window, and none that reads who is human."""
    act = (ROOT / "bridge" / "src" / "action_handlers.cpp").read_text()
    assert 'if (!before.takes.empty()) { r.key("takes")' in act and "SchemeBefore::kNone) { r.key(\"replaces\"); r.value_null(); }" in act
    eng = (ROOT / "bridge" / "src" / "scheme_engine.cpp").read_text()
    body = eng[eng.index("const char* scheme_before_start("):]
    body = body[:body.index("\n}\n")]
    assert set(re.findall(r"game_fn\(f::(\w+)", body)) == {"SCHEME_HAS_ROOM", "SCHEME_TO_REPLACE", "SCHEME_DEFENDER",
                                                          "SCHEME_RESISTANCE_DAYS", "SCHEME_PHASE_DAYS", "DURATION_DAYS_TEXT"}
    assert "SchemeBefore::kUnread" not in body and body.index("*out = SchemeBefore{}") < body.index("sigsetjmp")


def test_the_window_shows_these_two_where_the_game_says_so():
    import seat_events as S
    d = S.game_dir()
    if d is None or not (d / "gui" / "interaction_templates.gui").is_file():
        pytest.skip("no game files here")
    read = lambda f: (d / f).read_text(encoding="utf-8-sig")          # noqa: E731
    loc = read("localization/english/interactions_l_english.yml")
    assert re.search(r"SCHEME_PREDICTION_SPEED: .*GetGameTimeDurationDays\(InteractionSchemeInfo\.GetSchemePhaseLengthDays\)", loc)
    assert 'text = "SCHEME_PREDICTION_SPEED"' in read("gui/interaction_templates.gui")
    assert re.search(r"INTERACTION_REPLACE_SCHEME:\d .*InteractionSchemeInfo\.GetReplacedScheme\.GetFullActionName", loc)
    assert re.search(r'IsReplace\]"[\s\S]{0,200}tooltip = "INTERACTION_REPLACE_SCHEME"', read("gui/interaction_confirmation.gui"))
    assert re.search(r"DURATION_SHOW_MONTHS_THRESHOLD = 60\b", read("common/defines/00_defines.txt"))
    # one phase and no more: `takes` is how long the whole of it takes
    for f in ("befriend_scheme", "court_scheme", "seduce_scheme"):
        assert re.search(r"^\tis_basic = yes", read(f"common/schemes/scheme_types/{f}.txt"), re.M), f


def test_the_tables_are_the_scripts():
    h = (INCLUDE / "scheme_window.h").read_text()
    body = h[h.index("kParts[] = {"):]
    parts = re.findall(r'\{"(\w+)", "owner', body[:body.index("\n};")])
    extras = re.findall(r'^    \{"(?:befriend|courting|seduce)", "([A-Z_]+)", "', h, re.M)     # of every version, one table of words here
    assert len(extras) == 4
    assert set(parts) | set(extras) | {"OPINION", "TIER", "OWN_SKILL", "THEIR_SKILL", "MODIFIERS"} == set(W.PARTS)
    assert tuple(map(int, re.search(r"kSteps\[\] = \{([\d, ]+)\}", h)[1].split(","))) == W.STEPS
    assert dict(re.findall(r'\{"(\w+_interaction)", "(\w+)", "\w+"', h)) == W.TYPE
    assert {k: v for k, v in re.findall(r'\{"(\w+_interaction)", "\w+", "(\w+)"', h)} == W.SKILL


def test_the_games_words_for_the_steps():
    import seat_events as S
    f = S.game_dir() / "localization" / "english" / "schemes_l_english.yml" if S.game_dir() else None
    if f is None or not f.is_file():
        pytest.skip("no game files here")
    got = re.findall(r'^ scheme_odds_prediction_level_\w+: "[^"]*!([\w ]+)#!"', f.read_text(encoding="utf-8-sig"), re.M)
    assert tuple(got) == W.WORDS


def test_the_bridges_refusals_of_seduce_are_told_in_plain_words():
    src = (ROOT / "bridge" / "src" / "ai_eval_hook.cpp").read_text()
    codes = set(re.findall(r'return "(seduce_\w+)";', src)) | set(re.findall(r'nullptr : "(seduce_\w+)";', src))
    assert codes == set(W.SEDUCE_REFUSED)
    for c in codes:
        f = R._acceptance_fields({"sendable": False, "refused_by": c})
        assert f["refused"]["gate"] == "engine_unreachable" and W.SEDUCE_REFUSED[c] in json.dumps(f), c


# -- the search of a court for secrets ----------------------------------------------------------------------------------

def _task(monkeypatch, answer=None, seats=(), **args):
    from test_ready_calls_asked import Rig
    rig = Rig(monkeypatch, {"query_character": lambda p: {"success": True, "id": int(p.get("character_id") or ME), "alive": True, "age": 40},
                            "query_council_tasks": {"success": True, "character_id": ME, "seats": list(seats)},
                            "set_council_task": answer or {"success": True, "applied": True, "assignable": True, "current_task": "task_find_secrets"}})
    out = rig.call("do", {"intent": "council_task", "args": {"task": "task_find_secrets", **args}})
    return out, [p for a, p in rig.sent if a == "set_council_task"]


def test_a_court_is_searched_only_with_its_switch_and_only_when_it_is_named(monkeypatch):
    out, sent = _task(monkeypatch, target_character_id=HIM)
    assert not sent and out["blocked"]["raw_reason"] == "council_court_task_closed"
    switch(monkeypatch, reopened.ACTS)
    out, sent = _task(monkeypatch, target_character_id=HIM)
    assert out["ok"] is True and [p["target_character_id"] for p in sent] == [HIM]
    for args, raw in (({}, "target_character_required"), ({"target_character_id": HIM, "target_title_id": 470}, "task_takes_no_title")):
        out, sent = _task(monkeypatch, **args)
        assert not sent and out["blocked"]["raw_reason"] == raw
    out, sent = _task(monkeypatch, task="task_bestow_royal_favor", target_character_id=HIM)
    assert not sent and out["blocked"]["raw_reason"] == "council_court_task_closed"


def test_the_same_court_is_not_set_again_and_another_is(monkeypatch):
    switch(monkeypatch, reopened.ACTS)
    seat = {"position_key": "councillor_spymaster", "task_name": "task_find_secrets", "target_character_id": HIM, "target_character_name": "Diarmait"}
    out, sent = _task(monkeypatch, seats=[seat], target_character_id=HIM)
    assert not sent and out["blocked"]["raw_reason"] == "council_task_already_set" and "Diarmait" in out["blocked"]["summary"]
    assert _task(monkeypatch, seats=[seat], target_character_id=HIM + 1)[1]
    row = R.council_task_rows({"character_id": ME, "seats": [seat]}, "1080.1.1")
    assert row["seats"][0]["target"] == {"character_id": HIM, "name": "Diarmait"} and "court_note" in row and "target_note" not in row


def test_the_bridges_refusals_of_the_search_are_told_in_plain_words(monkeypatch):
    src = (ROOT / "bridge" / "src" / "ai_eval_hook.cpp").read_text()
    codes = set(re.findall(r'"(spy_places_\w+)"', src))
    assert codes and codes | {"target_character_required"} == set(R.SPY_WORDS)
    switch(monkeypatch, reopened.ACTS)
    for c in codes:
        out, _ = _task(monkeypatch, answer={"success": False, "applied": False, "reason": c}, target_character_id=HIM)
        assert out["ok"] is False and out["blocked"]["gate"] == "engine_unreachable" and R.SPY_WORDS[c] in json.dumps(out), c
