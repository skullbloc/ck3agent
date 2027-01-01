"""`set_phase` writes nothing outside the calling seat.

THE RULE: set_phase does not touch the world-wide war switch. Seats lose that
lever but can still declare wars directly with declare_war. That removes the
coupling between seats (one seat's phase changing every other ruler's war
declarations); it is disclosed as a change in what seats can do, and runs on
either side of it are not pooled.

WHAT IT USED TO DO. Every phase pin called
`toggle_ai_subsystem(subsystem="DeclareWar")` — ONE engine byte gating offensive
war declarations for EVERY AI ruler in the world. The code labelled it "⚠
WORLD-WIDE blast radius" in its own result, which was honest about a thing that
should not have been on a per-seat verb.

WHY IT MATTERED MORE THAN A BLAST RADIUS:
  - SIX seats called it every cycle in two recorded multi-seat sets; ONE did in a third. So the
    seats of a multi-seat game were coupled through a global byte and were never
    independent — and the coupling itself DIFFERED BY ARM.
  - it is the only ENGINE-ENFORCED declaration lever, so removing it changes
    what a seat can DO, not only what it reads.

THESE TESTS DRIVE THE REAL `set_phase_impl` through a recording gateway, so they
observe the writes the function actually issues rather than reading its source.
A source assertion would pass on a file whose comments still describe the old
behaviour — and ours deliberately do, because the removal needs its reason kept.
"""

import asyncio
import os
import sys

import pytest

#: nine values a seat might choose
GENOME = {"boldness": 85, "energy": 90, "greed": -20, "rationality": 50, "vengefulness": 30, "compassion": -10,
          "honor": 20, "zeal": 40, "sociability": 30}


sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

redesign = pytest.importorskip("redesign")


class RecordingGateway:
    """Every write and read, in order. Nothing is dispatched anywhere."""

    def __init__(self, cid=30853):
        self.writes: list[tuple[str, dict]] = []
        self.reads: list[tuple[str, dict]] = []
        self._cid = cid
        self.health = {"ok": True}

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        self.reads.append((action, dict(params or {})))
        if action == "query_character":
            return {"id": self._cid, "alive": True,
                    "name": "seat", "skills": {"martial": 20}, "traits": []}
        return {}

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        return {"ok": True}

    def game(self):
        return {"tick": 1, "game_date": "1066.09.15"}


def _run(genome=GENOME, cid=30853):
    gw = RecordingGateway(cid)
    env = asyncio.run(redesign.set_phase_impl(gw, overrides=genome, character_id=cid))
    return gw, env


def test_set_phase_NEVER_writes_the_world_wide_DeclareWar_byte():
    """The rule's own row: set_phase never writes the world-wide byte. Driven, not grepped."""
    gw, env = _run()
    actions = [a for a, _ in gw.writes]
    assert "toggle_ai_subsystem" not in actions, (
        "set_phase issued a world-wide write: " + repr(gw.writes))
    assert actions, "the function wrote nothing at all — the test would be vacuous"


def test_TWO_SEATS_WITH_OPPOSITE_AXES_leave_the_global_byte_untouched():
    """The control the rule named. Two seats, opposite values, as seats sharing
    one game do to each other every cycle."""
    gw_a, _ = _run(GENOME, cid=30853)
    gw_b, _ = _run({"boldness": -90, "greed": -1}, cid=35395)
    both = [x for x in gw_a.writes + gw_b.writes if x[0] == "toggle_ai_subsystem"]
    assert not both, f"a world-wide write survived: {both}"
    # and each seat wrote ONLY about its own character
    for gw, cid in ((gw_a, 30853), (gw_b, 35395)):
        foreign = [(act, p) for act, p in gw.writes
                   if "character_id" in p and p["character_id"] not in (0, cid)]
        assert not foreign, f"seat {cid} wrote about another character: {foreign}"


