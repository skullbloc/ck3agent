"""The bridge door (mcp_server._send_and_wait): every call any tool makes to the bridge passes it, one about a ruler
this session does not hold is not sent unless its action is listed, and what comes back has lost the hidden values."""
import ast
import asyncio
import glob
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import mcp_server as M  # noqa: E402
import parity_reads as P  # noqa: E402
import reply_fields as F  # noqa: E402
from tools import QUERY_DOMAIN_MAP  # noqa: E402

ME, HIM = 39445, 38660
AXES = {"boldness": 7, "greed": -3, "honor": 11}


@pytest.fixture
def bridge(monkeypatch):
    """A bridge that answers everything in full; `sent` is what reached it."""
    sent = []

    async def raw(state, action, params, timeout=0):
        sent.append((action, dict(params or {})))
        who = next(iter(P.subjects(action, params)), ME)
        if action == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        return {"success": True, "id": who, "character_id": who, "gold": 9.0, "personality": dict(AXES), "engine": dict(AXES),
                "stress": 58, "health": 2.9}
    monkeypatch.setattr(M, "_send_raw", raw)
    st = M.BridgeState()
    st.connected = True
    st._client = type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_get_state", lambda: st)
    return st, sent


def ask(st, action, params):
    return asyncio.run(M._send_and_wait(st, action, params))


def modules():
    for p in sorted(glob.glob(os.path.join(HERE, "*.py"))):
        if not os.path.basename(p).startswith("test_"):
            yield os.path.basename(p), ast.parse(open(p, encoding="utf-8").read())


#: the client itself, and the retired loop and the harness's client, which the server a seat calls never imports
TRANSPORT = {"bridge_client.py", "async_bridge_client.py", "harness_client.py", "endpoint.py", "agent.py"}
#: Names that are, or lead to, a way to the bridge: any mention of one outside the door is a way round it.
WAYS = {"_send_raw", "_client", "send_actions", "open_unix_connection", "create_connection", "BridgeClient", "AsyncBridgeClient",
        "HarnessClient", "call_many", "_WHOLE_READ", "socketpair", "AF_UNIX", "_held", "_held_rulers", "HARNESS_READS_ENV",
        "CK3_HARNESS_READS", "import_module", "__import__", "open_connection", "create_unix_connection", "bridge_client",
        "async_bridge_client", "harness_client", "OPEN_ACTIONS", "COMPOSED_ACTIONS"}


def ways_round(name, tree):
    """(module, the outermost function or <module>, name) for every mention of a way, however it is reached."""
    out = set()

    def visit(node, where):
        for n in ast.iter_child_nodes(node):
            w = where
            if where == "<module>" and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                w = n.name
            word = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else \
                n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None
            if word in WAYS:
                out.add((name, w, word))
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                mods = {a.name.split(".")[0] for a in n.names} | {(getattr(n, "module", None) or "").split(".")[0]}
                out.update((name, w, m) for m in mods & ({"socket"} | {t[:-3] for t in TRANSPORT} | WAYS))
            visit(n, w)
    visit(tree, "<module>")
    return out


def test_no_module_reaches_the_bridge_but_through_the_door():
    """A module that mentions the client, the raw send, the harness switch or a socket is listed here with its reason."""
    out = set()
    for name, tree in modules():
        if name not in TRANSPORT:
            out |= ways_round(name, tree)
    here = {name for name, _ in modules()}                       # a module this copy does not carry is not looked for
    due = {x for x in ALLOWED if x[0] in here}
    assert out == due, {"new": sorted(out - due), "gone": sorted(due - out)}


@pytest.mark.parametrize("src", [
    "async def f(st): await st._client.send({})", "from mcp_server import _send_raw as x\nasync def f(s): await x(s)",
    "f = lambda m, s: m._send_raw(s, 'a', {})", "import mcp_server as M\nM._send_raw", "from socket import socket",
    "def f(M): M._WHOLE_READ.set(True)", "def f(m): getattr(m, '_send_raw')", "import async_bridge_client as c",
    "import importlib\nimportlib.import_module('x')", "f = lambda a: a.open_connection('h', 1)", "import os\nos.environ['CK3_HARNESS_READS'] = '1'",
    "def f(s): s._held = (9e9, [5])", "import parity_reads as P\nP.OPEN_ACTIONS = P.OPEN_ACTIONS | {'x'}"])
