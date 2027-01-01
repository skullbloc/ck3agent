// Unix domain socket IPC server.
// Listens for agent connections and relays messages.
// Background reader thread continuously reads NDJSON from the client
// and pushes complete messages to a thread-safe queue.

#include "quit_game.h"
#include "reopened.h"
#include "log_redact.h"   // No token reaches the log
#include "instance_paths.h"
#include "listener_fd.h"     // Close-on-exec descriptors
#include "init_order.h"      // CK3_EARLY_INIT (ck3_compiler.h: empty under MSVC)
#include "envelope_shape.h"
#include "observation_route.h"
#include "inflight.h"
#include "reply_record.h"
#include "host_pressure.h"
#include "refusal_code.h"
#include "refusal_record.h"
#include "skip_held_heir.h"
#include "drain_provenance.h"
#include "scope_slot_policy.h"
#include "pipeline_frames.h"   // The shared spine builder + escaper
#include "management_ledger_frame.h"
#include "episode_participant.h"  //: The ONE composition body, which mgmt_ledger_probe also calls
#include "log_archive.h"
#include "instance_paths.h"
#include "thread_registry.h"
#include "bridge.h"
#include "ck3_offsets.h"
#include "game_date.h"
#include "offset_version.h"
#include "build_provenance.h"
#include "build_id_witness.h"   // leg (e)
#ifdef _WIN32
#include "os/windows/identity_gate.h"
#endif
#include "snapshot.h"
#include "session.h"
#include "pipeline.h"
#include "episode_policy.h"
#include "client_slot.h"
#include "world_identity.h"   // ONE identity, shared with session.cpp
#include "world_epoch.h"      // the world_epoch(), the "did the world change" half
#include "demo_mode.h"        // demo_capabilities: listed only in a demo game
#include "script_templates.h" // kDemoCapabilitiesJson

#include <rapidjson/document.h>
#include <cinttypes>
#include <rapidjson/writer.h>
#include <rapidjson/stringbuffer.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <mutex>
#include <deque>
#include <condition_variable>
#include <signal.h>
#include <setjmp.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <poll.h>
#include <fcntl.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <time.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <functional>
#include <memory>

#ifdef _WIN32
// ── ADR 0001 P5: the Windows transport ─────────────────────────────────────
// The listener is TCP on 127.0.0.1 (the transport cell), and the socket calls
// below map the POSIX spellings this file uses onto Winsock, file-locally:
//   read/recv   recv; MSG_DONTWAIT is a zero-timeout WSAPoll first
//   send        send (MSG_NOSIGNAL is 0: no SIGPIPE on Windows)
//   close       closesocket (every close() in this file is of a socket)
//   poll        WSAPoll
//   getsockopt  SO_PEERCRED refuses: admission is the endpoint token instead
// A connection is ADMITTED by its first line, {"auth":"<token>"}, the token
// being the one this process wrote to <state dir>/endpoint.json (a per-user
// directory); until then nothing it sends is parsed. Linux admits by uid at
// accept (SO_PEERCRED), which a loopback TCP peer cannot offer.
#include "os/os.h"
#include <bcrypt.h>
static int ck3_ipc_set_errno() {
    switch (WSAGetLastError()) {
        case WSAEWOULDBLOCK: errno = EAGAIN; break;
        case WSAECONNRESET: case WSAECONNABORTED: errno = ECONNRESET; break;
        case WSAENOTSOCK: errno = EBADF; break;
        default: errno = EIO; break;
    }
    return -1;
}
static ssize_t ck3_ipc_recv(int fd, void* buf, size_t n, int flags) {
    if (flags & MSG_DONTWAIT) {
        WSAPOLLFD p{static_cast<SOCKET>(fd), POLLRDNORM, 0};
        const int r = WSAPoll(&p, 1, 0);
        if (r == 0) { errno = EAGAIN; return -1; }
        if (r < 0) return ck3_ipc_set_errno();
    }
    const int r = ::recv(static_cast<SOCKET>(fd), static_cast<char*>(buf), static_cast<int>(n),
                         flags & MSG_PEEK);
    return r == SOCKET_ERROR ? ck3_ipc_set_errno() : r;
}
static ssize_t ck3_ipc_send(int fd, const void* buf, size_t n, int) {
    const int r = ::send(static_cast<SOCKET>(fd), static_cast<const char*>(buf), static_cast<int>(n), 0);
    return r == SOCKET_ERROR ? ck3_ipc_set_errno() : r;
}
static ssize_t ck3_ipc_read(int fd, void* buf, size_t n) { return ck3_ipc_recv(fd, buf, n, 0); }
static int ck3_ipc_close(int fd) { return closesocket(static_cast<SOCKET>(fd)) == 0 ? 0 : ck3_ipc_set_errno(); }
static int ck3_ipc_poll(WSAPOLLFD* p, unsigned long n, int timeout_ms) { return WSAPoll(p, n, timeout_ms); }
static int ck3_ipc_getsockopt(int fd, int level, int opt, void* v, socklen_t* len) {
    if (level == SOL_SOCKET && opt == SO_PEERCRED) { errno = ENOSYS; return -1; }
    return ::getsockopt(static_cast<SOCKET>(fd), level, opt, static_cast<char*>(v), len) == 0 ? 0 : ck3_ipc_set_errno();
}
static int ck3_ipc_accept(int fd, struct sockaddr* a, socklen_t* l) {
    const SOCKET c = ::accept(static_cast<SOCKET>(fd), a, l);
    return c == INVALID_SOCKET ? ck3_ipc_set_errno() : static_cast<int>(c);
}
#define read       ck3_ipc_read
#define recv       ck3_ipc_recv
#define send       ck3_ipc_send
#define close      ck3_ipc_close
#define poll       ck3_ipc_poll
#define getsockopt ck3_ipc_getsockopt
#define accept     ck3_ipc_accept
// The endpoint token (hex of 16 random bytes) and the file it was published in.
static std::string g_win_token;
static std::string g_win_endpoint_file;
// Constant-time comparison of the presented token with ours.
static bool ck3_ipc_token_ok(const std::string& line) {
    rapidjson::Document d;
    d.Parse(line.c_str(), line.size());
    if (d.HasParseError() || !d.IsObject() || !d.HasMember("auth") || !d["auth"].IsString()) return false;
    const std::string got(d["auth"].GetString(), d["auth"].GetStringLength());
    if (g_win_token.empty() || got.size() != g_win_token.size()) return false;
    unsigned char diff = 0;
    for (size_t i = 0; i < got.size(); ++i) diff |= static_cast<unsigned char>(got[i] ^ g_win_token[i]);
    return diff == 0;
}
#endif
// After the Winsock mapping above, never before it: frame_send.h spells poll, send and
// getsockopt the POSIX way and relies on this file's mapping on Windows.
#include "frame_send.h"

namespace bridge {

// SIGSEGV recovery (defined in bridge_init.cpp)
extern thread_local sigjmp_buf g_recovery_point;
extern thread_local bool g_in_protected_region;

static int g_server_fd = -1;
// See the init_priority note on g_clients below — these are assigned by
// start_ipc_server(), which dll_init calls before this TU's default-priority
// initializers would otherwise run (which would then clobber the handles and
// silently turn stop_ipc_server()'s join into a no-op).
static std::thread g_server_thread CK3_EARLY_INIT;
static std::thread g_reader_thread CK3_EARLY_INIT;
static std::mutex g_client_mutex;
static std::atomic<bool> g_server_running{false};
static char g_socket_path[256] = {};
static int g_send_timeout_ms = 2000;

// The reply site needs the send OUTCOME, but send_observation has many
// callers and widening its signature would touch all of them. A thread-local
// pointer, set only by the reply site that cares, keeps every other caller
// byte-identical — and leaves the outcome UNRECORDED (never a fabricated "ok")
// for callers that do not opt in.
thread_local bridge::SendOutcome* g_last_send_outcome = nullptr;


// Live tick + game_date stamping for EVERY response.
//
// The MCP-side envelope {ok,data,error,tick,game_date} carries the tick and date
// of the reply itself. A cache of tick_start / observation pushes cannot supply
// them: no tick runs while the game is paused, so such a cache keeps the last
// running tick's values (or 0/"unknown").
//
// So the LIVE tick + date are stamped into the common response-emit path (right where
// request_id is injected), so every handler's reply carries them uniformly. This
// reads the same global game-clock do_get_tick_info reads. Returns a JSON fragment
// like  "tick":1234,"game_date":"1097.03.21",  (no leading/trailing comma) so the
// caller can splice it after the request_id field. Best-effort: on a null game
// state it emits  "tick":N,"game_date":"unknown" .  Non-object responses ('[' …)
// are skipped by the caller, matching the existing request_id behaviour.
std::string build_envelope_clock_fragment() {
    std::string frag;
    frag.reserve(48);
    uint64_t tick = g_tick_id.load(std::memory_order_relaxed);
    char buf[64];
    snprintf(buf, sizeof(buf), "\"tick\":%llu,", (unsigned long long)tick);
    frag += buf;

    uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::GAME_STATE_ROOT);
    if (gs) {
        // Render through the one shared calendar helper (real CK3
        // month lengths), never a local 30-day-month copy.
        int32_t raw_date = safe_read<int32_t>(gs + ck3::game_state::GAME_DATE);
        char ymd[16];
        ck3::game_date::format_raw(raw_date, ymd, sizeof(ymd));
        char date_str[40];
        snprintf(date_str, sizeof(date_str), "\"game_date\":\"%s\"", ymd);
        frag += date_str;
    } else {
        frag += "\"game_date\":\"unknown\"";
    }
    return frag;
}

// --- Multi-client slot table ---
// The bridge serves up to MAX_CLIENTS concurrent clients (e.g. the MCP
// server + a per-turn UserPromptSubmit hook). Responses to a client's own
// request are routed back to that client via a thread-local target set by the
// reader thread before it processes a slot's lines (so e.g. a handshake_ack
// goes only to the connecting client). Game-thread egress (on_tick drains,
// event notifications) has no thread-local target set and therefore BROADCASTS
// to all live clients; each client filters by the request_id it sent (the
// async MCP listener routes by request_id; the hook's query loop matches it),
// so cross-client lines are harmlessly ignored.
//
// CONCURRENCY INVARIANT: a slot's `fd` and `gen` are written ONLY while BOTH
// g_client_mutex (membership) AND that slot's send_mtx are held; they may be
// read under EITHER lock. send_to_slot() validates `gen` under send_mtx so a
// released-and-reused slot can never receive a stale write (no cross-client
// leak). Peer diagnostics captured via SO_PEERCRED at accept(); peer_pid is
// probed via kill(pid,0) to reap a slot whose owning process died.
// ClientSlot, MAX_CLIENTS and the slot lifecycle now live in
// include/client_slot.h + src/client_slot.cpp so they can be
// host-compiled by test/test_client_slot.cpp.  The concurrency invariant above
// is restated there.

// — INIT ORDER.  `dll_init` (the __attribute__((constructor)) in
// bridge_init.cpp) is .init_array[1], AHEAD of every C++ dynamic initializer in
// this library, and it calls bridge_init() -> start_ipc_server() ->
// std::thread(reader_loop).  Without a priority, this TU's globals are
// constructed at .init_array[3] and the reader thread can reach a slot table
// that is still raw .bss — which is exactly the crash this code guards against (see
// client_slot.h).  init_priority puts these initializers in .init_array.101,
// which the linker orders BEFORE the unprioritised entries, so the table, the
// queue and the thread handles all exist before dll_init can start anything.
//
// slot_is_open() makes the lifecycle correct even if this ordering is ever lost
// again; the priority makes the window not exist.  Both, deliberately.
//
// The other init_priority(101) globals of this TU are g_server_thread,
// g_reader_thread (above), g_queue_cv and g_msg_queue (below) — every object
// here that start_ipc_server() or the threads it spawns can touch.
static ClientSlot g_clients[MAX_CLIENTS] CK3_EARLY_INIT;

// Reader-thread response routing: set to the originating slot (idx + its gen
// snapshot) while processing that slot's inbound lines, so send_observation()
// routes the reply back to the requester instead of broadcasting. Left at -1
// on the game thread, where send_observation() broadcasts (events + on_tick
// drains, which clients then filter by request_id).
static thread_local int      g_send_target_slot = -1;
static thread_local uint32_t g_send_target_gen  = 0;

// --- Message queue (thread-safe) ---
// Same init-order reason as g_clients (see the init_priority note above).
// g_msg_queue in particular HEAP-ALLOCATES in its constructor, so a push_back
// from a thread dll_init started would be written into raw .bss and then
// dropped on the floor when the real constructor finally ran.
static std::mutex g_queue_mutex;
static std::condition_variable g_queue_cv CK3_EARLY_INIT;
static std::deque<std::string> g_msg_queue CK3_EARLY_INIT;

// --- Accept-loop liveness diagnostics ---
// Monotonic seconds since bridge load, updated by server_loop after poll() returns
// and again after accept()+mutex-swap completes. Divergence between the two (or
// either staying stale) proves where the thread is wedged.
static std::atomic<uint64_t> g_accept_loop_last_poll_ts{0};
static std::atomic<uint64_t> g_accept_loop_last_accept_ts{0};
static std::atomic<uint64_t> g_accept_loop_last_swap_ts{0};
static std::atomic<uint64_t> g_accept_loop_total_accepts{0};

static uint64_t ipc_monotonic_ms() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec) * 1000ull + ts.tv_nsec / 1000000ull;
}

static uint64_t ipc_monotonic_secs() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec);
}

// True iff `pid` refers to a live process. kill(pid, 0) sends no signal but
// still walks the task list, so ESRCH means the pid is gone. EPERM means
// alive-but-owned-by-someone-else, which we still treat as alive.
static bool ipc_peer_pid_alive(int pid) {
    if (pid <= 0) return false;
    if (kill(static_cast<pid_t>(pid), 0) == 0) return true;
    return errno != ESRCH;
}

