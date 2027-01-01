"""Which interactions a seat may ask about, in what order the answers come, and what is said when its own reads fail. Through
the real tools with a fake bridge."""
import asyncio
import json

import pytest

import mcp_server as M
import parity_reads as P
import redesign as R
from test_parity_own_ai_and_release import ACTS, HIM, ME, Bridge, ask


def test_the_open_interactions_are_the_ones_the_bridge_sends_to_a_named_person():
    # convert_at_war: his own AI decides it, on his own zeal, faith and war alone; a seated game ended a holy war with it
    assert P.OPEN_INTERACTIONS == (R.DIRECT_DISPATCH_INTERACTIONS - {"befriend_interaction", "seduce_interaction"}) \
        | {"convert_at_war_interaction"}


CONVERT = "convert_at_war_interaction"


class HolyWars(Bridge):
    """The ruler's own AI: `holy` attack him in a holy war, `foes` in another; it takes the named one if he is among the holy,
    else another of them (ai_eval_hook.cpp score_with_forced_target), or none when `barred`."""
    def __init__(self, holy=(), foes=(), unread=(), barred=False):
        super().__init__()
        self.holy, self.foes, self.unread, self.barred, self.became = holy, foes, unread, barred, None

    def answer(self, a, p):
        super_ = super().answer(a, p)
        if a in self.unread:
            return {"action": a, "success": False, "error": "timeout"}
        if a == "get_active_wars":
            return {"action": a, "success": True, "wars": [{"war_id": n, "attacker_id": f, "defender_id": ME, "is_attacker": False}
                                                           for n, f in enumerate((*self.holy, *self.foes))]}
        if a == "query_trigger_result":
            shown = p.get("target_id") in self.holy
            return {"action": a, "success": True, "results": [{"slot": n, "name": "x", "present": True, "result": shown or n > 0}
                                                              for n in range(5)]}
        if a == "send_interaction":                 # as recorded: queued, and the drain's word asked for after
            t = p.get("target_id")
            if self.holy and not self.barred:
                self.became = t if t in self.holy else self.holy[0]
            return {"action": a, "success": True, "status": "queued", "intent_request_id": "si_1", "dispatch_id": "si_1"}
        if a == "query_dispatch_result":
            return {"action": a, "success": True, "status": "success", "dispatch_id": "si_1"}
        if a == "query_character" and super_.get("id") == ME:
            return {**super_, "faith_key": f"faith_of_{self.became}" if self.became else "insular_celtic"}
        return super_


def convert(b, monkeypatch, name=CONVERT, target=HIM):
    out = ask(b, ("do", {"intent": "interact", "args": {"interaction": name, "target_id": target}}), monkeypatch=monkeypatch)[0]
    return out, [p for a, p in b.asked if a == "send_interaction"]


def test_the_one_holy_attacker_is_sent_and_the_faith_is_read_back(monkeypatch):
    b = HolyWars(holy=(HIM,), foes=(77,))
    out, went = convert(b, monkeypatch)
    assert went and b.became == HIM and f"faith_of_{HIM}" in out and json.loads(out)["verdict"] == "applied"


def test_a_send_that_changed_no_faith_is_not_called_applied(monkeypatch):
    out, went = convert(HolyWars(holy=(HIM,), barred=True), monkeypatch)
    assert went and json.loads(out)["verdict"] != "applied"


@pytest.mark.parametrize("name", [CONVERT, CONVERT.upper(), "convert_at_war", f" {CONVERT} "])
@pytest.mark.parametrize("world", [dict(holy=(41000,)), dict(holy=(41000, HIM)), dict(holy=(41000,), foes=(HIM,)), dict(foes=(HIM,)),
                                   dict(), dict(holy=(HIM,), unread=("get_active_wars",)),
                                   dict(holy=(HIM,), unread=("query_trigger_result",))])
def test_no_other_faith_is_taken_by_mistake(monkeypatch, world, name):
    b = HolyWars(**world)
    out, went = convert(b, monkeypatch, name)
    assert not went and b.became is None and "othing was sent" in out, out


def test_naming_nobody_sends_nothing(monkeypatch):
    b = HolyWars(holy=(41000,))
    out, went = convert(b, monkeypatch, target=0)
    assert not went and b.became is None


@pytest.mark.parametrize("name", ["blackmail_interaction", "share_known_secrets_interaction", "purchase_truce_interaction",
                                  "educate_child_interaction", "choose_favorite_interaction", "no_such_interaction"])
def test_any_other_interaction_is_neither_checked_nor_sent(monkeypatch, name):
    for call in (("discover", {"what": "trigger_result", "interaction_type": name, "target_id": HIM}),
                 ("discover", {"what": "interaction_validity", "interaction": name.removesuffix("_interaction"), "target_id": HIM}),
                 ("discover", {"what": "acceptance", "interaction_type": name, "target_id": HIM}),
                 ("do", {"intent": "interact", "args": {"interaction": name, "target_id": HIM}})):
        b = Bridge()
        out = ask(b, call, monkeypatch=monkeypatch)[0]
        assert not [x for x in b.asked if x[0] in ACTS] and "Nothing was sent" in out, (call, b.asked)


