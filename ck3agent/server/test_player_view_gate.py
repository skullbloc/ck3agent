"""One gate decides what the seat sees of another ruler (parity_reads, wired at mcp_server call_tool). Deny by
default: every seat read is called about another ruler, no game, and a route nobody listed, or a field nobody
listed, does not come through."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import mcp_server as M  # noqa: E402
import parity_reads as P  # noqa: E402
import redesign as R  # noqa: E402

ME, HIM = 39445, 38660
AXES = {"boldness": 7, "greed": -3}


def _him(**more):
    return {"id": HIM, "name": "Tadg", "gold": 113.5, "traits": [{"name": "wrathful"}], "personality": dict(AXES),
            "stress": 58, "health": 2.88, "income_breakdown": {"total_monthly": 4.9}, "a_field_added_later": 1, **more}


def routes():
    """Every read route the server offers, from its own listing."""
    tools = {t.name: t.inputSchema.get("properties", {}) for t in asyncio.run(M.mcp.list_tools())}
    out = [("query", {"domain": d}) for d in tools["query"]["domain"]["enum"] if d]
    out += [("inspect", {"subject": s}) for s in tools["inspect"]["subject"]["enum"] if s]
    out += [("discover", {"what": w}) for w in tools["discover"]["what"]["enum"] if w]
    out += [("do", {"action_class": "mercenaries"})]
    out += [(t, {}) for t in ("observe", "plan_war", "succession_plan", "cbs")]
    return tools, out


def test_every_tool_that_names_a_ruler_is_gated_or_is_a_write():
    """A tool added with a character argument must be listed in VIEW_ARGS or be a known write."""
    tools, _ = routes()
    writes = set(P.ACT_ARGS) | {"session"}               # session takes a ruler; the rest act as one
    named = {t for t, p in tools.items() if {"character_id", "actor_id"} & set(p)}
    assert named - writes == set(P.VIEW_ARGS)
    for t in P.VIEW_ARGS:
        assert set(P.VIEW_ARGS[t]) == {"character_id", "actor_id"} & set(tools[t]), t


def test_the_listed_routes_exist_and_no_route_is_listed_twice():
    _, rs = routes()
    have = {P._routes(t, a)[0] for t, a in rs}
    assert set(P.TRACED) | P.UNTRACED <= have, (set(P.TRACED) | P.UNTRACED) - have
    assert not set(P.TRACED) & P.UNTRACED


@pytest.mark.parametrize("tool, args", routes()[1], ids=lambda v: v if isinstance(v, str) else "-".join(v.values()))
def test_a_route_not_listed_is_the_seats_own_only(tool, args):
    for k in P.VIEW_ARGS[tool]:
        shut = P.refused_routes(tool, {**args, k: HIM}, [ME])
        r = P._routes(tool, args)[0]
        assert bool(shut) is (r not in P.TRACED and r not in P.UNTRACED)
        assert P.refused_routes(tool, {**args, k: ME}, [ME]) == []       # control: the seat's own ruler
        assert P.refused_routes(tool, {**args, k: 0}, [ME]) == []


def test_a_route_added_later_is_shut():
    assert P.refused_routes("query", {"domain": "secrets_of", "character_id": HIM}, [ME]) == ["query:secrets_of"]
    assert P.refused_routes("query", {"domains": ["claims", "armies"], "character_id": HIM}, [ME]) == ["query:armies"]


@pytest.mark.parametrize("domain", ["factions", "faction_threat", "armies", "levy_readiness", "lifestyle",
                                    "council", "law_options", "vassal_loyalty"])
def test_the_reads_not_yet_traced_are_shut(domain):
    assert P.refused_routes("query", {"domain": domain, "character_id": HIM}, [ME])


class _State:
    pass


def _server(monkeypatch, reply):
    """call_tool with the tool's body replaced by `reply`: what the gate does before and after it."""
    ran = []

    async def body(name, arguments, context=None, convert_result=False):
        ran.append(name)
        return json.loads(json.dumps(reply))

    async def ids(gw):
        return [ME]
    monkeypatch.setattr(M.mcp._tool_manager, "call_tool", body)
    monkeypatch.setattr(R, "seat_ruler_ids", ids)
    monkeypatch.setattr(M, "_get_gateway", lambda: None)
    monkeypatch.setattr(M, "_get_state", lambda: None)
    monkeypatch.setattr(M, "_state_game", lambda s: {})
    monkeypatch.setattr(M, "_state_health", lambda s: "ok")
    monkeypatch.setattr(M.mcp, "get_context", lambda: None)
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)

    def call(tool, args):
        got = asyncio.run(M.mcp.call_tool(tool, args))
        text = got[0][0].text if isinstance(got, tuple) else got[0].text
        return json.loads(text)
    return call, ran


