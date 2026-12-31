"""What the game's program and the bridge write for programmers reaches no seat (program_text).

The keys are read out of the bridge's source, not listed here: every key that is written with a text is planted with a
sentence that holds a number, and the sentence is looked for in the reply a tool delivers, through the real door
(`_send_and_wait`) and the real last wrappers (`call_tool`: scrub, clean, the tools' prefix, the cut to size)."""
import asyncio
import glob
import json
import os
import re

import pytest

import mcp_server as M
import program_text as T
import redesign as R
import shown
from tools import DISCOVER_WHATS

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE = os.path.join(HERE, "..", "..", "bridge")
ME, HIM = 39445, 38660
SAYS = "The program gave this one a weight of 471147 today"

needs_source = pytest.mark.skipif(not os.path.isdir(os.path.join(BRIDGE, "src")), reason="the bridge's source is not here")


def source() -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(BRIDGE, "src", "*.cpp")) + glob.glob(os.path.join(BRIDGE, "include", "*.h"))):
        with open(p, encoding="utf-8", errors="replace") as fh:
            out[os.path.basename(p)] = fh.read()
    return out


def text_keys(files: dict) -> dict:
    """{key: [what is written under it]} for every key a text is written under: the last `key(...)` before each
    value_string, and the keys of the objects written out as one string. A text whose key is not found counts under ""."""
    out: dict = {}
    for name, src in files.items():
        at = [(m.start(), m.group(1)) for m in re.finditer(r'\bkey\(\s*"(\w+)"', src)]
        for m in re.finditer(r"\bvalue_string\(", src):
            before = [k for p, k in at if p < m.start()]
            end = src.find(";", m.end())
            out.setdefault(before[-1] if before else "", []).append(src[m.end():end])
        for m in re.finditer(r'\\"(\w+)\\":\s*\\"([^"\\]*)', src):
            out.setdefault(m.group(1), []).append(m.group(2))
    return out


@needs_source
def test_a_sentence_under_any_key_of_the_bridge_goes_no_further_than_the_door():
    keys = text_keys(source())
    assert len(keys) > 300 and {"engine_result", "reason", "detail", "hint", "note", "method", "warning"} <= set(keys)
    for action in ("send_decision", "query_character", "script_action", "query_intent_results"):
        for k in keys:
            if T.is_name(k) or k in T.WINDOW_WORDS or (action == "query_intent_results" and k == "detail"):
                continue
            for reply in ({k: SAYS}, {"results": [{k: SAYS}]}, {"result": {k: [SAYS]}}):
                got = T.at_the_door(action, {"success": True, **reply})
                kept = action == "script_action" and k in T.LOG_LINES
                assert ("471147" in json.dumps(got)) is kept, (action, k, got)


@needs_source
def test_what_stands_under_a_names_key_is_no_sentence_of_the_program():
    """The keys that pass a sentence are written with names and tooltips: never with a message of the program."""
    program = re.compile(r"engine_message|engine_msg|console_output|rejection_reason|exception|inner\.c_str|strerror")
    keys = text_keys(source())
    named = [k for k in keys if T.is_name(k)]
    assert len(named) > 30
    bad = [(k, w) for k in named for w in keys[k] if program.search(w)]
    assert not bad, bad


@needs_source
def test_each_sentence_we_say_again_is_still_one_of_the_bridges():
    flat = re.sub(r'"\s*\n\s*"', "", "\n".join(source().values()))
    assert not [a for a in (*(a for a, _ in T.SAID), *T.NOT_FOUND) if a not in flat]


