"""A read that failed is said, never told as \"there is none\"; and worlds that differ only in what is hidden read alike."""
import asyncio
import json
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import mcp_server as M  # noqa: E402
import parity_reads as P  # noqa: E402
import redesign as R  # noqa: E402

ME, HIM, THIRD = 39445, 38660, 70003
FAULT = {"success": False, "error": "memory_access_fault", "reason": "memory_access_fault", "degraded": True}
SAYS_UNREAD = re.compile(r"did not (read|answer|come back)|not read|unread|fault|ask again", re.I)


def _person(cid):
    mine = cid == ME
    return {"success": True, "id": cid, "name": "Murchad" if mine else "Him", "alive": True, "age": 35, "is_female": False,
            "gold": 900.0, "prestige": 900.0, "piety": 900.0, "is_ai": True, "has_realm": True, "liege_id": 0,
            "top_liege_id": cid, "ruler_tier": 3, "primary_title_id": 5, "primary_title_key": "d_munster",
            "culture_id": 3, "faith_id": 4, "house_id": 7 if mine else 20, "dynasty_id": 8 if mine else 21,
            "spouses": [], "children": [], "traits": []}


def _scheme(sid, owner, target, exposed, secret=True):
    return {"scheme_id": sid, "type": "murder" if secret else "sway", "category": "hostile" if secret else "personal",
            "is_secret": secret, "exposed": exposed, "owner_id": owner, "schemer_id": owner, "target_id": target,
            "progress": 40, "success_chance": 60, "agents": [{"id": THIRD}]}


class Bridge:
    """Answers by action from `world`; everything else is an empty success."""

    def __init__(self, world):
        self.world, self.sent = world, []

    async def raw(self, state, action, params, timeout=0):
        p = dict(params or {})
        self.sent.append((action, p))
        if action in self.world:
            r = self.world[action]
            return json.loads(json.dumps(r(p) if callable(r) else r))
        if action == "get_bridge_state":
            return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME,
                                                   "claimed_character_ids": [ME]}]}
        if action == "get_tick_info":
            return {"success": True, "game_date": "1070.1.1", "paused": True}
        if action == "query_character":
            return _person(int(p.get("character_id") or ME))
        return {"success": True}


def ask(monkeypatch, world, tool, args):
    b = Bridge(world)
    st = M.BridgeState()
    st.connected = True
    st._client = type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", b.raw)
    monkeypatch.setattr(M, "_get_state", lambda: st)
    monkeypatch.setattr(R, "DRAIN_SCHEDULE_S", tuple(0.0 for _ in R.DRAIN_SCHEDULE_S))
    out = asyncio.run(M.mcp.call_tool(tool, args))
    parts = out[0] if isinstance(out, tuple) else out
    return "".join(getattr(c, "text", "") for c in parts), b.sent


# ── pairs of worlds ───────────────────────────────────────────────────────────
def _hidden(there: bool) -> dict:
    """The same world, with or without: unexposed schemes against the seat and a third, an open one against the seat,
    a hook a stranger holds on a stranger."""
    plots = [_scheme(5, HIM, ME, False), _scheme(6, HIM, THIRD, False), _scheme(7, HIM, ME, False, False)] if there else []

    def incoming(p):
        rows = [*plots, _scheme(8, 70009, ME, True)]
        return {"success": True, "character_id": p.get("character_id"), "total_schemes": len(rows), "incoming_schemes": rows}

    def schemes(p):
        rows = plots if p.get("character_id") == HIM else [_scheme(9, ME, HIM, False)]
        return {"success": True, "character_id": p.get("character_id"), "total_schemes": len(rows), "schemes": rows}

    def inits(p):
        return {"success": True, "total_recorded": 3 + len(plots), "current_tick": 5000, "scheme_inits": [
            {"tick": 1000 + s["scheme_id"], "scheme_id": s["scheme_id"], "scheme_type": s["type"], "owner_id": s["owner_id"],
             "target_type": "character", "target_ref": s["target_id"]} for s in plots]}

    def hooks(p):
        rows = [{"other_id": THIRD, "direction": "held_by_me", "is_strong": True, "backing_secret_ref": 77}] \
            if there and p.get("character_id") == HIM else []
        return {"success": True, "character_id": p.get("character_id"), "hooks": rows, "hook_count": len(rows)}
    return {"query_incoming_schemes": incoming, "query_schemes": schemes, "query_scheme_inits": inits, "query_hooks": hooks}


