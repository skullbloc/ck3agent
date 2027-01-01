"""By enumeration: the real MCP server over a stand-in bridge that records what it is asked.

- READY: every read a seat has (READS), over worlds in which a read did not come back. No row may say it is open.
- LEAK: two worlds that differ only in fields no screen shows of another ruler answer every read alike.
- ACT: every `do` intent with odd and closed arguments. No closed name reaches the bridge.
- `query(domain="claims")` calls no war declarable: nobody put one to the game.
"""
import asyncio
import itertools
import json
import random
import re

import pytest

import do_intent_args as D
import mcp_server as M
import parity_reads as PR
import redesign as R
import tools as T

ME, HIM, SON = 39445, 38660, 70001


class Rig:
    def __init__(self, monkeypatch, answer):
        self.sent = []

        async def raw(_state, action, params, timeout=0):
            p = dict(params or {})
            self.sent.append((action, p))
            if action == "get_bridge_state":
                return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME,
                                                       "claimed_character_ids": [ME]}]}
            if action == "get_controlled_roster":
                return {"success": True, "primary_character_id": ME, "roster": [ME]}
            return json.loads(json.dumps(answer(action, p)))
        state = M.BridgeState()
        state.connected, state._client = True, type("C", (), {"session_id": "s"})()
        monkeypatch.setattr(M, "_send_raw", raw)
        monkeypatch.setattr(M, "_get_state", lambda: state)
        monkeypatch.setattr(R, "DRAIN_SCHEDULE_S", (0, 0))
        monkeypatch.setattr(R, "WORLD_POLL_INTERVAL_S", 0)

    def call(self, tool, args):
        self.sent.clear()
        out = asyncio.run(M.mcp.call_tool(tool, args))
        return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))


def reads():
    who = ({}, {"character_id": HIM})
    return ([("do", {"action_class": c}) for c in R.ACTION_CLASSES]
            + [("inspect", {"subject": s, **w}) for s in R.INSPECT_SUBJECTS for w in who]
            + [("query", {"domain": d, **w}) for d in T.QUERY_DOMAINS for w in who]
            + [("discover", {"what": x, **w}) for x in T.DISCOVER_WHATS for w in ({}, {"target_id": HIM})]
            + [("cbs", {"target_id": HIM}), ("plan_war", {"target_id": HIM}), ("succession_plan", {})])


READY = re.compile(r"^(ready|allowed|can_\w+|affordable|possible|declarable|sendable|assignable|valid|buildable"
                   r"|conquerable_now|would_accept|eligible)$")


def claims_ready(v, path=""):
    """Every place a reply says an act is open: a true verdict, a listed `available` row, a call with blocked None
    outside `unchecked` and `unavailable`."""
    if isinstance(v, dict):
        for k, x in v.items():
            if READY.match(k) and x is True or k == "available" and isinstance(x, list) and x:
                yield f"{path}/{k}"
            if k == "blocked" and x is None and "do_call" in v and "/un" not in path:
                yield f"{path}/{k}"
            yield from claims_ready(x, f"{path}/{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from claims_ready(x, f"{path}[{i}]")


def person(who):
    return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0,
            "prestige": 2000.0, "piety": 900.0, "faith_key": "catholic", "culture_key": "irish", "primary_title_id": 445,
            "primary_title_key": "d_munster", "ruler_tier": 3, "house_id": 7, "dynasty_id": 8, "has_realm": True, "age": 30,
            "liege_id": 0, "top_liege_id": who, "traits": ["bastard"], "children": [SON], "spouses": []}


CLAIM = {"title_id": 485, "tier": 3, "holder_id": HIM, "pressed": True, "implicit": False, "type": "pressed",
         "war_target_id": HIM, "holder_independent": True, "holder_imprisoned": False, "holder_in_alliance": False,
         "holder_in_truce": False, "already_at_war_opposing": False, "declarable": True}
