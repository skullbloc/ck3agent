"""Two worlds that differ only in what no screen shows read the same to the seat, another way of
writing an id reaches nothing more, and a key the intent does not declare reaches no write."""
import copy
import json

import pytest

import redesign as R
from test_ai_terms import FOURTH, HIM, ME, THIRD, Rig

HIDDEN = [{"stress": 5, "real_father_id": 901, "designated_heir_id": 0, "engine": {"boldness": 1}, "gold": 500.1},
          {"stress": 95, "real_father_id": 902, "designated_heir_id": 802, "engine": {"boldness": 9}, "gold": 500.4}]


def _of(v):
    try:
        return int(float(str(v).strip())) & 0xFFFFFF
    except ValueError:
        return ME


def _person(i, h):
    r = {"id": i, "alive": True, "name": f"N{i}", "gold": 500.0, "faith_key": "catholic", "house_id": 7,
         "dynasty_id": 8, "primary_title_id": i % 1000, "has_realm": True, "ruler_tier": 3, "age": 40, "liege_id": 0,
         "top_liege_id": i, "skills": {"martial": 9, "learning": 5}, "traits": [{"id": 1, "name": "brave"}]}
    return r if i == ME else {**r, **HIDDEN[h]}


def _world(h):
    """The bridge's replies: `h` picks what is hidden of the others."""
    plot = {"type": "murder", "schemer_id": HIM, "owner_id": HIM, "is_secret": True, "exposed": False}

    def raw(a, p):
        cid = _of(p.get("character_id") or p.get("actor_id") or ME) or ME
        if a == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        if a == "query_character":
            return dict(_person(cid, h), success=True)
        if a == "search_characters":
            return {"success": True, "matched": 100 + h, "characters": [_person(x, h) for x in (HIM, THIRD, ME)]}
        if a == "query_schemes":
            return {"success": True, "schemes": [dict(plot, scheme_id=50 + k) for k in range(3 * h)] if cid != ME else []}
        if a == "query_incoming_schemes":
            return {"success": True, "count": 2 * h, "incoming_schemes": [dict(plot, scheme_id=60 + k, target_id=cid) for k in range(2 * h)]}
        if a == "query_scheme_inits":
            return {"success": True, "total_recorded": h, "scheme_inits": [{"owner_id": HIM, "target_id": ME, "scheme_type": "murder"}] * h}
        if a == "query_hooks":
            return {"success": True, "hooks": [{"other_id": THIRD, "direction": "held_by_me"}] * h if cid != ME else []}
        if a == "query_realm":
            return {"success": True, "character_id": cid, "domain_size": 3, "domain_limit": 4, "realm_total_counties": 5,
                    **({} if cid == ME else {"income": 8.0 * h, "vassal_limit": 20 + h})}
        if a == "query_title_succession":
            return {"success": True, "title_id": 5, "current_holder_id": HIM, "heir_count": 5 + 6 * h,
                    "designated_heir_id": 801 * h, "heirs": [{"character_id": 800 + k} for k in range(5 + 6 * h)]}
        if a in ("query_wars", "get_active_wars"):
            return {"success": True, "wars": []}
        if a == "query_war_declarations":
            return {"success": True, "declarations": [], "active_war_count": 9 + h}
        return {"success": True}
    return raw


def _ask(monkeypatch, h, tool, args):
    import mcp_server as M
    rig, world = Rig(monkeypatch), _world(h)

    async def raw(state, action, params, timeout=0):
        return copy.deepcopy(world(action, dict(params or {})))
    monkeypatch.setattr(M, "_send_raw", raw)
    return rig.call(tool, args)


FORMS = (0, ME, HIM, str(HIM), float(HIM), HIM + (1 << 24), str(HIM + (1 << 24)), f" {HIM}", hex(HIM), [HIM])


