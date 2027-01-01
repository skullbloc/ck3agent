"""The axes the seat wrote with set_phase follow it to the heir (news.carry_posture).

The bridge keys its personality lock on the character (bridge/src/personality.cpp) and its handoff carries the
vetoes and the event rules (bridge_init.cpp: ai_veto_carry, event_rules_carry) but no lock, and the server had no
path either (set_phase's reply said auto_repin False): the heir played on his native personality. The gateway
below answers set_ai_personality / get_ai_personality in the bridge's reply shapes, one lock per character.
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import news as N  # noqa: E402
import personality_axes as PA  # noqa: E402
import redesign as R  # noqa: E402

MURCHAD, BRIAN = 31762, 36303
ENGINE_AXES = PA.AXES   # the nine engine bytes (dominance has none: personality.cpp)
NATIVE = {a: 0 for a in ENGINE_AXES}


#: nine values a seat might choose
EXP = {"boldness": 85, "energy": 90, "greed": -20, "rationality": 50, "vengefulness": 30, "compassion": -10,
          "honor": 20, "zeal": 40, "sociability": 30}


def run(c):
    return asyncio.run(c)


class PersGw:
    """set_ai_personality / get_ai_personality as personality.cpp answers them; `refuse` / `drift` break them."""

    def __init__(self, refuse=None, drift=None):
        self.locks, self.writes, self.refuse, self.drift = {}, [], refuse, drift or {}
        self.health = "ok"

    def game(self):
        return {"tick": 1, "game_date": "1072.07.16"}

    async def actor_gate(self):
        return None

    async def write(self, action, params=None):
        p = dict(params or {})
        self.writes.append((action, p))
        if action == "set_ai_personality":
            cid = p.pop("character_id")
            if self.refuse:
                return {"success": False, "reason": self.refuse}
            self.locks.setdefault(cid, {}).update(p)
            back = dict(NATIVE, dominance=0, **self.locks[cid])
            return {"success": True, "action": "set_ai_personality", "character_id": cid,
                    "axes_written": len(p), "axes_retained": 0, "locked": True, "lock_state": "live",
                    "world_epoch": 1, "personality": back}
        return {"success": True, "applied": True, "ai_enabled": True}

    async def read(self, action, params=None):
        cid = (params or {}).get("character_id")
        if action == "query_character":
            return {"id": cid, "alive": True, "name": "seat", "skills": {}, "traits": []}
        if action == "get_ai_personality":
            lock = self.locks.get(cid)
            engine = {a: (lock or NATIVE).get(a, NATIVE[a]) for a in ENGINE_AXES}
            engine.update(self.drift)
            return {"success": True, "action": "get_ai_personality", "character_id": cid,
                    "personality": dict(engine, dominance=0), **({"locked": True} if lock else {}),
                    "lock_state": "live" if lock else "none", "world_epoch": 1, "engine": engine,
                    "gold": 120.0, "prestige": 300.0, "piety": 80.0, "military_strength": 900}
        return {}


def _heir_engine(gw):
    return run(gw.read("get_ai_personality", {"character_id": BRIAN}))["engine"]


def _declare(gw, axes=EXP):
    env = run(R.set_phase_impl(gw, character_id=MURCHAD, overrides=axes))
    assert env["verdict"] == "applied", env
    return env


def test_the_declared_axes_are_written_for_the_heir_and_read_back():
    """RED before: no carry_posture; the heir's engine read his native bytes after the succession."""
    N.reset()
    gw = PersGw()
    _declare(gw)
    row = run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN}))
    genome = EXP
    assert row["carried"] is True and row["axes"] == EXP and row["lock_state"] == "live", row
    assert row["said"] == "your set_phase axes were carried to the heir"
    assert {k: v for k, v in _heir_engine(gw).items() if k in genome} == genome
    # once: a second read of the same change writes nothing more
    n = len(gw.writes)
    assert run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN})) is row and len(gw.writes) == n