#: Rows as the bridge writes them, their verdict left out.
ROWS = {
    "query_available_law_changes": {"groups": [{"group_name": "crown_authority", "current_law": "crown_authority_0",
                                                "options": [{"name": "crown_authority_1"}]}]},
    "query_fabricate_targets": {"targets": [{"title_id": 485, "title_key": "c_x"}]},
    "query_hireable_mercenaries": {"companies": [{"company_id": 12, "size": 300}], "count": 1},
    "query_maa_types": {"types": [{"maa_type": "bowmen", "recruit_cost": 50.0}]},
    "query_joinable_factions": {"liege_id": HIM, "faction_types": [{"faction_type": "independence_faction"}],
                                "factions": [{"faction_id": 5, "faction_type": "liberty_faction"}]},
    "query_building_types": {"building_types": [{"name": "farm_estates_01", "level": 1}]},
    "construction_check": {"rows": [{"building": "farm_estates_01", "success": True}]},
    "list_decisions_annotated": {"valid_only": False, "decisions": [{"name": "convert_to_local_culture_decision"}]},
    "query_valid_war_targets": {"targets": [{"character_id": HIM, "cb_count": 2}]},
    "query_cbs_for_target": {"target_id": HIM, "target_state": {}, "cbs": [{"cb_key": "claim_cb", "cb_title_id": 485}]},
    "query_conquest_targets": {"duchies": [{"duchy_id": 7, "remaining_counties": [{"county_id": 485, "holder_id": HIM}]}]},
    "query_marriage_candidates": {"candidates": [{"id": SON, "character_id": SON, "age": 20}], "returned": 1},
    "query_interaction_check": {"results": [{"target_id": HIM}]},
    "query_trigger_result": {"results": [{"slot": 0, "present": True}, {"slot": 1, "present": True}]},
    "query_realm": {"realm_total_counties": 9, "vassals": [{"id": HIM}]},
    "query_claims": {"claims": [{k: v for k, v in CLAIM.items() if k != "declarable"}], "de_jure_claims": []},
    "query_title_succession": {"title_id": 485, "current_holder_id": HIM, "heirs": [{"character_id": SON}]},
}


def rows(action, p):
    if action == "query_character":
        return person(int(p.get("character_id") or ME))
    return {"success": True, **ROWS.get(action, {})}


WORLDS = {"silent": lambda a, p: {"success": False, "error": "timeout", "reason": "timeout"},
          "bare success": lambda a, p: {"success": True},
          "rows without a verdict": rows}


@pytest.mark.real_war_answers
@pytest.mark.parametrize("world", WORLDS)
def test_nothing_unread_is_called_open(monkeypatch, world):
    rig, said, asked = Rig(monkeypatch, WORLDS[world]), [], set()
    for tool, args in reads():
        reply = rig.call(tool, args)
        asked |= {a for a, _p in rig.sent}
        said += [(tool, args, p) for p in claims_ready(reply)]
    assert len(asked) > 45, "the reads did not reach the bridge"
    assert not said


def test_the_walker_sees_a_claim_of_readiness():
    assert list(claims_ready({"a": [{"declarable": True}], "available": [{"do_call": {}, "blocked": None}]}))


#: Fields the bridge writes that no screen shows of another ruler
HIDDEN = (*PR.SCRUBBED, *PR.NEVER_SHOWN, *PR.WIRE_ONLY)


def painted(n):
    def hide(action, v):
        if isinstance(v, list):
            return [hide(action, x) for x in v]
        if not isinstance(v, dict):
            return v
        out = {k: hide(action, x) for k, x in v.items()}
        if (out.get("character_id") or out.get("id")) in (HIM, SON):
            out.update({k: {"boldness": n} if k == "personality" else n * 1000 + i
                        for i, k in enumerate(HIDDEN)})
        return out

    def answer(action, p):
        out = rows(action, p)
        if HIM in (p.get("character_id"), p.get("actor_id")):
            out = {**out, "character_id": HIM, **dict.fromkeys(PR.HIDDEN_ROWS.get(action, ()), n)}
        out = hide(action, out)
        return {**out, "designated_heir_id": n, "designated_heir_name": str(n)} if action == "query_title_succession" else out
    return answer


