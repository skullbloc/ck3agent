"""What a number says of the world: an army or a company that is not the ruler's, and his rows in a feed."""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_server as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ME, HIM = 39445, 38660
STAMPS = re.compile(r'"(?:ts|timestamp|as_of|observed_at|elapsed_ms|request_id)": *[^,}\]]+')


class World:
    """`answers`: {bridge action: reply or f(params)}; everything else answers as a quiet world."""

    def __init__(self, monkeypatch, answers):
        self.sent = []

        async def raw(state, action, params, timeout=0):
            p = dict(params or {})
            self.sent.append((action, p))
            if action in answers:
                a = answers[action]
                return a(p) if callable(a) else json.loads(json.dumps(a))
            if action == "get_bridge_state":
                return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            if action == "query_character":
                who = int(p.get("character_id") or ME)
                return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "faith_key": "catholic",
                        "primary_title_id": who % 1000, "house_id": 7, "dynasty_id": 8, "has_realm": True, "age": 30,
                        "liege_id": 0, "top_liege_id": who}
            if action == "get_controlled_roster":
                return {"success": True, "roster": [ME]}
            if action == "query_armies":
                return {"success": True, "character_id": ME, "armies": [], "army_count": 0}
            return {"success": True}
        state = M.BridgeState()
        state.connected = True
        state._client = type("Client", (), {"session_id": "s"})()
        monkeypatch.setattr(M, "_send_raw", raw)
        monkeypatch.setattr(M, "_get_state", lambda: state)

    def call(self, tool, args):
        out = asyncio.run(M.mcp.call_tool(tool, args))
        return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))


def same_words(v):
    return STAMPS.sub("", json.dumps(v, sort_keys=True))


# -- 1. an army's number --------------------------------------------------------------------------------------------------

def test_the_bridge_answers_two_words_for_an_army_that_is_not_the_rulers():
    src = (ROOT / "bridge/src/army_orders.cpp").read_text()
    body = src[src.index("const char* own_army("):]
    body = body[:body.index("\n}")]
    assert {"army_not_found", "not_your_army", "army_unit_unread"} <= set(re.findall(r'return "(\w+)"', body))


@pytest.mark.parametrize("args,verb", [
    ({"action": "disband", "check": True}, "army_disband"),
    ({"action": "move", "province_id": 34, "check": True}, "army_move"),
    ({"action": "raid", "on": True, "check": True}, "army_raid"),
    ({"action": "hold", "days": 1}, "army_hold"),
    ({"action": "release"}, "army_hold"),
])
def test_an_army_of_another_ruler_and_no_army_at_all_read_the_same(monkeypatch, args, verb):
    monkeypatch.setenv("CK3_BRIDGE_ARMY_ORDERS", "1")
    monkeypatch.setenv("CK3_BRIDGE_ARMY_HOLD", "1")
    said = []
    for code in ("army_not_found", "not_your_army"):
        w = World(monkeypatch, {verb: {"success": False, "action": verb, "reason": code}})
        said.append(same_words(w.call("do", {"intent": "army", "character_id": ME, "args": {**args, "army_id": 5120}})))
        if verb not in [a for a, _p in w.sent]:
            raise RuntimeError("the order never reached the bridge: this row says nothing")
    assert said[0] == said[1]


# -- 2. the world's feeds hold 64 rows between them -----------------------------------------------------------------------

def _scheme(i, owner):
    return {"tick": 100 + i, "timestamp_ms": 1000 + i, "scheme_id": 900 + i, "owner_id": owner, "owner_name": f"N{owner}",
            "scheme_type": "sway" if owner == ME else "murder", "target_type": 0, "target_ref": 7, "target_name": "N7",
            "progress": 0, "max_progress": 100, "secrecy": 0, "success_base": 0, "success_growth": 0, "success_max": 0,
            "agent_count": 0}


def _task(i, ruler):
    return {"tick": 100 + i, "timestamp_ms": 1000 + i, "councillor_id": 5, "ruler_id": ruler, "position_type_ref": 1,
            "task_type_ref": 1, "councillor_name": "N5", "ruler_name": f"N{ruler}", "position_name": "", "task_name": "", "flag": 0}


def _ring(action, key, row, others):
    """The bridge's feed after the seat's own row and `others` rows of other rulers (newest first, the ring's 64)."""
    rows = [row(0, ME)] + [row(i + 1, HIM) for i in range(others)]
    rows = [r for r in rows if (r.get("owner_id") or r.get("ruler_id")) == ME]        # the_ring_holds_the_seats_rows

    def answer(p):
        n = int(p.get("limit") or 0)
        kept = [r for r in reversed(rows[-64:]) if r["tick"] >= int(p.get("since_tick") or 0)][:n if 0 < n <= 64 else 64]
        return {"success": True, "action": action, "current_tick": 500, "hook_installed": True, key: kept,
                "total_recorded": len(rows[-64:])}
    return answer


