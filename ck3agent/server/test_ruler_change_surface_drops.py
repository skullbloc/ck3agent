"""What the seat committed and the server enforces between turns, surfaced in the news at the ruler change.

1. an exception in a carry (news.carry_*) names that carry and the rest of the news is still produced: it made the
   whole turn's news unread, and the baseline had already moved, so the ruler change was never reported again;
2. steer with no set_phase: nothing is carried, and posture_carried now says so (steered_not_carried);
3. a gold_reserve the old ruler held is not carried: gold_reserve_not_carried names the amount and the call.

The CONTROLs run the same scenario on the earlier news.py (pinned by blob SHA, loaded under another
module name) and show the defect; they skip when the blob is not in the checkout (a shallow clone)."""
import asyncio
import importlib.util
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import news as N  # noqa: E402
import redesign as R  # noqa: E402
import test_posture_carried_to_heir as P  # noqa: E402
import test_ruler_change_vetoes_and_mint_rows as V  # noqa: E402

MURCHAD, BRIAN = P.MURCHAD, P.BRIAN
#: the earlier news.py, without the surface rows
PRE_FIX_NEWS_BLOB = "0a3710214ce8cbc444b959087c7989877bde47e5"


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _instant(monkeypatch):
    async def instant(_s=0):
        return None
    monkeypatch.setattr(R, "_SLEEP", instant)
    N.reset()
    yield
    N.reset()


class Gw(V.VetoGw):
    """The veto table and the personality lock; `boom` makes every write raise."""

    def __init__(self, boom=False):
        super().__init__({})
        self.p, self.boom = P.PersGw(), boom

    async def write(self, action, params=None):
        if self.boom:
            raise RuntimeError("socket closed mid-write")
        if action in ("set_ai_personality", "set_character_ai"):
            self.writes.append((action, dict(params or {})))
            return await self.p.write(action, params)
        return await super().write(action, params)

    async def read(self, action, params=None):
        if action == "get_ai_personality":
            return await self.p.read(action, params)
        return await super().read(action, params)


def budget(reserved_max):
    return {"success": True, "buckets": {"reserved": float(reserved_max), "war_chest": 0.0, "long_term": 0.0,
                                         "short_term": 0.0}, "reserved_max": reserved_max}


def news_of(mod, gw, **kw):
    first = run(mod.block(gw, 0, V.snap("1079.11.16", actor=MURCHAD,
                                         ai_veto=V.veto_raw(MURCHAD, list(kw.get("old_vetoes", ("law",)))),
                                         **({"ai_budget": kw["old_budget"]} if kw.get("old_budget") else {})),
                          offers_served=False))
    assert first is not None
    return run(mod.block(gw, 0, V.snap("1079.12.31", actor=BRIAN, ai_veto=V.veto_raw(BRIAN, []),
                                       **({"ai_budget": kw["new_budget"]} if kw.get("new_budget") else {})),
                         offers_served=False))