def trig(shown, rest=True, first=True):
    rows = [{"slot": 0, "name": "is_valid", "present": True, "result": shown}] if first else []
    return {"success": True, "results": rows + [{"slot": s, "name": "x", "present": True, "result": rest} for s in (1, 2, 3, 4, 5, 6)]}


def test_what_is_not_shown_has_no_other_answer():
    # 00_blackmail_interactions.txt: is_shown needs a secret the actor knows, is_valid only one that exists
    p = {"interaction_type": "gift_interaction", "target_id": HIM, "actor_id": ME}
    a, b = (P.received("query_trigger_result", p, trig(False, rest=r), (ME,)) for r in (True, False))
    assert a == b and [r["slot"] for r in a["results"]] == [0] and a["results"][0]["name"] == "is_shown"
    a, b = (P.received("query_trigger_result", p, trig(None, rest=r, first=False), (ME,)) for r in (True, False))
    assert a == b and a["results"] == []
    whole = P.received("query_trigger_result", p, trig(True, rest=False), (ME,))
    # shown, and one of the conditions behind it says no: this read has no words for it, so which one is not told
    assert [r["name"] for r in whole["results"]] == ["is_shown", "unworded"] and whole["results"][1]["result"] is False
    for slot in (1, 2, 3, 4):
        t = trig(True)
        t["results"][slot]["result"] = False
        assert P.received("query_trigger_result", p, t, (ME,))["results"] == whole["results"], slot
    passed = P.received("query_trigger_result", p, trig(True), (ME,))
    assert [r["slot"] for r in passed["results"]] == [0, 1, 2, 3, 4] and passed["results"][1]["name"] == "is_valid_showing_failures_only"
    # a marriage: that it is not shown can rest on a mark no screen shows, so that is not told apart either
    p = dict(p, interaction_type="arrange_marriage_interaction")
    a, b = (P.received("query_trigger_result", p, trig(s, rest=r), (ME,)) for s, r in ((False, True), (True, False)))
    assert a["results"] == b["results"] == [{"name": "unworded", "present": True, "result": False}] and "note" not in a


def test_a_check_refused_as_not_shown_keeps_no_answer():
    row = {"target_id": HIM, "sendable": False, "refused_by": "interaction_not_valid_for_target", "answer": "no", "accept_score": -40}
    p = {"interaction_type": "gift_interaction", "actor_id": ME, "target_id": HIM}
    got = [P.received("query_interaction_check", p, {"result": {"results": [{**row, "failed_check": c}]}}, (ME,))["result"]["results"][0]
           for c in ("is_shown", "is_valid")]
    assert "accept_score" not in got[0] and "answer" not in got[0] and got[1]["accept_score"] == -40


class Dead(Bridge):
    def __init__(self, dead):
        super().__init__()
        self.dead = dead

    def answer(self, a, p):
        if a == self.dead:
            return {"action": a, "success": False, "error": "timeout"}
        if a == "get_active_wars":
            return {"action": a, "success": True, "wars": [], "war_count": 0}
        return super().answer(a, p)


def test_an_own_read_that_failed_is_said(monkeypatch):
    for call in (("observe", {}), ("succession_plan", {})):
        env = json.loads(ask(Dead("get_active_wars"), call, monkeypatch=monkeypatch)[0])
        said = [w for w in env.get("warnings") or [] if w.get("code") == "own_reads_unanswered"]
        assert said and "your open wars" in said[0]["reads"], (call, env)
        well = json.loads(ask(Dead("nothing"), call, monkeypatch=monkeypatch)[0])
        assert not [w for w in well.get("warnings") or [] if w.get("code") == "own_reads_unanswered" and "your open wars" in w["reads"]]


def test_own_wars_unread_give_no_odds():
    class Gw:
        async def read(self, action, params):
            return {} if action == "get_active_wars" else {"military_strength": 5000}
    cs = asyncio.run(R.committed_strength(Gw(), ME))
    assert cs["wars_unread"] and R.war_verdict_left(cs, 5000, {"his_own": 10, "with_allies": 10}).startswith("unknown")


def test_an_unread_strength_is_not_no_soldiers():
    import succession_reads as S

    class Gw:
        async def read(self, action, params):
            return {"success": False, "error": "timeout"}
    assert asyncio.run(S.strength_of(Gw(), ME)) == {}


@pytest.mark.parametrize("dead", ["query_realm_laws", "query_succession", "query_succession_simulation"])
def test_an_own_succession_read_that_answered_an_error_is_said(monkeypatch, dead):
    class B(Bridge):
        def answer(self, a, p):
            return {"action": a, "success": False, "error": "not_found"} if a == dead else super().answer(a, p)
    env = json.loads(ask(B(), ("succession_plan", {}), monkeypatch=monkeypatch)[0])
    said = [w for w in env.get("warnings") or [] if w.get("code") == "own_reads_unanswered"]
    assert not env.get("ok") or (said and M._OWN_CORE[dead] in said[0]["reads"]), env


def test_a_failed_read_that_names_nobody_is_not_called_the_seats_own():
    tok = M._UNREAD.set([])
    try:
        M._note_unread("query_title_hierarchy", {"title_id": 5}, None, [ME])
        assert M._UNREAD.get() == []
        M._note_unread("get_active_wars", {}, None, [ME])
        assert M._UNREAD.get() == ["your open wars"]
    finally:
        M._UNREAD.reset(tok)