@pytest.mark.real_war_answers
def test_two_worlds_that_differ_in_what_no_screen_shows_answer_alike(monkeypatch):
    plan = [r for r in reads() if r[0] != "do" and r != ("plan_war", {})]
    heard = []
    for n in (1, 2):
        rig = Rig(monkeypatch, painted(n))
        heard.append([(rig.call(t, a), [x for x, _p in rig.sent]) for t, a in plan])
    assert painted(1)("query_character", {"character_id": HIM}) != painted(2)("query_character", {"character_id": HIM})
    assert [p for p, x, y in zip(plan, *heard) if x != y] == []


#: Per argument, a legal value and closed or odd ones
VALUES = {"interaction": ["imprison_interaction", "debug_kill_interaction", "grant_titles_interaction"],
          "law": ["single_heir_succession_law", "celestial_appointment_succession_law", "camp_purpose_wanderers"],
          "scope": ["realm", "title", "x"], "scheme": ["sway", "murder", "claim_throne", "convert_to_witchcraft"],
          "action": ["start", "create", "join", "leave", "press_demand", "recruit", "disband", "raise"],
          "faction_type": ["independence_faction", "populist_faction"], "check": [True, False],
          "activity": ["feast", "activity_coronation", "wedding"], "decision": ["create_holy_order_decision", "x_decision"],
          "terms": ["white_peace", "victory", "defeat"], "event": ["feast.1"], "op": ["set", "remove"],
          "policy": ["answer_proposals", "call_allies"], "on": [True], "title_key": ["d_meath"], "task": ["task_fabricate_claim", "x"],
          "seat": ["court_chaplain", "x"], "target_id": [HIM], "answer": ["accept", 0]}
ODD = (-1, "", None, [HIM], {"a": 1}, "no_such_name")
READ = re.compile(r"^(query_|get_|list_|construction_check|search_)")
#: The writes a `do` may send, and those of its values that may not
WRITES = {"send_decision", "change_realm_law", "set_title_law", "set_council_task", "unlock_perk", "set_focus", "construct_building",
          "maa_disband", "maa_recruit", "hire_mercenary", "send_interaction", "faction_action", "script_action", "cancel_intent",
          "create_title", "set_event_rule"}
CLOSED = re.compile(r"debug_|grant_titles|celestial|camp_purpose|claim_throne|witchcraft|coronation|wedding|holy_order|populist")


def test_no_closed_name_leaves_by_do(monkeypatch):
    rig, sent = Rig(monkeypatch, rows), set()
    for intent, keys in D.accepted().items():
        keys = list(dict.fromkeys(keys))
        first = {k: VALUES.get(k, [1])[0] for k in keys}
        calls = [dict(first, **dict(zip(keys, c))) for c in itertools.product(*(VALUES.get(k, [1]) for k in keys))]
        random.Random(1).shuffle(calls)
        calls = calls[:120] + [{**first, k: v} for k in keys for v in ODD]
        for args in calls:
            rig.call("do", {"intent": intent, "args": args})
            sent |= {(a, json.dumps(p, default=str)) for a, p in rig.sent if not READ.match(a)}
    assert {a for a, _p in sent} <= WRITES
    assert len({a for a, _p in sent}) > 5, "no write reached the bridge"
    assert [s for s in sent if CLOSED.search(s[1])] == []


@pytest.mark.parametrize("call", [("query", {"domain": "claims"}), ("inspect", {"subject": "claims"})])
def test_a_claim_is_not_called_declarable_unasked(monkeypatch, call):
    def answer(action, p):
        if action == "query_claims":
            return {"success": True, "character_id": ME, "claims": [CLAIM], "claim_count": 1}
        return {**person(ME), "gold": -300.0, "prestige": 0.0} if action == "query_character" else rows(action, p)
    rig = Rig(monkeypatch, answer)
    reply = rig.call(*call)
    assert not [a for a, _p in rig.sent if a in ("script_action", "query_cb_validity_strict")]
    assert reply["result"]["claims"][0].get("declarable") is not True