LEAKS = ("personality", "stress", "health", "income_breakdown", "boldness", "a_field_added_later")


def _keys(v):
    if isinstance(v, dict):
        return set(v) | {k for x in v.values() for k in _keys(x)}
    return {k for x in v for k in _keys(x)} if isinstance(v, list) else set()


@pytest.mark.parametrize("tool, args", [("query", {"domain": "character"}), ("inspect", {"subject": "character"})])
def test_a_character_read_of_another_ruler_carries_the_listed_fields_only(monkeypatch, tool, args):
    call, ran = _server(monkeypatch, {"ok": True, "tool": tool, "result": _him()})
    r = call(tool, {**args, "character_id": HIM})
    assert ran == [tool] and not _keys(r["result"]) & set(LEAKS)
    assert r["result"]["gold"] == 114 and r["result"]["traits"][0]["name"] == "wrathful"
    assert {"personality", "stress", "a_field_added_later"} <= set(r["result"]["hidden_from_player"])


def test_control_the_seats_own_ruler_reads_whole(monkeypatch):
    call, _ = _server(monkeypatch, {"ok": True, "tool": "query", "result": _him(id=ME)})
    got = _keys(call("query", {"domain": "character"})["result"])
    assert set(LEAKS) - {"health"} <= got and "health_in_words" in got and "health" not in got


@pytest.mark.parametrize("tool, args", routes()[1], ids=lambda v: v if isinstance(v, str) else "-".join(v.values()))
def test_every_read_drops_another_rulers_numbers_wherever_they_sit(monkeypatch, tool, args):
    """Whatever a tool composes, asked with no character named: a nested row about another ruler loses the numbers."""
    row = _him()
    call, _ = _server(monkeypatch, {"ok": True, "tool": tool, "result": {"a": {"rows": [row]}, "mine": {**row, "id": ME}}})
    a = dict(args, **({"target_id": HIM} if tool == "cbs" else {}))
    r = call(tool, a)
    inner = json.loads(json.dumps(r)).get("result") or {}
    if "a" in inner:                      # a reply cut to size keeps its own shape elsewhere (reply_fit)
        assert not _keys(inner["a"]) & (set(LEAKS) - {"a_field_added_later"})
        assert "personality" in inner["mine"]


def test_a_shut_route_runs_nothing_and_says_why(monkeypatch):
    call, ran = _server(monkeypatch, {"ok": True, "result": {}})
    r = call("cbs", {"target_id": 5, "character_id": HIM})
    assert ran == [] and r["ok"] is False and r["blocked"]["gate"] == "not_visible_to_player"
    assert call("cbs", {"target_id": 5, "character_id": ME})["ok"] is True and ran == ["cbs"]    # control


def _start(owner):
    """A scheme-start row as the bridge writes it (scheme_init_hook.cpp): no secret or exposed flag."""
    return {"kind": "scheme", "scheme_id": 1, "owner_id": owner, "scheme_type": "murder", "target_ref": ME,
            "secrecy": 80, "tick": 5}


def test_another_characters_scheme_start_is_dropped_from_every_feed_and_leaves_no_trace():
    """A plot nobody exposed is not told by a count either: the reply is the one it would be had he begun none."""
    def env(*owners):
        rows = [_start(o) for o in owners]
        return {"ok": True, "result": {"scheme_inits": rows, "count": len(rows),
                                       "since": {"mine": [r for r in rows if r["owner_id"] == HIM]}}}
    got = P.scrub("observe", {}, env(HIM, ME), [ME])
    assert got == P.scrub("observe", {}, env(ME), [ME])
    assert [x["owner_id"] for x in got["result"]["scheme_inits"]] == [ME] and got["result"]["count"] == 1
    assert "hidden" not in json.dumps(got)
    # a total that is not the list's length cannot be put right, and leaves
    assert "total" not in P.scrub("query", {}, {"result": {"rows": [_start(HIM)], "total": 9}}, [ME])["result"]
    whole = {"result": {"rows": [_start(ME)], "total": 9}}
    assert P.scrub("query", {}, whole, [ME]) == whole                                            # control


