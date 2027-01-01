"""frame_routing.py — WHOSE ANSWER IS THIS? ONE DECLARATION.

THE HAZARD, in the bridge's own words (bridge/src/ipc_server.cpp:1507):

    "Queue for on_tick. The drained response is broadcast (game thread has no
     send target); the originating client matches it by request_id."

So on this socket `request_id` IS THE ONLY DISCRIMINATOR between a reply to you
and a reply to somebody else, and the failure mode when a reader does not use it
is not an error. MEASURED: a client that handshook and then SENT NOTHING AT ALL
received five well-formed `type:"result"` frames in 45 seconds — real ticks,
real game dates, full payloads — every one carrying the arm agent's request_id
and a `bridge_record.session_id` naming the agent's session. The bytes are at
`scripts/fixtures/request_id/crossed_frames.json`.

A reader that takes "the first frame that is not a ping" gets a plausible answer
to a question it did not ask, with every field in it real. That is the
confident-wrong-answer family, and on this socket it is the DEFAULT behaviour of
the obvious client.

WHY THIS FILE EXISTS RATHER THAN A FIXED COMPARISON IN EACH READER
=================================================================
This project's one-contract rule: WHERE TWO IMPLEMENTATIONS MUST AGREE ON A
RULE, THE RULE LIVES IN ONE DECLARATION AND BOTH ANSWER TO IT — the same reason
`bridge/include/registered_speed.h` and `scripts/registered_speed.py` exist, and
the reason an earlier defect happened when two resolvers of one value drifted. Two correct
comparisons written twice are two things to keep in agreement.

AND COUNTING IS NOT DECORATION. A guard that silently drops a crossed frame
fixes the reading and destroys the evidence that anything was ever crossed. The
count is how "this reader looked and nothing crossed" becomes a statement that
can be made at all — which is the difference between an axis that agrees and an
axis nothing measured.

THREE STATES, NEVER TWO
=======================
    key ABSENT   this reader predates the counter. NOTHING IS SAID. A coverage
                 gap, and never "zero".
    0            the reader looked, and no frame was refused.
    N            N frames were refused, with who they belonged to.

Collapsing ABSENT into 0 retro-labels every earlier reader as having looked and
seen nothing — the defect every witnessed axis in this tree names, and the one
an experiment seat nearly shipped once. `report()` returns `None` for a router
that never ran, and a caller must publish the absence rather than a zero.

WHAT A NON-ZERO COUNT IS, AND IS NOT. It is a fact about the INSTRUMENT, not
about the episode: it says this reader was handed somebody else's frame and
refused it, which is the guard WORKING. It is not by itself an invalidity. It
makes a different question askable — whether an unguarded reader ever took one —
and that question is not answered here.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

#: The frame field that carries the correlation id, and the one the bridge's own
#: comment names. Spelled once.
REQUEST_ID = "request_id"

#: The field naming the session a queued response was executed for. Present on
#: broadcast results and the second, independent way to see a crossed frame —
#: kept because a frame that carries neither is a third thing again.
BRIDGE_RECORD = "bridge_record"
SESSION_ID = "session_id"

#: Frames that are not replies to anything and must NOT be counted as crossed:
#: the ~5 s liveness broadcast and the unsolicited event stream. Counting these
#: would make the counter fire constantly and mean nothing — a number that is
#: always non-zero cannot distinguish the case it exists for.
NON_REPLY_TYPES = ("ping", "tick_start", "observation", "notification",
                   "handshake_ack")


def is_reply_to(frame: Any, request_id: Optional[str]) -> bool:
    """Is `frame` the reply to `request_id`? THE rule, declared once.

    Deliberately strict: a frame with NO request_id is not a reply to anything,
    and `request_id=None` (nothing outstanding) matches nothing at all. Both
    directions of laxness here reintroduce the defect — treating a missing id as
    "probably mine" is exactly how the first hand-rolled reader took the agent's
    county list.
    """
    if not request_id or not isinstance(frame, Mapping):
        return False
    return frame.get(REQUEST_ID) == request_id


def is_non_reply(frame: Any) -> bool:
    """A keepalive or an unsolicited event — not an answer to anybody."""
    return (isinstance(frame, Mapping)
            and frame.get("type") in NON_REPLY_TYPES)


def frame_owner(frame: Any) -> Optional[str]:
    """The session a queued response was executed for, when the frame says."""
    if not isinstance(frame, Mapping):
        return None
    rec = frame.get(BRIDGE_RECORD)
    return rec.get(SESSION_ID) if isinstance(rec, Mapping) else None


class FrameRouter:
    """Holds what is outstanding, refuses everything else, and COUNTS.

    Usage is deliberately small — `expect(rid)` then `accept(frame)` per frame:

        r = FrameRouter(my_session_id)
        r.expect(rid)
        while True:
            f = transport.recv()
            if r.accept(f):        # True  -> it is MINE
                return f
            # False -> a keepalive, an event, or SOMEBODY ELSE'S ANSWER, which
            # has now been counted rather than silently dropped.
    """

    def __init__(self, session_id: Optional[str] = None) -> None:
        self.session_id = session_id
        self._outstanding: Optional[str] = None
        self.refused = 0
        self.refused_by_owner: dict[str, int] = {}
        self.non_replies = 0
        self._ran = False

    def expect(self, request_id: Optional[str]) -> None:
        self._outstanding = request_id
        self._ran = True

    def accept(self, frame: Any) -> bool:
        """True iff this frame answers the outstanding request. Counts the rest."""
        self._ran = True
        if is_reply_to(frame, self._outstanding):
            return True
        if is_non_reply(frame):
            self.non_replies += 1
            return False
        # A REPLY, AND NOT TO US. This is the case the whole module exists for.
        if isinstance(frame, Mapping) and frame.get(REQUEST_ID) is not None:
            self.refused += 1
            owner = frame_owner(frame) or "unknown"
            self.refused_by_owner[owner] = self.refused_by_owner.get(owner, 0) + 1
        else:
            # Neither a reply nor a known non-reply: counted apart, because
            # folding an unrecognised frame into either bucket is how a
            # vocabulary change turns into a silent miscount.
            self.non_replies += 1
        return False

    def report(self) -> Optional[dict]:
        """The three-state record, or None for a router that never ran.

        None IS THE ABSENT STATE and the caller must publish it as an absence —
        not as a zero. A reader that never looked and a reader that looked and
        saw nothing are different facts, and only one of them is evidence.
        """
        if not self._ran:
            return None
        return {
            "refused": self.refused,
            "refused_by_owner": dict(self.refused_by_owner),
            "non_replies": self.non_replies,
            "session_id": self.session_id,
        }
