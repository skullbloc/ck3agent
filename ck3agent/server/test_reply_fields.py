"""The fields of the bridge's replies (reply_fields): the list against the bridge's source, both ways, and the door."""
import asyncio
import functools
import json
import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import mcp_server as M
import parity_reads as P
import reply_fields as F

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BRIDGE = REPO / "bridge" / "src"
ME, HIM = 11, 22
needs_source = pytest.mark.skipif(not BRIDGE.is_dir(), reason="no bridge source beside this package")
READ = re.compile(r"(?:query|get|list|search)_\w+|construction_check|pre_validate_war")
#: Answered by a query the handler only posts: the function that builds the reply (the slot the game thread serves).
SERVED_BY = {"list_decisions_annotated": "enumerate_decisions_annotated", "list_valid_decisions": "enumerate_decisions_annotated",
             "query_joinable_factions": "build_faction_options", "query_interaction_check": "execute_interaction_check_intent"}
#: Common words among the functions the handlers call that name another function elsewhere, with keys of its own.
OTHER = {"service_slots_if_game_thread", "emit"}
#: Keys made of a name and an ending at run time (army_orders.cpp emit_rows).
MADE = {"query_armies": {"others_total"}}


def _call(body: str, i: int) -> str:
    depth = 0
    for j in range(i, len(body)):
        depth += {"(": 1, ")": -1}.get(body[j], 0)
        if depth == 0:
            return body[i + 1:j]
    return ""


def written(body: str) -> set:
    """The keys a function's text writes: key("a"), key(x ? "a" : "b"), key(v) with v set from literals, JSON in a literal, and
    a name handed to a helper."""
    out = set(re.findall(r'\\"(\w+)\\"\s*:', body)) | set(re.findall(r'std::pair<const char\*[^{]*\{"(\w+)"', body))
    for raw in re.findall(r'R"\((.*?)\)"', body, re.S):
        out |= set(re.findall(r'"(\w+)"\s*:', raw))
    for m in re.finditer(r"\b\w*emit_\w+\(\s*r\s*,", body):            # a key handed to a helper, as in emit_date(r, "until", x)
        arg = _call(body, body.index("(", m.start()))
        out |= set(re.findall(r'(?:^|,)\s*"(\w+)"', arg)) - {"unknown"}             # a value, not a key
    for m in re.finditer(r"\.key\(", body):
        arg = _call(body, m.end() - 1)
        lit = re.findall(r'"(\w+)"', arg)
        if not lit and (v := re.match(r"\s*(\w+)", arg)):
            for d in re.findall(r"\b%s\s*=\s*([^;]*);" % v[1], body):
                lit += re.findall(r'"(\w+)"', d)
        out |= {k for k in lit if k != "_total"}
    return out


@functools.lru_cache(maxsize=1)
def _functions() -> dict:
    sys.path[:0] = [str(REPO / "bridge" / "scripts")]
    import cpp_strip
    head = re.compile(r"^[ \t]*(?:static\s+|inline\s+)*[\w:<>\*&]+(?:\s*[\*&])?\s+\*?(\w+)\s*\(", re.M)
    out: dict = {}
    for p in sorted(BRIDGE.glob("*.cpp")) + sorted((REPO / "bridge" / "include").glob("*.h")):
        src = p.read_text(encoding="utf-8", errors="replace")
        code = cpp_strip.strip(src, keep_strings=True)
        for m in head.finditer(code):
            if m[1] in ("if", "for", "while", "switch", "return"):
                continue
            e = cpp_strip.match_close(src, m.end() - 1)
            j = e + 1
            while 0 < e and j < len(code) and code[j] in " \t\r\n":
                j += 1
            if e < 0 or j >= len(code) or code[j] != "{":
                continue
            b = cpp_strip.match_close(src, j)
            if b > 0:
                out.setdefault(m[1], []).append(code[j:b + 1])
    return out


