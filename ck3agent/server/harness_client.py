"""Synchronous bridge client for the experiment harness (meter_lane.py and
the node probes under scripts/).

Wraps ck3agent.server.bridge_client.BridgeClient with a request/response
helper that matches request_id like mcp_server._send_and_wait does, but
runs in a straight-line synchronous loop (no asyncio: its callers are
sequential and need blocking calls).

Moved here from bridge/harness/client.py when the scenario rig was
deleted; the module is unchanged apart from its home. It ships in the toolkit's
public export: the game built on the toolkit imports it (its live port and its
test seat).

Messages that arrive out of order (tick_start, observation, notification)
while we're waiting for a request_id are stashed in `inbox` so callers can
peek at them.
"""

from __future__ import annotations

import os
import socket
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from ck3agent.server.frame_routing import FrameRouter, is_reply_to
from ck3agent.server.instance import windows_endpoint_path
from ck3agent.server.bridge_client import (  # noqa: F401
    BridgeClient,
    BundleProvenanceError,
    HandshakeRefused,
    MODE_CONTROL,
    MODE_OBSERVE,
    SOCKET_PATH,
    world_identity_from_bundle,
)


#: The handshake's agent_version is "harness-<this>": the value the bridge
#: has always logged for this client (it was bridge/harness/__init__.__version__).
HARNESS_VERSION = "0.1.0"


class BridgeUnavailable(RuntimeError):
    """Raised when the instance's bridge socket is missing or refuses connections."""


class BridgeTimeout(TimeoutError):
    """Raised when a request does not get a matching response in time."""