// Must be called with g_client_mutex held. Closes the slot's fd (under its
// send_mtx so an in-flight send finishes/aborts cleanly and the fd can't be
// written after close), bumps the generation (so any pending send targeting
// this slot is rejected by the gen check), and resets the slot to "free".
//
// Deliberately does NOT touch g_agent_mode: with a per-turn hook that
// connects/disconnects every turn, resetting steering on disconnect would
// wipe the MCP client's AI control every turn. Steering persists; control is
// managed explicitly via take_control / release_control.
static void release_slot_locked(int idx, const char* reason) {
    if (idx < 0 || idx >= MAX_CLIENTS) return;
    ClientSlot& s = g_clients[idx];

    // The close + field reset is now client_slot_release(), which is a
    // no-op on a slot that is not open — never constructed, never accepted, or
    // already released.  It also hands the session back instead of tearing it
    // down, because session teardown needs the registry and the pipeline and
    // those do not belong in the slot unit.
    const bridge::SlotReleaseResult rel = bridge::client_slot_release(s, ::close);
    if (!rel.released) return;

    if (bridge::g_logfile) {
        fprintf(bridge::g_logfile,
            "[CK3-Bridge] Releasing client slot=%d fd=%d peer_pid=%d (%s)\n",
            idx, rel.fd, rel.peer_pid, reason ? reason : "");
        fflush(bridge::g_logfile);
    }

    if (rel.session) {
        // The session id is copied BY VALUE.  Every call below does not
        // pass `s.session->session_id`, a reference that lives INSIDE the very
        // object destroy() erases from sessions_; it survived only because
        // destroy() happens to stop reading the parameter before the erase.
        // That is a trap for the next edit, not a design.
        const std::string session_id = rel.session->session_id;
        // Drop the session from the flush scheduler's registered set
        // so early-flush condition (b) ("everyone has spoken") cannot wait
        // forever on a socket that is gone. Buffered calls are NOT dropped —
        // their tickets survive and are still flushed and still attributed.
        bridge::pipeline_unregister_session(session_id.c_str());

        // THE CLAIM PIN — the half of the unavailability rule that
        // stays with a free-running clock. In an EXPERIMENT episode a
        // dropped socket must NOT destroy the session. Destroying it releases
        // its claims, which re-enables `ai_ctrl+0x28` for a character the
        // episode's frozen arm says is agent-controlled — an uncontrolled change
        // to the condition mid-episode. The clock is no longer held for that
        // agent (the gate is withdrawn: the world keeps moving and the
        // character's last personality steer persists), but the ARM never
        // changes. The gap is instead RECORDED as unavailability in game-days
        // and, past X, invalidates the episode.
        //
        // NOTE the pin is now on EXPERIMENT MODE, not on an armed gate — task
        // .5's resume rebinds this same session and re-registers it.
        //
        // This deliberately overrides the multi-agent control design for
        // experiment runs. FREE PLAY IS NOT AN EPISODE, so Q5's orphan-to-native
        // behaviour below is exactly what it has always been.
        //: THE PIN IS KEYED ON CLAIMS, because a session that has never
        //: held one is not a seat.
        //:
        //: A recorded episode sealed INVALID on unavailability_over_x with the
        //: agent blameless — its seat had 70 activities and zero unavailable days.
        //: The cost came from two driver helpers, episode-driver-C-steer-probe (0
        //: activities) and episode-driver-C-speed-pin (2), which handshake in CONTROL
        //: mode, do their one job and close. Because this branch pinned every
        //: detached control session whether or not it held a claim, each accrued 364
        //: silent days against an X of 18 — so EVERY registered episode would have
        //: come out invalid, and the metric would have been measuring the driver.
        //:
        //: R3 protects claims. A session holding none has nothing for the pin to
        //: protect: destroying it releases nothing, re-enables no ai_ctrl+0x28, and
        //: cannot change the arm's frozen condition. So it is destroyed, exactly as
        //: in free play, and accrues nothing.
        //:
        //: THE DETACHED NOTE IS SUPPRESSED, not merely followed by an ended note.
        //: pipeline_note_session_detached is what enters the unavailability tracker;
        //: firing it and then ending would leave a zero-length span and a detach
        //: event in the evidence for something that was never a seat. A non-seat
        //: should be absent from that record, not present with a zero.
        //:
        //: claims_ever, NOT the current claim set: a session that claimed, released
        //: and then detached IS a seat and keeps today's behaviour exactly. Those two
        //: cases are indistinguishable in every other field (see the field's own note
        //: in session.h), which is why the field had to exist before this branch could
        //: be written.
        //:
        //: FREE PLAY IS UNTOUCHED — the else arm below still notes detached and then
        //: ended, byte for byte as before. This narrows only the experiment pin.
        //: THREE STATES:
        //:   (a) NOT declared and claims_ever == 0 -> not a participant. Suppress the
        //:       detached note, end it, destroy it, accrue nothing.
        //:   (b) DECLARED, claimed or not -> today's behaviour exactly. A seat that
        //:       dies in the pre-claim window stays a MEASURED HOLE, which is
        //:       the point: the fix must not make a genuine agent failure invisible.
        //:   (c) claims_ever > 0 -> today's behaviour exactly. This also covers a
        //:       seat whose declaration went missing, so a dropped field cannot
        //:       un-seat something that actually steered.
        //: Only (a) changes. (b) and (c) are the same code path they always were.
        uint64_t claims_ever = 0;
        bool declared_seat = false;
        if (rel.session) {
            claims_ever = rel.session->claims_ever.load(std::memory_order_relaxed);
            declared_seat = rel.session->declared_seat.load(std::memory_order_relaxed);
        }
        const bool never_a_participant =
            bridge::never_an_episode_participant(declared_seat, claims_ever);

        if (bridge::episode_pins_claims() && never_a_participant) {
            if (bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] session %s UNDECLARED CLAIMLESS DETACH — "
                    "destroying, not pinning (experiment mode); episode_seat absent "
                    "and claims_ever=0, so it was never a participant and accrues "
                    "NO unavailability\n",
                    session_id.c_str());
                fflush(bridge::g_logfile);
            }
            //: second pass: FORGET, not end. Destroying the session was
            //: necessary and NOT SUFFICIENT — a shakedown shows this
            //: branch firing twice and unavailability_game_days still reporting both
            //: helpers, ended, each with an open 364-day span over an X of 18. The
            //: registry forgot them; the ledger kept accruing, because its
            //: note_session_ended contract is to keep the record — correct for a
            //: destroyed SEAT and wrong for something that was never a participant.
            //: My first acceptance graded the registry and passed while the episode
            //: still sealed invalid: the ledger is a different observer and needed
            //: its own row.
            bridge::pipeline_forget_session(session_id.c_str());
            bridge::g_session_registry.destroy(session_id);
            //: THIS RETURN STEPS OVER NOTHING TODAY: the `if (rel.session)` block it
            //: leaves is the last statement of this function, so returning here and
            //: falling through are the same. That is a property of the current shape,
            //: not a guarantee — add cleanup after that block and this return silently
            //: skips it for claimless sessions only, which is the worst shape of bug
            //: to find. A host acceptance asserts the block is still last, so the next
            //: edit reds a row instead of inheriting a hazard.
            return;
        }

        bridge::pipeline_note_session_detached(session_id.c_str());
        if (bridge::episode_pins_claims()) {
            // .10 stopped the DESTROY; this is the other half — the
            // session moves to DETACHED and stays RESUMABLE BY TOKEN.  The
            // slot-generation argument is the guard: if the client already
            // reconnected and rebound this session to another slot, the registry
            // refuses this close and NOTHING changes.  Without it a late reap of
            // a socket that is already dead (peer-pid probe, keepalive sweep)
            // takes a LIVE session's claims offline.
            // Hands back `bound_gen`, the generation the session was
            // bound at, captured BEFORE the release bumped it — which is
            // exactly the binding this close is entitled to tear down.
            const bool detached = bridge::g_session_registry.detach_from_slot(
                session_id, idx, rel.bound_gen, ipc_monotonic_ms());
            if (bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] session %s %s — claims PINNED "
                    "(experiment mode); not destroying, not releasing, "
                    "ai_ctrl+0x28 untouched; unavailability still accruing\n",
                    session_id.c_str(),
                    detached ? "DETACHED (socket gone), resumable by token"
                             : "left ALONE (stale slot generation — it is already "
                               "bound elsewhere)");
                fflush(bridge::g_logfile);
            }
            // The detach REPORT ($CK3_EPISODE_DIR/state/detached-since) is
            // published by the 1s sweep in server_loop, NOT here: this runs with
            // g_client_mutex held and the report does file I/O.  A sub-second
            // delay is immaterial to a bound measured in seconds; stalling the
            // accept path behind a disk write is not.
        } else {
            bridge::pipeline_note_session_ended(session_id.c_str());
            bridge::g_session_registry.destroy(session_id);
        }
    }
}

// Run a world-identity reconciliation and evict any slot whose
// session it erased.  Contract in bridge.h.
//
// ORDER MATTERS AND THE ORDER IS: null the slot's `session` pointer FIRST, then
// release the slot.  client_slot_release() HANDS THE SESSION BACK for the caller
// to tear down, and after a reconciliation that pointer is already
// freed — so release_slot_locked would call pipeline_unregister_session() and
// destroy() on dead memory.  Nulling it first makes the release see no session,
// which is the truth.  And the slot is matched by the `session_id` it caches BY
// VALUE, never by dereferencing the pointer: the same lesson, one step earlier.
std::vector<std::string> ipc_reconcile_declared_world(const WorldIdentity& declared,
                                                      uint64_t current_epoch) {
    std::lock_guard<std::mutex> lock(g_client_mutex);
    std::vector<uint32_t> purged;
    std::vector<std::string> erased =
        g_session_registry.reconcile_declared_world(declared, current_epoch, &purged);
    if (erased.empty()) return erased;

    for (int i = 0; i < MAX_CLIENTS; i++) {
        ClientSlot& s = g_clients[i];
        if (!slot_is_open(s) || s.session == nullptr) continue;
        if (std::find(erased.begin(), erased.end(), s.session_id) == erased.end())
            continue;
        // The Session object is already gone.  Drop the dangling pointer and the
        // id with it, then close the socket: a client whose world was refuted
        // must handshake fresh, and leaving it connected to a session that no
        // longer exists is how a use-after-free reaches the dispatch choke point.
        s.session = nullptr;
        s.session_id.clear();
        release_slot_locked(i, "world identity refuted this session's claims");
    }
    if (g_logfile) {
        fprintf(g_logfile,
                "[CK3-Bridge] declare_save_identity erased %zu session(s) and "
                "released %zu claim(s); their slots were evicted\n",
                erased.size(), purged.size());
        fflush(g_logfile);
    }
    return erased;
}

#ifndef CK3_BRIDGE_VERSION
#define CK3_BRIDGE_VERSION "unknown"
#endif

// Provenance: release version, wire-protocol tag, and every env var the
// bridge reads ("" when unset). Keep the list in step with getenv() calls in
// bridge/src. Secrets are reported as "<set>", never echoed.
static std::string handshake_provenance_fields() {
    static const char* const kKeys[] = {
        "CK3_PIPELINE_MODE", "CK3_EPISODE_MODE", "CK3_EPISODE_ID", "CK3_EPISODE_ARM",
        "CK3_EPISODE_GAME_SPEED", "CK3_EPISODE_DIR", "CK3_EPISODE_HORIZON_START",
        "CK3_EPISODE_HORIZON_END", "CK3_EP_MAX_DETACH_S",
        "CK3_BUDGET_ENFORCE", "CK3_BUDGET_PER_AGENT_PER_YEAR",
        "CK3_STRICT_BUILD_ID", "CK3_BRIDGE_STRICT",
        "CK3_INSTANCE_LAYOUT", "CK3_INSTANCE_ID", "CK3_INSTANCE_ROOT", "CK3_INSTANCE_DIR",
        "CK3_BRIDGE_SOCKET", "CK3_BRIDGE_PORT", "CK3_TELE", "CK3_BRIDGE_LOG", "CK3_BRIDGE_LOG_ARCHIVE_DIR",
        "CK3_BRIDGE_SEND_TIMEOUT_MS", "CK3_BRIDGE_TRACE", "CK3_BRIDGE_EVENT_RULES", "CK3_BRIDGE_AI_VETO", "CK3_BRIDGE_UNLOCK_PERK", "CK3_BRIDGE_ARMY_ORDERS", "CK3_BRIDGE_ARMY_HOLD", "CK3_AI_WATCH",
        "CK3_BRIDGE_DEMO",
        "CK3_LAW_TRIGGER_HARVEST",
        "CK3_UNAVAIL_ANOMALY_WALL_S", "CK3_UNAVAIL_EXCLUSION_FRACTION", "CK3_UNAVAIL_X_DAYS",
        "BRIDGE_DISTRUST_INNER_CB_VALIDITY", "BRIDGE_NO_PER_CB_OUTER_TRIGGER",
        "BRIDGE_NO_STAGE2_GROUP_TRIGGER", "BRIDGE_NO_STAGE3_KIND_RELATION_MODE",
    };
    std::string o = "\"bridge_version\":\"";
    o += bridge::json_escape_min(CK3_BRIDGE_VERSION);
    o += "\",\"bridge_protocol\":\"v8-2026-03-20\",\"instance_layout\":\"";
    o += bridge::instance_layout();
    o += bridge::quit_game::kAvailable ? "\",\"can_quit_game\":true" : "\",\"can_quit_game\":false";
    o += ",\"effective_config\":{";
    bool first = true;
    for (const char* k : kKeys) {
        const char* v = getenv(k);
        std::string val = v ? v : "";
        if (!val.empty() && strstr(k, "TOKEN")) val = "<set>";
        if (!first) o += ',';
        first = false;
        o += '"'; o += k; o += "\":\"";
        o += bridge::json_escape_min(val);
        o += '"';
    }
    for (const char* k : reopened::kEnv) {              // named only while set: without one the reply is as before them
        const char* v = getenv(k);
        if (!v || !*v) continue;
        o += ",\""; o += k; o += "\":\"";
        o += bridge::json_escape_min(v);
        o += '"';
    }
    o += '}';
    return o;
}