def test_a_named_posture_is_refused_and_says_how_to_name_axes():
    gw = RecordingGateway()
    for kw in ({"phase": "expansion"}, {"phase": "berserk"}, {"phase": "expansion", "overrides": GENOME}):
        env = asyncio.run(redesign.set_phase_impl(gw, character_id=30853, **kw))
        assert env["ok"] is False and "no named postures" in env["blocked"]["summary"], env
        assert "boldness" in env["blocked"]["summary"] and "-100 to 100" in env["blocked"]["summary"]
    env = asyncio.run(redesign.steer_impl(gw, character_id=30853, personality={"expansion": 1}))
    assert env["ok"] is False and "no named postures" in env["blocked"]["summary"], env
    assert gw.writes == []


def test_the_call_writes_the_genome_for_this_seat_and_no_toggle():
    """The per-character subsystem mask (a record the engine
    never read) is deleted. The call is still per-seat, not a no-op: it writes
    this seat's genome."""
    gw, env = _run()
    actions = [a for a, _ in gw.writes]
    assert "set_ai_personality" in actions
    assert not [a for a in actions if "subsystem" in a], actions
    res = (env or {}).get("result") or {}
    assert not [k for k in res if "subsystem" in k or k.startswith("declare_war_")], res


# ── overrides go through the same check steer uses ───────────────────────────

@pytest.mark.parametrize("overrides,needle", [
    ({"CallAllies": False}, "CallAllies"),
    ({"bravery": 50}, "bravery"),
    ({"boldness": "high"}, "boldness='high'"),
    ({"boldness": True}, "boldness=True"),
    ({"boldness": 500}, "boldness=500"),
    ({"greed": -101}, "greed=-101"),
])
def test_bad_overrides_are_refused_and_nothing_is_written(overrides, needle):
    gw = RecordingGateway()
    env = asyncio.run(redesign.set_phase_impl(gw, character_id=30853,
                                              overrides=overrides))
    assert env["ok"] is False and env["blocked"]["gate"] == "invalid_argument"
    assert needle in env["blocked"]["summary"]
    assert gw.writes == [], gw.writes
    # the same words steer refuses with: one check, two callers
    assert redesign.personality_refusal(overrides) in env["blocked"]["summary"]


def test_control_good_overrides_are_written():
    gw = RecordingGateway()
    env = asyncio.run(redesign.set_phase_impl(gw, character_id=30853,
                                              overrides={"boldness": 100, "greed": -100}))
    assert env["ok"] is True
    (_, p), = [w for w in gw.writes if w[0] == "set_ai_personality"]
    assert p["boldness"] == 100 and p["greed"] == -100


class FaultingGateway(RecordingGateway):
    """set_ai_personality answers in a shape the bridge really sends for a write
    that did not run: MEMORY_ACCESS_FAULT_REPLY {"error":"memory_access_fault"}
    (bridge/include/bridge.h; answer_memory_access_fault in the personality
    handlers), or the client's {"status":"sent_no_confirmation"} on a timeout
    (mcp_server.py _action_bridge)."""

    def __init__(self, reply, cid=30853):
        super().__init__(cid)
        self.reply = reply

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        if action == "set_ai_personality":
            return dict(self.reply)
        return {"success": True, "applied": True, "ai_enabled": True}


def test_a_faulted_personality_write_blocks_the_phase():
    """The personality write is the call. Its fault used to
    become a `personality_write_warning` beside verdict applied. RED without the rule."""
    gw = FaultingGateway({"error": "memory_access_fault"})
    env = asyncio.run(redesign.set_phase_impl(gw, overrides=GENOME, character_id=30853))
    assert env.get("verdict") == "rejected" and env.get("ok") is False, env
    assert env["blocked"]["raw_reason"] == "memory_access_fault", env["blocked"]
    assert [a for a, _ in gw.writes] == ["set_ai_personality"], "nothing more is written"


def test_an_unconfirmed_personality_write_is_not_applied():
    gw = FaultingGateway({"status": "sent_no_confirmation", "action": "set_ai_personality"})
    env = asyncio.run(redesign.set_phase_impl(gw, overrides=GENOME, character_id=30853))
    assert env.get("verdict") != "applied", env
    assert env["blocked"]["gate"] == "confirmation_pending", env["blocked"]
