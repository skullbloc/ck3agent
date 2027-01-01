"""What the tools say and what they send, over one fixed battery of calls and a bridge made of canned answers, as JSON on stdout.
test_reopened.py runs it in two trees (its first argument is the tree's server folder) and compares: with no switch of reopened.py on
nothing here may differ from what it was before the switches. It holds no test of its own (its name keeps it out of what ships)."""
import asyncio
import json
import sys

if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])

import ai_terms as A                     # noqa: E402
import do_intent_args as D               # noqa: E402
import mcp_server as M                   # noqa: E402
import parity_reads as P                 # noqa: E402
import redesign as R                     # noqa: E402
import faction_letters as FL              # noqa: E402

ME, HIM = 40001, 40002
EASIER_CBS = getattr(A, "EASIER_CBS", A.CLOSED_CBS)      # the one list there was before the switches
SENT: list = []


async def raw(_state, action, params=None, *_a, **_k):
    p = dict(params or {})
    SENT.append((action, p))
    if action == "get_bridge_state":
        return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}],
                "agent_mode": True}
    if action == "get_controlled_roster":
        return {"success": True, "primary_character_id": ME, "roster": []}
    if action == "get_tick_info":
        return {"success": True, "tick_id": 9, "game_date": "1080.6.1", "paused": True}
    if action == "query_character":
        who = int(p.get("character_id") or ME)
        return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "faith_key": "catholic", "age": 30,
                "primary_title_id": who % 1000, "house_id": 7, "dynasty_id": 8, "has_realm": True, "liege_id": 0, "top_liege_id": who}
    if action == "query_interaction_check":
        return {"success": True, "action": action, "result": {"results": [
            {"target_id": HIM, "sendable": True, "answer": "yes", "accept_score": 100.0}]}}
    if action == "list_decisions_annotated":
        return {"success": True, "evaluated": True, "decisions": [{"id": d, "available": True} for d in p.get("decisions") or ()]}
    if action == "script_action":
        return {"success": True, "guard": "ran", "marks": ["PICKED", "READ", "OPEN"], "token": "", "picked": 2, "target_id": HIM}
    if action == "query_trigger_result":
        return {"success": True, "results": [{"slot": n, "present": True, "result": True} for n in range(5)]}
    if action == "send_interaction":
        return {"success": True, "status": "queued", "intent_request_id": "si_1", "dispatch_id": "si_1"}
    if action == "query_dispatch_result":
        return {"success": True, "status": "success", "dispatch_id": "si_1"}
    return {"success": True}


async def none(*_a, **_k):
    return 0.0


def call(tool, args):
    SENT.clear()
    try:
        out = asyncio.run(M.mcp.call_tool(tool, args))
        said = json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))
    except Exception as e:               # noqa: BLE001 -- a refusal the client gets as an error is an answer as well
        said = f"{type(e).__name__}: {e}"
    if isinstance(said, dict):
        said.pop("request_id", None)
    return [said, [[a, p] for a, p in SENT]]