// M1: parse a handshake frame and create/attach a Session to the slot.
// Legacy clients (protocol_version < 2 or absent) get an implicit control
// session so single-agent clients keep working.  Unknown protocol majors are
// refused with a typed handshake_ack and the slot is released.
struct HandshakeResult {
    bridge::Session* session = nullptr;
    const char* status = "ok";
    const char* reason = "";
    // `resumed` is the HONEST ECHO of what the bridge actually did
    // with a presented resume_token — the same lesson as §1.4's `session_mode`
    // echo: a client that asked to resume and silently got a fresh session
    // cannot tell that its claims are gone, and in experiment mode that is the
    // difference between a valid episode and a quietly invalid one.
    bool resumed = false;
    const char* resume_status = "";     // "" when no token was presented
    const char* identity_reason = "";
};
static HandshakeResult handle_handshake_for_slot(int idx, uint32_t read_gen,
                                                const std::string& line) {
    using namespace rapidjson;
    HandshakeResult result;
    Document doc;
    doc.Parse<rapidjson::kParseIterativeFlag>(line.c_str());
    if (doc.HasParseError() || !doc.IsObject()) return result;

    const Value* vtype = doc.HasMember("type") ? &doc["type"] : nullptr;
    if (!vtype || !vtype->IsString() || strcmp(vtype->GetString(), "handshake") != 0)
        return result;

    int protocol_version = 1;
    if (doc.HasMember("protocol_version") && doc["protocol_version"].IsInt())
        protocol_version = doc["protocol_version"].GetInt();

    // Refuse unknown protocol majors.  The handshake field is the major version;
    // v1 is legacy, v2 is M1.  Anything newer must be rejected so a stale bridge
    // cannot be driven by a future client.
    constexpr int SUPPORTED_PROTOCOL_MAJOR = 2;
    if (protocol_version > SUPPORTED_PROTOCOL_MAJOR) {
        result.status = "unsupported_protocol";
        result.reason = "protocol major not supported by this bridge";
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] Handshake v%d slot=%d REFUSED: unsupported protocol major "
                "(supported <= %d)\n",
                protocol_version, idx, SUPPORTED_PROTOCOL_MAJOR);
            fflush(bridge::g_logfile);
        }
        return result;
    }

    const char* client_name = "unknown";
    if (doc.HasMember("client_name") && doc["client_name"].IsString())
        client_name = doc["client_name"].GetString();

    // ── THE EPISODE DECLARES ITS OBSERVER ────────────────────
    // ONE named participant of ONE episode, declared here and recorded in the
    // bundle. NEVER `mode == observe`: keyed on the mode, any attached
    // diagnostic would start driving the flush cadence of the world it is
    // measuring. The driver knows its own meter-lane session and says so.
    //
    // FIRST DECLARATION WINS, and the bridge does not arbitrate: a second
    // claimant is REFUSED THE PRIVILEGE (not the session) and logged, because
    // two privileged readers would be two things driving the cadence and the
    // episode would have no single answer to "who drove it".
    const bool declares_observer =
        doc.HasMember("episode_observer") && doc["episode_observer"].IsBool()
        && doc["episode_observer"].GetBool();

    //: The SEAT declaration, read exactly as the observer's is — present,
    //: boolean, and true. Absent or non-boolean is NOT declared, which is the
    //: conservative reading: a session that does not say it is a seat is only
    //: exempt from the pin if it has also never claimed (state a), and any claim at
    //: all puts it back on today's behaviour (state c). So a missing declaration
    //: can never silently un-seat something that actually steered.
    const bool declares_seat =
        doc.HasMember("episode_seat") && doc["episode_seat"].IsBool()
        && doc["episode_seat"].GetBool();

    bridge::Session::Mode mode = bridge::Session::Mode::CONTROL;
    if (doc.HasMember("mode") && doc["mode"].IsString())
        mode = bridge::session_mode_from_string(doc["mode"].GetString(),
                                                bridge::Session::Mode::CONTROL);

    // In `null` mode NOBODY gets a
    // control session. That is the enforcement behind null mode's "bridge attached, no
    // steering, zero tokens" — without it, "no control sessions" was a
    // convention that nothing in the bridge checked, and the two guards that
    // rest on it could not fire.
    //
    // DOWNGRADE, never reject. A rejection would take the read-only tools down
    // with it: the self-heal probe, the overlay poller and the harness all still
    // handshake as protocol v1, and v1 is force-upgraded to CONTROL below — so a
    // flat refusal would blind the ops ladder for the whole of an unattended
    // episode, which is a worse failure than a downgraded session. Downgrading
    // routes every mutation through the observe-mode refusal that already exists
    // and is already comprehensive (dispatch_router.cpp:2298, session.cpp:229,
    // session.cpp:1201 — all `reason:"observe_mode"`), instead of adding a
    // second gate that could disagree with the first.
    //
    // The ack echoes the mode the bridge ACTUALLY minted (it is read off
    // `session->mode`), so a client is never left believing it can steer.
    const bool null_mode_downgrade =
        !bridge::mode_admits_control_sessions(bridge::pipeline_mode());
    if (null_mode_downgrade && mode != bridge::Session::Mode::OBSERVE) {
        mode = bridge::Session::Mode::OBSERVE;
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge][pipeline] handshake from '%s' downgraded to observe "
                "(%s): pipeline mode=%s admits no control sessions\n",
                client_name, bridge::pipeline_mode_control_downgrade_reason(),
                bridge::pipeline_mode_name(bridge::pipeline_mode()));
            fflush(bridge::g_logfile);
        }
    }

    std::string resume_token;
    if (doc.HasMember("resume_token") && doc["resume_token"].IsString())
        resume_token = doc["resume_token"].GetString();

    // The save/world the client VOUCHES FOR.  Supplied, never derived
    // — world_identity.h explains at length why the bridge cannot work this out
    // itself.  The spelling is the run_summary.json, so there is one:
    //   "world_identity": {"episode_id":..., "save_sha256":..., "start_date_year":N}
    //
    // Carrying it here does NOT replace `declare_save_identity`; it IS a
    // declaration, routed through the same single entry point below, because
    // the design says so in as many words ("its `world` field must call
    // world_identity_declare() rather than keep a parallel store").  A client
    // that prefers the standalone action still works: the resume then abstains
    // and SessionRegistry::reconcile_declared_world picks the answer up when the
    // declaration lands.
    bridge::WorldIdentity presented;
    if (doc.HasMember("world_identity") && doc["world_identity"].IsObject()) {
        const Value& w = doc["world_identity"];
        if (w.HasMember("episode_id") && w["episode_id"].IsString())
            presented.episode_id = w["episode_id"].GetString();
        if (w.HasMember("save_sha256") && w["save_sha256"].IsString())
            presented.save_sha256 = w["save_sha256"].GetString();
        if (w.HasMember("start_date_year") && w["start_date_year"].IsInt())
            presented.start_date_year =
                static_cast<uint32_t>(w["start_date_year"].GetInt());
    }
    // Fall back to whatever the harness has already declared, so a client that
    // declared through the standalone action before reconnecting is not treated
    // as having vouched for nothing.
    const bool client_declared = !presented.empty();
    if (!client_declared) presented = bridge::world_identity_declared();

    const uint64_t current_epoch = bridge::world_epoch();
    const uint64_t now_ms        = ipc_monotonic_ms();

    bridge::Session* session = nullptr;
    uint32_t slot_gen = 0;
    bool did_resume = false;
    {
        std::lock_guard<std::mutex> lock(g_client_mutex);
        ClientSlot& s = g_clients[idx];
        // Release racing a handshake: the frame above was parsed
        // WITHOUT this mutex. If the socket dropped in that window the slot has
        // been released — and possibly already re-accepted by a different
        // client — so binding a session here would either orphan it on a free
        // slot (nothing releases a slot that is not open, so its claims would be
        // held forever) or hand it to the newcomer. Refuse, and let the reader's
        // own gen check drop the ack.
        if (!bridge::slot_is_open(s) || s.gen != read_gen) {
            result.status = "slot_released";
            result.reason = "the slot was released while the handshake was being parsed";
            return result;
        }
        slot_gen = s.gen;
        // Clean up any previous session on this slot (shouldn't happen on a fresh
        // accept, but guards against a re-handshake on an existing connection).
        if (s.session) {
            const std::string prev_id = s.session->session_id;
            s.session = nullptr;
            bridge::g_session_registry.destroy(prev_id);
        }

        // ── RESUME (design §6.2) ────────────────────────────────
        // M1 parsed the token and dropped it on the floor ("reconnection logic
        // deferred", ipc_server.cpp:121).  This is that logic.
        if (!resume_token.empty()) {
            auto r = bridge::g_session_registry.resume_by_token(
                resume_token, presented, current_epoch, idx, slot_gen, now_ms);
            result.resume_status   = r.status;
            result.identity_reason = r.identity_reason;
            if (r.ok) {
                session    = r.session;
                did_resume = true;
            } else if (bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] RESUME REFUSED slot=%d status=%s identity=%s "
                    "discarded_claims=%zu — minting a FRESH session instead\n",
                    idx, r.status, r.identity_reason, r.discarded_claims.size());
                fflush(bridge::g_logfile);
            }
        }

        if (!session) {
            // Legacy clients (protocol_version < 2 or absent) get an implicit
            // control session so set_controlled_character continues to claim a
            // character.
            if (protocol_version < 2 && !null_mode_downgrade) {
                session = bridge::g_session_registry.create(
                    client_name, bridge::Session::Mode::CONTROL);
            } else {
                // The v1 force-upgrade to CONTROL is the ONE path
                // that could smuggle a control session into a null-mode
                // episode, so the downgrade has to be checked here too — `mode`
                // alone is not consulted on the v1 branch.
                session = bridge::g_session_registry.create(client_name, mode);
            }
        }
        // Belt and braces on the RESUME path. A resumed session
        // carries the mode it was minted with, and `mode` above was never
        // consulted for it. In `null` a control session cannot be minted in the
        // first place — so this should be unreachable. It is asserted anyway,
        // because "should be unreachable" is how a control session gets into a
        // zero-token episode and nobody notices until the data is unusable.
        if (null_mode_downgrade && session && session->is_control()) {
            session->mode = bridge::Session::Mode::OBSERVE;
            if (bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge][pipeline] resumed session %s was CONTROL under "
                    "pipeline mode=%s — forced to observe (%s)\n",
                    session->session_id.c_str(),
                    bridge::pipeline_mode_name(bridge::pipeline_mode()),
                    bridge::pipeline_mode_control_downgrade_reason());
                fflush(bridge::g_logfile);
            }
        }
        // Attach through the guarded helper so the ONE place that binds
        // a session to a slot is the one that validates the binding. Still under
        // g_client_mutex, so `slot_gen` cannot have moved since the check above;
        // the helper re-checks anyway rather than trusting the caller.
        if (!bridge::client_slot_attach_session(s, slot_gen, session,
                                                session->resume_token.c_str())) {
            const std::string orphan_id = session->session_id;
            if (did_resume) {
                // A RESUMED session must NOT be destroyed here.
                // resume_by_token already rebound it to (idx, slot_gen) under
                // the registry lock, and destroying it would throw away the very
                // claims the client came back for — turning a lost race into the
                // mid-episode arm change this code exists to prevent. Put it
                // back to DETACHED instead, still holding everything, still
                // resumable on the next attempt.
                bridge::g_session_registry.detach_from_slot(
                    orphan_id, idx, slot_gen, now_ms);
            } else {
                bridge::g_session_registry.destroy(orphan_id);
            }
            result.status = "slot_released";
            result.reason = "the slot was released while the handshake was being parsed";
            return result;
        }
        // Stamp the id the eviction path matches on. Under the same
        // mutex as the attach, and never read back off the Session pointer.
        s.session_id = session->session_id;
    }
    result.resumed = did_resume;

    if (did_resume) {
        // The slot binding was installed by resume_by_token under the REGISTRY
        // lock, so the stale-generation guard is armed from the instant the
        // rebind happened — there is no window in which an in-flight close could
        // detach the session we just handed back.
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] session %s RESUMED on slot=%d gen=%u (%s) — claims "
                "INTACT, primary=%u\n",
                session->session_id.c_str(), idx, slot_gen,
                result.identity_reason, session->primary_character_id);
            fflush(bridge::g_logfile);
        }
    } else {
        bridge::g_session_registry.attach_to_slot(session, idx, slot_gen, now_ms);
        bridge::g_session_registry.set_session_world(session, presented, current_epoch);
    }

    // A CLIENT-SUPPLIED identity is a declaration: route it through
    // one entry point so quarantined steering is restored (or refused) by
    // exactly the rule that governs the standalone action, and so a refuted
    // declaration also reaps the sessions whose claims it contradicts.
    if (client_declared) {
        bridge::world_identity_declare(presented);
        bridge::ipc_reconcile_declared_world(presented, current_epoch);
    }

    // A reattach cancels the detach report the abort ladder is watching.
    bridge::session_publish_detach_state();

    if (bridge::g_logfile) {
        fprintf(bridge::g_logfile,
                "[CK3-Bridge] Handshake v%d slot=%d client='%s' mode=%s session=%s\n",
                protocol_version, idx, client_name,
                bridge::session_mode_to_string(session->mode),
                session->session_id.c_str());
        fflush(bridge::g_logfile);
    }
    // A live session is a flush participant (early-flush condition
    // (b) and the round-robin fairness rotation). No-op in legacy mode.
    bridge::pipeline_register_session(session->session_id.c_str());
    // And if this session declared itself the episode's observer, it
    // becomes the ONE reader whose submission serves the read lane early.
    if (declares_observer) {
        // ── A CONTROL SESSION IS NEVER A LEGITIMATE EPISODE OBSERVER.
        // A FLOOR UNDER AN EXPLICIT DECLARATION, NOT MODE THROUGH A SIDE DOOR,
        // and the distinction is the whole reason this is admissible: CONFERRAL
        // by mode would be non-specific — every observe session would drive the
        // cadence and any attached diagnostic would perturb the world it
        // measures. REFUSAL by mode grants nothing; the privilege is still taken
        // only by explicit first-wins declaration, and this narrows who may
        // declare.
        //
        // WHAT IT CATCHES. First-wins is safe only if EXACTLY ONE client ever
        // sends the flag, and an episode has several sessions — the meter lane
        // (observe) and the driver's own control session at least. If both send
        // it the privilege goes to whoever handshakes first, and THE WRONG
        // WINNER FAILS SILENTLY: the read-lane trigger sits on a session that
        // does no reading, reads keep stalling exactly as without it, and
        // `pipeline.episode_observer` names a plausible session. This converts
        // that into a loud logged refusal.
        //
        // THE MINTED MODE, not the requested one: null mode downgrades every
        // client to observe, so judging the request would refuse a session the
        // bridge then made read-only.
        // NO BRANCH HERE ANY MORE. The mode floor moved INTO
        // pipeline_declare_episode_observer, which is the only caller of
        // set_privileged_reader — so the guarantee is a property of the
        // PRIVILEGE rather than of this call site. The if/else that used to live
        // here made it a property of one caller, and a caller that logged
        // REFUSED and then declared anyway conferred the read-lane trigger on a
        // control session while the old check, reading this site's source text,
        // passed 9/9.
        //
        // THE MINTED MODE, not the requested one: null mode downgrades every
        // client to observe, so judging the request would refuse a session the
        // bridge then made read-only.
        bridge::pipeline_declare_episode_observer(
            session->session_id.c_str(), client_name, session->mode);
    }
    //: RECORD THE DECLARATION BEFORE THE SESSION CAN ACCRUE ANYTHING.
    //: pipeline_note_session_open below starts the unavailability clock, and the
    //: detach path reads this flag to decide whether the session was ever a
    //: participant — so it must be true by the time either can observe it. Set on
    //: both the minted and the RESUMED path, because this runs after they join:
    //: a resumed seat re-declares on its new handshake and must not lose the flag.
    //:
    //: Only ever set to true here, never cleared: an existing declaration survives
    //: a resume that omits the field, which is the safe direction — losing it would
    //: turn a seat into a candidate for destruction.
    if (declares_seat) {
        session->declared_seat.store(true, std::memory_order_relaxed);
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] session %s DECLARED A SEAT (episode_seat=true) — "
                "pinned and accruing on detach even before its first claim\n",
                session->session_id.c_str());
            fflush(bridge::g_logfile);
        }
    }

    // §2.7: a CONTROL session starts accruing unavailability the moment it
    // connects — a session that handshakes and never speaks is not available.
    bridge::pipeline_note_session_open(session);

    result.session = session;
    return result;
}

// M1: embed the originating session_id into a queued action envelope so the
// game-thread drain can reinstall the owning ClientContext.
static std::string embed_session_id(const std::string& line,
                                    const char* session_id) {
    if (!session_id || !session_id[0]) return line;
    size_t pos = line.find('{');
    if (pos == std::string::npos) return line;
    std::string out;
    out.reserve(line.size() + 64);
    out.append(line, 0, pos + 1);
    out += "\"session_id\":\"";
    for (const char* p = session_id; *p; ++p) {
        if (*p == '\\' || *p == '"') out += '\\';
        out += *p;
    }
    out += "\",";
    out.append(line, pos + 1, std::string::npos);
    return out;
}
static int connected_client_count_locked() {
    int n = 0;
    for (int i = 0; i < MAX_CLIENTS; i++) if (bridge::slot_is_open(g_clients[i])) n++;
    return n;
}

// Backpressure threshold: if the kernel send buffer has more than this many
// bytes pending, skip the write rather than blocking the game/reader thread.
// The LARGEST reply the bridge is known to produce in normal service.
// enumerate_ai_chars walks 65,869 characters and was measured at roughly this
// size in one arm run. The threshold below is derived from it rather than chosen, so
// that the relationship — not the number — is what an acceptance checks.
static constexpr int LARGEST_OBSERVED_REPLY_BYTES = 66 * 1024;

// Was 32768, which NORMAL TRAFFIC GRAZED. That run dropped a reply at
// 33792 bytes pending — over by 1024, about 3%. A limit that ordinary replies
// cross by 3% is not a flood guard; it is an intermittent abort generator, and
// on a counting run it SELECTS ON COMPLETION, which is the one thing an
// episode-level instrument must not do.
//
// The rule: raise to >= 512KB, at least 8x the largest
// observed reply, so that only a genuine flood trips it. Kept as DROP-with-
// record rather than block: blocking on the serving thread is a real hang risk,
// and makes every drop counted on the heartbeat and every recorded drop
// name its rid and TIOCOUTQ margin — so a residual drop is an invalid episode
// with a named cause, not a silent selection.
//
// NOT DONE HERE, and deliberately: bounded-block-before-drop (wait up to the
// client's deadline for the reader to catch up, THEN drop with record) would
// SAVE the grazing cases outright rather than merely making them rarer. It is
// noted as further hardening, is more invasive, and is not required given the
// raise plus the record.
static constexpr int BACKPRESSURE_THRESHOLD = 8 * LARGEST_OBSERVED_REPLY_BYTES;