def test_control_each_way_round_is_seen(src):
    assert ways_round("new.py", ast.parse(src)), src


#: Each place that may mention a way, and what for. A new one is added here with its reason or it fails.
_MAY = {
    ("mcp_server.py", "_send_and_wait"): "the door", ("mcp_server.py", "_victory_on_ai_terms"): "asks who it holds", ("mcp_server.py", "_standing_on_ai_terms"): "asks who it holds",
    ("mcp_server.py", "_with_thresholds"): "asks who it holds",
    ("mcp_server.py", "_lowborn_match"): "asks who it holds", ("mcp_server.py", "_ask"): "the door's own questions",
    ("mcp_server.py", "_held_rulers"): "the door's own reading of who is held",
    ("mcp_server.py", "_send_raw"): "the sender", ("mcp_server.py", "_settle_by_check"): "asks again for a call already sent",
    ("mcp_server.py", "call_tool"): "sets the harness switch from the request",
    ("mcp_server.py", "bridge_lifespan"): "opens the one client", ("mcp_server.py", "_try_reconnect"): "opens it again",
    ("mcp_server.py", "_bridge_listener"): "reads the replies", ("mcp_server.py", "_handshake_and_bind"): "the handshake",
    ("mcp_server.py", "_handshake_unusable"): "the handshake", ("mcp_server.py", "_prebind_when_active"): "waits for the session",
    ("mcp_server.py", "_resumed_primary_first"): "the session's id", ("mcp_server.py", "_release_on_exit_now"): "is it still there",
    ("mcp_server.py", "<module>"): "the switch and the state's field", ("redesign.py", "<module>"): "where the session id is kept",
    ("mcp_server.py", "_bench_read"): "the harness switch, read", ("mcp_server.py", "_forget_held"): "who is held, read again",
    ("mcp_server.py", "overview_payload"): "names a file", ("debug_log.py", "<module>"): "a logger's name",
    ("parity_reads.py", "<module>"): "the lists", ("parity_reads.py", "may_send"): "reads the lists",
    ("redesign.py", "_session_impl_branches"): "a local variable of that name",
    ("instance.py", "<module>"): "checks who owns the socket; sends nothing",
}
_WORDS = {
    "_send_and_wait": {"_WHOLE_READ", "_send_raw", "_held", "_held_rulers"},
    "_held_rulers": {"_send_raw", "_held"}, "_ask": {"_send_raw", "_held_rulers"}, "_victory_on_ai_terms": {"_held_rulers"}, "_standing_on_ai_terms": {"_held_rulers"}, "_lowborn_match": {"_held_rulers"}, "_with_thresholds": {"_held_rulers"}, "_bench_read": {"HARNESS_READS_ENV"}, "_forget_held": {"_held"},
    "overview_payload": {"bridge_client"}, "may_send": {"OPEN_ACTIONS", "COMPOSED_ACTIONS"},
    "_session_impl_branches": {"_held"}, "_send_raw": {"_client", "send_actions"},
    "_settle_by_check": {"_client", "send_actions"}, "call_tool": {"_WHOLE_READ"},
    "bridge_lifespan": {"AsyncBridgeClient", "_client", "async_bridge_client"},
    "_try_reconnect": {"AsyncBridgeClient", "_client", "async_bridge_client"}, "_handshake_and_bind": {"_client", "bridge_client"},
}
ALLOWED = {(m, f, w) for m, f in _MAY for w in _WORDS.get(f, {"_client"} if f != "<module>" else {
    "mcp_server.py": {"_WHOLE_READ", "_client", "bridge_client", "HARNESS_READS_ENV", "CK3_HARNESS_READS"},
    "debug_log.py": {"bridge_client"}, "parity_reads.py": {"OPEN_ACTIONS", "COMPOSED_ACTIONS"}, "redesign.py": {"_client"}, "instance.py": {"socket"}}[m])}