@pytest.mark.parametrize("spelt", [float(HIM), f"{HIM}.0", f"+{HIM}", f" {HIM} ", "38_660", HIM - 2 ** 32, HIM + 2 ** 24])
def test_another_ruler_is_another_ruler_however_his_id_is_spelt(monkeypatch, spelt):
    """The tool's schema turns these into his id; the gate judges what the tool will receive."""
    call, ran = _server(monkeypatch, {"ok": True, "tool": "query", "result": _him()})
    r = call("query", {"domain": "factions", "character_id": spelt})
    assert ran == [] and r["ok"] is False, r
    r = call("query", {"domain": "character", "character_id": spelt})
    assert "a_field_added_later" not in _keys(r.get("result") or {}), r


@pytest.mark.parametrize("spelt", [ME, float(ME), f"{ME}.0", f"+{ME}", 0, None])
def test_control_the_seats_own_ruler_answers_however_his_id_is_spelt(monkeypatch, spelt):
    call, ran = _server(monkeypatch, {"ok": True, "tool": "query", "result": {}})
    r = call("query", {"domain": "factions", **({} if spelt is None else {"character_id": spelt})})
    assert ran == ["query"] and (r.get("blocked") or {}).get("gate") != "not_visible_to_player", r


def test_the_feed_row_is_recognised_by_the_keys_the_bridge_writes():
    src = open(os.path.join(os.path.dirname(__file__), "../../bridge/src/scheme_init_hook.cpp"), encoding="utf-8").read()
    for k in ("owner_id", "scheme_type"):
        assert f'r.key("{k}")' in src
    assert 'r.key("is_secret")' not in src       # if the feed learns it, the drop rule must be read again
    src = open(os.path.join(os.path.dirname(__file__), "../../bridge/src/council_task_hook.cpp"), encoding="utf-8").read()
    assert 'r.key("task_type_ref")' in src and 'r.key("ruler_id")' in src


def test_no_bound_ruler_is_the_restrictive_answer():
    assert P.refused_routes("cbs", {"character_id": HIM}, []) == ["cbs"]
    assert "personality" not in P.scrub("query", {"domain": "character", "character_id": HIM},
                                        {"result": _him()}, [])["result"]


def test_a_harnesss_own_read_passes_whole_and_is_never_the_seats(monkeypatch):
    call, ran = _server(monkeypatch, {"ok": True, "tool": "query", "result": _him()})
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: True)
    assert "personality" in call("query", {"domain": "character", "character_id": HIM})["result"]
    assert call("cbs", {"target_id": 5, "character_id": HIM})["ok"] is True and ran == ["query", "cbs"]


def test_an_unread_ruler_list_is_said_as_that():
    assert "did not read" in P.refusal_text(["cbs"], False) and "did not read" not in P.refusal_text(["cbs"])


def test_a_replys_own_not_shown_count_is_left_as_it_is():
    """Listings already say `not_shown`: how many rows a cap left out."""
    env = {"result": {**_him(), "not_shown": 12}}
    r = P.scrub("inspect", {"subject": "character", "character_id": HIM}, env, [ME])["result"]
    assert "personality" in r["hidden_from_player"] and r.get("not_shown", 12) == 12
    r = P.scrub("cbs", {}, {"result": {"rows": [_him()], "not_shown": 12}}, [ME])["result"]
    assert r["not_shown"] == 12 and "stress" in r["rows"][0]["hidden_from_player"]


@pytest.mark.parametrize("axes, words", [
    ({"honor": 100, "greed": -50}, "somewhat generous, very honorable"),
    ({"honor": 24, "greed": -24}, "balanced"), ({"honor": 25}, "somewhat honorable"), ({"zeal": -75}, "very cynical"),
    ({"honor": 30, "greed": 40, "zeal": 90}, "somewhat greedy, very zealous"),      # two at most, no order said
    ({"energy": 90, "sociability": 90}, "balanced")])                               # the game has no words for these
def test_a_personality_is_given_in_the_games_words(axes, words):
    r = P.scrub("query", {"domain": "character", "character_id": HIM}, {"result": _him(personality=axes)}, [ME])["result"]
    assert r["personality_in_words"] == words and "personality" not in r


@pytest.mark.parametrize("health, word", [(-0.1, "Dying"), (0.5, "Near death"), (2.88, "Poor"), (3.3, "Fine"),
                                          (5.5, "Good"), (7.5, "Excellent"),
                                          (3.0, "Poor"), (5.0, "Fine")])                      # a level belongs to the word below it