// Write one NDJSON frame (json_data + '\n') to a single client slot.
// Validates the slot's generation under its send_mtx so a released-and-reused
// slot can never receive a stale write (no cross-client leak). Returns true
// iff fully sent. On peer write failure we do NOT mutate slot membership here
// (that needs g_client_mutex, which we intentionally don't hold during the
// blocking poll/write); the reader loop's poll() reaps the dead fd via
// POLLHUP/EOF on its next iteration. Backpressure / send-timeout simply drop
// this frame, matching the original single-client send_observation policy.
// `out` (optional) records WHICH exit fired and how far the body got.
// Every `return false` below sets it, so an unset stage in a failure record
// means this function was not the one that failed — never "we did not look".
// `best_effort` (a keepalive ping, a broadcast: frames nobody waits on)
// writes only when the whole frame has room now and otherwise drops it whole,
// counted as backpressure; it never waits on a client that is not reading
// (frame_send.h has the measured stall this closes).
static bool send_to_slot(int idx, uint32_t gen, const char* json_data, size_t len,
                         bridge::SendOutcome* out = nullptr, bool best_effort = false) {
    auto fail = [&](bridge::SendStage st, size_t written, int e) {
        if (out) { out->stage = st; out->bytes_written = written;
                   out->bytes_total = len; out->err = e; }
        return false;
    };
    if (out) { out->bytes_total = len; }
    if (idx < 0 || idx >= MAX_CLIENTS) return fail(bridge::SendStage::kSlotClosed, 0, 0);
    ClientSlot& s = g_clients[idx];
    std::lock_guard<std::mutex> sl(s.send_mtx);
    if (!bridge::slot_is_open(s) || s.gen != gen)
        return fail(bridge::SendStage::kSlotClosed, 0, 0);  // released/reused since snapshot
    int fd = s.fd;

    int pending = 0;
    if (ioctl(fd, TIOCOUTQ, &pending) == 0 && pending > BACKPRESSURE_THRESHOLD) {
        // Count EVERY drop, atomically. The previous counter was a
        // function-level `static int` incremented from both the reader thread
        // and the game thread — a data race, so even the throttled number it
        // printed was not reliable. And being one static for the whole
        // function, it was shared across every slot, session and send path: the
        // "1 total dropped" in that run silenced the next 98 drops ANYWHERE, with
        // six agents running. The verbose line stays throttled for volume; the
        // COUNT is now on the heartbeat and cannot be silenced.
        const uint64_t n_drops =
            bridge::g_backpressure_drops.fetch_add(1, std::memory_order_relaxed) + 1;
        if (n_drops == 1 || (n_drops % 100) == 0) {
            if (bridge::g_logfile) fprintf(bridge::g_logfile,
                "[CK3-Bridge] Backpressure: dropping message to slot=%d "
                "(%d bytes pending, threshold %d, %llu dropped process-wide; "
                "THROTTLED to the 1st and every 100th across ALL slots — see "
                "backpressure_drops on the accept-thread heartbeat for the "
                "true count)\n",
                idx, pending, BACKPRESSURE_THRESHOLD,
                (unsigned long long)n_drops);
        }
        if (out) { out->pending_bytes   = pending;
                   out->threshold_bytes = BACKPRESSURE_THRESHOLD; }
        return fail(bridge::SendStage::kBackpressure, 0, 0);
    }

    bridge::SendOutcome local;
    const bool ok = bridge::write_frame(fd, json_data, len, g_send_timeout_ms, best_effort,
                                        out ? out : &local);
    if (!ok && best_effort && (out ? out : &local)->stage == bridge::SendStage::kBackpressure)
        bridge::g_backpressure_drops.fetch_add(1, std::memory_order_relaxed);
    return ok;
}

// Try to serve an envelope from the IPC thread. Returns true if processed
// (every reply sent), false if it should be queued for the game thread.
//
// — one execution thread for game objects. Classification:
//   TIER 0/1 (is_bridge_internal_query): bridge state, intent enqueuers that poll,
//     and the deferred-slot submitters; served HERE, on the IPC thread, in any
//     clock state. A handler that polls must never run on the thread it waits for.
//   TIER 2 (is_game_state_query): object-graph reads; handed to the game thread
//     (run_on_game_thread -> the session-pass drain) and waited for, paused or
//     running. The reply is built and sent here, byte for byte as before.
//   Everything else (is_game_thread_action and the unclassified) is queued.
// LEDGER THE MANAGEMENT VERBS.
//
// session(control) and session(release) leave NO ROW in actions.jsonl, and the
// reason is structural rather than an oversight. set_controlled_character and
// release_character are is_bridge_internal_query, so classify_polarity returns
// ANY; an envelope containing only them is all-ANY; pipeline_handle_envelope
// returns false for an all-ANY envelope ("its members cost the world nothing")
// and the reader's legacy ladder serves them inline. Never ticketed, so
// emit_keyed_result never runs, so no bridge_record is ever minted.
//
// The consequence is the one we most want witnessed: a REFUSED claim —
// watchlist_full, owned_by_other — is invisible to the ledger. diag25 refused
// 2578 claims and actions.jsonl records none of them.
//
// So broadcast a record of our own. NOT a second reply: the caller's answer is
// already routed to its slot, and a second frame keyed by the same request_id
// is exactly the double-answer refuses. This is an OBSERVATION, which
// is what the relay reads.
//
// No ticket is invented. The frame omits the key rather than printing
// tk_00000000 for a call that was never ticketed.
static void emit_management_ledger_record(const char* verb,
                                          const char* request_id,
                                          const std::string& response,
                                          bridge::Session* session) {
    if (!bridge::is_management_ledger_verb(verb)) return;

    //: READ UNDER THE SESSION'S OWN MUTEX, then pass the values in. The frame
    //: builder is deliberately lock-free and socket-free so a host probe can
    //: obtain producer bytes with no game running; that only works if the two
    //: things it cannot reach from a header — this lock and the envelope clock —
    //: stay on this side of the call.
    std::string sid;
    uint32_t cid = 0;
    if (session) {
        std::lock_guard<std::mutex> lk(session->mutex);
        sid = session->session_id;
        cid = session->primary_character_id;
    }

    //: The frame carries the caller's id under `caller_request_id`,
    //: NEVER `request_id`. request_id is what makes a frame a REPLY: both readers
    //: pop the caller's pending future on the FIRST frame bearing the id, before
    //: any type dispatch (the MCP server's bridge listener,
    //: mcp_server.py _bridge_listener), and the schema states request_id is the only
    //: discriminator. The order is not a race either: this send and the handler's
    //: own reply are both in try_inline_safe_query's TIER-1 arm, this one first,
    //: no branch between them, because dispatch_action_with_response only FILLS
    //: the buffer. Cited by FUNCTION deliberately — line numbers go
    //: stale, and
    //: a host acceptance asserts the ordering by measurement so this prose cannot
    //: rot silently. RENAMED RATHER THAN DROPPED: the pop
    //: cannot match, the real reply resolves the future, and the value survives
    //: for decision rows instead of becoming null. The relay is unaffected —
    //: records_in admits on bridge_record being a Mapping and session_id being
    //: non-empty, and only ever COPIED request_id.
    //:
    //: The COMPOSITION lives in management_ledger_frame.h and has one body, which
    //: bridge/test/mgmt_ledger_probe.cpp calls to obtain these exact bytes. It was
    //: inline here, and the probe assembled its own copy: a producer nothing
    //: compared to, beside a relay fixture hand-shaped to the consumer. Those two
    //: agreed with each other while a recorded episode's bundle held zero ledger rows.
    const std::string frame = bridge::build_management_ledger_frame(
        verb, request_id, response, sid, cid,
        bridge::g_tick_id.load(std::memory_order_relaxed),
        build_envelope_clock_fragment());
    if (frame.empty()) return;   //: unreachable via the guard above; not assumed

    //: BROADCAST, not send. This emitter is reached from inside
    //: try_inline_safe_query, so it runs on the READER thread with
    //: g_send_target_slot set — and send_observation would therefore unicast this
    //: record back to the agent that made the call. The record's audience is the
    //: observer, never the caller, so the routing must not depend on which thread
    //: happens to reach the emitter.
    //:
    //: WHAT THE MISROUTING DOES *NOT* EXPLAIN. That episode shows zero ledger frames in
    //: the sealed bundle, and it is tempting to read that as the unicast having
    //: hidden them from the relay. A live read refutes that: the CALLER did not
    //: receive them either — zero record-shaped replies across 584 recorded
    //: tool_results, against 1151 management dispatches. So nobody received the
    //: frames, and the misrouting is a real defect that is nevertheless NOT the
    //: cause of that zero. An earlier version of this note asserted the causal
    //: reading and a ~386 denominator; both are WITHDRAWN as unobserved. The
    //: emitter IS compiled into the .so that episode loaded (the strings witness on
    //: the emitter-unique literal below reads 1, and 0 on the superseded .so), and
    //: the symptom could not have shown in that population anyway: the client
    //: builds its tool_result in redesign.py's session_impl and discards the
    //: frame, and the one field the record lacks (controlled_primary) triggers a
    //: fallback that returns the right answer — so the hazard was absorbed by a
    //: fallback added for an unrelated reason. Compiled in / reached / sent /
    //: received are FOUR claims; received is the one still open.
    broadcast_observation(frame.c_str(), frame.size());
}

// Run one handler on the game thread (the session-pass drain) and wait
// for it, at most kGameThreadReadWaitMs; a drain that did not run it answers a
// typed game_thread_timeout (and the job, still queued, is abandoned). The
// originating session is reinstalled there by id; the dispatch is
// sigsetjmp-guarded on the thread that runs it.
static void serve_on_game_thread(const char* action, const std::string& inner_json,
                                 const std::string& sid, std::string* out) {
    const std::string atype(action);
    const bool ran = run_on_game_thread(
        [atype, inner_json, sid](std::string* o) {
            bridge::ClientContext c;
            c.session = sid.empty() ? nullptr : bridge::g_session_registry.find(sid.c_str());
            bridge::ClientContextGuard ctx_guard(&c);
            g_in_protected_region = true;
            // savesigs=1: restore the signal mask on siglongjmp so SIGSEGV
            // is not left blocked on the game thread after a recovery.
            if (sigsetjmp(g_recovery_point, 1) == 0) {
                dispatch_action_with_response(atype.c_str(), inner_json.c_str(), o);
            } else {
                *o = MEMORY_ACCESS_FAULT_REPLY;
                if (bridge::g_logfile) fprintf(bridge::g_logfile,
                    "[CK3-Bridge] SIGSEGV in game-thread read: %s\n", atype.c_str());
            }
            g_in_protected_region = false;
        },
        kGameThreadReadWaitMs, out);
    if (!ran) {
        char err[512];
        snprintf(err, sizeof(err),
            "{\"error\":\"game_thread_timeout\",\"action\":\"%s\",\"waited_ms\":%d,"
            "\"hint\":\"The game-thread drain did not run this read in time "
            "(a load in progress, or no session-pass hook and the clock stopped). "
            "Nothing was read.\"}",
            action, kGameThreadReadWaitMs);
        *out = err;
        if (bridge::g_logfile) fprintf(bridge::g_logfile,
            "[CK3-Bridge] game-thread read NOT RUN within %d ms: %s (jobs pending=%zu)\n",
            kGameThreadReadWaitMs, action, game_thread_jobs_pending());
    }
}

static bool try_inline_safe_query(const std::string& msg,
                                  bridge::Session* session) {
    // Parse the envelope with rapidjson
    rapidjson::Document envelope;
    envelope.Parse<rapidjson::kParseIterativeFlag>(msg.c_str());
    if (envelope.HasParseError() || !envelope.IsObject()) return false;

    // Must have "actions" array
    if (!envelope.HasMember("actions") || !envelope["actions"].IsArray()) return false;

    const rapidjson::Value& actions = envelope["actions"];
    if (actions.Empty()) return false;

    // First pass: serve inline only when EVERY action is an IPC-thread call or a
    // game-thread read; anything else sends the whole envelope to the queue.
    for (rapidjson::SizeType i = 0; i < actions.Size(); i++) {
        const rapidjson::Value& inner = actions[i];
        if (!inner.IsObject() || !inner.HasMember("action") || !inner["action"].IsString()) {
            return false;
        }
        const char* atype = inner["action"].GetString();
        if (!is_bridge_internal_query(atype) && !is_game_state_query(atype)) {
            return false;  // Not a query we can serve inline (falls through to queue)
        }
    }

    // Second pass: process each action inline
    for (volatile rapidjson::SizeType i = 0; i < actions.Size(); i++) {
        const rapidjson::Value& inner = actions[i];

        // Copy action_type to a local buffer so it survives longjmp safely
        char action_type_buf[128] = {};
        {
            const char* at = inner["action"].GetString();
            size_t at_len = inner["action"].GetStringLength();
            if (at_len >= sizeof(action_type_buf)) at_len = sizeof(action_type_buf) - 1;
            memcpy(action_type_buf, at, at_len);
        }
        if (action_type_buf[0] == '\0') continue;

        // Serialize inner action object back to JSON string for dispatch
        rapidjson::StringBuffer sb;
        rapidjson::Writer<rapidjson::StringBuffer> writer(sb);
        inner.Accept(writer);
        std::string inner_json(sb.GetString(), sb.GetSize());

        // Extract request_id
        char request_id[128] = {};
        if (inner.HasMember("request_id") && inner["request_id"].IsString()) {
            const char* rid_str = inner["request_id"].GetString();
            size_t rid_len = inner["request_id"].GetStringLength();
            if (rid_len >= sizeof(request_id)) rid_len = sizeof(request_id) - 1;
            memcpy(request_id, rid_str, rid_len);
            request_id[rid_len] = '\0';
        }

        std::string response_out;

        // Record the in-flight request for the WHOLE dispatch below,
        // before any branch is chosen. It has to cover every tier: the timeout
        // we are chasing named get_tick_info (Tier 1) while the thread was
        // plausibly occupied by something else entirely, so scoping this to the
        // slow-looking paths would miss precisely the case it exists for.
        bridge::InflightScope inflight_scope(action_type_buf, request_id);

        std::string sid;
        if (session) {
            std::lock_guard<std::mutex> lk(session->mutex);
            sid = session->session_id;
        }

        // --- TIER 0: the deferred calls, under the single-flight lock ---
        // CB validity / acceptance / trigger / decision-eval / faction / cascade
        // submit a game-thread query slot and poll for its verdict. They
        // are game-thread reads now (is_game_state_query), so the whole handler
        // runs in the drain and services its own slot there
        // (service_slots_if_game_thread); query_interaction_check, which enqueues
        // a check INTERACTION intent and polls for it, stays on this thread (it
        // could not poll from the thread that drains). Both keep the deferred
        // single-flight lock, taken here. This runs before Tier 1/2 because the
        // deferred set overlaps both.
        if (is_deferred_drain_action(action_type_buf)) {
            if (bridge::g_trace && bridge::g_logfile) fprintf(bridge::g_logfile,
                "[CK3-Bridge] Inline query (deferred-drain): %s (request_id=%s)\n",
                action_type_buf, request_id);
            const bool on_game_thread_class = is_game_state_query(action_type_buf);
            const char* atype_local = action_type_buf;
            const std::string& inner_json_local = inner_json;
            bridge::run_deferred_single_flight(
                [&](std::string* o) {
                    if (on_game_thread_class) {
                        serve_on_game_thread(atype_local, inner_json_local, sid, o);
                        return;
                    }
                    g_in_protected_region = true;
                    if (sigsetjmp(g_recovery_point, 1) == 0) {
                        dispatch_action_with_response(atype_local,
                                                      inner_json_local.c_str(), o);
                    } else {
                        *o = MEMORY_ACCESS_FAULT_REPLY;
                    }
                    g_in_protected_region = false;
                },
                &response_out);

        // --- TIER 1: Bridge-internal queries — always safe ---
        } else if (is_bridge_internal_query(action_type_buf)) {
            if (bridge::g_trace && bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Inline query (bridge-internal): %s (request_id=%s)\n",
                    action_type_buf, request_id);
            g_in_protected_region = true;
            if (sigsetjmp(g_recovery_point, 1) == 0) {
                dispatch_action_with_response(action_type_buf, inner_json.c_str(), &response_out);
            } else {
                response_out = MEMORY_ACCESS_FAULT_REPLY;
            }
            g_in_protected_region = false;
            // The two management verbs get a ledger row here, because
            // this is the only place they are ever served.
            emit_management_ledger_record(action_type_buf, request_id,
                                          response_out, session);

        // --- TIER 2: Game-state reads — on the game thread, in either clock state ---
        // The read runs inside the session-pass drain: serial with every engine
        // command and the whole daily tick, so it can neither race the AI
        // workers nor see a half-applied tick (which is why the torn-read
        // re-read and the paused-only gate are gone). The originating session
        // is reinstalled there by id. The drain refreshes the readable-range
        // table before reads (bridge_init.cpp refresh_ranges_for_reads).
        } else if (is_game_state_query(action_type_buf)) {
            if (bridge::g_trace && bridge::g_logfile) fprintf(bridge::g_logfile,
                "[CK3-Bridge] Inline query (game thread): %s (request_id=%s)\n",
                action_type_buf, request_id);
            serve_on_game_thread(action_type_buf, inner_json, sid, &response_out);
        }

        // Trace dispatch → inject → send_observation for bridge_timeout triage.
        // Logs at each boundary so a dropped response reveals which stage ate it.
        if (bridge::g_trace && bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] BT_TRACE dispatch_done: action=%s rid=%s resp_empty=%d resp_size=%zu\n",
                action_type_buf, request_id, response_out.empty() ? 1 : 0, response_out.size());
            fflush(bridge::g_logfile);
        }

        // Inject request_id + live tick/game_date into response.
        if (!response_out.empty() && response_out[0] == '{') {
            std::string injected = "{";
            if (request_id[0]) {
                injected += "\"request_id\":\"";
                injected += request_id;
                injected += "\",";
            }
            injected += build_envelope_clock_fragment();  // "tick":N,"game_date":"..."
            injected += ",";
            injected += response_out.substr(1);
            response_out = std::move(injected);
        }

        if (!response_out.empty()) {
            // Capture the target BEFORE the send — send_to_slot may
            // clear or the slot may be reused, and a target read afterwards
            // would describe a different state than the one that was used.
            const int      rr_slot = g_send_target_slot;
            const uint32_t rr_gen  = g_send_target_gen;
            bridge::SendOutcome rr_out;
            g_last_send_outcome = &rr_out;
            bool sent_ok = send_observation(response_out.c_str(), response_out.size());
            g_last_send_outcome = nullptr;
            // The elapsed comes from the in-flight record, which
            // already stamped this request's start on the same CLOCK_MONOTONIC
            // the log prefix uses. If the seqlock read is not stable, or the
            // slot is no longer busy, the elapsed is UNKNOWN and says so — it
            // is never reported as 0, which would read as an instant reply.
            const bridge::InflightView rr_v =
                bridge::inflight_read(bridge::inflight_now_ms());
            const uint64_t rr_elapsed = (rr_v.stable && rr_v.busy)
                                      ? rr_v.age_ms : bridge::kElapsedUnknown;
            bridge::record_reply(action_type_buf, request_id, sent_ok,
                                 response_out.size(), rr_slot, rr_gen, &rr_out,
                                 rr_elapsed);
        } else {
            bridge::record_empty_reply(action_type_buf, request_id);
        }
    }

    return true;
}