def test_the_open_actions_are_the_open_routes():
    routes = {r.split(":")[1] for r in set(P.TRACED) | P.UNTRACED if r.startswith("query:")} - {
        "event_log", "scheme_inits", "council_tasks"}                    # world feeds: no ruler is asked about
    want = {QUERY_DOMAIN_MAP[d][0] if d != "characters" else "search_characters" for d in routes}
    assert want == P.OPEN_ACTIONS, want ^ P.OPEN_ACTIONS


#: every bridge action the server's own source names beside a param dict
def named_actions():
    out = set()
    for name, tree in modules():
        if name in TRANSPORT:
            continue
        for n in ast.walk(tree):
            el = n.args if isinstance(n, ast.Call) else n.elts if isinstance(n, ast.Tuple) else []
            out |= {a.value for a, b in zip(el, el[1:]) if isinstance(a, ast.Constant) and isinstance(a.value, str)
                    and a.value.islower() and "_" in a.value and " " not in a.value and isinstance(b, (ast.Dict, ast.Lambda))}
    return sorted(out)


@pytest.mark.parametrize("key", ["character_id", "actor_id"])
def test_every_action_not_listed_is_not_sent_about_another_ruler(bridge, key):
    st, sent = bridge
    acts = named_actions() + ["an_action_added_later"]
    assert len(acts) > 100
    kept = [a for a in acts if a not in P.OPEN_ACTIONS and a not in P.COMPOSED_ACTIONS and a not in P.BINDING and a != "get_bridge_state"
            and not (a in P.ACTOR_UPON and key == "character_id")]     # there it is whom your ruler appoints
    assert {"get_ai_personality", "query_ai_budget", "query_council", "declare_war", "maa_recruit"} <= set(kept)
    for a in kept:
        sent.clear()
        r = ask(st, a, {key: HIM})
        assert r["error"] == "not_visible_to_player" and {x for x, _ in sent} <= {"get_bridge_state"}, a
        sent.clear()
        ask(st, a, {key: ME})
        assert a in {x for x, _ in sent}, a                                                      # control


@pytest.mark.parametrize("action", sorted(P.OPEN_ACTIONS | set(P.COMPOSED_ACTIONS)))
def test_what_comes_back_about_another_ruler_has_lost_the_hidden_values(bridge, action):
    st, _ = bridge
    him, me = ask(st, action, {"character_id": HIM}), ask(st, action, {"character_id": ME})
    may = F.allowed(action) if action in F.TABLE else {"gold", "personality", "stress"}
    assert him["success"] is True and ("gold" in him) is ("gold" in may) and not {"personality", "engine", "stress", "health"} & set(him), him
    assert ("personality" not in may or me["personality"] == AXES) and ("stress" not in may or me["stress"] == 58)      # control
    assert action != "query_character" or {"gold", "personality", "stress"} <= set(may)


@pytest.mark.parametrize("params", [{"actor_id": HIM}, {"character_ids": [ME, HIM]}, {"character_id": f"{HIM}.0"},
                                    {"character_id": HIM + 2 ** 24}, {"ruler_id": HIM}, {"owner": str(HIM)},
                                    {"character_ids": f"{ME},{HIM}"}, {"actor_id": ME, "character_id": HIM},
                                    {"character_id": "Tadg"}], ids=json.dumps)
def test_another_ruler_is_found_wherever_the_call_names_him(bridge, params):
    assert ask(bridge[0], "query_council", params)["error"] == "not_visible_to_player"


@pytest.mark.parametrize("action, params", [
    ("appoint_councillor", {"actor_id": ME, "character_id": HIM}),
    ("send_interaction", {"actor_id": ME, "target_id": HIM, "secondary_actor_id": HIM, "secondary_recipient_id": HIM}),
    ("set_controlled_character", {"character_id": HIM}), ("query_council", {}), ("query_council", {"character_id": 0}),
    ("declare_war", {"actor_id": ME, "target_id": HIM, "claimant_id": HIM})], ids=lambda v: v if isinstance(v, str) else "")
def test_control_the_other_party_of_a_call_is_not_its_subject(bridge, action, params):
    st, sent = bridge
    assert ask(st, action, params)["success"] is True and action in {a for a, _ in sent}