def test_health_is_given_in_the_games_word(health, word):
    r = P.scrub("query", {"domain": "character", "character_id": HIM}, {"result": _him(health=health)}, [ME])["result"]
    assert r["health_in_words"] == word and "health" not in r


def test_no_words_for_a_player_for_the_dead_or_for_a_number_that_did_not_read():
    assert "personality_in_words" not in P.in_words(_him(is_ai=False))
    assert P.in_words({"id": HIM, "health": 3.0, "alive": False}) == {}
    assert P.in_words({"id": HIM, "health": None}) == {}
    own = P.scrub("query", {"domain": "character"}, {"result": _him(id=ME)}, [ME])["result"]
    assert "personality_in_words" not in own                                         # control: his numbers stand


def test_the_words_and_cut_offs_are_the_game_files():
    import re
    from test_ally_join_and_loss_price import game_file
    t = game_file("localization/english/ai_personality_l_english.yml")
    got = dict(re.findall(r'^ ([a-z_]+)_explanation:\d* ".*?#Bold ([^#]*)#!', t, re.M))
    assert got == {f"{k}{s}{n}": f"{'very' if s else 'somewhat'} {P.PERSONALITY_WORDS[k][bool(n)]}"
                   for k in P.PERSONALITY_WORDS for s in ("", "_strong") for n in ("", "_neg")}
    d = game_file("common/defines/00_defines.txt")
    assert re.search(r"MINIMUM_VALUE_FOR_PERSONALITY_DESCRIPTION = (\d+)", d)[1] == str(P.WORD_MIN)
    assert re.search(r"STRONG_VALUE_FOR_PERSONALITY_DESCRIPTION = (\d+)", d)[1] == str(P.WORD_STRONG)
    vals = re.search(r"HEALTH_STATE_LEVELS_VALUES = \{([^}]*)\}", d)[1].split()
    assert [float(v) for v in vals] == [lim for lim, _ in P.HEALTH_WORDS]
    names = re.findall(r'"HEALTH_(\w+)"', re.search(r"HEALTH_STATE_LEVELS_TEXTS = \{([^}]*)\}", d)[1])
    assert [n.replace("_", " ").capitalize() for n in names] == [w for _, w in P.HEALTH_WORDS] + [P.HEALTH_TOP]


#: How a model might write another ruler's id: every one either is his id to the tool or never reaches it.
SPELLINGS = [float(HIM), f"{HIM}", f"{HIM}.0", f"+{HIM}", f" {HIM} ", f"000{HIM}", "38_660", f"{HIM}\n", "3.866e4",
             str(HIM - 2 ** 32), HIM - 2 ** 32, HIM + 2 ** 24, [HIM], [str(HIM)], {"id": HIM}, f"[{HIM}]",
             json.dumps({"id": HIM}), "Tadg", "character:38660", True, "true", "0x9704", "\u0663\u0668\u0666\u0666\u0660"]
SHUT = {"query": {"domain": "factions"}, "inspect": {"subject": "council"}, "discover": {"what": "valid_cbs"}, "observe": {},
        "plan_war": {}, "succession_plan": {}, "cbs": {"target_id": 5}, "do": {"action_class": "mercenaries"}}


def test_the_spellings_are_tried_on_every_gated_tool():
    assert set(SHUT) == set(P.VIEW_ARGS)


@pytest.mark.parametrize("tool", sorted(P.VIEW_ARGS))
@pytest.mark.parametrize("spelt", SPELLINGS, ids=repr)
def test_no_spelling_of_his_id_runs_a_shut_read(monkeypatch, tool, spelt):
    call, ran = _server(monkeypatch, {"ok": True, "tool": tool, "result": _him()})
    for k in P.VIEW_ARGS[tool]:
        r = call(tool, {**SHUT[tool], k: spelt})
        assert ran == [] and r["ok"] is False, (k, r)
        assert r["blocked"]["gate"] in ("not_visible_to_player", "invalid_argument"), r["blocked"]


@pytest.mark.parametrize("tool", sorted(P.VIEW_ARGS))
def test_control_the_same_reads_run_about_the_seats_own_ruler(monkeypatch, tool):
    for k in P.VIEW_ARGS[tool]:
        call, ran = _server(monkeypatch, {"ok": True, "tool": tool, "result": {}})
        call(tool, {**SHUT[tool], k: str(ME)})
        assert ran == [tool], k