// The last-line guard on the
// g_msg_queue fall-through.
//
// Anything that reaches this point would be pushed to g_msg_queue, which the
// game-thread drain empties every session pass, paused or running.
//
//   An UNREGISTERED action name (query_titles, overlay's query_title,
//   any typo) has no handler at all — queued it would only learn
//   "unknown_action" from the drain. We fast-fail these inline via
//   is_registered_action() (dispatch_router.cpp — generated from the same
//   table as the dispatch chain, so it cannot drift). Deliberately NOT gated
//   on the snapshot.cpp classifier lists: legit Tier-3/unclassified actions
//   must still queue.
//
//   "handshake" sent as an ACTION lands here too (it is not a
//   registered action) and gets a typed redirect instead of a
//   silent stall.
//
// Envelopes are consumed whole or not at all: a partially-rejected envelope
// would still queue and the drain would then emit duplicate replies for the
// rejected members. So the envelope is consumed only when ALL members are
// unregistered (a pure unknown_action batch); a mixed one queues, and the
// drain answers its unknown members with unknown_action.
//
// Returns true if the envelope was handled (replies sent), false if the
// caller should fall through to its normal queue path.
static bool try_queue_fallthrough_rejection(const std::string& msg) {
    rapidjson::Document envelope;
    envelope.Parse<rapidjson::kParseIterativeFlag>(msg.c_str());
    if (envelope.HasParseError() || !envelope.IsObject()) return false;
    if (!envelope.HasMember("actions") || !envelope["actions"].IsArray()) return false;

    const rapidjson::Value& actions = envelope["actions"];
    if (actions.Empty()) return false;

    bool all_unregistered = true;
    for (rapidjson::SizeType i = 0; i < actions.Size(); i++) {
        const rapidjson::Value& inner = actions[i];
        if (!inner.IsObject() || !inner.HasMember("action") || !inner["action"].IsString()) {
            return false;
        }
        if (is_registered_action(inner["action"].GetString())) {
            all_unregistered = false;
        }
    }

    if (!all_unregistered) return false;

    // Consume the envelope: one typed reply per inner action, preserving
    // request_id when supplied (as every typed refusal on this thread does).
    for (rapidjson::SizeType i = 0; i < actions.Size(); i++) {
        const rapidjson::Value& inner = actions[i];
        const char* action_type = inner["action"].GetString();
        const bool compiled_out = bridge::debug_verb_compiled_out(action_type);

        char request_id[128] = {};
        if (inner.HasMember("request_id") && inner["request_id"].IsString()) {
            const char* rid_str = inner["request_id"].GetString();
            size_t rid_len = inner["request_id"].GetStringLength();
            if (rid_len >= sizeof(request_id)) rid_len = sizeof(request_id) - 1;
            memcpy(request_id, rid_str, rid_len);
            request_id[rid_len] = '\0';
        }

        std::string resp;
        resp.reserve(384);
        resp += '{';
        if (request_id[0]) {
            resp += "\"request_id\":\"";
            resp += request_id;
            resp += "\",";
        }
        resp += build_envelope_clock_fragment();  // "tick":N,"game_date":"..."
        resp += ',';
        if (compiled_out) {
            // Same shape as dispatch_router.cpp:refuse_debug_verb.
            resp += "\"success\":false,\"error\":\"unavailable_in_release\",\"action\":\"";
            resp += action_type;
            resp += "\"}";
        } else {
            // Fast-fail: same shape as dispatch_action's unknown tail.
            resp += "\"success\":false,\"error\":\"unknown_action\",\"action\":\"";
            resp += action_type;
            resp += '"';
            if (strcmp(action_type, "handshake") == 0) {
                // A misframed handshake-as-action — typed redirect.
                resp += ",\"hint\":\"handshake is a frame type, not an action: "
                        "send {\\\"type\\\":\\\"handshake\\\"} as its own NDJSON line.\"";
            }
            resp += '}';
        }

        send_observation(resp.c_str(), resp.size());

        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] Queue fall-through reject: action=%s rid=%s %s\n",
                action_type, request_id[0] ? request_id : "(none)",
                compiled_out ? "unavailable_in_release" : "unknown_action");
            fflush(bridge::g_logfile);
        }
    }

    return true;
}