def pre_fix_news():
    """The earlier news.py, as a module of its own (its own memo tables), or a skip when the blob is absent."""
    try:
        src = subprocess.run(["git", "cat-file", "blob", PRE_FIX_NEWS_BLOB], cwd=HERE, capture_output=True,
                             check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"pre-fix blob {PRE_FIX_NEWS_BLOB} not in this checkout")
    path = os.path.join(HERE, "_prefix_news_control.py")
    spec = importlib.util.spec_from_loader("_prefix_news_control", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__file__ = path
    exec(compile(src, path, "exec"), mod.__dict__)  # noqa: S102
    mod.reset()
    return mod


# ── 1. an exception in a carry ────────────────────────────────────────────────

def _boom_after_declare():
    gw = Gw()
    P._declare(gw.p)                 # a declared phase for the old ruler (the posture carry will write)
    gw.boom = True                   # every write raises from here on: the ruler change's carries
    return gw


def test_a_carry_that_raises_is_named_and_the_rest_of_the_news_is_produced():
    gw = _boom_after_declare()
    n = news_of(N, gw)
    rc = n["ruler_changed"]
    assert (rc["from"], rc["to"]) == (MURCHAD, BRIAN)
    pc = rc["posture_carried"]
    assert pc == {"carried": False, "not_carried": "exception: RuntimeError",
                  "next": {"tool": "set_phase", "args": {"overrides": P.EXP}}}, pc
    av = rc["ai_veto_carried"]
    assert av["carried"] is False and av["not_carried"] == "exception: RuntimeError"
    assert av["next"] == N.ai_veto_call("law")
    # the rest of the news is there: the briefing and the diff blocks after the carries
    assert "briefing" in rc and "since" in n and "wars_started" in n and "claims_gained" in n
    # not memoised: the next read of the same change tries the carry again
    assert (0, BRIAN) not in N._POSTURE_CARRIED and (0, BRIAN) not in N._VETO_CARRIED


def test_CONTROL_before_the_fix_a_raising_carry_takes_the_whole_news():
    old = pre_fix_news()
    gw = _boom_after_declare()
    old._DECLARED_POSTURE.update(N._DECLARED_POSTURE)      # the declaration went to the live module
    with pytest.raises(RuntimeError):
        news_of(old, gw)


# ── 2. steer with no set_phase ────────────────────────────────────────────────

def _steer_only():
    gw = Gw()
    st = run(R.steer_impl(gw.p, character_id=MURCHAD, personality={"greed": -60, "boldness": 70}))
    assert st["verdict"] == "applied", st
    return gw


def test_steered_axes_with_no_phase_are_named_at_the_ruler_change():
    gw = _steer_only()
    pc = news_of(N, gw)["ruler_changed"]["posture_carried"]
    assert pc["carried"] is False and pc["steered_not_carried"] == ["boldness", "greed"]
    assert pc["next"] == {"tool": "steer", "args": {}}
    assert not any(a == "set_ai_personality" and p.get("character_id") == BRIAN for a, p in gw.writes)


def test_CONTROL_before_the_fix_steer_alone_says_nothing():
    old = pre_fix_news()
    gw = _steer_only()
    old.note_steer(MURCHAD, ["greed", "boldness"])         # what steer_impl told the live module
    assert "posture_carried" not in news_of(old, gw)["ruler_changed"]


# ── 3. gold_reserve at the succession ─────────────────────────────────────────

def test_the_old_rulers_reserve_not_held_by_the_new_one_is_named():
    n = news_of(N, Gw(), old_vetoes=(), old_budget=budget(400), new_budget=budget(0))
    row = n["ruler_changed"]["gold_reserve_not_carried"]
    assert row == {"was": 400, "next": {"tool": "do", "args": {"intent": "gold_reserve", "args": {"amount": 400}}}}


def test_a_reserve_the_new_ruler_holds_or_none_before_says_nothing():
    assert "gold_reserve_not_carried" not in news_of(N, Gw(), old_vetoes=(), old_budget=budget(400),
                                                     new_budget=budget(400))["ruler_changed"]
    N.reset()
    assert "gold_reserve_not_carried" not in news_of(N, Gw(), old_vetoes=(), old_budget=budget(0),
                                                     new_budget=budget(0))["ruler_changed"]


def test_CONTROL_before_the_fix_the_reserve_drops_silently():
    old = pre_fix_news()
    n = news_of(old, Gw(), old_vetoes=(), old_budget=budget(400), new_budget=budget(0))
    assert "gold_reserve_not_carried" not in n["ruler_changed"] and "budget" not in n


def test_the_rows_stay_on_page_one():
    """ruler_changed is kept whole on observe's first page (reply_fit SPECS observe keep)."""
    import reply_fit as RF
    assert "news.ruler_changed" in RF.SPECS["observe"]["keep"]


# ── 4. a queued write the game rejected later ─────────────────────────────────

class DispatchGw(Gw):
    """query_dispatch_result answered from `verdicts` ({intent_id: row}); an id not in it is still queued."""

    def __init__(self, verdicts):
        super().__init__()
        self.verdicts, self.dispatch_reads = verdicts, 0

    async def read(self, action, params=None):
        if action == "query_dispatch_result":
            self.dispatch_reads += 1
            return self.verdicts.get((params or {}).get("dispatch_id"), {"status": "pending"})
        return await super().read(action, params)

    async def read_many(self, calls):
        return [await self.read(a, p) for a, p in calls]


def _queue(intent_id, intent="arrange_marriage", actor=MURCHAD):
    """A write reply that said pending, through the one envelope every pending reply is built by."""
    env = R.envelope("do", verdict="pending", actor={"id": actor}, result={"intent": intent},
                     pending=R.write_pending("next_pass", game_date_at_submit="1079.11.01", intent_id=intent_id))
    assert env["pending"]["intent_id"] == intent_id


def _read(mod, gw, date):
    return run(mod.block(gw, 0, V.snap(date, actor=MURCHAD, ai_veto=V.veto_raw(MURCHAD, [])), offers_served=False))


def test_a_pending_write_rejected_later_is_named_once_in_the_news():
    gw = DispatchGw({})
    _read(N, gw, "1079.11.16")
    _queue("i-7")
    _queue("i-8", intent="council_task")
    n = _read(N, gw, "1079.12.01")
    assert "writes_resolved" not in n                       # both still queued
    gw.verdicts["i-7"] = {"status": "rejected", "rejection_reason": "target_refused"}
    gw.verdicts["i-8"] = {"status": "success"}
    n = _read(N, gw, "1079.12.16")
    assert n["writes_resolved"] == [
        {"id": "i-7", "intent": "arrange_marriage", "verdict": "rejected", "reason": "target_refused"},
        {"id": "i-8", "intent": "council_task", "verdict": "applied"}]
    k = gw.dispatch_reads
    assert "writes_resolved" not in _read(N, gw, "1079.12.31") and gw.dispatch_reads == k   # once; nothing re-read


def test_the_rows_are_bounded_and_the_rest_counted():
    gw = DispatchGw({})
    _read(N, gw, "1079.11.16")
    for i in range(N.WRITES_RESOLVED_MAX + 3):
        _queue(f"i-{i}")
        gw.verdicts[f"i-{i}"] = {"status": "rejected", "rejection_reason": "x"}
    n = _read(N, gw, "1079.12.01")
    assert len(n["writes_resolved"]) == N.WRITES_RESOLVED_MAX
    assert n["writes_resolved_more"] == {"count": 3, "next": {"tool": "inspect", "args": {"subject": "pending"}}}
    import reply_fit as RF
    assert "news.writes_resolved" in RF.SPECS["observe"]["keep"]


def test_CONTROL_before_the_fix_a_later_rejection_never_reaches_the_news():
    old = pre_fix_news()
    gw = DispatchGw({})
    _read(old, gw, "1079.11.16")
    _queue("i-7")
    gw.verdicts["i-7"] = {"status": "rejected", "rejection_reason": "target_refused"}
    n = _read(old, gw, "1079.12.01")
    assert "writes_resolved" not in n and gw.dispatch_reads == 0