def test_CONTROL_without_the_carry_the_heir_reads_his_native_bytes():
    """The non-discriminating half: set_phase alone does not touch the heir (the state the carry repairs)."""
    N.reset()
    gw = PersGw()
    _declare(gw)
    assert _heir_engine(gw) == NATIVE


def test_written_axes_carry_and_steered_ones_are_named_not_carried():
    N.reset()
    gw = PersGw()
    _declare(gw, {"boldness": 70})
    st = run(R.steer_impl(gw, character_id=MURCHAD, personality={"greed": -60}))
    assert st["verdict"] == "applied", st
    row = run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN}))
    assert row["carried"] is True and row["steered_not_carried"] == ["greed"]
    eng = _heir_engine(gw)
    assert eng["boldness"] == 70 and eng["greed"] == PA.GREED_MAX and eng["honor"] == 0
    assert "steer again" in row["note"]


def test_the_heir_carries_it_again_at_his_own_death():
    N.reset()
    gw = PersGw()
    _declare(gw)
    run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN}))
    row = run(N.carry_posture(gw, 0, {"actor_id": BRIAN}, {"actor_id": 5613}))
    assert row["carried"] is True and row["from"] == BRIAN


def test_CONTROL_no_declared_axes_no_row_no_write():
    N.reset()
    gw = PersGw()
    assert run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN})) is None and not gw.writes


def test_axes_the_seat_set_for_the_heir_itself_is_not_overwritten():
    N.reset()
    gw = PersGw()
    _declare(gw)
    run(R.set_phase_impl(gw, overrides={"honor": 40}, character_id=BRIAN))
    n = len(gw.writes)
    assert run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN})) is None and len(gw.writes) == n


def test_a_refused_write_and_a_disagreeing_readback_name_set_phase():
    N.reset()
    gw = PersGw()
    _declare(gw)
    gw.refuse = "not_a_controlled_character"
    row = run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN}))
    assert row["carried"] is False and row["not_carried"] == "not_a_controlled_character"
    assert row["next"] == {"tool": "set_phase", "args": {"overrides": EXP}} and "NOT carried" in row["said"]
    N.reset()
    gw = PersGw(drift={"boldness": 0})
    _declare(gw)
    row = run(N.carry_posture(gw, 0, {"actor_id": MURCHAD}, {"actor_id": BRIAN}))
    assert row["carried"] is False and row["readback_disagrees"]["boldness"] == {"wrote": 85, "read": 0}


def test_the_ruler_change_news_carries_the_posture(monkeypatch):
    """Driven through news.block's ruler_changed branch (the step news the seat reads)."""
    import test_ruler_change_vetoes_and_mint_rows as V

    class Both(V.VetoGw):
        def __init__(self):
            super().__init__({})
            self.p = PersGw()

        async def write(self, action, params=None):
            if action in ("set_ai_personality", "set_character_ai"):
                self.writes.append((action, dict(params or {})))
                return await self.p.write(action, params)
            return await super().write(action, params)

        async def read(self, action, params=None):
            if action == "get_ai_personality":
                return await self.p.read(action, params)
            return await super().read(action, params)

    async def instant(_s=0):
        return None
    monkeypatch.setattr(R, "_SLEEP", instant)
    N.reset()
    gw = Both()
    _declare(gw.p)
    run(N.block(gw, 0, V.snap("1079.11.16", actor=MURCHAD, ai_veto=V.veto_raw(MURCHAD, [])), offers_served=False))
    n = run(N.block(gw, 0, V.snap("1079.12.31", actor=BRIAN, ai_veto=V.veto_raw(BRIAN, [])), offers_served=False))
    pc = n["ruler_changed"]["posture_carried"]
    assert pc["carried"] is True and pc["said"] == "your set_phase axes were carried to the heir"
    assert ("set_ai_personality", dict(EXP, character_id=BRIAN)) in gw.writes
    N.reset()


def test_set_phase_says_the_carry():
    import tool_text as TT
    assert "your heir inherits (steer's axes he does not)" in TT.SET_PHASE and "Nothing re-applies" not in TT.SET_PHASE
    env = _declare(PersGw()) if N.reset() is None else None
    assert env["result"]["auto_repin"] is True