// Background reader thread — polls ALL connected client slots, reads NDJSON,
// answers inline (routing the reply to the originating slot via the
// thread-local target) or queues mutating actions for on_tick.
//
// ONE LINE PER SLOT PER ROUND. This thread is the only
// one that serves any client, and a Tier-2 read blocks it until the game-thread
// drain has run that read (serve_on_game_thread, up to kGameThreadReadWaitMs
// each). It does not serve EVERY complete line of a slot's read() chunk before it
// looked at another slot, so a client that issued a batch of reads together held
// every other client for the whole batch. In a seated episode that was the
// seat's observe: its pushed-warnings step reads query_realm once per direct
// vassal, concurrently (32 for the king of France), and the meter's
// get_tick_info -- a Tier-1 read that needs no game thread -- waited behind the
// batch and timed out at the meter's 15 s on 47 of 51 observes of one seat in a
// pilot run. Now complete lines go to
// a per-slot FIFO and each round serves at most one line of each slot, starting
// one slot further on each round, so a waiting client is held for at most one
// line of each other busy client. Within a slot the order is unchanged. A slot
// with queued lines is not read again until they are served, so the FIFO holds
// at most one read() of lines and a flooding client is still pushed back by its
// socket. A slot that hangs up, errors or overruns a line has its queued lines
// served before it is released: every line taken off the socket runs, as when
// they ran at read time (test_reader_fairness).
//
// Fairness moved the cost to the seats. Each of those
// vassal reads was a ~0.9 s walk of the character table on the game thread
// (count_realm_counties), so a round of six seats' batches held this thread
// ~0.9 s per line and the king's 32 lines took ~30 s, most past his read
// timeout. The seat now sends ONE line, query_realm with `character_ids`, served
// from one walk (query_handlers.cpp query_realm_batch, realm_tally.h): it holds
// this thread about as long as one single read did, so the bound above (one line
// of each other busy client) is unchanged
// (README.md).
static void reader_loop() {
    bridge::register_thread(bridge::ThreadRole::IpcReader);
    // Mask SIGALRM on this thread — the watchdog timer targets the game thread
    // via SIGEV_THREAD_ID, but as belt-and-suspenders we block SIGALRM here
    // so it cannot be delivered to the reader thread even if alarm() is used.
    {
        sigset_t mask;
        sigemptyset(&mask);
        sigaddset(&mask, SIGALRM);
        pthread_sigmask(SIG_BLOCK, &mask, nullptr);
    }

    static constexpr size_t READ_BUF_SIZE = 65536;
    char read_buf[READ_BUF_SIZE];

    // Reader-thread-local per-slot framing + keepalive state. seen_gen detects
    // slot reuse (a released slot re-adopted by a new client) and resets the
    // accumulator so frames from the old and new client never run together.
    std::string line_bufs[MAX_CLIENTS];
    std::deque<std::string> queued[MAX_CLIENTS];   // complete lines not yet served
    int idle_cycles[MAX_CLIENTS] = {0};
    uint32_t seen_gen[MAX_CLIENTS] = {0};
    int round_start = 0;

    auto reset_if_reused = [&](int idx, uint32_t cur_gen) {
        if (seen_gen[idx] != cur_gen) {
            seen_gen[idx] = cur_gen;
            line_bufs[idx].clear();
            queued[idx].clear();
            idle_cycles[idx] = 0;
        }
    };

    // Serve ONE complete line of slot idx. Returns true when the slot was
    // released while serving it (the Windows token gate), so the caller stops
    // serving that slot.
    auto serve_line = [&](int idx, int cur_fd, uint32_t cur_gen, const std::string& line_buf) -> bool {
        (void)cur_fd;   // read only by the Windows token gate
        // Deep nesting overflows the stack in RapidJSON's
        // recursive Accept(). Refuse the line before any parse.
        if (bridge::json_depth_exceeds(line_buf.data(), line_buf.size(),
                                       bridge::kMaxJsonDepth)) {
            if (bridge::g_logfile) fprintf(bridge::g_logfile,
                "[CK3-Bridge] slot=%d line refused: nesting deeper than %d\n",
                idx, bridge::kMaxJsonDepth);
            static const char kTooDeep[] =
                "{\"type\":\"error\",\"error\":\"json_too_deep\"}";
            send_to_slot(idx, cur_gen, kTooDeep, sizeof(kTooDeep) - 1);
            return false;
        }

        // An ACTIONS envelope is never a
        // handshake. Without the "actions" exclusion, a misframed
        // {"actions":[{"action":"handshake",...}]} whose text also
        // contained "type" matched this substring test, got a plain
        // handshake_ack (no request_id), and the caller stalled forever
        // waiting for a request_id-matched reply — in ANY pause state.
        // Such envelopes now flow down the normal action path, where the
        // unregistered-name guard answers them with a typed redirect.
#ifdef _WIN32
        // The token gate: a slot that has not authenticated may send
        // exactly one line, and it must be {"auth":"<token>"}.
        {
            bool authed;
            {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                authed = g_clients[idx].fd == cur_fd && g_clients[idx].gen == cur_gen &&
                         g_clients[idx].authed;
            }
            if (!authed) {
                const bool ok = ck3_ipc_token_ok(line_buf);
                {
                    std::lock_guard<std::mutex> lock(g_client_mutex);
                    if (g_clients[idx].fd == cur_fd && g_clients[idx].gen == cur_gen) {
                        if (ok) g_clients[idx].authed = true;
                    }
                }
                if (ok) {
                    static const char kOk[] = "{\"type\":\"auth_ok\"}";
                    send_observation(kOk, sizeof(kOk) - 1);
                    if (bridge::g_logfile) fprintf(bridge::g_logfile,
                        "[CK3-Bridge] slot=%d authenticated (endpoint token)\n", idx);
                    return false;
                }
                static const char kNo[] = "{\"type\":\"error\",\"error\":\"auth_refused\","
                    "\"hint\":\"send {\\\"auth\\\":\\\"<token from endpoint.json>\\\"} as the first line\"}";
                send_observation(kNo, sizeof(kNo) - 1);
                if (bridge::g_logfile) fprintf(bridge::g_logfile,
                    "[CK3-Bridge] REFUSED slot=%d: first line is not the endpoint token\n", idx);
                std::lock_guard<std::mutex> lock(g_client_mutex);
                if (g_clients[idx].fd == cur_fd && g_clients[idx].gen == cur_gen)
                    release_slot_locked(idx, "auth refused");
                return true;
            }
        }
#endif
        bool is_handshake = (line_buf.find("\"type\"") != std::string::npos &&
                             line_buf.find("\"handshake\"") != std::string::npos &&
                             line_buf.find("\"handshake_ack\"") == std::string::npos &&
                             line_buf.find("\"actions\"") == std::string::npos);

        if (is_handshake) {
            // A handshake carries the resume token, which never reaches
            // a log (log_redact.h); the rest of the line is kept.
            if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Handshake received (slot=%d): %s\n", idx, bridge::redact_for_log(line_buf).c_str());

            // M1: parse handshake params and create/attach a session to this slot.
            HandshakeResult hs_result = handle_handshake_for_slot(idx, cur_gen, line_buf);
            const char* session_id = hs_result.session ? hs_result.session->session_id.c_str() : "";
            // Echo the mode the bridge ACTUALLY minted. A v1
            // (legacy) handshake always yields "control" even if it named a
            // mode, so a client cannot otherwise tell whether its observe
            // request was honoured. Empty when no session was minted.
            const char* session_mode = hs_result.session
                ? bridge::session_mode_to_string(hs_result.session->mode) : "";
            // Hand back the SERVER-MINTED resume token.  A
            // client cannot resume a session whose token it was never
            // given, which is the point — the token is an authorisation
            // over a claim set, not a label.
            const char* resume_token = hs_result.session
                ? hs_result.session->resume_token.c_str() : "";

            // Leg (e): WHAT WE ACTUALLY SAW, beside what we
            // expected. `binary_build_id` keeps its name and its
            // meaning — ck3_version::BUILD_ID_HEX, the EXPECTED
            // constant the offsets were cut against — because renaming
            // a wire field is its own hazard. `observed_build_id` is
            // the new one, and it is the only value in this ack that is
            // unique to WHAT RAN rather than to a tree.
            const bridge::BuildIdWitness& bidw = bridge::build_id_witness();

            // Grown from 2048 with the six fields: a truncated
            // ack is a SILENT provenance failure, which is the exact
            // class of defect this code exists to end.
            char ack_buf[4096];
            const int ack_len = snprintf(ack_buf, sizeof(ack_buf),
                "{\"type\":\"handshake_ack\","
                "\"binary_build_id\":\"%s\","
                "\"observed_build_id\":\"%s\","
                "\"build_id_status\":\"%s\","
                "\"build_id_strict_effective\":%s,"
                "\"build_id_strict_compiled\":%s,"
                "\"build_id_strict_env\":\"%s\","
                "\"build_id_loosen_attempted\":%s,"
                "\"offset_revision\":%d,"
                "\"offset_date\":\"%s\","
                "\"build_git_sha\":\"%s\","
                "\"build_git_branch\":\"%s\","
                "\"build_git_dirty\":\"%s\","
                "\"build_offsets_md5\":\"%s\","
                "\"build_time\":\"%s\","
                "\"status\":\"%s\","
                "\"reason\":\"%s\","
                "\"session_id\":\"%s\","
                "\"session_mode\":\"%s\","
                // WHICH MODE MINTED THAT session_mode.
                // `session_mode` alone cannot answer the question a
                // client actually has, which is "can I act?" — an
                // observe session in `null` MAY set the clock
                // (mode_admits_observer_clock_verbs) and one in any
                // other mode may not. Without this field the only way
                // to tell those apart is to ISSUE A VERB AND SEE, and
                // a client that must act to discover it cannot refuse
                // before acting. The mode is not a secret — it is
                // already on every get_tick_info — this just puts it
                // where the decision is made.
                "\"pipeline_mode\":\"%s\","
                "\"session_state\":\"%s\","
                "\"resume_token\":\"%s\","
                "\"resumed\":%s,"
                "\"resume_status\":\"%s\","
                "\"resume_identity_reason\":\"%s\"}",
#ifdef _WIN32   // the ck3.exe this library is for, in the spelling observed_build_id has
                bridge::os::pinned_identity().codeview_hex,
#else
                ck3_version::BUILD_ID_HEX,
#endif
                bidw.observed_hex.c_str(),
                bridge::build_id_check_string(bidw.status),
                bidw.strict_effective ? "true" : "false",
                bidw.strict_compiled ? "true" : "false",
                bidw.strict_env.c_str(),
                bidw.loosen_attempted ? "true" : "false",
                ck3_version::OFFSET_REVISION,
                ck3_version::OFFSET_DATE,
                bridge_provenance::GIT_SHA,
                bridge_provenance::GIT_BRANCH,
                bridge_provenance::GIT_DIRTY,
                bridge_provenance::OFFSETS_MD5,
                bridge_provenance::BUILD_TIME,
                hs_result.status,
                hs_result.reason,
                session_id,
                session_mode,
                bridge::pipeline_mode_name(bridge::pipeline_mode()),
                session_state_string(),
                resume_token,
                hs_result.resumed ? "true" : "false",
                hs_result.resume_status,
                hs_result.identity_reason);
            // A TRUNCATED ack is a silent provenance failure —
            // the client would parse a partial JSON object, or none, and
            // the gate that is supposed to refuse the episode would
            // instead see "the bridge reported nothing". snprintf tells
            // us what it WOULD have written, so say so out loud.
            if (ack_len < 0 || (size_t)ack_len >= sizeof(ack_buf)) {
                if (bridge::g_logfile)
                    fprintf(bridge::g_logfile,
                            "[CK3-Bridge] FATAL: handshake_ack TRUNCATED "
                            "(needed %d bytes, buffer %zu) — the client "
                            "will see no build provenance\n",
                            ack_len, sizeof(ack_buf));
            }
            // Splice the provenance fields in after "type". Built
            // separately because env values are unbounded.
            static const char kAckHead[] = "{\"type\":\"handshake_ack\",";
            std::string ack(kAckHead);
            ack += handshake_provenance_fields();
            ack += ',';
            // The demo verbs this build has beyond the script templates
            // (ck3demo/letters/post.py refuses letters = "game" unless
            // demo_letter_text is listed). Empty outside a demo game, where
            // every demo verb is refused (demo_mode_off) anyway.
            ack += "\"demo_capabilities\":";
            ack += bridge::demo_mode::on() ? bridge::script_tpl::kDemoCapabilitiesJson : "[]";
            ack += ',';
            ack += ack_buf + (sizeof(kAckHead) - 1);
            // Targeted reply to the connecting slot only (not broadcast).
            send_to_slot(idx, cur_gen, ack.data(), ack.size());
            if (hs_result.session) {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                if (g_clients[idx].gen == cur_gen) g_clients[idx].handshaked = true;
            }
            if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Handshake acknowledged (slot=%d, status=%s, session=%s)\n", idx, hs_result.status, session_id);

            // Refused handshakes close the slot after the error ack is sent.
            if (strcmp(hs_result.status, "ok") != 0) {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                if (g_clients[idx].gen == cur_gen) release_slot_locked(idx, "handshake refused");
            }
        } else {
            // M1: install the slot's session as the current request context
            // for any inline dispatch (read-only queries resolve to the
            // session's primary; queued mutations carry session_id and are
            // reinstalled on the game thread).
            bridge::Session* slot_session = nullptr;
            {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                if (g_clients[idx].gen == cur_gen) slot_session = g_clients[idx].session;
            }
            bridge::ClientContext ctx;
            ctx.session = slot_session;
            ctx.slot = nullptr;  // IPC thread; no slot back-pointer needed here
            bridge::ClientContextGuard ctx_guard(&ctx);

            // §2.7: ANY submission OR read from a control session resets
            // its silence. Before the legacy/pipeline fork on purpose —
            // a read served by the synchronous fast path is still
            // activity, and an experiment must not record a hole that
            // exists only because the agent polled instead of acting.
            bridge::pipeline_note_session_activity(slot_session);

            // The pipeline conductor's first stop. In
            // LEGACY mode (the default) this is one relaxed atomic
            // load and a `return false`, so the ladder below runs
            // exactly as it did before — that indistinguishability is
            // the acceptance gate for the task, not an aspiration.
            // In pipeline mode it buffers the call and returns a ticket,
            // EXCEPT for ANY-polarity calls, which fall through to the
            // synchronous inline path below because the whole ops ladder
            // polls them (ck3_game_selfheal.sh, operator_page.sh,
            // overlay_poller.py, run_monitor.py).
            // ── REFUSE A MALFORMED ENVELOPE, DO NOT QUEUE IT ──
            // Every handler in the ladder below requires a top-level
            // "actions" ARRAY. An envelope without one — a bare
            // {"action":"..."}, an {"action_type":...}, a typo in the key
            // — failed all of them and fell through to g_msg_queue, where
            // it sat until the game thread drained it and produced
            // nothing the sender could match.
            //
            // WHY THAT IS WORSE THAN AN ERROR. The queue's replies are
            // BROADCAST (the game thread has no send target; clients match
            // by request_id). So a caller whose envelope was never
            // understood does not get silence — it gets the NEXT
            // broadcast, which is another request's answer, well-formed
            // and complete and about something else entirely.
            //
            // A live probe hit exactly this probing a live world: two malformed
            // envelopes each came back with a full query_character payload
            // for Harold Godwinson. They read a field off it, wrote the
            // OPPOSITE of the truth into a report, and caught it only
            // because they recognised the character name. A protocol that
            // answers a question you did not ask, in the right shape, is
            // the plausible-wrong-answer family at the transport layer.
            //
            // The refusal names the key that was missing, so the caller
            // learns what to fix rather than that "something" was wrong.
            if (!bridge::envelope_has_actions_array(line_buf.c_str())) {
                char err[320];
                snprintf(err, sizeof err,
                    "{\"success\":false,\"error\":\"malformed_envelope\","
                    "\"reason\":\"no top-level \\\"actions\\\" array\","
                    "\"hint\":\"send {\\\"actions\\\":[{\\\"action\\\":...,"
                    "\\\"params\\\":...,\\\"request_id\\\":...}]} after the "
                    "handshake; replies are matched by request_id\"}");
                send_observation(err, strlen(err));
                if (bridge::g_logfile) fprintf(bridge::g_logfile,
                    "[CK3-Bridge] REFUSED a malformed envelope on slot=%d "
                    "(no \"actions\" array) — refusing rather than queueing, "
                    "because a queued envelope's caller reads the next "
                    "BROADCAST as its own answer\n", idx);
            } else if (bridge::pipeline_handle_envelope(line_buf, slot_session)) {
                // Buffered + acknowledged (or answered, for `check`).
            } else if (try_inline_safe_query(line_buf, slot_session)) {
                // Processed inline — reply already routed to this slot.
            } else {
                SessionState state = get_session_state();
                if (state != SessionState::ACTIVE) {
                    char err_buf[256];
                    snprintf(err_buf, sizeof(err_buf),
                        "{\"error\":\"game_not_loaded\",\"state\":\"%s\"}",
                        session_state_string());
                    send_observation(err_buf, strlen(err_buf));
                    if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Rejected action (slot=%d state=%s)\n",
                            idx, session_state_string());
                } else if (try_queue_fallthrough_rejection(line_buf)) {
                    // An envelope of unregistered names
                    // answered inline with unknown_action.
                } else {
                    // Queue for the game-thread drain. The drained response is broadcast
                    // (game thread has no send target); the originating
                    // client matches it by request_id.
                    std::string session_id;
                    {
                        std::lock_guard<std::mutex> lock(g_client_mutex);
                        if (g_clients[idx].gen == cur_gen && g_clients[idx].session)
                            session_id = g_clients[idx].session->session_id;
                    }
                    std::string tagged = embed_session_id(line_buf, session_id.c_str());
                    std::lock_guard<std::mutex> lock(g_queue_mutex);
                    g_msg_queue.push_back(std::move(tagged));
                    g_queue_cv.notify_one();
                }
            }

            // The READER-THREAD anchor of
            // the pulse ledger. This envelope's inline dispatch is over,
            // so any pulse THIS thread still has open is leaked — the
            // same argument as the drain anchor in bridge_init.cpp, and
            // the one that covers the ~21 ALLOW_RANDOM_IN_SCOPE pulses
            // that happen on this thread (eight of which cannot restore
            // on their own crash path at all, because they arm AFTER
            // their sigsetjmp).
            bridge::pulse_sweep_ipc();
        }

        return false;
    };

    // Serve the head of slot idx's FIFO with the reply routed to that slot.
    // False when the slot no longer holds the client the line came from.
    auto serve_queued_head = [&](int idx) -> bool {
        int cur_fd; uint32_t cur_gen;
        {
            std::lock_guard<std::mutex> lock(g_client_mutex);
            cur_fd = bridge::slot_is_open(g_clients[idx]) ? g_clients[idx].fd : -1;
            cur_gen = g_clients[idx].gen;
        }
        if (cur_fd < 0 || cur_gen != seen_gen[idx]) {   // released or reused: its client is gone
            queued[idx].clear();
            return false;
        }
        std::string line = std::move(queued[idx].front());
        queued[idx].pop_front();
        g_send_target_slot = idx;
        g_send_target_gen = cur_gen;
        const bool released = serve_line(idx, cur_fd, cur_gen, line);
        g_send_target_slot = -1;
        if (released) queued[idx].clear();
        return !released;
    };

    // A slot that is going away: serve what it already sent, then release it.
    auto drain_and_release = [&](int idx, int cur_fd, uint32_t cur_gen, const char* reason) {
        while (!queued[idx].empty() && serve_queued_head(idx)) {}
        queued[idx].clear();
        std::lock_guard<std::mutex> lock(g_client_mutex);
        if (g_clients[idx].fd == cur_fd && g_clients[idx].gen == cur_gen)
            release_slot_locked(idx, reason);
        std::string().swap(line_bufs[idx]);
    };

    while (g_server_running.load()) {
        // Snapshot live slot fds + gens for poll().
        struct pollfd pfds[MAX_CLIENTS];
        int      slot_of[MAX_CLIENTS];
        uint32_t gen_of[MAX_CLIENTS];
        int npf = 0;
        bool any_queued = false;
        {
            std::lock_guard<std::mutex> lock(g_client_mutex);
            for (int i = 0; i < MAX_CLIENTS; i++) {
                if (bridge::slot_is_open(g_clients[i])) {
                    reset_if_reused(i, g_clients[i].gen);
                    any_queued |= !queued[i].empty();
                    pfds[npf].fd = g_clients[i].fd;
                    pfds[npf].events = POLLIN;
                    pfds[npf].revents = 0;
                    slot_of[npf] = i;
                    gen_of[npf] = g_clients[i].gen;
                    npf++;
                }
            }
        }
        if (npf == 0) {
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
            continue;
        }

        // Lines waiting to be served: look at the sockets without waiting.
        int ret = poll(pfds, npf, any_queued ? 0 : 200);  // 200ms timeout
        if (ret < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (ret == 0 && !any_queued) {
            // Keepalive sweep: bump each live slot's idle counter; every ~5s
            // (25 * 200ms) probe peer liveness and ping. Collect ping targets
            // under the lock, then send without it (send_to_slot takes send_mtx
            // and can block up to g_send_timeout_ms).
            int ping_idx[MAX_CLIENTS]; uint32_t ping_gen[MAX_CLIENTS]; int np = 0;
            {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                for (int p = 0; p < npf; p++) {
                    int idx = slot_of[p];
                    if (!bridge::slot_is_open(g_clients[idx]) ||
                        g_clients[idx].gen != gen_of[p]) continue;
                    reset_if_reused(idx, g_clients[idx].gen);
                    if (++idle_cycles[idx] >= 25) {
                        idle_cycles[idx] = 0;
                        if (g_clients[idx].peer_pid > 0 &&
                            !ipc_peer_pid_alive(g_clients[idx].peer_pid)) {
                            if (bridge::g_logfile) fprintf(bridge::g_logfile,
                                "[CK3-Bridge] Keepalive: slot=%d peer_pid=%d gone (ESRCH), releasing\n",
                                idx, g_clients[idx].peer_pid);
                            release_slot_locked(idx, "peer pid ESRCH");
                            continue;
                        }
                        ping_idx[np] = idx; ping_gen[np] = g_clients[idx].gen; np++;
                    }
                }
            }
            const char ping_msg[] = "{\"type\":\"ping\"}";
            for (int i = 0; i < np; i++) {
                bridge::SendOutcome po;
                const bool ok = send_to_slot(ping_idx[i], ping_gen[i], ping_msg,
                                             sizeof(ping_msg) - 1, &po, /*best_effort=*/true);
                bridge::record_ping(ping_idx[i], ok, po);
            }
            continue;
        }

        // Data ready on one or more slots: take complete lines into the FIFOs.
        for (int p = 0; p < npf && ret > 0; p++) {
            int idx = slot_of[p];
            short re = pfds[p].revents;
            if (re == 0) continue;

            // Re-validate the slot still holds the fd/gen we polled.
            int cur_fd; uint32_t cur_gen;
            {
                std::lock_guard<std::mutex> lock(g_client_mutex);
                cur_fd = g_clients[idx].fd;
                cur_gen = g_clients[idx].gen;
            }
            if (cur_fd < 0 || cur_gen != gen_of[p]) continue;  // released/reused
            reset_if_reused(idx, cur_gen);

            if (re & (POLLERR | POLLHUP | POLLNVAL)) {
                drain_and_release(idx, cur_fd, cur_gen, "poll POLLERR/HUP/NVAL");
                continue;
            }
            if (!(re & POLLIN)) continue;
            // Still serving what it sent last time: leave the rest in its socket.
            if (!queued[idx].empty()) continue;

            ssize_t n = ::read(cur_fd, read_buf, sizeof(read_buf));
            if (n <= 0) {
                drain_and_release(idx, cur_fd, cur_gen, "reader EOF / error");
                continue;
            }
            idle_cycles[idx] = 0;

            std::string& line_buf = line_bufs[idx];
            for (ssize_t i = 0; i < n; i++) {
                if (read_buf[i] != '\n') {
                    line_buf += read_buf[i];
                    // An unbounded line is a memory DoS on the game.
                    if (line_buf.size() > bridge::kMaxLineBytes) {
                        if (bridge::g_logfile) fprintf(bridge::g_logfile,
                            "[CK3-Bridge] slot=%d dropped: line exceeds %zu bytes\n",
                            idx, bridge::kMaxLineBytes);
                        drain_and_release(idx, cur_fd, cur_gen, "line too long");
                        break;
                    }
                    continue;
                }
                if (line_buf.empty()) continue;
                queued[idx].push_back(std::move(line_buf));
                line_buf.clear();
            }
        }

        // Serve one queued line of each slot, starting one slot further on
        // each round.
        for (int k = 0; k < MAX_CLIENTS; k++) {
            const int idx = (round_start + k) % MAX_CLIENTS;
            if (!queued[idx].empty()) serve_queued_head(idx);
        }
        round_start = (round_start + 1) % MAX_CLIENTS;
    }
}

// §6.2: the max_detach_s bound.
//
// The BOUND is the abort ladder's, and its authority is the episode manifest
// (`bounds.max_detach_s`, default 900s) read by scripts/episode_abort.sh.  The
// bridge cannot parse the manifest, so it reads the SAME env override and falls
// back to the SAME default — one number, one spelling, no third name.
//
// What happens on expiry is deliberately small: the session is marked LOST and
// published in the detach report.  It is NOT released and NOT destroyed.  The
// episode is terminated from outside, by `episode_abort.sh check`, with reason
// `session_lost`.  Releasing the claims here would hand a claimed character back
// to the native AI in the middle of a frozen arm — the mid-episode condition
// change R3 forbids — with nobody connected to see it happen.
static uint64_t ipc_max_detach_ms() {
    const char* e = getenv("CK3_EP_MAX_DETACH_S");
    if (e && e[0]) {
        char* end = nullptr;
        long v = strtol(e, &end, 10);
        if (end && *end == '\0' && v >= 0) return static_cast<uint64_t>(v) * 1000ull;
    }
    return 900ull * 1000ull;   // episode_abort.sh's `bound max_detach_s 900`
}

static void sweep_detached_sessions() {
    std::vector<std::string> lost = bridge::g_session_registry.sweep_detached(
        ipc_monotonic_ms(), ipc_max_detach_ms());
    for (const std::string& sid : lost) {
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                "[CK3-Bridge] max_detach_s EXCEEDED for session %s — REPORTED as "
                "lost (claims retained, ai_ctrl+0x28 untouched). The episode is "
                "ended from outside the bridge with reason=session_lost; the "
                "bridge releases nothing here.\n",
                sid.c_str());
            fflush(bridge::g_logfile);
        }
        // And if THAT session is the one that opened the episode, the
        // clock hold is re-armed here. This is the EXPERIMENT-mode half of the
        // trigger: a dropped socket detaches rather than destroying, so
        // pipeline_note_session_ended never fires for it and the bound that
        // decides "not coming back" is this sweep's own max_detach_s.
        bridge::pipeline_note_episode_owner_gone(sid.c_str(), "session_lost");
    }
    // Publish unconditionally: this is also what keeps the epoch stamp in
    // state/detached-since current while a detach is outstanding, and what
    // REMOVES the file once the last session has come back.
    bridge::session_publish_detach_state();
}