def writes(action: str, fns: dict) -> set:
    import test_reply_key_census as C
    handler = dict(re.findall(r'^BRIDGE_ACTION\("(\w+)",\s*(\w+)\)', (BRIDGE / "action_registry.inc").read_text(), re.M))[action]
    out, seen = set(MADE.get(action, ())), set()
    if handler in C._bridge_functions():             # its walk follows a key handed to a helper; this one's, any function
        out |= C.emitted_keys(handler)[0]
    todo = [handler, *([SERVED_BY[action]] if action in SERVED_BY else [])]
    assert all(f in fns for f in todo), todo
    while todo:
        f = todo.pop()
        if f in seen or f in OTHER or f not in fns:
            continue
        seen.add(f)
        for body in fns[f]:
            out |= written(body)
            todo += re.findall(r"\b(\w+)\s*\(", body)
    return out - {action}                # its own name, handed to a helper as a value


def entry(action: str) -> frozenset:
    return F.allowed(action) | F.told(F.LEFT_OUT.get(action, {})) | set(F.EVERYWHERE)


def unlisted(action: str, wrote: set) -> set:
    return wrote - entry(action)


def _reads() -> list:
    """Every read of the bridge that a server file names."""
    import test_reply_key_census  # noqa: F401  (the registry's reader lives beside the parser)
    reg = re.findall(r'^BRIDGE_ACTION\("(\w+)"', (BRIDGE / "action_registry.inc").read_text(), re.M)
    text = "".join(f.read_text() for f in HERE.glob("*.py") if not f.name.startswith("test_") and f.name != "reply_fields.py")
    return sorted(a for a in reg if READ.fullmatch(a) and f'"{a}"' in text)


@needs_source
def test_every_read_has_an_entry():
    # `trigger_slots` is closed: its entry would be a list nobody asks for
    named = {a for a in F.TABLE if a != P.DISCOVERED} | set(F.STATE)
    if not (HERE / "harness_client.py").is_file():        # it does not ship, and it alone names this read
        named -= {"get_player_character"}
    assert set(_reads()) - {"query_trigger_slots"} == named


@needs_source
def test_the_list_is_what_the_bridge_writes_both_ways():
    fns, bad = _functions(), {}
    for a in F.TABLE:
        if a == P.DISCOVERED:
            continue
        wrote = writes(a, fns)
        listed = F.told(F.TABLE[a]) | F.told(F.LEFT_OUT.get(a, {}))
        if unlisted(a, wrote) or listed - wrote:
            bad[a] = {"written, of no entry": sorted(unlisted(a, wrote)), "listed, never written": sorted(listed - wrote)}
    assert not bad, bad


#: Where a reply of a read has a key made at run time: the function, what it writes, and the field that holds it
MADE_AT_RUN_TIME = {
    ("execute_interaction_check_intent", "kCostSlotNames[i]"): "engine_cost", ("emit_ruler", "av::what_name(w)"): "dropped",
    ("do_query_script_log", "p.policy"): "policies", ("do_query_vassal_loyalty", "o.key.c_str()"): "contract",
    ("do_query_lifestyle", "name"): "lifestyle_xp", ("do_query_dynasty", "kv.first.c_str()"): "tracks",
    ("do_query_ai_budget", "names[i]"): "buckets"}
#: The key is an argument of the function: `written` and the census read it where the function is called. A literal's list
HANDED = {"key", "id_key", "name_key", "script_key", "k", "as_name"}
#: Reads no server file asks for
UNASKED = {"do_query_partition_preview", "do_get_ai_personality", "build_personality", "build_char_profile",
           "do_get_ai_evaluations"}