def test_the_ring_holds_the_seats_rows():
    for f, whose, ring in (("scheme_init_hook.cpp", "owner_id", "g_scheme_inits"), ("council_task_hook.cpp", "ruler_id", "g_council_tasks")):
        src = (ROOT / "bridge/src" / f).read_text()
        i = src.index(f"{ring}.push_back(rec)")
        assert f"if (held_by_a_session(rec.{whose})) {{" in src[i - 200:i] and src.count(f"{ring}.push_back") == 1


FEEDS = [("query_scheme_inits", "scheme_inits", _scheme, {"domain": "scheme_inits"}),
         ("query_scheme_inits", "scheme_inits", _scheme, {"domain": "event_log", "filter": "scheme"}),
         ("query_council_tasks", "assignments", _task, {"domain": "event_log", "filter": "council_task"})]


@pytest.mark.parametrize("action,key,row,ask", FEEDS)
def test_sixty_three_schemes_of_others_are_not_told(monkeypatch, action, key, row, ask):
    said = [same_words(World(monkeypatch, {action: _ring(action, key, row, n)}).call("query", ask)) for n in (0, 63)]
    assert said[0] == said[1]


@pytest.mark.parametrize("action,key,row,ask", FEEDS)
def test_the_sixty_fourth_is_not_told_either(monkeypatch, action, key, row, ask):
    said = [same_words(World(monkeypatch, {action: _ring(action, key, row, n)}).call("query", ask)) for n in (63, 64)]
    assert said[0] == said[1]


# -- 3. a mercenary company's number, and secret schemes against the seat over time ---------------------------------------

@pytest.mark.parametrize("args", [{"company_id": 5120, "check": True}, {"company_id": 5120}])
def test_what_a_company_number_says(monkeypatch, args):
    """A hire that is refused does not say whether a company of that number exists."""
    said = []
    for code in ("company_not_found", "rejected_or_unaffordable"):
        w = World(monkeypatch, {"hire_mercenary": {"success": False, "action": "hire_mercenary", "reason": code}})
        monkeypatch.setattr(M, "_REFUSALS", type(M._REFUSALS)())
        said.append(same_words(w.call("do", {"intent": "hire_merc", "character_id": ME, "args": args})))
    assert said[0] == said[1]


def _against(n_secret, key="incoming_schemes"):
    """As emit_scheme_list writes it (query_handlers.cpp): one list, and counts of the whole of it."""
    who = "schemer" if key == "incoming_schemes" else "owner"
    rows = [{"scheme_id": 800 + i, "type": "murder", "category": "hostile", "is_secret": True, "exposed": False, f"{who}_id": HIM,
             f"{who}_name": "N", "target_id": ME, "target_ref": ME, "target_name": "Me", "status": "active", "dangerous": True,
             "agents": [{"id": 777}], "success_chance": 40, "secrecy": 60} for i in range(n_secret)]

    def answer(p):
        return {"success": True, "character_id": ME, "count": n_secret, "dangerous_count": n_secret, "total_schemes": 9 + n_secret,
                "invalidated": n_secret, "unreadable": 0, key: rows}
    return answer


@pytest.mark.parametrize("tool,args", [
    ("query", {"domain": "incoming_schemes"}), ("query", {"domain": "incoming_schemes", "character_id": HIM}),
    ("query", {"domain": "schemes", "character_id": HIM}), ("query", {"domains": ["incoming_schemes", "character"]}),
    ("inspect", {"subject": "incoming_schemes", "character_id": ME}), ("inspect", {"subject": "schemes", "character_id": HIM}),
    ("session", {"action": "whoami"}),
])
def test_an_undiscovered_scheme_is_not_told(monkeypatch, tool, args):
    said = []
    for n in (0, 3):
        w = World(monkeypatch, {"query_incoming_schemes": _against(n),
                                **({"query_schemes": _against(n, "schemes")} if args.get("character_id") == HIM else {})})
        out = w.call(tool, args)
        assert out.get("ok") is True, out.get("blocked")
        said.append(same_words(out))
    assert said[0] == said[1]


def test_the_same_pair_sees_a_discovered_one(monkeypatch):
    """The control: what the seat may see does change the reply."""
    said = []
    for n in (0, 3):
        def answer(p, n=n):
            r = _against(n)(p)
            return {**r, "incoming_schemes": [{**x, "exposed": True} for x in r["incoming_schemes"]]}
        out = World(monkeypatch, {"query_incoming_schemes": answer}).call("query", {"domain": "incoming_schemes"})
        said.append(len(out["result"]["incoming_schemes"]))
    assert said == [0, 3]


@pytest.mark.parametrize("args", [{}, {"depth": "full"}])
def test_the_observation_asks_for_no_scheme_against_the_seat(monkeypatch, args):
    w = World(monkeypatch, {})
    for _ in range(3):
        assert w.call("observe", args).get("ok") is True
    assert "query_incoming_schemes" not in {a for a, _p in w.sent}