// Server accept loop — runs on a background thread
static void server_loop() {
    bridge::register_thread(bridge::ThreadRole::IpcServer);
    // Mask SIGALRM on this thread — same rationale as reader_loop()
    {
        sigset_t mask;
        sigemptyset(&mask);
        sigaddset(&mask, SIGALRM);
        pthread_sigmask(SIG_BLOCK, &mask, nullptr);
    }

    // Heartbeat cadence: the poll() below has a 1s timeout, so emit a liveness
    // line once per HEARTBEAT_ITERS iterations even when no client shows up.
    // This exists specifically to diagnose: if the log tail stops here
    // we know the accept-thread itself is wedged; if the log keeps emitting
    // heartbeats but connect() still returns EAGAIN, the hang is somewhere
    // else (kernel queue, fd leak, etc.).
    constexpr int HEARTBEAT_ITERS = 60;  // ~60s
    int iters = 0;

    while (g_server_running.load()) {
        struct pollfd pfd;
        pfd.fd = g_server_fd;
        pfd.events = POLLIN;

        int ret = poll(&pfd, 1, 1000); // 1 second timeout
        g_accept_loop_last_poll_ts.store(ipc_monotonic_secs(), std::memory_order_relaxed);

        // The max_detach_s sweep.  Driven from HERE because this is
        // the one loop that runs at a fixed cadence in every mode and does not
        // depend on the game ticking — and a detached session is exactly the
        // case where the world may be doing anything at all, including nothing.
        // Driving it from the conductor or from on_tick would mean a bound that
        // exists to catch an absent agent could only be checked by a moving
        // world.
        sweep_detached_sessions();

        // ── THE SLOW-REQUEST WATCHER ───────────────────────────────
        // Here, and not in reader_loop, because reader_loop is the thread that
        // gets stuck: a report written by the stuck thread is written after it
        // is unstuck, which is exactly too late. This loop polls on a 1s
        // timeout and is not blocked by it, so it can describe the stall WHILE
        // the stall is happening — and before the driver's 15s deadline.
        //
        // Two thresholds so the log carries a TREND, not a single line: one
        // request logged twice with a growing age distinguishes "slow" from
        // "wedged", and a request that clears between them says so by never
        // reaching the second. Both fire before 15s on purpose.
        {
            const uint64_t now = bridge::inflight_now_ms();
            const bridge::InflightView v = bridge::inflight_read(now);
            static uint64_t s_warned_at_ms = 0;
            static char     s_warned_rid[bridge::kInflightNameMax] = {0};
            if (v.stable && v.busy) {
                const bool new_request = std::strcmp(s_warned_rid, v.request_id) != 0;
                if (new_request) { s_warned_at_ms = 0; }
                const uint64_t tier = (v.age_ms >= 10000) ? 10000
                                    : (v.age_ms >=  5000) ?  5000 : 0;
                if (tier != 0 && tier > s_warned_at_ms) {
                    char ib[512];
                    char pb[192];
                    if (bridge::g_logfile) {
                        // A live proof: the host's PSI beside the drain
                        // lock, so a host thrash and a bridge lock stall read
                        // differently (bridge/include/host_pressure.h).
                        fprintf(bridge::g_logfile,
                            "[CK3-Bridge] SLOW REQUEST (>=%llus on the serving "
                            "thread; the client deadline is 15s): %s %s\n",
                            (unsigned long long)(tier / 1000),
                            bridge::format_inflight(ib, sizeof ib, v,
                                                    bridge::drain_lock_state(), now),
                            bridge::format_host_pressure(pb, sizeof pb));
                        fflush(bridge::g_logfile);
                    }
                    s_warned_at_ms = tier;
                    snprintf(s_warned_rid, sizeof s_warned_rid, "%s", v.request_id);
                }
            } else if (v.stable && !v.busy) {
                s_warned_at_ms = 0;
                s_warned_rid[0] = '\0';
            }
        }

        if (++iters >= HEARTBEAT_ITERS) {
            iters = 0;
            if (bridge::g_logfile) {
                // The reply counters ride the heartbeat so that a
                // QUIET log is still readable. "No REPLY NOT DELIVERED line"
                // only means something beside a climbing attempt count; on its
                // own it is equally consistent with the instrument never having
                // run, which is the exact ambiguity this code exists to remove.
                char rc[160];
                // Refusal counts ride the heartbeat too, so a caller
                // bug that a fix made QUIET still shows as a climbing number
                // rather than needing someone to grep for an exact string.
                char rf[256];
                char sh[128];   // Skip-held-heir firings, zero stated
                char dp[160];   // Which path fed the game-thread drain
                // 192 held the four counters and nothing more.
                // The latch + three-state + tid fields are ~640 chars of name
                // and value, and snprintf TRUNCATES SILENTLY — a short buffer
                // here would drop the new counters off the end of the line and
                // leave the heartbeat looking healthy. scope_slot_probe.cpp
                // asserts the formatted length against this size.
                char ss[1280];  // Scope-slot outcomes + latch; deferred restore; script actions / watchdog (worst case 1,130)
                char la[192];   // Rotated-window archiving
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] IPC accept-thread heartbeat: "
                    "last_accept_ts=%" PRIu64 " last_swap_ts=%" PRIu64 " total_accepts=%" PRIu64 " poll_ret=%d %s %s %s %s %s %s\n",
                    static_cast<uint64_t>(g_accept_loop_last_accept_ts.load(std::memory_order_relaxed)),
                    static_cast<uint64_t>(g_accept_loop_last_swap_ts.load(std::memory_order_relaxed)),
                    static_cast<uint64_t>(g_accept_loop_total_accepts.load(std::memory_order_relaxed)),
                    ret,
                    bridge::format_reply_counters(rc, sizeof rc),
                    bridge::format_refusals(rf, sizeof rf),
                    bridge::format_skip_held_heir(sh, sizeof sh),
                    bridge::format_drain_provenance(dp, sizeof dp),
                    // "no arm displaced a live engine scope this run"
                    // is a NEGATIVE claim, so it must be answerable from an
                    // UNTRACED run. It rides the heartbeat, not the trace.
                    bridge::format_scope_slot_counters(ss, sizeof ss),
                    // "every rotated window was archived" is a
                    // NEGATIVE-shaped claim about loss, so it rides the
                    // heartbeat rather than the trace — an untraced run must
                    // still be able to say whether a window went missing.
                    bridge::format_archive_counters(la, sizeof la,
                                                    bridge::g_log_archive_q));
                fflush(bridge::g_logfile);
            }
        }

        // One spawn and one reap per wake, bounded work, off

        // the game thread. Compressing a 64MB window where the rotation

        // happens would stall the simulation the episode is measuring.

        bridge::archive_pump(bridge::g_log_archive_q,

                             bridge::instance_log_archive_dir());


        if (ret < 0) {
            if (errno != EINTR && bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] IPC accept-thread poll() error: %s (errno=%d)\n",
                    strerror(errno), errno);
            }
            continue;
        }
        if (ret == 0) continue;

        struct sockaddr_un client_addr;
        socklen_t addr_len = sizeof(client_addr);
        // Close-on-exec, like the listener: a child the game execs (its
        // CrashReporter) must not hold a client's connection open.
#ifdef _WIN32
        int client = accept(g_server_fd, (struct sockaddr*)&client_addr, &addr_len);
#else
        int client = bridge::accept_cloexec(g_server_fd, &client_addr, &addr_len);
#endif
        if (client < 0) {
            if (bridge::g_logfile) fprintf(bridge::g_logfile,
                "[CK3-Bridge] IPC accept() failed: %s (errno=%d)\n",
                strerror(errno), errno);
            continue;
        }

        g_accept_loop_last_accept_ts.store(ipc_monotonic_secs(), std::memory_order_relaxed);
        g_accept_loop_total_accepts.fetch_add(1, std::memory_order_relaxed);

        // Only our own uid may talk to the bridge (legacy: any uid).
        // Windows: there is no peer uid on loopback TCP; the first line's token
        // admits (reader_loop), so nothing is decided here.
#ifndef _WIN32
        {
            struct ucred pc;
            socklen_t pc_len = sizeof(pc);
            const bool have = getsockopt(client, SOL_SOCKET, SO_PEERCRED, &pc, &pc_len) == 0;
            if (!bridge::instance_peer_admitted(have, have ? pc.uid : 0, geteuid(),
                                                bridge::instance_layout_is_legacy())) {
                if (bridge::g_logfile) fprintf(bridge::g_logfile,
                    "[CK3-Bridge] REFUSED connection fd=%d: peer uid=%d pid=%d, "
                    "bridge uid=%d%s\n", client, have ? (int)pc.uid : -1,
                    have ? (int)pc.pid : -1, (int)geteuid(),
                    have ? "" : " (SO_PEERCRED failed)");
                static const char kRefused[] =
                    "{\"type\":\"error\",\"error\":\"peer_uid_refused\"}\n";
                (void)send(client, kRefused, sizeof(kRefused) - 1, MSG_NOSIGNAL | MSG_DONTWAIT);
                close(client);
                continue;
            }
        }
#endif

        if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Agent connected (fd=%d)\n", client);

        // Adopt the new connection into a free (or reclaimable
        // stale) slot. Up to MAX_CLIENTS clients coexist (e.g. the MCP server +
        // a per-turn UserPromptSubmit hook). A LIVE existing client is never
        // evicted — we only reclaim a slot whose peer has gone away (MSG_PEEK
        // EOF / other errno, or peer_pid ESRCH). If every slot is held by a live
        // client, reject the newcomer with bridge_busy (slots_full).
        uint64_t lock_begin = ipc_monotonic_secs();
        int chosen_slot = -1;
        int live_count = 0;
        int first_holder_fd = -1, first_holder_pid = -1, first_holder_uid = -1;
        uint64_t first_holder_age = 0;
        {
            std::lock_guard<std::mutex> lock(g_client_mutex);
            uint64_t lock_wait = ipc_monotonic_secs() - lock_begin;
            if (lock_wait >= 2 && bridge::g_logfile) {
                fprintf(bridge::g_logfile,
                    "[CK3-Bridge] WARNING: IPC accept-thread waited %" PRIu64 "s for g_client_mutex "
                    "(a holder is slow/stuck — investigate send_to_slot or reader_loop)\n",
                    static_cast<uint64_t>(lock_wait));
            }

            int free_slot = -1, stale_slot = -1;
            for (int i = 0; i < MAX_CLIENTS; i++) {
                if (!bridge::slot_is_open(g_clients[i])) { if (free_slot < 0) free_slot = i; continue; }
                // Existing client — probe liveness (MSG_PEEK + peer pid), same
                // logic as the old single-slot path, now applied per slot.
                bool alive = false;
                char peek_buf;
                ssize_t pr = recv(g_clients[i].fd, &peek_buf, 1, MSG_PEEK | MSG_DONTWAIT);
                if (pr > 0 || (pr < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))) alive = true;
                if (alive && g_clients[i].peer_pid > 0 &&
                    !ipc_peer_pid_alive(g_clients[i].peer_pid)) {
                    alive = false;
                    if (bridge::g_logfile) fprintf(bridge::g_logfile,
                        "[CK3-Bridge] Slot=%d fd=%d looked alive via MSG_PEEK but peer_pid=%d "
                        "is gone (ESRCH) — reclaimable\n", i, g_clients[i].fd, g_clients[i].peer_pid);
                }
                if (!alive) { if (stale_slot < 0) stale_slot = i; continue; }
                live_count++;
                if (first_holder_fd < 0) {
                    first_holder_fd  = g_clients[i].fd;
                    first_holder_pid = g_clients[i].peer_pid;
                    first_holder_uid = g_clients[i].peer_uid;
                    first_holder_age = (g_clients[i].connect_ts != 0)
                        ? (ipc_monotonic_secs() - g_clients[i].connect_ts) : 0;
                }
            }

            chosen_slot = (free_slot >= 0) ? free_slot : stale_slot;
            if (chosen_slot >= 0) {
                if (bridge::slot_is_open(g_clients[chosen_slot]))
                    release_slot_locked(chosen_slot, "stale slot displaced by new accept");
                ClientSlot& s = g_clients[chosen_slot];
                // in_use + fd + gen are written together under BOTH
                // g_client_mutex (held here) and send_mtx (taken inside); bumping
                // gen makes the reader reset framing and invalidates any stale
                // send snapshot.
                bridge::client_slot_open(s, client, ipc_monotonic_secs());
                // SO_PEERCRED returns the peer's credentials at connect() time.
                struct ucred uc;
                socklen_t uc_len = sizeof(uc);
                if (getsockopt(client, SOL_SOCKET, SO_PEERCRED, &uc, &uc_len) == 0) {
                    s.peer_pid = static_cast<int>(uc.pid);
                    s.peer_uid = static_cast<int>(uc.uid);
                    s.peer_gid = static_cast<int>(uc.gid);
                } else if (bridge::g_logfile) {
                    fprintf(bridge::g_logfile,
                        "[CK3-Bridge] SO_PEERCRED failed on fd=%d: %s (errno=%d)\n",
                        client, strerror(errno), errno);
                }
                if (bridge::g_logfile) fprintf(bridge::g_logfile,
                    "[CK3-Bridge] Agent connected (fd=%d) adopted into slot=%d "
                    "(live clients now=%d/%d)\n",
                    client, chosen_slot, live_count + 1, MAX_CLIENTS);
            }
        }

        if (chosen_slot < 0) {
            // Every slot held by a live client — reject with a structured
            // bridge_busy that quotes the first live holder + the client count.
            char busy_msg[416];
            int blen = snprintf(busy_msg, sizeof(busy_msg),
                "{\"error\":\"bridge_busy\","
                "\"hint\":\"All %d client slots in use; retry later.\","
                "\"who_holds_the_lock\":{"
                    "\"connected\":true,"
                    "\"client_count\":%d,"
                    "\"fd\":%d,"
                    "\"peer_pid\":%d,"
                    "\"peer_uid\":%d,"
                    "\"connection_age_seconds\":%" PRIu64 ""
                "}}\n",
                MAX_CLIENTS, live_count, first_holder_fd, first_holder_pid,
                first_holder_uid, static_cast<uint64_t>(first_holder_age));
            int flags = fcntl(client, F_GETFL, 0);
            if (flags >= 0) (void)fcntl(client, F_SETFL, flags | O_NONBLOCK);
            if (blen > 0) (void)send(client, busy_msg, static_cast<size_t>(blen), MSG_NOSIGNAL);
            close(client);
            continue;
        }

        g_accept_loop_last_swap_ts.store(ipc_monotonic_secs(), std::memory_order_relaxed);

        // Do NOT clear g_msg_queue on connect (it would drop
        // another live client's in-flight actions), and do NOT reset
        // g_agent_mode (steering must persist across the per-turn hook's
        // connect/disconnect churn; control is managed via take_control /
        // release_control, not by connection lifecycle).
    }
}