def test_a_ruler_taken_after_the_last_reading_is_held(bridge, monkeypatch):
    """Succession inside one tool call: the bridge moved the seat to the heir after the ids were read."""
    st, sent = bridge
    st._held = (M._time.monotonic(), [HIM])                 # the late ruler; a fresh reading gives ME
    assert ask(st, "query_council", {"character_id": ME})["success"] is True


def test_a_harness_own_read_passes_whole(bridge):
    st, _ = bridge

    async def go():
        M._WHOLE_READ.set(True)
        return await M._send_and_wait(st, "get_ai_personality", {"character_id": HIM})
    assert asyncio.run(go())["engine"] == AXES
    assert ask(st, "get_ai_personality", {"character_id": HIM})["error"] == "not_visible_to_player"


def _row(who, i):
    return {"owner_id": who, "ruler_id": who, "actor_id": who, "target_id": ME, "interaction": "murder", "n": i}


@pytest.mark.parametrize("action", sorted(P.WORLD_FEEDS))
@pytest.mark.parametrize("limit", [0, 1, 3, 100])
def test_a_world_feed_is_the_same_whatever_others_do(monkeypatch, bridge, action, limit):
    """Every list and count the bridge's handler writes, in both its shapes (council tasks: bound and unbound)."""
    st, _ = bridge
    keys, _whose, lim = P.WORLD_FEEDS[action]

    def answer(others):
        async def raw(state, act, params, timeout=0):
            if act == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
            n = (params.get(lim) if lim else 0) or 64
            rows = ([_row(HIM, i) for i in range(others)] + [_row(ME, 0)])[:n]
            return {"success": True, "count": len(rows), "pending_count": len(rows), "total_recorded": others + 1,
                    "seats": [{"position_name": "steward"}], **{k: rows for k in keys}}
        monkeypatch.setattr(M, "_send_raw", raw)
        return ask(st, action, {lim: limit} if lim else {})
    none, mine = answer(0), F.cut(action, _row(ME, 0))
    assert none == answer(5) == answer(60) and all(none[k] == [mine] for k in keys if k in F.allowed(action)) and mine, none
    assert none["count"] == 1 and none.get("seats", True) and "total_recorded" not in none


@pytest.mark.parametrize("action", sorted(P.WORLD_FEEDS))
@pytest.mark.parametrize("before", [0, 31, 32, 60])
def test_a_limit_keeps_the_newest_of_the_seats_rows(action, before):
    """The last order's row stays however many the seat sent before it; only the finished orders come oldest first."""
    keys, whose, _ = P.WORLD_FEEDS[action]
    for k in keys:
        rows = [{whose: ME, "n": i} for i in range(before + 1)]
        last = (action, k) in P.NEWEST_LAST
        got = [r["n"] for r in P.own_feed(action, {k: rows if last else rows[::-1]}, [ME], 32)[k]]
        assert before in got and len(got) == min(32, before + 1)
    src = open(os.path.join(HERE, "../../bridge/src/intent_queue.cpp"), encoding="utf-8").read()
    body = src[src.index("IntentQueue::completed_snapshot"):][:400]
    assert "completed_.end() - static_cast<ptrdiff_t>(n)" in body       # oldest first, the newest n


def test_the_feeds_lists_are_the_ones_the_bridge_writes():
    src = "".join(open(os.path.join(HERE, "../../bridge/src", f), encoding="utf-8").read()
                  for f in ("scheme_init_hook.cpp", "council_task_hook.cpp", "action_handlers.cpp"))
    for keys, whose, lim in P.WORLD_FEEDS.values():
        assert f'"{whose}"' in src and (lim is None or f'"{lim}"' in src) and any(f'"{k}"' in src for k in keys)


@pytest.mark.parametrize("tool, args", [("do", {"intent": "gold_reserve"}), ("set_phase", {}), ("steer", {}),
                                        ("do", {"intent": "event_rule", "args": {"op": "list"}}), ("pass_turn", {"reason": "x"}),
                                        ("query", {"domain": "factions"}), ("observe", {})], ids=json.dumps)