@needs_source
def test_a_key_made_at_run_time_stands_in_a_field_that_lets_it_through():
    reg = dict(re.findall(r'^BRIDGE_ACTION\("(\w+)",\s*(\w+)\)', (BRIDGE / "action_registry.inc").read_text(), re.M))
    fns, seen, todo, found = _functions(), set(), [], {}
    for a in F.TABLE:
        if a != P.DISCOVERED:
            todo += [reg[a], *([SERVED_BY[a]] if a in SERVED_BY else [])]
    while todo:
        f = todo.pop()
        if f in seen or f in OTHER or f not in fns:
            continue
        seen.add(f)
        for body in fns[f]:
            todo += re.findall(r"\b(\w+)\s*\(", body)
            for m in re.finditer(r"\.key\(", body):
                arg = _call(body, m.end() - 1).strip()
                if '"' not in arg and arg not in HANDED and not written("{ " + body[m.start():m.end()] + arg + "); " + body + "}") >= {arg}:
                    v = re.match(r"(\w+)", arg)
                    if not (v and any('"' in d for d in re.findall(r"\b%s\s*=\s*([^;]*);" % v[1], body))):
                        found[(f, arg)] = 1
    asked = {k for k in found if k[0] not in UNASKED}
    assert asked <= set(MADE_AT_RUN_TIME), sorted(asked - set(MADE_AT_RUN_TIME))
    assert ("execute_interaction_check_intent", "kCostSlotNames[i]") in asked          # CONTROL: the walk reaches them
    assert set(MADE_AT_RUN_TIME.values()) <= F.NAMED_CHILDREN


def test_an_interactions_price_reaches_the_check():
    row = {"target_id": 5, "sendable": True, "answer": "maybe", "accept_score": 64.0, "engine_cost": {"piety": 100.0}}
    got = F.cut("query_interaction_check", {"success": True, "result": {"results": [row]}})["result"]["results"][0]
    import redesign as R
    assert R._acceptance_fields(got)["price"] == {"piety": 100.0} and "price_not_read" not in R._acceptance_fields(got)


@needs_source
@pytest.mark.parametrize("action, body, line", [
    ("query_realm", "do_query_realm", 'r.key("a_planted_field"); r.value_int(1);'),
    ("query_joinable_factions", "build_faction_options", 'r.key(x ? "a_planted_field" : "name"); r.value_int(1);'),
    ("list_decisions", "enumerate_decisions", r'result += "\"a_planted_field\":1";'),
    ("query_joinable_factions", "build_faction_options", 'emit_date(r, "a_planted_field", 1);')])
def test_CONTROL_a_planted_field_reds(action, body, line):
    fns = {k: list(v) for k, v in _functions().items()}
    assert not unlisted(action, writes(action, fns))
    fns[body].append("{ " + line + " }")
    assert "a_planted_field" in unlisted(action, writes(action, fns)) <= {"a_planted_field", "name"}


#: Keys the recorded replies carry that the bridge writes no more: every councillor's martial, as `skill`, and
#: the realm treasury's figures as the parts of a ruler's income; where a councillor was read (`holder_source`); the copies of
#: a faction's discontent the tick keeps
RETIRED = {"query_council": {"skill", "holder_source"}, "query_character": {"gross_domain", "net_domain", "total_expenses", "net_gold"},
           "query_factions": {"base_discontent_pct"}}


@needs_source
def test_CONTROL_live_replies_carry_only_listed_fields():
    """The hooks' fixtures are the bridge's own replies from a game: the parse is not narrower than the bridge."""
    def keys(v):
        if isinstance(v, dict):
            return set(v).union(*(set() if k in F.NAMED_CHILDREN else keys(x) for k, x in v.items()))
        return set().union(*map(keys, v)) if isinstance(v, list) else set()
    seen, fixtures = 0, HERE.parent / "hooks" / "fixtures"
    if not fixtures.is_dir():
        pytest.skip("the hooks' fixtures are not in this tree")
    for f in fixtures.glob("state_867_*.json"):
        for a, r in json.loads(f.read_text())["replies"].items():
            if a in F.TABLE:
                seen += 1
                assert not keys(r) - entry(a) - RETIRED.get(a, set()), a
    assert seen >= 20


def test_no_field_is_both_kept_and_left_out():
    for a in F.TABLE:
        assert not F.allowed(a) & F.told(F.LEFT_OUT.get(a, {})), a
        assert all(F.TABLE[a].values()) and all(F.TABLE[a]), a
    assert set(F.LEFT_OUT) <= set(F.TABLE)