ACTS = [("set_phase", {}), ("set_phase", {"overrides": {"boldness": 5}}), ("steer", {}), ("pass_turn", {"reason": "x"}),
        ("declare_war", {"target_id": 5}), ("do", {"intent": "gold_reserve"}), ("do", {"intent": "men_at_arms", "args": {"check": True}}),
        ("do", {"intent": "event_rule", "args": {"op": "list"}})]


@pytest.mark.parametrize("tool, args", ACTS, ids=lambda v: v if isinstance(v, str) else json.dumps(v))
def test_no_tool_acts_as_or_answers_about_a_ruler_the_seat_does_not_hold(monkeypatch, tool, args):
    """A write reads before the bridge refuses it (a price, a budget, the personality): it runs nothing for another."""
    call, ran = _server(monkeypatch, {"ok": True, "tool": tool, "result": {}})
    for who in (HIM, f"{HIM}.0", HIM - 2 ** 32):
        r = call(tool, {**args, "character_id": who})
        assert ran == [] and r["ok"] is False, r
        assert r["blocked"]["gate"] in ("actor_not_claimed", "invalid_argument"), r["blocked"]
    call(tool, {**args, "character_id": ME})
    call(tool, args)
    assert ran == [tool, tool]                                                                   # control


def test_the_engines_copy_of_the_personality_is_dropped_too():
    env = {"result": {"id": HIM, "genome": {"engine": dict(AXES)}}}
    assert "engine" not in P.scrub("observe", {}, env, [ME])["result"]["genome"]


def _world(others):
    mine = [dict(_start(ME), tick=1, scheme_id=900)]
    task = {"tick": 1, "ruler_id": ME, "task_type_ref": 3}
    return {"query_scheme_inits": {"success": True, "current_tick": 9, "total_recorded": 1 + others,
                                   "scheme_inits": [dict(_start(HIM), tick=9 - i % 8, scheme_id=i) for i in range(others)] + mine},
            "query_council_tasks": {"success": True, "current_tick": 9,
                                    "assignments": [dict(task, ruler_id=HIM) for _ in range(others)] + [task]},
            "query_war_declarations": {"success": True, "current_tick": 9, "declarations": []}}


@pytest.mark.parametrize("domain", ["scheme_inits", "event_log", "council_tasks"])
@pytest.mark.parametrize("limit", [0, 1, 3, 100])
def test_a_feed_reply_is_the_same_whatever_others_began(monkeypatch, domain, limit):
    """The whole reply, counts, cuts and all, through the real tool: nothing in it moves with another's scheme."""
    def reply(others):
        world = _world(others)

        async def send(state, action, params, timeout=0):
            if action in world:
                w = json.loads(json.dumps(world[action]))
                key = next(k for k, v in w.items() if isinstance(v, list))
                n = int(params.get("limit") or 0)
                return {**w, key: w[key][:n if 0 < n <= 64 else 64]}
            return {"success": True, "id": ME} if action == "query_character" else {}

        async def ids(gw):
            return [ME]
        st = M.BridgeState()
        st.connected = True
        monkeypatch.setattr(M, "_send_raw", send)
        monkeypatch.setattr(R, "seat_ruler_ids", ids)
        monkeypatch.setattr(M, "_get_state", lambda: st)
        monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)
        gw = M.Gateway(st) if hasattr(M, "Gateway") else None
        if gw is not None:
            monkeypatch.setattr(M, "_get_gateway", lambda: gw)
        got = asyncio.run(M.mcp.call_tool("query", {"domain": domain, "limit": limit}))
        return json.loads(got[0][0].text if isinstance(got, tuple) else got[0].text)
    none, many = reply(0), reply(60)
    assert none["ok"] is True and (str(ME) in json.dumps(none)), none
    assert none == many


@pytest.mark.parametrize("health, gate", [("hung", None), ("ok", "not_visible_to_player")])
def test_with_no_bridge_a_write_says_so_and_with_one_unread_rulers_stay_the_restrictive_answer(monkeypatch, health, gate):
    call, ran = _server(monkeypatch, {"ok": False, "tool": "steer", "blocked": {"gate": "bridge_disconnected"}})

    async def none(gw):
        return []
    monkeypatch.setattr(R, "seat_ruler_ids", none)
    monkeypatch.setattr(M, "_get_gateway", lambda: type("Gw", (), {"health": health})())
    r = call("steer", {"character_id": ME})
    assert (ran, r["blocked"]["gate"]) == ((["steer"], "bridge_disconnected") if gate is None else ([], gate))