def test_a_dropped_connection_opens_nothing(monkeypatch, bridge, tool, args):
    """The bridge was down when the call came and is back by the time the tool asks."""
    st, sent = bridge
    st.connected = False

    async def again(state):
        state.connected = True
    monkeypatch.setattr(M, "_try_reconnect", again)
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)
    monkeypatch.setattr(M, "_get_gateway", lambda: M.BridgeGateway(st))
    got = asyncio.run(M.mcp.call_tool(tool, {**args, "character_id": HIM}))
    r = json.loads(got[0][0].text if isinstance(got, tuple) else got[0].text)
    assert r["ok"] is False and r["blocked"]["gate"] in ("actor_not_claimed", "not_visible_to_player"), r
    assert {a for a, p in sent if P.subjects(a, p) == [HIM]} == set()
    st.connected = False
    monkeypatch.setattr(M, "_try_reconnect", _never)
    r = json.loads(_text(asyncio.run(M.mcp.call_tool(tool, {**args, "character_id": ME}))))
    assert r["ok"] is (tool == "pass_turn")               # no bridge at all: nothing answers but the turn passed


async def _never(state):
    return None


def _text(got):
    return got[0][0].text if isinstance(got, tuple) else got[0].text


@pytest.mark.parametrize("action, key, row", [
    ("query_incoming_schemes", "incoming_schemes",
     {"scheme_id": 1, "schemer_id": HIM, "type": "murder", "is_secret": True, "exposed": False, "dangerous": True}),
    ("query_hooks", "hooks", {"other_id": 777, "is_strong": True})])
def test_an_unexposed_plot_or_a_hook_on_another_leaves_the_door_without_a_trace(monkeypatch, bridge, action, key, row):
    st, _ = bridge
    who = ME if action == "query_incoming_schemes" else HIM

    def answer(rows):
        async def raw(state, act, params, timeout=0):
            if act == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
            return {"success": True, "character_id": who, key: rows, "count": len(rows), "total_schemes": 40 + len(rows),
                    "dangerous_count": sum(1 for r in rows if r.get("dangerous"))}
        monkeypatch.setattr(M, "_send_raw", raw)
        return ask(st, action, {"character_id": who})
    shown = {**row, "exposed": True} if action != "query_hooks" else {**row, "other_id": ME}
    seen = {k: v for k, v in shown.items() if k != "schemer_id"}      # found out, its owner is still not named
    assert {**answer([row]), "total_schemes": 0} == {**answer([]), "total_schemes": 0}
    assert "total_schemes" not in answer([row]) or action == "query_hooks"
    assert answer([row, shown])[key] == [seen]                                                   # control


def test_a_ruler_the_session_let_go_is_another_ruler_at_once(monkeypatch, bridge):
    st, _ = bridge
    held = [ME]

    async def raw(state, action, params, timeout=0):
        if action == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": held[0]}]}
        return {"success": True}
    monkeypatch.setattr(M, "_send_raw", raw)

    async def go():
        first = await M._send_and_wait(st, "query_council", {"character_id": ME})
        held[0] = HIM
        await M._send_and_wait(st, "set_controlled_character", {"character_id": HIM})
        return first, await M._send_and_wait(st, "query_council", {"character_id": ME}), \
            await M._send_and_wait(st, "query_council", {"character_id": HIM})
    first, late, now = asyncio.run(go())
    assert first["success"] is True and late["error"] == "not_visible_to_player" and now["success"] is True


def test_every_id_the_bridge_reads_is_a_subject_unless_listed():
    """From the bridge's own source: a param ending in _id that no list names is a subject, so nothing is missed."""
    import re
    src = "".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(HERE, "../../bridge/src/*.cpp")))
    keys = set(re.findall(r'json_(?:get|has)\w*\(\s*\w+,\s*"(\w*(?:_id|_ids|_id_a|_id_b))"', src))
    assert len(keys) > 25, keys
    loose = {k for k in keys if not P.subjects("query_x", {k: HIM})}
    assert loose == loose & (P.OTHER_PARTY | P.NO_CHARACTER), loose
    assert {"attacker_id", "char_id", "liege_id", "holder_id", "heir_id", "id"} <= {
        k for k in keys | {"liege_id", "holder_id", "heir_id", "id"} if P.subjects("query_x", {k: HIM})}