def test_the_program_is_told_by_its_code():
    assert T.code("Decision mint_coins does not fulfill ai_potential with 471147") == "ai_potential_not_met"
    assert T.code("target_required") == "target_required" and T.code("title_not_offered:77") == "title_not_offered:77"
    assert T.code("scheme_call_crashed: at 471147 in x") == "scheme_call_crashed" and T.code(SAYS) == T.REFUSED
    assert T.code("character not found") == "character not found"
    ask = "decision_option_required: the options open now: "
    assert T.code(ask + "a, b") == ask + "a, b" and T.code(ask + SAYS) == "decision_option_required"
    for ask in ("decision_option_not_open: the options open now: ", "decision_no_option_open: shown but not open now: "):
        assert T.code(ask + "a, b") == ask + "a, b" and T.code(ask + SAYS) == ask.split(":")[0]
        assert R.map_raw_reason(ask + "a, b", summary=ask + "a, b")["gate"] == "target_ineligible"
    assert T.code((ask + "option_one, " * 40)[:250]).endswith("option_one, and more")
    assert T.code("decision_conditions_not_met: You must be Landed") == "decision_conditions_not_met: You must be Landed"
    assert T.code("decision_conditions_not_met: ai_will_do 471147") == "decision_conditions_not_met"
    takes = [T.at_the_door("script_action", {"takes": x}).get("takes") for x in ("10 months", "1 year and 2 months", "3 of 471147")]
    assert takes == ["10 months", "1 year and 2 months", None]
    assert R.map_raw_reason(SAYS, summary=SAYS)["gate"] == "engine_refused"
    assert "471147" not in json.dumps(R.map_raw_reason(SAYS, summary=SAYS))


def test_the_windows_words_pass_and_the_programs_talk_under_their_key_does_not():
    row = {"action_name": "gift_interaction", "status": "rejected", "detail": "Missing 40 gold"}
    done = T.at_the_door("query_intent_results", {"results": [
        row, {**row, "detail": "ai_accept -25.00: Will refuse"}, {**row, "detail": '{"scheme":"murder","owner_id":7}'},
        {**row, "detail": "currency=gold cost=40000000 have=1250000"},
        {"action_name": "decision", "status": "rejected", "detail": "Character cannot afford decision, weight 471147",
         "rejection_reason": "Character cannot afford decision, weight 471147"},
        {"action_name": "decision", "status": "success", "detail": "Took decision. ai_will_do was 471147"}]})["results"]
    assert done[0]["detail"] == "Missing 40 gold"
    assert done[1]["detail"].endswith(": Will refuse") and "-25.00" in done[1]["detail"] and "ai_" not in done[1]["detail"]
    assert "detail" not in done[2] and done[3]["detail"] == "the price is 400 gold, you hold 12.5"
    assert "detail" not in done[4] and done[4]["rejection_reason"] == "cannot_afford"
    assert done[5] == {"action_name": "decision", "status": "success"}


def test_of_a_scripts_log_only_the_windows_sentence_is_told():
    log = ["run_interaction effect [ Interaction cannot be sent. Reason: He is at war", f"can_declare_war trigger [ {SAYS}", "x"]
    assert T.game_log_words(log) == ["He is at war"]


# ── through a tool ───────────────────────────────────────────────────────────────────────────────────────────

CONTAINERS = ("results", "wars", "members", "titles", "types", "factions", "schemes", "decisions", "laws", "council", "armies",
              "heirs", "characters", "alliances", "building_types", "pending", "picks", "cbs", "rows", "claims", "companies")
MARKER = {"guard": "refused", "token": "t1", "script_log_channel": "open", "debug_log_offset": 0, "error_log_offset": 0}


@pytest.fixture
def planted(monkeypatch):
    """A bridge that writes the sentence under every key it writes a text under, at the top and in each row."""
    keys = [k for k in text_keys(source()) if not T.is_name(k) and k not in T.WINDOW_WORDS and k not in ("action_name", "action")]
    says = {k: SAYS for k in keys}
    ok = {"it": True}

    async def raw(state, action, params, timeout=0):
        p = params or {}
        if action == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        who = p.get("character_id") or ME
        if action == "query_character":
            return {"success": True, "id": who, "alive": True, "gold": 500.0, "prestige": 900.0,
                    "piety": 90.0, "age": 30, "is_ai": True, "primary_title_id": 77, "ruler_tier": 3, **{k: SAYS for k in ("note", "hint")}}
        row = {**says, "action_name": "decision", "id": 7, "character_id": ME, "war_id": 5, "title_id": 77, "status": "rejected"}
        return {**says, **MARKER, "success": ok["it"], "action": action, "action_name": "decision", "id": who, "character_id": who,
                "errors": [SAYS], "marks": [SAYS], **({"reason": ""} if ok["it"] else {}), "status": "" if ok["it"] else "failed",
                "error": "" if ok["it"] else SAYS, **{c: [row] for c in CONTAINERS if c not in p}}

    async def at_once(*a, **k):
        return None
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(R, "_SLEEP", at_once)
    st = M.BridgeState()
    st.connected, st.mock_mode = True, False
    st._client = type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_get_state", lambda: st)
    monkeypatch.setenv("CK3_TOOL_PREFIX", "mcp__ck3__")
    shown.reset()
    return ok