def battery():
    names = ("befriend", "court", "seduce", "grant_vassal", "purchase_truce", "invite_to_court", "recruit_guest", "kick_from_court",
             "pay_ransom", "ransom_me", "move_to_dungeon", "move_to_house_arrest", "offer_fealty", "grant_independence",
             "demand_payment", "share_known_secrets", "request_excommunication", "educate_child", "call_house_member_to_war",
             "call_dynasty_member_to_war", "vassal_claim_liege_title", "gift", "sway", "no_such")
    for n in names:
        i = f"{n}_interaction"
        yield "discover", {"what": "acceptance", "interaction_type": i, "target_id": HIM}
        yield "discover", {"what": "trigger_result", "interaction_type": i, "target_id": HIM}
        yield "discover", {"what": "interaction_validity", "interaction": n, "target_id": HIM}
        yield "do", {"intent": "interact", "args": {"interaction": i, "target_id": HIM}}
        yield "do", {"intent": "interact", "args": {"interaction": n, "target_id": HIM, "title_id": 5, "secondary_actor_id": 40003}}
    for s in ("befriend", "seduce", "courting", "sway", "murder"):
        yield "discover", {"what": "scheme_targets", "scheme": s, "target_id": HIM}
        yield "do", {"intent": "scheme", "args": {"action": "start", "scheme": s, "target_id": HIM}}
    for d in sorted(A.CLOSED_DECISIONS)[::4] + ["recruit_court_position_decision", "convert_to_local_culture_decision"]:
        yield "do", {"intent": "take_decision", "args": {"decision": d}}
        yield "do", {"intent": "take_decision", "args": {"decision": d, "option": "some_choice"}}
    for i in ("gift_interaction", "sway_interaction", "ransom_interaction", "negotiate_alliance_interaction"):
        yield "do", {"intent": "interact", "args": {"interaction": i, "target_id": HIM}}
    yield "discover", {"what": "valid_decisions", "character_id": ME, "decisions": sorted(A.CLOSED_DECISIONS)[:40]}
    for law in ("crown_authority_1", "single_heir_succession_law", "male_only_law", "raiding_law"):
        yield "do", {"intent": "change_law", "args": {"law": law}}
    for cb in sorted(EASIER_CBS) + ["county_conquest_cb", "vassalization_cb"]:
        yield "declare_war", {"target_id": HIM, "cb": cb}
        yield "discover", {"what": "war_validity", "cb": cb, "target_id": HIM}
    yield "do", {"intent": "lifestyle", "args": {"focus": "diplomacy_family_focus", "child_id": 40003}}
    yield "do", {"intent": "move_capital", "args": {"title_id": 12}}
    for e in ("chariot_race.0100", "seduce_outcome.0001", "yearly.1012"):
        for o in (0, 1):
            yield "do", {"intent": "event_rule", "args": {"op": "set", "event": e, "answer": "option", "option": o}}
    for c in ("interactions", "decisions", "laws", "council_tasks", "men_at_arms"):
        yield "do", {"action_class": c, "candidates": [HIM]}
    yield "observe", {}
    yield "inspect", {"subject": "heir_plan"}
    yield "inspect", {"subject": "guardian_candidates", "character_id": 40003}
    yield "inspect", {"subject": "schemes"}


def main():
    state = M.BridgeState()
    state.connected = True
    state.game_date, state.tick_id = "1080.6.1", 9
    state._client = type("Client", (), {"session_id": "s"})()
    M._send_raw, M._get_state, M._SLEEP = raw, (lambda: state), none
    R._SLEEP = none
    R.DRAIN_SCHEDULE_S, R.WORLD_POLL_INTERVAL_S = tuple(0.0 for _ in R.DRAIN_SCHEDULE_S), 0.0
    D.accepted()                         # made on first use: how long that takes must not fall inside a call whose reads are listed
    M._WHOLE_READ.set(False)
    out = {
        "tools": [t.model_dump(mode="json") for t in asyncio.run(M.mcp.list_tools())],
        "decisions": {d: A.closed_decision(d) for d in sorted(A.CLOSED_DECISIONS)},
        "decision_rows": {d: R._decision_row({"id": d, "available": True}) for d in sorted(A.CLOSED_DECISIONS)},
        "cbs": {c: A.closed_cb(c) for c in sorted(EASIER_CBS | {"county_conquest_cb"})},
        "direct": sorted(R.DIRECT_DISPATCH_INTERACTIONS), "open": sorted(P.OPEN_INTERACTIONS), "args": D.table_text(),
        "gates": {k: R.map_raw_reason(k) for k in ("interaction_not_checkable", "cb_terms_for_ai", "unknown_template", "bad_cb_key")},
        "rules": [FL.window_shut(e, o) for e in ("chariot_race.0100", "seduce_outcome.0001") for o in (0, 1)],
        "calls": [[t, a, *call(t, a)] for t, a in battery()],
    }
    print(json.dumps(out, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