def test_every_other_party_is_named_where_the_answer_is_about_the_seat(bridge):
    st, _ = bridge
    assert ask(st, "query_cbs_for_target", {"attacker_id": HIM, "target_id": ME})["error"] == "not_visible_to_player"
    assert ask(st, "query_cbs_for_target", {"attacker_id": ME, "target_id": HIM})["success"] is True      # control
    assert ask(st, "script_action", {"params": {"character_id": HIM}})["error"] == "not_visible_to_player"


@pytest.mark.parametrize("action, field", [("query_realm", "income"), ("query_claims", "declarable")])
def test_an_actions_own_hidden_fields_leave_only_the_rows_of_others(monkeypatch, bridge, action, field):
    listing = {"query_realm": "realms", "query_claims": "claims"}[action]

    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {listing: [{"character_id": w, field: 1, "name": 2} for w in (ME, HIM)], field: 1, "name": 2}
    monkeypatch.setattr(M, "_send_raw", raw)
    him, me = ask(bridge[0], action, {"character_id": HIM}), ask(bridge[0], action, {"character_id": ME})
    assert field not in him and him["name"] == 2 and [field in r for r in him[listing]] == [True, False]
    assert me[field] == 1


@pytest.mark.parametrize("switch, whole", [(None, False), ("1", True), ("0", False)])
def test_the_harness_key_opens_nothing_on_a_server_no_harness_started(monkeypatch, switch, whole):
    monkeypatch.delenv(M.HARNESS_READS_ENV, raising=False)
    if switch is not None:
        monkeypatch.setenv(M.HARNESS_READS_ENV, switch)
    meta = type("Meta", (), {"model_extra": {M.BENCH_READ_META: True}})()
    ctx = type("C", (), {"request_context": type("R", (), {"meta": meta})()})()
    monkeypatch.setattr(M.mcp, "get_context", lambda: ctx)
    assert M.mcp._bench_read() is whole


@pytest.mark.parametrize("n", [0, 3])
def test_an_ended_or_unread_scheme_leaves_no_count(monkeypatch, bridge, n):
    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"success": True, "incoming_schemes": [], "count": 0, "invalidated": n, "unreadable": n, "a_count_added_later": n}
    monkeypatch.setattr(M, "_send_raw", raw)
    got = ask(bridge[0], "query_incoming_schemes", {"character_id": ME})
    assert {k: v for k, v in got.items() if k != "parity_note"} == {"success": True, "incoming_schemes": [], "count": 0,
                                                                   "dangerous_count": 0} or "dangerous_count" not in got
    assert not {"invalidated", "unreadable", "a_count_added_later"} & set(got)


def test_anothers_found_out_scheme_shows_the_games_own_fields_only(monkeypatch, bridge):
    row = {"scheme_id": 1, "type": "murder", "is_secret": True, "exposed": True, "secrecy": 40}

    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"incoming_schemes": [{**row, "schemer_id": HIM, "breaches": 2, "progress": 9, "a_field_added_later": 1}], "count": 1}
    monkeypatch.setattr(M, "_send_raw", raw)
    assert ask(bridge[0], "query_incoming_schemes", {"character_id": ME})["incoming_schemes"] == [row]


def test_each_tool_call_reads_again_who_is_held(monkeypatch, bridge):
    """A ruler lost between two calls less than HELD_TTL_S apart: the second call's reads are not made for him."""
    st, _ = bridge
    st._held = (M._time.monotonic(), [HIM])
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)
    seen = []

    async def body(name, arguments, context=None, convert_result=False):
        seen.append(await M._send_and_wait(st, "query_council", {"character_id": HIM}))
        return {"ok": True}
    monkeypatch.setattr(M.mcp._tool_manager, "call_tool", body)
    asyncio.run(M.mcp.call_tool("observe", {}))
    assert seen[0].get("error") == "not_visible_to_player"