ARGS = {"mint_title": {"title_key": "d_munster"}, "take_decision": {"decision": "convert_to_local_culture_decision"},
        "interact": {"interaction": "gift_interaction", "target_id": HIM}, "change_law": {"law": "crown_authority_1"},
        "council_task": {"task": "task_collect_taxes"}, "lifestyle": {"focus": "stewardship_wealth_focus"},
        "build": {"building": "castle_02", "location_id": 88}, "men_at_arms": {"maa_type": "light_footmen"},
        "hire_merc": {"company_id": 3}, "scheme": {"scheme": "sway", "target_id": HIM},
        "make_peace": {"war_id": 5, "terms": "white_peace"}, "call_ally": {"war_id": 5, "ally_id": HIM},
        "join_war": {"war_id": 5}, "cancel_pending": {"request_id": "r1"}, "faction": {"action": "create", "faction_type": "independence_faction"},
        "end_war": {"enemy_id": HIM, "terms": "we_win", "check": True}, "event_rule": {"op": "list"},
        "gold_reserve": {"amount": 100}, "ai_veto": {"what": "build", "on": True}, "host_activity": {"activity": "feast"}}
CALLS = ([("do", {"intent": i, "args": ARGS.get(i, {})}) for i in R.INTENTS]
         + [("do", {"action_class": c}) for c in getattr(R, "ACTION_CLASSES", ())]
         + [("inspect", {"subject": s, "target_id": HIM}) for s in R.INSPECT_SUBJECTS]
         + [("discover", {"what": w}) for w in DISCOVER_WHATS]
         + [("observe", {"depth": d}) for d in ("full", "summary", "news")]
         + [("cbs", {"target_id": HIM}), ("plan_war", {}), ("session", {"action": "whoami"}),
            ("declare_war", {"declare_args": {"target_id": HIM, "cb": "claim_cb", "cb_title_id": 77}})])


@needs_source
@pytest.mark.parametrize("answers", [True, False], ids=["the bridge did it", "the bridge refused"])
def test_the_programs_sentence_is_in_no_delivered_reply(planted, answers, caplog):
    planted["it"] = answers

    async def every():
        out = {}
        for name, args in CALLS:
            try:
                got = await asyncio.wait_for(M.mcp.call_tool(name, args), 60)
            except asyncio.TimeoutError:
                got = "timed out"
            out[name + " " + json.dumps(args)] = str(got)
        return out
    replies = asyncio.run(every())
    leaks = {k: v[max(0, v.index("471147") - 200):v.index("471147") + 40] for k, v in replies.items() if "471147" in v}
    assert not leaks, leaks
    assert len(replies) == len(CALLS) >= 90 and sum("timed out" == v for v in replies.values()) == 0
    # a reply that is only a wrong call or a failure of ours proves nothing: most must have come from the bridge's answer
    broken = [k for k, v in replies.items() if "server_error" in v or "invalid_argument" in v]
    assert len(broken) < len(replies) / 3, broken


@needs_source
def test_a_decision_taken_says_so_and_no_more(planted, monkeypatch):
    env = json.loads(json.dumps(asyncio.run(R.do_impl(M._get_gateway(), intent="take_decision", character_id=ME,
                                                      args={"decision": "convert_to_local_culture_decision"}))))
    assert "engine_result" not in json.dumps(env) and "471147" not in json.dumps(env)
    if env["ok"]:
        assert env["result"]["taken"] is True


@needs_source
def test_CONTROL_without_the_door_the_sentence_is_delivered(planted, monkeypatch):
    monkeypatch.setattr(T, "at_the_door", lambda action, reply: reply)
    got = str(asyncio.run(M.mcp.call_tool("do", {"intent": "council_task", "args": ARGS["council_task"]})))
    assert "471147" in got