@pytest.mark.parametrize("who", FORMS, ids=repr)
def test_two_worlds_that_differ_in_what_is_hidden_read_the_same(monkeypatch, who):
    calls = [("inspect", {"subject": s, "character_id": who, "title_id": 5}) for s in R.INSPECT_SUBJECTS]
    calls += [("query", {"domain": d, "character_id": who, "title_id": 5}) for d in (
        "character", "characters", "schemes", "incoming_schemes", "scheme_inits", "hooks", "realm", "title_succession", "war_declarations")]
    calls += [("observe", {"character_id": who}), ("succession_plan", {"character_id": who})]
    for tool, args in calls:
        for _ in range(2 if tool == "observe" else 1):        # what the server remembers of its first reads is not the world's difference
            _ask(monkeypatch, 0, tool, args)
        assert _ask(monkeypatch, 0, tool, args) == _ask(monkeypatch, 1, tool, args), (tool, args)


ACTS = [("interact", {"interaction": "ransom_interaction", "target_id": HIM}),
        ("interact", {"interaction": "arrange_marriage_interaction", "target_id": HIM, "secondary_actor_id": THIRD, "secondary_recipient_id": FOURTH}),
        ("take_decision", {"decision": "convert_to_local_culture_decision"}), ("hire_merc", {"company_id": 3}),
        ("build", {"building": "castle_01", "location_id": 5}), ("lifestyle", {"perk": "organized_muster_rolls_perk"}),
        ("scheme", {"action": "start", "scheme": "murder", "target_id": HIM})]
READS = ("query_", "get_", "search_", "list_")


@pytest.mark.parametrize("intent,args", ACTS, ids=lambda x: x if isinstance(x, str) else "")
def test_a_key_the_intent_does_not_name_reaches_no_write(monkeypatch, intent, args):
    rig = Rig(monkeypatch)
    rig.do(intent, args)
    plain = [x for x in rig.sent if not x[0].startswith(READS)]
    assert plain
    for key in ("actor_id", "character_id", "force", "raw", "template", "params", "skip_validation", "player_actor", "forced", "cb", "law_key"):
        for value in (HIM, "true", {"a": 1}):
            rig.sent.clear()
            rig.do(intent, {**args, key: value})
            assert [x for x in rig.sent if not x[0].startswith(READS)] in ([], plain), (key, value)


def _since(monkeypatch, wars, args, **mine):
    """observe's `since` block, whichever page it is on."""
    import mcp_server as M
    rig, world = Rig(monkeypatch), _world(0)

    async def raw(state, action, params, timeout=0):
        if action == "get_controlled_roster":
            return {"success": True, "roster": [ME]}
        if action == "query_war_declarations":
            return {"success": True, **({} if wars == "lost" else {"declarations": copy.deepcopy(wars[:(params or {}).get("limit") or 64])})}
        got = copy.deepcopy(world(action, dict(params or {})))
        return {**got, **mine} if action == "query_character" and got["id"] == ME else got
    monkeypatch.setattr(M, "_send_raw", raw)
    pages = [rig.call("observe", args)]
    while pages[-1].get("ok") and len(pages) < 9:
        pages.append(rig.call("inspect", {"subject": "more"}))
    text = json.dumps(pages)
    at = text.index('"since": {"mine"') + len('"since": ')
    return json.JSONDecoder().raw_decode(text[at:])[0]


ON_ME = {"war_id": 7, "attacker_id": HIM, "defender_id": ME, "tick": 80}
STRANGERS = [{"war_id": 100 + k, "attacker_id": THIRD, "defender_id": FOURTH, "tick": 90} for k in range(25)]


def test_a_war_on_the_seat_is_in_since(monkeypatch):
    assert [w["war_id"] for w in _since(monkeypatch, STRANGERS[:5] + [ON_ME], {"character_id": ME})["mine"]] == [7]


def test_a_war_on_the_seat_is_in_since_though_more_strangers_wars_are_newer(monkeypatch):
    assert [w["war_id"] for w in _since(monkeypatch, STRANGERS + [ON_ME], {"character_id": ME})["mine"]] == [7]


def test_observe_with_no_id_finds_a_vassal_rulers_own_events(monkeypatch):
    got = _since(monkeypatch, [ON_ME], {}, liege_id=THIRD, top_liege_id=THIRD)
    assert "character_id" in got["matched_on"] and [w["war_id"] for w in got["mine"]] == [7]


def test_a_feed_that_did_not_answer_is_said_so_in_since(monkeypatch):
    since = _since(monkeypatch, "lost", {"character_id": ME})
    assert "war" in since["unread"] and not since["mine"]
    assert "war" not in _since(monkeypatch, [], {"character_id": ME}).get("unread", "")