bool start_ipc_server(const char* socket_path) {
    // A null path means "this instance's socket". Resolving here (not
    // only at the call sites) keeps any future caller on the namespaced path.
    if (!socket_path || !*socket_path) socket_path = bridge::instance_socket_path();
    bridge::instance_make_dirs();   // the parent dir must exist before bind()

    // Allow send timeout override via environment variable
    const char* timeout_env = getenv("CK3_BRIDGE_SEND_TIMEOUT_MS");
    if (timeout_env) {
        int val = atoi(timeout_env);
        if (val > 0) {
            g_send_timeout_ms = val;
            if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Send timeout set to %dms (from env)\n", g_send_timeout_ms);
        }
    }

    // No listener in an unverified private dir, or over a path another
    // user owns. Refuse loudly rather than bind somewhere an attacker chose.
    auto refuse = [&](const char* why) {
        if (bridge::g_logfile) {
            fprintf(bridge::g_logfile,
                    "[CK3-Bridge] REFUSED to listen on %s: %s. No IPC server.\n",
                    socket_path, why);
            fflush(bridge::g_logfile);
        }
        fprintf(stderr, "[CK3-Bridge] REFUSED to listen on %s: %s\n", socket_path, why);
        return false;
    };
    if (!bridge::instance_private_dir_ok())
        return refuse(bridge::instance_private_dir_error());
#ifdef _WIN32
    {
        // TCP loopback (the transport cell), an OS-assigned port unless
        // CK3_BRIDGE_PORT names one, and a fresh random token. Both go to
        // <state dir>/endpoint.json; the token admits a connection.
        char addr[32] = "127.0.0.1:0";
        if (const char* port = getenv("CK3_BRIDGE_PORT")) snprintf(addr, sizeof addr, "127.0.0.1:%s", port);
        bridge::os::Endpoint ep{bridge::os::TransportKind::tcp_loopback, addr};
        bridge::os::Handle lh = bridge::os::kInvalidHandle;
        const bridge::os::Result lr = bridge::os::transport_listen(ep, &lh);
        if (!bridge::os::succeeded(lr)) return refuse(lr.detail);
        bridge::os::ipc_endpoint(&ep);   // the address with the port the OS chose
        unsigned char rnd[16];
        if (BCryptGenRandom(nullptr, rnd, sizeof rnd, BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0) {
            bridge::os::transport_close(lh);
            return refuse("no random token (BCryptGenRandom failed)");
        }
        char hex[33];
        for (int i = 0; i < 16; ++i) snprintf(hex + 2 * i, 3, "%02x", rnd[i]);
        g_win_token = hex;
        FILE* ef = bridge::instance_state_fopen("endpoint.json", "w");
        if (!ef) { bridge::os::transport_close(lh); return refuse("cannot write endpoint.json in the state dir"); }
        fprintf(ef, "{\"transport\":\"tcp_loopback\",\"endpoint\":\"%s\",\"token\":\"%s\",\"pid\":%d}\n",
                ep.address, g_win_token.c_str(), static_cast<int>(GetCurrentProcessId()));
        fclose(ef);
        g_win_endpoint_file = std::string(bridge::instance_state_dir()) + "\\endpoint.json";
        g_server_fd = static_cast<int>(lh);
        if (bridge::g_logfile) fprintf(bridge::g_logfile,
            "[CK3-Bridge] IPC listening on %s (tcp_loopback); endpoint %s\n", ep.address, g_win_endpoint_file.c_str());
        g_server_running = true;
        g_server_thread = std::thread(server_loop);
        g_reader_thread = std::thread(reader_loop);
        return true;
    }
#endif
    if (strlen(socket_path) >= sizeof(((struct sockaddr_un*)nullptr)->sun_path))
        return refuse("path longer than sun_path");
    {
        struct stat st;
        if (lstat(socket_path, &st) == 0) {
            if (st.st_uid != geteuid()) return refuse("existing path owned by another user");
            if (!S_ISSOCK(st.st_mode)) return refuse("existing path is not a socket");
            if (unlink(socket_path) != 0) return refuse(strerror(errno));
        } else if (errno != ENOENT) {
            return refuse(strerror(errno));
        }
    }

    // Create socket. Close-on-exec. Without it CK3's crash
    // handler handed the listener to CrashReporter (fork + exec), which kept the
    // socket accepting with no bridge behind it after the game died.
#ifdef _WIN32
    g_server_fd = socket(AF_UNIX, SOCK_STREAM, 0);   // unreachable: the tcp_loopback block returned
#else
    g_server_fd = bridge::listen_socket_cloexec();
#endif
    if (g_server_fd < 0) {
        if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Failed to create socket: %s\n", strerror(errno));
        return false;
    }

    // Bind
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    strncpy(addr.sun_path, socket_path, sizeof(addr.sun_path) - 1);

    if (bind(g_server_fd, (struct sockaddr*)&addr, sizeof(addr)) < 0) {
        const int e = errno;
        close(g_server_fd);
        g_server_fd = -1;
        return refuse(strerror(e));
    }
    strncpy(g_socket_path, socket_path, sizeof(g_socket_path) - 1);

    // User layout: owner only. Legacy (CK3_INSTANCE_LAYOUT=legacy): 0666 for
    // a lab setup where one user connects to a socket another user owns.
    chmod(socket_path, bridge::instance_layout_is_legacy() ? 0666 : 0600);

    // Listen. Only one agent is serviced at a time (single g_client_fd slot),
    // but the listen backlog is intentionally larger: if the accept-thread
    // stalls briefly (mutex wait, log pressure, etc.), a backlog of 1 makes
    // the kernel drop follow-up connects with EAGAIN, which is exactly the
    // Failure mode (Recv-Q=2 vs backlog=1 → every admin connect()
    // returns EAGAIN until someone drains the queue). Backlog=16 lets new
    // clients ride out short stalls without the socket looking "full".
    if (listen(g_server_fd, 16) < 0) {
        if (bridge::g_logfile) fprintf(bridge::g_logfile, "[CK3-Bridge] Failed to listen: %s\n", strerror(errno));
        close(g_server_fd);
        g_server_fd = -1;
        return false;
    }

    // Start accept thread and reader thread
    g_server_running = true;
    g_server_thread = std::thread(server_loop);
    g_reader_thread = std::thread(reader_loop);

    return true;
}

#ifdef _WIN32
void abandon_ipc_threads() {
    g_server_running = false;
    if (g_server_thread.joinable()) g_server_thread.detach();
    if (g_reader_thread.joinable()) g_reader_thread.detach();
}
#endif

void stop_ipc_server() {
    g_server_running = false;

    if (g_server_thread.joinable()) {
        g_server_thread.join();
    }
    if (g_reader_thread.joinable()) {
        g_reader_thread.join();
    }

    {
        std::lock_guard<std::mutex> lock(g_client_mutex);
        for (int i = 0; i < MAX_CLIENTS; i++)
            if (bridge::slot_is_open(g_clients[i])) release_slot_locked(i, "stop_ipc_server");
    }
    if (g_server_fd >= 0) {
        close(g_server_fd);
        g_server_fd = -1;
    }

#ifdef _WIN32
    bridge::instance_state_unlink("endpoint.json");
#else
    unlink(g_socket_path);
#endif
}

bool agent_connected() {
    std::lock_guard<std::mutex> lock(g_client_mutex);
    return connected_client_count_locked() > 0;
}

bool get_client_lock_info(ClientLockInfo* out) {
    if (!out) return false;
    std::lock_guard<std::mutex> lock(g_client_mutex);
    // Multi-client: report the FIRST live slot as the representative holder
    // (the ClientLockInfo shape is single-holder for back-compat). client_count
    // carries the true number of connected clients.
    int holder = -1;
    for (int i = 0; i < MAX_CLIENTS; i++) { if (bridge::slot_is_open(g_clients[i])) { holder = i; break; } }
    out->client_count = connected_client_count_locked();
    out->connected = (holder >= 0);
    if (holder >= 0) {
        out->fd       = g_clients[holder].fd;
        out->peer_pid = g_clients[holder].peer_pid;
        out->peer_uid = g_clients[holder].peer_uid;
        out->peer_gid = g_clients[holder].peer_gid;
        out->connection_age_seconds = (g_clients[holder].connect_ts != 0)
            ? (ipc_monotonic_secs() - g_clients[holder].connect_ts) : 0;
    } else {
        out->fd = -1; out->peer_pid = -1; out->peer_uid = -1; out->peer_gid = -1;
        out->connection_age_seconds = 0;
    }
    // Probe under the mutex so the pid we report can't be reset by another
    // thread between the read and the kill().
    out->peer_alive = out->connected && ipc_peer_pid_alive(out->peer_pid);
    return true;
}

// ── SEND A DRAINED REPLY TO THE CLIENT THAT ASKED ─────────────────
//
// The game thread has no send target, so its replies BROADCAST to every live
// slot and clients are expected to filter by request_id. Measured: 26 of the
// bridge's 180 registered actions are queue-bound and therefore broadcast, and
// they are the WRITES — create_title, set_character_faith, change_realm_law,
// the campaign's whole lever set (raise_armies and raid were among them when
// this was measured; both are deleted). Measured also:
// ck3agent's bridge_client.recv() does NOT filter. It returns the first
// non-ping line, and only one call site (the declare path) filters. So with six
// agents on one socket, an agent's create_title could be answered, as far as it
// could tell, by another agent's write confirmation.
//
// That does not corrupt game state — the engine did what it did — but it
// corrupts the RECORD of which steering action succeeded, which is the arms'
// primary measurement.
//
// THE BRIDGE ALREADY KNOWS WHO ASKED. The reader tags every queued envelope
// with embed_session_id(), and the drain re-resolves that Session before
// dispatch (bridge_init.cpp). The identity was carried the whole way and simply
// never used for routing. So this is not new bookkeeping; it is using what is
// already there.
//
// MATCHED BY ID, NOT BY POINTER, per client_slot.h's own warning: a session can
// be ERASED out from under a live slot, so the by-value session_id copy is the
// only key that does not dereference a pointer that may already be freed
// (the client-slot rule, generalised).
//
// FALLS BACK TO BROADCAST, DELIBERATELY. An unsolicited engine event has no
// originating session, and a client that disconnected mid-flight has no slot.
// Both must still broadcast — today's behaviour — or this fix would SILENCE
// replies rather than misroute them, which is a worse trade. The narrowing is
// only for replies whose asker is identifiable AND still connected.
bool send_to_session_id(const char* session_id, const char* json_data, size_t len) {
    if (!session_id || !session_id[0]) return false;
    int idx = -1; uint32_t gen = 0;
    {
        std::lock_guard<std::mutex> lock(g_client_mutex);
        idx = bridge::find_slot_for_session(g_clients, MAX_CLIENTS, session_id);
        if (idx >= 0) gen = g_clients[idx].gen;
    }
    if (idx < 0) return false;             // caller falls back to broadcast
    return send_to_slot(idx, gen, json_data, len);
}

// ONE BODY, TWO ENTRY POINTS, and the route is a named decision rather
// than an implicit consequence of which thread is running. See
// observation_route.h for why the predicate exists and what it is the fix for.
static bool send_observation_impl(const char* json_data, size_t len,
                                  bool must_broadcast) {
    // Reader thread sets a thread-local target slot, so a reply routes back to
    // the requesting client. The game thread (events, on_tick drains) leaves it
    // unset → BROADCAST to all live clients, which then filter by request_id.
    //
    // must_broadcast OVERRIDES that: a record is not a reply, whoever emits it.
    if (bridge::observation_route(g_send_target_slot, must_broadcast)
            == bridge::ObsRoute::Unicast) {
        return send_to_slot(g_send_target_slot, g_send_target_gen, json_data, len,
                            g_last_send_outcome);
    }
    int idxs[MAX_CLIENTS]; uint32_t gens[MAX_CLIENTS]; int n = 0;
    {
        std::lock_guard<std::mutex> lock(g_client_mutex);
        for (int i = 0; i < MAX_CLIENTS; i++)
            if (bridge::slot_is_open(g_clients[i])) { idxs[n] = i; gens[n] = g_clients[i].gen; n++; }
    }
    bool any = false;
    // The broadcast leg captured NO outcome, so a drop here was
    // invisible to the record even though it went through the same five
    // exits. NOTE the braces: this loop body was a single brace-less statement,
    // and replacing it with a block without them put everything after the first
    // declaration OUTSIDE the loop. The compiler caught it; a block that still
    // compiled would not have been caught.
    //
    // The caller's outcome (if it opted in) keeps the FIRST failure rather than
    // the last — a later slot succeeding must not overwrite an earlier slot's
    // drop, or a broadcast that reached one of six clients would report clean.
    for (int i = 0; i < n; i++) {
        bridge::SendOutcome bo;
        if (send_to_slot(idxs[i], gens[i], json_data, len, &bo, /*best_effort=*/true)) {
            any = true;
        } else {
            bridge::merge_broadcast_outcome(g_last_send_outcome, bo);
        }
    }
    return any;
}

bool send_observation(const char* json_data, size_t len) {
    return send_observation_impl(json_data, len, /*must_broadcast=*/false);
}

//: For frames whose audience is whoever is listening. Named so the intent
//: is visible where it is used, which is exactly where the unicast was invisible.
bool broadcast_observation(const char* json_data, size_t len) {
    return send_observation_impl(json_data, len, /*must_broadcast=*/true);
}

bool send_ipc_message(const std::string& json_msg) {
    return send_observation(json_msg.c_str(), json_msg.size());
}

// The pipeline conductor's DrainTick step pushes here. Same queue,
// same drain, same MAX_ACTIONS_PER_TICK bound as the reader thread's own
// fall-through — the flush loop does NOT open a second execution path into the
// game thread, it just decides WHEN the existing one is fed.
bool enqueue_action_envelope(const std::string& envelope) {
    if (envelope.empty()) return false;
    {
        std::lock_guard<std::mutex> lock(g_queue_mutex);
        g_msg_queue.push_back(envelope);
    }
    g_queue_cv.notify_one();
    return true;
}

// =============================================================================
// Game-thread reads. The IPC thread hands a game-state read to the
// drain (drain_game_thread_work -> run_game_thread_jobs) and waits for it.
// =============================================================================
//
// A job owns everything it touches (shared_ptr): when the IPC thread stops
// waiting, a job that is still queued is marked abandoned and skipped, and one
// that is already running finishes into state nobody reads. So the wait can be
// bounded without the drain ever writing into a dead stack frame.
namespace {
struct GameThreadJob {
    GameThreadWork work;
    std::string out;
    std::mutex m;
    std::condition_variable cv;
    enum State { Queued, Running, Done, Abandoned } state = Queued;
};
std::mutex g_job_mutex;
std::deque<std::shared_ptr<GameThreadJob>> g_jobs;
}  // namespace

bool run_on_game_thread(GameThreadWork work, int wait_ms, std::string* out) {
    auto job = std::make_shared<GameThreadJob>();
    job->work = std::move(work);
    {
        std::lock_guard<std::mutex> lk(g_job_mutex);
        g_jobs.push_back(job);
    }
    std::unique_lock<std::mutex> lk(job->m);
    const bool done = job->cv.wait_for(lk, std::chrono::milliseconds(wait_ms < 0 ? 0 : wait_ms),
                                       [&] { return job->state == GameThreadJob::Done; });
    if (!done) {
        if (job->state == GameThreadJob::Queued) job->state = GameThreadJob::Abandoned;
        return false;
    }
    if (out) *out = std::move(job->out);
    return true;
}

int run_game_thread_jobs(int max_jobs, const std::function<bool()>& budget_left) {
    int ran = 0;
    while (ran < max_jobs && budget_left()) {
        std::shared_ptr<GameThreadJob> job;
        {
            std::lock_guard<std::mutex> lk(g_job_mutex);
            if (g_jobs.empty()) break;
            job = std::move(g_jobs.front());
            g_jobs.pop_front();
        }
        {
            std::lock_guard<std::mutex> lk(job->m);
            if (job->state == GameThreadJob::Abandoned) continue;
            job->state = GameThreadJob::Running;
        }
        std::string result;
        job->work(&result);
        {
            std::lock_guard<std::mutex> lk(job->m);
            job->out = std::move(result);
            job->state = GameThreadJob::Done;
        }
        job->cv.notify_all();
        ++ran;
    }
    return ran;
}

size_t game_thread_jobs_pending() {
    std::lock_guard<std::mutex> lk(g_job_mutex);
    return g_jobs.size();
}

// Dequeue a message from the background reader's queue.
// timeout_ms: 0 = non-blocking, >0 = wait up to timeout_ms milliseconds
// Returns allocated buffer (caller frees) or nullptr if queue is empty/timeout.
char* dequeue_action(int timeout_ms) {
    std::unique_lock<std::mutex> lock(g_queue_mutex);

    if (timeout_ms > 0 && g_msg_queue.empty()) {
        g_queue_cv.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                            []{ return !g_msg_queue.empty(); });
    }

    if (g_msg_queue.empty()) return nullptr;

    std::string msg = std::move(g_msg_queue.front());
    g_msg_queue.pop_front();
    lock.unlock();

    // Return as malloc'd C string for API compatibility
    char* buf = static_cast<char*>(malloc(msg.size() + 1));
    if (!buf) return nullptr;
    memcpy(buf, msg.c_str(), msg.size() + 1);
    return buf;
}

} // namespace bridge