# ── the door ────────────────────────────────────────────────────────────────
def _ask(monkeypatch, action, reply, params=None):
    async def raw(state, act, p, timeout=15.0):
        return json.loads(json.dumps(reply)) if act == action else {}

    async def held(*a, **k):
        return [ME]
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_held_rulers", held)
    state = SimpleNamespace(mock_mode=False, _held=(None, []))
    return asyncio.run(M._send_and_wait(state, action, params or {}))


PLANT = {"a_planted_field": {"secret": 7}, "fault_addr": "0x1"}


@pytest.mark.parametrize("action", sorted(a for a in F.TABLE if a != P.DISCOVERED))
def test_a_planted_field_leaves_no_reply(action, monkeypatch, caplog):
    """At the top, in a row and in a row's row; told to the log and never in the reply."""
    monkeypatch.setattr(P, "may_send", lambda *a: True)
    row = {"name": "x", **PLANT}
    key = next(k for k in ("results", "wars", "members", "titles", "traits", "name") if k in F.allowed(action) | {"name"})
    got = {}
    with caplog.at_level(logging.WARNING, logger=F.log.name):
        got = F.cut(action, {"action": action, "success": True, key: [{**row, key: [row]}], **PLANT})
        through = _ask(monkeypatch, action, {"action": action, "success": True, key: [{**row, key: [row]}], **PLANT},
                       {"character_id": ME})
    assert got["success"] is True
    for told in (got, through):
        assert "planted" not in json.dumps(told) and "fault_addr" not in json.dumps(told), told
    assert "a_planted_field" in caplog.text and "fault_addr" not in caplog.text


@pytest.mark.parametrize("action", sorted(F.LEFT_OUT))
def test_a_field_left_out_is_left_out_without_a_word(action, caplog):
    gone = F.told(F.LEFT_OUT[action])
    with caplog.at_level(logging.WARNING, logger=F.log.name):
        assert F.cut(action, {"action": action, **dict.fromkeys(gone, 1)}) == {"action": action}
    assert not caplog.text


def test_a_read_without_an_entry_keeps_the_envelope_and_an_act_its_answer():
    assert F.cut("query_added_later", {"success": True, "gold": 5}) == {"success": True}
    assert F.cut("send_interaction", {"success": True, "gold": 5}) == {"success": True, "gold": 5}


def test_the_children_the_game_names_pass_and_nothing_under_them():
    got = F.cut("query_vassal_loyalty", {"vassals": [{"contract": {"any_obligation": 2, "b": {"planted": 1}}, "planted": 1}]})
    assert got == {"vassals": [{"contract": {"any_obligation": 2, "b": {}}}]}


def test_what_only_our_code_reads_is_never_told(monkeypatch):
    """The bridge's door hands it to this server's code; the tool's reply has lost it."""
    row = {"class": "x", "vtable_rva": "0x10", "count": 2}
    assert _ask(monkeypatch, "query_ai_veto", {"unclassified_commands": [row]})["unclassified_commands"] == [row]
    for tool in ("query", "pass_turn"):
        assert P.scrub(tool, {}, {"result": {"ai": [row]}}, [ME])["result"] == {"ai": [{"class": "x", "count": 2}]}


def test_the_scheme_window_still_gives_the_success_chance():
    assert {"success_chance", "success_chance_max"} <= F.allowed("query_schemes") & F.allowed(P.DISCOVERED)


def test_a_found_out_scheme_says_not_who_runs_it():
    row = {"scheme_id": 3, "type": "murder", "exposed": True, "is_secret": True, "success_chance": 40, "schemer_id": HIM,
           "schemer_name": "x", "agents": [{"character_id": 9}]}
    got = P.received("query_incoming_schemes", {"character_id": ME}, {"incoming_schemes": [row], "invalidated": 2, "count": 1}, [ME])
    assert got["incoming_schemes"] == [{k: row[k] for k in ("scheme_id", "type", "exposed", "is_secret", "success_chance")}]
    assert "invalidated" not in got


def test_the_triggers_of_an_interaction_are_no_question(monkeypatch):
    import tools
    assert tools.resolve_discover({"what": "trigger_slots"}) is None and "trigger_slots" not in tools.DISCOVER_WHATS