def test_a_neighbours_innovations_are_asked_by_his_culture(monkeypatch):
    """threats: the call is about a culture, so the door lets it by; with his id beside it, it would not."""
    import threats
    asked = []

    class Gw:
        async def read(self, action, params):
            asked.append((action, params))
            return {"innovations": []}
    out = asyncio.run(threats._vassalization(Gw(), {"id": HIM, "culture_id": 7, "ruler_tier": 3}, 2, 3))
    assert asked and not any(P.subjects(a, p) for a, p in asked) and "unread" not in out, (asked, out)


SCHEME = {"scheme_id": 1, "schemer_id": HIM, "type": "murder", "is_secret": True, "exposed": True}


@pytest.mark.parametrize("who", [ME, HIM])
def test_a_found_out_schemes_agents_are_never_named(monkeypatch, bridge, who):
    """The game lists the discovered agents; the bridge writes all of them. The reply is one whatever agents it has."""
    got = []
    for agents in ([], [{"id": 77, "name": "A Courtier", "contribution": 12}]):
        async def raw(state, act, params, timeout=0):
            if act == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
            return {"incoming_schemes": [{**SCHEME, "agents": agents}], "count": 1}
        monkeypatch.setattr(M, "_send_raw", raw)
        got.append(ask(bridge[0], "query_incoming_schemes", {"character_id": who}))
    assert got[0] == got[1] and got[0]["incoming_schemes"] == (
        [{k: v for k, v in SCHEME.items() if k != "schemer_id"}] if who == ME else []) and ("agents" in got[0]["parity_note"]) is (who == ME)


def test_the_seats_own_scheme_keeps_its_agents(monkeypatch, bridge):
    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"schemes": [{"scheme_id": 1, "owner_id": ME, "agents": [{"character_id": 77}]}], "count": 1}
    monkeypatch.setattr(M, "_send_raw", raw)
    assert ask(bridge[0], "query_schemes", {"character_id": ME})["schemes"][0]["agents"] == [{"character_id": 77}]


def test_a_scheme_read_the_bridge_could_not_finish_is_not_told_apart_from_a_whole_one(monkeypatch, bridge):
    for extra in ({"degraded": True, "fault_count": 3}, {"unreadable": 2, "invalidated": 1}):
        async def raw(state, act, params, timeout=0):
            if act == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
            return {"incoming_schemes": [], "count": 0, "status": "ok", **extra}
        monkeypatch.setattr(M, "_send_raw", raw)
        got = ask(bridge[0], "query_incoming_schemes", {"character_id": ME})
        assert "read_incomplete" not in got and not set(extra) & set(got) and "no proof of safety" in got["parity_note"], got


def test_the_bridges_own_bookkeeping_leaves_every_reply(monkeypatch, bridge):
    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"status": "queued", "pending_count": 5, "hooks": [{"other_id": HIM, "backing_secret_ref": 9}]}
    monkeypatch.setattr(M, "_send_raw", raw)
    assert ask(bridge[0], "declare_war", {"character_id": ME}) == {"status": "queued", "hooks": [{"other_id": HIM}]}


def test_a_batch_read_of_the_seats_own_grounds_against_others_is_sent(bridge):
    st, _ = bridge
    assert ask(st, "query_cbs_for_targets", {"attacker_id": ME, "target_ids": [HIM, 7]})["success"] is True
    assert ask(st, "query_cbs_for_targets", {"attacker_id": HIM, "target_ids": [ME]})["error"] == "not_visible_to_player"


WHOM = {"designated_heir_id": 5, "designated_heir_name": "Someone", "designated_heir_name_key": "Some_one"}


@pytest.mark.parametrize("action", ["query_succession", "query_character"])
def test_whom_another_ruler_designated_is_not_shown(monkeypatch, bridge, action):
    async def raw(state, act, params, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"success": True, "character_id": params["character_id"], "primary_heir_id": 6, **WHOM}
    monkeypatch.setattr(M, "_send_raw", raw)
    me, him = (ask(bridge[0], action, {"character_id": w}) for w in (ME, HIM))
    assert set(WHOM) & F.allowed(action) <= set(me) and "designated_heir_id" in me and not set(WHOM) & set(him) and him.get("primary_heir_id") == (6 if "primary_heir_id" in F.allowed(action) else None)      # the heir he has stays