CALLS = [("query", {"domain": d, "character_id": c}) for d in ("schemes", "incoming_schemes", "scheme_inits", "hooks", "character")
         for c in (ME, HIM)] + \
        [("inspect", {"subject": s, "character_id": c}) for s in ("schemes", "hooks", "threats") for c in (ME, HIM)] + \
        [("observe", {}), ("observe", {"character_id": HIM})]


def _pair(monkeypatch, tool, args):
    return [ask(monkeypatch, _hidden(w), tool, args)[0] for w in (False, True)]


@pytest.mark.parametrize("tool,args", CALLS, ids=[f"{t}-{'-'.join(map(str, a.values()))}" for t, a in CALLS])
def test_no_reply_tells_the_two_worlds_apart(monkeypatch, tool, args):
    without, with_ = _pair(monkeypatch, tool, args)
    assert without == with_


def test_control_the_pair_differs_when_the_door_does_not_filter(monkeypatch):
    """The instrument sees the plots: with the door's per-action filters off, the replies differ."""
    monkeypatch.setattr(P, "received", lambda action, params, reply, *a, **k: reply)
    monkeypatch.setattr(P, "scrub", lambda tool, args, env, seat: env)
    seen = [args for tool, args in CALLS if len(set(_pair(monkeypatch, tool, args))) == 2]
    assert seen


# ── a read that faulted is not an empty world ─────────────────────────────────
@pytest.mark.parametrize("reply", [FAULT, {"status": "error", "error": "cb_query_failed", "cbs": []},
                                   {"status": "ok", "degraded": True, "cbs": []}], ids=["fault", "status-error", "degraded"])
def test_cbs_does_not_call_a_failed_read_no_casus_belli(monkeypatch, reply):
    text, sent = ask(monkeypatch, {"query_cbs_for_target": reply}, "cbs", {"target_id": HIM, "character_id": ME})
    assert "query_cbs_for_target" in [a for a, _ in sent], "the rig never reached the read"
    assert "casus belli on this ruler read empty" not in text


def test_control_cbs_says_so_of_a_whole_empty_answer(monkeypatch):
    text, _ = ask(monkeypatch, {"query_cbs_for_target": {"status": "ok", "cbs": []}}, "cbs", {"target_id": HIM, "character_id": ME})
    assert "casus belli on this ruler read empty" in text


LISTINGS = {"mercenaries": "query_hireable_mercenaries", "council_tasks": "query_fabricate_targets",
            "buildings": "query_building_types"}


@pytest.mark.parametrize("cls", LISTINGS)
def test_a_listing_whose_read_faulted_says_so(monkeypatch, cls):
    text, sent = ask(monkeypatch, {LISTINGS[cls]: FAULT}, "do", {"action_class": cls, "character_id": ME})
    assert LISTINGS[cls] in [a for a, _ in sent]
    d = json.loads(text)
    said = json.dumps([d.get("blocked"), [w for w in d["warnings"] if w["code"] != "merc_price_estimate"]])
    assert d["ok"] is False or SAYS_UNREAD.search(said)


def test_an_unread_dynasty_names_no_head(monkeypatch):
    text, sent = ask(monkeypatch, {"query_dynasty": FAULT}, "succession_plan", {"character_id": ME})
    assert "query_dynasty" in [a for a, _ in sent]
    assert "head (0 is)" not in text


# ── laws ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("law", ["male_only_law", "crowned_law", "bandit_crackdown_law", "camp_purpose_wanderers",
                                 "imperial_bureaucracy_1", "crown_authority_2 ", "x_crown_authority_1"])
def test_a_law_the_bridge_would_set_without_the_games_check_is_not_sent(monkeypatch, law):
    """do_change_realm_law sends only crown/tribal authority and succession laws through CAddLawCommand."""
    _, sent = ask(monkeypatch, {}, "do", {"intent": "change_law", "args": {"law": law}, "character_id": ME})
    assert not [a for a, _ in sent if a in ("change_realm_law", "set_title_law")]


def test_control_a_checked_law_is_sent(monkeypatch):
    _, sent = ask(monkeypatch, {}, "do", {"intent": "change_law", "args": {"law": "crown_authority_2"}, "character_id": ME})
    assert [p["law_name"] for a, p in sent if a == "change_realm_law"] == ["crown_authority_2"]