@dataclass
class HarnessClient:
    """Thin sync wrapper around BridgeClient with request_id routing."""

    socket_path: str = SOCKET_PATH
    #: ADR 0001: the Windows bridge's endpoint.json (TCP loopback + token). Taken
    #: from $CK3_BRIDGE_ENDPOINT when not given; unset, the AF_UNIX socket above.
    endpoint: Optional[str] = None
    handshake_on_connect: bool = True
    # --- handshake v2 ---
    # All four default to None, which sends the LEGACY handshake frame
    # unchanged (implicit control session). Set `mode="observe"` for a
    # read-only session; protocol_version then defaults to 2, which is the
    # only version at which the bridge honours `mode`.
    protocol_version: Optional[int] = None
    client_name: Optional[str] = None
    mode: Optional[str] = None
    resume_token: Optional[str] = None
    # The save this client vouches for, as
    # {episode_id, save_sha256, start_date_year}. Read it off the episode
    # bundle with world_identity_from_bundle() — never retype it.
    world_identity: Optional[dict] = None
    #: Claims the EPISODE OBSERVER privilege: the
    #: bridge lets this session's reads trigger an early flush, which is what
    #: stops the meter's poll loop stalling behind the 10 s cadence.
    #:
    #: FIRST DECLARATION WINS, so EXACTLY ONE CLIENT PER EPISODE MAY SET IT.
    #: An episode has more than one session — the meter lane and the driver's
    #: control session at least — and if two send it the privilege goes to
    #: whoever handshakes first, which is a race. The wrong winner puts the
    #: read-lane trigger on a session that does not read, and NOTHING FAILS:
    #: reads keep stalling exactly as before and `pipeline.episode_observer`
    #: names a plausible session. `acceptance_observer_declaration.py` is the
    #: census that keeps this to one site.
    episode_observer: Optional[bool] = None
    _impl: Optional[BridgeClient] = None
    inbox: list[dict] = field(default_factory=list)   # unsolicited messages
    # What this reader REFUSED, and whose it was. `report()` returns
    # None until the router has run, and that absence must be published as an
    # absence — a reader that never looked and one that looked and saw nothing
    # are different facts.
    router: FrameRouter = field(default_factory=FrameRouter)
    handshake_info: dict = field(default_factory=dict)
    # Server-minted, populated from the handshake_ack.
    session_id: Optional[str] = None
    session_mode: Optional[str] = None
    # All server-minted / server-stated.
    resumed: bool = False
    resume_status: Optional[str] = None
    resume_identity_reason: Optional[str] = None

    # ---------- lifecycle ----------

    def connect(self, timeout: float = 5.0) -> None:
        endpoint = self.endpoint or os.environ.get("CK3_BRIDGE_ENDPOINT") or (
            windows_endpoint_path() if os.name == "nt" else None)
        if endpoint is not None:
            if not os.path.exists(endpoint):
                raise BridgeUnavailable(f"Bridge endpoint.json missing: {endpoint}.")
            self._impl = BridgeClient(self.socket_path, endpoint=endpoint)
            if not self._impl.connect(timeout=timeout):
                raise BridgeUnavailable(f"Failed to connect to bridge via {endpoint}")
        else:
            if not os.path.exists(self.socket_path):
                raise BridgeUnavailable(
                    f"Bridge socket missing: {self.socket_path}. "
                    "Start CK3 with libck3_bridge.so preloaded before running the harness."
                )
            self._impl = BridgeClient(self.socket_path)
            ok = self._impl.connect(timeout=timeout)
            if not ok:
                raise BridgeUnavailable(f"Failed to connect to bridge at {self.socket_path}")
        if self.handshake_on_connect:
            hs_kwargs: dict = {}
            if self.protocol_version is not None:
                hs_kwargs["protocol_version"] = self.protocol_version
            if self.client_name is not None:
                hs_kwargs["client_name"] = self.client_name
            if self.mode is not None:
                hs_kwargs["mode"] = self.mode
            if self.resume_token is not None:
                hs_kwargs["resume_token"] = self.resume_token
            if self.world_identity is not None:
                hs_kwargs["world_identity"] = self.world_identity
            if self.episode_observer is not None:
                hs_kwargs["episode_observer"] = bool(self.episode_observer)
            ack = self._impl.handshake(agent_version=f"harness-{HARNESS_VERSION}",
                                        capabilities=["observe", "act"],
                                        **hs_kwargs)
            if ack:
                self.handshake_info = ack
            # Surface the server-minted identity (None on a pre-M1 bridge).
            self.session_id = self._impl.session_id
            self.session_mode = self._impl.session_mode
            # The resume token is the SERVER's, and holding it is the
            # whole of what lets this client come back to its own claims after a
            # dropped socket. Overwrite unconditionally — a stale token from a
            # previous connection is worse than none.
            self.resume_token = self._impl.resume_token
            self.resumed = self._impl.resumed
            self.resume_status = self._impl.resume_status
            self.resume_identity_reason = self._impl.resume_identity_reason

    def close(self) -> None:
        if self._impl is not None:
            self._impl.close()
            self._impl = None

    def __enter__(self) -> "HarnessClient":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---------- core send / recv ----------

    def _require_open(self) -> BridgeClient:
        if self._impl is None or self._impl.sock is None:
            raise BridgeUnavailable("Client is not connected")
        return self._impl

    def _reconnect(self) -> None:
        """Reopen the bridge socket and re-handshake. Used to recover from
        multi-tenant fd-stomp on the bridge socket — when another process
        (an MCP server, another client) connects, the bridge's
        accept-thread closes our fd (ipc_server.cpp:449). Without recovery,
        every subsequent call cascades into BrokenPipeError.
        """
        try:
            if self._impl is not None:
                self._impl.close()
        except Exception:
            pass
        self._impl = None
        self.connect()

    # ---------- resume across a dropped socket ----------

    def resume(self, *, world_identity: Optional[dict] = None,
               timeout: float = 5.0, declare: bool = True) -> dict:
        """Reconnect after a dropped socket and RESUME this session's claims.

        THE SHAPE OF THE PROBLEM (design §6.2). A subscription-cap disconnect
        used to destroy the session and free its claims, which in an experiment
        episode is an uncontrolled change to the frozen arm produced by a network
        event. The bridge now DETACHES instead, and this is how a client gets
        back in: present the server-minted `resume_token` on a v2 handshake.

        WHAT THE CLIENT MUST DO, AND WHY IT IS THE CLIENT'S JOB. The bridge
        cannot tell "the same save was reloaded" (steering must survive) from "a
        different save was loaded" (it must not): GAME_STATE_ROOT moves on every
        load including a reload of the same file, and every 1066 save carries
        1066. So the client VOUCHES — with the identity from its episode
        bundle's provenance, never a retyped one.

        The identity rides on the handshake frame, which is why the claim set and
        the steering are decided in one round trip. `declare=True` additionally
        sends the standalone `declare_save_identity` afterwards, which is a no-op
        on a fresh bridge that already saw the frame and the necessary second
        call on one that did not restore in the handshake (a bridge that has not
        finished loading a world when the handshake lands).

        Returns a dict with `resumed` (the bridge's honest echo — DO NOT assume
        success; a refused resume silently hands back a FRESH session whose
        claims are gone), `resume_status`, `resume_identity_reason`,
        `session_id`, and `declare` (the declaration reply, if one was sent).

        Raises BridgeUnavailable if there is no stored resume token: a reconnect
        without one is a new session, not a resume, and saying so here is better
        than discovering it from an ownership refusal three calls later.
        """
        if world_identity is not None:
            self.world_identity = world_identity
        if not self.resume_token:
            raise BridgeUnavailable(
                "no resume token to present — this client never completed a v2 "
                "handshake against a bridge that mints them, so there is nothing "
                "to resume. Reconnecting would mint a FRESH session with no claims."
            )
        try:
            if self._impl is not None:
                self._impl.close()
        except Exception:
            pass
        self._impl = None
        self.connect(timeout=timeout)

        out = {
            "resumed": self.resumed,
            "resume_status": self.resume_status,
            "resume_identity_reason": self.resume_identity_reason,
            "session_id": self.session_id,
            "declare": None,
        }
        if declare and self.world_identity and self._impl is not None:
            # The declaration's entry point. Harmless when the handshake already carried
            # the identity (declaring twice with the same identity is idempotent
            # apart from a second ledger row, by design) and load-bearing when it
            # did not.
            try:
                out["declare"] = self._impl.declare_save_identity(self.world_identity)
            except (BundleProvenanceError, OSError) as exc:
                out["declare"] = {"error": str(exc)}
        return out

    def call(self, action: str, params: Optional[dict] = None,
             timeout: float = 15.0) -> dict:
        """Send an action and block until the matching response arrives.

        The bridge replies with a message carrying the same request_id we sent.
        Intermediate messages (tick_start, observations, notifications) are
        captured into self.inbox so they aren't dropped.

        The cascade fix: when send() fails because the bridge's
        accept-thread evicted us (a parallel MCP server or another client
        connected and stomped our fd at ipc_server.cpp:449), reconnect once
        and resend. The action was never written, so retry is side-effect
        safe. A recv() failure after a successful send is NOT retried — the
        bridge log shows responses are sent before the fd close, so the
        action may already have applied; double-execution of declare_war
        etc. would be worse than surfacing the failure.
        """
        request_id = uuid.uuid4().hex
        self.router.expect(request_id)
        envelope = {
            "type": "action",
            "tick_id": 0,
            "actions": [{
                "action": action,
                "params": params or {},
                "request_id": request_id,
            }],
        }

        # Send with one reconnect-and-retry on connection failure. After the
        # send succeeds we commit to this connection — subsequent recv errors
        # surface to the caller without retry.
        sent = False
        for attempt in (0, 1):
            impl = self._require_open()
            try:
                impl.send(envelope)
                sent = True
                break
            except (ConnectionError, BrokenPipeError, OSError) as e:
                if attempt == 0:
                    self._reconnect()
                    continue
                raise BridgeUnavailable(
                    f"Bridge send failed for action={action!r} after "
                    f"reconnect retry: {e}"
                )

        assert sent  # narrow for type-checkers
        impl = self._require_open()
        deadline = _monotonic() + timeout
        while True:
            remaining = deadline - _monotonic()
            if remaining <= 0:
                raise BridgeTimeout(
                    f"No response for action={action!r} "
                    f"request_id={request_id} within {timeout}s"
                )
            try:
                msg = impl.recv(timeout=min(remaining, 5.0))
            except (ConnectionError, BrokenPipeError, OSError) as e:
                # Action was sent but the connection died before we got the
                # response — preserve at-most-once semantics by surfacing as
                # BridgeUnavailable. The next call() will reconnect on its
                # send retry and the scenario suite continues.
                self._reconnect_quiet()
                raise BridgeUnavailable(
                    f"Bridge connection lost waiting for response to "
                    f"action={action!r} request_id={request_id}: {e}"
                )
            if msg is None:
                continue
            # THE MATCHING RULE IS DECLARED ONCE, in
            # ck3agent/server/frame_routing.py, and this reader answers to it
            # rather than spelling it again. The comparison here was correct;
            # two correct comparisons written twice are still two things to keep
            # in agreement, which is what an earlier defect cost.
            if is_reply_to(msg, request_id):
                return msg
            # Unrelated traffic — stash and keep waiting.
            #
            # AND COUNT IT IF IT WAS SOMEBODY ELSE'S ANSWER. Every queued
            # response on this socket is BROADCAST to every client
            # (ipc_server.cpp:1507), so `inbox` has always been part crossed
            # traffic — a client that sent nothing at all was measured receiving
            # five well-formed results in 45 s. Stashing them silently fixed the
            # READING and destroyed the evidence that anything crossed; the
            # router is what makes "this reader looked and nothing crossed" a
            # statement anyone can make.
            self.router.accept(msg)
            self.inbox.append(msg)

    def call_many(self, requests: "list[tuple[str, Optional[dict]]]",
                  timeout: float = 15.0) -> "list[dict]":
        """Issue several actions in ONE envelope and return their replies in order.

        SAME READS, SAME REPLIES, DIFFERENT ISSUE ORDER — no
        semantics change, which is the whole reason this is a client method and
        not a bridge change.

        WHY IT IS WORTH HAVING. In pipeline mode a call that is not ANY-polarity
        is buffered and answered at a flush, and `flush_period_ms` is 10000. The
        bridge does NOT block the IPC thread to do it: it acks immediately with a
        ticket and a `flush_eta_ms` (pipeline.cpp:813 `emit_accepted`) and
        delivers the result later, keyed by request_id. So `call()` above is
        serial only because it WAITS BEFORE SENDING THE NEXT — and the scheduler
        serves the whole buffer in one flush whatever its depth. Measured on the
        shipping scheduler (bridge/test/meter_lane_latency_probe.cpp): 14 reads
        cost 14 periods issued one at a time and ONE period issued together.

        THE ENVELOPE ALREADY ALLOWS THIS. `actions` is an array and the server
        iterates it (ipc_server.cpp:708). But the bridge's own comment at
        ipc_server.cpp:991 says multi-action envelopes are "exotic in practice",
        so this is an allowed and lightly travelled path, and the risk on a
        lightly travelled path is MISROUTING, not slowness: a reply matched to
        the wrong request would silently attribute one character's attributes to
        another. Hence the correlation below is strict and total — every reply is
        placed by its own request_id, a duplicate is refused, and a missing one
        is an error rather than a hole.

        MIXED BATCHES ARE NOT SENT. `try_inline_safe_query` decides servability
        for the envelope as a WHOLE (ipc_server.cpp:711-721, "reject if ANY
        action is ...") and does not partially serve a batch. A caller batching
        reads with mutations would therefore be relying on the bridge's
        whole-envelope classification going its way. Callers here batch one read verb at a time.
        """
        if not requests:
            return []

        pending: dict[str, int] = {}
        actions: list[dict] = []
        for i, (action, params) in enumerate(requests):
            rid = uuid.uuid4().hex
            pending[rid] = i
            actions.append({"action": action, "params": params or {},
                            "request_id": rid})
        envelope = {"type": "action", "tick_id": 0, "actions": actions}

        sent = False
        for attempt in (0, 1):
            impl = self._require_open()
            try:
                impl.send(envelope)
                sent = True
                break
            except (ConnectionError, BrokenPipeError, OSError) as e:
                if attempt == 0:
                    self._reconnect()
                    continue
                raise BridgeUnavailable(
                    f"Bridge send failed for a batch of {len(requests)} after "
                    f"reconnect retry: {e}"
                )
        assert sent

        impl = self._require_open()
        out: list[Optional[dict]] = [None] * len(requests)
        deadline = _monotonic() + timeout
        while pending:
            remaining = deadline - _monotonic()
            if remaining <= 0:
                missing = [requests[i][0] for i in pending.values()]
                raise BridgeTimeout(
                    f"No response for {len(pending)} of {len(requests)} batched "
                    f"actions within {timeout}s (missing: {missing[:4]})"
                )
            try:
                msg = impl.recv(timeout=min(remaining, 5.0))
            except (ConnectionError, BrokenPipeError, OSError) as e:
                self._reconnect_quiet()
                raise BridgeUnavailable(
                    f"Bridge connection lost waiting for a batch of "
                    f"{len(requests)}: {e}"
                )
            if msg is None:
                continue
            if isinstance(msg, dict):
                rid = msg.get("request_id")
                # `for_request_id` is the ACCEPTANCE frame and must NOT resolve a
                # slot — pipeline.cpp:798 is explicit that a client correlating
                # on the wrong key resolves one frame out of phase forever.
                if isinstance(rid, str) and rid in pending:
                    out[pending.pop(rid)] = msg
                    continue
            self.inbox.append(msg)

        # Total by construction: `pending` empties only by placing a reply, and
        # each request_id is unique and popped once, so no slot can be left None
        # and no reply can land in two slots. Asserted rather than assumed
        # because the failure it guards against is SILENT MISATTRIBUTION.
        assert all(o is not None for o in out)
        return [o for o in out if o is not None]

    def _reconnect_quiet(self) -> None:
        """Best-effort reconnect; swallow any failure so the original error
        propagates with full context (used after recv-side disconnect)."""
        try:
            self._reconnect()
        except Exception:
            pass

    def drain_inbox(self) -> list[dict]:
        out = list(self.inbox)
        self.inbox.clear()
        return out

    # ---------- typed helpers ----------
    # These return the bridge's raw dict; callers can unpack fields they need.
    # Keep the surface area small: add more as scenarios need them.

    def query_character(self, character_id: int = 0, **extra: Any) -> dict:
        params = {"character_id": character_id, **extra}
        return self.call("query_character", params)

    def search_characters(self, *, filter: str = "alive", sort: str = "military",
                          sort_order: str = "desc", max_results: int = 500) -> dict:
        return self.call("search_characters", {
            "filter": filter,
            "sort": sort,
            "sort_order": sort_order,
            "max_results": max_results,
        })

    def get_player_character(self) -> dict:
        return self.call("get_player_character", {})

    def get_tick_info(self) -> dict:
        return self.call("get_tick_info", {})

    def query_wars(self, **extra: Any) -> dict:
        return self.call("query_wars", extra)

    def pause_game(self) -> dict:
        return self.call("pause_game", {})

    def unpause_game(self) -> dict:
        return self.call("unpause_game", {})

    def declare_war(self, *, actor_id: int, target_id: int,
                    cb_index: int = -1, cb_title_id: int = 0,
                    claimant_id: int = 0,
                    skip_pre_validate: bool = False,
                    timeout: float = 30.0) -> dict:
        params: dict = {
            "actor_id": actor_id,
            "target_id": target_id,
            "cb_index": cb_index,
            "cb_title_id": cb_title_id,
            "claimant_id": claimant_id,
        }
        if skip_pre_validate:
            params["skip_pre_validate"] = True
        return self.call("declare_war", params, timeout=timeout)


def _monotonic() -> float:
    import time
    return time.monotonic()