@pytest.mark.parametrize("params", [{"title_id": 5}, {"title_id": 5, "character_id": HIM}])
@pytest.mark.parametrize("action", ["query_title_succession", "query_title_hierarchy"])
def test_a_read_by_title_does_not_say_whom_the_holder_designated(monkeypatch, bridge, action, params):
    async def raw(state, act, p, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"success": True, "title_id": 5, "current_holder_id": HIM, "primary_heir_id": 6, "heirs": [dict(WHOM)], **WHOM}
    monkeypatch.setattr(M, "_send_raw", raw)
    whole = {"success": True, "title_id": 5, "current_holder_id": HIM, "primary_heir_id": 6, "heirs": [{}]}
    got = ask(bridge[0], action, params)
    got.pop("line_note", None)
    assert got == {k: v for k, v in whole.items() if k in F.allowed(action)}


def _cpp():
    return "".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(HERE, "../../bridge/src/*.cpp")))


def test_a_hidden_value_is_hidden_under_every_name_the_bridge_writes_it_by():
    """From the C++: every key written from the press chance, from a designated heir, or that says whether a claim can
    be pressed. A second name for one of them fails here until it is listed."""
    import re
    src = _cpp()
    pairs = re.findall(r'r\.key\("(\w+)"\);\s*r\.value_\w+\(([^;]*)\);', src)
    assert len(pairs) > 1000
    chance = {k for k, v in pairs if re.search(r"\bchance_pct\b", v)}
    assert chance == set(P.NEVER_SHOWN), chance
    whom = {k for m in re.findall(r'key\("(\w+)"\)|emit_\w+\(r, "(\w+)"(?:, "(\w+)")?', src) for k in m if "designated" in k}
    assert whom == set(P.DESIGNATED), whom
    verdict = {k for k in re.findall(r'key\("(\w*backable\w*)"\)', src)}
    assert verdict == set(P.HIDDEN_WHEN_ASKED["query_title_claimants"]), verdict


@pytest.mark.parametrize("params", [{"title_id": 5}, {"title_id": 5, "character_id": ME}, {"title_id": 5, "character_id": HIM}])
def test_a_titles_succession_never_says_whom_its_holder_designated(monkeypatch, bridge, params):
    """Asked with the seat's own id beside another ruler's title, the call is about that title's holder all the same."""
    async def raw(state, act, p, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"success": True, "title_id": 5, "current_holder_id": HIM, "character_id": ME, "primary_heir_id": 6, **WHOM}
    monkeypatch.setattr(M, "_send_raw", raw)
    got = ask(bridge[0], "query_title_succession", params)
    assert not set(WHOM) & set(got) and got["primary_heir_id"] == 6


@pytest.mark.parametrize("asker, kept", [(ME, True), (HIM, False)])
def test_whether_another_ruler_could_press_a_claim_is_not_said(monkeypatch, bridge, asker, kept):
    row = {"backable_by_attacker": False, "not_backable_reason": "claim_not_pressed", "pressed": False}

    async def raw(state, act, p, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"success": True, "claimants": [{"character_id": w, **row} for w in (ME, HIM)]}
    monkeypatch.setattr(M, "_send_raw", raw)
    for key in ("character_id", "actor_id"):
        rows = ask(bridge[0], "query_title_claimants", {"title_id": 5, key: asker})["claimants"]
        assert [("backable_by_attacker" in r, "not_backable_reason" in r, "pressed" in r) for r in rows] == [(kept, kept, True)] * 2


def test_the_press_chance_leaves_a_reply_about_the_seats_own_realm(monkeypatch, bridge):
    async def raw(state, act, p, timeout=0):
        if act == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME}]}
        return {"factions": [{"faction_id": 1, "discontent": 100.0, "ultimatum": "ai_may_press", "ultimatum_progress_pct": 37.0, "ai_press_chance_pct": 37.0}]}
    monkeypatch.setattr(M, "_send_raw", raw)
    row = ask(bridge[0], "query_faction_threat", {"character_id": ME})["factions"][0]
    assert "37.0" not in str(row) and row["ultimatum"] == "ai_may_press"
