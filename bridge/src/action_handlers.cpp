// action_handlers.cpp — Action execution handlers: send_interaction, declare_war,
// send_decision, intent queue IPC, pause/speed, AI subsystem toggles.
//
// Split from action_dispatch.cpp (mechanical refactor, no logic changes).

#include "character_scope.h"
#include "holding_districts_game.h"
#include "tier_and_id.h"
#include "council_holder.h"
#include "pause_alarm.h"
#include "council_task_family.h"
#include "council_pin.h"        // The per-seat council-task pin verdicts
#include "engine_string.h"     // the string an engine check writes its words into
#include "council_task_target.h"  // County task target = a province; task progress
#include "optional_id.h"     // An optional id read through json_get_int
#include "game_date.h"
#include "birth_date.h"         // whole years since a birth
#include "action_dispatch_internal.h"
#include "truce_read.h"
#include "dejure_bar.h"               // query_create_title_cost's `land`
#include <sstream>
#include "action_args.h"      // action_sub_op
#include "diag_dtor.h"   // The diag record dtor, witnessed from the engine's call
#include "declare_war_outcome.h"
#include "refusal_record.h"
#include "scope_slot_policy.h"   // The scope latch + its one refusal text
#include "game_state_hold.h"     // The console call under the game's own guard
#include "latch_guarded_rows.h"  // construction_check's list: the latch before every row
#include "scheme_engine.h"     // is_json_object
#include "war_side.h"          // which side of a war a character is on
#include "lobby_view_hook.h"
#include "observer_data_functions.h"
#include "script_templates.h"   // The script action layer
#include "cb_price_file.h"       // A war's price, from the player's own files
#include "demo_mode.h"          // CK3_BRIDGE_DEMO: the demo templates' gate
#include "console_call.h"       // The console-handler ABI per OS
#include "demo_text_store.h"    // demo_letter_text: the engine's per-character text store
#ifdef _WIN32
#include "localized_text_win.h"  // the same store in the Windows binary
#endif
#include "os/game_logs.h"      // The game's debug.log/error.log per OS
#include "maa_currency.h"       // A tribal ruler buys men-at-arms with prestige
#include "engine_text.h"        // maa_disband's game reason
#include "build_gate.h"
#include "win_anchor_refusal.h"  // The uncosted law setter's anchor, by value
#include "asked_as_played.h"
#include "reopened.h"
#include "played_acts.h"
#include "engine_id.h"          // The whole id a game function compares
#ifdef _WIN32
#include "windows/ck3_offsets_win.h"   // CAddLawCommand's second vtable
#endif
#include <dirent.h>
#include <cinttypes>
#include <algorithm>
#include <map>
#include <vector>
#include <mutex>
#include <sys/stat.h>
#include <thread>
#include <chrono>
#include <atomic>
#include <dlfcn.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <rapidjson/document.h>

namespace bridge {

// =============================================================================
// Intent Queue IPC Handlers
// =============================================================================

bool do_queue_intent(const char* params_json, std::string* response_out) {
    safe_read_clear();
    // intent_type selects the dispatch path. Defaults to "interaction".
    // For "decision", the action label comes from "decision_type" (preferred)
    // or "interaction_type" (fallback so older callers can pass any field).
    const char* intent_type_str = json_get_string(params_json, "intent_type");
    IntentType intent_type = IntentType::INTERACTION;
    if (intent_type_str && intent_type_str[0]) {
        if (strcmp(intent_type_str, "decision") == 0) {
            intent_type = IntentType::DECISION;
        } else if (strcmp(intent_type_str, "war_declare") == 0 ||
                   strcmp(intent_type_str, "war") == 0) {
            intent_type = IntentType::WAR_DECLARE;
        } else if (strcmp(intent_type_str, "interaction") != 0) {
            if (response_out) *response_out = R"({"success":false,"action":"queue_intent","reason":"unknown_intent_type"})";
            return false;
        }
    }

    const char* interaction_type = json_get_string(params_json, "interaction_type");
    if (intent_type == IntentType::DECISION) {
        // Decision label may be passed as "decision_type" — preferred for clarity.
        const char* decision_type = json_get_string(params_json, "decision_type");
        if (decision_type && decision_type[0]) interaction_type = decision_type;
    }
    if (!interaction_type || !interaction_type[0]) {
        if (response_out) {
            *response_out = (intent_type == IntentType::DECISION)
                ? R"({"success":false,"action":"queue_intent","reason":"missing_decision_type"})"
                : R"({"success":false,"action":"queue_intent","reason":"missing_interaction_type"})";
        }
        return false;
    }

    // Resolve actor — requires explicit actor_id or a previously set controlled character.
    // No PLAYER_CHAR_ID fallback: the LLM controls AI characters, not the player.
    int actor_id_raw = json_get_int(params_json, "actor_id");
    uint32_t actor_id;
    if (actor_id_raw > 0) {
        actor_id = static_cast<uint32_t>(actor_id_raw);
    } else {
        // The one resolver (actor_resolve.h). A write: this
        // session's own primary, never the global mirror (another seat's ruler).
        // A character_id it does not read is refused, not ignored.
        const ActorPick pick = resolve_actor_id(0, LegacyChain::MirrorOnly, kActorKeyActorId,
                                                unread_actor_key(params_json, kActorKeyActorId));
        uint32_t resolved = pick.id;
        if (resolved == 0 || resolved == 0xFFFFFFFF) {
            if (response_out) *response_out = !pick.reason
                ? R"({"success":false,"action":"queue_intent","reason":"actor_id_required"})"
                : (std::strcmp(pick.reason, kActorKeyNotRead) == 0
                   ? R"({"success":false,"action":"queue_intent","reason":"actor_key_not_read"})"
                   : R"({"success":false,"action":"queue_intent","reason":"no_actor"})");
            return false;
        }
        actor_id = resolved;
    }
    if (reject_player_actor(actor_id, "queue_intent", response_out)) return false;

    int target_id_raw = json_get_int(params_json, "target_id");
    uint32_t target_id = (target_id_raw > 0) ? static_cast<uint32_t>(target_id_raw) : 0;

    int max_age = json_get_int(params_json, "max_age_ticks");
    uint32_t max_age_ticks = (max_age > 0) ? static_cast<uint32_t>(max_age) : 100;
    bool bypass = json_get_bool(params_json, "bypass", false);

    // War-specific parameters
    int claimant_raw = json_get_int(params_json, "claimant_id");
    uint32_t claimant_id = (claimant_raw > 0) ? static_cast<uint32_t>(claimant_raw) : 0;
    int cb_index = json_get_int(params_json, "cb_index");
    if (cb_index == 0) {
        // json_get_int returns 0 for missing keys; distinguish "not provided" from "index 0"
        // by checking if the key actually exists in the JSON string
        const char* cb_idx_str = strstr(params_json, "\"cb_index\"");
        if (!cb_idx_str) cb_index = -1;  // not provided -> auto-select
    }

    // Title-specific parameter (for revoke_title, declare_war claim)
    // Try "title_id" first, fall back to "cb_title_id" (declare_war convention)
    int title_id_raw = json_get_int(params_json, "title_id");
    if (title_id_raw <= 0) {
        int cb_tid = json_get_int(params_json, "cb_title_id");
        if (cb_tid > 0) title_id_raw = cb_tid;
    }

    // Marriage-specific parameters
    int sec_actor_raw = json_get_int(params_json, "secondary_actor_id");
    uint32_t secondary_actor_id = (sec_actor_raw > 0) ? static_cast<uint32_t>(sec_actor_raw) : 0;
    int sec_recip_raw = json_get_int(params_json, "secondary_recipient_id");
    uint32_t secondary_recipient_id = (sec_recip_raw > 0) ? static_cast<uint32_t>(sec_recip_raw) : 0;

    // Copy interaction_type since json_get_string uses thread-local buffer
    std::string itype(interaction_type);

    // Checked BEFORE the request id: generate_rng advances the game's AI RNG
    // seed, a write, so a fault so far refuses with nothing written.
    if (safe_read_had_fault()) return answer_memory_access_fault("queue_intent", response_out);
    // Generate a unique request_id for tracking this intent
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "qi_%u_%" PRIu64 "_%u",
             actor_id & 0xFFFFFF, (uint64_t)current_tick,
             generate_rng() & 0xFFFF);
    std::string request_id(req_id_buf);

    // Checked BEFORE the enqueue: a player id that could not be read guarded
    // nothing (reject_player_actor reads it through safe_read).
    if (safe_read_had_fault()) return answer_memory_access_fault("queue_intent", response_out);
    bool ok = queue_intent(actor_id, target_id, itype.c_str(), max_age_ticks,
                           request_id.c_str(), bypass, claimant_id, cb_index,
                           secondary_actor_id, secondary_recipient_id,
                           title_id_raw, intent_type);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(ok);
        r.key("action"); r.value_string("queue_intent");
        const char* type_label = (intent_type == IntentType::DECISION) ? "decision" :
                                 (intent_type == IntentType::WAR_DECLARE) ? "war_declare" :
                                 "interaction";
        r.key("intent_type"); r.value_string(type_label);
        if (intent_type == IntentType::DECISION) {
            r.key("decision_type"); r.value_string(itype.c_str());
        } else {
            r.key("interaction_type"); r.value_string(itype.c_str());
        }
        r.key("actor_id"); r.value_uint(actor_id & 0xFFFFFF);
        r.key("target_id"); r.value_uint(target_id & 0xFFFFFF);
        if (claimant_id > 0) { r.key("claimant_id"); r.value_uint(claimant_id & 0xFFFFFF); }
        if (cb_index >= 0) { r.key("cb_index"); r.value_int(cb_index); }
        if (secondary_actor_id > 0) { r.key("secondary_actor_id"); r.value_uint(secondary_actor_id & 0xFFFFFF); }
        if (secondary_recipient_id > 0) { r.key("secondary_recipient_id"); r.value_uint(secondary_recipient_id & 0xFFFFFF); }
        r.key("max_age_ticks"); r.value_uint(max_age_ticks);
        // Renamed from "request_id" to avoid collision with the
        // top-level IPC request_id injected by ipc_server.cpp. Python's
        // json.loads keeps the LAST duplicate-key value, so when both
        // coexisted the client's correlation UUID was silently overwritten
        // by this internal intent tracking ID → all responses timed out.
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        // Canonical dispatch identifier alias — query_dispatch_result
        // accepts either name.
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        r.key("pending_count"); r.value_uint(pending_intent_count());
        r.end_object();
        *response_out = r.take();
    }
    return ok;
}

bool do_query_intents(const char* /*params_json*/, std::string* response_out) {
    if (!response_out) return true;

    ResponseBuilder r;
    r.begin_object();
    r.key("action"); r.value_string("query_intents");

    // Pending WRITES from the consolidated queue (a queued check is
    // a read delivered to its asker, never listed; pending_count counts the
    // same list).
    const std::vector<Intent> pending = g_intent_queue.pending_writes();
    r.key("pending"); r.begin_array();
    {
        uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
        for (const auto& intent : pending) {
            r.begin_object();
            r.key("actor_id"); r.value_uint(intent.actor_id & 0xFFFFFF);
            r.key("target_id"); r.value_uint(intent.target_id & 0xFFFFFF);
            r.key("interaction"); r.value_string(intent.interaction_name.c_str());
            r.key("type"); r.value_uint(static_cast<uint32_t>(intent.type));
            r.key("age_ticks"); r.value_uint(current_tick - intent.queued_tick);
            r.key("ttl_ticks"); r.value_uint(intent.ttl_ticks);
            r.key("request_id"); r.value_string(intent.request_id.c_str());
            r.end_object();
        }
    }
    r.end_array();

    r.key("pending_count"); r.value_uint(pending.size());   // == pending_count(): writes only

    // Recently completed intents (for diagnosing dispatch failures)
    r.key("completed"); r.begin_array();
    {
        auto completed = g_intent_queue.completed_snapshot(10);
        for (const auto& c : completed) {
            r.begin_object();
            r.key("actor_id"); r.value_uint(c.actor_id & 0xFFFFFF);
            r.key("target_id"); r.value_uint(c.target_id & 0xFFFFFF);
            r.key("interaction"); r.value_string(c.interaction_name.c_str());
            r.key("request_id"); r.value_string(c.request_id.c_str());
            r.key("executed"); r.value_bool(c.executed);
            r.key("rejected"); r.value_bool(c.rejected);
            if (c.rejected && c.rejection_reason[0]) {
                r.key("rejection_reason"); r.value_string(c.rejection_reason);
            }
            // Derive a readable terminal status so the agent can tell "the
            // steered AI declined this" from "still pending" against its dispatch_id
            // (inspect(subject="pending") is the surface the agent polls). Mirrors the
            // status derivation in do_query_intent_results. A self-disadvantaging move
            // (disinherit, grant own title) is terminally resolved via the v5 AI path
            // with rejection_reason "ai_no_valid_target" (or "ttl_expired"); the agent
            // must STOP re-queuing it, not loop.
            const char* status;
            if (c.executed && !c.rejected) {
                status = "executed";
            } else if (c.rejected) {
                bool is_crash = (strstr(c.rejection_reason, "SIGSEGV") != nullptr) ||
                                (strstr(c.rejection_reason, "SIGALRM") != nullptr) ||
                                (strstr(c.rejection_reason, "exception") != nullptr);
                if (is_crash) {
                    status = "crashed";
                } else {
                    // The steered AI evaluated and refused, or the intent TTL-expired
                    // before its AI tick — either way it will NOT land on re-queue.
                    bool declined = (strstr(c.rejection_reason, "ai_no_valid_target") != nullptr) ||
                                    (strstr(c.rejection_reason, "ttl_expired") != nullptr) ||
                                    (strstr(c.rejection_reason, "interaction_not_valid_for_target") != nullptr) ||
                                    (strstr(c.rejection_reason, "target_would_reject") != nullptr);
                    status = declined ? "declined" : "rejected";
                }
            } else {
                status = "rejected";  // consumed but not executed
            }
            r.key("status"); r.value_string(status);
            r.end_object();
        }
    }
    r.end_array();

    r.end_object();
    *response_out = r.take();
    return true;
}

bool do_query_intent_results(const char* params_json, std::string* response_out) {
    if (!response_out) return true;

    int max_count_raw = json_get_int(params_json, "max_count");
    size_t max_count = (max_count_raw > 0) ? static_cast<size_t>(max_count_raw) : 16;

    auto completed = g_intent_queue.completed_snapshot(max_count);

    ResponseBuilder r;
    r.begin_object();
    r.key("action"); r.value_string("query_intent_results");
    r.key("count"); r.value_uint(completed.size());

    r.key("results"); r.begin_array();
    for (const auto& c : completed) {
        r.begin_object();
        r.key("intent_id"); r.value_string(c.request_id.c_str());

        // action: interaction name or intent type label
        if (!c.interaction_name.empty()) {
            r.key("action_name"); r.value_string(c.interaction_name.c_str());
        } else {
            const char* type_label = (c.type == IntentType::WAR_DECLARE) ? "war_declare" :
                                     (c.type == IntentType::DECISION) ? "decision" :
                                     "interaction";
            r.key("action_name"); r.value_string(type_label);
        }

        // Derive status: success / rejected / crashed
        const char* status;
        if (c.executed && !c.rejected) {
            status = "success";
        } else if (c.rejected) {
            // Check if rejection was due to a crash (SIGSEGV, SIGALRM, exception)
            bool is_crash = (strstr(c.rejection_reason, "SIGSEGV") != nullptr) ||
                            (strstr(c.rejection_reason, "SIGALRM") != nullptr) ||
                            (strstr(c.rejection_reason, "exception") != nullptr);
            status = is_crash ? "crashed" : "rejected";
        } else {
            status = "rejected";  // consumed but not executed
        }
        // A check (intent_is_read) never reaches this ring, so no row here
        // is a read; the old "checked" status had nothing left to name.
        r.key("status"); r.value_string(status);

        if (c.rejected && c.rejection_reason[0]) {
            r.key("rejection_reason"); r.value_string(c.rejection_reason);
        }
        // What the window held when it was sent, and the executor's detail line.
        if (!c.send_options.empty()) { r.key("send_options_requested"); r.value_string(c.send_options.c_str()); }
        if (!c.send_options_applied.empty()) { r.key("send_options_applied"); r.value_string(c.send_options_applied.c_str()); }
        if (!c.console_output.empty()) { r.key("detail"); r.value_string(c.console_output.c_str()); }
        if (!c.failed_check.empty()) { r.key("failed_check"); r.value_string(c.failed_check.c_str()); }
        if (c.secondary_actor_id) { r.key("secondary_actor_id"); r.value_uint(c.secondary_actor_id & 0xFFFFFF); }
        if (c.secondary_recipient_id) { r.key("secondary_recipient_id"); r.value_uint(c.secondary_recipient_id & 0xFFFFFF); }
        if (c.title_id > 0) { r.key("title_id"); r.value_int(c.title_id); }

        r.key("tick_id"); r.value_uint(c.queued_tick);
        r.key("actor_id"); r.value_uint(c.actor_id & 0xFFFFFF);
        r.key("target_id"); r.value_uint(c.target_id & 0xFFFFFF);
        r.end_object();
    }
    r.end_array();

    r.end_object();
    *response_out = r.take();
    return true;
}

// Probe a single dispatch by its id. Disambiguates the three states
// the harness previously could not distinguish through query_intent_results
// alone (which surfaced only completed entries and only the most recent N):
//
//   "success"   — found in completed ring, executed=true
//   "rejected"  — found in completed ring, rejected=true (non-crash reason)
//   "crashed"   — found in completed ring, rejection_reason contains SIGSEGV /
//                 SIGALRM / exception (bridge bug, not a game-logic reject)
//   "pending"   — still in the live queue; drain has not consumed it yet.
//                 Returned when the harness queries before the drain hook fires
//                 (or while the actor's tick has not advanced the queue).
//   "not_found" — neither queue has it. Possible causes: TTL expired AND was
//                 then evicted from the completed ring; the id never belonged
//                 to this bridge instance (typo / cross-restart); or the
//                 caller passed an empty id.
//
// Accepts either "dispatch_id" or "intent_request_id" (alias) so older callers
// keep working without code changes.
bool do_query_dispatch_result(const char* params_json, std::string* response_out) {
    if (!response_out) return true;

    const char* rid_raw = json_get_string(params_json, "dispatch_id");
    if (!rid_raw || !rid_raw[0]) {
        rid_raw = json_get_string(params_json, "intent_request_id");
    }

    ResponseBuilder r;
    r.begin_object();
    r.key("action"); r.value_string("query_dispatch_result");

    if (!rid_raw || !rid_raw[0]) {
        r.key("success"); r.value_bool(false);
        r.key("status"); r.value_string("missing_dispatch_id");
        r.end_object();
        *response_out = r.take();
        return false;
    }

    std::string rid(rid_raw);
    r.key("dispatch_id"); r.value_string(rid.c_str());

    Intent found{};
    switch (g_intent_queue.lookup_dispatch(rid, &found)) {
    case DispatchLookup::Completed: {
        const char* status;
        if (found.executed && !found.rejected) {
            status = "success";
        } else if (found.rejected) {
            bool is_crash = (strstr(found.rejection_reason, "SIGSEGV") != nullptr) ||
                            (strstr(found.rejection_reason, "SIGALRM") != nullptr) ||
                            (strstr(found.rejection_reason, "exception") != nullptr);
            status = is_crash ? "crashed" : "rejected";
        } else {
            // consumed but neither executed nor rejected — treat as rejected
            status = "rejected";
        }
        r.key("success"); r.value_bool(true);
        r.key("status"); r.value_string(status);
        if (found.rejected && found.rejection_reason[0]) {
            r.key("rejection_reason"); r.value_string(found.rejection_reason);
        }
        if (!found.failed_check.empty()) { r.key("failed_check"); r.value_string(found.failed_check.c_str()); }
        if (!found.interaction_name.empty()) {
            r.key("action_name"); r.value_string(found.interaction_name.c_str());
        }
        r.key("tick_id"); r.value_uint(found.queued_tick);
        r.key("actor_id"); r.value_uint(found.actor_id & 0xFFFFFF);
        r.key("target_id"); r.value_uint(found.target_id & 0xFFFFFF);
        r.end_object();
        *response_out = r.take();
        return true;
    }
    case DispatchLookup::Running: {
        // consumed by the drain, not yet in the completed
        // ring (same pass). The verdict lands within the pass; never not_found.
        r.key("success"); r.value_bool(true);
        r.key("status"); r.value_string("running");
        r.end_object();
        *response_out = r.take();
        return true;
    }
    case DispatchLookup::Pending: {
        uint64_t current = g_tick_id.load(std::memory_order_relaxed);
        uint64_t age = (current >= found.queued_tick) ? (current - found.queued_tick) : 0;
        r.key("success"); r.value_bool(true);
        r.key("status"); r.value_string("pending");
        if (!found.interaction_name.empty()) {
            r.key("action_name"); r.value_string(found.interaction_name.c_str());
        }
        r.key("tick_id"); r.value_uint(found.queued_tick);
        r.key("age_ticks"); r.value_uint(age);
        r.key("ttl_ticks"); r.value_uint(found.ttl_ticks);
        r.key("actor_id"); r.value_uint(found.actor_id & 0xFFFFFF);
        r.key("target_id"); r.value_uint(found.target_id & 0xFFFFFF);
        r.end_object();
        *response_out = r.take();
        return true;
    }
    case DispatchLookup::NotFound:
        break;
    }

    r.key("success"); r.value_bool(true);
    r.key("status"); r.value_string("not_found");
    r.end_object();
    *response_out = r.take();
    return true;
}

bool do_cancel_intent(const char* params_json, std::string* response_out) {
    const char* request_id = json_get_string(params_json, "request_id");
    if (!request_id || !request_id[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"cancel_intent","reason":"missing_request_id"})";
        return false;
    }

    std::string rid(request_id);
    bool ok = g_intent_queue.cancel_by_request_id(rid);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(ok);
        r.key("action"); r.value_string("cancel_intent");
        // Renamed to avoid colliding with IPC-injected request_id.
        r.key("intent_request_id"); r.value_string(rid.c_str());
        // Canonical dispatch identifier alias.
        r.key("dispatch_id"); r.value_string(rid.c_str());
        if (!ok) {
            r.key("reason"); r.value_string("not_found_or_already_consumed");
        }
        r.end_object();
        *response_out = r.take();
    }
    return ok;
}

bool do_clear_intents(const char* /*params_json*/, std::string* response_out) {
    // cleared_count: the pending WRITES cleared (pending_count's one meaning);
    // a queued check it also drops is listed nowhere.
    size_t cleared = pending_intent_count();
    clear_pending_intents();
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("clear_intents");
        r.key("cleared_count"); r.value_uint(cleared);
        r.key("pending_count"); r.value_uint(pending_intent_count());
        r.end_object();
        *response_out = r.take();
    }
    return true;
}

// =============================================================================
// Existing Action Handlers
// =============================================================================

bool do_send_interaction(const char* params_json, std::string* response_out) {

    const char* type = json_get_string(params_json, "interaction_type");
    if (!type) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_interaction: missing interaction_type\n");
        if (response_out) *response_out = R"({"success":false,"action":"send_interaction","reason":"missing_interaction_type"})";
        return false;
    }

    safe_read_clear();
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "send_interaction", response_out)) return false;
    // A player id or actor id that could not be read decided nothing above.
    if (safe_read_had_fault()) return answer_memory_access_fault("send_interaction", response_out);
    if (const char* why = actor_refusal(actor)) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_interaction: actor refused (%s)\n", why);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_interaction");
            r.key("reason"); r.value_string(why);
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    void* interaction = lookup_interaction(type);
    if (!interaction) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_interaction: unknown interaction '%s'\n", type);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_interaction");
            r.key("reason"); r.value_string("interaction_not_found");
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);
    int target_id = json_get_int(params_json, "target_id");
    int title_id = json_get_int(params_json, "title_id");
    bool bypass = json_get_bool(params_json, "bypass", false);
    bool force_accept = json_get_bool(params_json, "force_accept", false);
    // §3b (re_heir_guardian_RE.md): the act/send_interaction path previously DROPPED
    // the secondary scopes, so marriage breeding AND educate_child guardianship
    // dispatched with secondaries=0 (silent no-op). Mirror do_queue_intent (:100-103).
    int sec_actor_raw = json_get_int(params_json, "secondary_actor_id");
    int sec_recip_raw = json_get_int(params_json, "secondary_recipient_id");
    // The war the interaction is about (call_ally / join_war take it as their
    // target scope; the end_war interactions derive theirs from actor and
    // recipient and ignore this). The full war id, as query_wars reports it: the
    // generation sits in the top byte, so the value is read as unsigned (-1, the
    // helper's "absent", is the engine's none-ref 0xFFFFFFFF and means none).
    const bool has_war = json_has_key(params_json, "war_id");
    const uint32_t war_ref = static_cast<uint32_t>(json_get_int(params_json, "war_id"));

    // Copy type since json_get_string uses thread-local buffer
    std::string interaction_name(type);

    // The window's send options, by flag name, comma-separated
    // ("matrilineal,hook"). The game thread matches them against the interaction's
    // declared options and refuses a name it does not declare.
    std::string send_options;
    if (const char* so = json_get_string(params_json, "send_options")) send_options = so;

    // Checked BEFORE the request id: generate_rng advances the game's AI RNG
    // seed, a write, so a fault so far refuses with nothing written.
    if (safe_read_had_fault()) return answer_memory_access_fault("send_interaction", response_out);
    // Generate a unique request_id for tracking this intent
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "si_%u_%" PRIu64 "_%u",
             actor_id & 0xFFFFFF, (uint64_t)current_tick,
             generate_rng() & 0xFFFF);
    std::string request_id(req_id_buf);

    // Compute interaction hash for matching
    uint32_t interaction_hash = game_string_hash(interaction_name.c_str(),
                                                  static_cast<uint32_t>(interaction_name.size()));

    // Enqueue intent instead of direct dispatch.
    Intent intent = {};
    intent.type = IntentType::INTERACTION;
    intent.actor_id = actor_id;
    intent.target_id = (target_id >= 0) ? static_cast<uint32_t>(target_id) : 0;
    intent.interaction_hash = interaction_hash;
    intent.interaction_name = interaction_name;
    intent.title_id = title_id;
    intent.secondary_actor_id     = (sec_actor_raw > 0) ? static_cast<uint32_t>(sec_actor_raw) : 0;
    intent.secondary_recipient_id = (sec_recip_raw > 0) ? static_cast<uint32_t>(sec_recip_raw) : 0;
    intent.has_target_war = has_war && war_ref != 0xFFFFFFFFu;
    intent.target_war_id = intent.has_target_war ? war_ref : 0u;
    intent.queued_tick = current_tick;
    intent.ttl_ticks = 10;
    intent.request_id = request_id;
    intent.force_bypass = bypass;
    intent.force_accept = force_accept;
    intent.send_options = send_options;

    // Checked BEFORE the enqueue: an actor id that read 0 because the read
    // faulted is not an actor (the intent would run as character 0).
    if (safe_read_had_fault()) return answer_memory_access_fault("send_interaction", response_out);
    g_intent_queue.enqueue(std::move(intent));

    ADLOG("BT_TRACE do_send_interaction: enqueued internal_rid=%s itype=%s actor=%u target=%d — building response\n",
          request_id.c_str(), interaction_name.c_str(), actor_id & 0xFFFFFF, target_id);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("status"); r.value_string("queued");
        r.key("action"); r.value_string("send_interaction");
        r.key("interaction_type"); r.value_string(interaction_name.c_str());
        r.key("method"); r.value_string("intent_dispatch");
        if (target_id >= 0) {
            r.key("target_id"); r.value_int(target_id);
        }
        if (intent.secondary_actor_id)     { r.key("secondary_actor_id");     r.value_uint(intent.secondary_actor_id & 0xFFFFFF); }
        if (intent.secondary_recipient_id) { r.key("secondary_recipient_id"); r.value_uint(intent.secondary_recipient_id & 0xFFFFFF); }
        if (intent.has_target_war) { r.key("war_id"); r.value_uint(intent.target_war_id); }
        if (title_id > 0) { r.key("title_id"); r.value_int(title_id); }
        if (!send_options.empty()) { r.key("send_options"); r.value_string(send_options.c_str()); }
        // Renamed to avoid colliding with IPC-injected request_id.
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        // Canonical dispatch identifier alias. Surfaces the same value
        // as intent_request_id so callers can use the unified query_dispatch_result
        // probe without first re-deriving which queue the action enqueued into.
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        if (bypass) { r.key("bypass"); r.value_bool(true); }
        r.key("pending_count"); r.value_uint(g_intent_queue.pending_count());
        r.end_object();
        *response_out = r.take();
    }

    ADLOG("BT_TRACE do_send_interaction: returning true internal_rid=%s response_size=%zu\n",
          request_id.c_str(),
          response_out ? response_out->size() : 0);

    return true;
}

// query_interaction_check: the send pipeline's own checks for one
// interaction from one actor, against target_id or each of `candidates` (up to 64),
// nothing sent. Drained on the game thread like send_interaction
// (ai_eval_hook.cpp execute_interaction_check_intent), so the game must run a tick
// (a deferred-drain action: the MCP gateway runs it unpaused). Per target: sendable (every check
// the send makes passed), else refused_by (the pipeline's code) and the game's
// engine_reason; and the recipient's pre-answer (yes / maybe / no) with
// accept_score (the ai_accept sum; for a "maybe" interaction, the chance in percent).
bool do_query_interaction_check(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("query_interaction_check", response_out);
    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("query_interaction_check");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };
    const char* type = json_get_string(params_json, "interaction_type");
    if (!type || !type[0]) { short_error("missing_interaction_type"); return false; }
    std::string interaction_name(type);
    int actor_raw = json_get_int(params_json, "actor_id");
    if (actor_raw <= 0) actor_raw = json_get_int(params_json, "character_id");
    if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
    int target_raw = json_get_int(params_json, "target_id");
    std::string cmd = "check";
    {
        rapidjson::Document d;
        d.Parse<rapidjson::kParseIterativeFlag>(params_json ? params_json : "");
        if (!d.HasParseError() && d.IsObject()) {
            const rapidjson::Value* scope = &d;
            auto pit = d.FindMember("params");
            if (pit != d.MemberEnd() && pit->value.IsObject()) scope = &pit->value;
            auto cit = scope->FindMember("candidates");
            if (cit != scope->MemberEnd() && cit->value.IsArray()) {
                std::string ids;
                for (auto& v : cit->value.GetArray()) {
                    if (!v.IsUint() || v.GetUint() == 0) continue;
                    if (!ids.empty()) ids += ',';
                    ids += std::to_string(v.GetUint() & 0xFFFFFF);
                }
                if (!ids.empty()) cmd = "check:" + ids;
            }
            // `pairs`, each {target_id, secondary_actor_id,
            // secondary_recipient_id}: a marriage listing's rows, each checked with the
            // pair the window would hold for it (execute_interaction_check_intent).
            auto pit2 = scope->FindMember("pairs");
            if (pit2 != scope->MemberEnd() && pit2->value.IsArray()) {
                auto u = [](const rapidjson::Value& o, const char* k) -> uint32_t {
                    auto m = o.FindMember(k);
                    return (m != o.MemberEnd() && m->value.IsUint()) ? (m->value.GetUint() & 0xFFFFFF) : 0u;
                };
                std::string ids;
                for (auto& v : pit2->value.GetArray()) {
                    if (!v.IsObject()) continue;
                    const uint32_t t = u(v, "target_id");
                    if (!t) continue;
                    if (!ids.empty()) ids += ',';
                    ids += std::to_string(t) + "/" + std::to_string(u(v, "secondary_actor_id")) + "/" +
                           std::to_string(u(v, "secondary_recipient_id"));
                }
                if (!ids.empty()) cmd = "check:" + ids;
            }
        }
    }
    if (cmd == "check" && target_raw <= 0) { short_error("target_id_required"); return false; }
    const bool interaction_known = lookup_interaction(interaction_name.c_str()) != nullptr;
    // Checked BEFORE "not found" and BEFORE the request id: a lookup whose reads
    // faulted found nothing that can be checked (whether it returned null or
    // not), and generate_rng advances the game's AI RNG seed (a store).
    // FaultScope leaves this reply as it is (mark_reply_degraded never touches
    // MEMORY_ACCESS_FAULT_REPLY).
    if (safe_read_had_fault()) return answer_memory_access_fault("query_interaction_check", response_out);
    if (!interaction_known) { short_error("interaction_not_found"); return false; }
    const uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    const uint64_t tick = g_tick_id.load(std::memory_order_relaxed);
    char rid[64];
    snprintf(rid, sizeof rid, "ci_%u_%" PRIu64 "_%u", actor_id, (uint64_t)tick, generate_rng() & 0xFFFF);
    Intent intent = {};
    intent.type = IntentType::INTERACTION;
    intent.actor_id = actor_id;
    intent.target_id = target_raw > 0 ? (static_cast<uint32_t>(target_raw) & 0xFFFFFF) : 0;
    intent.interaction_name = interaction_name;
    intent.interaction_hash = game_string_hash(interaction_name.c_str(),
                                               static_cast<uint32_t>(interaction_name.size()));
    // The title and the war the check is about, parsed as send_interaction parses them, so the check runs the
    // send's own validity with the same target scope. War 0 is a war (the first of a start), and a key left out is
    // none. Each result row names the title and the war it was asked with; a library before this names neither.
    {
        const int title = json_get_int(params_json, "title_id");
        intent.title_id = title > 0 ? title : -1;
    }
    if (json_has_key(params_json, "war_id")) {
        const uint32_t war_ref = static_cast<uint32_t>(json_get_int(params_json, "war_id"));
        intent.has_target_war = war_ref != 0xFFFFFFFFu;
        intent.target_war_id = intent.has_target_war ? war_ref : 0u;
    }
    // The pair and the send options, as send_interaction takes them, so the
    // check runs the send's own validity with the window's choices (MARRIAGE_CHECK_LIMIT:
    // without them every marriage check answered "No target selected").
    {
        const int sa = json_get_int(params_json, "secondary_actor_id");
        const int sr = json_get_int(params_json, "secondary_recipient_id");
        intent.secondary_actor_id = sa > 0 ? static_cast<uint32_t>(sa) : 0;
        intent.secondary_recipient_id = sr > 0 ? static_cast<uint32_t>(sr) : 0;
        if (const char* so = json_get_string(params_json, "send_options")) intent.send_options = so;
    }
    intent.console_command = cmd;
    intent.queued_tick = tick;
    intent.ttl_ticks = 10;
    intent.request_id = rid;
    g_intent_queue.enqueue(std::move(intent));

    Intent c;
    bool found = false;
    for (int poll = 0; poll < 100 && !found; poll++) {
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
        found = g_intent_queue.find_completed_by_request_id(rid, &c);
    }
    if (!found) {
        // Nothing is sent by a check, so a late one is harmless; it is retired anyway.
        g_intent_queue.retire_pending_by_request_id(rid, "intent_timeout_cancelled_not_executed");
        short_error("timeout_waiting_for_game_thread");
        return false;
    }
    if (!response_out) return c.executed && !c.rejected;
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(c.executed && !c.rejected);
    r.key("action"); r.value_string("query_interaction_check");
    r.key("interaction_type"); r.value_string(interaction_name.c_str());
    r.key("actor_id"); r.value_uint(actor_id);
    if (c.rejected) {
        r.key("reason"); r.value_string(c.rejection_reason[0] ? c.rejection_reason : "unknown");
    } else if (is_json_object(c.console_output)) {
        r.key("result"); r.value_raw(c.console_output);
    }
    r.end_object();
    *response_out = r.take();
    return c.executed && !c.rejected;
}

bool do_send_decision(const char* params_json, std::string* response_out) {
    const char* type = json_get_string(params_json, "decision_type");
    if (!type) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision: missing decision_type\n");
        if (response_out) *response_out = R"({"success":false,"action":"send_decision","reason":"missing_decision_type"})";
        return false;
    }

    // ── ACCEPT character_id TOO, AND SAY WHICH KEY WAS USED ────────
    // resolve_actor reads ONLY "actor_id". ck3agent's tools.py:294 builds this
    // call as {"decision_type": ..., "character_id": actor_id} — so the agent's
    // chosen actor was DROPPED and every send_decision in every episode ran
    // against get_controlled_character() instead. No error, no warning: the
    // parameter is well-formed, accepted by the JSON parser, and ignored. The
    // logged character_id was decoration (from two episodes' logs).
    //
    // FIXED HERE RATHER THAN IN resolve_actor, deliberately. Eighteen other
    // handlers share that resolver and I could NOT establish by static scan
    // whether any of them reads character_id for a different purpose — three
    // attempts, each imprecise, one of them matching a comment. A fallback in
    // the shared resolver would change the meaning of a call site I cannot
    // enumerate; a fallback HERE touches one handler whose semantics I know.
    //
    // actor_id still wins, so nothing that works today changes.
    //
    // send_decision READS character_id, so it never goes through
    // resolve_actor with one (that resolver refuses a write whose actor is named
    // under a key it does not read: actor_resolve.h rule 0).
    safe_read_clear();
    void* actor = nullptr;
    const char* actor_key = "actor_id";
    const int cid = json_get_int(params_json, "character_id");
    if (json_get_int(params_json, "actor_id") <= 0 && cid > 0) {
        actor = lookup_character(static_cast<uint32_t>(cid));
        actor_key = "character_id";
    } else {
        actor = resolve_actor(params_json);
        if (json_get_int(params_json, "actor_id") <= 0) actor_key = "controlled_default";
    }
    // AND THE RESOLVED ACTOR'S OWN ID, not just the key. The logged
    // character_id was the IGNORED parameter, so no log in either episode says
    // which character a decision actually ran against — and
    // get_controlled_character() is not a constant: g_controlled_primary is
    // stored at four sites and re-pointed by the dead-ruler handoff on
    // succession. So two calls minutes apart can have different real actors
    // while logging identical decorative ids.
    //
    // That is not hypothetical bookkeeping: it means the per-character
    // comparisons drawn from two arm runs — "same type, same character,
    // different outcome" — were drawn from the decorative field, and the actual
    // actor is unknown for every send_decision ever logged. This line is what
    // makes the next capture interpretable.
    if (g_logfile) fprintf(g_logfile,
        "[CK3-Bridge] send_decision: actor resolved via %s -> character %u\n",
        actor_key, actor ? (char_get_id(actor) & 0xFFFFFF) : 0u);
    // Before the controller chain below: a null, missing or dead actor is
    // refused as such, not as an unbound controller or an unreadable chain.
    if (const char* why = actor_refusal(actor)) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision: actor refused (%s)\n", why);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_decision");
            r.key("reason"); r.value_string(why);
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    if (reject_player_actor(actor, "send_decision", response_out)) return false;

    // ── RESOLVE THE CHAIN THE ENGINE WILL, AND REFUSE IF IT IS NULL ──
    // AI_DECISION_EVALUATION's FIRST act, before any gate, is
    //     controller = *(core_data + AI_CONTROLLER)      (FUN_06788160)
    //     FUN_04e52ed0(controller, 3, &out)
    // which reads *(controller + CHARACTER_PTR) and hands it UNCHECKED to five
    // getters in a row — GetPrestige, GetPiety, GetGold and two more. A null
    // there is fault_addr 0x1a8 at GetPrestige's first instruction, on the
    // conductor thread, six times across two episodes.
    //
    // WHY A REFUSAL AND NOT A REPAIR. The engine's own helpers for this same
    // object (FUN_04e20b20, FUN_04e20bb0, both called BY the faulting function)
    // null-check EXT_STATE_PTR at +0x20 and return 0 — measured from the
    // disassembly. Same object, adjacent field, defended twice. So a
    // null pointer in a CAIStrategy is a state the engine expects; what it does
    // not expect is CHARACTER_PTR being null at this one consumer. We cannot fix
    // the engine's missing check, and we do not need the cause to stop feeding
    // it an input it cannot survive.
    //
    // Third end of the same rope: the actor is validated, the decision pointer
    // is validated, and now the controller binding the engine will dereference.
    // Every read is safe_read (process_vm_readv — cannot fault the process).
    {
        const uintptr_t actor_addr = reinterpret_cast<uintptr_t>(actor);
        // NAME THE FIRST HOP TOO. It was a bare 0x1a8 beside two named
        // constants — correctness-neutral, and wrong in two ways that cost
        // nothing to fix. The offset travels if the header ever moves it, and
        // more usefully the hop becomes VISIBLE to the cut-time marker check,
        // which names the other two constants and could not see this one. A
        // verification that cannot see a third of what it verifies is the
        // count-not-presence problem aimed at the deploy gate.
        //
        // REALM_DATA is documented "null if unlanded", so an UNLANDED actor
        // legitimately has core == 0 — and refusing there is still correct,
        // because the engine would fault reading *(null + 0x278).
        // checked that before gating: "the guard refuses a legitimate state"
        // is the failure mode this shape of fix must be audited for, and the
        // three distinct reason codes keep that case distinguishable.
        const uintptr_t core =
            safe_read<uintptr_t>(actor_addr + ck3::character::REALM_DATA);
        const uintptr_t ctrl = core ? safe_read<uintptr_t>(
                                   core + ck3::core_data::AI_CONTROLLER) : 0;
        const uintptr_t bound = ctrl ? safe_read<uintptr_t>(
                                   ctrl + ck3::ai_ctrl::CHARACTER_PTR) : 0;
        // A pointer that read null because the read faulted is not "unbound":
        // the chain is unreadable (and so are the ids read above).
        if (safe_read_had_fault()) return answer_memory_access_fault("send_decision", response_out);
        if (!core || !ctrl || !bound) {
            bridge::record_refusal(bridge::RefusalReason::kAiControllerUnbound);
            const char* which = !core ? "core_data" : (!ctrl ? "ai_controller"
                                                             : "controller_character_ptr");
            if (g_logfile) fprintf(g_logfile,
                "[CK3-Bridge] send_decision '%s': REFUSING — %s is null "
                "(core=0x%" PRIxPTR " ctrl=0x%" PRIxPTR " bound=0x%" PRIxPTR "). AI_DECISION_EVALUATION "
                "would read controller+0x18 and hand it to GetPrestige "
                "unchecked.\n",
                type, which, (uintptr_t)core, (uintptr_t)ctrl,
                (uintptr_t)bound);
            if (response_out) {
                ResponseBuilder r;
                r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("send_decision");
                r.key("reason"); r.value_string("ai_controller_unbound");
                r.key("detail"); r.value_string(which);
                // the experiment's condition: the refusal must be COUNTABLE per
                // bundle, not just visible in a log. decision_capture.py reads
                // success, reason and character_id off the reply and emits them
                // as an actions[] entry, so carrying the RESOLVED actor here is
                // what makes the fire-rate a measured covariate with a subject
                // rather than a bare count. Without it the bundle records that
                // a refusal happened and not to whom — which is the same gap
                // that made the per-character question unanswerable for the six
                // captures we already have.
                r.key("character_id");
                r.value_uint(actor ? (char_get_id(actor) & 0xFFFFFF) : 0u);
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    // Everything read so far is decided on before the game is first called.
    if (safe_read_had_fault()) return answer_memory_access_fault("send_decision", response_out);

    // The name is hashed by the game's own function, and is_valid is the decision's vtable[7]
    // (CDecisionType::is_valid, Phase 18: bool(void*), false for the null sentinel
    // TPdxNullObject<CDecisionType>). Both run under this body's own guard: on the game thread the drain's
    // guard is a crash net, never the answer (is_game_thread_action).
    void* volatile found = nullptr;
    volatile bool valid = false;
    watchdog_arm(3);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_decision");
            r.key("reason"); r.value_string("vtable_validation_crashed");
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    try {
        const uint32_t name_hash = game_string_hash(type, static_cast<uint32_t>(strlen(type)));
        found = decision_by_hash(name_hash);
        if (found) {
            const uintptr_t vtable = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(found));
#if defined(_WIN32) && defined(CK3_TARGET_1_21_2)
            const uintptr_t first_slot = safe_read<uintptr_t>(vtable);   // the class has no IS_VALID slot there (it only ever said yes)
            if (safe_read_had_fault()) valid = false;
            else valid = first_slot != 0;
#else
            auto is_valid = reinterpret_cast<bool(*)(void*)>(
                safe_read<uintptr_t>(vtable + ck3::interaction_cmd::VTABLE_IS_VALID));
            if (safe_read_had_fault()) valid = false;
            else valid = is_valid && is_valid(found);   // a null slot is not a valid decision
#endif
        }
    } catch (...) {
        valid = false;
    }
    g_in_protected_region = false;
    watchdog_disarm();
    // An unreadable decision object or is_valid slot is a fault, not a decision that is unknown or "not valid"
    // (vtable_validation_failed); nothing is called through it.
    if (safe_read_had_fault()) return answer_memory_access_fault("send_decision", response_out);
    void* const decision = found;

    if (!decision) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision: unknown decision '%s'\n", type);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_decision");
            r.key("reason"); r.value_string("decision_not_found");
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    if (!valid) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision: decision '%s' not valid\n", type);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_decision");
            r.key("reason"); r.value_string("vtable_validation_failed");
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // The seat's own ruler takes it as a player does, where the bridge can (take_decision_as_played); what cannot be
    // taken otherwise is refused, and everything else goes the AI's way below.
    {
        const uint32_t full = char_get_id(actor);
        const char* why = nullptr;
        const uint32_t him = decision_as_played(full, type, &why);
        const char* option = json_get_string(params_json, "option");
        if (acts_reopened() && !him && !why && option && option[0]) why = "decision_option_unavailable";
        if (!him && !why) why = choice_left_to_the_ai(reinterpret_cast<uintptr_t>(decision));
        if (him || why) {
            DecisionOutcome o;
            if (him) o = take_decision_as_played(him, decision, type, option);
            else o.reason = why;
            const bool took = him && o.reason.empty();
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(took);
                r.key("action"); r.value_string("send_decision");
                r.key("decision_type"); r.value_string(type);
                r.key("as_played"); r.value_bool(him != 0);
                if (!took) { r.key("reason"); r.value_string(o.refusal().c_str()); }
                if (!o.option.empty()) { r.key("option"); r.value_string(o.option.c_str()); }
                r.end_object();
                *response_out = r.take();
            }
            return took;
        }
    }

    // AI_TRY_DECISION_CORE — Phase 18 confirmed:
    // Signature: std::string*(std::string* result_out, CCharacter* char, CDecisionType* decision)
    // 3 params (not 4). Returns diagnostic string via hidden first param.
    // On success: "Took decision. ai_will_do was %i" + enqueues CExecuteDecisionCommand
    // On failure: "Does not fulfill ai_potential" / "cannot afford" / "cannot take" / etc.
    auto ai_try_decision = reinterpret_cast<void*(*)(void*, void*, void*)>(
        bridge::game_fn(ck3::funcs::AI_TRY_DECISION_CORE));

    // The game builds its std::string (0x20 bytes) here; it is freed after the read.
    alignas(8) char result_storage[32] = {};
    void* result_ptr = result_storage;

    watchdog_arm(5);
    g_in_protected_region = true;
    sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        g_in_protected_region = false;
        watchdog_disarm();
        const char* sig_name = (sig == 1) ? "SIGSEGV" : (sig == 2) ? "SIGALRM" : "UNKNOWN";
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision '%s': crashed (%s)\n", type, sig_name);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("send_decision");
            r.key("reason"); r.value_string(sig_name);
            r.key("attempted_type"); r.value_string(type);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    bool took_decision = false;
    std::string engine_message;
    try {
        {
            // AI_TRY_DECISION_CORE posts CExecuteDecisionCommand with flags 7 from inside the
            // game image, as the AI's own decision passes do; the marker tells the veto hook this
            // post is the seat's (ai_veto.h decision_origin), so a decision veto never drops it.
            bridge::OwnDispatchMark own_post;
            ai_try_decision(result_ptr, actor, decision);
        }

#if defined(_WIN32)
        // The MSVC string the game wrote (ck3_offsets_win.h funcs::AI_TRY_DECISION_CORE):
        // size +0x10, capacity +0x18, the characters inline while the capacity is 15 or less. The
        // buffer is the game's allocation: left to the game's heap (a few dozen bytes), never freed
        // through this module's CRT.
        {
            const size_t w_size = *reinterpret_cast<size_t*>(result_storage + 16);
            const size_t w_cap = *reinterpret_cast<size_t*>(result_storage + 24);
            if (w_size > 0 && w_size < 4096 && w_cap >= w_size) {
                const char* w_data = w_cap <= 15 ? result_storage : *reinterpret_cast<const char**>(result_storage);
                if (w_data && is_mapped_range(reinterpret_cast<uintptr_t>(w_data), w_size)) {
                    engine_message.assign(w_data, w_size);
                    took_decision = (engine_message.find("Took decision") != std::string::npos);
                }
            }
        }
#else
        // The game's std::string: length at +8 (console_call.h take_message_libstdcxx).
        engine_message = bridge::console_call::take_message_libstdcxx(
            reinterpret_cast<std::uint64_t*>(result_storage), 4095);
        took_decision = (engine_message.find("Took decision") != std::string::npos);
#endif
    } catch (...) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision '%s': exception\n", type);
    }
    g_in_protected_region = false;
    watchdog_disarm();

    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] send_decision '%s': %s — %s\n",
                           type, took_decision ? "SUCCESS" : "FAILED", engine_message.c_str());
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(took_decision);
        r.key("action"); r.value_string("send_decision");
        r.key("decision_type"); r.value_string(type);
        if (!engine_message.empty()) {
            r.key("engine_result"); r.value_string(engine_message.c_str(), engine_message.size());
        }
        if (!took_decision && !engine_message.empty()) {
            r.key("reason"); r.value_string(engine_message.c_str(), engine_message.size());
        }
        r.end_object();
        *response_out = r.take();
    }
    return took_decision;
}

// ===========================================================================
// The player's own order, asked before it is carried out. Every order a window gives is a command whose
// vtable slot 7 is the game's CanExecute(cmd, text): what a click passes and the effect behind it does not
// ask (cooldowns, caps, prices, who may give it). ask_and_run builds the command, asks, and only on yes runs
// its Execute. The words of a no are the game's. re/findings/re_asked_as_played.md section 5. The Windows build of
// 1.18.3.1 maps none of these commands and keeps what it had; the one of 1.21.2 builds them (os/windows/recipes.cpp).
// ===========================================================================
#if !defined(_WIN32) || defined(CK3_TARGET_1_21_2)
#define CK3_WINDOW_ORDERS 1
#else
#define CK3_WINDOW_ORDERS 0
#endif
#if CK3_WINDOW_ORDERS
// Windows has these two acts as the window gives them alone, whatever the acts of reopened.h say.
#if defined(_WIN32)
constexpr bool kWindowOrderAlways = true;
#else
constexpr bool kWindowOrderAlways = false;
#endif
enum class Order { Done, Refused, Crashed };
// Where a no's words come from when the command's own check drops them: bool(who, what, text).
struct WordsFrom { uintptr_t check_off; void* who; void* what; };
template <typename... Args>
static Order ask_and_run(const char* action, uintptr_t ctor_off, uintptr_t canexec_off, uintptr_t execute_off,
                         std::string* words, WordsFrom from, Args... args) {
    auto ctor = reinterpret_cast<void (*)(void*, Args...)>(bridge::game_fn(ctor_off));
    auto canexec = reinterpret_cast<bridge::EngineBoolFn<void*, std::string*>>(bridge::game_fn(canexec_off));
    auto execute = reinterpret_cast<void (*)(void*)>(bridge::game_fn(execute_off));
    auto base_dtor = reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));
    alignas(16) uint8_t cmd[0x48];
    memset(cmd, 0, sizeof(cmd));
    volatile bool ran = false;
    // Armed before the guard: the crash branch restores the scope in the frame that armed it.
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    const int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        ADLOG("%s: the game's order faulted (sig=%d)\n", action, sig);
        return Order::Crashed;
    }
    ctor(cmd, args...);
    if (canexec(cmd, words)) { execute(cmd); ran = true; }
    else if (from.check_off && words->empty())
        reinterpret_cast<bridge::EngineBoolFn<void*, void*, std::string*>>(bridge::game_fn(from.check_off))(from.who, from.what, words);
    base_dtor(cmd);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();
    if (!ran) ADLOG("%s: the game refuses: %s\n", action, words->c_str());
    return ran ? Order::Done : Order::Refused;
}

// The reply for an order that did not run.
static bool answer_order_not_run(const char* action, Order o, const std::string& words, std::string* response_out) {
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string(action);
        r.key("reason"); r.value_string(o == Order::Crashed ? "apply_crashed" : "order_conditions_not_met");
        r.key("detail");
        const std::string text = clean_engine_text(words);
        r.value_string(o == Order::Crashed ? "the game's order faulted; whether it applied is not known"
                       : text.empty()      ? "the game's own check says no and gives no words"
                                           : text.c_str());
        r.end_object();
        *response_out = r.take();
    }
    return false;
}
#endif

// ===========================================================================
// The seat's own decision, given as the window gives it (asked_as_played.h). The game's AI way asks ai_potential and
// ai_will_do, which no player is asked, picks the option itself and posts the order for later; this builds the order,
// asks it, and runs it in the call, with the ruler asked as a played one all the while. The order does not ask whether
// the option taken was one the window shows and allows, so that is asked here first, of the option's own triggers.
// ===========================================================================
uint32_t decision_as_played(uint32_t actor_id, const char* name, const char** why) {
    *why = nullptr;
    if (!acts_reopened()) return 0;                 // as before: the game's AI takes it
    const auto needs = played::decision_needs(name);
    const uint32_t him = seat_ruler(actor_id);
    if (him && act_as_played_ready(needs == played::Needs::PlayedLater)) return him;
    if (needs != played::Needs::Nothing) *why = "asked_as_played_unavailable";
    return 0;
}

// The object behind the choice in the decision's window (its `controller` in the script); 0 for a decision without one.
static uintptr_t window_controller(uintptr_t decision) {
    const uintptr_t part = safe_read<uintptr_t>(decision + ck3::decision_type::CUSTOM_VALIDATOR);
    return part ? safe_read<uintptr_t>(part + ck3::decision_order::WINDOW_CONTROLLER) : 0;
}
static bool is_option_list(uintptr_t ctl) {
    return ctl && safe_read<uintptr_t>(ctl) == g_base_addr + ck3::decision_order::OPTION_LIST_VTABLE;
}
const char* decision_choice(uintptr_t decision) {
#if defined(_WIN32) && !defined(CK3_TARGET_1_21_2)
    return nullptr;   // the window's part of a decision is not read on that build
#else
    const uintptr_t ctl = window_controller(decision);
    return !ctl ? "" : is_option_list(ctl) ? "option" : "unlisted";
#endif
}

#if defined(_WIN32)
DecisionOutcome take_decision_as_played(uint32_t, void*, const char*, const char*) {
    DecisionOutcome o;
    o.reason = "asked_as_played_unavailable";
    return o;
}
#else
DecisionOutcome take_decision_as_played(uint32_t full_id, void* decision, const char* name, const char* option) {
    namespace dx = ck3::decision_order;
    DecisionOutcome out;
    const uintptr_t dec = reinterpret_cast<uintptr_t>(decision);
    void* const him = lookup_character(full_id & 0xFFFFFF);
    const std::string want = option ? option : "";
    const uintptr_t ctl = window_controller(dec);
    const bool list = is_option_list(ctl);
    const uintptr_t items = list ? safe_read<uintptr_t>(ctl + dx::ITEMS_ARRAY) : 0;
    const int n_items = list ? safe_read<int32_t>(ctl + dx::ITEMS_COUNT) : 0;
    if (!him || (list && (!items || n_items <= 0 || n_items > 256))) { out.reason = "decision_unreadable"; return out; }
    // The window has him choose a person, a title or a place. The game's AI would pick it below, and he would pay for it.
    if (ctl && !list) {
        ADLOG("decision '%s': decision_choice_unlisted\n", name);
        out.reason = "decision_choice_unlisted";
        return out;
    }
    if (!list && !want.empty()) { out.reason = "decision_has_no_options"; return out; }
    std::vector<uint32_t> ids;
    std::vector<std::string> names;
    for (int i = 0; i < n_items; ++i) {
        ids.push_back(safe_read<uint32_t>(items + static_cast<uintptr_t>(i) * dx::ITEM_STRIDE + dx::ITEM_NAME));
        names.push_back(scope_name_for_id(ids.back()));
    }
    std::vector<uint8_t> open(ids.size(), 0);
    int taken = -1;
    alignas(16) uint8_t cmd[0x48] = {};
    alignas(16) uint8_t ctx[::scope_object::SIZE] = {};
    void* picks = nullptr;
    volatile int stage = 0;   // 1 the options asked, 2 the order asked, 3 the order running, 4 run

    // Declared before the sigsetjmp, so a fault's jump leaves it to end at the return.
    played::PlayedScope as_played(full_id);
    played::BridgeCall call(played::Where::Act);
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(5);
    g_in_protected_region = true;
    const int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        out.reason = stage >= 3 ? "apply_crashed" : "check_crashed";
        out.words = stage >= 3 ? "the game's order faulted; whether it applied is not known" : "the game's check faulted; nothing was done";
        ADLOG("decision '%s': the game's order faulted (sig=%d stage=%d)\n", name, sig, static_cast<int>(stage));
        return out;
    }
    auto picks_of = [&] {
#ifdef CK3_TARGET_1_21_2   // a fourth argument there; the game's AI gives 0
        reinterpret_cast<void* (*)(void**, void*, void*, int)>(game_fn(dx::AI_PICKS))(&picks, decision, him, 0);
#else
        reinterpret_cast<void* (*)(void**, void*, void*)>(game_fn(dx::AI_PICKS))(&picks, decision, him);
#endif
    };
    if (list) {
        stage = 1;
        auto ask = reinterpret_cast<EngineBoolFn<void*, void*>>(game_fn(ck3::trigger_eval_funcs::SCRIPT_TRIGGER_EVALUATOR));
        auto end = reinterpret_cast<void (*)(void*)>(game_fn(::scope_ctx_fns::SCOPE_OBJ_SUB_DTOR));
#ifdef CK3_TARGET_1_21_2   // the number goes by pointer there
        reinterpret_cast<void* (*)(void*, const uint32_t*)>(game_fn(ck3::funcs::AI_SCOPE_FROM_CHAR))(ctx, &full_id);
#else
        reinterpret_cast<void* (*)(void*, uint32_t)>(game_fn(ck3::funcs::AI_SCOPE_FROM_CHAR))(ctx, full_id);
#endif
        for (int i = 0; i < n_items; ++i) {
            const uintptr_t it = items + static_cast<uintptr_t>(i) * dx::ITEM_STRIDE;
            const bool shown = !names[i].empty() && !played::choice_closed(name, names[i]) &&
                               ask(reinterpret_cast<void*>(it + dx::ITEM_IS_SHOWN), ctx);
            open[i] = shown && ask(reinterpret_cast<void*>(it + dx::ITEM_IS_VALID), ctx);
            if (shown) (open[i] ? out.options : out.shut).push_back(names[i]);
            if (open[i] && names[i] == want) taken = i;
        }
        end(ctx);
        // No option named and one alone open: that one. With several, the ruler names his.
        if (want.empty() && out.options.size() == 1)
            for (int i = 0; i < n_items; ++i) if (open[i]) taken = i;
        if (taken < 0) out.reason = out.options.empty() ? "decision_no_option_open" : want.empty() ? "decision_option_required" : "decision_option_not_open";
    }
    if (out.reason.empty()) {
        picks_of();
        if (list && !picks) out.reason = "decision_unreadable";
    }
    if (list && out.reason.empty()) {
        auto set = reinterpret_cast<void (*)(void*, uint32_t, void*)>(game_fn(ck3::saved_scopes::SET));
        for (int i = 0; i < n_items; ++i) {
            alignas(8) uint8_t v[16] = {};
            reinterpret_cast<void (*)(void*, int)>(game_fn(::scope_ctx_fns::SCOPE_OBJ_SET_TYPE))(v, dx::PICK_TYPE);
            reinterpret_cast<void (*)(void*, int64_t)>(game_fn(::scope_ctx_fns::SCOPE_OBJ_SET_VAL))(v, i == taken ? 1 : 0);
            set(static_cast<uint8_t*>(picks) + dx::PICKS_SCOPES, ids[static_cast<size_t>(i)], v);
        }
    }
    if (out.reason.empty()) {
        stage = 2;
        reinterpret_cast<void (*)(void*, uint32_t, void*, void**)>(game_fn(dx::CTOR))(cmd, full_id, decision, &picks);
        std::string words;
        if (reinterpret_cast<EngineBoolFn<void*, std::string*>>(game_fn(dx::CAN_EXECUTE))(cmd, &words)) {
            stage = 3;
            reinterpret_cast<void (*)(void*)>(game_fn(dx::EXECUTE))(cmd);
            stage = 4;
        } else {
            out.reason = "decision_conditions_not_met";
        }
        reinterpret_cast<void (*)(void*)>(game_fn(dx::DTOR))(cmd);
        out.words = clean_engine_text(words);
    }
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();
    if (taken >= 0) out.option = names[static_cast<size_t>(taken)];
    if (out.reason.empty() || out.reason == "decision_conditions_not_met") { out.options.clear(); out.shut.clear(); }
    ADLOG("decision '%s': %s %s\n", name, out.reason.empty() ? "taken" : out.refusal().c_str(), out.option.c_str());
    return out;
}
#endif

#if CK3_WINDOW_ORDERS
// The window's own order (CSetCharacterFocusCommand): the game's 60 months between two changes, one change for a child, and
// who may set it. `child_id` names the child whose education the actor sets; without it the actor sets his own.
static bool focus_by_order(void* actor, uintptr_t focus_obj, const std::string& want, const char* params_json,
                           std::string* response_out) {
    void* whose = actor;
    if (const int child = json_get_int(params_json, "child_id"); child > 0) {
        whose = lookup_character(static_cast<uint32_t>(child) & 0xFFFFFF);
        if (const char* why = actor_refusal(whose)) {
            if (response_out) *response_out = actor_refusal_reply("set_lifestyle_focus", why);
            return false;
        }
        if (reject_player_actor(whose, "set_lifestyle_focus", response_out)) return false;
    }
    const uint32_t whose_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(whose) + ck3::character::ID);
    const uint32_t setter_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_lifestyle_focus", response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_lifestyle_focus");
        return false;
    }
    std::string words;
    const Order order = ask_and_run("set_lifestyle_focus", ck3::funcs::SET_FOCUS_CMD_CTOR,
        ck3::funcs::SET_FOCUS_CMD_CANEXEC, ck3::funcs::SET_FOCUS_CMD_EXECUTE, &words, WordsFrom{},
        whose_id, reinterpret_cast<void*>(focus_obj), setter_id);
    if (order != Order::Done) return answer_order_not_run("set_lifestyle_focus", order, words, response_out);
    std::string applied;
    const uintptr_t realm = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(whose) + ck3::character::REALM_DATA);
    const uintptr_t af = realm && is_mapped(realm) ? safe_read<uintptr_t>(realm + ck3::lifestyle::ACTIVE_FOCUS_PTR) : 0;
    const uintptr_t ft = af && is_mapped(af) ? safe_read<uintptr_t>(af + ck3::active_focus::FOCUS_TYPE_PTR) : 0;
    if (ft && is_mapped(ft)) applied = ad_read_std_string(ft + ck3::db_object::NAME_KEY);
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied == want);
        r.key("action"); r.value_string("set_lifestyle_focus");
        r.key("requested"); r.value_string(want.c_str(), want.size());
        if (!applied.empty()) { r.key("active_focus"); r.value_string(applied.c_str(), applied.size()); }
        r.end_object();
        *response_out = r.take();
    }
    return applied == want;
}
#endif

// ===========================================================================
// do_set_lifestyle_focus — set a character's lifestyle focus by name.
// Resolves the CFocus* type object from FOCUS_DB (CGameDatabase: game_db::ENTRIES_ARRAY,
// game_db::LIVE_COUNT; match db_object NAME_KEY), then calls the resolved 2-arg game
// function SET_FOCUS_APPLY(CCharacter*, CFocus*) under crash protection.
// (signature resolved by decompile 20260612; see ck3_offsets.h SET_FOCUS_APPLY).
// Player-protection guarded — never sets the human player's focus.
// With the acts of reopened.h open (Linux) it is the window's own order instead (focus_by_order).
// ===========================================================================
bool do_set_lifestyle_focus(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_lifestyle_focus", response_out);   // A fault after the commit marks the reply degraded
    const char* focus_name = json_get_string(params_json, "focus");
    if (!focus_name || !focus_name[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"set_lifestyle_focus","reason":"missing_focus"})";
        return false;
    }
    std::string want(focus_name);

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_lifestyle_focus", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("set_lifestyle_focus", why);
        return false;
    }

    // Resolve the focus type object by name from FOCUS_DB.
    ADLOG("set_lifestyle_focus: ENTER want='%s' actor=%p\n", want.c_str(), actor);
    uintptr_t db = safe_read_offset<uintptr_t>(ck3::globals::FOCUS_DB);
    uintptr_t entries = db ? safe_read<uintptr_t>(db + ck3::game_db::ENTRIES_ARRAY) : 0;
    uint32_t count = db ? safe_read<uint32_t>(db + ck3::game_db::LIVE_COUNT) : 0;
    ADLOG("set_lifestyle_focus: FOCUS_DB db=%" PRIxPTR " entries=%" PRIxPTR " count=%u\n",
          (uintptr_t)db, (uintptr_t)entries, count);
    if (!entries || !is_mapped(entries) || count == 0 || count > 5000) {
        if (response_out) *response_out = R"({"success":false,"action":"set_lifestyle_focus","reason":"focus_db_unavailable"})";
        return false;
    }
    uintptr_t focus_obj = 0;
    for (uint32_t i = 0; i < count; i++) {
        uintptr_t f = safe_read<uintptr_t>(entries + static_cast<uintptr_t>(i) * 8);
        if (!f || !is_mapped(f)) continue;
        if (ad_read_std_string(f + ck3::db_object::NAME_KEY) == want) { focus_obj = f; break; }
    }
    ADLOG("set_lifestyle_focus: scan done, focus_obj=%" PRIxPTR "\n", (uintptr_t)focus_obj);
    if (!focus_obj) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_lifestyle_focus");
            r.key("reason"); r.value_string("focus_not_found");
            r.key("attempted"); r.value_string(want.c_str(), want.size());
            r.key("focus_db_count"); r.value_uint(count);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // Call SET_FOCUS_APPLY(char*, focus_obj*) under watchdog + sigsetjmp guard.
    // SET_FOCUS_APPLY advances the RNG scope; on a thread where
    // RandomScopeManager+0x20 is null it null-derefs in FUN_0774a4b0 (the
    // steered-war crash). It can ALSO null-deref internally on some actors when
    // its lifestyle-container fallback (FUN_068e27b0(realm)->vtable) returns
    // garbage. Either way the fix for the WEDGE is the same: the fake RNG scope is
    // a global that `arm` swaps into RandomScopeManager+0x20 — if the call crashes
    // and we longjmp out WITHOUT restoring it, the manager is left pointing at our
    // fake scope and the game thread wedges (tick stops). So arm BEFORE the
    // sigsetjmp and restore on BOTH paths (normal + crash).
    auto set_focus = reinterpret_cast<void(*)(void*, void*)>(bridge::game_fn(ck3::funcs::SET_FOCUS_APPLY));
    uint64_t saved_rng = 0;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_lifestyle_focus", response_out);
#if CK3_WINDOW_ORDERS
    if (kWindowOrderAlways || acts_reopened()) return focus_by_order(actor, focus_obj, want, params_json, response_out);
#endif
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_lifestyle_focus");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(3);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);  // un-wedge the game thread
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"set_lifestyle_focus","reason":"apply_crashed"})";
        return false;
    }
    ADLOG("set_lifestyle_focus: calling SET_FOCUS_APPLY (rng_armed=%d)...\n", rng_armed ? 1 : 0);
    set_focus(actor, reinterpret_cast<void*>(focus_obj));
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();
    ADLOG("set_lifestyle_focus: SET_FOCUS_APPLY returned\n");

    // Verify by reading back the active focus name (realm_data+0x280 → CActiveFocus).
    std::string applied;
    uintptr_t realm = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::REALM_DATA);
    if (realm && is_mapped(realm)) {
        uintptr_t af = safe_read<uintptr_t>(realm + ck3::lifestyle::ACTIVE_FOCUS_PTR);
        if (af && is_mapped(af)) {
            uintptr_t ft = safe_read<uintptr_t>(af + ck3::active_focus::FOCUS_TYPE_PTR);
            if (ft && is_mapped(ft)) applied = ad_read_std_string(ft + ck3::db_object::NAME_KEY);
        }
    }
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied == want);
        r.key("action"); r.value_string("set_lifestyle_focus");
        r.key("requested"); r.value_string(want.c_str(), want.size());
        if (!applied.empty()) { r.key("active_focus"); r.value_string(applied.c_str(), applied.size()); }
        r.end_object();
        *response_out = r.take();
    }
    return applied == want;
}

// ===========================================================================
// do_set_education_focus — §2 (re_heir_education_RE.md): set a CHILD heir's
// childhood education focus. The childhood focus and the adult lifestyle focus
// share ONE engine slot (core_data+0x280) and ONE engine setter (SET_FOCUS_APPLY),
// so this is a thin type-checked alias over do_set_lifestyle_focus: it ONLY accepts
// "education_*" focuses (so an adult lifestyle focus can't be mis-applied to a child
// and vice-versa), then delegates to the already-crash-hardened setter (fake-RNG
// scope + watchdog(3) + sigsetjmp). The readback in do_set_lifestyle_focus reads the
// SAME slot the child's focus is written to, so success is correctly detected — no
// child-specific path or readback-relax needed. Player-protection inherited.
// ===========================================================================
bool do_set_education_focus(const char* params_json, std::string* response_out) {
    const char* focus_name = json_get_string(params_json, "focus");
    if (!focus_name || !focus_name[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"set_education_focus","reason":"missing_focus"})";
        return false;
    }
    // Type-check: only childhood education focuses route here (education_martial,
    // education_diplomacy, education_stewardship, education_intrigue, education_learning).
    if (std::string(focus_name).rfind("education_", 0) != 0) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_education_focus");
            r.key("reason"); r.value_string("not_an_education_focus");
            r.key("attempted"); r.value_string(focus_name);
            r.key("hint"); r.value_string("use set_lifestyle_focus for adult lifestyle focuses");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    // Whose: the child's, never the ruler who sets it (the game's check then asks who may set it for him).
    if (acts_reopened() && json_get_int(params_json, "child_id") <= 0) {
        if (response_out) *response_out = R"({"success":false,"action":"set_education_focus","reason":"child_id_required"})";
        return false;
    }
    // Delegate to the proven hardened setter (same slot, same readback).
    return do_set_lifestyle_focus(params_json, response_out);
}

// ===========================================================================
// do_unlock_perk (re/findings/re_lifestyle_perks.md §2, §5): the ruler spends one
// of his own lifestyle points on a perk, through the player's command and its own check.
// CAddLifestylePerkCommand is built on the stack (ctor FUN_067c9f50(cmd, full id, perk)), its
// CanExecute FUN_067ca090(cmd, 0) is the game's price (an active focus, >= 1 point in the perk's
// lifestyle, alive, the perk's can-pick: not held, every parent held, its trigger), and on true
// its Execute (secondary vtable, FUN_067ca010(cmd+0x18)) adds the perk and spends one point's XP,
// synchronously on the game thread as hire_mercenary and mint_title run theirs: it is never
// posted, so the AI veto's dispatch hook never sees it. add_perk as a script effect stays refused
// (it is free: no point, no parent, no focus). Kill switch CK3_BRIDGE_UNLOCK_PERK=0.
// ===========================================================================
bool do_unlock_perk(const char* params_json, std::string* response_out) {
    static const char* kAction = "unlock_perk";
    FaultScope fault_scope(kAction, response_out);
    auto fail = [&](const char* reason, const char* detail = nullptr) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(kAction);
            r.key("reason"); r.value_string(reason);
            if (detail) { r.key("detail"); r.value_string(detail); }
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    const char* sw = getenv("CK3_BRIDGE_UNLOCK_PERK");
    if (sw && sw[0] == '0' && sw[1] == '\0') return fail("unlock_perk_disabled", "CK3_BRIDGE_UNLOCK_PERK=0");
    const char* perk_s = json_get_string(params_json, "perk");
    if (!perk_s || !perk_s[0]) return fail("perk_required");
    const std::string want(perk_s);
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, kAction, response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply(kAction, why);
        return false;
    }
    const uintptr_t ch = reinterpret_cast<uintptr_t>(actor);
    uintptr_t perk = 0;
    for (uintptr_t p : lifestyle_perk_entries())
        if (ad_read_std_string(p + ck3::lifestyle_perk::NAME_KEY) == want) { perk = p; break; }
    if (!perk) return fail("perk_not_found");
    const uintptr_t ls = safe_read<uintptr_t>(perk + ck3::lifestyle_perk::LIFESTYLE_PTR);
    const std::string ls_key = (ls && is_mapped(ls)) ? ad_read_std_string(ls + ck3::db_object::NAME_KEY) : std::string();

    LifestyleState before;
    if (!read_lifestyle_state(ch, &before)) return fail("lifestyle_unread");
    const int pts_before = lifestyle_points_of(before, ls);
    const auto pick = perk_pick_of(before, perk);
    const char* reads_say = bridge::lifestyle_points::refusal(before.focus_type != 0, pts_before, pick);
    const uint32_t full = safe_read<uint32_t>(ch + ck3::character::ID);

    if (safe_read_had_fault()) return answer_memory_access_fault(kAction, response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json(kAction);
        return false;
    }
    auto ctor = reinterpret_cast<void (*)(void*, uint32_t, uintptr_t)>(bridge::game_fn(ck3::add_lifestyle_perk_cmd::CTOR));
    auto can_exec = reinterpret_cast<bridge::EngineBoolFn<void*, void*>>(bridge::game_fn(ck3::add_lifestyle_perk_cmd::CAN_EXECUTE));
    auto execute = reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::add_lifestyle_perk_cmd::EXECUTE));
    auto base_dtor = reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));
    if (!is_mapped(reinterpret_cast<uintptr_t>(ctor)) || !is_mapped(reinterpret_cast<uintptr_t>(can_exec)) ||
        !is_mapped(reinterpret_cast<uintptr_t>(execute)) || !is_mapped(reinterpret_cast<uintptr_t>(base_dtor)))
        return fail("perk_command_unmapped");

    alignas(16) uint8_t cmd[0x40];
    memset(cmd, 0, sizeof(cmd));
    volatile bool can = false, ran = false, crashed = false, built = false;
    uint64_t saved_tmp = 0;
    volatile bool rng_armed = arm_fake_random_scope(&saved_tmp);
    volatile uint64_t saved_rng = saved_tmp;
    watchdog_arm(3);
    g_in_protected_region = true;
    if (sigsetjmp(g_recovery_point, 1) != 0) {
        crashed = true;
    } else {
        try {
            ctor(cmd, full, perk);
            built = true;
            can = can_exec(cmd, nullptr);
            if (can) { execute(cmd + 0x18); ran = true; }
            base_dtor(cmd);
            built = false;
        } catch (...) {
            crashed = true;
        }
    }
    g_in_protected_region = false;
    watchdog_disarm();
    if (rng_armed) restore_fake_random_scope(saved_rng);
    (void)built;
    if (crashed) return fail("apply_crashed");

    LifestyleState after;
    read_lifestyle_state(ch, &after);
    bool held_after = false;
    for (uint64_t h : after.held) held_after = held_after || h == perk;
    const int pts_after = lifestyle_points_of(after, ls);
    const bool ok = can && ran && held_after;
    ADLOG("unlock_perk: char=%u perk=%s can=%d ran=%d held_after=%d points %d -> %d reads=%s\n", full & 0xFFFFFF,
          want.c_str(), can ? 1 : 0, ran ? 1 : 0, held_after ? 1 : 0, pts_before, pts_after, reads_say ? reads_say : "admit");
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(ok);
        r.key("action"); r.value_string(kAction);
        r.key("perk"); r.value_string(want.c_str(), want.size());
        r.key("lifestyle"); r.value_string(ls_key.c_str(), ls_key.size());
        r.key("game_check"); r.value_bool(can);
        r.key("points_before"); r.value_int(pts_before);
        r.key("points_after"); r.value_int(pts_after);
        r.key("perks_before"); r.value_int(static_cast<int32_t>(before.held.size()));
        r.key("perks_after"); r.value_int(static_cast<int32_t>(after.held.size()));
        r.key("held_after"); r.value_bool(held_after);
        if (!ok) {
            // the game's check gives its reason as text the bridge does not render; the bridge's own
            // reads of the same conditions name it (lifestyle_points::refusal), else the perk's trigger
            r.key("reason"); r.value_string(!can ? (reads_say ? reads_say : "game_check_refused_perk_trigger")
                                                 : "not_held_after_execute");
        }
        r.end_object();
        *response_out = r.take();
    }
    return ok;
}

// ===========================================================================
// do_set_council_task — assign a council task to a ruler's councillor by name.
// RESOLVED & RUNTIME-VALIDATED (live DB walk). Single-call
// setter CHANGE_COUNCIL_TASK(ruler, position_instance, task_type_obj, target)
// builds CChangeCouncilTaskCommand internally and dispatches via
// GAME_COMMAND_DISPATCH (mode 0xe) — no object graph to fabricate.
//   - task_type_obj: linear name-scan of CCouncilTaskTypeDatabase flat hash map
//     (singleton @ COUNCIL_TASK_TYPE_DB; 1.18: table @ inst+0x1b0, mask @ inst+0x1bc,
//      bucket stride 0x18, value ptr @ bucket+0x10, key std::string @ value+0x10).
//   - position_instance: COUNCIL_POSITION_DB[ COUNCIL_POSITION_RESOLVE(ruler,
//      *(task_type+0x30), 0) ] — same derivation the setter does internally.
//   - target: optional title (param target_title_id) via BUILD_TARGET_SCOPE
//      ({i16 type=8; u32 id@+8}); default NO_TARGET_SCOPE for taskless targets.
// Command advances RNG → wrapped in arm_fake_random_scope (war/focus crash).
// Player-protection guarded.
// ===========================================================================
namespace {
// The script scope type of a province: 1.21.2 gave the types after "title" (5) other numbers.
#ifdef CK3_TARGET_1_21_2
constexpr int16_t kScopeProvince = 13;
#else
constexpr int16_t kScopeProvince = 8;
#endif
    constexpr uintptr_t CTT_NAME        = ck3::db_object::NAME_KEY;                       // key std::string on the task type
    constexpr uintptr_t TASKTYPE_POSREF = ck3::council_task_type::POSITION_TYPE_PTR;       // its position type
#ifndef CK3_TARGET_1_21_2
    // CCouncilTaskTypeDatabase flat string-hash map layout (instance-relative).
    constexpr uintptr_t CTT_TABLE_PTR  = 0x1b0;  // ptr to first bucket
    constexpr uintptr_t CTT_MASK       = 0x1bc;  // u32 mask (capacity-1)
    constexpr uintptr_t CTT_STRIDE     = 0x18;   // bucket stride
    constexpr uintptr_t CTT_CTRL       = 0x04;   // u8 control byte (0xff = empty)
    constexpr uintptr_t CTT_VALUE      = 0x10;   // ptr to CCouncilTaskType
#endif

    // Every task type of the flat map, with its clone template and
    // its seat (council_task_family.h). Pure reads; one pass, as the name scan was.
    // `why` names what could not be read; the rows are empty then.
    std::vector<bridge::council_task_family::Row> read_council_task_rows(const char** why) {
        std::vector<bridge::council_task_family::Row> rows;
        *why = nullptr;
        const uintptr_t inst = safe_read_offset<uintptr_t>(ck3::globals::COUNCIL_TASK_TYPE_DB);
        if (!inst || !is_mapped(inst)) { *why = "task_db_unavailable"; return rows; }
#ifdef CK3_TARGET_1_21_2   // the array every type database keeps its objects in
        const uintptr_t table = safe_read<uintptr_t>(inst + ck3::game_db::ENTRIES_ARRAY);
        const uint32_t count = safe_read<uint32_t>(inst + ck3::game_db::LIVE_COUNT);
        if (!table || !is_mapped(table) || count == 0 || count > 0xffff) { *why = "task_db_malformed"; return rows; }
        for (uint32_t i = 0; i < count; i++) {
            const uintptr_t val = safe_read<uintptr_t>(table + static_cast<uintptr_t>(i) * 8);
#else
        const uintptr_t table = safe_read<uintptr_t>(inst + CTT_TABLE_PTR);
        const uint32_t mask = safe_read<uint32_t>(inst + CTT_MASK);
        if (!table || !is_mapped(table) || mask == 0 || mask > 0xffff) { *why = "task_db_malformed"; return rows; }
        for (uint32_t i = 0; i <= mask; i++) {
            uintptr_t bucket = table + static_cast<uintptr_t>(i) * CTT_STRIDE;
            if (safe_read<uint8_t>(bucket + CTT_CTRL) == 0xff) continue;
            uintptr_t val = safe_read<uintptr_t>(bucket + CTT_VALUE);
#endif
            if (!val || !is_mapped(val)) continue;
            bridge::council_task_family::Row row;
            row.obj = val;
            row.name = ad_read_std_string(val + CTT_NAME);
            const uintptr_t tmpl = safe_read<uintptr_t>(val + ck3::council_task_type::CLONE_TEMPLATE_PTR);
            row.clone_of = (tmpl && is_mapped(tmpl)) ? tmpl : 0;
            const uintptr_t pref = safe_read<uintptr_t>(val + TASKTYPE_POSREF);
            const char* kp = nullptr; size_t kl = 0;
            if (pref && is_mapped(pref) && read_db_obj_name(pref, kp, kl) && kl)
                row.seat.assign(kp, std::min(kl, (size_t)127));
            rows.push_back(std::move(row));
        }
        return rows;
    }

    // The ruler's council position whose seat is `postype_ref` (a task type's +0x30
    // position-type ref), by walking the council (pure reads). Mirrors the engine's
    // FUN_068b6f10: for each of the council's positions, look it up in COUNCIL_POSITION_DB and match on the position's
    // TYPE — which the engine reads as *(*(position+0x18 [current task]) + 0x30).
    // (Calling FUN_067e2b20 directly returned -1 here; the manual walk is what the
    // engine does internally and reliably finds the slot.) 0 = not found.
    uintptr_t find_council_position(void* actor, uintptr_t postype_ref, uintptr_t* council_out) {
        constexpr uintptr_t COUNCIL_POS_ARRAY = ck3::globals::COUNCIL_POS_ID_ARRAY;
        constexpr uintptr_t COUNCIL_POS_COUNT = ck3::globals::COUNCIL_POS_ID_COUNT;
        constexpr uintptr_t POS_CURRENT_TASK  = ck3::globals::COUNCIL_POS_CURRENT_TASK;
        uintptr_t council = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::TITLE_REALM_DATA);
        if (council_out) *council_out = council;
        uintptr_t posdb = safe_read_offset<uintptr_t>(ck3::globals::COUNCIL_POSITION_DB);
        if (!council || !is_mapped(council) || !posdb || !is_mapped(posdb)) return 0;
        uintptr_t arr  = safe_read<uintptr_t>(council + COUNCIL_POS_ARRAY);
        uint32_t  cnt  = safe_read<uint32_t>(council + COUNCIL_POS_COUNT);
        uintptr_t pdb_arr = safe_read<uintptr_t>(posdb + ck3::hash_map::TABLE_PTR);
        uint32_t  pdb_cap = safe_read<uint32_t>(posdb + ck3::hash_map::CAPACITY);
        if (!arr || !is_mapped(arr) || !pdb_arr || cnt == 0 || cnt >= 64) return 0;
        for (uint32_t i = 0; i < cnt; i++) {
            uint32_t pid = safe_read<uint32_t>(arr + static_cast<uintptr_t>(i) * 4);
            uint32_t idx = pid & 0xffffff;
            if (idx >= pdb_cap) continue;
            uintptr_t entry = safe_read<uintptr_t>(pdb_arr + ck3::hash_map::ENTRY_HEADER_SIZE
                                                   + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE);
            if (!entry || !is_mapped(entry)) continue;
            if (safe_read<uint32_t>(entry + ck3::hash_map::ENTRY_KEY_REF) != pid) continue;
            uintptr_t cur_task = safe_read<uintptr_t>(entry + POS_CURRENT_TASK);
            if (!cur_task || !is_mapped(cur_task)) continue;
            if (safe_read<uintptr_t>(cur_task + TASKTYPE_POSREF) == postype_ref) return entry;
        }
        return 0;
    }

    // The province scope cache BUILD_TARGET_SCOPE({8, id}) indexes, read
    // directly (pure reads; ck3::province_cache). 0 when `pid` is not an entry.
    uintptr_t province_cache_entry(uint32_t pid, int32_t* count_out) {
        if (count_out) *count_out = 0;
        const uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::GAME_STATE_ROOT);
        if (!gs || !is_mapped(gs)) return 0;
        const uintptr_t mgr = safe_read<uintptr_t>(gs + ck3::province_cache::PROVINCE_MANAGER);
        if (!mgr || !is_mapped(mgr)) return 0;
        const uintptr_t cache = mgr + ck3::province_cache::PROVINCE_CACHE;
        const int32_t n = safe_read<int32_t>(cache + ck3::county::PROVINCE_COUNT);
        if (n <= 0 || n > 1000000) return 0;
        if (count_out) *count_out = n;
        if (pid == 0 || pid >= static_cast<uint32_t>(n)) return 0;
        const uintptr_t arr = safe_read<uintptr_t>(cache + ck3::county::PROVINCE_ARRAY);
        if (!arr || !is_mapped(arr)) return 0;
        const uintptr_t prov = safe_read<uintptr_t>(arr + static_cast<uintptr_t>(pid) * 8);
        return (prov && is_mapped(prov)) ? prov : 0;
    }

    // The round trip of one barony of `county` (council_task_target.h). 0 unless verified.
    uint32_t verified_barony_province(uint32_t county_tid, uint32_t barony_id) {
        namespace ctt = bridge::council_task_target;
        const uintptr_t barony = lookup_title_obj(barony_id);
        if (!barony) return 0;
        ctt::ProvinceRoundTrip t;
        t.county_id = county_tid;
        t.barony_id = barony_id;
        t.province = safe_read<uintptr_t>(barony + ck3::title_obj::PROVINCE_PTR);
        if (!t.province || !is_mapped(t.province)) return 0;
        t.province_id = safe_read<uint32_t>(t.province + ck3::province::ID);
        t.cache_entry = province_cache_entry(t.province_id, &t.cache_count);
        t.province_barony = safe_read<uint32_t>(t.province + ck3::province::BARONY_TITLE_ID);
        t.barony_parent = safe_read<uint32_t>(barony + ck3::title_obj::DE_JURE_PARENT);
        return ctt::county_province_verified(t) ? t.province_id : 0;
    }
}

// Per action_dispatch_internal.h: county title -> target province.
uint32_t council_county_province(uint32_t county_title_id, const char** why) {
    if (why) *why = nullptr;
    const uintptr_t county = lookup_title_obj(county_title_id);
    if (!county || get_title_tier(county) != 2) {
        if (why) *why = "not_a_county";
        return 0;
    }
    // The capital barony first: the game stores the capital's province (dump 1097:
    // 1,391 of 1,395 county-task targets), then each de jure barony in order.
    const uint32_t capital = safe_read<uint32_t>(county + ck3::title_obj::COUNTY_CAPITAL_BARONY);
    if (uint32_t pid = verified_barony_province(county_title_id, capital)) return pid;
    const int32_t n = safe_read<int32_t>(county + ck3::title_obj::SUB_TITLE_COUNT);
    const uintptr_t subs = safe_read<uintptr_t>(county + ck3::title_obj::SUB_TITLE_ARRAY);
    if (subs && is_mapped(subs) && n > 0 && n < 64) {
        for (int32_t i = 0; i < n; i++) {
            const uint32_t b = safe_read<uint32_t>(subs + static_cast<uintptr_t>(i) * 4);
            if (uint32_t pid = verified_barony_province(county_title_id, b)) return pid;
        }
    }
    if (why) *why = "no_province";
    return 0;
}

uint32_t council_province_county(uint32_t province_id) {
    const uintptr_t prov = province_cache_entry(province_id, nullptr);
    if (!prov) return 0;
    const uint32_t barony_id = safe_read<uint32_t>(prov + ck3::province::BARONY_TITLE_ID);
    const uintptr_t barony = lookup_title_obj(barony_id);
    if (!barony || safe_read<uintptr_t>(barony + ck3::title_obj::PROVINCE_PTR) != prov) return 0;
    const uint32_t county_id = safe_read<uint32_t>(barony + ck3::title_obj::DE_JURE_PARENT);
    const uintptr_t county = lookup_title_obj(county_id);
    return (county && get_title_tier(county) == 2) ? (county_id & 0xFFFFFF) : 0;
}

bool do_set_council_task(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_council_task", response_out);   // A fault after the commit marks the reply degraded
    const char* task_name = json_get_string(params_json, "task");
    if (!task_name || !task_name[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"set_council_task","reason":"missing_task"})";
        return false;
    }
    std::string want(task_name);
    int target_title_id = json_get_int(params_json, "target_title_id");
    int target_character_id = json_get_int(params_json, "target_character_id");

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_council_task", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("set_council_task", why);
        return false;
    }

    // --- Resolve task-type object by linear name scan (pure reads) ---
    ADLOG("set_council_task: ENTER task='%s' actor=%p title=%d\n", want.c_str(), actor, target_title_id);
    // Every type, with its clone template and its seat, so the task
    // can be resolved to the family member on the asked seat
    // (council_task_family.h: task_fabricate_claim is the chaplain's;
    // task_fabricate_claim_minister_of_rites, its clone, is minister_justice's).
    const char* seat_arg = json_get_string(params_json, "seat");
    const std::string want_seat = seat_arg ? std::string(seat_arg) : std::string();
    const char* rows_why = nullptr;
    const std::vector<bridge::council_task_family::Row> task_rows = read_council_task_rows(&rows_why);
    if (rows_why) {
        if (response_out) *response_out = std::string(R"({"success":false,"action":"set_council_task","reason":")") + rows_why + "\"}";
        return false;
    }
    const bridge::council_task_family::Pick task_pick =
        bridge::council_task_family::resolve(task_rows, want, want_seat);
    uintptr_t tasktype = task_pick.asked ? task_pick.asked->obj : 0;
    ADLOG("set_council_task: scan done, tasktype=%" PRIxPTR " family=%zu\n", (uintptr_t)tasktype,
          task_pick.family.size());
    if (!tasktype) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_council_task");
            r.key("reason"); r.value_string("task_not_found");
            r.key("attempted"); r.value_string(want.c_str(), want.size());
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    auto build_scope = reinterpret_cast<void*(*)(void*)>(
        bridge::game_fn(ck3::funcs::BUILD_TARGET_SCOPE));

    uintptr_t postype_ref = safe_read<uintptr_t>(tasktype + TASKTYPE_POSREF);

    // NAME THE SEAT, AND REFUSE ONE THAT CANNOT TAKE THE TASK.
    // A council task belongs to exactly one position type (tasktype+0x30, the
    // same key query_council prints as position_key). The handler always
    // resolved the seat from the task and never read a `seat` argument, so a
    // caller asking for the chancellor to fabricate a claim got the court
    // chaplain (task_fabricate_claim is a chaplain task: dump
    // the 867 start dump, tasktype+0x30 -> councillor_court_chaplain)
    // with nothing in the reply saying so, and its retry read
    // no_change_already_set. Now: the reply names the seat it used, and an
    // explicit `seat` that is not the task's seat is refused up front.
    //
    // A seat that is not the asked task's own picks the family
    // member on that seat (a clone the engine defines for it), and the reply
    // names the task used (`task_used`) beside the one asked (`requested`).
    // Only a seat no family member sits on is refused, with the family's seats.
    std::string task_seat = task_pick.asked->seat;
    std::string task_used = want;
    if (task_pick.chosen && task_pick.chosen != task_pick.asked) {
        tasktype = task_pick.chosen->obj;
        task_used = task_pick.chosen->name;
        task_seat = task_pick.chosen->seat;
        postype_ref = safe_read<uintptr_t>(tasktype + TASKTYPE_POSREF);
        ADLOG("set_council_task: seat '%s' resolves '%s' to its clone '%s'\n",
              want_seat.c_str(), want.c_str(), task_used.c_str());
    }
    {
        if (!task_pick.chosen && !task_seat.empty()) {
            ADLOG("set_council_task: REFUSE seat '%s' cannot take '%s' (task seat %s)\n",
                  want_seat.c_str(), want.c_str(), task_seat.c_str());
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_council_task");
                r.key("requested"); r.value_string(want.c_str(), want.size());
                r.key("reason"); r.value_string("seat_cannot_take_task");
                r.key("requested_seat"); r.value_string(want_seat.c_str(), want_seat.size());
                r.key("task_seat"); r.value_string(task_seat.c_str(), task_seat.size());
                // Every seat that has this task (the template's and its clones').
                std::string seats_list;
                r.key("task_seats"); r.begin_array();
                for (const auto* fm : task_pick.family) {
                    r.value_string(fm->seat.c_str(), fm->seat.size());
                    seats_list += (seats_list.empty() ? "" : ", ") + fm->seat;
                }
                r.end_array();
                r.key("applied"); r.value_bool(false);
                std::string w = "'" + want + "' is a task of " + seats_list + " only; the game "
                                "assigns it only to those seats. Omit `seat` (the task picks its seat) "
                                "or pick a task of the seat you want (inspect(subject='council') lists "
                                "seats and their current tasks).";
                r.key("warning"); r.value_string(w.c_str(), w.size());
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    // Target-required tasks (task_fabricate_claim, task_conversion,
    // task_integrate_title, …) carry a non-zero target-mode discriminator at
    // tasktype+0x38 (0 = no target; 1 = single-target eval-predicate path, the
    // fabricate-claim case; 2 = title target). The engine's CanAssign runs the
    // TARGET validate (FUN_05cb80e0) BEFORE the councillor check and returns false
    // with NO error string when the target is missing/ineligible — which surfaced
    // to the agent as an opaque `assignable:false` with no reason. Detect the
    // missing-target case up front and return a clear, actionable verdict instead
    // of letting Validate silently fail. (RE: re_council_fabricate_claim_118.md)
    int32_t target_disc = safe_read<int32_t>(tasktype + ck3::funcs::TASKTYPE_TARGET_DISC);
    bool task_needs_target = (target_disc != 0);
    // A court task (2) is set on another ruler's court. Of these the search for secrets alone: its two questions about who runs
    // the ruler are answered as for a player (played_places.h), here and at each later check of the game's own.
    uint32_t court_of = 0;                                  // his whole id
    if (target_disc == 2) {
        const char* no = task_pick.asked->name.rfind("task_find_secrets", 0) == 0
                             ? spy_places_refusal(seat_ruler(char_get_id(actor))) : "council_court_task_closed";
        if (!no && target_character_id <= 0) no = "target_character_required";
        if (!no) {
            void* him = lookup_character(static_cast<uint32_t>(target_character_id));
            if (!him || is_sentinel(him)) no = "target_not_found";
            else court_of = engine_char_id(char_get_id(him));
        }
        if (no) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_council_task");
                r.key("requested"); r.value_string(want.c_str(), want.size());
                r.key("applied"); r.value_bool(false);
                r.key("reason"); r.value_string(no);
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }
    if (task_needs_target && target_title_id <= 0 && !court_of) {
        ADLOG("set_council_task: task '%s' requires a target title (disc=%d) but none supplied\n",
              want.c_str(), (int)target_disc);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_council_task");
            r.key("requested"); r.value_string(want.c_str(), want.size());
            r.key("assignable"); r.value_bool(false);
            r.key("reason"); r.value_string("target_required");
            r.key("warning"); r.value_string(
                "This council task targets a title (e.g. the county to fabricate a "
                "claim on) and needs target_title_id. Enumerate eligible targets with "
                "discover(what='fabricate_targets', actor_id=<this ruler>) and pass an "
                "assignable:true title_id as target_title_id.");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // Per re_fabricate_claim.md §2: a county task's target scope is a PROVINCE
    // (BUILD_TARGET_SCOPE type 8). The county named by target_title_id is passed as one
    // of its own provinces, checked by the round trip; the title id passed as the
    // province id would set the task on an unrelated county.
    uint32_t target_province_id = 0;
    if (target_disc == 1 && target_title_id > 0) {
        const char* why = nullptr;
        target_province_id = council_county_province(static_cast<uint32_t>(target_title_id), &why);
        if (!target_province_id) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_council_task");
                r.key("requested"); r.value_string(want.c_str(), want.size());
                r.key("reason"); r.value_string(why ? why : "no_province");
                r.key("target_title_id"); r.value_int(target_title_id);
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    // --- Resolve the ruler's position instance by walking the council (pure reads) ---
    // find_council_position (above; shared with the script path's pin read-back).
    uintptr_t council = 0;
    const uintptr_t position = find_council_position(actor, postype_ref, &council);
    ADLOG("set_council_task: council=%" PRIxPTR " posref=%" PRIxPTR " position=%" PRIxPTR "\n",
          (uintptr_t)council, (uintptr_t)postype_ref, (uintptr_t)position);
    if (!position) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_council_task");
            r.key("reason"); r.value_string("no_matching_position");
            r.key("requested"); r.value_string(want.c_str(), want.size());
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // Everything that calls game code goes under the crash net + RNG scope.
    // Arm the fake RNG scope BEFORE sigsetjmp so the crash branch can restore it —
    // otherwise a SIGSEGV mid-call leaves RandomScopeManager pointing at our global
    // fake scope and the game thread wedges.
    uint64_t saved_rng = 0;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_council_task", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_council_task");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"set_council_task","reason":"assign_crashed"})";
        return false;
    }

    // Prior task (before applying), for reporting.
    std::string prior;
    {
        uintptr_t cur = safe_read<uintptr_t>(position + ck3::globals::COUNCIL_POS_CURRENT_TASK);
        if (cur && is_mapped(cur)) prior = ad_read_std_string(cur + CTT_NAME);
    }
    // The ruler whose court the seat's task is on, 0 when it is on none
    auto court_now = [&]() -> uint32_t {
        return safe_read<uint16_t>(position + ck3::globals::COUNCIL_POS_TASK_TARGET_TAG) == 4
                   ? safe_read<uint32_t>(position + ck3::globals::COUNCIL_POS_TASK_TARGET_ID) : 0;
    };
    const uint32_t prior_court = court_now();
    // The province the seat's task is aimed at, 0 when at none: the same task moved to another county is a change.
    auto province_now = [&]() -> uint32_t {
        return safe_read<uint16_t>(position + ck3::globals::COUNCIL_POS_TASK_TARGET_TAG) == kScopeProvince
                   ? safe_read<uint32_t>(position + ck3::globals::COUNCIL_POS_TASK_TARGET_ID) : 0;
    };
    const uint32_t prior_province = province_now();

    // --- Build the target scope (type 8 = PROVINCE) ---
    uint8_t scope_in[16];
    memset(scope_in, 0, sizeof(scope_in));
    void* target_scope = nullptr;
    if (target_title_id > 0) {
        *reinterpret_cast<int16_t*>(scope_in) = kScopeProvince;
        // A county task gets the county's verified province; any other target kind keeps
        // the id it was given (court tasks: not reached by this path's callers).
        *reinterpret_cast<uint32_t*>(scope_in + 8) =
            target_province_id ? target_province_id : static_cast<uint32_t>(target_title_id);
        target_scope = build_scope(scope_in);
    } else {
        target_scope = reinterpret_cast<void*>(safe_read_offset<uintptr_t>(ck3::globals::NO_TARGET_SCOPE));
    }

    // ── VALIDATE then STORE (20260614) — native council-task apply, NOT queued ──
    // 1. FUN_05c83430 = the command's vtable Validate (CanAssign): runs the target
    //    oracle PLUS the councillor-side requirement check (FUN_05c85b40 →
    //    FUN_067e3040) and returns bool + the game's localized rejection reason.
    // 2. If assignable, FUN_05cc8660(mgr/*ignored*/, pos_id, scope, tasktype) is the
    //    command-Execute store path (secondary vtable slot FUN_05c83400 → this) →
    //    FUN_05cc9970(position, scope, tasktype) which WRITES *(position+0x18)=
    //    tasktype (the field query_council reads) + the scope/target into
    //    position+0x38.., then finalizes. NOT player-gated, NOT queued → applies
    //    synchronously for an AI ruler. (Supersedes the gate-byte queue dispatch,
    //    which only executed in the null-observer player context.)
    // Command field buffer (no vtable needed): +0x20 pos id, +0x28 tasktype,
    //   +0x30.. scope-prep(buf, ctxB, ctxA, target_scope).
    auto scope_prep = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, void*)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_SCOPE_PREP));
    auto cmd_validate = reinterpret_cast<char(*)(void*, void*)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_CMD_IS_VALID));
#ifdef CK3_TARGET_1_21_2   // takes the position itself: the look-up by id moved to the callers
    using TaskStoreSeat = uintptr_t;
#else
    using TaskStoreSeat = uint32_t;
#endif
    auto task_store = reinterpret_cast<void(*)(void*, TaskStoreSeat, void*, void*)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_STORE));

    uint32_t ctx_a = safe_read<uint32_t>(position + ck3::funcs::COUNCIL_POS_CTX_A);  // councillor char id
    uint32_t ctx_b = safe_read<uint32_t>(position + ck3::funcs::COUNCIL_POS_CTX_B);  // ruler char id
    uint32_t pos_id = safe_read<uint32_t>(position + ck3::globals::COUNCIL_POS_KEY);

    // Death-guard (SAFE, pure-read): a task stored on a DEAD or EMPTY
    // councillor seat is inert — no councillor executes it, so it produces no
    // progress (the same silent-stall class as the seat_vacant case). ctx_a is
    // the seated councillor char-id. Resolve it and reject up front if the seat
    // is empty (sentinel) or the councillor is dead. DEATH_DATE (0x1c8) is a ptr
    // that is null while alive, non-null once dead — same test the suppress hook
    // uses (council_suppress_hook.cpp:110-113).
    {
        void* cc = (ctx_a && (ctx_a & 0xFFFFFF) != 0xFFFFFF)
                   ? lookup_character(ctx_a) : nullptr;
        bool cc_dead = false;
        if (!cc || is_sentinel(cc)) {
            cc_dead = true;  // empty/recycled seat — no councillor seated
        } else {
            uintptr_t dd = safe_read<uintptr_t>(
                reinterpret_cast<uintptr_t>(cc) + ck3::character::DEATH_DATE);
            cc_dead = (dd != 0);
        }
        if (cc_dead) {
            if (rng_armed) restore_fake_random_scope(saved_rng);
            g_in_protected_region = false;
            watchdog_disarm();
            ADLOG("set_council_task: REJECT — councillor seat dead/empty (ctx_a=%u)\n", ctx_a);
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_council_task");
                r.key("requested"); r.value_string(want.c_str(), want.size());
                r.key("assignable"); r.value_bool(false);
                r.key("applied"); r.value_bool(false);
                r.key("reason"); r.value_string("councillor_dead");
                r.key("seat_vacant"); r.value_bool(true);
                r.key("warning"); r.value_string(
                    "The seat's councillor is DEAD or the seat is EMPTY — this task "
                    "would be inert (no councillor to execute it, no progress). Wait for "
                    "the AI (Council subsystem) to fill it, then re-assign the task.");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    uint8_t cmd[0x50];
    memset(cmd, 0, sizeof(cmd));
    *reinterpret_cast<uint32_t*>(cmd + 0x20) = pos_id;
    *reinterpret_cast<uintptr_t*>(cmd + 0x28) = tasktype;
    if (court_of)
        reinterpret_cast<void(*)(void*, uint32_t, uint32_t, uint32_t)>(
            bridge::game_fn(ck3::funcs::COUNCIL_TASK_SCOPE_PREP_CHAR))(cmd + 0x30, ctx_b, ctx_a, court_of);
    else
        scope_prep(cmd + 0x30, ctx_b, ctx_a, target_scope);   // out[0]=ctxA councillor, out[1]=ctxB ruler

    bridge::EngineString words;   // the game's words when it says no

    ADLOG("set_council_task: cmd Validate (pos=%u ctxA=%u ctxB=%u target=%p)...\n",
          pos_id, ctx_a, ctx_b, target_scope);
    char assignable = cmd_validate(cmd, words.engine_out());
    ADLOG("set_council_task: Validate=%d; %s\n", (int)assignable, assignable ? "storing" : "skip store");

    const std::string reject = words.engine_words(512);

    // Only store when the game says it's assignable (else we'd set an invalid task).
    if (assignable) {
#ifdef CK3_TARGET_1_21_2
        const TaskStoreSeat seat = position;
#else
        const TaskStoreSeat seat = pos_id;
#endif
        task_store(nullptr, seat, cmd + 0x30, reinterpret_cast<void*>(tasktype));
        ADLOG("set_council_task: store returned\n");
    }

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    // Read back the current task (position+0x18) — the store writes it synchronously.
    std::string current_task;
    {
        uintptr_t cur = safe_read<uintptr_t>(position + ck3::globals::COUNCIL_POS_CURRENT_TASK);
        if (cur && is_mapped(cur)) current_task = ad_read_std_string(cur + CTT_NAME);
    }

    // A1/A9 (20260621): make `applied` HONEST. The in-memory read-back
    // (current_task == want) is true even when the call did nothing: a NO-OP
    // (the seat already held `want`, prior == want) reads back want though
    // nothing changed this call.
    // `applied` is "the write landed" (read back and changed), in either
    // clock state. The task's PROGRESS is the game's days (the per-ruler council
    // routine and task-progress machinery run on the daily tick) and is read back
    // later; the old was_paused / paused_not_confirmed reported that as a failed
    // apply, which is gone with the bridge's paused refusals.
    // The type written is `task_used` (the seat's clone when one was
    // picked), so the read-back compares with that, not with the asked name.
    bool readback_ok = (current_task == task_used) && (!court_of || court_now() == court_of) &&
                       (!target_province_id || province_now() == target_province_id);
    const bool same = prior == task_used && (!court_of || prior_court == court_of) &&
                      (!target_province_id || prior_province == target_province_id);
    bool changed   = readback_ok && !same;
    bool unchanged = readback_ok && same;
    bool applied = changed;

    // Pin THIS seat against the native per-seat task selection
    // (FUN_04dc9fc0), which can switch the task on the ruler's next bucket-3 pass.
    // Armed on the read-back (a re-set of the same task pins too), only for a
    // controlled character; the other seats keep their AI. council_pin.h.
    const char* ai_pin = council_pin_arm(char_get_id(actor) & 0xFFFFFF, pos_id,
                                         true, readback_ok);

    // Honest reason + success. success is true only when we changed the task. A
    // redundant call (already set) reports false with a reason so the agent does
    // not treat it as a fresh apply.
    const char* reason = nullptr;
    bool success = applied;
    if (!assignable) {
        // Genuine reject. The councillor-side check (FUN_05c85b40) writes a
        // localized reject_reason, but the EARLIER target validate (FUN_05cb80e0)
        // returns false with NO string — so for target-required tasks an empty
        // reject means "the game's target oracle rejected this title/target".
        // Surface that explicitly so the agent stops seeing a bare
        // assignable:false: pick a different (assignable) target, or — for a
        // tribal/administrative realm or wrong county — accept that fabrication is
        // not available there. (Feudal/clan realm + an assignable county is the
        // path; discover(what='fabricate_targets') lists the ones that pass.)
        success = false;
        if (reject.empty()) {
            reason = task_needs_target
                ? "target_rejected"   // FUN_05cb80e0 culled this target (ineligible county / government can't fabricate)
                : "not_assignable";   // councillor/realm cannot take this task
        }
    } else if (unchanged) {
        reason = "no_change_already_set"; // redundant; seat already held `want`
        success = false;
    }

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(success);
        r.key("action"); r.value_string("set_council_task");
        r.key("requested"); r.value_string(want.c_str(), want.size());
        // The type actually evaluated/assigned (a seat's clone of `requested`).
        r.key("task_used"); r.value_string(task_used.c_str(), task_used.size());
        r.key("assignable"); r.value_bool(assignable != 0);   // game's real CanAssign verdict
        r.key("applied"); r.value_bool(applied);              // the write landed (read-back && changed)
        r.key("unchanged"); r.value_bool(unchanged);
        if (reason) { r.key("reason"); r.value_string(reason); }
        if (!current_task.empty()) { r.key("current_task"); r.value_string(current_task.c_str(), current_task.size()); }
        if (!prior.empty()) { r.key("prior_task"); r.value_string(prior.c_str(), prior.size()); }
        if (!reject.empty()) { r.key("reject_reason"); r.value_string(reject.c_str(), reject.size()); }
        if (target_title_id > 0) { r.key("target_title_id"); r.value_int(target_title_id); }
        if (target_province_id) { r.key("target_province_id"); r.value_uint(target_province_id); }
        if (court_of) { r.key("target_character_id"); r.value_uint(court_of & 0xFFFFFF); }
        // The seat this task was applied to (or tried).
        if (!task_seat.empty()) { r.key("seat"); r.value_string(task_seat.c_str(), task_seat.size()); }
        r.key("position_id"); r.value_uint(pos_id & 0xFFFFFF);
        r.key("ai_pin"); r.value_string(ai_pin);
        if (ctx_a && (ctx_a & 0xFFFFFF) != 0xFFFFFF) {
            r.key("councillor_id"); r.value_uint(ctx_a & 0xFFFFFF);
            void* cc = lookup_character(ctx_a);
            if (cc && !is_sentinel(cc)) {
                std::string cn = ad_read_char_name(reinterpret_cast<uintptr_t>(cc));
                if (!cn.empty()) { r.key("councillor_name"); r.value_string(cn.c_str(), cn.size()); }
            }
        }
        // Vacant-seat warning: ctx_a is the seated councillor id. A task stored on
        // an EMPTY seat is inert — no councillor executes it, so it produces no
        // progress (the silent-stall the agent kept hitting). Tell the agent.
        bool seat_vacant = (ctx_a == 0 || (ctx_a & 0xFFFFFF) == 0xFFFFFF);   // an empty seat holds 0xFFFFFFFF
        r.key("seat_vacant"); r.value_bool(seat_vacant);
        if (seat_vacant) {
            r.key("warning"); r.value_string(
                "Seat is VACANT — this task has no councillor to execute it and will "
                "produce no progress. Wait for the AI (Council subsystem) to "
                "fill it, then re-assign the task.");
        }
        r.end_object();
        *response_out = r.take();
    }
    return applied;
}

// ===========================================================================
// do_query_fabricate_targets — enumerate the counties that are ELIGIBLE targets
// for a given AI ruler's targeted council task (default task_fabricate_claim),
// so the agent can pick a real target instead of guessing. READ-ONLY: builds a
// temporary eval scope per candidate and runs the task's data-driven validity
// triggers; no command is dispatched, no game state mutates.
//
// RESOLVED 20260613 (re_council_task_targets_20260613 + pyghidra DC). The engine's
// own validity path is CHANGE_COUNCIL_TASK→FUN_03ff3930 for disc-1 (single-target)
// tasks:
//     uVar3 = *(u32*)(position + COUNCIL_POS_CTX_B);          // FUN_05cc86b0
//     COUNCIL_TASK_SCOPE_PREP(scope_buf, uVar3,
//                             *(u32*)(position + COUNCIL_POS_CTX_A), target_scope);
//     valid = COUNCIL_TASK_TARGET_VALIDATE(tasktype, scope_buf, 0);   // 1 = eligible
// target_scope = BUILD_TARGET_SCOPE(&{i16 8; u32 PROVINCE id}) returns the existing
// province scope (no allocation) — so iterating thousands of counties is leak-free.
// Type 8 is a PROVINCE; each county goes in as its own verified province
// (council_county_province). At first the county TITLE id went in as the
// province id, so every verdict was about another county. Game calls advance RNG → wrapped in arm_fake_random_scope, watchdog
// + sigsetjmp net (identical safety domain to do_set_council_task). A game-thread
// read (snapshot.cpp is_game_thread_read): drained on the game thread on a tick,
// because served inline while paused it tripped the scope latch.
//
// ===========================================================================
bool do_query_fabricate_targets(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("query_fabricate_targets", response_out);   // A game-thread read; a fault marks the reply degraded
    const char* task_name = json_get_string(params_json, "task");
    std::string want = (task_name && task_name[0]) ? std::string(task_name)
                                                    : std::string("task_fabricate_claim");
    int max_results = json_get_int(params_json, "max_results");
    if (max_results <= 0 || max_results > 200) max_results = 40;
    // The old loop stopped at the first `max_results` ELIGIBLE
    // counties in raw title-DB index order, so the truly ASSIGNABLE (range-
    // respecting, i.e. nearby) targets were truncated off behind far counties
    // that merely pass the oracle. Now scan the whole county DB (bounded by a
    // validate-call budget — this runs PAUSED so a longer scan is safe),
    // collect eligible hits then sort assignable-first. Assignable hits are
    // stored unconditionally (never subject to the storage cap); the cap only
    // bounds the non-assignable oracle-only rows so the payload stays bounded.
    int scan_budget = json_get_int(params_json, "scan_budget");
    if (scan_budget <= 0 || scan_budget > 200000) scan_budget = 50000;
    constexpr size_t HIT_STORAGE_CAP = 512;
    // when true, return ONLY de-jure-of-actor targets
    // (relevance 0) — the natural reconquest/consolidation frontier.
    bool de_jure_only = json_get_bool(params_json, "de_jure_only", false);
    // war_validity_discovery: by default targets[] is the ACTIONABLE
    // (apply-would-stick) set — drop oracle-only / non-assignable rows so a
    // naive consumer that keys on list-membership does not pick a county
    // set_council_task won't apply. Pass assignable_only=false to also see the
    // oracle-only diagnostic rows.
    bool assignable_only = json_get_bool(params_json, "assignable_only", true);
    // `title_id` judges that one county only and answers `verdict` for it
    // (eligible and assignable, false included), so one county's game check is one read.
    const int only_tid_arg = json_get_int(params_json, "title_id");
    const uint32_t only_tid = only_tid_arg > 0 ? (static_cast<uint32_t>(only_tid_arg) & 0xFFFFFF) : 0;
    struct OneVerdict { bool seen = false; const char* skipped = nullptr; uint32_t holder = 0;
                        uint32_t province_id = 0; bool eligible = false; bool assignable = false; };
    OneVerdict one;

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "query_fabricate_targets", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("query_fabricate_targets", why);
        return false;
    }

    // --- Resolve task-type object by name scan (pure reads; mirrors setter) ---
    // An optional `seat` resolves the task to that seat's clone
    // (council_task_family.h), as set_council_task does, so the targets are
    // evaluated on the type the seat would be given.
    const char* fseat = json_get_string(params_json, "seat");
    const std::string fab_seat = fseat ? std::string(fseat) : std::string();
    const char* rows_why = nullptr;
    const std::vector<bridge::council_task_family::Row> fab_rows = read_council_task_rows(&rows_why);
    if (rows_why) {
        if (response_out) *response_out = std::string(R"({"success":false,"action":"query_fabricate_targets","reason":")") + rows_why + "\"}";
        return false;
    }
    const bridge::council_task_family::Pick fab_pick =
        bridge::council_task_family::resolve(fab_rows, want, fab_seat);
    uintptr_t tasktype = fab_pick.chosen ? fab_pick.chosen->obj : 0;
    if (fab_pick.asked && !fab_pick.chosen) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("query_fabricate_targets");
            r.key("reason"); r.value_string("seat_cannot_take_task");
            r.key("requested"); r.value_string(want.c_str(), want.size());
            r.key("requested_seat"); r.value_string(fab_seat.c_str(), fab_seat.size());
            r.key("task_seats"); r.begin_array();
            for (const auto* fm : fab_pick.family) r.value_string(fm->seat.c_str(), fm->seat.size());
            r.end_array();
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    if (!tasktype) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("query_fabricate_targets");
            r.key("reason"); r.value_string("task_not_found");
            r.key("attempted"); r.value_string(want.c_str(), want.size());
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // --- Resolve the ruler's matching council position instance (council walk) ---
    uintptr_t postype_ref = safe_read<uintptr_t>(tasktype + TASKTYPE_POSREF);
    const uintptr_t position = find_council_position(actor, postype_ref, nullptr);
    if (!position) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("query_fabricate_targets");
            r.key("reason"); r.value_string("no_matching_position");
            r.key("requested"); r.value_string(want.c_str(), want.size());
            // the seat evaluated and every seat the
            // task family has, so a ruler whose government seats the task
            // elsewhere (a ministry's minister_justice) is told which to pass.
            r.key("task_seat"); r.value_string(fab_pick.chosen->seat.c_str(), fab_pick.chosen->seat.size());
            r.key("task_seats"); r.begin_array();
            for (const auto* fm : fab_pick.family) r.value_string(fm->seat.c_str(), fm->seat.size());
            r.end_array();
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // Councillor context carried into the eval scope (see header recipe).
    uint32_t ctx_a = safe_read<uint32_t>(position + ck3::funcs::COUNCIL_POS_CTX_A);
    uint32_t ctx_b = safe_read<uint32_t>(position + ck3::funcs::COUNCIL_POS_CTX_B);
    uint32_t pos_id = safe_read<uint32_t>(position + ck3::globals::COUNCIL_POS_KEY);
    // war_validity_discovery: ctx_a (+0x38) is the SEATED councillor id; sentinel
    // 0/0xFFFFFF == the seat is VACANT. A vacant seat means set_council_task would
    // store an INERT task on an empty chair (lesson council-fabrication
    // silent stall). The sibling WRITE handler do_set_council_task already emits
    // this signal (action_handlers.cpp:1067); the READ surface omitted it. Mirror
    // it so the discovery surface stops lying about assignability.
    bool seat_vacant = (ctx_a == 0 || (ctx_a & 0xFFFFFF) == 0xFFFFFF);   // an empty seat holds 0xFFFFFFFF
    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);

    // compute the actor's DE-JURE region (the set of its
    // de-jure duchy + kingdom title IDs) so we can surface NEARBY / strategically
    // relevant targets first instead of the lowest-title-id (far English) counties
    // the old title_id sort surfaced. The de-jure-region walk: enumerate the
    // actor's held titles, and for each county/duchy walk DE_JURE_PARENT up to
    // its kingdom.
    // Pure reads (lookup_title_obj/get_title_tier carry their own is_mapped guards),
    // so this is safe outside the protected region.
    std::set<uint32_t> actor_de_jure_duchies;
    std::set<uint32_t> actor_de_jure_kingdoms;
    {
        uintptr_t tr = resolve_title_realm(reinterpret_cast<uintptr_t>(actor));
        if (tr) {
            uintptr_t title_arr = safe_read<uintptr_t>(tr + ck3::title_realm::TITLE_ARRAY_PTR);
            int32_t title_cnt = safe_read<int32_t>(tr + ck3::title_realm::TITLE_ARRAY_COUNT);
            if (title_cnt < 0 || title_cnt > 500) title_cnt = 0;
            if (title_arr && is_mapped(title_arr) && title_cnt > 0) {
                for (int32_t i = 0; i < title_cnt; i++) {
                    uint32_t tid = safe_read<uint32_t>(title_arr + i * 4);
                    if (tid == 0 || tid == 0xFFFFFFFF) continue;
                    uintptr_t tobj = lookup_title_obj(tid);
                    if (!tobj) continue;
                    int tier = get_title_tier(tobj);
                    if (tier == 2) {  // county → de-jure duchy → de-jure kingdom
                        uint32_t duchy_id = safe_read<uint32_t>(tobj + ck3::title_obj::DE_JURE_PARENT);
                        if (duchy_id && duchy_id != 0xFFFFFFFF) {
                            actor_de_jure_duchies.insert(duchy_id & 0xFFFFFF);
                            uintptr_t duchy_obj = lookup_title_obj(duchy_id);
                            if (duchy_obj) {
                                uint32_t kingdom_id = safe_read<uint32_t>(duchy_obj + ck3::title_obj::DE_JURE_PARENT);
                                if (kingdom_id && kingdom_id != 0xFFFFFFFF)
                                    actor_de_jure_kingdoms.insert(kingdom_id & 0xFFFFFF);
                            }
                        }
                    } else if (tier == 3) {  // duchy → de-jure kingdom
                        actor_de_jure_duchies.insert(tid & 0xFFFFFF);
                        uint32_t kingdom_id = safe_read<uint32_t>(tobj + ck3::title_obj::DE_JURE_PARENT);
                        if (kingdom_id && kingdom_id != 0xFFFFFFFF)
                            actor_de_jure_kingdoms.insert(kingdom_id & 0xFFFFFF);
                    } else if (tier == 4) {  // kingdom held directly
                        actor_de_jure_kingdoms.insert(tid & 0xFFFFFF);
                    }
                }
            }
        }
    }

    // relevance of a candidate county to the actor.
    //   0 = de-jure within the actor's own duchy/kingdom region (reconquest frontier)
    //   2 = everything else (fallback, ordered by title_id)
    // (Tier 1 = realm-adjacent is intentionally skipped — computing 4-way border
    // adjacency for ~848 counties per call is expensive/awkward, and de-jure
    // relevance alone fixes the King-of-Italy case: Italian counties surface first.)
    auto county_relevance = [&](uint32_t county_title_id) -> int {
        if (actor_de_jure_duchies.empty() && actor_de_jure_kingdoms.empty()) return 2;
        uintptr_t cobj = lookup_title_obj(county_title_id);
        if (!cobj) return 2;
        // Walk the de-jure liege chain: county → duchy → kingdom.
        uint32_t duchy_id = safe_read<uint32_t>(cobj + ck3::title_obj::DE_JURE_PARENT);
        if (duchy_id && duchy_id != 0xFFFFFFFF) {
            if (actor_de_jure_duchies.count(duchy_id & 0xFFFFFF)) return 0;
            uintptr_t dobj = lookup_title_obj(duchy_id);
            if (dobj) {
                uint32_t kingdom_id = safe_read<uint32_t>(dobj + ck3::title_obj::DE_JURE_PARENT);
                if (kingdom_id && kingdom_id != 0xFFFFFFFF
                    && actor_de_jure_kingdoms.count(kingdom_id & 0xFFFFFF))
                    return 0;
            }
        }
        return 2;
    };

    auto build_scope = reinterpret_cast<void*(*)(void*)>(
        bridge::game_fn(ck3::funcs::BUILD_TARGET_SCOPE));
    auto scope_prep = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, void*)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_SCOPE_PREP));
    auto validate = reinterpret_cast<char(*)(void*, void*, int64_t)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_TARGET_VALIDATE));
    // Full CanAssign (target oracle + councillor-side requirement check) — run only
    // on the ≤max_results oracle hits to annotate which are TRULY assignable (i.e.
    // set_council_task would apply + stick), not just target-eligible.
    auto cmd_validate = reinterpret_cast<char(*)(void*, void*)>(
        bridge::game_fn(ck3::funcs::COUNCIL_TASK_CMD_IS_VALID));

    // Title DB iteration bounds (county = tier 2).
    uintptr_t tdb = safe_read_offset<uintptr_t>(ck3::globals::TITLE_DB);
    uintptr_t ttable = tdb ? safe_read<uintptr_t>(tdb + ck3::title_db::ARRAY_PTR) : 0;
    uint32_t tcap = tdb ? safe_read<uint32_t>(tdb + ck3::title_db::ARRAY_COUNT) : 0;
    if (!ttable || !is_mapped(ttable) || tcap == 0 || tcap > 500000) {
        if (response_out) *response_out = R"({"success":false,"action":"query_fabricate_targets","reason":"title_db_unavailable"})";
        return false;
    }

    // Collect eligible counties under the crash net + RNG scope.
    struct Hit { uint32_t title_id; uint32_t holder_id; std::string name; bool assignable; int relevance;
                 uint32_t province_id; };
    std::vector<Hit> hits;
    size_t n_unassignable_stored = 0;  // Cap applies only to these
    uint32_t scanned = 0, considered = 0, total_eligible = 0, total_assignable = 0;
    uint32_t no_province = 0;          // Counties whose province did not verify (not judged)

    bridge::EngineString words;   // one for the whole scan (engine_string.h)
    // Arm RNG scope BEFORE sigsetjmp so the crash branch restores it (else a
    // SIGSEGV mid-scan leaves the game thread wedged).
    uint64_t saved_rng = 0;
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("query_fabricate_targets");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(12);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"query_fabricate_targets","reason":"validate_crashed"})";
        return false;
    }

    for (uint32_t i = 0; i < tcap && considered < static_cast<uint32_t>(scan_budget); i++) {
        uintptr_t entry = safe_read<uintptr_t>(ttable + ck3::title_db::ELEMENT_PTR_OFFSET
                                               + static_cast<uintptr_t>(i) * ck3::title_db::ELEMENT_STRIDE);
        if (!entry || !is_mapped(entry)) continue;
        uintptr_t type_ptr = safe_read<uintptr_t>(entry + ck3::title_obj::TITLE_TYPE_PTR);
        if (!type_ptr || !is_mapped(type_ptr)) continue;
        if (safe_read<int32_t>(type_ptr + ck3::title_obj::TITLE_TYPE_TIER) != 2) continue;  // county only
        scanned++;
        uint32_t title_id = safe_read<uint32_t>(entry + ck3::title_obj::TITLE_ID);
        if (title_id == 0 || title_id == 0xFFFFFFFF) continue;
        if (only_tid && (title_id & 0xFFFFFF) != only_tid) continue;
        uint32_t holder = safe_read<uint32_t>(entry + ck3::title_obj::HOLDER_CHAR_ID);
        if (only_tid) { one.seen = true; one.holder = holder & 0xFFFFFF; }
        // Skip unheld counties and counties the actor already holds (no claim to fab).
        if (holder == 0xFFFFFFFF) { if (only_tid) one.skipped = "unheld"; continue; }
        if ((holder & 0xFFFFFF) == (actor_id & 0xFFFFFF)) { if (only_tid) one.skipped = "held_by_actor"; continue; }
        // Per re_fabricate_claim.md §2: type 8 is a PROVINCE scope. The county is
        // judged through one of its provinces; the title id passed as the
        // province id would judge an unrelated county (c_leinster 508 -> province 508,
        // c_dorostorum; c_athlone 469 -> c_duklja).
        const uint32_t province_id = council_county_province(title_id, nullptr);
        if (!province_id) { no_province++; if (only_tid) one.skipped = "no_province"; continue; }
        if (only_tid) one.province_id = province_id;
        considered++;

        uint8_t scope_in[16];
        memset(scope_in, 0, sizeof(scope_in));
        *reinterpret_cast<int16_t*>(scope_in) = kScopeProvince;
        *reinterpret_cast<uint32_t*>(scope_in + 8) = province_id;
        void* target_scope = build_scope(scope_in);
        if (!target_scope) continue;

        uint8_t scope_buf[32];
        memset(scope_buf, 0, sizeof(scope_buf));
        scope_prep(scope_buf, ctx_b, ctx_a, target_scope);
        char ok = validate(reinterpret_cast<void*>(tasktype), scope_buf, 0);
        if (ok) {
            Hit h; h.title_id = title_id; h.holder_id = holder & 0xFFFFFF; h.assignable = false;
            h.province_id = province_id;
            // relevance key (0=de-jure-of-actor, 2=other).
            h.relevance = county_relevance(title_id);
            // The title's display name (a game std::string, read through the build's ABI)
            h.name = title_display_name(entry);
            // Full CanAssign verdict (target oracle PLUS councillor-side check): build
            // the command field buffer and call the Validate slot. assignable=true ⇒
            // set_council_task(task, target_title_id) would actually apply + stick.
            uint8_t vcmd[0x50];
            memset(vcmd, 0, sizeof(vcmd));
            *reinterpret_cast<uint32_t*>(vcmd + 0x20) = pos_id;
            *reinterpret_cast<uintptr_t*>(vcmd + 0x28) = tasktype;
            scope_prep(vcmd + 0x30, ctx_b, ctx_a, target_scope);
            words.empty_words();
            h.assignable = (cmd_validate(vcmd, words.engine_out()) != 0);
            total_eligible++;
            if (h.assignable) total_assignable++;
            if (only_tid) { one.eligible = true; one.assignable = h.assignable; }
            // ALWAYS store assignable hits — they are the
            // actionable, range-respecting targets and are inherently few
            // (bounded by total_assignable). The HIT_STORAGE_CAP applies ONLY
            // to the non-assignable (oracle-only, informational) rows so the
            // payload stays bounded. Previously a single capped push dropped
            // assignable hits that appeared late in DB-scan order, BEFORE the
            // assignable-first sort could promote them.
            if (h.assignable) {
                hits.push_back(std::move(h));
            } else if (n_unassignable_stored < HIT_STORAGE_CAP) {
                hits.push_back(std::move(h));
                n_unassignable_stored++;
            }
        }
    }
    bool scan_truncated = (considered >= static_cast<uint32_t>(scan_budget));

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    // optional de_jure_only filter — drop everything that
    // isn't in the actor's own de-jure region (relevance 0). The agent uses this
    // to get ONLY consolidation/reconquest targets.
    if (de_jure_only) {
        hits.erase(std::remove_if(hits.begin(), hits.end(),
                                  [](const Hit& h) { return h.relevance != 0; }),
                   hits.end());
    }

    // war_validity_discovery: make list-membership == actionability by default.
    // Mirrors the de_jure_only filter pattern. eligible_count/assignable_count
    // still report the FULL scan scope, so the agent sees the true scope.
    if (assignable_only) {
        hits.erase(std::remove_if(hits.begin(), hits.end(),
                                  [](const Hit& h) { return !h.assignable; }),
                   hits.end());
    }

    // Sort assignable-first (the actionable, range-respecting targets — these
    // are what was being truncated off behind far oracle-only hits), THEN by
    // relevance ascending (de-jure-of-actor counties before far foreign ones —
    // The old title_id-only sort surfaced the lowest-id =
    // far English counties for a King of Italy; relevance pulls Italian counties
    // to the front), then by title_id for stable ordering. Agent reads the front.
    std::stable_sort(hits.begin(), hits.end(), [](const Hit& a, const Hit& b) {
        if (a.assignable != b.assignable) return a.assignable;   // assignable first
        if (a.relevance != b.relevance) return a.relevance < b.relevance;  // de-jure first
        return a.title_id < b.title_id;
    });

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("query_fabricate_targets");
        r.key("task"); r.value_string(want.c_str(), want.size());
        // The type evaluated and its seat (a `seat` picks that seat's clone),
        // and every seat this task family has.
        r.key("task_used"); r.value_string(fab_pick.chosen->name.c_str(), fab_pick.chosen->name.size());
        r.key("task_seat"); r.value_string(fab_pick.chosen->seat.c_str(), fab_pick.chosen->seat.size());
        r.key("task_seats"); r.begin_array();
        for (const auto* fm : fab_pick.family) r.value_string(fm->seat.c_str(), fm->seat.size());
        r.end_array();
        r.key("actor_id"); r.value_uint(actor_id & 0xFFFFFF);
        r.key("counties_scanned"); r.value_uint(scanned);
        r.key("counties_considered"); r.value_uint(considered);
        // The contract of this reply: each county was judged through its own
        // province (council_county_province); a reader may key on this field to tell a
        // reply of this bridge from one of a bridge that judged province <title id>.
        r.key("target_scope"); r.value_string("county_province");
        r.key("counties_without_province"); r.value_uint(no_province);
        // Totals reflect the FULL scan (not just the returned slice), so the
        // agent knows the true scope. assignable_count is the actionable subset.
        r.key("eligible_count"); r.value_uint(total_eligible);
        r.key("assignable_count"); r.value_uint(total_assignable);  // FULL CanAssign (apply would stick)
        // war_validity_discovery: disclose seat occupancy. When the executor seat
        // is vacant, set_council_task stores an INERT task — no target is truly
        // actionable regardless of per-row assignable.
        r.key("seat_vacant"); r.value_bool(seat_vacant);
        if (seat_vacant) {
            r.key("seat_warning");
            r.value_string("executor council seat is VACANT — set_council_task would store an inert task; seat a councillor first");
        }
        r.key("assignable_only"); r.value_bool(assignable_only);
        // scan_truncated: the validate-call budget was exhausted before the whole
        // county DB was scanned, so more targets may exist beyond what we saw.
        r.key("scan_truncated"); r.value_bool(scan_truncated);
        if (only_tid) {
            // The one county asked for. eligible = the task's target check
            // (county_target filter, valid, potential) through the county's own province;
            // assignable = the full CanAssign (target + councillor). `skipped` names why
            // it was not judged; not_a_county when no county has that id.
            r.key("verdict"); r.begin_object();
            r.key("title_id"); r.value_uint(only_tid);
            if (!one.seen) {
                r.key("skipped"); r.value_string("not_a_county");
            } else if (one.skipped) {
                r.key("holder_id"); r.value_uint(one.holder);
                r.key("skipped"); r.value_string(one.skipped);
            } else {
                r.key("holder_id"); r.value_uint(one.holder);
                r.key("target_province_id"); r.value_uint(one.province_id);
                r.key("eligible"); r.value_bool(one.eligible);
                r.key("assignable"); r.value_bool(one.assignable);
            }
            r.end_object();
        }
        // returned: how many of the sorted (assignable-first) hits we emit.
        size_t emit_n = hits.size() < static_cast<size_t>(max_results) ? hits.size() : static_cast<size_t>(max_results);
        r.key("returned"); r.value_uint(static_cast<uint32_t>(emit_n));
        r.key("targets"); r.begin_array();
        for (size_t k = 0; k < emit_n; k++) {
            const auto& h = hits[k];
            r.begin_object();
            r.key("title_id"); r.value_uint(h.title_id);
            if (!h.name.empty()) { r.key("title_key"); r.value_string(h.name.c_str(), h.name.size()); }
            r.key("holder_id"); r.value_uint(h.holder_id);
            r.key("target_province_id"); r.value_uint(h.province_id);
            // target-eligible (oracle) is implied by presence; assignable adds the
            // councillor-side check — true ⇒ set_council_task will apply + stick.
            r.key("assignable"); r.value_bool(h.assignable);
            // relevance to the actor — de_jure=true means the
            // county is within the actor's own de-jure duchy/kingdom region (the
            // reconquest/consolidation frontier); these sort to the front.
            r.key("relevance"); r.value_uint(static_cast<uint32_t>(h.relevance));
            r.key("de_jure"); r.value_bool(h.relevance == 0);
            r.end_object();
        }
        r.end_array();
        r.end_object();
        *response_out = r.take();
    }
    return true;
}

// ===========================================================================
// Building construction: the player's path.
//
// The game builds a player's order with CAddConstructionCommand: the command's
// validity (ADD_CONSTRUCTION_VALIDITY, which writes its reasons into a string)
// and, when the order drains, its execute (ADD_CONSTRUCTION_EXECUTE): start the
// construction in the slot and pay the price. The bridge runs the same two with
// the actor named in the command, so a build is refused for the reasons the
// game gives a player, costs what it costs a player, and takes the building's
// construction days. Command fields (0x30 bytes, no vtable read by either):
// +0x20 the actor's full id, +0x24 the PROVINCE id, +0x28 the slot, +0x2c the
// building's index in BUILDING_TYPE_DB. re/offsets/ck3_offsets.h: funcs::ADD_CONSTRUCTION_*
// (the command) and building_slots (the construction's state).
// ===========================================================================
namespace {
    struct BuildTarget {
        void*     actor = nullptr;
        uint32_t  actor_full_id = 0;
        uintptr_t building = 0;
        int       bt_index = -1;
        uint32_t  barony_id = 0;
        uintptr_t province = 0;
        uint32_t  province_id = 0;
        int32_t   slot = -1;
        int32_t   category = -1;
        int32_t   days = 0;
#ifdef CK3_TARGET_1_21_2
        bridge::districts::Target to;   // the district and the place in it (holding_districts.h)
        bool      replace = false;
#endif
    };

    void build_refusal(std::string* out, const char* action, const char* reason,
                       const std::string& building, uint32_t loc) {
        if (!out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string(action);
        r.key("reason"); r.value_string(reason);
        if (!building.empty()) { r.key("building"); r.value_string(building.c_str(), building.size()); }
        if (loc) { r.key("location_id"); r.value_uint(loc); }
        r.end_object();
        *out = r.take();
    }

#ifdef CK3_TARGET_1_21_2
    // Where the order goes among the holding's districts: `slot` is the district's place, `to.inner` the place in it.
    bridge::districts::Target place_order(uintptr_t province, uintptr_t building, int32_t place, bool replace) {
        namespace dd = bridge::districts;
        const dd::GameReader r;
        const uint64_t holding = province + ck3::province::BUILDING_SLOT_DATA;
        return dd::target(r, dd::of_holding(r, dd::table(dd::DISTRICT_DB), dd::table(dd::BUILDING_DB), holding),
                          dd::construction(r, holding, dd::track_of(r.u32(building + dd::BT_KIND))), building, place, replace);
    }
#else
    // The building's slot, read from memory the way the validity reads it: an
    // upgrade goes where its previous level stands; a new building into the first
    // empty slot; a building of another category has no slot (-1).
    int32_t pick_slot(uintptr_t province, uintptr_t building, int32_t category) {
        if (category != 0) return -1;
        uintptr_t sc = province + ck3::province::BUILDING_SLOT_DATA;
        int32_t n = safe_read<int32_t>(sc + ck3::building_slots::SLOT_COUNT);
        uintptr_t arr = safe_read<uintptr_t>(sc + ck3::building_slots::SLOT_ARRAY);
        if (n <= 0 || n > 32 || !arr || !is_mapped(arr)) return -1;
        uintptr_t prev = safe_read<uintptr_t>(building + ck3::funcs::BUILDING_PREV_LEVEL_OFF);
        bool has_prev = prev && is_mapped(prev)
                        && !ad_read_std_string(prev + ck3::db_object::NAME_KEY).empty();
        int32_t empty = -1;
        for (int32_t s = 0; s < n; s++) {
            uintptr_t b = safe_read<uintptr_t>(arr + static_cast<uintptr_t>(s) * ck3::building_slots::SLOT_STRIDE);
            if (has_prev && b == prev) return s;
            bool named = b && is_mapped(b) && !ad_read_std_string(b + ck3::db_object::NAME_KEY).empty();
            if (b == building) return s;            // the validity says why (HAS_BUILDING_TYPE)
            if (!named && empty < 0) empty = s;
        }
        return has_prev ? -1 : empty;
    }
#endif

    bool resolve_build_target(const char* params_json, const char* action, const std::string& want,
                              BuildTarget& t, std::string* out) {
        // json_get_int answers -1 for an absent key: masked, that was the id
        // 0xFFFFFF and missing_location_id never fired (see
        // optional_id.h, tested by test_optional_id).
        t.barony_id = bridge::optional_id(json_get_int(params_json, "location_id"));
        if (want.empty()) { build_refusal(out, action, "missing_building", want, 0); return false; }
        if (!t.barony_id) { build_refusal(out, action, "missing_location_id", want, 0); return false; }
        t.actor = resolve_actor(params_json);
        if (const char* why = actor_refusal(t.actor)) {
            build_refusal(out, action, why, want, t.barony_id); return false;
        }
        t.actor_full_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(t.actor) + ck3::character::ID);

        uintptr_t db = safe_read_offset<uintptr_t>(ck3::globals::BUILDING_TYPE_DB);
        uintptr_t arr = db ? safe_read<uintptr_t>(db + ck3::game_db::ENTRIES_ARRAY) : 0;
        uint32_t count = db ? safe_read<uint32_t>(db + ck3::game_db::LIVE_COUNT) : 0;
        if (arr && is_mapped(arr) && count > 0 && count <= 5000) {
            for (uint32_t i = 0; i < count; i++) {
                uintptr_t e = safe_read<uintptr_t>(arr + static_cast<uintptr_t>(i) * 8);
                if (!e || !is_mapped(e)) continue;
                if (ad_read_std_string(e + ck3::db_object::NAME_KEY) == want) {
                    t.building = e;
                    t.bt_index = static_cast<int>(safe_read<uint32_t>(e + ck3::db_object::NAME_KEY - 8));   // == i; the number stands two words before the name
                    break;
                }
            }
        }
        if (!t.building) { build_refusal(out, action, "building_not_found", want, t.barony_id); return false; }
#ifdef CK3_TARGET_1_21_2
        t.category = safe_read<int32_t>(t.building + bridge::districts::BT_KIND);
#else
        t.category = safe_read<int32_t>(t.building + ck3::funcs::BUILDING_CATEGORY_OFF);
#endif
        t.days = safe_read<int32_t>(t.building + ck3::building_type::CONSTRUCTION_DAYS);

        // The barony title -> its province (LANDED_TITLE_DB, the query_county_details path)
        // -> the province id the command carries.
        uintptr_t tdb = safe_read_offset<uintptr_t>(ck3::globals::LANDED_TITLE_DB);
        uintptr_t table = tdb ? safe_read<uintptr_t>(tdb + ck3::title_db::ARRAY_PTR) : 0;
        uint32_t cap = tdb ? safe_read<uint32_t>(tdb + ck3::title_db::ARRAY_COUNT) : 0;
        if (table && is_mapped(table) && t.barony_id < cap) {
            uintptr_t barony = safe_read<uintptr_t>(table + ck3::title_db::ELEMENT_PTR_OFFSET
                                                    + static_cast<uintptr_t>(t.barony_id) * ck3::title_db::ELEMENT_STRIDE);
            if (barony && is_mapped(barony)
                && (safe_read<uint32_t>(barony + ck3::title_db::ID_VERIFY_OFFSET) & 0xFFFFFF) == t.barony_id) {
                t.province = safe_read<uintptr_t>(barony + ck3::title_obj::PROVINCE_PTR);
            }
        }
        uintptr_t tpl = (t.province && is_mapped(t.province))
                        ? safe_read<uintptr_t>(t.province + ck3::province::TEMPLATE_PTR) : 0;
        t.province_id = (tpl && is_mapped(tpl))
                        ? safe_read<uint32_t>(tpl + ck3::province_template::PROVINCE_ID) : 0;
        if (!t.province_id) { build_refusal(out, action, "invalid_location", want, t.barony_id); return false; }
#ifdef CK3_TARGET_1_21_2
        t.replace = json_get_bool(params_json, "replace");
        t.to = place_order(t.province, t.building, json_has_key(params_json, "slot") ? json_get_int(params_json, "slot") : -1, t.replace);
        t.slot = t.to.place;
#else
        if (json_has_key(params_json, "slot")) t.slot = json_get_int(params_json, "slot");
        else t.slot = pick_slot(t.province, t.building, t.category);
#endif
        return true;
    }

    constexpr size_t kConstructionCmdBytes = 0x50;
    void fill_construction_cmd(uint8_t* cmd /*kConstructionCmdBytes*/, const BuildTarget& t) {
        memset(cmd, 0, kConstructionCmdBytes);
        *reinterpret_cast<uint32_t*>(cmd + 0x20) = t.actor_full_id;
        *reinterpret_cast<uint32_t*>(cmd + 0x24) = t.province_id;
        *reinterpret_cast<int32_t*>(cmd + 0x28)  = t.slot;
#ifdef CK3_TARGET_1_21_2
        // +0x28 the district's place, +0x2c the place in it, +0x30 the building, +0x38 the district's type, +0x40 0: asked
        // for now and not by the build queue (the constructor 0x63bd670 and its four callers)
        *reinterpret_cast<int32_t*>(cmd + 0x2c)  = t.to.inner;
        *reinterpret_cast<uint32_t*>(cmd + 0x30) = static_cast<uint32_t>(t.bt_index);
        *reinterpret_cast<uint64_t*>(cmd + 0x38) = t.to.district_type;
#else
        *reinterpret_cast<uint32_t*>(cmd + 0x2c) = static_cast<uint32_t>(t.bt_index);
#endif
    }

    double actor_gold(void* actor) {
        uintptr_t core = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::REALM_DATA);
        return core ? static_cast<double>(safe_read<int64_t>(core + ck3::core_data::GOLD)) / 100000.0 : 0.0;
    }

    // The validity's reasons: one line of the game's tooltip text (with its
    // markup) per entry, as the build button's tooltip shows them.
    void emit_reasons(ResponseBuilder& r, const std::string& why) {
        r.key("engine_reasons"); r.begin_array();
        size_t i = 0;
        while (i < why.size()) {
            size_t j = why.find('\n', i);
            if (j == std::string::npos) j = why.size();
            std::string line = why.substr(i, j - i);
            while (!line.empty() && (line.back() == ' ' || line.back() == '\r')) line.pop_back();
            if (!line.empty()) r.value_string(line.c_str(), line.size());
            i = j + 1;
        }
        r.end_array();
    }

    struct BuildEval { bool ok = false; bool crashed = false; bool valid = false;
                       bool latched = false; std::string why; int64_t price[10] = {}; };

    // Validity and price, under the watchdog and the RNG-scope guard (script
    // values and triggers draw from the random scope). Refused (ev.latched) when the
    // scope latch is set: no arm while latched (scope_slot_policy.h,
    // arm_called_while_latched == 0), whoever calls.
    BuildEval evaluate_build(const BuildTarget& t) {
        BuildEval ev;
        if (bridge::scope_latched()) {
            bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
            ev.latched = true;
            return ev;
        }
        uint8_t cmd[kConstructionCmdBytes];
        fill_construction_cmd(cmd, t);
        auto validity = reinterpret_cast<uint8_t(*)(void*, std::string*)>(
            bridge::game_fn(ck3::funcs::ADD_CONSTRUCTION_VALIDITY));
#ifdef CK3_TARGET_1_21_2
        // The same calls, in the same order, as the order's own execute (0x63bd6f0) makes for the price it takes.
        namespace dd = bridge::districts;
#if defined(_WIN32)
        auto cost_table = reinterpret_cast<uintptr_t (*)()>(bridge::game_fn(dd::FN_COST_BASIS_TABLE));
        auto cost_basis_in = reinterpret_cast<uintptr_t (*)(uintptr_t, uintptr_t)>(bridge::game_fn(dd::FN_COST_BASIS_IN));
#else
        auto cost_basis = reinterpret_cast<uintptr_t(*)(uintptr_t)>(bridge::game_fn(dd::FN_COST_BASIS));
#endif
        auto cost_way = reinterpret_cast<uint8_t(*)(uintptr_t, uint64_t, uintptr_t)>(bridge::game_fn(dd::FN_COST_WAY));
        auto price_of = reinterpret_cast<void*(*)(int64_t*, void*, uintptr_t, uintptr_t, uint64_t, uintptr_t,
                                                   uint64_t, uint64_t, uint64_t, uint64_t)>(bridge::game_fn(dd::FN_COST));
#else
        auto price_of = reinterpret_cast<void*(*)(int64_t*, uintptr_t, uintptr_t, uintptr_t,
                                                   uintptr_t, uintptr_t, uintptr_t)>(
            bridge::game_fn(ck3::funcs::BUILDING_COST_COMPUTE));
#endif
        // Armed before the sigsetjmp, so a fault inside the engine restores the
        // slot too (an arm after it leaves the fake scope published on the fault path).
        volatile uint64_t saved_rng = 0;
        uint64_t saved_tmp = 0;
        volatile bool rng_armed = arm_fake_random_scope(&saved_tmp);
        saved_rng = saved_tmp;
        watchdog_arm(3);
        g_in_protected_region = true;
        if (sigsetjmp(g_recovery_point, 1) != 0) {
            g_in_protected_region = false; watchdog_disarm();
            if (rng_armed) restore_fake_random_scope(saved_rng);
            ev.crashed = true;
            return ev;
        }
        try {
            ev.valid = validity(cmd, &ev.why) != 0;
#ifdef CK3_TARGET_1_21_2
            const uint64_t way = cost_way(t.province, t.to.district_type, t.building);
#if defined(_WIN32)
            const uintptr_t basis = cost_basis_in(cost_table(), safe_read<uintptr_t>(t.building + dd::BT_PRIMARY_OF));
#else
            const uintptr_t basis = cost_basis(t.building);
#endif
            price_of(ev.price, t.actor, t.province, basis, t.to.district_type, t.building, way, 0, 0, 0);
#else
            price_of(ev.price, t.province, t.building + ck3::funcs::BUILDING_COST_TABLE_OFF,
                     safe_read<uintptr_t>(t.building + ck3::funcs::BUILDING_COST_SCALE_OFF), 0, 0, 0);
#endif
            ev.ok = true;
        } catch (...) {
            ev.crashed = true;
        }
        g_in_protected_region = false; watchdog_disarm();
        if (rng_armed) restore_fake_random_scope(saved_rng);
        return ev;
    }

    void emit_target(ResponseBuilder& r, const BuildTarget& t, const BuildEval& ev) {
        r.key("location_id"); r.value_uint(t.barony_id);
        r.key("province_id"); r.value_uint(t.province_id);
        r.key("slot"); r.value_int(t.slot);
#ifdef CK3_TARGET_1_21_2
        const std::string dname = t.to.district_type ? ad_read_std_string(t.to.district_type + ck3::db_object::NAME_KEY) : "";
        r.key("district"); r.value_string(dname.c_str(), dname.size());
        r.key("founds_district"); r.value_bool(t.to.founds);
        if (t.to.replaces) {
            const std::string gone = ad_read_std_string(t.to.replaces + ck3::db_object::NAME_KEY);
            r.key("replaces_district"); r.value_string(gone.c_str(), gone.size());
        }
#endif
        r.key("construction_days"); r.value_int(t.days);
        r.key("price"); r.begin_object();
        r.key("gold"); r.value_float(static_cast<double>(ev.price[0]) / 100000.0);
        r.key("prestige"); r.value_float(static_cast<double>(ev.price[1]) / 100000.0);
        r.key("piety"); r.value_float(static_cast<double>(ev.price[2]) / 100000.0);
        r.end_object();
    }
}

// Read-only: would the game let this actor order this building here, and at what
// price? ADD_CONSTRUCTION_VALIDITY with its reasons, and the construction price.
// `building` asks for one; `buildings` (a list) asks for several at one holding in
// this one call, one row each. A game-thread read (snapshot.cpp
// is_game_thread_read): the validity and the price run under the fake random
// scope, which is only safe where the engine's RandomScopeManager slot is stable.
// Served inline on the IPC thread while paused, an
// engine scope another thread held would be popped under the bridge's arm and the
// restore tripped the scope latch for the rest of the process.
namespace {
    constexpr size_t kConstructionCheckMaxBuildings = 128;

    // The list of names under `key` (top level or under "params"); empty when absent.
    std::vector<std::string> json_name_list(const char* params_json, const char* key, bool* present) {
        std::vector<std::string> out;
        *present = false;
        rapidjson::Document doc;
        doc.Parse(params_json ? params_json : "");
        if (doc.HasParseError() || !doc.IsObject()) return out;
        const rapidjson::Value* obj = &doc;
        if (!obj->HasMember(key)) {
            auto pit = doc.FindMember("params");
            if (pit != doc.MemberEnd() && pit->value.IsObject()) obj = &pit->value;
        }
        auto it = obj->FindMember(key);
        if (it == obj->MemberEnd() || !it->value.IsArray()) return out;
        *present = true;
        for (const auto& el : it->value.GetArray()) {
            if (out.size() >= kConstructionCheckMaxBuildings) break;
            if (el.IsString() && el.GetStringLength() > 0)
                out.emplace_back(el.GetString(), el.GetStringLength());
        }
        return out;
    }

    // The construction in which this building would be, and whether it is the one there.
    uintptr_t construction_at(const BuildTarget& t) {
        const uintptr_t sc = t.province + ck3::province::BUILDING_SLOT_DATA;
#ifdef CK3_TARGET_1_21_2
        namespace dd = bridge::districts;
        return sc + dd::H_TRACK + dd::track_of(uint32_t(t.category)) * dd::TRACK_STRIDE;
#else
        return sc;
#endif
    }
    bool being_built(const BuildTarget& t) {
#ifdef CK3_TARGET_1_21_2
        return safe_read<uintptr_t>(construction_at(t) + bridge::districts::C_BUILDING) == t.building;
#else
        return safe_read<uintptr_t>(construction_at(t) + ck3::building_slots::CONSTRUCTING) == t.building;
#endif
    }

    // Why the game was not asked: the order has no place to go to. Empty when it was asked.
    const char* no_place(const BuildTarget& t) {
#ifdef CK3_TARGET_1_21_2
        if (t.to.where != bridge::districts::Where::Ok) return bridge::districts::why(t.to.where);
#endif
        (void)t;
        return nullptr;
    }

    void emit_check(ResponseBuilder& r, const BuildTarget& t, const BuildEval& ev) {
        std::string bname = ad_read_std_string(t.building + ck3::db_object::NAME_KEY);
        r.key("building"); r.value_string(bname.c_str(), bname.size());
        emit_target(r, t, ev);
        r.key("buildable"); r.value_bool(ev.valid);
        emit_reasons(r, ev.why);
    }
}

bool do_construction_check(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("construction_check", response_out);   // A game-thread read; a fault marks the reply degraded
    bool listed = false;
    std::vector<std::string> names = json_name_list(params_json, "buildings", &listed);
#ifdef CK3_TARGET_1_21_2
    // `all`: every order this holding could be given, out of its districts and the game's own lists (holding_districts.h)
    if (!listed && json_get_bool(params_json, "all")) {
        namespace dd = bridge::districts;
        const dd::GameReader rd;
        const uint64_t barony = lookup_title_obj(bridge::optional_id(json_get_int(params_json, "location_id")));
        const uint64_t prov = barony ? rd.ptr(barony + ck3::title_obj::PROVINCE_PTR) : 0;
        if (!prov) { build_refusal(response_out, "construction_check", "invalid_location", "", 0); return false; }
        const auto here = dd::of_holding(rd, dd::table(dd::DISTRICT_DB), dd::table(dd::BUILDING_DB), prov + ck3::province::BUILDING_SLOT_DATA);
        for (uint64_t b : dd::candidates(rd, here, dd::all_types())) {
            const std::string n = ad_read_std_string(b + ck3::db_object::NAME_KEY);
            if (!n.empty()) names.push_back(n);
        }
        listed = true;
        if (names.empty()) {
            if (response_out) *response_out = R"({"success":true,"action":"construction_check","rows":[],"asked_all":0})";
            return true;
        }
    }
#endif
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("construction_check");
        return false;
    }
    if (!listed) {
        const char* bname = json_get_string(params_json, "building");
        BuildTarget t;
        if (!resolve_build_target(params_json, "construction_check", bname ? bname : "", t, response_out))
            return false;
        if (const char* np = no_place(t)) {
            build_refusal(response_out, "construction_check", np, bname ? bname : "", t.barony_id);
            return false;
        }
        BuildEval ev = evaluate_build(t);
        if (ev.latched) {
            if (response_out) *response_out = bridge::scope_latched_refusal_json("construction_check");
            return false;
        }
        if (!ev.ok) {
            if (response_out) *response_out = R"({"success":false,"action":"construction_check","reason":"check_crashed"})";
            return false;
        }
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(true);
            r.key("action"); r.value_string("construction_check");
            r.key("actor_id"); r.value_uint(t.actor_full_id & 0xFFFFFF);
            emit_check(r, t, ev);
            r.key("gold"); r.value_float(actor_gold(t.actor));
            r.end_object();
            *response_out = r.take();
        }
        return true;
    }
    if (names.empty()) {
        build_refusal(response_out, "construction_check", "missing_building", "", 0);
        return false;
    }
    // One row per building; a row the bridge cannot ask the game about says why.
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(true);
    r.key("action"); r.value_string("construction_check");
    void* actor = nullptr;
    uint32_t loc = 0;
    r.key("rows"); r.begin_array();
    // A row whose restore trips the scope latch leaves every later row unarmed: the
    // latch is tested before each row (latch_guarded_rows.h) and again inside
    // evaluate_build, and a row asked while latched is refused rng_scope_latched.
    auto refuse_row = [&](const std::string& name, const char* why) {
        r.key("building"); r.value_string(name.c_str(), name.size());
        r.key("success"); r.value_bool(false);
        r.key("reason"); r.value_string(why);
    };
    bridge::for_each_row_under_latch(names.size(),
        [&](size_t i) {
            const std::string& name = names[i];
            BuildTarget t;
            std::string refusal;
            r.begin_object();
            if (!resolve_build_target(params_json, "construction_check", name, t, &refusal)) {
                const char* why = json_get_string(refusal.c_str(), "reason");
                refuse_row(name, why ? why : "unresolved");
            } else if (const char* np = no_place(t)) {
                actor = t.actor; loc = t.barony_id;
                refuse_row(name, np);
            } else {
                actor = t.actor; loc = t.barony_id;
                BuildEval ev = evaluate_build(t);
                if (ev.latched) {
                    refuse_row(name, bridge::scope_latched_reason());
                } else if (!ev.ok) {
                    refuse_row(name, "check_crashed");
                } else {
                    r.key("success"); r.value_bool(true);
                    emit_check(r, t, ev);
                }
            }
            r.end_object();
        },
        [&](size_t i) {
            r.begin_object();
            refuse_row(names[i], bridge::scope_latched_reason());
            r.end_object();
        });
    r.end_array();
    if (actor) {
        r.key("actor_id"); r.value_uint(safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID) & 0xFFFFFF);
        r.key("location_id"); r.value_uint(loc);
        r.key("gold"); r.value_float(actor_gold(actor));
    }
    r.end_object();
    if (response_out) *response_out = r.take();
    return true;
}

// WRITE: order a building as a player does. Refused with the validity's reasons
// (the game's tooltip lines: the holding, the slot, the innovation, the gold);
// otherwise the command's execute starts the construction and takes the price.
bool do_construct_building(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("construct_building", response_out);   // A fault after the commit marks the reply degraded
    BuildTarget t;
    const char* want = json_get_string(params_json, "building");
    if (!resolve_build_target(params_json, "construct_building", want ? want : "", t, response_out)) return false;
    if (reject_player_actor(t.actor, "construct_building", response_out)) return false;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("construct_building", response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("construct_building");
        return false;
    }
    std::string bname = ad_read_std_string(t.building + ck3::db_object::NAME_KEY);
    if (const char* np = no_place(t)) {
        build_refusal(response_out, "construct_building", np, bname, t.barony_id);
        return false;
    }
    BuildEval ev = evaluate_build(t);
    if (ev.latched) {
        if (response_out) *response_out = bridge::scope_latched_refusal_json("construct_building");
        return false;
    }
    if (!ev.ok) {
        build_refusal(response_out, "construct_building", "check_crashed", bname, t.barony_id);
        return false;
    }
    const double gold_before = actor_gold(t.actor);
    // The validity holds the price against the treasury itself ("Missing gold
    // 318", read live), so its verdict is the one refusal.
    const char* refusal = ev.valid ? nullptr : "construction_refused";

    bool started = false, threw = false, crashed = false;
    const uintptr_t sc = construction_at(t);
    if (!refusal) {
        uint8_t cmd[kConstructionCmdBytes];
        fill_construction_cmd(cmd, t);
        auto execute = reinterpret_cast<void(*)(void*)>(bridge::game_fn(ck3::funcs::ADD_CONSTRUCTION_EXECUTE));
        // The validity's restore just above can trip the latch: tested before this
        // arm, so the execute never arms while latched.
        if (bridge::scope_latched()) {
            bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
            if (response_out) *response_out = bridge::scope_latched_refusal_json("construct_building");
            return false;
        }
        // Armed before the sigsetjmp, so the fault branch restores the slot too.
        uint64_t saved_tmp = 0;
        volatile bool rng_armed = arm_fake_random_scope(&saved_tmp);
        volatile uint64_t saved_rng = saved_tmp;
        if (!rng_armed && bridge::scope_latched()) {   // latched by another thread since
            bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
            if (response_out) *response_out = bridge::scope_latched_refusal_json("construct_building");
            return false;
        }
        watchdog_arm(4);
        g_in_protected_region = true;
        if (sigsetjmp(g_recovery_point, 1) != 0) {
            crashed = true;
        } else {
            try { execute(cmd); } catch (...) { threw = true; }
#ifndef CK3_TARGET_1_21_2   // there the starter works the speed out itself (0x5e475d0 calls 0x5e481d0)
            // The execute leaves the construction's speed at 0, which the next daily
            // advance reads as "finished" (building_slots::CONSTRUCTING_SPEED): set it
            // the way the game's own refresh does.
            if (!threw && being_built(t)) {
                auto refresh = reinterpret_cast<void(*)(uintptr_t)>(
                    bridge::game_fn(ck3::funcs::CONSTRUCTION_SPEED_REFRESH));
                try { refresh(sc); } catch (...) { threw = true; }
            }
#endif
        }
        g_in_protected_region = false; watchdog_disarm();
        if (rng_armed) restore_fake_random_scope(saved_rng);
        started = being_built(t);
        ADLOG("construct_building: %s province=%u slot=%d actor=%u started=%d threw=%d crashed=%d\n",
              bname.c_str(), t.province_id, t.slot, t.actor_full_id & 0xFFFFFF,
              started ? 1 : 0, threw ? 1 : 0, crashed ? 1 : 0);
    }
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(started);
        r.key("action"); r.value_string("construct_building");
        r.key("building"); r.value_string(bname.c_str(), bname.size());
        emit_target(r, t, ev);
        r.key("gold_before"); r.value_float(gold_before);
        if (refusal) {
            r.key("reason"); r.value_string(refusal);
            emit_reasons(r, ev.why);
        } else {
            r.key("construction_started"); r.value_bool(started);
            if (started) {
                emit_construction_progress(r, sc);
            }
            r.key("gold_after"); r.value_float(actor_gold(t.actor));
            if (threw) { r.key("threw_caught"); r.value_bool(true); }
            if (!started) { r.key("reason"); r.value_string(crashed ? "build_crashed" : "construction_not_started"); }
        }
        r.end_object();
        *response_out = r.take();
    }
    return started;
}

// declare_war's two waits, sized so the whole call fits
// the client's 8 s read deadline: the pre-validation on the game thread (its CB
// check is itself bounded by kGameThreadEvalBudgetMs) and the intent's verdict.
static constexpr int kDeclareWarPrevalWaitMs = 3000;
static constexpr int kDeclareWarIntentWaitMs = 4000;
static_assert(kDeclareWarPrevalWaitMs + kDeclareWarIntentWaitMs < 8000,
              "declare_war must answer inside the client's 8 s deadline");

bool do_declare_war(const char* params_json, std::string* response_out) {
    // force_player_path bypass.
    // The default declare_war path queues a WAR_DECLARE intent → AI war
    // pipeline (target eval + post_decl with force=1), which routinely
    // returns dispatched_but_no_war when the AI's evaluator rejects the
    // suggested target (target_id is a HINT to the AI, not a command).
    //
    // When force_player_path=true, route directly through WAR_CREATE_CORE
    // via the WAR_CREATE_CORE_DIRECT intent (the "force" path). This skips
    // both the AI evaluator AND CTX_VALIDATE — guaranteed war declaration
    // assuming the engine's CB_VALIDITY_CHECK accepts the (actor, target,
    // CB, title) tuple. Required param when this flag is set:
    //   casus_belli — CB script name (e.g. "claim_cb"). Use
    //                 query_cb_validity_strict to obtain the CB name string.
    // The fault bracket opens first: the force path reads (the player guard,
    // the AI RNG seed) inside do_call_war_create_core, which answers the fault.
    safe_read_clear();
    bool force_player_path = json_get_bool(params_json, "force_player_path", false);
    if (force_player_path) {
        const char* cb_name = json_get_string(params_json, "casus_belli");
        if (!cb_name || !cb_name[0]) {
            cb_name = json_get_string(params_json, "cb_name");
        }
        if (!cb_name || !cb_name[0]) {
            ADLOG("declare_war: force_player_path=true but casus_belli missing\n");
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("declare_war");
                r.key("path"); r.value_string("force_player_path");
                r.key("reason"); r.value_string("casus_belli_required_for_force_player_path");
                r.key("hint"); r.value_string(
                    "force_player_path=true bypasses AI target evaluation by calling "
                    "WAR_CREATE_CORE directly, which requires the CB by name (not index). "
                    "Pass casus_belli=\"<cb_script_name>\" — use "
                    "discover(what='valid_cbs_strict') to enumerate valid CB names.");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
        ADLOG("declare_war: force_player_path=true — routing through WAR_CREATE_CORE direct (cb=%s)\n",
              cb_name);
        return do_call_war_create_core(params_json, response_out,
                                        /*action_label=*/"declare_war",
                                        /*include_path_marker=*/true);
    }

    int target_id = json_get_int(params_json, "target_id");
    if (target_id < 0) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] declare_war: missing target_id\n");
        if (response_out) *response_out = R"({"success":false,"action":"declare_war","reason":"missing_target_id"})";
        return false;
    }

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "declare_war", response_out)) return false;
    if (safe_read_had_fault()) return answer_memory_access_fault("declare_war", response_out);
    if (const char* why = actor_refusal(actor)) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] declare_war: actor refused (%s)\n", why);
        if (response_out) *response_out = actor_refusal_reply("declare_war", why);
        return false;
    }

    void* target = lookup_character(static_cast<uint32_t>(target_id));
    if (!target || is_sentinel(target) || !g_char_is_alive(target)) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] declare_war: target character %d not found or dead\n", target_id);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("declare_war");
            r.key("reason"); r.value_string("invalid_target");
            r.key("attempted_id"); r.value_int(target_id);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    int cb_title_id = json_get_int(params_json, "cb_title_id");

    // Parse war-specific parameters for CB injection
    int claimant_raw = json_get_int(params_json, "claimant_id");
    uint32_t claimant_id = (claimant_raw > 0) ? static_cast<uint32_t>(claimant_raw) : 0;
    int cb_index = json_get_int(params_json, "cb_index");

    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] declare_war: parsed cb_title_id=%d claimant_id=%u cb_index=%d\n",
                           cb_title_id, claimant_id, cb_index);
    if (cb_index == 0) {
        const char* cb_idx_str = strstr(params_json, "\"cb_index\"");
        if (!cb_idx_str) cb_index = -1;  // not provided -> auto-select
    }

    // =====================================================================
    // PRE-VALIDATION: Check memory-readable preconditions before dispatching.
    // Delegates to do_pre_validate_war() which checks 20 conditions (A1-A13,
    // R1-R4, S1-S3) via fast memory reads. This catches common failures
    // (imprisoned, incapable, already at war, in debt, truce, alliance, etc.)
    // without burning a game tick on a doomed intent.
    // Skip if caller explicitly sets "skip_prevalidation": true.
    // =====================================================================
    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID) & 0xFFFFFF;
    // Checked here, before do_pre_validate_war clears the flag for its own reads.
    if (safe_read_had_fault()) return answer_memory_access_fault("declare_war", response_out);

    bool skip_preval = json_get_bool(params_json, "skip_prevalidation", false);
    if (!skip_preval) {
        std::string preval_result;
        // The pre-validation reads the pair and runs the engine's CB check
        // on the GAME thread (it is the game-thread read pre_validate_war); this
        // handler, an intent enqueuer that polls, stays on the IPC thread and
        // waits for it. Its faults are counted on that thread, where
        // do_pre_validate_war marks its reply "degraded":true; a faulted
        // pre-validation is therefore read from its reply, not from this
        // thread's fault flag.
        if (bridge::on_game_thread()) {
            do_pre_validate_war(params_json, &preval_result);
        } else {
            const std::string params(params_json ? params_json : "{}");
            if (!run_on_game_thread(
                    [params](std::string* o) {
                        g_in_protected_region = true;
                        if (sigsetjmp(g_recovery_point, 1) == 0) {
                            do_pre_validate_war(params.c_str(), o);
                        } else {
                            *o = MEMORY_ACCESS_FAULT_REPLY;
                        }
                        g_in_protected_region = false;
                    },
                    kDeclareWarPrevalWaitMs, &preval_result)) {
                if (response_out) {
                    ResponseBuilder r; r.begin_object();
                    r.key("success"); r.value_bool(false);
                    r.key("action"); r.value_string("declare_war");
                    r.key("reason"); r.value_string("game_thread_timeout");
                    r.key("detail"); r.value_string("the pre-validation did not run on the game thread in time; nothing was dispatched");
                    r.end_object();
                    *response_out = r.take();
                }
                return false;
            }
        }
        // A pre-validation whose reads faulted (degraded) or that faulted outright
        // (MEMORY_ACCESS_FAULT_REPLY, no "valid" key, which would read below as
        // "all pass"): never dispatch on it.
        if (preval_result == MEMORY_ACCESS_FAULT_REPLY ||
            preval_result.find("\"degraded\":true") != std::string::npos)
            return answer_memory_access_fault("declare_war", response_out);
        // Parse the "valid" field from the JSON response
        const char* valid_str = strstr(preval_result.c_str(), "\"valid\":");
        bool all_conditions_pass = true;
        if (valid_str) {
            valid_str += 8;  // skip past "\"valid\":"
            while (*valid_str == ' ') valid_str++;
            all_conditions_pass = (strncmp(valid_str, "true", 4) == 0);
        }

        if (!all_conditions_pass) {
            ADLOG("declare_war: pre-validation FAILED — aborting before dispatch\n");
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("declare_war");
                r.key("status"); r.value_string("pre_validation_failed");
                r.key("reason"); r.value_string("one_or_more_preconditions_failed");
                r.key("hint"); r.value_string(
                    "Use discover(what='war_validity') for per-condition details. "
                    "Pass skip_prevalidation=true to bypass this check.");
                r.key("pre_validation");
                r.begin_object();
                r.key("raw"); r.value_string(preval_result.c_str(), preval_result.size());
                r.end_object();
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
        // This verb makes the war itself and takes none of the price of a broken truce or alliance
        // (00_war_effects.txt): it does not send one. The limit is this verb's, not the game's.
        if (preval_result.find("\"breaks\":") != std::string::npos) {
            const bool truce = preval_result.find("\"breaks\":\"truce\"") != std::string::npos;
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("declare_war");
                r.key("reason"); r.value_string(truce ? "target_in_truce" : "target_in_alliance");
                r.key("detail"); r.value_string("the war would break it, and this verb does not take the game's price for that");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
        ADLOG("declare_war: pre-validation PASSED — proceeding to dispatch\n");
    }

    // Pre-flight: read actor war count before dispatch for verification
    int32_t wars_before = -1;
    uintptr_t actor_tr = resolve_title_realm(reinterpret_cast<uintptr_t>(actor));
    if (actor_tr) {
        wars_before = safe_read<int32_t>(actor_tr + ck3::title_realm::WAR_REF_ARRAY + pdx_array::COUNT);
    }

    // Pre-flight: read global WAR_DB active war count for silent creation detection
    int32_t global_wars_before = -1;
    uintptr_t war_db_ptr = safe_read<uintptr_t>(g_base_addr + ck3::globals::WAR_DB);
    if (war_db_ptr) {
        uintptr_t wdb_table = safe_read<uintptr_t>(war_db_ptr + ck3::hash_map::TABLE_PTR);
        uint32_t wdb_capacity = safe_read<uint32_t>(war_db_ptr + ck3::hash_map::CAPACITY);
        if (wdb_table && wdb_capacity > 0 && wdb_capacity < 100000) {
            int32_t count = 0;
            for (uint32_t idx = 0; idx < wdb_capacity && idx < 10000; idx++) {
                uintptr_t entry = wdb_table + ck3::hash_map::ENTRY_HEADER_SIZE
                                  + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE;
                uintptr_t wp = safe_read<uintptr_t>(entry);
                if (!wp || !safe_ptr(wp)) continue;
                uint32_t sref = safe_read<uint32_t>(wp + ck3::war_obj::WAR_ID);
                if ((sref & 0xFFFFFF) != idx) continue;
                uint8_t ended = safe_read<uint8_t>(wp + ck3::war_obj::IS_ENDED);
                if (ended == 0) count++;
            }
            global_wars_before = count;
        }
    }

    // Checked BEFORE the request id: generate_rng advances the game's AI RNG
    // seed, a write, so a fault so far refuses with nothing written.
    if (safe_read_had_fault()) return answer_memory_access_fault("declare_war", response_out);
    // Generate unique request_id
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "dw_%u_%" PRIu64 "_%u",
             actor_id & 0xFFFFFF, (uint64_t)current_tick,
             generate_rng() & 0xFFFF);

    // Checked BEFORE the dispatch: a war count that read 0 because the read
    // faulted is not the count (a later readable count would read as a new war).
    if (safe_read_had_fault()) return answer_memory_access_fault("declare_war", response_out);

    // Route through the WAR_DECLARE intent path so drain_and_execute_intents
    // dispatches via execute_war_intent (AI war pipeline: target eval →
    // declare exec → post-decl with force=1). The prior INTERACTION route
    // went through CSendCharacterInteractionCommand which is structurally
    // incapable of reaching WAR_CREATE_CORE. The AI
    // pipeline is one of the 25 type-7 callers that does reach war creation.
    // Caveat: the AI selects the actual target and CB; target_id and
    // cb_title_id become suggestions rather than commands (
    // Option A).
    bool queued = queue_intent(
        actor_id, static_cast<uint32_t>(target_id),
        "declare_war_interaction",
        /*max_age_ticks=*/10,
        /*request_id=*/req_id_buf,
        /*force_bypass=*/false,
        /*claimant_id=*/claimant_id,
        /*cb_index=*/cb_index,
        /*secondary_actor_id=*/0,
        /*secondary_recipient_id=*/0,
        /*title_id=*/cb_title_id,
        /*intent_type=*/IntentType::WAR_DECLARE);

    std::string request_id(req_id_buf);

    if (!queued) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("declare_war");
            r.key("reason"); r.value_string("queue_intent_failed");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    ADLOG("BT_TRACE do_declare_war: enqueued internal_rid=%s — entering 4s poll\n",
          request_id.c_str());

    // Wait for intent completion — poll completed_snapshot up to 5 seconds.
    // The intent executes on the next game tick (drain_and_execute_intents),
    // which fires at the start of each tick in the serial section.
    // This makes declare_war SYNCHRONOUS: the caller gets the actual result
    // instead of a "queued" status that requires separate polling.
    bool found_result = false;
    bool intent_succeeded = false;
    char result_reason[128] = {};

    // 4 s (was 5): with the 3 s pre-validation wait the
    // whole call fits the client's 8 s deadline. The timeout reason keeps its
    // registered spelling, intent_not_completed_within_5s (wire vocabulary).
    for (int poll = 0; poll < kDeclareWarIntentWaitMs / 50; poll++) {
        std::this_thread::sleep_for(std::chrono::milliseconds(50));

        auto completed = g_intent_queue.completed_snapshot(16);
        for (const auto& c : completed) {
            if (c.request_id == request_id) {
                found_result = true;
                intent_succeeded = c.executed && !c.rejected;
                if (c.rejected && c.rejection_reason[0]) {
                    strncpy(result_reason, c.rejection_reason, sizeof(result_reason) - 1);
                }
                ADLOG("BT_TRACE do_declare_war: poll_found internal_rid=%s executed=%d rejected=%d after=%dms\n",
                      request_id.c_str(), c.executed ? 1 : 0, c.rejected ? 1 : 0,
                      (poll + 1) * 50);
                break;
            }
        }
        if (found_result) break;
    }

    // Post-flight: read war counts after dispatch.
    // War creation effects are DEFERRED via CPendingCharacterInteraction — the
    // engine queues the effect during InteractionTrySend and processes it on a
    // subsequent game tick (see re/findings/re_effect_application.md).
    // So we poll war count for up to 2 additional seconds after intent success.
    int32_t wars_after = -1;
    int32_t global_wars_after = -1;
    bool war_created = false;
    bool global_war_created = false;

    // Helper: read global WAR_DB active war count
    auto read_global_wars = [&]() -> int32_t {
        if (!war_db_ptr) return -1;
        uintptr_t wdb_table = safe_read<uintptr_t>(war_db_ptr + ck3::hash_map::TABLE_PTR);
        uint32_t wdb_capacity = safe_read<uint32_t>(war_db_ptr + ck3::hash_map::CAPACITY);
        if (!wdb_table || wdb_capacity == 0 || wdb_capacity >= 100000) return -1;
        int32_t count = 0;
        for (uint32_t idx = 0; idx < wdb_capacity && idx < 10000; idx++) {
            uintptr_t entry = wdb_table + ck3::hash_map::ENTRY_HEADER_SIZE
                              + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE;
            uintptr_t wp = safe_read<uintptr_t>(entry);
            if (!wp || !safe_ptr(wp)) continue;
            uint32_t sref = safe_read<uint32_t>(wp + ck3::war_obj::WAR_ID);
            if ((sref & 0xFFFFFF) != idx) continue;
            uint8_t ended = safe_read<uint8_t>(wp + ck3::war_obj::IS_ENDED);
            if (ended == 0) count++;
        }
        return count;
    };

    // Check war counts — may need multiple reads due to deferred effect processing.
    // count_unread: the last read of the actor's count faulted, so war_created
    // is unknown, not false.
    bool count_unread = false;
    auto check_war_counts = [&]() {
        if (actor_tr) {
            const int faults = safe_read_fault_count();
            wars_after = safe_read<int32_t>(actor_tr + ck3::title_realm::WAR_REF_ARRAY + pdx_array::COUNT);
            count_unread = safe_read_fault_count() != faults;
            war_created = !count_unread && (wars_before >= 0 && wars_after > wars_before);
        }
        if (!war_created) {
            global_wars_after = read_global_wars();
            global_war_created = (global_wars_before >= 0 && global_wars_after > global_wars_before);
        }
    };

    check_war_counts();

    // If intent succeeded but no war detected yet, poll for deferred effect processing.
    if (found_result && intent_succeeded && !war_created && !global_war_created) {
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] declare_war: intent succeeded but no war yet — "
            "polling for deferred effect (up to 2s)\n");
        for (int retry = 0; retry < 40; retry++) {  // 40 * 50ms = 2 seconds
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
            check_war_counts();
            if (war_created || global_war_created) {
                if (g_logfile) fprintf(g_logfile,
                    "[CK3-Bridge] declare_war: deferred war detected after %dms\n",
                    (retry + 1) * 50);
                break;
            }
        }
    }

    // Do NOT upgrade global-DB-only deltas to war_created. In the
    // WAR_DECLARE path the actor is the attacker, whose active_wars list must
    // gain the new war. Other AI characters declare wars every few ticks in a
    // populated game, and the prior "war may be target-owned" fallback
    // misattributed those unrelated wars to our dispatch — producing a false
    // positive that masked AI_WAR_POST_DECL silently rejecting our actor's
    // declaration despite force=1 and candidate count > 0. Keep the
    // global-delta visible in the response fields for downstream diagnosis,
    // but report the honest actor-level outcome in `status`.
    if (!war_created && global_war_created) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] declare_war: global WAR_DB gained a war "
            "(global %d→%d) but actor's active_wars did not change (%d→%d) — NOT attributed to this dispatch "
            "(likely concurrent AI-initiated war)\n",
            global_wars_before, global_wars_after, wars_before, wars_after);
    }

    ADLOG("BT_TRACE do_declare_war: post-poll internal_rid=%s found_result=%d succeeded=%d war_created=%d — building response\n",
          request_id.c_str(), found_result ? 1 : 0, intent_succeeded ? 1 : 0, war_created ? 1 : 0);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("action"); r.value_string("declare_war");
        // Renamed to avoid colliding with IPC-injected request_id.
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        // Canonical dispatch identifier alias.
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        r.key("target_id"); r.value_int(target_id);

        const DeclareWarOutcome outcome =
            declare_war_outcome(found_result, intent_succeeded, war_created, count_unread);
        r.key("success"); r.value_bool(outcome.success);
        r.key("status"); r.value_string(outcome.status);
        if (!found_result) {
            // Timeout — the drain did not report this intent within the poll.
            r.key("reason"); r.value_string("intent_not_completed_within_5s");
            r.key("hint"); r.value_string("The game-thread drain did not report the intent in "
                                           "time. Check intent results with query_intent_results.");
        } else if (outcome.success) {
            // Best case: intent ran AND war count increased
        } else if (intent_succeeded && count_unread) {
            // The pipeline ran; the count that would say whether it declared
            // could not be read. Unknown, not "no war".
            r.key("reason"); r.value_string("war_count_unreadable");
            r.key("hint"); r.value_string("The AI war pipeline ran; whether it declared could not be "
                                           "read. Read the actor's wars (query_wars) to see.");
        } else if (intent_succeeded) {
            // AI war pipeline ran but no war count increase. Under the
            // WAR_DECLARE routing , this usually means
            // the AI target-evaluation rejected the suggested target or
            // picked zero candidates; target_id is a hint, not a command.
            r.key("reason"); r.value_string("ai_pipeline_ran_but_did_not_declare");
            r.key("hint"); r.value_string("The AI war pipeline executed but did not declare. "
                                           "Most common cause: AI rejected the suggested target "
                                           "(candidate count 0, no valid CB, or truce in effect). "
                                           "Check bridge log for 'candidate target count'. "
                                           "To force a specific war regardless of AI evaluation, "
                                           "set force_player_path=true and pass "
                                           "casus_belli=\"<cb_script_name>\" (use "
                                           "discover(what='valid_cbs_strict') for valid CB names).");
        } else {
            // Intent was rejected with a reason
            if (result_reason[0]) {
                r.key("reason"); r.value_string(result_reason);
            } else {
                r.key("reason"); r.value_string("unknown_rejection");
            }
        }

        r.key("wars_before"); r.value_int(wars_before);
        // A count read that faulted is no count: null, and war_created unknown.
        r.key("wars_after");
        if (count_unread) r.value_null(); else r.value_int(wars_after);
        r.key("war_created");
        if (count_unread && !war_created) r.value_null(); else r.value_bool(war_created);
        r.key("war_count_changed");
        if (count_unread && !war_created) r.value_null(); else r.value_bool(war_created);
        r.key("global_wars_before"); r.value_int(global_wars_before);
        r.key("global_wars_after"); r.value_int(global_wars_after);
        r.key("global_war_count_changed"); r.value_bool(global_war_created);
        // After the dispatch the war is the game's: a count read that faulted
        // while it polled is said, not refused (the intent ran either way).
        if (safe_read_had_fault()) emit_degraded(r, "declare_war");
        r.end_object();
        *response_out = r.take();
    }

    ADLOG("BT_TRACE do_declare_war: returning internal_rid=%s response_size=%zu\n",
          request_id.c_str(), response_out ? response_out->size() : 0);

    return found_result && intent_succeeded && war_created;
}


// =============================================================================
// Pause / Speed Control
// =============================================================================

bool clock_verb_pause(ClockOrigin origin, const char* /*params_json*/) {
    clock_write(ClockWrite::Pause, origin);
    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] Game paused\n");
    return true;
}

bool clock_verb_unpause(ClockOrigin origin, const char* /*params_json*/) {
    clock_write(ClockWrite::Unpause, origin);
    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] Game unpaused\n");
    return true;
}

bool clock_verb_speed(ClockOrigin origin, const char* params_json) {
    int speed = json_get_int(params_json, "speed");
    if (speed < 1 || speed > 5) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] set_speed: speed must be 1-5, got %d\n", speed);
        return false;
    }
    clock_write(ClockWrite::Speed, origin, speed);
    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] Game speed set to %d\n", speed);
    return true;
}

bool do_pause_game(const char* params_json) {
    return clock_verb_pause(ClockOrigin::Session, params_json);
}
bool do_unpause_game(const char* params_json) {
    return clock_verb_unpause(ClockOrigin::Session, params_json);
}
bool do_set_speed(const char* params_json) {
    return clock_verb_speed(ClockOrigin::Session, params_json);
}

// The game-day pause alarm (pause_alarm.h). One guarded date read, the
// arm, then the same unpause write as unpause_game. A refusal unpauses nothing
// and leaves a previously armed alarm as it was.
bool do_unpause_game_with_alarm(const char* params_json, std::string* out) {
    namespace pa = bridge::pause_alarm;
    const char* t = json_get_string(params_json, "pause_at");
    const std::string target_s = t ? t : "";
    auto refuse = [&](const char* reason, const char* hint, const char* game_date) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action");  r.value_string("unpause_game");
        r.key("reason");  r.value_string(reason);
        r.key("pause_at"); r.value_string(target_s.c_str());
        if (game_date) { r.key("game_date"); r.value_string(game_date); }
        r.key("hint");    r.value_string(hint);
        r.end_object();
        if (out) *out = r.take();
        return false;
    };
    int32_t target = 0;
    if (!pa::parse_date(target_s.c_str(), &target))
        return refuse("pause_at_unparseable",
                      "pause_at is a game date \"Y.M.D\" on the engine calendar (no Feb 29); "
                      "nothing was unpaused", nullptr);
    const int faults = safe_read_fault_count();
    const uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::GAME_STATE_ROOT);
    const int32_t raw = gs ? safe_read<int32_t>(gs + ck3::game_state::GAME_DATE) : 0;
    if (!gs || raw == 0 || safe_read_fault_count() != faults)
        return refuse("game_date_unreadable",
                      "the game date could not be read, so the target cannot be checked; "
                      "nothing was unpaused", nullptr);
    const int32_t now = ck3::game_date::raw_to_total_days(raw);
    char now_s[16];
    ck3::game_date::format_total_days(now, now_s, sizeof now_s);
    if (pa::arm(target, now) != pa::Arm::Armed)
        return refuse("pause_at_not_in_future",
                      "pause_at must be after the game date; nothing was unpaused", now_s);
    clock_write(ClockWrite::Unpause, ClockOrigin::Session);
    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] Game unpaused; pause alarm armed for %s (now %s)\n",
                           target_s.c_str(), now_s);
    if (safe_read_had_fault()) return true;   // case_unpause_game answers memory_access_fault
    char tgt_s[16];
    ck3::game_date::format_total_days(target, tgt_s, sizeof tgt_s);
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(true);
    r.key("action");  r.value_string("unpause_game");
    r.key("pause_alarm"); r.begin_object();
    r.key("state");    r.value_string("armed");
    r.key("target");   r.value_string(tgt_s);
    r.key("armed_at"); r.value_string(now_s);
    r.end_object();
    r.end_object();
    if (out) *out = r.take();
    return true;
}
#ifdef CK3_BRIDGE_DEBUG_VERBS  // Input injection is compiled out of release builds

// =============================================================================
// X11 Mouse Click Injection
//
// CK3 does not link or load SDL2 (verified: ck3 binary's NEEDED list and the
// process map both contain zero libSDL*). The original SDL_PushEvent path was
// based on a wrong premise and `dlsym(RTLD_DEFAULT, "SDL_PushEvent")` always
// returned nil. CK3 talks to the display server through libX11 directly
// (NEEDED in the ck3 binary), and libXtst is already loaded into the process,
// so we drive synthetic input via the XTest extension.
//
// We dlopen libX11/libXtst by soname rather than relying on RTLD_DEFAULT —
// CK3 itself doesn't directly NEED libXtst (it gets pulled in indirectly), so
// global lookup is not guaranteed to find XTestFake* even though the .so is
// mapped. dlopen+dlsym against a private handle is robust either way.
// =============================================================================

#include <mutex>
#include <cerrno>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <linux/input.h>
#include <linux/uinput.h>

namespace {

using XTime = unsigned long;   // Xlib's Time; never called on Windows
using fn_x_open_display_t  = void* (*)(const char*);
using fn_x_close_display_t = int   (*)(void*);
using fn_x_flush_t         = int   (*)(void*);
using fn_x_sync_t          = int   (*)(void*, int /*discard*/);
using fn_xtest_motion_t    = int   (*)(void* /*dpy*/, int /*screen*/,
                                       int /*x*/,    int /*y*/,
                                       XTime /*delay*/);
using fn_xtest_button_t    = int   (*)(void* /*dpy*/, unsigned int /*button*/,
                                       int /*is_press*/, XTime /*delay*/);

struct XInjector {
    std::mutex mu;
    bool       resolve_attempted = false;
    void*      libx11   = nullptr;
    void*      libxtst  = nullptr;
    void*      display  = nullptr;
    fn_x_open_display_t  XOpenDisplay  = nullptr;
    fn_x_close_display_t XCloseDisplay = nullptr;
    fn_x_flush_t         XFlush        = nullptr;
    fn_x_sync_t          XSync         = nullptr;
    fn_xtest_motion_t    XTestFakeMotion = nullptr;
    fn_xtest_button_t    XTestFakeButton = nullptr;
    const char* failure_reason = nullptr;  // static string, no ownership
};

XInjector& injector() {
    static XInjector inj;
    return inj;
}

// Returns true and a live display on success; sets failure_reason and returns
// false on any failure. Idempotent: subsequent calls return the cached state.
bool ensure_x_ready(XInjector& inj) {
    std::lock_guard<std::mutex> lock(inj.mu);
    if (inj.resolve_attempted) {
        return inj.display != nullptr;
    }
    inj.resolve_attempted = true;

    inj.libx11 = dlopen("libX11.so.6", RTLD_NOW | RTLD_GLOBAL);
    if (!inj.libx11) {
        inj.failure_reason = "libx11_dlopen_failed";
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] X11 inject: dlopen libX11.so.6 failed: %s\n", dlerror());
        return false;
    }
    inj.libxtst = dlopen("libXtst.so.6", RTLD_NOW | RTLD_GLOBAL);
    if (!inj.libxtst) {
        inj.failure_reason = "libxtst_dlopen_failed";
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] X11 inject: dlopen libXtst.so.6 failed: %s\n", dlerror());
        return false;
    }

    inj.XOpenDisplay  = reinterpret_cast<fn_x_open_display_t>(dlsym(inj.libx11,  "XOpenDisplay"));
    inj.XCloseDisplay = reinterpret_cast<fn_x_close_display_t>(dlsym(inj.libx11, "XCloseDisplay"));
    inj.XFlush        = reinterpret_cast<fn_x_flush_t>(dlsym(inj.libx11,         "XFlush"));
    inj.XSync         = reinterpret_cast<fn_x_sync_t>(dlsym(inj.libx11,          "XSync"));
    inj.XTestFakeMotion = reinterpret_cast<fn_xtest_motion_t>(dlsym(inj.libxtst, "XTestFakeMotionEvent"));
    inj.XTestFakeButton = reinterpret_cast<fn_xtest_button_t>(dlsym(inj.libxtst, "XTestFakeButtonEvent"));

    if (!inj.XOpenDisplay || !inj.XCloseDisplay || !inj.XFlush ||
        !inj.XTestFakeMotion || !inj.XTestFakeButton) {
        inj.failure_reason = "xtest_symbols_unresolved";
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] X11 inject: symbol resolution failed "
            "(XOpen=%p XClose=%p XFlush=%p XTestMotion=%p XTestButton=%p)\n",
            (void*)inj.XOpenDisplay, (void*)inj.XCloseDisplay,
            (void*)inj.XFlush, (void*)inj.XTestFakeMotion,
            (void*)inj.XTestFakeButton);
        return false;
    }

    // XOpenDisplay(NULL) uses $DISPLAY. Inside the pressure-vessel container
    // CK3 already has a working DISPLAY (Xwayland); a parallel connection is
    // fine — Xlib opens an independent socket per Display*.
    inj.display = inj.XOpenDisplay(nullptr);
    if (!inj.display) {
        inj.failure_reason = "xopendisplay_failed";
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] X11 inject: XOpenDisplay(NULL) returned nil "
            "(DISPLAY=%s)\n", getenv("DISPLAY") ? getenv("DISPLAY") : "(unset)");
        return false;
    }

    if (g_logfile) fprintf(g_logfile,
        "[CK3-Bridge] X11 inject ready: display=%p DISPLAY=%s\n",
        inj.display, getenv("DISPLAY") ? getenv("DISPLAY") : "(unset)");
    return true;
}

// Send one synthetic motion + press + release at (x,y). Returns true if all
// three XTest calls succeeded. Caller must hold inj.mu and have called
// ensure_x_ready() first.
bool xtest_click_locked(XInjector& inj, int x, int y, unsigned int button,
                        int* motion_ok_out, int* down_ok_out, int* up_ok_out) {
    int motion_ok = inj.XTestFakeMotion(inj.display, /*screen=*/-1, x, y, /*delay=*/0);
    int down_ok   = inj.XTestFakeButton(inj.display, button, /*is_press=*/1, /*delay=*/0);
    inj.XFlush(inj.display);
    std::this_thread::sleep_for(std::chrono::milliseconds(30));
    int up_ok     = inj.XTestFakeButton(inj.display, button, /*is_press=*/0, /*delay=*/0);
    inj.XFlush(inj.display);
    if (motion_ok_out) *motion_ok_out = motion_ok;
    if (down_ok_out)   *down_ok_out   = down_ok;
    if (up_ok_out)     *up_ok_out     = up_ok;
    return motion_ok && down_ok && up_ok;
}

}  // namespace

// =============================================================================
// uinput Mouse Injection Fallback
//
// When the X11/XTest path above is unavailable — typically because the bridge
// process inherited a context without DISPLAY/XAUTHORITY or the X server is
// otherwise unreachable — `select_observe_default` falls back to /dev/uinput.
// The CK3 process's user needs rw on /dev/uinput (a udev rule gives it),
// rule in SETUP.md, so this path does not require an X session at all.
//
// We create a synthetic USB-shaped mouse, park the cursor at the screen
// origin with a huge negative relative motion, move to the target (x, y), and
// emit BTN_LEFT down/up. The compositor takes ~1s to bind a new uinput
// device the first time, so we cache the fd across calls.
//
// This is a C++ port of the Path-A POC in
// `scripts/gaming_auto_observe.py` / `re/findings/re_observer_mode_autoclick.md`,
// trimmed to mouse-only (select_observe_default clicks at known button
// coordinates; keyboard fallbacks aren't useful for the multiplayer-lobby
// Random Character button).
// =============================================================================

namespace {

struct UInputInjector {
    std::mutex  mu;
    bool        resolve_attempted = false;
    int         fd                = -1;
    const char* failure_reason    = nullptr;  // static string, no ownership
};

UInputInjector& uinput_injector() {
    static UInputInjector inj;
    return inj;
}

// Open /dev/uinput, configure mouse capabilities, create the device, and wait
// for the compositor to bind it. Returns true on success; sets failure_reason
// and returns false on any failure. Idempotent: cached across calls.
bool ensure_uinput_ready(UInputInjector& inj) {
    std::lock_guard<std::mutex> lock(inj.mu);
    if (inj.resolve_attempted) {
        return inj.fd >= 0;
    }
    inj.resolve_attempted = true;

    int fd = ::open("/dev/uinput", O_WRONLY | O_NONBLOCK);
    if (fd < 0) {
        inj.failure_reason = "uinput_open_failed";
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] uinput inject: open(/dev/uinput) failed: %s "
            "(the user running the game needs read-write access to /dev/uinput)\n",
            strerror(errno));
        return false;
    }

    auto fail = [&](const char* reason, const char* op) -> bool {
        inj.failure_reason = reason;
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] uinput inject: %s failed: %s\n", op, strerror(errno));
        ::close(fd);
        return false;
    };

    // EV_KEY + BTN_LEFT for the click.
    if (ioctl(fd, UI_SET_EVBIT,  EV_KEY)   < 0) return fail("uinput_set_evbit_failed",  "UI_SET_EVBIT(EV_KEY)");
    if (ioctl(fd, UI_SET_KEYBIT, BTN_LEFT) < 0) return fail("uinput_set_keybit_failed", "UI_SET_KEYBIT(BTN_LEFT)");

    // EV_REL + REL_X/REL_Y for relative motion. We use relative-only because
    // ABS axis setup requires UI_ABS_SETUP + per-axis absinfo and reliable
    // knowledge of screen geometry; "park at origin, then move to target" is
    // simpler and works because the compositor clamps motion at screen edges.
    if (ioctl(fd, UI_SET_EVBIT,  EV_REL) < 0) return fail("uinput_set_evbit_failed", "UI_SET_EVBIT(EV_REL)");
    if (ioctl(fd, UI_SET_RELBIT, REL_X)  < 0) return fail("uinput_set_relbit_failed", "UI_SET_RELBIT(REL_X)");
    if (ioctl(fd, UI_SET_RELBIT, REL_Y)  < 0) return fail("uinput_set_relbit_failed", "UI_SET_RELBIT(REL_Y)");

    // EV_SYN is implicit but advertising it costs nothing and mirrors the
    // gaming_auto_observe.py reference implementation.
    if (ioctl(fd, UI_SET_EVBIT, EV_SYN) < 0) return fail("uinput_set_evbit_failed", "UI_SET_EVBIT(EV_SYN)");

    // BUS_USB shape: libinput's quirks paths apply to BUS_USB devices; a
    // BUS_VIRTUAL device is more likely to be silently filtered. VID/PID
    // copied from gaming_auto_observe.py — arbitrary but plausible.
    struct uinput_setup usetup;
    memset(&usetup, 0, sizeof(usetup));
    usetup.id.bustype = BUS_USB;
    usetup.id.vendor  = 0x1209;
    usetup.id.product = 0x0bdc;
    usetup.id.version = 0x0001;
    strncpy(usetup.name, "ck3-bridge-observe", sizeof(usetup.name) - 1);

    if (ioctl(fd, UI_DEV_SETUP, &usetup) < 0) return fail("uinput_dev_setup_failed",  "UI_DEV_SETUP");
    if (ioctl(fd, UI_DEV_CREATE)         < 0) return fail("uinput_dev_create_failed", "UI_DEV_CREATE");

    // Wait for the kernel to publish the new input device under /sys, then
    // give libinput a beat to add it. UI_DEV_CREATE returns before the device
    // is fully wired up through the compositor; if we emit events too early
    // they're dropped before reaching CK3.
    char sysname[64] = {0};
    if (ioctl(fd, UI_GET_SYSNAME(sizeof(sysname)), sysname) >= 0 && sysname[0]) {
        char path[160];
        snprintf(path, sizeof(path), "/sys/devices/virtual/input/%s", sysname);
        auto t0 = std::chrono::steady_clock::now();
        for (;;) {
            if (::access(path, F_OK) == 0) break;
            if (std::chrono::steady_clock::now() - t0 > std::chrono::seconds(3)) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    }
    std::this_thread::sleep_for(std::chrono::seconds(1));

    inj.fd = fd;
    if (g_logfile) fprintf(g_logfile,
        "[CK3-Bridge] uinput inject ready: fd=%d sysname=%s\n",
        fd, sysname[0] ? sysname : "(unknown)");
    return true;
}

// Emit one input_event on the uinput fd. Returns true on full-size write.
static bool uinput_emit(int fd, uint16_t type, uint16_t code, int32_t value) {
    struct input_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.type  = type;
    ev.code  = code;
    ev.value = value;
    ssize_t n = ::write(fd, &ev, sizeof(ev));
    return n == sizeof(ev);
}

// Send a click at absolute screen coordinates (x, y). Park the cursor at the
// origin with a saturating negative motion, move to (x, y), then BTN_LEFT
// down/up. Caller must hold inj.mu and have called ensure_uinput_ready first.
bool uinput_click_at_absolute_locked(UInputInjector& inj, int x, int y) {
    // 1. Park cursor at (0, 0). Compositor clamps relative motion at screen
    //    edges, so a single -99999 step saturates regardless of resolution.
    if (!uinput_emit(inj.fd, EV_REL, REL_X, -99999)) return false;
    if (!uinput_emit(inj.fd, EV_REL, REL_Y, -99999)) return false;
    if (!uinput_emit(inj.fd, EV_SYN, SYN_REPORT, 0)) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(20));

    // 2. Move to (x, y) relative to the origin we just parked at.
    if (x != 0 && !uinput_emit(inj.fd, EV_REL, REL_X, x)) return false;
    if (y != 0 && !uinput_emit(inj.fd, EV_REL, REL_Y, y)) return false;
    if (!uinput_emit(inj.fd, EV_SYN, SYN_REPORT, 0)) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(20));

    // 3. Press / release BTN_LEFT.
    if (!uinput_emit(inj.fd, EV_KEY, BTN_LEFT, 1))   return false;
    if (!uinput_emit(inj.fd, EV_SYN, SYN_REPORT, 0)) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(30));
    if (!uinput_emit(inj.fd, EV_KEY, BTN_LEFT, 0))   return false;
    if (!uinput_emit(inj.fd, EV_SYN, SYN_REPORT, 0)) return false;
    return true;
}

}  // namespace

bool do_inject_mouse_click(const char* params_json, std::string* response_out) {
    int x_raw = json_get_int(params_json, "x");
    int y_raw = json_get_int(params_json, "y");
    int button_raw = json_get_int(params_json, "button");
    if (button_raw <= 0) button_raw = 1;  // default left
    if (x_raw < 0 || y_raw < 0) {
        if (response_out) {
            *response_out =
                R"({"success":false,"action":"inject_mouse_click","reason":"x_y_required"})";
        }
        return false;
    }

    XInjector& inj = injector();
    if (!ensure_x_ready(inj)) {
        if (response_out) {
            ResponseBuilder r;
            r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action");  r.value_string("inject_mouse_click");
            r.key("reason");  r.value_string(
                inj.failure_reason ? inj.failure_reason : "x_resolve_failed");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // Serialize concurrent injects — Xlib display objects are not safe for
    // multi-threaded use without XInitThreads(), and we can't call that from
    // here (must be the first Xlib call in the process).
    std::lock_guard<std::mutex> lock(inj.mu);
    int motion_ok = 0, down_ok = 0, up_ok = 0;
    bool success = xtest_click_locked(inj, x_raw, y_raw,
        static_cast<unsigned int>(button_raw), &motion_ok, &down_ok, &up_ok);
    ADLOG("inject_mouse_click: x=%d y=%d button=%d motion=%d down=%d up=%d\n",
          x_raw, y_raw, button_raw, motion_ok, down_ok, up_ok);

    if (response_out) {
        ResponseBuilder r;
        r.begin_object();
        r.key("action"); r.value_string("inject_mouse_click");
        r.key("success"); r.value_bool(success);
        r.key("x"); r.value_int(x_raw);
        r.key("y"); r.value_int(y_raw);
        r.key("button"); r.value_int(button_raw);
        r.key("motion_ok"); r.value_bool(motion_ok != 0);
        r.key("down_ok"); r.value_bool(down_ok != 0);
        r.key("up_ok"); r.value_bool(up_ok != 0);
        r.end_object();
        *response_out = r.take();
    }
    return success;
}

// =============================================================================
// Auto-complete the character-select / multiplayer-lobby Observer flow
// Default coords are the 1920x1080 estimates from
// re/findings/observer_button_coords.md (Random Character button at
// (540, 1015); Observe button at (540, 1060)). Override via params for
// non-default resolutions.
//
// mode="random" (default): click Random Character, picking a random
//   observer-backing character — this is the action that lets the engine
//   progress out of the character-unselected lobby tab.
// mode="observe": click only the Observe toggle (rarely useful on its own;
//   exposed for diagnosis).
// mode="both": click Observe first (set IsObserver=true), then Random
//   Character. Useful when the operator wants to force observer mode
//   before character pick.
//
// method="auto" (default): try XTest first, fall back to uinput on X failure.
// method="x":     XTest only — fail if X is unreachable.
// method="uinput": skip XTest, go straight to /dev/uinput (useful when CK3
//   was launched without DISPLAY/XAUTHORITY and the daemon is calling in
//   from a context that cannot reach an X server).
//
// The uinput path emits raw kernel-level mouse events that would land on
// whatever window is under the cursor, so we gate it on session_state ==
// DORMANT (the lobby/load screen). Callers can override with force=true.
// =============================================================================

bool do_select_observe_default(const char* params_json, std::string* response_out) {
    const char* mode_raw = json_get_string(params_json, "mode");
    std::string mode = (mode_raw && *mode_raw) ? mode_raw : "random";

    const char* method_raw = json_get_string(params_json, "method");
    std::string method = (method_raw && *method_raw) ? method_raw : "auto";
    if (method != "auto" && method != "x" && method != "uinput") {
        if (response_out) {
            *response_out =
                R"({"success":false,"action":"select_observe_default","reason":"bad_method"})";
        }
        return false;
    }

    int x_random  = json_get_int(params_json, "x_random");
    int y_random  = json_get_int(params_json, "y_random");
    int x_observe = json_get_int(params_json, "x_observe");
    int y_observe = json_get_int(params_json, "y_observe");
    if (x_random  <= 0) x_random  = 540;
    if (y_random  <= 0) y_random  = 1015;
    if (x_observe <= 0) x_observe = 540;
    if (y_observe <= 0) y_observe = 1060;

    int delay_ms = json_get_int(params_json, "inter_click_delay_ms");
    if (delay_ms <= 0) delay_ms = 150;

    bool do_observe = (mode == "observe" || mode == "both");
    bool do_random  = (mode == "random"  || mode == "both");
    if (!do_observe && !do_random) {
        if (response_out) {
            *response_out =
                R"({"success":false,"action":"select_observe_default","reason":"bad_mode"})";
        }
        return false;
    }

    // Try X first unless the caller explicitly selected uinput. Sticky-cached
    // inside ensure_x_ready, so a prior failure is fast to re-check.
    XInjector& xinj = injector();
    bool x_ready = (method != "uinput") && ensure_x_ready(xinj);
    const char* x_failure_reason =
        (method != "uinput" && !x_ready)
            ? (xinj.failure_reason ? xinj.failure_reason : "x_resolve_failed")
            : nullptr;

    // method=="x" + X unavailable -> bail without trying uinput.
    if (method == "x" && !x_ready) {
        if (response_out) {
            ResponseBuilder r;
            r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action");  r.value_string("select_observe_default");
            r.key("method");  r.value_string("x");
            r.key("reason");  r.value_string(x_failure_reason);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    bool observe_ok = true, random_ok = true;
    int obs_motion = 0, obs_down = 0, obs_up = 0;
    int rnd_motion = 0, rnd_down = 0, rnd_up = 0;
    std::string used_method;

    if (x_ready) {
        // Existing XTest path — preserve behaviour for the common case.
        std::lock_guard<std::mutex> lock(xinj.mu);
        if (do_observe) {
            observe_ok = xtest_click_locked(xinj, x_observe, y_observe, /*button=*/1,
                                            &obs_motion, &obs_down, &obs_up);
            ADLOG("select_observe_default observe-click (xtest): x=%d y=%d motion=%d down=%d up=%d\n",
                  x_observe, y_observe, obs_motion, obs_down, obs_up);
            if (do_random) {
                std::this_thread::sleep_for(std::chrono::milliseconds(delay_ms));
            }
        }
        if (do_random) {
            random_ok = xtest_click_locked(xinj, x_random, y_random, /*button=*/1,
                                           &rnd_motion, &rnd_down, &rnd_up);
            ADLOG("select_observe_default random-click (xtest): x=%d y=%d motion=%d down=%d up=%d\n",
                  x_random, y_random, rnd_motion, rnd_down, rnd_up);
        }
        used_method = "xtest";
    } else {
        // uinput fallback. Gate on session_state==DORMANT so a stray call in
        // ACTIVE doesn't land a kernel-level click on whatever window is
        // under the cursor. force=true skips the gate for diagnostic use.
        bool force = json_get_bool(params_json, "force", false);
        SessionState sstate = get_session_state();
        if (!force && sstate != SessionState::DORMANT) {
            if (response_out) {
                ResponseBuilder r;
                r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action");  r.value_string("select_observe_default");
                r.key("method");  r.value_string("uinput");
                r.key("reason");  r.value_string("not_in_lobby_state");
                r.key("session_state"); r.value_string(session_state_string());
                if (x_failure_reason) {
                    r.key("x_failure_reason"); r.value_string(x_failure_reason);
                }
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }

        UInputInjector& uinj = uinput_injector();
        if (!ensure_uinput_ready(uinj)) {
            if (response_out) {
                ResponseBuilder r;
                r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action");  r.value_string("select_observe_default");
                r.key("method");  r.value_string("uinput");
                r.key("reason");  r.value_string(
                    uinj.failure_reason ? uinj.failure_reason : "uinput_resolve_failed");
                if (x_failure_reason) {
                    r.key("x_failure_reason"); r.value_string(x_failure_reason);
                }
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }

        std::lock_guard<std::mutex> lock(uinj.mu);
        if (do_observe) {
            observe_ok = uinput_click_at_absolute_locked(uinj, x_observe, y_observe);
            ADLOG("select_observe_default observe-click (uinput): x=%d y=%d ok=%d\n",
                  x_observe, y_observe, observe_ok ? 1 : 0);
            if (do_random) {
                std::this_thread::sleep_for(std::chrono::milliseconds(delay_ms));
            }
        }
        if (do_random) {
            random_ok = uinput_click_at_absolute_locked(uinj, x_random, y_random);
            ADLOG("select_observe_default random-click (uinput): x=%d y=%d ok=%d\n",
                  x_random, y_random, random_ok ? 1 : 0);
        }
        used_method = "uinput";
    }

    bool success = observe_ok && random_ok;
    if (response_out) {
        ResponseBuilder r;
        r.begin_object();
        r.key("action");  r.value_string("select_observe_default");
        r.key("success"); r.value_bool(success);
        r.key("mode");    r.value_string(mode.c_str());
        r.key("method");  r.value_string(used_method.c_str());
        if (x_failure_reason && used_method != "xtest") {
            r.key("x_failure_reason"); r.value_string(x_failure_reason);
        }
        if (do_observe) {
            r.key("observe_clicked"); r.value_bool(observe_ok);
            r.key("x_observe"); r.value_int(x_observe);
            r.key("y_observe"); r.value_int(y_observe);
        }
        if (do_random) {
            r.key("random_clicked"); r.value_bool(random_ok);
            r.key("x_random"); r.value_int(x_random);
            r.key("y_random"); r.value_int(y_random);
        }
        r.end_object();
        *response_out = r.take();
    }
    return success;
}
#endif  // CK3_BRIDGE_DEBUG_VERBS

// =============================================================================
// Set Character AI
// =============================================================================

bool do_set_character_ai(const char* params_json) {
    // ── `< 0` ACCEPTS ZERO, AND ZERO IS NOT A CHARACTER ────────────
    // This was the root of the four faults. All four calls were
    // {"character_id":0,"enabled":true} (from one recorded run's SEALED bundle):
    // 0 is not < 0, so this guard passed it, lookup_character(0) returned
    // something neither null nor the sentinel, and the AI_CHAR_TOGGLE store
    // faulted on the controller derived from it.
    //
    // ELEVEN sites in this file take a character_id from json_get_int. TEN
    // reject zero — eight `<= 0`, and `> 0` at do_send_decision — so
    // "0 is not a character" is the convention of every other call site, and
    // this one was the sole outlier.
    //
    // ABSENCE WAS ALREADY HANDLED, contrary to the first diagnosis, and this is
    // why the fix is `<= 0` and NOT a json_has_key guard. MEASURED against the
    // real helper: json_get_int returns -1 — not 0 — for an absent key, for a
    // null value, and for malformed JSON, all of which `< 0` already refused.
    // Only an explicit 0 (as an int, or as the string "0") ever slipped past.
    // A presence guard here would be a check that cannot fail for the reason it
    // names. json_has_key is used below ONLY to make the REASON accurate, never
    // to decide the verdict.
    const bool cid_present = json_has_key(params_json, "character_id");
    int cid = json_get_int(params_json, "character_id");
    if (cid <= 0) {
        bridge::record_refusal(bridge::RefusalReason::kCharacterIdInvalid);
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] set_character_ai: REFUSING — character_id %s "
            "(parsed %d); 0 is not a character and would reach the "
            "AI_CHAR_TOGGLE store\n",
            cid_present ? "present but not a valid character id" : "absent",
            cid);
        return false;
    }

    bool enabled = json_get_bool(params_json, "enabled", true);

    void* character = lookup_character(static_cast<uint32_t>(cid));
    if (!character || is_sentinel(character)) {
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] set_character_ai: character %d not found\n", cid);
        return false;
    }

    void* ctrl = g_get_ai_ctrl(character);
    // ── `if (ctrl)` IS A NULL TEST, NOT A VALIDITY TEST ────────────
    // AI_CHAR_TOGGLE is five bytes and its whole body is `*(p+0x28) = v` — a
    // STORE. So a non-null-but-invalid controller is not a bad read, it is a
    // WRITE to unmapped memory, and the null check above cannot see it.
    //
    // MEASURED in a pilot: four byte-identical recovered faults,
    // thread=ipc_reader, rip_off 0x4d1f190 == ck3::funcs::AI_CHAR_TOGGLE, with
    // fault_addr - rdi == 0x28 — exactly the documented store, on a controller
    // pointer that was NOT MAPPED. The fault record gave the thread and instruction,
    // The frame word named this call site, and the range check is
    // what revealed the return address lay in the BRIDGE rather than in CK3.
    //
    // Same defect as check_delayed_unpause: `if (idler)` guarding a
    // raw engine deref. A pointer the engine handed back is not thereby a
    // pointer the engine can survive being handed back.
    //
    // PROBED WITH safe_read RATHER THAN is_mapped: process_vm_readv answers
    // "can this byte be touched" without a fault and without a /proc parse, and
    // reading the very field the callee will WRITE is the closest available
    // proxy for whether the write will land. is_mapped would answer about the
    // page, which a freed-and-unmapped object also fails but a reused one
    // passes — this is not a liveness oracle and does not claim to be.
    uint8_t probe = 0;
    const bool ctrl_writable_field_readable =
        ctrl && safe_read_bytes(reinterpret_cast<uintptr_t>(ctrl)
                                    + ck3::ai_ctrl::AI_ENABLED,
                                &probe, 1);
    if (ctrl && !ctrl_writable_field_readable) {
        bridge::record_refusal(bridge::RefusalReason::kAiControllerUnmapped);
        if (g_logfile) fprintf(g_logfile,
            "[CK3-Bridge] set_character_ai: REFUSING — character %d's AI "
            "controller %p is non-null but its AI_ENABLED field is unreadable, "
            "so AI_CHAR_TOGGLE's store would fault\n", cid, ctrl);
        return false;
    }
    if (ctrl_writable_field_readable) {
        g_ai_char_toggle(ctrl, enabled ? 1 : 0);
        if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] Character %d AI %s\n", cid, enabled ? "enabled" : "disabled");
        return true;
    }

    if (g_logfile) fprintf(g_logfile, "[CK3-Bridge] set_character_ai: character %d has no AI controller\n", cid);
    return false;
}

// =============================================================================
// change_realm_law: change a realm law by name
// Uses AddLawToCharacter(char, law, mode, 0). Static RE shows
// the binary's callers pass only two mode values:
//   mode=7 → fire the law's on_pass SCRIPT + the pass notification (used by the
//            default `add_realm_law` console handler + script-effect paths).
//   mode=4 → skip the on_pass script (`add_realm_law_skip_effects`, debug setup).
// CORRECTION (re_write_action_legitimacy_audit.md): mode 7 does NOT deduct the
// prestige/piety cost, does NOT set the ~10yr cooldown, and does NOT run the
// powerful-vassals vote or apply the crown-authority vassal-opinion penalty — it
// is the DEBUG-console path, not the player Change-Law interaction. (The earlier
// add-law modes finding's "cost+cooldown+event" claim was refuted.) So this
// handler is uncosted: it is GATED below for the high-stakes laws (crown authority,
// succession), because no validated costed command path exists (audit §4). mode 4 stays
// available via an explicit `mode` param for harness setup.
// =============================================================================
// Legitimacy gate: crown-authority and succession laws are the high-stakes ones
// whose real cost/cooldown/vote/opinion consequences this uncosted path skips.
// Refuse them unless the caller explicitly opts into the uncosted write (harness).
static bool is_high_stakes_law(const char* law_name) {
    if (!law_name) return false;
    // crown_authority / succession have always routed here. tribal_authority is the
    // tribal-government analogue of crown_authority (group 1 vs group 0): raising it
    // costs prestige (increase_tribal_authority_prestige_cost) + a ~10yr cooldown and
    // applies a vassal-opinion penalty — exactly the kind of change that MUST go
    // through the engine's costed CAddLawCommand pipeline, never the uncosted setter.
    // Without this entry, a law change (law_name=tribal_authority_3) fell through to
    // the illegitimate AddLawToCharacter path (the "cannot enact" failures the agent
    // hit on the feudalize prerequisite — tribal_authority_3 gates
    // convert_whole_realm_to_feudalism_decision).
    return strstr(law_name, "crown_authority")  != nullptr ||
           strstr(law_name, "tribal_authority") != nullptr ||
           strstr(law_name, "succession")       != nullptr;
}
// With the acts of reopened.h open every law goes by the window's own order (CAddLawCommand: CanExecute, then its price and
// cooldown), and the setter, which asks nothing, is left to a harness (force_uncosted with allow_uncosted).
static bool law_goes_by_order(const char* law_name) {
    return acts_reopened() ? law_name && law_name[0] : is_high_stakes_law(law_name);
}
// The UNCOSTED AddLawToCharacter path is illegitimate for high-stakes laws.
// do_change_realm_law now routes high-stakes laws through the COSTED player command
// (dispatch_costed_law_command), so the guard below only refuses the case where the
// caller has explicitly FORCED the uncosted setter (mode!=0 / force_uncosted) on a
// high-stakes law. The default high-stakes path is the costed command = LEGITIMATE.
static bool reject_forced_uncosted_high_stakes_law(const char* law_name, const char* params_json,
                                                   const char* action, std::string* response_out) {
    if (!law_goes_by_order(law_name)) return false;
    // The costed command path is the default for high-stakes laws and is allowed.
    // Only refuse if the caller is FORCING the uncosted AddLawToCharacter setter and
    // has NOT opted into the harness/debug override.
    bool force_uncosted = json_get_bool(params_json, "force_uncosted", false);
    if (!force_uncosted) return false;                                 // costed path → allow
    if (json_get_bool(params_json, "allow_uncosted", false)) return false;  // harness override
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string(action);
        r.key("reason"); r.value_string("high_stakes_law_uncosted");
        r.key("law_name"); r.value_string(law_name);
        r.key("hint"); r.value_string("force_uncosted=true skips prestige cost, the ~10yr cooldown, the powerful-vassals vote, and the vassal-opinion penalty (illegitimate). Drop force_uncosted to use the costed command path, or pass allow_uncosted=true for harness setup.");
        r.end_object();
        *response_out = r.take();
    }
    return true;
}

// ── SPECIFIC law-refusal reason harvesting ────────────────────────────────
// When the CAddLawCommand CanExecute pre-gate (FUN_06e30000) rejects a change, the
// coarse "not_allowed_or_unaffordable" hides WHICH sub-check failed. The CanExecute
// structure (decompiled) is:
//   1. !IsRuler(char)                                  → not_a_ruler
//   2. law+0xb08 >= 10 || !((0x23d>>level)&1)          → not_eligible_yet (tier slot)
//   3. CharacterHasLaw(char,law)                       → already_active
//   4. FUN_06e2fd40(law,char,ctx): three scripted trigger blocks at law+0x230 /
//      +0x3f0 / +0x4d0 (can_pass/can_keep/can_have) — these carry the at_war /
//      cooldown / prerequisite conditions — then an affordability check
//      (FUN_06b8f850: prestige/gold/piety shortfall).
//
// We reproduce checks 1-3 with cheap predicate reads (IsRuler, the level byte,
// CharacterHasLaw) and harvest the specific loc-key from the failing trigger block
// in #4 using the proven loud-failure evaluator (EVAL_WITH_FAILURES → records the
// deepest failing leaf's localization key, same mechanism as the decision-eval's
// dv_extract_failure_key). The raw loc-key (e.g. "FAILED_AT_WAR",
// "LAW_CHANGE_ON_COOLDOWN") is surfaced verbatim in failures[]; we also map it to a
// coarse machine reason where the key is recognized.
//
// Crash-safety: this is a READ-ONLY diagnostic. Each game-fn call is wrapped in the
// watchdog + sigsetjmp protected region (caller arms the fake-RNG scope). On ANY
// fault we leave the reason empty and the caller falls back to the coarse refusal —
// so this can only ADD information, never regress the existing safe refusal path.

// Local std::string reader mirroring dv_read_std_string (libstdc++ dual-abi: ptr at
// +0x0, size at +0x8; SSO when ptr points just past the header). Bounded + safe_read.
static size_t law_read_std_string(uintptr_t str_addr, char* out, size_t out_size) {
    if (!out || out_size == 0) return 0;
    out[0] = '\0';
    uintptr_t data = 0;
    uint64_t  len  = 0;   // game_string_view: the string ABI of the game's build
    if (!game_string_view(str_addr, &data, &len) || len > 256) return 0;
    if (!data || !is_mapped(data)) return 0;
    size_t n = (len < out_size - 1) ? (size_t)len : out_size - 1;
    for (size_t i = 0; i < n; i++) {
        char ch = safe_read<char>(data + i);
        if (ch == '\0') { n = i; break; }
        out[i] = ch;
    }
    out[n] = '\0';
    return n;
}

// A loud-failure loc-key is an UPPERCASE snake key (e.g. "FAILED_AT_WAR"). Filter out
// formatting noise / lowercase tooltip fragments.
static bool law_is_loc_key(const char* s, size_t n) {
    if (n < 3 || n > 80) return false;
    bool seen_alpha = false;
    for (size_t i = 0; i < n; i++) {
        char c = s[i];
        if (c >= 'A' && c <= 'Z') { seen_alpha = true; continue; }
        if (c == '_' || (c >= '0' && c <= '9')) continue;
        return false;  // lowercase / punctuation → not a loc-key
    }
    return seen_alpha;
}

// Harvest the requirement loc-key from a single law scripted-trigger block via the
// engine's loud evaluator (EVAL_WITH_FAILURES). Returns true + fills out_key on a
// recorded failure. Fully crash-net-wrapped; the caller must have armed the fake-RNG
// scope (trigger leaves advance RNG).
static bool law_extract_block_failure(uintptr_t trigger_block, uintptr_t scope_ctx,
                                      char* out_key, size_t out_size) {
    if (!out_key || out_size == 0) return false;
    out_key[0] = '\0';
    if (!trigger_block || !is_mapped(trigger_block)) return false;

    typedef void (*fn_eval_with_failures)(void**, uintptr_t, uintptr_t);
    typedef void (*fn_diag_dtor)(void*);
    auto fn_populate = reinterpret_cast<fn_eval_with_failures>(
        g_base_addr + ck3::trigger_eval_funcs::EVAL_WITH_FAILURES);
    // Destroy with the function the engine's own EVAL_WITH_FAILURES calls, or
    // refuse the extraction (diag_dtor.h); never jump to an unwitnessed address.
    const uintptr_t dtor_addr = bridge::resolve_diag_dtor(g_base_addr, is_mapped_range);
    if (!dtor_addr) {
        static bool s_logged = false;
        if (!s_logged && g_logfile) {
            s_logged = true;
            fprintf(g_logfile, "[CK3-Bridge] law_extract_block_failure: diag dtor not witnessed at EVAL_WITH_FAILURES+0x%llx; "
                    "failure-key extraction refused\n",
                    (unsigned long long)ck3::trigger_eval_funcs::EVAL_WITH_FAILURES_DTOR_CALL);
        }
        return false;
    }
    auto fn_destroy = reinterpret_cast<fn_diag_dtor>(dtor_addr);
    if (!is_mapped(reinterpret_cast<uintptr_t>(fn_populate)) ||
        !is_mapped(reinterpret_cast<uintptr_t>(fn_destroy))) return false;

    void* record = nullptr;
    char buf1[96] = {}; char buf2[96] = {};
    size_t n1 = 0, n2 = 0;

    watchdog_arm(3);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) { g_in_protected_region = false; watchdog_disarm(); return false; }
    try {
        fn_populate(&record, trigger_block, scope_ctx);
        if (record && is_mapped(reinterpret_cast<uintptr_t>(record))) {
            uintptr_t rec = reinterpret_cast<uintptr_t>(record);
            n1 = law_read_std_string(rec + ck3::diag_record::STR1_DATA, buf1, sizeof(buf1));
            n2 = law_read_std_string(rec + ck3::diag_record::STR2_DATA, buf2, sizeof(buf2));
        }
    } catch (...) { n1 = n2 = 0; }
    g_in_protected_region = false;
    watchdog_disarm();

    if (record) {
        watchdog_arm(3);
        g_in_protected_region = true;
        sig = sigsetjmp(g_recovery_point, 1);
        if (sig == 0) { try { fn_destroy(record); operator delete(record); } catch (...) {} }
        g_in_protected_region = false;
        watchdog_disarm();
    }

    const char* pick = nullptr; size_t pick_n = 0;
    if (law_is_loc_key(buf1, n1)) { pick = buf1; pick_n = n1; }
    else if (law_is_loc_key(buf2, n2)) { pick = buf2; pick_n = n2; }
    if (!pick) return false;
    size_t copy_n = (pick_n < out_size - 1) ? pick_n : out_size - 1;
    memcpy(out_key, pick, copy_n);
    out_key[copy_n] = '\0';
    return true;
}

// Map a raw loud-failure loc-key (uppercase) to a coarse machine reason for the
// `reason` field. Unknown keys fall through to "not_eligible_yet" (the key itself is
// still surfaced verbatim in failures[]). Substring-matched (keys are localization
// tokens that vary by version/mod).
static const char* law_reason_from_key(const char* key) {
    if (!key || !key[0]) return nullptr;
    auto has = [&](const char* sub) { return strstr(key, sub) != nullptr; };
    if (has("WAR"))                                  return "at_war";
    if (has("COOLDOWN") || has("RECENTLY") || has("WAIT")) return "cooldown_active";
    if (has("PRESTIGE"))                             return "insufficient_prestige";
    if (has("PIETY"))                                return "insufficient_piety";
    if (has("GOLD"))                                 return "insufficient_gold";
    if (has("PREREQUISITE") || has("REQUIRE") || has("PREVIOUS") || has("LEVEL"))
                                                     return "missing_prerequisite";
    return "not_eligible_yet";
}

// Determine the SPECIFIC reason a law change was rejected by the CanExecute gate.
// Fills *out_reason (coarse machine reason) and up to two raw loc-keys into the
// caller-provided fail_keys[2] buffers. Returns true if a specific reason was found
// (otherwise the caller keeps the coarse "not_allowed_or_unaffordable"). The caller
// must hold the armed fake-RNG scope. char_scope must be a BUILD_SCOPES char scope.
struct LawRefusalDetail {
    const char* reason;          // coarse machine reason, or nullptr
    char key_pass[96];           // raw loc-key from can_pass block
    char key_keep[96];           // raw loc-key from can_keep / can_have block
    bool not_ruler;
    bool already_active;
    bool tier_blocked;
};

static void diagnose_law_refusal(void* actor, uintptr_t law_obj, uintptr_t char_scope,
                                 LawRefusalDetail& d) {
    d.reason = nullptr;
    d.key_pass[0] = d.key_keep[0] = '\0';
    d.not_ruler = d.already_active = d.tier_blocked = false;
    if (!law_obj || !is_mapped(law_obj)) return;

    // 1. IsRuler(char) — cheap predicate (FUN_0674f390, char+0x1b8!=0 read directly,
    //    no game-fn call needed).
    {
        uintptr_t c = reinterpret_cast<uintptr_t>(actor);
        uintptr_t title_data = safe_read<uintptr_t>(c + ck3::character::TITLE_REALM_DATA);
        if (!title_data || !is_mapped(title_data)) {
            d.not_ruler = true;
            d.reason = "not_a_ruler";
            return;
        }
    }

    // 2. Tier slot: law+0xb08 must be < 10 and bit set in 0x23d. (Mirrors CANEXEC.)
    {
#if defined(_WIN32)
        // +0xB10 on Windows (ck3_offsets_win.h struct_layout::REALM_LAW_PASS_SLOT:
        // the inlined slot test reads [law+0xB10], levels 0..9 through a jump table = mask 0x23d)
        uint8_t level = safe_read<uint8_t>(law_obj + ck3_win::struct_layout::REALM_LAW_PASS_SLOT);
#elif defined(CK3_TARGET_1_21_2)   // the gate 0x7058a30 reads the slot at +0x8e0 and lets slot 1 through too
        uint8_t level = safe_read<uint8_t>(law_obj + ::funcs::LAW_PASS_SLOT);
#else
        uint8_t level = safe_read<uint8_t>(law_obj + 0xb08);
#endif
#ifdef CK3_TARGET_1_21_2
        bool slot_ok = (level < 10) && (((0x23fUL >> (level & 0x3f)) & 1) != 0);
#else
        bool slot_ok = (level < 10) && (((0x23dUL >> (level & 0x3f)) & 1) != 0);
#endif
        if (!slot_ok) {
            d.tier_blocked = true;
            d.reason = "not_eligible_yet";
            // keep scanning trigger blocks below for a more specific key
        }
    }

    // 3. CharacterHasLaw(char,law) — already active? (FUN_068839a0). Wrapped in the
    //    crash net since it is a game-fn call. CHARACTER_HAS_LAW_ENTRY corrects the
    //    legacy CHARACTER_HAS_LAW offset (which lands mid-function).
    {
        auto has_law = reinterpret_cast<char(*)(void*, void*)>(
            bridge::game_fn(ck3::funcs::CHARACTER_HAS_LAW_ENTRY));
        if (is_mapped(reinterpret_cast<uintptr_t>(has_law))) {
            volatile char active = 0;
            watchdog_arm(2);
            g_in_protected_region = true;
            int sig = sigsetjmp(g_recovery_point, 1);
            if (sig == 0) {
                try { active = has_law(actor, reinterpret_cast<void*>(law_obj)); }
                catch (...) { active = 0; }
            }
            g_in_protected_region = false;
            watchdog_disarm();
            if (active) {
                d.already_active = true;
                d.reason = "already_active";
                return;
            }
        }
    }

    // 4. Harvest the specific failing loc-key from the law's scripted trigger blocks
    //    (can_pass @+0x230, can_keep/can_have @+0x3f0 and +0x4d0). The first block to
    //    yield a loud-failure key wins for the coarse reason; both are surfaced raw.
    // The scripted-trigger-block harvest (EVAL_WITH_FAILURES over the
    // law's can_pass/can_keep/can_have blocks) HUNG the game thread on a live at-war
    // law-refusal (SIGALRM masked → uncatchable → hard crash). GATED OFF by default; the cheap sub-checks above
    // (not_a_ruler / not_eligible_yet / already_active) plus the at-war pre-check in
    // do_change_realm_law provide the reason safely. Set the env opt-in to re-enable for
    // bounded RE of the hang.
#ifdef CK3_TARGET_1_21_2   // the blocks' places are those of the pinned build: never read here
    constexpr bool kLawHarvestEnabled = false;
#else
    static const bool kLawHarvestEnabled = (getenv("CK3_LAW_TRIGGER_HARVEST") != nullptr);
#endif
    if (char_scope && kLawHarvestEnabled) {
        law_extract_block_failure(law_obj + 0x230, char_scope, d.key_pass, sizeof(d.key_pass));
        if (!law_extract_block_failure(law_obj + 0x3f0, char_scope, d.key_keep, sizeof(d.key_keep)))
            law_extract_block_failure(law_obj + 0x4d0, char_scope, d.key_keep, sizeof(d.key_keep));

        const char* mapped = nullptr;
        if (d.key_pass[0]) mapped = law_reason_from_key(d.key_pass);
        if (!mapped && d.key_keep[0]) mapped = law_reason_from_key(d.key_keep);
        if (mapped) d.reason = mapped;  // a trigger key beats the generic tier reason
    }
}

// Dispatch the COSTED player Change-Realm-Law command (CAddLawCommand) for an
// EXPLICIT actor. Uses the command-dispatch template (as do_maa_recruit): build the typed
// CJominiCommandBase command via its ctor, stamp the actor char id (+0x20) and law
// object (+0x28), then prepare (vtable[9]) + GAME_COMMAND_DISPATCH(mgr,&cmd,0xe,0).
// The engine's command pipeline runs CanExecute (cost/cooldown/vote/eligibility) then
// Execute, applying the prestige cost + ~10yr cooldown + powerful-vassals vote +
// vassal-opinion penalty natively.
//
// ── ROOT-CAUSE FIX (2026-06-21) ────────────────────────────────────────────
// The previous live attempt HARD-CRASHED because the recorded ADD_LAW_COMMAND_* header
// offsets were 0x100000 TOO HIGH (image VAs stored as header offsets). At runtime
// `g_base_addr + 0x067cd2f0` landed inside FUN_068cd200 — a generic hashmap-INSERT
// routine — so calling it with command-shaped args smashed the stack (uncatchable by
// the SIGSEGV net). The real CAddLawCommand ctor is FUN_067cd2f0 (image), header
// 0x066cd2f0. The offsets are now corrected (verified: func_at is_entry:true +
// decompile + live vtable read from the core dump). With the correct ctor this path is
// structurally identical to the command-dispatch template do_maa_recruit uses.
//
// SAFETY PRE-GATE: before prepare/dispatch we run the command's own CanExecute (vt[7]
// wrapper FUN_067cd410 → CANEXEC FUN_06e30000) SYNCHRONOUSLY under the crash net with a
// null ctx. CanExecute returns nonzero iff the change is eligible+affordable (IsRuler +
// law-group-level bitmask + !CharacterHasLaw + scripted cost eval). If it returns 0 we
// REFUSE cleanly and NEVER reach Execute — so an ineligible/unaffordable change cannot
// trip a fault in the apply path. out_eligible reports the gate result to the caller.
//
// Crash-safety: armed RNG scope (CanExecute's cost eval + Execute's on_pass effect may
// advance RNG → same RandomScopeManager null-deref class as war/lifestyle) + watchdog +
// sigsetjmp protected region, with RNG restore + region/watchdog teardown on EVERY path.
// An engine object's virtual destructor (vtable slot 1), its vtable and slot read
// through safe_read (G-raw): one that cannot be read is not called. Runs
// under the caller's watchdog and sigsetjmp.
static void engine_virtual_dtor(void* obj) {
    const uintptr_t vt = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(obj));
    const uintptr_t dtor = vt ? safe_read<uintptr_t>(vt + sizeof(void*)) : 0;
    if (dtor) reinterpret_cast<void (*)(void*)>(dtor)(obj);
}

#if defined(_WIN32)
// A CGameCommand the bridge builds in a stack buffer on MSVC, where the engine
// inlines every command constructor (re/findings/windows/re_win2_veto_events.md §4). The
// layout is the Linux one (the clones copy +0x8 byte, +0xC, +0x10, +0x14, then both
// vtables and the class's fields at the Linux offsets); the slots are MSVC's:
//   primary [0] scalar deleting destructor (this, flags): 0 = destroy in place, 1 = free
//   primary [6] CanExecute(this, why) -> al (Linux vt[7])
//   helper (+0x18) [1] Execute(helper this) (Linux calls the body with the primary this)
// Each class's slots are read off its own RTTI vtable in ck3_offsets_win.h.
// The slots are read through safe_read (G-raw): a slot that does not read is a 0 that faults
// inside the caller's guarded region, never a jump through a raw load.
static uintptr_t win_cmd_slot(const uint8_t* cmd, size_t sub, size_t slot) {
    const uintptr_t vt = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(cmd) + sub);
    return vt ? safe_read<uintptr_t>(vt + slot * 8) : 0;
}
static bool win_cmd_can_execute(uint8_t* cmd, void* why = nullptr) {
    return reinterpret_cast<bridge::EngineBoolFn<void*, void*>>(win_cmd_slot(cmd, 0, 6))(cmd, why);
}
static void win_cmd_execute(uint8_t* cmd) {
    reinterpret_cast<void (*)(void*)>(win_cmd_slot(cmd, 0x18, 1))(cmd + 0x18);
}
static void win_cmd_destroy(uint8_t* cmd) {
    reinterpret_cast<void* (*)(void*, uint32_t)>(win_cmd_slot(cmd, 0, 0))(cmd, 0);
}
#endif

static bool dispatch_costed_law_command(void* actor, uintptr_t law_obj,
                                        bool* out_crashed, bool* out_eligible) {
    if (out_crashed)  *out_crashed = false;
    if (out_eligible) *out_eligible = true;
    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);  // FULL engine id

    auto dispatch = reinterpret_cast<void(*)(void*, void*, int, int)>(
        bridge::game_fn(ck3::funcs::GAME_COMMAND_DISPATCH));
#if !defined(_WIN32)
#ifdef CK3_TARGET_1_21_2
    // CChangeLawCommand took CAddLawCommand's place: (cmd, whose law, who acts, law, kind). Kind 0 passes the law
    // at the ruler's own word, and its CanExecute refuses when his vassals may block it; 1 calls a vote; 2 is free.
    auto ctor = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, uintptr_t, int)>(
        bridge::game_fn(::funcs::CHANGE_LAW_CMD_CTOR));
#else
    auto ctor = reinterpret_cast<void(*)(void*)>(bridge::game_fn(ck3::funcs::ADD_LAW_COMMAND_CTOR));
#endif
    auto base_dtor = reinterpret_cast<void(*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));  // FUN_0765b650
#endif

    uint8_t cmd[0x48]; memset(cmd, 0, sizeof(cmd));
    void* out_a = nullptr;
    void* out_b = nullptr;

    // Arm RNG scope BEFORE sigsetjmp so the crash branch can restore it.
    uint64_t saved_rng = 0;
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        if (out_crashed) *out_crashed = true;
        ADLOG("change_realm_law(costed): crashed during command dispatch\n");
        return false;
    }

    bool dispatched = false;
#if defined(_WIN32)
    // The same command on MSVC (ck3_offsets_win.h funcs::ADD_LAW_CMD_VTABLE and
    // re/findings/windows/re_win2_veto_events.md). MSVC inlines the constructor at every
    // use (no copy to call): the base fields are the zeroed buffer (+0x8 byte, +0xC, +0x14,
    // as the engine's own inlined copies store them), then both vtables, the actor at
    // +0x20 and the CLaw* at +0x28 (the clone [8] copies exactly these). Slots, read off
    // the MSVC vtable: [6] CanExecute(cmd, ctx) -> al (the Linux vt[7] body: the actor
    // through CharacterDB, then the law gate with a null-checked ctx), [8] the clone as a
    // member (this = source, out) -> out, [0] the scalar deleting destructor (this, flags).
    // The dispatch takes the clone by value (MSVC: the callee destroys it), so the slot is
    // empty after it; the stack command gets vt[0](cmd, 0), its non-freeing destructor.
    try {
#ifdef CK3_TARGET_1_21_2   // CChangeLawCommand: whose law, who acts, the law, kind 0 (as the Linux branch below)
        reinterpret_cast<void (*)(void*, uint32_t, uint32_t, uintptr_t, int)>(
            bridge::game_fn(::funcs::CHANGE_LAW_CMD_CTOR))(cmd, actor_id, actor_id, law_obj, 0);
#else
        *reinterpret_cast<uintptr_t*>(cmd) = g_base_addr + ck3::funcs::ADD_LAW_CMD_VTABLE;
        *reinterpret_cast<uintptr_t*>(cmd + 0x18) = g_base_addr + ck3_win::funcs::ADD_LAW_CMD_VTABLE2;
        *reinterpret_cast<uint32_t*>(cmd + 0x20) = actor_id;     // CAddLawCommand char id
        *reinterpret_cast<uintptr_t*>(cmd + 0x28) = law_obj;     // CAddLawCommand CLaw*
#endif
        void** vt = *reinterpret_cast<void***>(cmd);
        auto destroy = reinterpret_cast<void* (*)(void*, uint32_t)>(vt[0]);
        auto can_exec = reinterpret_cast<bridge::EngineBoolFn<void*, void*>>(vt[6]);
        if (!can_exec(cmd, nullptr)) {
            if (out_eligible) *out_eligible = false;
            destroy(cmd, 0);
            if (rng_armed) restore_fake_random_scope(saved_rng);
            g_in_protected_region = false; watchdog_disarm();
            ADLOG("change_realm_law(costed): CanExecute rejected (ineligible/unaffordable)\n");
            return false;
        }
        auto clone = reinterpret_cast<void** (*)(void*, void**)>(vt[8]);
        clone(cmd, &out_b);
        dispatch(reinterpret_cast<void*>(g_base_addr + ck3::globals::COMMAND_DISPATCH_MGR), &out_b, 0xe, 0);
        if (out_b) {   // never on the measured dispatch; a leak beats a jump through a bad slot
            uintptr_t ovt = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(out_b));
            uintptr_t od = ovt ? safe_read<uintptr_t>(ovt) : 0;
            if (od && is_mapped(od)) reinterpret_cast<void* (*)(void*, uint32_t)>(od)(out_b, 1);
        }
        destroy(cmd, 0);
        dispatched = true;
    } catch (...) {
        ADLOG("change_realm_law(costed): exception during command dispatch\n");
        dispatched = false;
    }
    (void)out_a;
#else
    try {
        // Build the command (sets both vtables + char=-1/law=sentinel), then stamp
        // the explicit actor id and the chosen law object.
#ifdef CK3_TARGET_1_21_2
        ctor(cmd, actor_id, actor_id, law_obj, 0);
#else
        ctor(cmd);
        *reinterpret_cast<uint32_t*>(cmd + 0x20) = actor_id;     // CAddLawCommand char id
        *reinterpret_cast<uintptr_t*>(cmd + 0x28) = law_obj;     // CAddLawCommand CLaw*
#endif

        void** vt = *reinterpret_cast<void***>(cmd);             // cmd[0] = vtable

        // ── SAFETY PRE-GATE: CanExecute (vt[7], vtable+0x38) with null ctx ──────────
        // Returns nonzero iff eligible+affordable. On 0 we refuse without dispatching,
        // so the (potentially crash-prone) Execute path is never reached for an
        // ineligible change.
        // CJominiCommand's vt[7] returns a C++ bool: AL only (engine_bool.h:
        // the create-title override of this slot read a refusal as a pass).
        auto can_exec = reinterpret_cast<bridge::EngineBoolFn<void*, void*>>(vt[7]);  // FUN_067cd410(cmd,ctx)
        const bool eligible = can_exec(cmd, nullptr);
        if (!eligible) {
            if (out_eligible) *out_eligible = false;
            base_dtor(cmd);
            if (rng_armed) restore_fake_random_scope(saved_rng);
            g_in_protected_region = false; watchdog_disarm();
            ADLOG("change_realm_law(costed): CanExecute rejected (ineligible/unaffordable)\n");
            return false;
        }

        auto prepare = reinterpret_cast<void*(*)(void*, void*)>(vt[9]);  // vtable+0x48
        prepare(&out_a, cmd);
        out_b = out_a; out_a = nullptr;
        dispatch(reinterpret_cast<void*>(g_base_addr + ck3::globals::COMMAND_DISPATCH_MGR),
                 &out_b, 0xe, 0);
        // Cleanup: virtual dtor (vtable+8) on out holders, then base dtor on cmd.
        // (G-raw): the holder's vtable and its slot through safe_read; a
        // holder whose vtable cannot be read is left alone (a leak, not a jump).
        if (out_b) engine_virtual_dtor(out_b);
        if (out_a) engine_virtual_dtor(out_a);
        base_dtor(cmd);
        dispatched = true;
    } catch (...) {
        ADLOG("change_realm_law(costed): exception during command dispatch\n");
        dispatched = false;
    }
#endif
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();
    return dispatched;
}

// Read a character's prestige (core_data+0x130, int64 fixed-point /100000). 0 if unlanded.
static int64_t read_char_prestige_fp(void* actor) {
    if (!actor) return 0;
    uintptr_t core = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::REALM_DATA);
    if (!core || !is_mapped(core)) return 0;
    return safe_read<int64_t>(core + ck3::core_data::PRESTIGE);
}

bool do_change_realm_law(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("change_realm_law", response_out);   // A fault after the commit marks the reply degraded
    const char* law_name = json_get_string(params_json, "law_name");
    if (!law_name || !law_name[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"change_realm_law","reason":"missing_law_name"})";
        return false;
    }
    // ── High-stakes (crown_authority_*, *succession*) law routing ────────
    // The COSTED player command path (CAddLawCommand → GAME_COMMAND_DISPATCH) is the
    // LEGITIMATE applier: the engine pipeline runs CanExecute (eligibility + scripted
    // affordability) then Execute, applying the prestige cost + ~10yr cooldown +
    // powerful-vassals vote + vassal-opinion penalty natively.
    //
    // The earlier hard-crash was a 0x100000 offset error (the ctor offset resolved to
    // a hashmap-insert routine, not the command ctor). Fixed 2026-06-21: the corrected
    // ADD_LAW_COMMAND_* offsets make this path structurally identical to the proven
    // command-dispatch template, and a CanExecute pre-gate refuses ineligible/
    // unaffordable changes before they ever reach Execute. So high-stakes laws now
    // DEFAULT to the costed path (legitimate). Flags:
    //   - default (high-stakes) → costed command (CanExecute-gated, costs applied)
    //   - force_uncosted=true (+ allow_uncosted=true, harness) → legacy uncosted setter
    //   - disable_costed_dispatch=true → opt OUT of the costed path (honest refusal,
    //     for rollback if the costed path is found unsafe on a given save)
    bool force_uncosted   = json_get_bool(params_json, "force_uncosted", false);
    bool disable_costed   = json_get_bool(params_json, "disable_costed_dispatch", false);
    bool use_costed = law_goes_by_order(law_name) && !force_uncosted && !disable_costed;

    if (law_goes_by_order(law_name) && !use_costed) {
        if (force_uncosted) {
            // explicit uncosted setter for high-stakes — harness only
            if (reject_forced_uncosted_high_stakes_law(law_name, params_json, "change_realm_law", response_out))
                return false;
        } else {
            // disable_costed_dispatch=true → honest refusal (rollback escape hatch)
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("change_realm_law");
                r.key("reason"); r.value_string("high_stakes_law_costed_path_disabled");
                r.key("law_name"); r.value_string(law_name);
                r.key("hint"); r.value_string("disable_costed_dispatch=true opts out of the legitimate costed command path; drop it to use the costed CAddLawCommand (cost+cooldown+vote+opinion), or pass force_uncosted=true + allow_uncosted=true for harness uncosted setup.");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    // Optional mode override. Default 7 = full effects; 4 is the
    // only other value observed in the binary (debug/skip-effects path).
    int mode = json_get_int(params_json, "mode");
    if (mode < 0) mode = 7;
    if (mode != 4 && mode != 7) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("change_realm_law");
            r.key("reason"); r.value_string("invalid_mode");
            r.key("hint"); r.value_string("mode must be 7 (default, full effects) or 4 (skip effects)");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "change_realm_law", response_out)) return false;
    if (!actor) {
        if (response_out) *response_out = R"({"success":false,"action":"change_realm_law","reason":"no_actor"})";
        return false;
    }

    // Verify actor is a ruler
    uintptr_t c = reinterpret_cast<uintptr_t>(actor);
    uintptr_t title_data = safe_read<uintptr_t>(c + ck3::character::TITLE_REALM_DATA);
    if (!title_data || !safe_ptr(title_data)) {
        if (response_out) *response_out = R"({"success":false,"action":"change_realm_law","reason":"not_a_ruler"})";
        return false;
    }

    // Look up law by name in the realm law DB
    uintptr_t db_ptr = safe_read_offset<uintptr_t>(ck3::globals::REALM_LAW_DB);
    if (!db_ptr || !safe_ptr(db_ptr)) {
        if (response_out) *response_out = R"({"success":false,"action":"change_realm_law","reason":"realm_law_db_not_found"})";
        return false;
    }

    // Walk the law pointer array to find the law by name.
    // NOTE: LAW_LOOKUP_BY_NAME (0x06c332c0) is a bad offset — it points into a
    // destructor (FUN_06d331b0), not a lookup function. Calling it with
    // (db, name, len) executes destructor code and SIGSEGVs. Use direct array
    // iteration instead, which is safe and avoids calling any game functions for
    // the lookup step.
    uintptr_t law_array = safe_read<uintptr_t>(db_ptr + ck3::realm_law_db::LAW_PTR_ARRAY);
    uint32_t law_count = safe_read<uint32_t>(db_ptr + ck3::realm_law_db::LAW_COUNT);
    if (!law_array || !safe_ptr(law_array) || law_count == 0 || law_count > 1000) {
        if (response_out) *response_out = R"({"success":false,"action":"change_realm_law","reason":"realm_law_db_corrupt"})";
        return false;
    }

    uintptr_t law_obj_addr = 0;
    size_t name_len = strlen(law_name);
    for (uint32_t i = 0; i < law_count; i++) {
        uintptr_t law_ptr = safe_read<uintptr_t>(law_array + i * 8);
        if (!law_ptr || !safe_ptr(law_ptr)) continue;
        std::string entry_name = ad_read_std_string(law_ptr + ck3::realm_law_entry::LAW_NAME);
        if (entry_name.size() == name_len && entry_name == law_name) {
            law_obj_addr = law_ptr;
            break;
        }
    }

    if (!law_obj_addr) {
        ADLOG("change_realm_law: law '%s' not found in DB\n", law_name);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("change_realm_law");
            r.key("reason"); r.value_string("law_not_found");
            r.key("law_name"); r.value_string(law_name);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("change_realm_law", response_out);
    void* law_obj = reinterpret_cast<void*>(law_obj_addr);

    // ── COSTED player command path (legitimate) ──────────────────────────
    // For high-stakes laws (default) or any law with costed=true, dispatch the
    // engine's CAddLawCommand through the player command queue. The engine applies
    // the prestige cost + ~10yr cooldown + powerful-vassals vote + vassal-opinion
    // penalty. We read prestige before/after as a legitimacy witness.
    if (use_costed) {
        // CRASH-SAFETY: a ruler AT WAR cannot legitimately change a high-stakes
        // realm law, and invoking the costed CanExecute / trigger-harvest in that state
        // has hung the game thread (scripted trigger eval runs with SIGALRM masked →
        // no watchdog can bound it → eventual hard crash). Detect at-war via a CHEAP
        // direct read (title_realm WAR_REF_ARRAY count, same as observation.cpp) and
        // refuse with the specific reason BEFORE any engine call. Covers the common
        // campaign case (aggressive conquerors are usually at war) crash-free.
        {
            uintptr_t ac = reinterpret_cast<uintptr_t>(actor);
            uintptr_t tr = safe_read<uintptr_t>(ac + ck3::character::TITLE_REALM_DATA);
            if (tr && is_mapped(tr)) {
                int32_t wc = safe_read<int32_t>(tr + ck3::title_realm::WAR_REF_ARRAY + pdx_array::COUNT);
                if (wc > 0 && wc < 1000) {
                    if (response_out) {
                        ResponseBuilder r; r.begin_object();
                        r.key("success"); r.value_bool(false);
                        r.key("action"); r.value_string("change_realm_law");
                        r.key("reason"); r.value_string("at_war");
                        r.key("law_name"); r.value_string(law_name);
                        r.key("active_wars"); r.value_int(wc);
                        r.key("hint"); r.value_string("this library does not change a realm law (crown authority, succession) while the ruler is at war: a rule of its own, not one read from the game. When his wars are over, ask again.");
                        r.end_object();
                        *response_out = r.take();
                    }
                    return false;
                }
            }
        }
        // Scope latch, guarded HERE rather than inside
        // dispatch_costed_law_command: that helper reports through out-params
        // (out_crashed / out_eligible) and the caller turns them into specific
        // responses, so a refusal from inside would have to borrow one of those
        // meanings and would reach the seat as "crashed" or "not eligible" —
        // both false. The caller owns the response, so the caller refuses.
        if (bridge::scope_latched()) {
            bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
            if (response_out) *response_out = bridge::scope_latched_refusal_json("change_realm_law");
            return false;
        }
        int64_t prestige_before = read_char_prestige_fp(actor);
        // (G-commit): the at-war guard and the prestige witness read
        // after the decision above. A war count that faulted reads 0 and would
        // skip the at-war refusal (the costed path at war hangs the game
        // thread), so a fault in them refuses here, before the engine is touched.
        if (safe_read_had_fault()) return answer_memory_access_fault("change_realm_law", response_out);
        bool crashed = false;
        bool eligible = true;
        bool dispatched = dispatch_costed_law_command(actor, law_obj_addr, &crashed, &eligible);
        int64_t prestige_after = read_char_prestige_fp(actor);
        if (crashed) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("change_realm_law");
                r.key("reason"); r.value_string("crashed_during_execution");
                r.key("law_name"); r.value_string(law_name);
                r.key("path"); r.value_string("costed_command");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
        if (!eligible) {
            // CanExecute pre-gate refused: ineligible (not ruler / wrong CA tier /
            // already has law) or unaffordable (scripted cost). Clean refusal — Execute
            // was never reached, so no state changed and no crash risk.
            //
            // Harvest the SPECIFIC reason so the agent can plan around the gate.
            // diagnose_law_refusal reproduces the CanExecute sub-checks (read-only) and
            // pulls the failing trigger block's loud-failure loc-key. Fully crash-net-
            // wrapped; on any fault it leaves reason=nullptr and we keep the coarse key.
            LawRefusalDetail detail;
            // Scope latch: this block is a READ-ONLY ENRICHMENT of a
            // refusal that has ALREADY been decided — the law change is not
            // happening either way, and `reason` below falls back to the
            // coarse key on its own. So when latched we skip it and make NO
            // engine call at all, rather than refusing: a latch refusal here
            // would REPLACE a correct, specific law-refusal reason with a
            // reason about the bridge, which is strictly worse for the seat
            // and buys no safety. Same shape as the war-validity rule (skip the
            // optional step), and unlike 1989 nothing here mutates.
            if (bridge::scope_latched()) {
                bridge::g_law_diagnostic_skipped_latched.fetch_add(
                    1, std::memory_order_relaxed);
            } else {
                // Build a character scope for the trigger-block diagnostic and arm the
                // fake-RNG scope (trigger leaves advance RNG → null-deref otherwise).
                bridge::CharacterScope scope;
                const uint32_t scope_id = char_get_id(actor);
                uint64_t saved_rng = 0;
                bool rng_armed = arm_fake_random_scope(&saved_rng);
                if (bridge::CharacterScope::scope_can_be_made(g_base_addr, [](uintptr_t p) { return is_mapped(p); })) {
                    watchdog_arm(3);
                    g_in_protected_region = true;
                    if (sigsetjmp(g_recovery_point, 1) == 0) { make_character_scope(scope, g_base_addr, actor, scope_id); }
                    g_in_protected_region = false;
                    watchdog_disarm();
                }
                diagnose_law_refusal(actor, law_obj_addr, scope.made ? scope.ptr() : 0, detail);
                watchdog_arm(3);
                g_in_protected_region = true;
                if (sigsetjmp(g_recovery_point, 1) == 0) { unmake_character_scope(scope, g_base_addr); }
                g_in_protected_region = false;
                watchdog_disarm();
                if (rng_armed) restore_fake_random_scope(saved_rng);
            }

            const char* reason = detail.reason ? detail.reason : "not_allowed_or_unaffordable";
            ADLOG("change_realm_law(costed): CanExecute refused law '%s' for char %u — reason=%s key_pass='%s' key_keep='%s'\n",
                  law_name, char_get_id(actor) & 0xFFFFFF, reason, detail.key_pass, detail.key_keep);
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("change_realm_law");
                r.key("reason"); r.value_string(reason);
                // failures[]: the raw engine loud-failure loc-keys (most specific signal).
                r.key("failures"); r.begin_array();
                if (detail.not_ruler)      r.value_string("NOT_A_RULER");
                if (detail.already_active) r.value_string("LAW_ALREADY_ACTIVE");
                if (detail.tier_blocked)   r.value_string("TIER_PREREQUISITE_NOT_MET");
                if (detail.key_pass[0])    r.value_string(detail.key_pass);
                if (detail.key_keep[0])    r.value_string(detail.key_keep);
                r.end_array();
                r.key("law_name"); r.value_string(law_name);
                r.key("path"); r.value_string("costed_command");
                r.key("character_id"); r.value_uint(char_get_id(actor) & 0xFFFFFF);
                r.key("prestige_fp"); r.value_int(prestige_before);
                r.key("reason_detail_confidence"); r.value_string("medium");  // trigger-key harvest
                r.key("hint"); r.value_string("the engine's CanExecute gate rejected this change. `reason` is the specific blocker (at_war / cooldown_active / insufficient_prestige / missing_prerequisite / not_eligible_yet / already_active / not_a_ruler); `failures[]` carries the raw engine loc-keys. If reason is generic, the gate is affordability or an unmapped scripted prerequisite.");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
        ADLOG("change_realm_law(costed): dispatched law '%s' for char %u (prestige %lld->%lld)\n",
              law_name, char_get_id(actor) & 0xFFFFFF,
              (long long)prestige_before, (long long)prestige_after);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(dispatched);
            r.key("action"); r.value_string("change_realm_law");
            r.key("law_name"); r.value_string(law_name);
            r.key("path"); r.value_string("costed_command");
            r.key("dispatched"); r.value_bool(dispatched);
            r.key("character_id"); r.value_uint(char_get_id(actor) & 0xFFFFFF);
            r.key("prestige_before_fp"); r.value_int(prestige_before);
            r.key("prestige_after_fp"); r.value_int(prestige_after);
            // The engine validates+applies on a tick; the change (and cost deduction)
            // may land on the next unpaused tick rather than synchronously. Poll
            // query_realm_laws / query_character to confirm. CanExecute silently drops
            // an ineligible change (no crash) — confirm by re-querying laws.
            r.key("note"); r.value_string("engine applies cost/cooldown/vote on a tick; poll query_realm_laws + prestige to confirm. ineligible changes are silently dropped by CanExecute.");
            r.end_object();
            *response_out = r.take();
        }
        return dispatched;
    }

    // ── Legacy UNCOSTED setter path (non-high-stakes laws, or force_uncosted) ────
    // The costed path above runs on Windows; this setter has no Windows anchor
    // yet. Refuse it by value (win_anchor_refusal.h: never true on Linux) before the call.
    if (bridge::win_anchor::rva_unmapped(ck3::funcs::ADD_REALM_LAW)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("change_realm_law");
            r.key("reason"); r.value_string("not_on_windows");
            r.key("missing_anchor"); r.value_string("funcs::ADD_REALM_LAW");
            r.key("law_name"); r.value_string(law_name);
            r.key("detail"); r.value_string(
                "the uncosted law setter has no Windows address in this build; crown, tribal authority and "
                "succession laws take the costed command path, which does; nothing was sent to the game");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    // Use AddLawToCharacter: fn(char, law, mode, extra)
    using fn_add_law = void(*)(void*, void*, int, int);
    auto add_law = reinterpret_cast<fn_add_law>(bridge::game_fn(ck3::funcs::ADD_REALM_LAW));

    // AddLawToCharacter with mode=7 fires the law-pass EFFECT/EVENT, which advances
    // RNG via random_in_scope → the RandomScopeManager null-deref crash (same as
    // war/council/lifestyle). Fabricate a fake RNG scope bound to this thread around
    // the call. Arm BEFORE sigsetjmp so the crash branch restores it — else a
    // SIGSEGV leaves the game thread wedged. (20260614: missing-RNG-scope was the
    // `crashed_during_execution` cause; harden = restore-on-crash.)
    uint64_t saved_rng = 0;
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("change_realm_law");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(3);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        ADLOG("change_realm_law: crashed during execution for law '%s'\n", law_name);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("change_realm_law");
            r.key("reason"); r.value_string("crashed_during_execution");
            r.key("law_name"); r.value_string(law_name);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    bool success = false;
    try {
        // mode is 7 (default, full effects) or 4 (skip effects).
        add_law(actor, law_obj, mode, 0);
        success = true;
        ADLOG("change_realm_law: applied law '%s' mode=%d to char %u\n",
              law_name, mode, char_get_id(actor) & 0xFFFFFF);
    } catch (...) {
        ADLOG("change_realm_law: exception during execution for law '%s'\n", law_name);
        success = false;
    }
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(success);
        r.key("action"); r.value_string("change_realm_law");
        r.key("law_name"); r.value_string(law_name);
        r.key("mode"); r.value_int(mode);
        if (success) {
            r.key("character_id"); r.value_uint(char_get_id(actor) & 0xFFFFFF);
        } else {
            r.key("reason"); r.value_string("execution_failed");
        }
        r.end_object();
        *response_out = r.take();
    }
    return success;
}

// =============================================================================
// Pre-Validate War — check PDXScript conditions before dispatch
// =============================================================================
// Pure memory reads + IS_IMPRISONED function call. No game thread needed.
// Checks conditions A1–A13 and R1–R4 from is_valid_showing_failures_only.
// Returns a JSON list of pass/fail results for each checkable condition.

// character_has_raised_armies: mirror of PDXScript `has_raised_armies`.
// Iterates the global army enumeration, filters by owner, returns true on
// the first owner_link whose troop_count > 0. Pattern matches do_query_armies.
// Out-params (optional, for debug detail): total army count owned, max troops.
static bool character_has_raised_armies(uint32_t actor_char_id,
                                        int* out_owned_armies,
                                        int* out_max_troops) {
    int owned = 0;
    int max_troops = 0;

    using fn_army_enum = uintptr_t(*)(uintptr_t);
    auto army_enum = reinterpret_cast<fn_army_enum>(
        bridge::game_fn(ck3::funcs::ARMY_ENUM_SUB));
    uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::ARMY_ENUM_ENTRY);
    if (!gs) {
        if (out_owned_armies) *out_owned_armies = 0;
        if (out_max_troops) *out_max_troops = 0;
        return false;
    }
    uintptr_t sub = army_enum(gs);
    if (!sub) {
        if (out_owned_armies) *out_owned_armies = 0;
        if (out_max_troops) *out_max_troops = 0;
        return false;
    }

    uintptr_t id_array = safe_read<uintptr_t>(sub + ck3::army_enum::ID_ARRAY_PTR);
    int32_t id_count = safe_read<int32_t>(sub + ck3::army_enum::ID_ARRAY_COUNT);
    if (!id_array || id_count <= 0 || id_count > 10000) {
        if (out_owned_armies) *out_owned_armies = 0;
        if (out_max_troops) *out_max_troops = 0;
        return false;
    }

    bool found_raised = false;
    for (int32_t i = 0; i < id_count; ++i) {
        uint32_t army_id = safe_read<uint32_t>(id_array + i * 4);
        if (army_id == 0 || army_id == 0xFFFFFFFF) continue;
        uintptr_t army_ptr = ad_db_lookup(ck3::globals::ARMY_DB, army_id);
        if (!army_ptr) continue;
        uint32_t link_id = safe_read<uint32_t>(army_ptr + ck3::army_obj::OWNER_LINK_ID);
        uintptr_t link_ptr = ad_db_lookup(ck3::globals::OWNER_LINK_DB, link_id);
        if (!link_ptr) continue;
        uint32_t owner_id = safe_read<uint32_t>(link_ptr + ck3::army_owner_link::OWNER_CHAR_ID);
        if ((owner_id & 0xFFFFFF) != (actor_char_id & 0xFFFFFF)) continue;

        owned++;
        // A raised army's true strength is the SUM of current (alive) men over
        // its regiment list (CArmy+0x18 REG_VEC → ARMY_REGIMENT_DB → +0x38), NOT
        // owner_link+0x168 (which reads 0 for most armies and would make this
        // predicate wrongly report "no raised armies" for a ruler that has them).
        int32_t troop_count = 0;
        {
            uintptr_t reg_vec = safe_read<uintptr_t>(army_ptr + ck3::army_obj::REG_VEC);
            int32_t reg_count = safe_read<int32_t>(army_ptr + ck3::army_obj::REG_COUNT);
            if (reg_vec && reg_count > 0 && reg_count <= 5000) {
                for (int32_t j = 0; j < reg_count; ++j) {
                    uint32_t rid = safe_read<uint32_t>(reg_vec + j * 4);
                    if (rid == 0 || rid == 0xFFFFFFFF) continue;
                    uintptr_t reg = ad_db_lookup(ck3::globals::ARMY_REGIMENT_DB, rid);
                    if (!reg) continue;
                    if (safe_read<uint32_t>(reg + ::army_regiment::ID) != rid) continue;
                    troop_count += safe_read<int32_t>(reg + ::army_regiment::MEN_CURRENT);
                }
            }
        }
        if (troop_count > max_troops) max_troops = troop_count;
        if (troop_count > 0) {
            found_raised = true;
            // Keep iterating only if caller wants full totals; otherwise short-circuit.
            if (!out_owned_armies && !out_max_troops) break;
        }
    }

    if (out_owned_armies) *out_owned_armies = owned;
    if (out_max_troops) *out_max_troops = max_troops;
    return found_raised;
}

bool do_pre_validate_war(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("pre_validate_war", response_out);   // nests; a caller's fault record survives this handler
    int target_id_raw = json_get_int(params_json, "target_id");

    // Resolve actor — 0 means controlled character
    void* actor = resolve_actor(params_json);
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("pre_validate_war", why);
        return false;
    }

    if (target_id_raw < 0) {
        if (response_out) *response_out = R"({"success":false,"action":"pre_validate_war","reason":"missing_target_id"})";
        return false;
    }

    void* target = lookup_character(static_cast<uint32_t>(target_id_raw));
    if (!target || is_sentinel(target) || !g_char_is_alive(target)) {
        if (response_out) *response_out = R"({"success":false,"action":"pre_validate_war","reason":"invalid_target"})";
        return false;
    }

    uintptr_t actor_ptr = reinterpret_cast<uintptr_t>(actor);
    uintptr_t target_ptr = reinterpret_cast<uintptr_t>(target);
    uint32_t actor_id = char_get_id(actor) & 0xFFFFFF;
    uint32_t target_id = char_get_id(target) & 0xFFFFFF;

    // Title realm data (null if unlanded)
    uintptr_t actor_tr = resolve_title_realm(actor_ptr);
    uintptr_t target_tr = resolve_title_realm(target_ptr);

    // Core data
    uintptr_t actor_core = safe_read<uintptr_t>(actor_ptr + ck3::character::REALM_DATA);

    // Track overall validity and individual conditions
    bool all_valid = true;
    ResponseBuilder r;
    r.begin_object();
    r.key("action"); r.value_string("pre_validate_war");
    r.key("actor_id"); r.value_uint(actor_id);
    r.key("target_id"); r.value_uint(target_id);

    r.key("conditions"); r.begin_array();

    // Helper lambda to emit a condition result
    auto emit = [&](const char* id, const char* name, bool pass, const char* detail) {
        r.begin_object();
        r.key("id"); r.value_string(id);
        r.key("condition"); r.value_string(name);
        r.key("pass"); r.value_bool(pass);
        if (detail && detail[0]) {
            r.key("detail"); r.value_string(detail);
        }
        r.end_object();
        if (!pass) all_valid = false;
    };
    // An alliance or a truce settles nothing by itself (truce_read.h, declares): `pass` is null, and
    // `warns` says what the declaration window says. `valid` is left as it was.
    auto emit_breaks = [&](const char* id, const char* name, bool read, bool stands,
                           const char* what, const char* warns, int32_t until) {
        const auto d = bridge::truce::declares(read, stands);
        if (d == bridge::truce::Declares::kClear) { emit(id, name, true, ""); return; }
        r.begin_object();
        r.key("id"); r.value_string(id);
        r.key("condition"); r.value_string(name);
        r.key("pass"); r.value_null();
        if (d == bridge::truce::Declares::kUnread) {
            r.key("detail"); r.value_string("unavailable: not read");
        } else {
            r.key("breaks"); r.value_string(what);
            r.key("warns"); r.value_string(warns);
            if (until > 0) {
                char day[32];
                ck3::game_date::format_raw(until, day, sizeof(day));
                r.key("truce_end_date"); r.value_string(day);
            }
        }
        r.end_object();
    };

    // ===================== ACTOR CONDITIONS =====================

    // A1: sworn_peace flag — cannot check (character flag table layout unknown)
    emit("A1", "no_sworn_peace", true, "unchecked — character flags not accessible");

    // A2: Not incapable — check trait array for INCAPACITATING flag
    {
        bool has_incapacitating = false;
        uintptr_t trait_array_ptr = safe_read<uintptr_t>(actor_ptr + ck3::character::TRAIT_ARRAY);
        int32_t trait_count = safe_read<int32_t>(actor_ptr + ck3::character::TRAIT_COUNT);
        uintptr_t tdb = safe_read_offset<uintptr_t>(ck3::globals::TRAIT_DB);
        if (trait_array_ptr && trait_count > 0 && trait_count < 200 && tdb) {
            uintptr_t trait_table = safe_read<uintptr_t>(tdb + ck3::trait_db::ARRAY_PTR);
            int32_t max_trait_id = safe_read<int32_t>(tdb + ck3::trait_db::ARRAY_COUNT);
            for (int32_t i = 0; i < trait_count; i++) {
                uint32_t tid = safe_read<uint32_t>(trait_array_ptr + i * 4);
                if (trait_table && tid < static_cast<uint32_t>(max_trait_id)) {
                    uintptr_t te = safe_read<uintptr_t>(trait_table + tid * 8);
                    if (te) {
                        uint32_t flags = safe_read<uint32_t>(te + ck3::trait_entry::FLAGS);
                        if (flags & ck3::trait_flags::INCAPACITATING) {
                            has_incapacitating = true;
                            break;
                        }
                    }
                }
            }
        }
        emit("A2", "not_incapable", !has_incapacitating,
             has_incapacitating ? "actor has incapacitating trait" : "");
    }

    // A3: can_attack_in_hierarchy — basic check: not attacking own liege/vassal in certain cases
    // Full check requires engine logic; we do a basic same-top-liege check
    {
        uint32_t actor_liege = get_liege_id_from_addr(actor_ptr);
        uint32_t target_liege = get_liege_id_from_addr(target_ptr);
        // If target IS actor's liege, or actor IS target's liege — engine decides
        bool is_own_liege = (target_id == actor_liege);
        bool is_own_vassal = (actor_id == target_liege);
        const char* detail = is_own_liege ? "target is actor's liege — engine evaluates" :
                             is_own_vassal ? "target is actor's vassal — engine evaluates" : "";
        emit("A3", "can_attack_in_hierarchy", true, detail);
    }

    // A4: No raised armies (unless government allows)
    // Mirror PDXScript has_raised_armies: iterate global army enumeration,
    // filter by owner_char_id, return true if any owner_link has troop_count > 0.
    {
        int owned_armies = 0;
        int max_troops = 0;
        uint32_t actor_full_ref = char_get_id(actor);
        bool has_raised = character_has_raised_armies(actor_full_ref,
                                                      &owned_armies, &max_troops);
        char detail_buf[128];
        if (has_raised) {
            snprintf(detail_buf, sizeof(detail_buf),
                     "actor has raised armies (owned=%d, max_troops=%d)",
                     owned_armies, max_troops);
        } else {
            detail_buf[0] = '\0';
        }
        emit("A4", "no_raised_armies", !has_raised, detail_buf);
    }

    // A5: Has valid CB — drive the deferred CB validity pipeline so we mirror
    // the engine's per-CB script `is_valid` trigger rather than vouching for
    // triples that AI_CB_EVALUATE_ALL will reject
    // (failure_class=cb_validity_trigger_delta). Caller can opt out via
    // skip_cb_validity_check=true (e.g. fast-path discovery scans).
    //
    // Default routing is now query_cb_validity_strict
    // (cb_query_strict_full_sync), which:
    //   - applies AI_CB_EVALUATE_ALL Stage 1 bilateral pre-filter (target
    //     IsRuler + IsAlive + actor!=target) on the IPC thread,
    //   - applies Stage 2 group-level outer-trigger flag filter on the game
    //     thread, and
    //   - surfaces the per-CB outer-filter dropout count in the [CB_PROBE]
    //     emit detail alongside the inner-valid count.
    // Per-CB outer triggers (allowed_for_character / allowed_against_character
    // / valid_to_start) and the distance gates are not evaluated.
    //
    // strict_cb_filter=false (legacy callers) reverts to cb_query_count_valid_sync
    // — engine inner pipeline only, no outer filter.
    {
        bool skip_cb = json_get_bool(params_json, "skip_cb_validity_check", false);
        // Strict is the new default; flag retained for backwards compatibility
        // with callers that explicitly want the legacy inner-only path.
        bool strict_cb = json_get_bool(params_json, "strict_cb_filter", true);
        int cb_timeout_ms = json_get_int(params_json, "cb_check_timeout_ms");
        if (cb_timeout_ms <= 0) cb_timeout_ms = 2000;

        if (skip_cb) {
            emit("A5", "has_valid_cb", true,
                 "skipped — caller passed skip_cb_validity_check=true");
        } else {
            int total_cbs = 0;
            int outer_dropped = 0;
            int candidates_post_outer = 0;
            char cb_err[64] = {};
            int valid_cbs = -1;
            const char* mode_tag = strict_cb ? "strict" : "engine pipeline";
            // per_cb lifted to outer scope so the NO_VIABLE_PAIR
            // branch below can compute top-outer-reasons enrichment.
            std::vector<CBQueryResult> per_cb;
            // The g_cb_query slot is serviced on the game thread, where
            // this read runs: the strict check services it inline.
            auto cb_check = [&](std::string* /*out*/) {
                    if (strict_cb) {
                        CBStrictSummary sum{};
                        valid_cbs = cb_query_strict_full_sync(actor_id, target_id,
                                                             cb_timeout_ms,
                                                             &sum, &per_cb,
                                                             cb_err, sizeof(cb_err));
                        total_cbs = sum.total_cbs;
                        outer_dropped = sum.outer_filter_dropped;
                        candidates_post_outer = sum.candidates_post_outer;
                    } else {
                        valid_cbs = cb_query_count_valid_sync(actor_id, target_id,
                                                             cb_timeout_ms,
                                                             &total_cbs,
                                                             cb_err, sizeof(cb_err));
                    }
            };
            // pre_validate_war is a game-thread read (and declare_war runs it
            // there); the CB check services its slot inline and the drain is
            // serial, so no single-flight lock is taken.
            cb_check(nullptr);
            char detail_buf[512];
            if (valid_cbs > 0) {
                if (strict_cb) {
                    snprintf(detail_buf, sizeof(detail_buf),
                             "%d/%d CBs valid (%s; outer_dropped=%d, "
                             "candidates_post_outer=%d)",
                             valid_cbs, total_cbs, mode_tag,
                             outer_dropped, candidates_post_outer);
                } else {
                    snprintf(detail_buf, sizeof(detail_buf),
                             "%d/%d CBs valid (%s)",
                             valid_cbs, total_cbs, mode_tag);
                }
                emit("A5", "has_valid_cb", true, detail_buf);
            } else if (valid_cbs == 0) {
                if (strict_cb) {
                    // NO_VIABLE_PAIR enrichment — surface the dominant
                    // outer_reason (top-3) from the per-CB result vector so
                    // callers can distinguish "feudal actor dropped 34
                    // government_specific CBs" from "all dropped on liege
                    // relation". Mirrors PRE_VALIDATE_WAR_NO_VIABLE_PAIR_REASON
                    // in the task: tagged class instead of opaque count.
                    struct ReasonCount { const char* tag; int n; };
                    ReasonCount rc[16] = {};
                    int rc_size = 0;
                    for (const auto& cb : per_cb) {
                        if (strcmp(cb.outer_status, "dropped") != 0) continue;
                        const char* tag = cb.outer_reason[0]
                            ? cb.outer_reason : "unknown";
                        bool found = false;
                        for (int i = 0; i < rc_size; ++i) {
                            if (strcmp(rc[i].tag, tag) == 0) {
                                rc[i].n++;
                                found = true;
                                break;
                            }
                        }
                        if (!found && rc_size < 16) {
                            rc[rc_size++] = {tag, 1};
                        }
                    }
                    // Sort descending by count (insertion sort, n<=16).
                    for (int i = 1; i < rc_size; ++i) {
                        ReasonCount key = rc[i];
                        int j = i - 1;
                        while (j >= 0 && rc[j].n < key.n) {
                            rc[j + 1] = rc[j];
                            --j;
                        }
                        rc[j + 1] = key;
                    }
                    char reasons_buf[160] = {};
                    int rb_off = 0;
                    const int top = rc_size < 3 ? rc_size : 3;
                    for (int i = 0; i < top; ++i) {
                        int written = snprintf(reasons_buf + rb_off,
                                               sizeof(reasons_buf) - rb_off,
                                               "%s%s=%d",
                                               i == 0 ? "" : ",",
                                               rc[i].tag, rc[i].n);
                        if (written < 0 ||
                            rb_off + written >= (int)sizeof(reasons_buf)) break;
                        rb_off += written;
                    }
                    snprintf(detail_buf, sizeof(detail_buf),
                             "0/%d CBs valid for this pair "
                             "(NO_VIABLE_PAIR — engine would reject; mode=%s; "
                             "outer_dropped=%d, candidates_post_outer=%d; "
                             "top_outer_reasons=[%s])",
                             total_cbs, mode_tag,
                             outer_dropped, candidates_post_outer,
                             reasons_buf[0] ? reasons_buf : "none");
                } else {
                    snprintf(detail_buf, sizeof(detail_buf),
                             "0/%d CBs valid for this pair "
                             "(NO_VIABLE_PAIR — engine would reject; mode=%s)",
                             total_cbs, mode_tag);
                }
                emit("A5", "has_valid_cb", false, detail_buf);
            } else if (valid_cbs == -4) {
                // Strict-mode bilateral pre-filter rejected the pair. The
                // engine's outer loop never even reaches the CB list for
                // these pairs (target dead/non-ruler/self-pair).
                snprintf(detail_buf, sizeof(detail_buf),
                         "bilateral_filter_reject (%s) — engine would reject "
                         "pair before CB iteration",
                         cb_err[0] ? cb_err : "unknown");
                emit("A5", "has_valid_cb", false, detail_buf);
            } else {
                // valid_cbs < 0 (and != -4): query did not produce a
                // definitive answer. Fail-closed: refusing to vouch is the
                // entire point of this gate. The caller can override by
                // setting skip_cb_validity_check=true if they have prior
                // knowledge.
                snprintf(detail_buf, sizeof(detail_buf),
                         "cb_validity_check_unavailable (%s) — fail-closed; "
                         "set skip_cb_validity_check=true to bypass",
                         cb_err[0] ? cb_err : "unknown");
                emit("A5", "has_valid_cb", false, detail_buf);
            }
        }
    }

    // A6: Not allied in war with target
    // Check if actor and target are on the same side in any active war
    bool opposing_in_war = false;  // R5: active war between the pair on OPPOSING sides
    {
        bool allied_in_war = false;
        if (actor_tr) {
            uintptr_t war_array_base = actor_tr + ck3::title_realm::WAR_REF_ARRAY;
            uintptr_t war_ref_data = safe_read<uintptr_t>(war_array_base + 0x00);
            int32_t count = safe_read<int32_t>(war_array_base + pdx_array::COUNT);
            if (count < 0 || count > 50) count = 0;
            uintptr_t war_db = safe_read<uintptr_t>(g_base_addr + ck3::globals::WAR_DB);

            for (int32_t i = 0; i < count && !allied_in_war; i++) {
                uint32_t war_ref = safe_read<uint32_t>(war_ref_data + i * 4);
                if (war_ref == 0xFFFFFFFF) continue;   // 0 is war 0, a real war (re_war.md §6)

                uintptr_t war_ptr = 0;
                if (war_db) {
                    uint32_t idx = war_ref & 0xFFFFFF;
                    uint32_t capacity = safe_read<uint32_t>(war_db + ck3::hash_map::CAPACITY);
                    if (idx < capacity) {
                        uintptr_t table = safe_read<uintptr_t>(war_db + ck3::hash_map::TABLE_PTR);
                        if (table) {
                            uintptr_t entry = table + ck3::hash_map::ENTRY_HEADER_SIZE
                                              + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE;
                            war_ptr = safe_read<uintptr_t>(entry);
                            if (war_ptr) {
                                uint32_t stored_ref = safe_read<uint32_t>(war_ptr + ck3::war_obj::WAR_ID);
                                if ((stored_ref & 0xFFFFFF) != idx) war_ptr = 0;
                            }
                        }
                    }
                }
                if (!war_ptr) continue;
                uint8_t is_ended = safe_read<uint8_t>(war_ptr + ck3::war_obj::IS_ENDED);
                if (is_ended != 0) continue;

                // Which side each of actor and target is on (war_side.h, the one
                // definition).
                const war_side::Side as = war_side::of(war_ptr, actor_id);
                const war_side::Side ts = war_side::of(war_ptr, target_id);
                const bool actor_atk = as == war_side::Side::Attacker;
                const bool actor_def = as == war_side::Side::Defender;
                const bool target_atk = ts == war_side::Side::Attacker;
                const bool target_def = ts == war_side::Side::Defender;
                // Same side together => "allied in war" (original A6 intent).
                if ((actor_atk && target_atk) || (actor_def && target_def)) {
                    allied_in_war = true;
                }
                // Opposite sides => an active war already exists between the pair
                // (engine Gate 0 culls a redundant declaration → war_count 0).
                if ((actor_atk && target_def) || (actor_def && target_atk)) {
                    opposing_in_war = true;
                }
            }
        }
        emit("A6", "not_allied_in_war", !allied_in_war,
             allied_in_war ? "actor and target are on the same side in an active war" : "");
    }

    // A7: Not bankrupt (gold >= 0)
    {
        bool in_debt = false;
        if (actor_core && safe_ptr(actor_core)) {
            int64_t gold = safe_read<int64_t>(actor_core + ck3::core_data::GOLD);
            in_debt = (gold < 0);
            if (in_debt) {
                char buf[64];
                snprintf(buf, sizeof(buf), "actor gold=%.1f", static_cast<double>(gold) / 100000.0);
                emit("A7", "not_in_debt", false, buf);
            } else {
                emit("A7", "not_in_debt", true, "");
            }
        } else {
            emit("A7", "not_in_debt", true, "no core data — assumed OK");
        }
    }

    // A8: Not in activity — cannot check (involved_activity offset not mapped)
    emit("A8", "not_in_activity", true, "unchecked — activity state offset unknown");

    // A9, A10: an alliance or a truce with the target. The game asks for neither of most rulers: it
    // refuses the declaration only of an actor whose culture has cannot_attack_allies or
    // cannot_attack_truces (00_war.txt), and warns every other of the price.
    emit_breaks("A9", "not_allied", actor_core && safe_ptr(actor_core), is_allied_via_relation(actor_ptr, target_id),
                "alliance", "Declaring War will break the alliance", 0);
    {
        const TruceState t = truce_slot_state(actor, target_id);
        emit_breaks("A10", "no_truce", t.read, t.active, "truce", "Declaring War will break the truce!", t.expiry);
    }

    // A11: Not imprisoned (actor)  — read-side honesty fix
    // fix: ck3::funcs::IS_IMPRISONED (0x0664adf0) is maybe_realm_predicate_inverted
    // (independence predicate), NOT imprisonment. Use the AUTHORITATIVE pure-memory
    // signal instead (same read as do_query_character query_handlers.cpp:124-130 and
    // R4 above): actor core_data = *(actor+0x1A8); imprisoned == *(core_data+0x288)
    // link != null && mapped. An imprisoned actor cannot declare war.
    {
        bool actor_imprisoned = false;
        uintptr_t actor_core_link = safe_read<uintptr_t>(actor_ptr + ck3::character::REALM_DATA);  // 0x1A8
        if (actor_core_link && is_mapped(actor_core_link)) {
            uintptr_t link = safe_read<uintptr_t>(actor_core_link + ck3::core_data::IMPRISONER_LINK);  // 0x288
            actor_imprisoned = (link != 0 && is_mapped(link));
        }
        emit("A11", "not_imprisoned", !actor_imprisoned,
             actor_imprisoned ? "actor is imprisoned — cannot declare war" : "");
    }

    // A12: No subjugation offer pending — cannot check (variable system not mapped)
    emit("A12", "no_subjugation_pending", true, "unchecked — variable system not accessible");

    // A13: Admin government restriction — cannot fully check
    emit("A13", "admin_gov_allows", true, "unchecked — government type details not mapped");

    // ===================== RECIPIENT CONDITIONS =====================

    // R1: Not a herder government — cannot check (government flags not mapped)
    emit("R1", "not_herder_gov", true, "unchecked — government flags not accessible");

    // R2: he is no tributary of the actor, nor of one of the actor's tributaries (is_tributary_of_suzerain_or_above): his id
    // stands in the list of tributaries that each suzerain keeps, followed down from the actor's.
    {
        bool is_tributary = false;
        std::vector<uint32_t> suzerains{actor_id & 0xFFFFFF};
        for (size_t at = 0; at < suzerains.size() && at < 200 && !is_tributary; at++) {
            void* sc = lookup_character(suzerains[at]);
            const uintptr_t str = !sc || is_sentinel(sc) ? 0
                : safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(sc) + ck3::character::TITLE_REALM_DATA);
            if (!str || !is_mapped(str)) continue;
            const uintptr_t data = safe_read<uintptr_t>(str + ck3::title_realm::TRIBUTARY_ARRAY);
            const int32_t n = safe_read<int32_t>(str + ck3::title_realm::TRIBUTARY_ARRAY + pdx_array::COUNT);
            if (n <= 0 || n > 200 || !is_mapped(data)) continue;
            for (int32_t i = 0; i < n; i++) {
                const uint32_t t = safe_read<uint32_t>(data + i * 4) & 0xFFFFFF;
                if (t == (target_id & 0xFFFFFF)) { is_tributary = true; break; }
                if (std::find(suzerains.begin(), suzerains.end(), t) == suzerains.end()) suzerains.push_back(t);
            }
        }
        emit("R2", "not_tributary_of_actor", !is_tributary,
             is_tributary ? "target is a tributary of actor" : "");
    }

    // R3: No strong hook on actor — cannot easily check (hook system complex)
    emit("R3", "no_strong_hook", true, "unchecked — hook evaluation requires game thread");

    // R4: if he is imprisoned, not by the actor (00_war.txt: imprisoner != scope:actor): another ruler's prisoner may be
    // attacked. The link of core_data::IMPRISONER_LINK names whose prisoner he is.
    {
        const uintptr_t target_core = safe_read<uintptr_t>(target_ptr + ck3::character::REALM_DATA);
        const uintptr_t link = target_core && is_mapped(target_core)
            ? safe_read<uintptr_t>(target_core + ck3::core_data::IMPRISONER_LINK) : 0;
        const uint32_t whose = link && is_mapped(link) ? safe_read<uint32_t>(link) : 0;   // as query_character's imprisoner_id
        if (link && (whose == 0 || whose == 0xFFFFFFFF)) {
            emit("R4", "not_imprisoned_by_actor", true, "unchecked: whose prisoner he is was not read");
        } else {
            const bool ours = link && (whose & 0xFFFFFF) == (actor_id & 0xFFFFFF);
            emit("R4", "not_imprisoned_by_actor", !ours, ours ? "target is a prisoner of actor" : "");
        }
    }

    // ===================== IS_SHOWN CONDITIONS (informational) =====================

    // S1: Not self
    {
        bool is_self = (actor_id == target_id);
        emit("S1", "not_self", !is_self, is_self ? "cannot declare war on self" : "");
    }

    // S2: Target is landed (playable)
    {
        bool is_landed = (target_tr != 0);
        emit("S2", "target_is_landed", is_landed,
             is_landed ? "" : "target is unlanded — cannot be war target");
    }

    // S3: Not already at war with target
    {
        bool at_war = false;
        if (actor_tr) {
            uintptr_t war_array_base = actor_tr + ck3::title_realm::WAR_REF_ARRAY;
            uintptr_t war_ref_data = safe_read<uintptr_t>(war_array_base + 0x00);
            int32_t count = safe_read<int32_t>(war_array_base + pdx_array::COUNT);
            if (count < 0 || count > 50) count = 0;
            uintptr_t war_db = safe_read<uintptr_t>(g_base_addr + ck3::globals::WAR_DB);

            for (int32_t i = 0; i < count && !at_war; i++) {
                uint32_t war_ref = safe_read<uint32_t>(war_ref_data + i * 4);
                if (war_ref == 0xFFFFFFFF) continue;   // 0 is war 0, a real war (re_war.md §6)

                uintptr_t war_ptr = 0;
                if (war_db) {
                    uint32_t idx = war_ref & 0xFFFFFF;
                    uint32_t capacity = safe_read<uint32_t>(war_db + ck3::hash_map::CAPACITY);
                    if (idx < capacity) {
                        uintptr_t table = safe_read<uintptr_t>(war_db + ck3::hash_map::TABLE_PTR);
                        if (table) {
                            uintptr_t entry = table + ck3::hash_map::ENTRY_HEADER_SIZE
                                              + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE;
                            war_ptr = safe_read<uintptr_t>(entry);
                            if (war_ptr) {
                                uint32_t stored_ref = safe_read<uint32_t>(war_ptr + ck3::war_obj::WAR_ID);
                                if ((stored_ref & 0xFFFFFF) != idx) war_ptr = 0;
                            }
                        }
                    }
                }
                if (!war_ptr) continue;
                uint8_t is_ended = safe_read<uint8_t>(war_ptr + ck3::war_obj::IS_ENDED);
                if (is_ended != 0) continue;

                // Check if actor and target are on opposite sides
                uint32_t primary_atk = safe_read<uint32_t>(war_ptr + ck3::war_obj::PRIMARY_ATK_REF) & 0xFFFFFF;
                uint32_t primary_def = safe_read<uint32_t>(war_ptr + ck3::war_obj::PRIMARY_DEF_REF) & 0xFFFFFF;

                // Quick check: are actor and target the primary parties?
                if ((primary_atk == actor_id && primary_def == target_id) ||
                    (primary_atk == target_id && primary_def == actor_id)) {
                    at_war = true;
                }
            }
        }
        emit("S3", "not_at_war_with_target", !at_war,
             at_war ? "already at war with target" : "");
    }

    // R5: No active war between the pair on opposing sides (engine Gate 0).
    // Broader than S3 (which only matches the PRIMARY attacker/defender pair):
    // R5 catches the pair on opposite sides as ANY participant. computed in A6's
    // participant scan via the stride-corrected reader. The engine culls a
    // redundant declaration against a target you are already at war with.
    emit("R5", "no_active_opposing_war", !opposing_in_war,
         opposing_in_war ? "already at war with target on the opposing side — engine culls redundant declaration" : "");

    r.end_array(); // conditions

    r.key("valid"); r.value_bool(all_valid);
    // A condition whose read faulted read a 0, which may pass it: the reply says
    // so (and do_declare_war, which reads this flag after the call, refuses).
    if (safe_read_had_fault()) emit_degraded(r, "pre_validate_war");
    r.end_object();

    if (response_out) *response_out = r.take();
    return true;
}

// =============================================================================
// WAR_CREATE_CORE direct invocation
// =============================================================================
// Bypasses CStartWarEffect (no scope-evaluator construction) and the
// declare_war_interaction pipeline (no AI gate). Mirrors the 22-line
// WAR_DECLARE_SPECIAL_HANDLER (FUN_065db970): builds a minimal CB-params
// struct + direct call to WAR_CREATE_CORE on the game thread.
//
// Designed for the LLM-as-player claim-war scenario (A.6): caller
// supplies a pre-validated (attacker, target, claim CB, claimed title,
// claimant) tuple. Validity gates are the caller's responsibility — the
// engine still runs Block-J vtable[2] but typically passes for hand-curated
// scenarios.
//
// Request shape:
//   { "actor_id":   <int>,                 // attacker character id
//     "target_id":  <int>,                 // defender (title-holder) character id
//     "casus_belli":"<cb script name>",    // e.g. "claim_cb"
//     "cb_title_id":<int>,                 // optional claim/conquest title id (0 = no title)
//     "claimant_id":<int> }                // optional; defaults to actor_id for claim_cb
// Aliases accepted: attacker_id, target_character_id, cb_name, title_id, target_title_id.

bool do_call_war_create_core(const char* params_json, std::string* response_out,
                              const char* action_label,
                              bool include_path_marker) {
    if (!action_label || !action_label[0]) action_label = "call_war_create_core";

    int actor_raw = json_get_int(params_json, "actor_id");
    if (actor_raw <= 0) actor_raw = json_get_int(params_json, "attacker_id");
    int target_raw = json_get_int(params_json, "target_id");
    if (target_raw <= 0) target_raw = json_get_int(params_json, "target_character_id");
    const char* cb_name = json_get_string(params_json, "casus_belli");
    if (!cb_name || !cb_name[0]) cb_name = json_get_string(params_json, "cb_name");
    // declare_war's force_player_path passes the original
    // params_json through verbatim, and declare_war's caller-facing
    // convention is "cb_title_id" (see do_declare_war:644). Earlier
    // versions only accepted "title_id"/"target_title_id", silently
    // dropping cb_title_id and queuing the WAR_CREATE_CORE_DIRECT
    // intent with title=0. cb_title_id is now the primary alias.
    int title_raw = json_get_int(params_json, "cb_title_id");
    if (title_raw <= 0) title_raw = json_get_int(params_json, "title_id");
    if (title_raw <= 0) title_raw = json_get_int(params_json, "target_title_id");
    int claimant_raw = json_get_int(params_json, "claimant_id");

    // Reflection logging of the parsed param dict before
    // dispatch. Logs every key consumed by this handler so future
    // envelope renames or stripping steps are caught on the first
    // failing call instead of silently bottoming out as title=0.
    if (g_logfile) {
        fprintf(g_logfile,
                "[CK3-Bridge] %s: parsed actor_id=%d target_id=%d cb='%s' "
                "title=%d claimant=%d force_player_path=%d\n",
                action_label, actor_raw, target_raw,
                (cb_name && cb_name[0]) ? cb_name : "(missing)",
                title_raw, claimant_raw, include_path_marker ? 1 : 0);
    }

    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string(action_label);
        if (include_path_marker) {
            r.key("path"); r.value_string("force_player_path");
        }
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };

    if (actor_raw <= 0) {
        short_error("actor_id_required");
        return false;
    }
    if (target_raw <= 0) {
        short_error("target_id_required");
        return false;
    }
    if (!cb_name || !cb_name[0]) {
        short_error("casus_belli_required");
        return false;
    }

    uint32_t actor_id  = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    // declare_war's force path runs this inline on the reader thread: a player
    // id that could not be read guarded nothing, so it refuses before the AI
    // RNG seed is advanced and before the enqueue (nothing done).
    FaultScope fault_scope("call_war_create_core", response_out);   // nests; declare_war's force path calls it
    if (reject_player_actor(actor_id, "call_war_create_core", response_out)) return false;
    if (safe_read_had_fault()) return answer_memory_access_fault(action_label, response_out);
    uint32_t target_id = static_cast<uint32_t>(target_raw) & 0xFFFFFF;
    uint32_t claimant_id = (claimant_raw > 0)
                            ? (static_cast<uint32_t>(claimant_raw) & 0xFFFFFF)
                            : 0;  // 0 → executor sends 0xFFFFFFFF (engine sentinel)
    int      title_id  = (title_raw > 0) ? title_raw : 0;
    std::string cb_name_str(cb_name);

    // Build and queue the intent.
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "wcc_%u_%" PRIu64 "_%u",
             actor_id, (uint64_t)current_tick, generate_rng() & 0xFFFF);
    std::string request_id(req_id_buf);

    Intent intent = {};
    intent.type = IntentType::WAR_CREATE_CORE_DIRECT;
    intent.actor_id = actor_id;
    intent.target_id = target_id;
    intent.claimant_id = claimant_id;
    intent.title_id = title_id;
    intent.interaction_name = cb_name_str;
    intent.queued_tick = current_tick;
    intent.ttl_ticks = 100;
    intent.request_id = request_id;
    g_intent_queue.enqueue(std::move(intent));

    ADLOG("call_war_create_core: queued atk=%u def=%u cb='%s' title=%d claimant=%u rid=%s\n",
          actor_id, target_id, cb_name_str.c_str(), title_id,
          claimant_id, request_id.c_str());

    // Poll for completion (synchronous, 5 s bound).
    bool found_result = false;
    bool intent_succeeded = false;
    std::string output_str;
    char result_reason[160] = {};

    // A game-thread action: the drain runs after this handler returns, so
    // on the game thread it answers at once (bridge::on_game_thread). This poll
    // and its intent_not_completed_within_5s reply are live: declare_war is a
    // Tier-1 handler (snapshot.cpp is_bridge_internal_query, the IPC reader
    // thread) and its force_player_path forwards here (do_declare_war), off the
    // game thread (call_war_create_core's own classification is not
    // enough).
    for (int poll = 0; poll < 100 && !bridge::on_game_thread(); poll++) {  // 100 * 50ms = 5 seconds
        std::this_thread::sleep_for(std::chrono::milliseconds(50));

        auto completed = g_intent_queue.completed_snapshot(16);
        for (const auto& c : completed) {
            if (c.request_id == request_id) {
                found_result = true;
                intent_succeeded = c.executed && !c.rejected;
                output_str = c.console_output;
                if (c.rejected && c.rejection_reason[0]) {
                    strncpy(result_reason, c.rejection_reason, sizeof(result_reason) - 1);
                }
                break;
            }
        }
        if (found_result) break;
    }

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(intent_succeeded);
        r.key("action"); r.value_string(action_label);
        if (include_path_marker) {
            r.key("path"); r.value_string("force_player_path");
        }
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("target_id"); r.value_uint(target_id);
        r.key("casus_belli"); r.value_string(cb_name_str.c_str());
        if (title_id > 0)    { r.key("title_id"); r.value_int(title_id); }
        if (claimant_id != 0){ r.key("claimant_id"); r.value_uint(claimant_id); }
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        // Canonical dispatch identifier alias.
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        if (found_result) {
            if (!output_str.empty()) {
                // executor stores a small JSON blob (war_id, war_created, etc.)
                // in console_output — surface it raw so callers can parse.
                r.key("result_raw"); r.value_string(output_str.c_str(), output_str.size());
            }
            if (!intent_succeeded && result_reason[0]) {
                r.key("reason"); r.value_string(result_reason);
                r.key("status"); r.value_string("rejected");
            } else if (intent_succeeded) {
                r.key("status"); r.value_string("war_created");
            }
        } else if (bridge::on_game_thread()) {
            // On the game thread the poll is skipped (the
            // drain runs the intent after this handler returns), so no wait
            // happened: say that, and when the verdict comes.
            r.key("status"); r.value_string("queued");
            r.key("reason"); r.value_string("no_poll_on_game_thread");
            r.key("drains_when"); r.value_string("next_pass");
        } else {
            r.key("status"); r.value_string("timeout");
            r.key("reason"); r.value_string("intent_not_completed_within_5s");
        }
        r.end_object();
        *response_out = r.take();
    }

    return intent_succeeded;
}

// =============================================================================
// do_create_title (re/findings/re_create_title_action.md)
// =============================================================================
// LEGITIMATE de-jure create-title. The agent passes the AI ruler (actor_id) and the
// target title — either a numeric title_id OR a title_key string (e.g. "d_northumbria",
// resolved from query(domain="conquest_targets")). This handler resolves the key→id,
// validates the actor and queues a CREATE_TITLE intent; it runs only on the game
// thread (a game-thread action, snapshot.cpp), so it answers "queued" at once and
// the drain runs the intent on the next pass (the poll for the
// result and its not_confirmed_within_12s reply, reachable only off the game
// thread, are deleted; no IPC-thread route reaches this handler). The command build, the engine's IsValid, the price and the synchronous
// Execute run on the game thread in execute_create_title_intent (the engine applies
// the cost and creates the title). A ruler short of the price is refused
// "create_title_cannot_afford" with `price` {currency, cost, have}; any other engine
// refusal (de-jure control, extant) is "create_title_refused_by_engine_gate".
// The old claim here ("can't afford is refused by the engine gate") was false
// in practice — the bridge read the gate's bool refusal as a pass (engine_bool.h), and
// rulers minted titles into debt (Murchad, k_ireland, 17.85 gold -> -302.21).
//
// Resolve a de-jure title key (e.g. "d_northumbria") to its title id by iterating the
// LANDED_TITLE_DB and matching the title-type NAME_KEY. Returns 0xFFFFFFFF if not found.
uint32_t resolve_title_id_by_key(const char* key) {
    if (!key || !key[0]) return 0xFFFFFFFFu;
    uintptr_t db = safe_read_offset<uintptr_t>(ck3::globals::LANDED_TITLE_DB);
    if (!db || !is_mapped(db)) return 0xFFFFFFFFu;
    uintptr_t arr = safe_read<uintptr_t>(db + ck3::title_db::ARRAY_PTR);
    int32_t   cnt = safe_read<int32_t>(db + ck3::title_db::ARRAY_COUNT);
    if (!arr || !is_mapped(arr) || cnt <= 0 || cnt > 1000000) return 0xFFFFFFFFu;
    std::string want(key);
    for (int32_t tid = 0; tid < cnt; tid++) {
        uintptr_t elem = arr + ck3::title_db::ELEMENT_PTR_OFFSET
                       + static_cast<uintptr_t>(tid) * ck3::title_db::ELEMENT_STRIDE;
        uintptr_t tobj = safe_read<uintptr_t>(elem);
        if (!tobj || !is_mapped(tobj)) continue;
        // verify the resolved object's own id matches (mirrors title_db_lookup)
        if ((safe_read<uint32_t>(tobj + ck3::title_db::ID_VERIFY_OFFSET) & 0xFFFFFF)
            != static_cast<uint32_t>(tid)) continue;
        uintptr_t type_ptr = safe_read<uintptr_t>(tobj + ck3::title_obj::TITLE_TYPE_PTR);
        if (!type_ptr || !is_mapped(type_ptr)) continue;
        std::string k = ad_read_std_string(type_ptr + ck3::db_object::NAME_KEY);
        if (k == want) return static_cast<uint32_t>(tid);
    }
    return 0xFFFFFFFFu;
}

bool do_create_title(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("create_title", response_out);   // A fault after the commit marks the reply degraded
    int actor_raw = json_get_int(params_json, "actor_id");
    if (actor_raw <= 0) actor_raw = json_get_int(params_json, "character_id");

    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("create_title");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };

    if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
    uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    if (reject_player_actor(actor_id, "create_title", response_out)) return false;

    // Target title: numeric title_id wins; else resolve title_key.
    int title_id_raw = json_get_int(params_json, "title_id");
    uint32_t title_id = 0xFFFFFFFFu;
    std::string resolved_from;
    if (title_id_raw > 0) {
        title_id = static_cast<uint32_t>(title_id_raw) & 0xFFFFFF;
    } else {
        const char* key = json_get_string(params_json, "title_key");
        if (!key || !key[0]) key = json_get_string(params_json, "title");
        if (key && key[0]) {
            title_id = resolve_title_id_by_key(key);
            resolved_from = key;
        }
    }
    if (title_id == 0xFFFFFFFFu) {
        short_error(resolved_from.empty()
            ? "title_required (pass title_id or title_key, e.g. \"d_northumbria\")"
            : "title_key_not_found");
        return false;
    }

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("create_title", response_out);
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "crtitle_%u_%" PRIu64 "_%u",
             actor_id, (uint64_t)current_tick, generate_rng() & 0xFFFF);
    std::string request_id(req_id_buf);

    Intent intent = {};
    intent.type = IntentType::CREATE_TITLE;
    intent.actor_id = actor_id;
    intent.title_id = static_cast<int>(title_id);
    intent.queued_tick = current_tick;
    intent.ttl_ticks = 100;
    intent.request_id = request_id;
    g_intent_queue.enqueue(std::move(intent));

    ADLOG("create_title: queued actor=%u title_id=%u rid=%s\n",
          actor_id, title_id, request_id.c_str());

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("create_title");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("title_id"); r.value_uint(title_id);
        if (!resolved_from.empty()) { r.key("title_key"); r.value_string(resolved_from.c_str()); }
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        // No poll runs on the game thread; the drain runs
        // the intent on the next pass. The verdict and the price are the
        // completed intent's (query_intents / the server's settle).
        r.key("status"); r.value_string("queued");
        r.key("reason"); r.value_string("no_poll_on_game_thread");
        r.key("drains_when"); r.value_string("next_pass");
        r.key("hint"); r.value_string("the engine's IsValid (de-jure control, not extant, the price) and the price from the engine's cost function. query_create_title_cost asks the same questions without minting. Verify that the ruler now HOLDS the title by its holder: query_title_succession(title_id) current_holder_id.");
        r.end_object();
        *response_out = r.take();
    }
    return false;
}

// =============================================================================
// — query_create_title_cost: the engine's verdict and the price, no mint
// =============================================================================
// What the "Create Title" button would show: the engine's IsValid with its reasons
// (the tooltip text, std::string *why as CAddLawCommand's IsValid takes it) and the
// price from the engine's cost function in the currency the engine charges, beside
// what the ruler holds of it. Changes nothing. A game-thread read (snapshot.cpp
// is_game_thread_read): IsValid runs scripted triggers under the fake random scope.
// `land`: the counties the game asks of this ruler (create_title_land), whatever IsValid said first.
bool do_query_create_title_cost(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("query_create_title_cost", response_out);   // A game-thread read; a fault marks the reply degraded
    extern thread_local sigjmp_buf g_recovery_point;
    extern thread_local bool g_in_protected_region;
    static const char* kAction = "query_create_title_cost";
    auto refuse = [&](const char* reason) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(kAction);
            r.key("reason"); r.value_string(reason);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, kAction, response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply(kAction, why);
        return false;
    }
    int title_id_raw = json_get_int(params_json, "title_id");
    uint32_t title_id = 0xFFFFFFFFu;
    std::string key;
    if (title_id_raw > 0) {
        title_id = static_cast<uint32_t>(title_id_raw) & 0xFFFFFF;
    } else {
        const char* k = json_get_string(params_json, "title_key");
        if (k && k[0]) { key = k; title_id = resolve_title_id_by_key(k); }
    }
    if (title_id == 0xFFFFFFFFu) return refuse(key.empty() ? "title_required" : "title_key_not_found");
    const uintptr_t title_obj = lookup_title_obj(title_id);
    if (!title_obj) return refuse("title_id_not_found");
    const uintptr_t ac = reinterpret_cast<uintptr_t>(actor);
    const uint32_t ruler_handle = safe_read<uint32_t>(ac + ck3::funcs::CHAR_CANONICAL_HANDLE);
    if (ruler_handle == 0) return refuse("actor_handle_zero");
    if (!is_mapped(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_CTOR)) ||
        !is_mapped(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR)) ||
        !is_mapped(bridge::game_fn(ck3::funcs::CREATE_TITLE_CMD_VALIDATE)))
        return refuse("create_title_fn_unmapped");
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json(kAction);
        return false;
    }

    auto is_valid = reinterpret_cast<bridge::EngineBoolFn<void*, std::string*>>(
        bridge::game_fn(ck3::funcs::CREATE_TITLE_CMD_VALIDATE));
    auto base_dtor = reinterpret_cast<void (*)(void*)>(
        bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));
    uint8_t cmd[0x28] = {};
    std::string why;
    volatile bool valid = false, crashed = false, built = false;
    CreateTitlePrice price;
    CreateTitleLand land;
    uint64_t saved_tmp = 0;
    volatile bool rng_armed = arm_fake_random_scope(&saved_tmp);
    volatile uint64_t saved_rng = saved_tmp;
    watchdog_arm(3);
    g_in_protected_region = true;
    if (sigsetjmp(g_recovery_point, 1) != 0) {
        crashed = true;
    } else {
        try {
            fill_create_title_cmd(cmd, ruler_handle, title_id);
            built = true;
            valid = is_valid(cmd, &why);
            price = create_title_price(actor, title_obj);
            land = create_title_land(actor, ruler_handle, title_obj, title_id);
            base_dtor(cmd);
            built = false;
        } catch (...) {
            crashed = true;
        }
    }
    g_in_protected_region = false; watchdog_disarm();
    if (rng_armed) restore_fake_random_scope(saved_rng);
    (void)built;
    if (crashed) return refuse("check_crashed");

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string(kAction);
        r.key("actor_id"); r.value_uint(ruler_handle & 0xFFFFFF);
        r.key("title_id"); r.value_uint(title_id);
        if (!key.empty()) { r.key("title_key"); r.value_string(key.c_str()); }
        r.key("engine_valid"); r.value_bool(valid);
        emit_reasons(r, why);
        r.key("land"); r.begin_object();
        r.key("known"); r.value_bool(land.known);
        r.key("held"); r.value_int(land.held);
        r.key("total"); r.value_int(land.total);
        if (land.known) {
            r.key("need"); r.value_int(static_cast<int>(land.need));
            r.key("percent"); r.value_float(static_cast<double>(land.share) / 1000.0);
            r.key("base_percent"); r.value_float(bridge::dejure_bar::required_pct(land.tier));
            if (land.tributaries) { r.key("tributaries_count"); r.value_bool(true); }
        } else {
            r.key("reason"); r.value_string(land.why);
        }
        r.end_object();
        r.key("price"); r.begin_object();
        r.key("known"); r.value_bool(price.known);
        if (price.known) {
            r.key("currency"); r.value_string(price.currency);
            r.key("cost"); r.value_float(static_cast<double>(price.cost) / 100000.0);
            r.key("have"); r.value_float(static_cast<double>(price.have) / 100000.0);
            r.key("affordable"); r.value_bool(price.have >= price.cost);
        } else {
            r.key("reason"); r.value_string(price.why);
        }
        r.end_object();
        r.end_object();
        *response_out = r.take();
    }
    return true;
}



// =============================================================================
// enter_observe_mode: programmatic entry into observer mode.
//
// Premise: the GUI button at multiplayer_lobby.gui:1081-1165 (the one the
// uinput fallback clicks at 540,1060) fires two onclick handlers in order:
//
//   [CloseGameView('find_title')]
//   [LobbyView.ToggleObserve]
//
// Both are gui-datafunction references. The owning class is
// `CJominiMultiplayerLobbyView`. See re/offsets/observer_data_functions.h
// `ck3::lobby_view` and `ck3::close_game_view` namespaces for offsets.
//
// This handler:
//   1. Reports whether the live LobbyView singleton has been captured by
//      the constructor hook (bridge/src/lobby_view_hook.cpp).
//   2. If captured, asks the engine to unpause via the existing game_unpause
//      mechanism — the bridge's auto-unpause loop also drives this, but
//      having an explicit IPC-triggered call lets the agent/ck3ctl request
//      the transition immediately on detecting the lobby screen.
//
// What it does not do:
//   • Call `CloseGameView('find_title')` directly. The callback at
//     `ck3::close_game_view::CALLBACK_BODY` (raw 0x388cc90) takes an arg-pack
//     struct (rdx) whose layout is unknown, so the bridge cannot build it.
//   • Call `LobbyView.ToggleObserve` via GameCommandDispatch. The thunk
//     `ck3::observer_data_functions::TOGGLE_OBSERVE_THUNK` (raw 0x591a6d0)
//     wraps a body that enqueues a `CObserveCommand`; constructing that
//     command + dispatching it via `GAME_COMMAND_DISPATCH` is the proper
//     invocation path.
//
// The handler returns structured JSON describing what it could and could not
// do; ck3ctl can use the `singleton_captured` flag to decide between the new
// path and falling back to `select_observe_default` (uinput/X click).
// =============================================================================

bool do_enter_observe_mode(const char* /*params_json*/, std::string* response_out) {
    safe_read_clear();
    void* lobby = ::ck3_bridge::get_lobby_view_singleton();
    bool captured = (lobby != nullptr);

    // Best-effort unpause: even without driving CloseGameView/ToggleObserve
    // directly, prodding the engine out of pause exercises the
    // GameCommandDispatch queue drain. For pinned-bookmark saves (per
    // Observation) this alone has been enough on occasion; for
    // others, the click is still required and ck3ctl will fall back.
    bool unpaused = false;
    if (captured) {
        clock_write(ClockWrite::Unpause, ClockOrigin::ObserveMode);
        unpaused = true;
        ADLOG("enter_observe_mode: singleton=%p, called clock_write(unpause, observe_mode)\n", lobby);
        // game_unpause writes nothing after a read that faulted.
        if (safe_read_had_fault()) return answer_memory_access_fault("enter_observe_mode", response_out);
    } else {
        ADLOG("enter_observe_mode: singleton uncaptured (lobby view "
              "constructor hook hasn't fired); caller should fall back\n");
    }

    if (response_out) {
        ResponseBuilder r;
        r.begin_object();
        r.key("action");              r.value_string("enter_observe_mode");
        // Treated as success when the singleton is captured AND we issued an
        // unpause. Even if downstream observer-mode transition still relies
        // on the GUI button click, the fact that the singleton is captured
        // is itself a useful state signal for the caller.
        r.key("success");             r.value_bool(captured);
        r.key("singleton_captured");  r.value_bool(captured);
#ifdef CK3_BRIDGE_DEBUG_VERBS   // A process VA defeats ASLR; debug builds only
        if (captured) {
            char hex[32];
            snprintf(hex, sizeof(hex), "0x%lx", reinterpret_cast<uintptr_t>(lobby));
            r.key("lobby_view_ptr");  r.value_string(hex);
        }
#endif
        r.key("unpaused");            r.value_bool(unpaused);
        if (!captured) {
            r.key("reason");          r.value_string("lobby_view_not_constructed");
            r.key("hint");             r.value_string(
                "The lobby view singleton is only captured once the engine "
                "opens the multiplayer-lobby UI. If the game hasn't reached "
                "that screen, the constructor hook hasn't fired. Caller "
                "should fall back to select_observe_default (uinput) until "
                "the singleton is captured.");
        }
        r.key("notes"); r.value_string(
            "enter_observe_mode unpauses through game_unpause only; it does "
            "not call CloseGameView or LobbyView.ToggleObserve.");
        r.end_object();
        *response_out = r.take();
    }
    return captured;
}

// =============================================================================
// do_dispatch_scheme_intent — a SCHEME intent, drained on the game thread.
// Mirrors do_dispatch_faction_intent (factions.cpp). Three sub-operations (params.action):
//
//   start   execute_scheme_intent: the engine's CanStartScheme (the scheme type's
//           `allow` and `valid` triggers, an existing scheme, the cooldown) and then
//           CreateActiveScheme. A refusal carries the engine's reasons.
//   cancel  execute_scheme_cancel_intent: RemoveActiveScheme on an owned scheme.
//   check   execute_scheme_check_intent: CanStartScheme alone, for one target_id or
//           a scan over a candidates list, nothing created.
//
// The player actor is refused; whether the owner may target themself is the
// engine's call (expand_power_base does).
//
// params: actor_id (owner, must be AI), scheme (type key, e.g. "murder"),
//         target_id, scheme_id (cancel), candidates + max_results (check).
// =============================================================================
bool do_dispatch_scheme_intent(const char* params_json, std::string* response_out) {
    safe_read_clear();
    int actor_raw  = json_get_int(params_json, "actor_id");
    int target_raw = json_get_int(params_json, "target_id");
    const char* scheme = json_get_string(params_json, "scheme");
    if (!scheme || !scheme[0]) scheme = json_get_string(params_json, "scheme_type");
    // 2026-10-18, measured live: the CANCEL branch was unreachable
    // over the wire. The handler receives the whole request
    //   {"action":"scheme_action","params":{...,"action":"cancel",...}}
    // and json_get_string looks at the TOP level first, so "action" always
    // read "scheme_action": every cancel fell into the start branch and was
    // refused target_id_required (3/3 MCP cancels). Read the sub-operation
    // from `params` first; a bare params object (no envelope) still works.
    bool is_cancel = false;
    bool is_check = false;
    std::string sub_action = "start";
    std::string check_candidates;   // "id,id,..." for the check scan
    {
        rapidjson::Document d;
        d.Parse<rapidjson::kParseIterativeFlag>(params_json ? params_json : "");
        if (!d.HasParseError() && d.IsObject()) {
            const rapidjson::Value* scope = &d;
            auto pit = d.FindMember("params");
            if (pit != d.MemberEnd() && pit->value.IsObject()) scope = &pit->value;
            // the one reader of the sub-operation (action_args.h), which the
            // dispatch guard also asks (call_is_read_only)
            const std::string sub = bridge::action_sub_op(params_json);
            if (!sub.empty()) sub_action = sub;
            is_cancel = (sub_action == "cancel");
            is_check = (sub_action == "check");
            auto cit = scope->FindMember("candidates");
            if (cit != scope->MemberEnd() && cit->value.IsArray()) {
                for (auto& v : cit->value.GetArray()) {
                    if (!v.IsUint()) continue;
                    if (!check_candidates.empty()) check_candidates += ',';
                    check_candidates += std::to_string(v.GetUint() & 0xFFFFFF);
                }
            }
        }
    }

    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("scheme_action");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };

    // A PAUSED call is not refused up front with game_paused: the drain runs
    // every session pass, paused or running, so the intent drains within a pass
    // and the bounded wait below sees its verdict.

    // Bounded wait for this request's verdict, and the second half of the fix:
    // if none arrives, the intent is CANCELLED before we reply, so a reported
    // timeout can never execute later. Only when the cancel finds nothing to
    // cancel (the drain took it meanwhile) is the verdict re-read once more.
    auto await_scheme_result = [&](const std::string& rid, bool* ok_out,
                                   std::string* out_str, char* reason_buf,
                                   size_t reason_len) -> const char* {
        auto take = [&](const Intent& c) {
            *ok_out = c.executed && !c.rejected;
            *out_str = c.console_output;
            if (c.rejected && c.rejection_reason[0])
                snprintf(reason_buf, reason_len, "%s", c.rejection_reason);
        };
        Intent c;
        for (int poll = 0; poll < 100; poll++) {
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
            if (g_intent_queue.find_completed_by_request_id(rid, &c)) { take(c); return nullptr; }
        }
        // Retire, not erase (see IntentQueue::retire_pending_by_request_id). A
        // retired intent was unclaimed, so it never runs. If the retire finds
        // nothing, the drain had claimed it: its verdict is the drain's,
        // read once more.
        if (g_intent_queue.retire_pending_by_request_id(
                rid, "intent_timeout_cancelled_not_executed"))
            return "intent_timeout_cancelled_not_executed";
        for (int poll = 0; poll < 40; poll++) {
            if (g_intent_queue.find_completed_by_request_id(rid, &c)) { take(c); return nullptr; }
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
        return "intent_timeout_no_result";
    };

    if (!is_cancel && !is_check && sub_action != "start") {
        short_error("unknown_scheme_action"); return false;
    }

    // check: the engine's start check without starting anything. One target_id, or a
    // scan over `candidates` up to max_results valid.
    if (is_check) {
        if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
        if (!scheme || !scheme[0]) { short_error("scheme_type_required"); return false; }
        uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
        int max_results = json_get_int(params_json, "max_results");
        // Checked BEFORE the request id: generate_rng advances the game's AI RNG
        // seed, a write, so a fault so far refuses with nothing written.
        if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
        uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
        char req_id_buf[64];
        snprintf(req_id_buf, sizeof(req_id_buf), "schc_%u_%" PRIu64 "_%u",
                 actor_id, (uint64_t)current_tick, generate_rng() & 0xFFFF);
        std::string request_id(req_id_buf);
        Intent intent = {};
        intent.type = IntentType::SCHEME;
        intent.actor_id = actor_id;
        intent.target_id = target_raw > 0 ? (static_cast<uint32_t>(target_raw) & 0xFFFFFF) : 0;
        intent.interaction_name = std::string(scheme);
        intent.console_command = "check:" + std::to_string(max_results > 0 ? max_results : 20)
                                 + ":" + check_candidates;
        intent.queued_tick = current_tick;
        intent.ttl_ticks = 100;
        intent.request_id = request_id;
        // Checked BEFORE the enqueue: a pause state or player id that could not
        // be read decided nothing (is_paused, reject_player_actor read through safe_read).
        if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
        g_intent_queue.enqueue(std::move(intent));
        bool ok = false; std::string out_str; char reason_buf[160] = {};
        const char* timeout_reason = await_scheme_result(request_id, &ok, &out_str,
                                                         reason_buf, sizeof(reason_buf));
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(ok);
            r.key("action"); r.value_string("check");
            r.key("actor_id"); r.value_uint(actor_id);
            r.key("scheme"); r.value_string(scheme);
            r.key("intent_request_id"); r.value_string(request_id.c_str());
            if (timeout_reason) {
                r.key("reason"); r.value_string(timeout_reason);
            } else {
                if (ok && is_json_object(out_str)) { r.key("result"); r.value_raw(out_str); }
                if (!ok && reason_buf[0]) { r.key("reason"); r.value_string(reason_buf); }
            }
            r.end_object();
            *response_out = r.take();
        }
        return ok;
    }

    // #scheme_cancel branch: abandon an owned scheme by scheme_id (from
    // inspect(subject="schemes")). Skips the start-only target/scheme-type checks.
    int cancel_scheme_id = 0;
    if (is_cancel) {
        if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
        cancel_scheme_id = json_get_int(params_json, "scheme_id");
        if (cancel_scheme_id < 0) { short_error("scheme_id_required"); return false; }
        uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
        if (reject_player_actor(actor_id, "scheme_action", response_out)) return false;

        // Checked BEFORE the request id: generate_rng advances the game's AI RNG
        // seed, a write, so a fault so far refuses with nothing written.
        if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
        uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
        char req_id_buf[64];
        snprintf(req_id_buf, sizeof(req_id_buf), "schx_%u_%" PRIu64 "_%u",
                 actor_id, (uint64_t)current_tick, generate_rng() & 0xFFFF);
        std::string request_id(req_id_buf);

        Intent intent = {};
        intent.type = IntentType::SCHEME;
        intent.actor_id = actor_id;
        intent.title_id = cancel_scheme_id;          // scheme id to cancel
        intent.console_command = "cancel";           // discriminator
        intent.queued_tick = current_tick;
        intent.ttl_ticks = 100;
        intent.request_id = request_id;
        // Checked BEFORE the enqueue: a pause state or player id that could not
        // be read decided nothing (is_paused, reject_player_actor read through safe_read).
        if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
        g_intent_queue.enqueue(std::move(intent));
        ADLOG("scheme_action: queued CANCEL actor=%u scheme_id=%d rid=%s\n",
              actor_id, cancel_scheme_id, request_id.c_str());

        bool ok = false; std::string out_str; char reason_buf[160] = {};
        const char* timeout_reason = await_scheme_result(request_id, &ok, &out_str,
                                                         reason_buf, sizeof(reason_buf));
        const bool found = (timeout_reason == nullptr);
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(ok);
            r.key("action"); r.value_string("cancel");
            r.key("actor_id"); r.value_uint(actor_id);
            r.key("scheme_id"); r.value_int(cancel_scheme_id);
            r.key("intent_request_id"); r.value_string(request_id.c_str());
            if (found) {
                if (is_json_object(out_str)) { r.key("result"); r.value_raw(out_str); }
                if (!ok && reason_buf[0]) { r.key("reason"); r.value_string(reason_buf); }
            } else {
                r.key("reason"); r.value_string(timeout_reason);
            }
            r.end_object();
            *response_out = r.take();
        }
        return ok;
    }

    if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
    if (target_raw <= 0) { short_error("target_id_required"); return false; }
    if (!scheme || !scheme[0]) { short_error("scheme_type_required"); return false; }

    uint32_t actor_id  = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    uint32_t target_id = static_cast<uint32_t>(target_raw) & 0xFFFFFF;
    if (reject_player_actor(actor_id, "scheme_action", response_out)) return false;

    // Checked BEFORE the request id: generate_rng advances the game's AI RNG
    // seed, a write, so a fault so far refuses with nothing written.
    if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
    uint64_t current_tick = g_tick_id.load(std::memory_order_relaxed);
    char req_id_buf[64];
    snprintf(req_id_buf, sizeof(req_id_buf), "sch_%u_%" PRIu64 "_%u",
             actor_id, (uint64_t)current_tick, generate_rng() & 0xFFFF);
    std::string request_id(req_id_buf);

    Intent intent = {};
    intent.type = IntentType::SCHEME;
    intent.actor_id = actor_id;
    intent.target_id = target_id;
    intent.interaction_name = std::string(scheme);   // scheme-type key
    intent.console_command = "start";                // #scheme_cancel discriminator
    intent.queued_tick = current_tick;
    intent.ttl_ticks = 100;
    intent.request_id = request_id;
    // Checked BEFORE the enqueue: a pause state or player id that could not
    // be read decided nothing (is_paused, reject_player_actor read through safe_read).
    if (safe_read_had_fault()) return answer_memory_access_fault("scheme_action", response_out);
    g_intent_queue.enqueue(std::move(intent));

    ADLOG("scheme_action: queued actor=%u target=%u scheme='%s' rid=%s\n",
          actor_id, target_id, scheme, request_id.c_str());

    bool intent_succeeded = false;
    std::string output_str;
    char result_reason[160] = {};
    const char* timeout_reason = await_scheme_result(request_id, &intent_succeeded,
                                                     &output_str, result_reason,
                                                     sizeof(result_reason));
    const bool found_result = (timeout_reason == nullptr);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(intent_succeeded);
        r.key("action"); r.value_string("scheme_action");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("target_id"); r.value_uint(target_id);
        r.key("scheme"); r.value_string(scheme);
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        if (found_result) {
            if (is_json_object(output_str)) { r.key("result"); r.value_raw(output_str); }
            if (!intent_succeeded && result_reason[0]) { r.key("reason"); r.value_string(result_reason); }
        } else {
            r.key("reason"); r.value_string(timeout_reason);
        }
        r.end_object();
        *response_out = r.take();
    }
    return intent_succeeded;
}

#if CK3_WINDOW_ORDERS
// The barony that is this county's capital, the title itself when it is one already, or 0.
static uintptr_t county_seat_of(uintptr_t title) {
    if (safe_read<uint8_t>(title + ck3::title_obj::COUNTY_CAPITAL_FLAG)) return title;
    const uintptr_t subs = safe_read<uintptr_t>(title + ck3::title_obj::SUB_TITLE_ARRAY);
    const int32_t n = safe_read<int32_t>(title + ck3::title_obj::SUB_TITLE_COUNT);
    if (!subs || n <= 0 || n > 64) return 0;
    for (int32_t i = 0; i < n; ++i) {
        const uintptr_t b = lookup_title_obj(safe_read<uint32_t>(subs + static_cast<uintptr_t>(i) * 4) & 0xFFFFFF);
        if (b && safe_read<uint8_t>(b + ck3::title_obj::COUNTY_CAPITAL_FLAG)) return b;
    }
    return 0;
}

// The window's order (CSetRealmCapitalCommand): its check (moved once already, at war, travelling, the government), then its
// Execute. It names the county's capital barony, not the county (a county is refused without a word). CAPITAL_RELOCATE,
// which do_move_capital calls below, writes nothing: it is the check's second half (ck3_offsets.h).
static bool capital_by_order(void* actor, uintptr_t county, uint32_t actor_id, uint32_t title_id, std::string* response_out) {
    const uint32_t full_actor = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);
    const uintptr_t seat = county_seat_of(county);
    const uint32_t full_seat = seat ? safe_read<uint32_t>(seat + ck3::title_obj::TITLE_ID) : 0;
    // The one county a capital moved once may still go to: the primary title's (his first held) own capital.
    const uintptr_t held = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::TITLE_REALM_DATA);
    const uintptr_t ids = held && safe_read<int32_t>(held + ck3::title_realm::VASSAL_COUNT) > 0
                              ? safe_read<uintptr_t>(held + ck3::title_realm::VASSAL_LIST) : 0;
    const uintptr_t primary = ids ? lookup_title_obj(safe_read<uint32_t>(ids) & 0xFFFFFF) : 0;
    const bool preferred = seat && primary && safe_read<uint32_t>(primary + ck3::title_obj::CAPITAL_COUNTY) ==
                                                  safe_read<uint32_t>(seat + ck3::title_obj::DE_JURE_PARENT);
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("move_capital", response_out);
    if (!seat) {
        if (response_out) *response_out = R"({"success":false,"action":"move_capital","reason":"county_has_no_capital_barony"})";
        return false;
    }
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("move_capital");
        return false;
    }
    std::string words;
    const Order order = ask_and_run("move_capital", ck3::funcs::SET_REALM_CAPITAL_CMD_BUILD,
        ck3::funcs::SET_REALM_CAPITAL_CMD_CANEXEC, ck3::funcs::SET_REALM_CAPITAL_CMD_EXECUTE, &words,
        WordsFrom{ck3::funcs::SET_REALM_CAPITAL_CHECK, actor, reinterpret_cast<void*>(seat)}, full_actor, full_seat);
    if (order != Order::Done) return answer_order_not_run("move_capital", order, words, response_out);
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("move_capital");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("title_id"); r.value_uint(title_id);
        r.key("validated"); r.value_bool(true);
        r.key("primary_titles_capital"); r.value_bool(preferred);
        r.end_object();
        *response_out = r.take();
    }
    return true;
}
#endif

// =============================================================================
// do_move_capital — relocate the actor's realm capital to a county title.
// SYNCHRONOUS (mirrors do_set_council_task): CAPITAL_VALIDATE_APPLY for honest
// reject, then CAPITAL_RELOCATE under arm_fake_random_scope + watchdog + sigsetjmp.
// params: actor_id, title_id (the target COUNTY title). (re_heavy_re_synthesis.md.)
// =============================================================================
bool do_move_capital(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("move_capital", response_out);   // A fault after the commit marks the reply degraded
    extern thread_local sigjmp_buf g_recovery_point;
    extern thread_local bool g_in_protected_region;

    int actor_raw = json_get_int(params_json, "actor_id");
    int title_raw = json_get_int(params_json, "title_id");
    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("move_capital");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };
    if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
    if (title_raw <= 0) { short_error("title_id_required"); return false; }

    uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    if (reject_player_actor(actor_id, "move_capital", response_out)) return false;
    void* actor = lookup_character(actor_id);
    // (G-char): a miss resolves to the database SENTINEL, not null.
    if (const char* why = actor_refusal(actor)) { short_error(why); return false; }

    uintptr_t county_addr = lookup_title_obj(static_cast<uint32_t>(title_raw) & 0xFFFFFF);
    if (!county_addr) { short_error("county_title_not_found"); return false; }
    void* county = reinterpret_cast<void*>(county_addr);

    auto validate = reinterpret_cast<bool(*)(void*, void*, int, int64_t)>(
        bridge::game_fn(ck3::funcs::CAPITAL_VALIDATE_APPLY));
    auto relocate = reinterpret_cast<uint64_t(*)(void*, void*, int64_t)>(
        bridge::game_fn(ck3::funcs::CAPITAL_RELOCATE));

    bool valid = false, relocated = false;
    uint64_t saved_rng = 0;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("move_capital", response_out);
#if CK3_WINDOW_ORDERS
    if (kWindowOrderAlways || acts_reopened()) return capital_by_order(actor, county_addr, actor_id, static_cast<uint32_t>(title_raw) & 0xFFFFFF, response_out);
#endif
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("move_capital");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        short_error((sig == 1) ? "crashed_SIGSEGV" : (sig == 2) ? "crashed_SIGALRM" : "crashed");
        return false;
    }
    valid = validate(actor, county, 0, 0);
    if (valid) {
        relocate(actor, county, 0);
        relocated = true;
    }
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(relocated);
        r.key("action"); r.value_string("move_capital");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("title_id"); r.value_uint(static_cast<uint32_t>(title_raw) & 0xFFFFFF);
        r.key("validated"); r.value_bool(valid);
        if (!relocated) r.key("reason"); if (!relocated) r.value_string("capital_validate_failed");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("move_capital: actor=%u county=%u validated=%d relocated=%d\n",
          actor_id, static_cast<uint32_t>(title_raw) & 0xFFFFFF, valid ? 1 : 0, relocated ? 1 : 0);
    return relocated;
}

// =============================================================================
// do_set_obligation_level — set a vassal's contract obligation level by name.
// PURE GUARDED MEMORY WRITE (no game-fn call, no RNG): resolve the liege's
// contract whose SUBJECT==vassal, match the obligation type by key name, write
// the uint8 level byte. (re_modify_contract_move_capital.md / re_vassal_contract.md.)
// params: actor_id (liege), vassal_id, obligation (type key), level (0..N).
// =============================================================================
bool do_set_obligation_level(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_obligation_level", response_out);   // A fault after the commit marks the reply degraded
    int actor_raw  = json_get_int(params_json, "actor_id");
    int vassal_raw = json_get_int(params_json, "vassal_id");
    const char* obligation = json_get_string(params_json, "obligation");
    int level = json_get_int(params_json, "level");

    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("set_obligation_level");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };
    if (actor_raw <= 0)  { short_error("actor_id_required"); return false; }
    if (vassal_raw <= 0) { short_error("vassal_id_required"); return false; }
    if (!obligation || !obligation[0]) { short_error("obligation_required"); return false; }
    if (level < 0 || level > 16) { short_error("level_out_of_range"); return false; }

    uint32_t actor_id  = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    if (reject_player_actor(actor_id, "set_obligation_level", response_out)) return false;
    uint32_t vassal_id = static_cast<uint32_t>(vassal_raw) & 0xFFFFFF;

    void* actor = lookup_character(actor_id);
    // (G-char): a miss resolves to the database SENTINEL, not null.
    if (const char* why = actor_refusal(actor)) { short_error(why); return false; }
    uintptr_t tr = resolve_title_realm(reinterpret_cast<uintptr_t>(actor));
    if (!tr || !is_mapped(tr)) { short_error("actor_no_realm"); return false; }

    // The liege's contract with this vassal (vassal_roster.h: the contract refs in
    // the liege's title_realm, looked up in VASSAL_CONTRACT_DB by their REF_KEY, the
    // subject a CCharacter* at subject_contract::SUBJECT). At first this walk
    // looked the refs up keyed at +0x10 and compared SUBJECT's pointer as an id: it
    // found no contract.
    uintptr_t contract = vassal_contract_with(tr, actor_id, vassal_id);
    if (!contract) { short_error("no_contract_with_that_vassal"); return false; }

    std::vector<ContractObligation> obls = contract_obligations(contract);
    if (obls.empty()) { short_error("contract_layout_invalid"); return false; }
    const ContractObligation* hit = nullptr;
    std::string available;
    for (const ContractObligation& o : obls) {
        if (!available.empty()) available += ",";
        available += o.key;
        if (o.key == obligation) hit = &o;
    }
    if (!hit) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("set_obligation_level");
        r.key("reason"); r.value_string("obligation_not_in_contract");
        r.key("available_obligations"); r.value_string(available.c_str(), available.size());
        r.end_object();
        if (response_out) *response_out = r.take();
        return false;
    }

    // Direct guarded uint8 write — the obligation-level byte.
    uintptr_t level_addr = hit->level_addr;
    if (!is_mapped(level_addr)) { short_error("level_addr_unmapped"); return false; }
    uint8_t old_level = safe_read<uint8_t>(level_addr);   // (G-raw)
    // (G-commit): a read that faulted decides before the byte is compared or written.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_obligation_level", response_out);

    // LEGITIMACY GATE (re_write_action_legitimacy_audit.md §3.3): this is a raw byte
    // write that bypasses CVassalContractChange::Execute — so RAISING obligations would
    // grant extra tax/levy with NO vassal-acceptance, NO opinion penalty, NO cooldown
    // (a cheat). Only LOWERING (vassal-favorable, consequence-free) is allowed. The
    // bridge does not call the real contract-change command (its Execute path and the
    // "Increased Obligations" opinion modifier, audit §4), so a raise is refused
    // unless the caller passes allow_uncosted.
    if (static_cast<uint8_t>(level) > old_level &&
        !json_get_bool(params_json, "allow_uncosted", false)) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("set_obligation_level");
        r.key("reason"); r.value_string("raise_requires_negotiation");
        r.key("old_level"); r.value_int(old_level);
        r.key("requested_level"); r.value_int(level);
        r.key("hint"); r.value_string("raising obligations bypasses vassal consent + opinion penalty (illegitimate); only lowering is allowed via this path");
        r.end_object();
        if (response_out) *response_out = r.take();
        return false;
    }

    *reinterpret_cast<volatile uint8_t*>(level_addr) = static_cast<uint8_t>(level);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("set_obligation_level");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("vassal_id"); r.value_uint(vassal_id);
        r.key("obligation"); r.value_string(obligation);
        r.key("old_level"); r.value_int(old_level);
        r.key("new_level"); r.value_int(level);
        r.key("level_read_back"); r.value_int(safe_read<uint8_t>(level_addr));
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("set_obligation_level: actor=%u vassal=%u obl='%s' %u->%d\n",
          actor_id, vassal_id, obligation, old_level, level);
    return true;
}

// =============================================================================
// do_appoint_councillor — seat a character in a council position (fix; the
// vacant-chaplain-seat blocker for fabrication). SYNCHRONOUS, clones the
// do_set_council_task council walk + crash-net, then calls the assign-councillor
// effect Execute. Safe at MEDIUM Execute-confidence: a bad call is caught by the
// sigsetjmp net and rejected, never wedges. (re_appoint_councillor.md.)
// params: actor_id (AI ruler), position_id (the idx query_council reports),
//         character_id (courtier to seat), replace (bool, default false).
//
// A VACANT seat is refused (vacant_seat_fill_unsupported): the only fill path
// (COUNCIL_SEAT_ASSIGN with the candidate's full handle) was never
// confirmed live and was deleted with its arming verb;
// re/findings/re_council_vacant_fill_status.md keeps the RE record.
// =============================================================================

// A seat's holder counts only when he is a live character (query_council's "filled" rule). A
// helper of its own, so the actor's early return stays the first resolve-and-return in appoint's body (the
// inline-safety G-char row grades that pair).
static bool seat_holder_is_live(uint32_t holder) {
    if (!council_holder::is_id(holder)) return false;
    void* ch = lookup_character(holder);
    return ch && !is_sentinel(ch);
}

#ifdef CK3_TARGET_1_21_2
static bool both_characters(uint32_t a, uint32_t b, void*& pa, void*& pb) {
    pa = lookup_character(a); pb = lookup_character(b);
    return pa && pb && !is_sentinel(pa) && !is_sentinel(pb);
}
#endif
bool do_appoint_councillor(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("appoint_councillor", response_out);   // A fault after the commit marks the reply degraded
    extern thread_local sigjmp_buf g_recovery_point;
    extern thread_local bool g_in_protected_region;

    int actor_raw = json_get_int(params_json, "actor_id");
    int pos_raw   = json_get_int(params_json, "position_id");
    int char_raw  = json_get_int(params_json, "character_id");
    int replace   = json_get_int(params_json, "replace");

    auto short_error = [&](const char* reason) {
        if (!response_out) return;
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(false);
        r.key("action"); r.value_string("appoint_councillor");
        r.key("reason"); r.value_string(reason);
        r.end_object();
        *response_out = r.take();
    };
    if (actor_raw <= 0) { short_error("actor_id_required"); return false; }
    if (pos_raw <= 0)   { short_error("position_id_required"); return false; }
    if (char_raw <= 0)  { short_error("character_id_required"); return false; }

    uint32_t actor_id = static_cast<uint32_t>(actor_raw) & 0xFFFFFF;
    if (reject_player_actor(actor_id, "appoint_councillor", response_out)) return false;
    uint32_t position_id = static_cast<uint32_t>(pos_raw) & 0xFFFFFF;
    uint32_t character_id = static_cast<uint32_t>(char_raw) & 0xFFFFFF;
    void* actor = lookup_character(actor_id);
    // (G-char): a miss resolves to the database SENTINEL, not null.
    if (const char* why = actor_refusal(actor)) { short_error(why); return false; }

    // Resolve the position-instance object (same chase as do_set_council_task),
    // matching the seat by position id (24-bit).
    constexpr size_t COUNCIL_POS_ARRAY = ck3::globals::COUNCIL_POS_ID_ARRAY, COUNCIL_POS_COUNT = ck3::globals::COUNCIL_POS_ID_COUNT;
    uintptr_t pos_obj = 0;
    uintptr_t council = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::TITLE_REALM_DATA);
    uintptr_t posdb = safe_read_offset<uintptr_t>(ck3::globals::COUNCIL_POSITION_DB);
    if (council && is_mapped(council) && posdb && is_mapped(posdb)) {
        uintptr_t arr = safe_read<uintptr_t>(council + COUNCIL_POS_ARRAY);
        uint32_t  cnt = safe_read<uint32_t>(council + COUNCIL_POS_COUNT);
        uintptr_t pdb_arr = safe_read<uintptr_t>(posdb + ck3::hash_map::TABLE_PTR);
        uint32_t  pdb_cap = safe_read<uint32_t>(posdb + ck3::hash_map::CAPACITY);
        if (arr && is_mapped(arr) && pdb_arr && cnt > 0 && cnt < 64) {
            for (uint32_t i = 0; i < cnt; i++) {
                uint32_t pid = safe_read<uint32_t>(arr + static_cast<uintptr_t>(i) * 4);
                if ((pid & 0xffffff) != position_id) continue;
                uint32_t idx = pid & 0xffffff;
                if (idx >= pdb_cap) break;
                uintptr_t entry = safe_read<uintptr_t>(pdb_arr + ck3::hash_map::ENTRY_HEADER_SIZE
                                  + static_cast<uintptr_t>(idx) * ck3::hash_map::ENTRY_STRIDE);
                if (entry && is_mapped(entry)
                    && safe_read<uint32_t>(entry + ck3::hash_map::ENTRY_KEY_REF) == pid) {
                    pos_obj = entry; break;
                }
            }
        }
    }
    if (!pos_obj) { short_error("position_not_found"); return false; }

    // the holder as query_council reads it (include/council_holder.h: `owner`, +0x38), and a seat is occupied only
    // by a live character, as query_council says filled. (+0x30 is whom the ruler appointed last: he may be gone.)
    auto seat_holder = [&]() {
        return council_holder::resolve(safe_read<uint32_t>(pos_obj + ck3::globals::COUNCIL_POS_COUNCILLOR_ID));
    };
    uint32_t holder = seat_holder();
    bool occupied = seat_holder_is_live(holder);
    if (occupied && !replace) { short_error("seat_occupied_pass_replace"); return false; }

    // Two traps on this path.
    // (1) SWAP_COUNCIL_RAW_LEAF was stored as an IMAGE VA (0x068b4d10) → g_base_addr+that
    // resolved +0x310 into a logging fn → the crash. Header corrected to 0x067b4d10
    // (image-0x100000). (2) The leaf takes 4 args, not 3: FUN_068b4d10(council_instance_ptr,
    // owner_char_ptr, u32 char_a_id /*courtier to seat*/, u32 char_b_id /*current holder*/) —
    // confirmed byte-for-byte by the engine wrapper FUN_067e2ba0 which calls
    // leaf(*(owner+0x1b8), owner, a, b). It is recompute-FREE (does the membership swap +
    // council-changed event, NOT the AI recompute) — safe under the existing harness.
    // It is a strict TWO-OCCUPIED swap (precond rejects a vacant seat), so a vacant
    // seat is refused below (vacant_seat_fill_unsupported). `council` is the
    // ruler's council instance (= actor+0x1b8), already resolved above for pos_obj.
    if (!council || !is_mapped(council)) { short_error("no_council_instance"); return false; }

    if (!occupied) { short_error("vacant_seat_fill_unsupported"); return false; }

    // ── OCCUPIED/replace branch (swap-leaf path) ──
    const uint32_t character_full = engine_char_id(character_id);
    const uint32_t holder_full = engine_char_id(holder);
#ifdef CK3_TARGET_1_21_2   // takes the two characters themselves: the look-up by id moved to its callers
    void *seat_a = nullptr, *seat_b = nullptr;
    if (!both_characters(character_full, holder_full, seat_a, seat_b)) { short_error("target_not_found"); return false; }
    auto swap_leaf = reinterpret_cast<void(*)(void*, void*, void*, void*)>(
        bridge::game_fn(ck3::funcs::SWAP_COUNCIL_RAW_LEAF));
#else
    auto swap_leaf = reinterpret_cast<void(*)(void*, void*, uint32_t, uint32_t)>(
        bridge::game_fn(ck3::funcs::SWAP_COUNCIL_RAW_LEAF));
#endif

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("appoint_councillor", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("appoint_councillor");
        return false;
    }
    // Armed before the guard, so the crash branch below
    // (siglongjmp does not unwind) restores the scope in the frame that armed it.
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        short_error("appoint_crashed");
        ADLOG("appoint_councillor: actor=%u pos=%u char=%u — CRASHED (caught)\n",
              actor_id, position_id, character_id);
        return false;
    }

    // 4-arg: (council_instance, owner_char_ptr, char_a=courtier to seat, char_b=current holder).
    // The two characters trade seats (char_a takes char_b's seat). The leaf resolves both by
    // slot and compares the WHOLE stored id (engine_id.h): it is given each one's whole id.
#ifdef CK3_TARGET_1_21_2
    swap_leaf(reinterpret_cast<void*>(council), actor, seat_a, seat_b);
#else
    swap_leaf(reinterpret_cast<void*>(council), actor, character_full, holder_full);
#endif

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();

    uint32_t new_holder = seat_holder();
    bool applied = (new_holder == character_id);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied);
        r.key("action"); r.value_string("appoint_councillor");
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("position_id"); r.value_uint(position_id);
        r.key("character_id"); r.value_uint(character_id);
        r.key("applied"); r.value_bool(applied);
        r.key("new_holder"); r.value_uint(new_holder);
        if (!applied) r.key("reason"), r.value_string("seat_holder_unchanged");
        r.key("note"); r.value_string(
            "the game's seat swap: the two councillors trade seats. Both must already "
            "sit on the council; the ruler's AI may move them again to the seats their "
            "skills suit.");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("appoint_councillor: actor=%u pos=%u char=%u prev_holder=%u new_holder=%u applied=%d (raw swap leaf)\n",
          actor_id, position_id, character_id, holder, new_holder, applied ? 1 : 0);
    return applied;
}


// Resolve a CMenAtArmsType* by key name from MAA_TYPE_DB (mirror resolve_building_obj).
static uintptr_t resolve_maa_type_obj(const std::string& want) {
    uintptr_t db  = safe_read_offset<uintptr_t>(ck3::globals::MAA_TYPE_DB);
    uintptr_t arr = db ? safe_read<uintptr_t>(db + ck3::globals::MAA_TYPE_DB_ARR_OFF) : 0;
    uint32_t  cnt = db ? safe_read<uint32_t>(db + ck3::globals::MAA_TYPE_DB_LIVE_CNT_OFF) : 0;
    if (!arr || !is_mapped(arr) || cnt == 0 || cnt > 5000) return 0;
    for (uint32_t i = 0; i < cnt; ++i) {
        uintptr_t e = safe_read<uintptr_t>(arr + static_cast<uintptr_t>(i) * 8);
        if (!e || !is_mapped(e)) continue;
        if (ad_read_std_string(e + ck3::db_object::NAME_KEY) == want) return e;
    }
    return 0;
}

#if CK3_WINDOW_ORDERS
static bool maa_order_allowed(void* cmd, std::string* words) {
#if defined(_WIN32)
    const uintptr_t ask = bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_CANEXEC);
#else
    const uintptr_t ask = safe_read<uintptr_t>(safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(cmd)) + 7 * sizeof(void*));
#endif
    return reinterpret_cast<bridge::EngineBoolFn<void*, std::string*>>(ask)(cmd, words);
}
// The game's own check of one CCreateMAARegimentCommand (primary vtable slot 7), never executed: null when it answered
// (`can` and its words), else why it did not. The restore's own latch is seen by the caller before its next row.
static const char* maa_check_one(uint32_t actor_full_id, uintptr_t maa_type_obj, bool* can, std::string* words) {
    auto ctor = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, void*, uint32_t, uint8_t)>(
        bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_CTOR));
    auto base_dtor = reinterpret_cast<void(*)(void*)>(bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_BASE_DTOR));
    uint8_t cmd[0x40]; memset(cmd, 0, sizeof(cmd));
    if (safe_read_had_fault()) return "memory_access_fault";
    uint64_t saved_tmp = 0;
    volatile bool rng_armed = arm_fake_random_scope(&saved_tmp);
    volatile uint64_t saved_rng = saved_tmp;
    if (!rng_armed && bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        return bridge::scope_latched_reason();
    }
    watchdog_arm(4);
    g_in_protected_region = true;
    if (sigsetjmp(g_recovery_point, 1) != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        return "check_crashed";
    }
    ctor(cmd, 2 /* the source, as in do_maa_recruit */, actor_full_id, reinterpret_cast<void*>(maa_type_obj),
         0xFFFFFFFF, 1 /* the price counts */);
    *can = maa_order_allowed(cmd, words);
    base_dtor(cmd);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();
    return nullptr;
}
#endif

// =============================================================================
// do_maa_recruit — recruit a men-at-arms regiment of a chosen type. Command-
// dispatch path: ctor, prepare (vtable[9]), GAME_COMMAND_DISPATCH mode 0xe. The doomstack
// engine's first step. (re_maa_write_path.md — RECRUIT, HIGH.)
// params: actor_id (AI ruler), maa_type (type key, e.g. "huscarl").
// =============================================================================
bool do_maa_recruit(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("maa_recruit", response_out);   // A fault after the commit marks the reply degraded
    const char* mt = json_get_string(params_json, "maa_type");
    if (!mt || !mt[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"maa_recruit","reason":"maa_type_required"})";
        return false;
    }
    std::string want(mt);

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "maa_recruit", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("maa_recruit", why);
        return false;
    }
    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);  // FULL engine id

    uintptr_t maa_type_obj = resolve_maa_type_obj(want);
    if (!maa_type_obj) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("maa_recruit");
            r.key("reason"); r.value_string("maa_type_not_found");
            r.key("attempted"); r.value_string(want.c_str(), want.size());
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // The price. Execute charges it whatever the ruler holds, so somebody has to ask first. Where the game's own check is called
    // (below), it does: it counts the ruler's own modifiers, which the type's base price does not, so a price above his purse is
    // no refusal here. Where that check is not located (Windows), the base price refuses. In the currency his government buys
    // regiments with (maa_currency.h); a government not read is refused, never priced in gold.
    {
        namespace mc = bridge::maa_currency;
        const std::string gov = read_government_key(actor);
        const mc::Currency cur = mc::of_government(gov);
        uintptr_t core = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::REALM_DATA);
        int64_t cost_fp = safe_read<int64_t>(maa_type_obj + ::maa_type::RECRUIT_GOLD_COST);
        if (cur == mc::Currency::Unread) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("maa_recruit");
                r.key("reason"); r.value_string("maa_currency_unread");
                r.key("maa_type"); r.value_string(want.c_str(), want.size());
                r.key("why"); r.value_string("the ruler's government was not read: whether the price is gold or "
                                             "prestige is unknown, so the regiment is not bought");
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
#if !CK3_WINDOW_ORDERS
        if (cur == mc::Currency::Prestige) {
            const int64_t prestige_fp = (core && is_mapped(core)) ? safe_read<int64_t>(core + ck3::core_data::PRESTIGE) : 0;
            const double price = mc::price(static_cast<double>(cost_fp) / 100000.0, cur);
            if (cost_fp > 0 && static_cast<double>(prestige_fp) / 100000.0 < price) {
                if (response_out) {
                    ResponseBuilder r; r.begin_object();
                    r.key("success"); r.value_bool(false);
                    r.key("action"); r.value_string("maa_recruit");
                    r.key("reason"); r.value_string("insufficient_prestige");
                    r.key("maa_type"); r.value_string(want.c_str(), want.size());
                    r.key("currency"); r.value_string("prestige");
                    r.key("government"); r.value_string(gov.c_str(), gov.size());
                    r.key("cost"); r.value_float(price);
                    r.key("prestige"); r.value_float(static_cast<double>(prestige_fp) / 100000.0);
                    r.end_object();
                    *response_out = r.take();
                }
                ADLOG("maa_recruit: actor=0x%x type='%s' REFUSED insufficient_prestige (cost=%.2f prestige=%.2f)\n",
                      actor_id, want.c_str(), price, static_cast<double>(prestige_fp) / 100000.0);
                return false;
            }
        }
        int64_t gold_fp = (core && is_mapped(core)) ? safe_read<int64_t>(core + ck3::core_data::GOLD) : 0;
        if (cur == mc::Currency::Gold && cost_fp > 0 && gold_fp < cost_fp) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("maa_recruit");
                r.key("reason"); r.value_string("insufficient_gold");
                r.key("maa_type"); r.value_string(want.c_str(), want.size());
                r.key("cost"); r.value_float(static_cast<double>(cost_fp) / 100000.0);
                r.key("gold"); r.value_float(static_cast<double>(gold_fp) / 100000.0);
                r.end_object();
                *response_out = r.take();
            }
            ADLOG("maa_recruit: actor=0x%x type='%s' REFUSED insufficient_gold (cost=%.2f gold=%.2f)\n",
                  actor_id, want.c_str(), static_cast<double>(cost_fp) / 100000.0,
                  static_cast<double>(gold_fp) / 100000.0);
            return false;
        }
#endif
    }

    // The bare effect-leaf
    // 0x062645c0 is DISPROVEN (hangs/crashes — it needs a DB-RESOLVED owner `this` that
    // only the command Execute supplies). The PROPER apply path is the full
    // CCreateMAARegimentCommand: ctor → Execute → base_dtor, exactly like
    // do_hire_mercenary. Execute resolves owner char + MaA type from the DBs (sentinel
    // fallback) then calls the create-leaf with a valid this — applying the recruit +
    // gold charge. Drive it on the GAME thread (this handler is is_game_thread_action)
    // under the proven arm_fake_random_scope + watchdog + sigsetjmp harness.
    //   ctor(cmd, actor_id, char_id, maa_type_obj, origin=0xFFFFFFFF, flag=1)
    //   Execute(cmd)  [PRIMARY this]   base_dtor(cmd)
    // Execute resolves the owner from cmd+0x28 by slot and compares the WHOLE stored id
    // (engine_id.h), so both ids are the actor's whole id (+0x18), never its low 24 bits.
#if CK3_WINDOW_ORDERS
    auto ctor = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, void*, uint32_t, uint8_t)>(
        bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_CTOR));
    auto execute = reinterpret_cast<void(*)(void*)>(
        bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_EXECUTE));
    auto base_dtor = reinterpret_cast<void(*)(void*)>(
        bridge::game_fn(ck3::funcs::CREATE_MAA_CMD_BASE_DTOR));
#endif

    // The game's own check, asked before the command runs (primary vtable slot 7, `bool(cmd, std::string* reason)`:
    // the type for this ruler and his culture, the price with what changes it, the number of regiments, the most of
    // a type; re/findings/re_create_maa_regiment_command.md §4). Not located for Windows: refused there.
    std::string reason;
    uint8_t can = 0;
    uint8_t cmd[0x40]; memset(cmd, 0, sizeof(cmd));   // struct >=0x38; 0x40 buffer is safe

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("maa_recruit", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("maa_recruit");
        return false;
    }
    // Armed before the guard, so the crash branch below
    // (siglongjmp does not unwind) restores the scope in the frame that armed it.
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        ADLOG("maa_recruit: recovery-longjmp sig=%d (Execute faulted)\n", sig);
        if (response_out) *response_out = R"({"success":false,"action":"maa_recruit","reason":"apply_crashed"})";
        return false;
    }

#if !CK3_WINDOW_ORDERS
    // The Linux ctor's stores (CreateMaARegiment: +0x20 actor, +0x24 -1 (no title),
    // +0x28 the character, +0x2C the type's index = its DB id, +0x30 origin, +0x34 flag) and
    // both RTTI vtables; Execute is the helper's slot 1 (0x20FDE50: reads +0xC/+0x10/+0x14/
    // +0x18/+0x1C off the helper = the same fields). ck3_offsets_win.h CREATE_MAA_REGIMENT_CMD_*.
    *reinterpret_cast<uintptr_t*>(cmd) = g_base_addr + ck3::funcs::CREATE_MAA_REGIMENT_CMD_VTABLE;
    *reinterpret_cast<uintptr_t*>(cmd + 0x18) = g_base_addr + ck3_win::funcs::CREATE_MAA_REGIMENT_CMD_VTABLE2;
    *reinterpret_cast<uint32_t*>(cmd + 0x20) = actor_id;
    *reinterpret_cast<uint32_t*>(cmd + 0x24) = 0xFFFFFFFF;
    *reinterpret_cast<uint32_t*>(cmd + 0x28) = actor_id;
    *reinterpret_cast<uint32_t*>(cmd + 0x2c) = safe_read<uint32_t>(maa_type_obj + ::maa_type::DB_ID);
    *reinterpret_cast<uint32_t*>(cmd + 0x30) = 0xFFFFFFFF;    // origin/count sentinel
    *reinterpret_cast<uint8_t*>(cmd + 0x34) = 1;              // charge gold
    win_cmd_destroy(cmd);
#else
    ctor(cmd, 2 /* the source: a ruler the game's AI plays, as in do_maa_disband */, actor_id,
         reinterpret_cast<void*>(maa_type_obj), 0xFFFFFFFF /*origin/count sentinel*/, 1 /*charge gold*/);
    can = maa_order_allowed(cmd, &reason) ? 1 : 0;
    if (can) execute(cmd);
    base_dtor(cmd);
#endif

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();
    if (!can) {
        const std::string why = clean_engine_text(reason);
        ADLOG("maa_recruit: actor=0x%x type='%s' REFUSED by the game '%s'\n", actor_id, want.c_str(), why.c_str());
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("maa_recruit");
            r.key("reason"); r.value_string("refused_by_game");
            r.key("maa_type"); r.value_string(want.c_str(), want.size());
            r.key("game_reason"); r.value_string(why.c_str(), why.size());
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // No cheap regiment-count readback here; report applied + a note to confirm via
    // query (Execute either applies or faults → caught by sigsetjmp above).
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("maa_recruit");
        r.key("applied"); r.value_bool(true);
        r.key("maa_type"); r.value_string(want.c_str(), want.size());
        r.key("note"); r.value_string("CCreateMAARegimentCommand ctor+Execute driven (resolves owner+type, creates+attaches regiment, charges gold); confirm via query(domain='armies')");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("maa_recruit: actor=0x%x type='%s' APPLIED (command Execute)\n", actor_id, want.c_str());
    return true;
}

// Read-only: would the game let this ruler recruit a regiment of each named type now? `maa_types` (a list of keys), one row
// each: `recruitable` with the game's words. The check is the one do_maa_recruit asks before it sends (the command's vtable
// slot 7: the type for this ruler and his culture, the price with his own modifiers, the number of regiments); nothing is
// sent. A game-thread read, as construction_check is, and for the same reason: the check runs under the fake random scope.
bool do_query_maa_check(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("query_maa_check", response_out);   // A game-thread read; a fault marks the reply degraded
    static const char* kAction = "query_maa_check";
    auto refuse = [&](const char* why) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(kAction);
            r.key("reason"); r.value_string(why);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
#if !CK3_WINDOW_ORDERS
    (void)params_json;
    return refuse("check_not_located");
#else
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json(kAction);
        return false;
    }
    bool listed = false;
    const std::vector<std::string> names = json_name_list(params_json, "maa_types", &listed);
    if (names.empty()) return refuse("maa_types_required");
    void* actor = resolve_actor(params_json);
    if (const char* why = actor_refusal(actor)) return refuse(why);
    const uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);  // FULL engine id
    if (safe_read_had_fault()) return refuse("memory_access_fault");
    if ((actor_id & 0xFFFFFF) == 0) return refuse("actor_unread");

    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(true);
    r.key("action"); r.value_string(kAction);
    r.key("actor_id"); r.value_uint(actor_id & 0xFFFFFF);
    r.key("rows"); r.begin_array();
    auto unasked = [&](const std::string& name, const char* why) {
        r.begin_object();
        r.key("maa_type"); r.value_string(name.c_str(), name.size());
        r.key("success"); r.value_bool(false);
        r.key("reason"); r.value_string(why);
        r.end_object();
    };
    bridge::for_each_row_under_latch(names.size(),
        [&](size_t i) {
            const std::string& name = names[i];
            const uintptr_t type_obj = resolve_maa_type_obj(name);
            if (!type_obj) { unasked(name, "maa_type_not_found"); return; }
            std::string words;
            bool can = false;
            const char* bad = maa_check_one(actor_id, type_obj, &can, &words);
            if (bad) { unasked(name, bad); return; }
            const std::string why = clean_engine_text(words);
            r.begin_object();
            r.key("maa_type"); r.value_string(name.c_str(), name.size());
            r.key("success"); r.value_bool(true);
            r.key("recruitable"); r.value_bool(can);
            r.key("game_reason"); r.value_string(why.c_str(), why.size());
            r.end_object();
        },
        [&](size_t i) { unasked(names[i], bridge::scope_latched_reason()); });
    r.end_array();
    r.end_object();
    if (response_out) *response_out = r.take();
    return true;
#endif
}

// Ownership gate for the MaA station/unstation leaves (legitimacy; pure-memory, no
// engine calls). The Execute leaves accept ANY regiment_id, so without this an actor
// could re-station a regiment it does not own. Mirror the live-verified query path
// (query_handlers.cpp ~15247): the actor's MaA regiment refs live on TITLE_REALM_DATA
// in two CPdxArray<uint32> ref arrays (his men-at-arms, his horde; data at +0x00, count at +0x0C). The two
// arrays beside them hold hired companies and holy orders, whose ids are not regiments'. Returns true iff full_ref (masked low-24) is present in one
// of them. Bounded: count clamped to (0,500]; bad/empty arrays → not-owned.
static bool actor_owns_regiment(void* actor, uint32_t full_ref) {
    uintptr_t tr = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::TITLE_REALM_DATA);
    if (!tr || !is_mapped(tr)) return false;
    const uint32_t want = full_ref & 0xFFFFFF;
    const size_t sources[] = {
        ck3::title_realm::PERSONAL_MAA_PTR,
        ck3::title_realm::HORDE_REGIMENTS_PTR,
    };
    for (size_t off : sources) {
        uintptr_t arr = safe_read<uintptr_t>(tr + off);
        int32_t cnt = safe_read<int32_t>(tr + off + pdx_array::COUNT);
        if (cnt <= 0 || cnt > 500 || !arr || !is_mapped(arr)) continue;
        for (int32_t i = 0; i < cnt; ++i) {
            uint32_t ref = safe_read<uint32_t>(arr + i * 4);
            if ((ref & 0xFFFFFF) == want) return true;
        }
    }
    return false;
}

// =============================================================================
// do_maa_station / do_maa_unstation — set or clear a MaA regiment's origin
// province (the "station in a bonus holding" lever). Synchronous game-thread
// command-dispatch, near-clone of do_maa_recruit but FLAGS 0x7 (not 0xe) and a
// 2-arg / 1-arg ctor. (re_maa_station_ctor.md — HIGH.)
//   station:   params actor_id (AI ruler), regiment_id, location_id (province/holding)
//   unstation: params actor_id (AI ruler), regiment_id
// =============================================================================
static bool maa_origin_dispatch(const char* params_json, std::string* response_out,
                                bool station) {
    const char* action_label = station ? "maa_station" : "maa_unstation";
    FaultScope fault_scope(action_label, response_out);   // A fault after the commit marks the reply degraded

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, action_label, response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply(action_label, why);
        return false;
    }

    int rid = json_get_int(params_json, "regiment_id");
    int lid = json_get_int(params_json, "location_id");
    uint32_t regiment_id = rid > 0 ? static_cast<uint32_t>(rid) : 0;
    uint32_t location_id = lid > 0 ? static_cast<uint32_t>(lid) : 0;
    if (regiment_id == 0 || (station && location_id == 0)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(action_label);
            r.key("reason"); r.value_string(station ? "regiment_id_and_location_id_required"
                                                     : "regiment_id_required");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // The leaf validates regobj+0x10 == cmd+0x20 against the FULL
    // regiment ref (with generation/high bits), but the roster/agent passes the masked
    // low-24 id → validity fails → silent no-op. Reconstruct the full ref from the masked id.
    {
        uintptr_t regobj = ad_db_lookup(ck3::globals::REGIMENT_DB, regiment_id);
        if (regobj && is_mapped(regobj)) {
            uint32_t full = safe_read<uint32_t>(regobj + ::regiment::ID);
            if ((full & 0xFFFFFF) == (regiment_id & 0xFFFFFF)) regiment_id = full;  // full ref incl. high bits
        }
    }

    // ── OWNERSHIP GATE (legitimacy; pure-memory, zero engine calls) ──
    // The Execute leaf reads cmd+0x20 and re-stations whatever regiment_id it is given —
    // no ownership check. Without this an actor could re-station a regiment it does not
    // own = a cheat-class write. Refuse when the (reconstructed full) regiment ref is NOT
    // in any of the actor's MaA regiment ref arrays. This is the dominant legitimacy floor;
    // origin-province legality is still validated engine-side on the tick.
    if (!actor_owns_regiment(actor, regiment_id)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(action_label);
            r.key("reason"); r.value_string("regiment_not_owned");
            r.key("regiment_id"); r.value_int(static_cast<int64_t>(regiment_id & 0xFFFFFF));
            r.end_object();
            *response_out = r.take();
        }
        ADLOG("%s: regid=0x%x REFUSED regiment_not_owned by actor\n", action_label, regiment_id);
        return false;
    }

    // The Set/Remove ctors
    // (0x065981a0/0x06599020) + CanExec (0x06598dd0) were MID-FUNCTION hashmap helpers
    // (calling them as ctors corrupted memory). The Execute leaves read ONLY scalar cmd fields
    // and never deref the cmd vtable — so a memset-zeroed cmd[0x40] with the two id fields is a
    // complete, correct input; NO ctor, NO dtor. station leaf reads cmd+0x20=regiment_id (FULL
    // ref), cmd+0x24=origin PROVINCE INDEX (1-based, via FUN_0632a6a0 province array — NOT a
    // barony/title id); unstation reads ONLY cmd+0x20. Origin is written to regiment+0x118
    // (province ptr) by FUN_0635ba00; unstation sets it to the province sentinel.
    // Callee tree is bounded (array index + field setters, no loops/mutex/RNG-wedge) → safe.
    auto station_leaf = reinterpret_cast<void(*)(void*)>(
        bridge::game_fn(ck3::funcs::MAA_STATION_APPLY_LEAF));
    auto unstation_leaf = reinterpret_cast<void(*)(void*)>(
        bridge::game_fn(ck3::funcs::MAA_UNSTATION_APPLY_LEAF));

    uint8_t cmd[0x40]; memset(cmd, 0, sizeof(cmd));
    *reinterpret_cast<uint32_t*>(cmd + 0x20) = regiment_id;
    if (station) *reinterpret_cast<uint32_t*>(cmd + 0x24) = location_id;

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault(action_label, response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json(station ? "maa_station" : "maa_unstation");
        return false;
    }
    // Armed before the guard, so the crash branch below
    // (siglongjmp does not unwind) restores the scope in the frame that armed it.
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string(action_label);
            r.key("reason"); r.value_string("apply_crashed");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }

    // DIAG: read the regiment's origin field (regiment+0x118) before/after the leaf,
    // from the game thread, to definitively confirm apply.
    uintptr_t _diag_reg = ad_db_lookup(ck3::globals::REGIMENT_DB, regiment_id);
#ifdef CK3_TARGET_1_21_2
    constexpr uintptr_t kOriginOff = ::funcs::REGIMENT_ORIGIN;
#else
    constexpr uintptr_t kOriginOff = 0x118;
#endif
    uint64_t _o_before = (_diag_reg && is_mapped(_diag_reg)) ? safe_read<uint64_t>(_diag_reg + kOriginOff) : 0;

#if CK3_WINDOW_ORDERS
    // The window's check, with the acts of reopened.h open: of the place (his own, not occupied, not where it already is) and of the regiment (his
    // men-at-arms, not raised); to un-station, that it is stationed.
    if (acts_reopened()) {
        alignas(16) uint8_t ask[0x40];
        memset(ask, 0, sizeof(ask));
        std::string words;
        reinterpret_cast<void (*)(void*, uint32_t, uint32_t)>(bridge::game_fn(
            station ? ck3::funcs::SET_MAA_ORIGIN_PROVINCE : ck3::funcs::REMOVE_MAA_ORIGIN_PROVINCE))(
            ask, regiment_id, location_id);      // the second ctor takes no location and leaves it alone
        const bool may = reinterpret_cast<bridge::EngineBoolFn<void*, std::string*>>(bridge::game_fn(
            station ? ck3::funcs::SET_MAA_ORIGIN_CANEXEC : ck3::funcs::REMOVE_MAA_ORIGIN_CANEXEC))(ask, &words);
        reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR))(ask);
        if (!may) {
            if (rng_armed) restore_fake_random_scope(saved_rng);
            g_in_protected_region = false; watchdog_disarm();
            return answer_order_not_run(action_label, Order::Refused, words, response_out);
        }
    }
#endif
    if (station) station_leaf(cmd);   // reads cmd+0x20 regiment, cmd+0x24 origin
    else         unstation_leaf(cmd); // reads cmd+0x20 regiment only

    uint64_t _o_after = (_diag_reg && is_mapped(_diag_reg)) ? safe_read<uint64_t>(_diag_reg + kOriginOff) : 0;
    ADLOG("%s: regid=0x%x diag_reg=0x%" PRIxPTR " origin+0x118 %" PRIxPTR " -> %" PRIxPTR " (%s)\n",
          action_label, regiment_id, (uintptr_t)_diag_reg,
          (uintptr_t)_o_before, (uintptr_t)_o_after,
          _o_before != _o_after ? "CHANGED" : "unchanged");

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string(action_label);
        r.key("applied"); r.value_bool(true);
        r.key("regiment_id"); r.value_int(static_cast<int64_t>(regiment_id));
        if (station) { r.key("location_id"); r.value_int(static_cast<int64_t>(location_id)); }
        r.key("note"); r.value_string("origin-province Execute leaf called directly; poll query(domain='levy_readiness') to confirm the regiment's stationed_title");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("%s: regiment=0x%x location=0x%x APPLIED (direct execute leaf)\n", action_label, regiment_id, location_id);
    return true;
}

bool do_maa_station(const char* params_json, std::string* response_out) {
    return maa_origin_dispatch(params_json, response_out, true);
}
bool do_maa_unstation(const char* params_json, std::string* response_out) {
    return maa_origin_dispatch(params_json, response_out, false);
}

// =============================================================================
// do_maa_disband — (a test seat: "the tools have no way to disband them"):
// the game's own CDestroyMAARegimentCommand, built as the game's AI builds it (image 0x04dfa625: ctor with
// src 2 and the regiment's full id, CanExecute with a reason), then Execute on the game thread: the
// army_disband route (army_orders.cpp). params actor_id (AI ruler), regiment_id, check (true: the game's
// check only, nothing sent). re/findings/re_maa_disband.md. BUILT, NOT PROVEN LIVE.
// =============================================================================
bool do_maa_disband(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("maa_disband", response_out);
    auto refuse_with = [&](const char* reason, uint32_t rid, const std::string* why) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("maa_disband");
            r.key("reason"); r.value_string(reason);
            if (rid) { r.key("regiment_id"); r.value_int(static_cast<int64_t>(rid & 0xFFFFFF)); }
            if (why) { r.key("game_reason"); r.value_string(why->c_str(), why->size()); }
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "maa_disband", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("maa_disband", why);
        return false;
    }
    int rid = json_get_int(params_json, "regiment_id");
    if (rid <= 0) return refuse_with("regiment_id_required", 0, nullptr);
    uintptr_t reg = ad_db_lookup(ck3::globals::REGIMENT_DB, static_cast<uint32_t>(rid));
    uint32_t full = reg && is_mapped(reg) ? safe_read<uint32_t>(reg + ::regiment::ID) : 0;
    if (!full || (full & 0xFFFFFF) != (static_cast<uint32_t>(rid) & 0xFFFFFF))
        return refuse_with("regiment_not_found", static_cast<uint32_t>(rid), nullptr);
    if (!actor_owns_regiment(actor, full)) return refuse_with("regiment_not_owned", full, nullptr);
    const bool check = json_get_bool(params_json, "check", false);

    auto ctor = reinterpret_cast<void (*)(void*, uint32_t, uint32_t)>(bridge::game_fn(ck3::funcs::DESTROY_MAA_CMD_CTOR));
    auto canexec = reinterpret_cast<uint8_t (*)(void*, std::string*)>(bridge::game_fn(ck3::funcs::DESTROY_MAA_CMD_CANEXEC));
    auto execute = reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::funcs::DESTROY_MAA_CMD_EXECUTE));
    auto base_dtor = reinterpret_cast<void (*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));
    alignas(16) uint8_t cmd[0x40];   // the command is the 0x20-byte head, +0x20 src, +0x24 regiment
    memset(cmd, 0, sizeof(cmd));
    std::string reason;
    uint8_t can = 0;
    bool executed = false;

    if (safe_read_had_fault()) return answer_memory_access_fault("maa_disband", response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("maa_disband");
        return false;
    }
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        return refuse_with("apply_crashed", full, nullptr);
    }
    ctor(cmd, 2 /* the AI's source, as army_disband */, full);
    can = canexec(cmd, &reason);
    if (can && !check) { execute(cmd + 0x18); executed = true; }
    base_dtor(cmd);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();

    uintptr_t after = ad_db_lookup(ck3::globals::REGIMENT_DB, full);
    const bool present_after = after && is_mapped(after) && safe_read<uint32_t>(after + ::regiment::ID) == full;
    std::string why_text = clean_engine_text(reason);
    if (!can) {
        ADLOG("maa_disband: regiment=0x%x check=%d REFUSED '%s'\n", full, check ? 1 : 0, why_text.c_str());
        return refuse_with("refused_by_game", full, &why_text);
    }
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("maa_disband");
        r.key("regiment_id"); r.value_int(static_cast<int64_t>(full & 0xFFFFFF));
        r.key("check"); r.value_bool(check);
        r.key("applied"); r.value_bool(executed);
        r.key("regiment_after"); r.value_string(present_after ? "present" : "absent");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("maa_disband: regiment=0x%x check=%d executed=%d after=%s\n", full, check ? 1 : 0, executed ? 1 : 0,
          present_after ? "present" : "absent");
    return true;
}

// =============================================================================
// do_hire_mercenary — hire a mercenary company. Synchronous game-thread command-
// dispatch, clone of do_maa_recruit. CHireMercenaryCompanyCommand:
//   ctor(cmd, hirer's whole id, company's whole id, contract_len) → prepare(vt[9]) →
//   dispatch(mgr, &out, 0x7, 0).  (re_hire_mercenary_wiring.md — HIGH.)
//   Execute calls the RNG-mix cost fn, so the fake RNG scope IS required.
//   company_id comes from discover(hireable_mercenaries). NEEDS LIVE VALIDATION
//   (Execute tail-mutates state; first run should be watched).
// params: actor_id (AI ruler), company_id, optional contract_len (default 1).
// =============================================================================
bool do_hire_mercenary(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("hire_mercenary", response_out);   // A fault after the commit marks the reply degraded
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "hire_mercenary", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("hire_mercenary", why);
        return false;
    }
    uint32_t actor_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);  // FULL engine id

    int cid = json_get_int(params_json, "company_id");
    if (cid <= 0) {
        if (response_out) *response_out = R"({"success":false,"action":"hire_mercenary","reason":"company_id_required"})";
        return false;
    }
    uint32_t company_id = static_cast<uint32_t>(cid);
    int clen = json_get_int(params_json, "contract_len");
    uint32_t contract_len = clen > 0 ? static_cast<uint32_t>(clen) : 1;

    // Verify the company id resolves in the real merc DB before fabricating (honest reject).
    const uintptr_t company_entry = ad_db_lookup(ck3::globals::MERC_COMPANY_DB, company_id);
    if (company_entry == 0) {
        if (response_out) *response_out = R"({"success":false,"action":"hire_mercenary","reason":"company_not_found"})";
        return false;
    }
    // The command's CanExecute and Execute look the hirer and the company up by slot and compare
    // the WHOLE stored id with the one given (engine_id.h): a company asked for by its low 24 bits
    // goes in as the whole id read off its entry, and the hirer as his whole id (+0x18).
    const uint32_t company_full = engine_id::full_or(company_id,
        safe_read<uint32_t>(company_entry + ck3::hash_map::ENTRY_KEY_REF));

    // GAME_COMMAND_DISPATCH only ENQUEUES to the player-command queue
    // (never applies fabricated AI commands). Use strategy B instead: probe
    // CanExecute (HIRE_MERC_CMD_CANEXEC, honest reject — validates both DB
    // lookups + hireable-precheck + contract) then call Execute directly
    // (HIRE_MERC_CMD_EXECUTE, which tail-applies the hire effect). Execute calls
    // the RNG-mix cost fn, so keep the fake RNG scope. (re_hire_mercenary_*.md)
#if !defined(_WIN32)
    auto ctor = reinterpret_cast<void(*)(void*, uint32_t, uint32_t, uint32_t)>(
        g_base_addr + ck3::globals::HIRE_MERC_CMD_CTOR);
    auto canexec = reinterpret_cast<uint8_t(*)(void*, void*)>(
        g_base_addr + ck3::globals::HIRE_MERC_CMD_CANEXEC);
    auto execute = reinterpret_cast<void(*)(void*)>(
        g_base_addr + ck3::globals::HIRE_MERC_CMD_EXECUTE);
    auto base_dtor = reinterpret_cast<void(*)(void*)>(bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));
#endif

    uint8_t cmd[0x40]; memset(cmd, 0, sizeof(cmd));   // struct is 0x30; 0x40 buffer is safe
    uint8_t can = 0;
    bridge::EngineString words;   // the game's words when it says no (the price is among them)

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("hire_mercenary", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("hire_mercenary");
        return false;
    }
    // Armed before the guard, so the crash branch below
    // (siglongjmp does not unwind) restores the scope in the frame that armed it.
    uint64_t saved_rng = 0; const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"hire_mercenary","reason":"apply_crashed"})";
        return false;
    }

#if defined(_WIN32)
    // The Linux ctor's stores (+0x20 hirer, +0x24 company, +0x28 contract) and both
    // RTTI vtables; CanExecute is primary slot 6 (0x24ED4F0: the Linux body, `why` null-checked),
    // Execute the helper's slot 1 (0x24ED400: the Linux body over the helper's +0x8/+0xC/+0x10).
    *reinterpret_cast<uintptr_t*>(cmd) = g_base_addr + ck3::globals::HIRE_MERC_CMD_VTABLE_PRIMARY;
    *reinterpret_cast<uintptr_t*>(cmd + 0x18) = g_base_addr + ck3_win::funcs::HIRE_MERC_CMD_VTABLE_HELPER;
    *reinterpret_cast<uint32_t*>(cmd + 0x20) = actor_id;
    *reinterpret_cast<uint32_t*>(cmd + 0x24) = company_full;
    *reinterpret_cast<uint32_t*>(cmd + 0x28) = contract_len;
    can = win_cmd_can_execute(cmd, words.engine_out()) ? 1 : 0;
    if (can) win_cmd_execute(cmd);
    win_cmd_destroy(cmd);
#else
    ctor(cmd, actor_id, company_full, contract_len);
    can = canexec(cmd, words.engine_out());
    if (can) execute(cmd);
    base_dtor(cmd);
#endif

    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();

    if (!can) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("hire_mercenary");
            r.key("reason"); r.value_string("rejected_or_unaffordable");
            r.key("company_id"); r.value_uint(company_id & 0xFFFFFF);
            r.key("game_reason"); r.value_string(clean_engine_text(words.engine_words(512)).c_str());
            r.key("note"); r.value_string("CanExecute returned false (can't afford, not hireable, or invalid contract)");
            r.end_object();
            *response_out = r.take();
        }
        ADLOG("hire_mercenary: actor=0x%x company=0x%x REJECTED (CanExecute=0)\n", actor_id, company_full);
        return false;
    }

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(true);
        r.key("action"); r.value_string("hire_mercenary");
        r.key("applied"); r.value_bool(true);
        r.key("company_id"); r.value_uint(company_id & 0xFFFFFF);
        r.key("contract_len"); r.value_uint(contract_len);
        r.key("note"); r.value_string("hired (CanExecute passed + Execute applied); confirm via query(domain='armies')");
        r.end_object();
        *response_out = r.take();
    }
    ADLOG("hire_mercenary: actor=0x%x company=0x%x contract=%u APPLIED\n",
          actor_id, company_id, contract_len);
    return true;
}

// faith_lookup (dispatch_router.cpp, action_dispatch_internal.h): THE faith
// lookup, FAITH_DB keyed at faith::FAITH_ID (+0x08). (#faith RE FIX 2026-06-19;
// one definition.)

// ===========================================================================
// do_set_doctrine — swap one doctrine/tenet on the actor's CURRENT faith.
// Resolves CFaith via faith_lookup(char+FAITH_ID_DIRECT), resolves the
// requested CFaithDoctrine* by name-scan of FAITH_DOCTRINE_DB, then calls the
// native FAITH_ADD_DOCTRINE(faith, &doctrine) mutator (validated + group-limit
// checked). Plain mutator → NO RNG scope, watchdog+sigsetjmp only.
// ===========================================================================
bool do_set_doctrine(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_doctrine", response_out);   // A fault after the commit marks the reply degraded
    const char* doctrine_name = json_get_string(params_json, "doctrine");
    if (!doctrine_name || !doctrine_name[0]) {
        if (response_out) *response_out = R"({"success":false,"action":"set_doctrine","reason":"missing_doctrine"})";
        return false;
    }
    std::string want(doctrine_name);

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_doctrine", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("set_doctrine", why);
        return false;
    }

    uint32_t faith_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::FAITH_ID_DIRECT);
    ADLOG("set_doctrine: ENTER want='%s' actor=%p faith_id=%u\n", want.c_str(), actor, faith_id);
    if (!bridge::is_culture_or_faith(faith_id)) {
        if (response_out) *response_out = R"({"success":false,"action":"set_doctrine","reason":"no_faith"})";
        return false;
    }
    // #faith RE FIX (2026-06-19): FAITH_INDEXED_DB (0x0bedadd8) is NOT a hash-map (cap=0
    // live) → always returned null ("faith_unavailable"). The real ID-indexed faith DB is
    // FAITH_DB (0x0bedad78, cap=1024). Verified live: char+FAITH_ID_DIRECT(0xB4)=23 →
    // FAITH_DB[23] = CFaith with key "catholic" + 28 doctrines.
    // #faith RE FIX (2026-06-19): FAITH_DB is a TPdxRefDatabase<CFaith,8> whose validity
    // field is entry+0x08 (FULL 32-bit), NOT ad_db_lookup's entry+0x10 &0xFFFFFF — so
    // ad_db_lookup returned null. Use the dedicated faith_lookup helper instead.
    uintptr_t faith_obj_addr = faith_lookup(faith_id);
    if (!faith_obj_addr || !is_mapped(faith_obj_addr)) {
        if (response_out) *response_out = R"({"success":false,"action":"set_doctrine","reason":"faith_unavailable"})";
        return false;
    }

    // #faith RE FIX (2026-06-18): the direct FAITH_ADD_DOCTRINE call had REVERSED
    // args (true sig: AddDoctrine(doctrine_ctx, &faith_ref)) AND used a wrong
    // FAITH_DOCTRINE_DB offset (0x0bfdaf88 was +0x100000 off). Route through the
    // console `add_doctrine` handler (CMD_ADD_DOCTRINE) instead — it calls
    // CFaith_AddDoctrineToContainer(faith, doctrine) in the correct order via the
    // proven SResult/SCommandData ABI (mirrors set_title_law). Resolve the actor's
    // faith KEY from the faith object; the handler resolves both faith + doctrine
    // by key, so we no longer need the doctrine DB at all.
    // #faith RE FIX: CFaith key is at faith::FAITH_KEY (0x98), NOT db_object::NAME_KEY
    // (0x10 = garbage for a CFaith). 0x98 → "catholic".
    std::string faith_key = ad_read_std_string(faith_obj_addr + faith::FAITH_KEY);
    if (faith_key.empty()) {
        if (response_out) *response_out = R"({"success":false,"action":"set_doctrine","reason":"faith_key_unresolved"})";
        return false;
    }

    // The handler ABI and the game's std::string layout per OS: console_call.h.
    namespace cc = bridge::console_call;
    auto handler = reinterpret_cast<void* (*)(void*, const void*)>(
        g_base_addr + ck3::console_handlers::CMD_ADD_DOCTRINE);
    // ARG ORDER (re_resolution_faith.md verify): the add_doctrine console parser expects
    // args[0]=DOCTRINE (hashed against the doctrine DB), args[1]=FAITH (FaithLookupByName) —
    // <doctrine> [faith]. The prior [faith, doctrine] order made the doctrine lookup always
    // miss → permanent "Invalid doctrine". Doctrine first, faith second.
    cc::Arg args[2] = {cc::arg(want.c_str(), want.size()),             // doctrine name
                       cc::arg(faith_key.c_str(), faith_key.size())};  // faith key
    cc::CommandData cmd_data; memset(&cmd_data, 0, sizeof(cmd_data));
    cmd_data.args = args; cmd_data.arg_count = 2;
    cc::Result result;

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_doctrine", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_doctrine");
        return false;
    }
    uint64_t saved_rng = 0; bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(5);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false; watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"set_doctrine","reason":"apply_crashed"})";
        return false;
    }
    ADLOG("set_doctrine: calling CMD_ADD_DOCTRINE (faith='%s' doctrine='%s')...\n",
          faith_key.c_str(), want.c_str());
    handler(&result, &cmd_data);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false; watchdog_disarm();

    bool applied = (result.success != 0);
    const std::string engine_msg = result.message(512);
    ADLOG("set_doctrine: handler returned success=%d msg='%s'\n", applied ? 1 : 0, engine_msg.c_str());

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied);
        r.key("action"); r.value_string("set_doctrine");
        r.key("requested"); r.value_string(want.c_str(), want.size());
        r.key("faith"); r.value_string(faith_key.c_str(), faith_key.size());
        r.key("faith_id"); r.value_uint(faith_id & 0xFFFFFF);
        if (!engine_msg.empty()) { r.key("engine_result"); r.value_string(engine_msg.c_str(), engine_msg.size()); }
        if (!applied && !engine_msg.empty()) { r.key("reason"); r.value_string(engine_msg.c_str(), engine_msg.size()); }
        else if (!applied) { r.key("reason"); r.value_string("add_doctrine_rejected"); }
        r.end_object();
        *response_out = r.take();
    }
    return applied;
}

// ===========================================================================
// THE SCRIPT ACTION LAYER (re/findings/re_console_effect.md).
//
// do_script_action carries a write out as one of the game's own script effects,
// run through the engine's `effect` console handler (CMD_EFFECT) natively, with
// no mod and no debug mode. The script is composed HERE from one of the fixed
// templates of script_templates.h; the caller sends a template name and typed
// parameters (ids and plain keys), never script text. Each template is guarded
// by the game's own check (can_declare_war; run_interaction's own validity;
// exists = cp:<seat>) and writes the bridge's token to debug.log on each branch.
//
// params: {"template": declare_war|gift|sway|council_task|set_policy|clear_policy|end_war|
//          proposal_seat|proposal_policy|proposal_list|proposal_answer,
//          "actor_id", "target_id", "cb", "cb_title_id", "claimant_id",
//          "task", "seat", "target_character_id", "target_title_id", "policy",
//          "terms" (end_war: we_win|white_peace|we_yield; absent = read only),
//          "on", "class", "answer", "by", "proposal_id"}
// proposal_list adds {list_complete, proposals[]}; proposal_answer adds
// {outcome, outcome_reason, window_complete}.
// reply:  {success, action, template, token, script, engine_result, guard
//          (ran|refused|unseen), marks[] (the token's other debug.log marks:
//          end_war's reading), errors[] (the game's own script errors for this
//          call), debug_log_offset, error_log_offset, logs_found, read_only}
// success means the engine's effect handler ran the script; whether the game
// did the thing is the guard marker plus the caller's read-back (a run_interaction
// the recipient declines, or an offer_peace, is silent: the server's read-back
// reports it not applied, never ok).
//
// query_script_log (a read, the IPC thread): {token, debug_log_offset,
// error_log_offset} -> the guard marker, the token's other marks (end_war's
// reading) and the errors written since, for a marker the logger had not
// flushed when do_script_action answered; with
// {"count": "<WORD>"} the number of debug.log lines holding WORD (the policy
// mod's tick lines) and the last few of them.
// ===========================================================================
namespace {

std::atomic<uint32_t> g_script_token{0};

// The standing policies this bridge set, per character (the game holds them
// as character variables; this is the bridge's own record of what it set and
// the game read back, for observe). Lives as long as the game process.
std::mutex g_policy_mu;
std::map<uint32_t, std::map<std::string, bool>> g_policy_ledger;
std::atomic<bool> g_policy_mod_seen{false};

// The game's own log files, found by what the game holds open, and read
// through the os layer (os/game_logs.h): on Linux the
// /proc/self/fd walk, moved there unchanged; on Windows the process's own file
// handles, read shared.
using GameLogs = bridge::os::GameLogs;
using bridge::os::find_game_logs;
long long file_size_of(const std::string& p) { return bridge::os::game_log_size(p); }
// At most `cap` bytes of P from OFFSET on (the tail when more were written).
std::string read_from(const std::string& p, long long offset, size_t cap = 512 * 1024) {
    return bridge::os::game_log_read_from(p, offset, cap);
}

// The script log channel. The game keeps one session counter per
// log level and drops every message of a level once LEVEL_MSG_CAP of that level
// were logged (ck3::nlog; re/findings/re_log_level_cap.md). Our lines are INFO
// (script_templates.h kLogEffect): the channel is open while the INFO counter is
// under the cap. DEBUG is read beside it (the game's own busiest level; the
// a recorded game's channel was DEBUG and died at 1088.01.27). A counter that cannot be
// read (the RVA unmapped: Windows has no counterpart yet) is `unmeasured`, a
// state of its own, never `open`.
struct LogChannel {
    const char* state = "unmeasured";       // open | closed | unmeasured
    long long info = -1, debug = -1;
};

// The game's error.log has the same cap on its own level: after LEVEL_MSG_CAP errors in one session the game writes no
// further one (seen on 1.21.2 with a save made on 1.18: 100000 within four game months). An empty list of errors then says
// nothing. nullptr: every error so far was written; otherwise why an error may be missing.
const char* errors_unread() {
#if defined(_WIN32) && defined(CK3_TARGET_1_21_2)   // no array there: a counter of its own for every level
    const uintptr_t at = g_base_addr + ck3_win::log_counters::ERROR_;
#else
    const uintptr_t at = g_base_addr + ck3::nlog::LEVEL_MSG_COUNTERS + 4 * ck3::nlog::LEVEL_ERROR;
#endif
    if (!g_base_addr || !is_mapped(at)) return "error_log_unmeasured";
    const int32_t n = safe_read<int32_t>(at);
    if (n < 0) return "error_log_unmeasured";
    return n >= ck3::nlog::LEVEL_MSG_CAP ? "error_log_full" : nullptr;
}
std::mutex g_log_channel_mu;
std::string g_log_channel_closed_since;     // the game date the bridge first read it closed

std::string game_date_now() {
    const uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::GAME_STATE_ROOT);
    if (!gs) return {};
    char ymd[16];
    ck3::game_date::format_raw(safe_read<int32_t>(gs + ck3::game_state::GAME_DATE), ymd, sizeof(ymd));
    return ymd;
}

LogChannel read_log_channel() {
    LogChannel c;
#if defined(_WIN32) && defined(CK3_TARGET_1_21_2)   // no array there: a counter of its own for every level
    const uintptr_t at_info = g_base_addr + ck3_win::log_counters::INFO, at_debug = g_base_addr + ck3_win::log_counters::DEBUG_;
    if (!g_base_addr || !is_mapped(at_info) || !is_mapped(at_debug)) return c;
#else
    const uintptr_t a = g_base_addr + ck3::nlog::LEVEL_MSG_COUNTERS;
    if (!g_base_addr || !is_mapped(a) || !is_mapped(a + 4 * 6 - 1)) return c;
    const uintptr_t at_info = a + 4 * ck3::nlog::LEVEL_INFO, at_debug = a + 4 * ck3::nlog::LEVEL_DEBUG;
#endif
    const int32_t info = safe_read<int32_t>(at_info);
    const int32_t dbg = safe_read<int32_t>(at_debug);
    if (info < 0 || dbg < 0) return c;
    c.info = info;
    c.debug = dbg;
    c.state = info >= ck3::nlog::LEVEL_MSG_CAP ? "closed" : "open";
    if (info >= ck3::nlog::LEVEL_MSG_CAP) {
        std::lock_guard<std::mutex> lk(g_log_channel_mu);
        if (g_log_channel_closed_since.empty()) g_log_channel_closed_since = game_date_now();
    }
    return c;
}

void emit_log_channel(ResponseBuilder& r, const LogChannel& c) {
    r.key("script_log_channel"); r.begin_object();
    r.key("state"); r.value_string(c.state);
    r.key("level"); r.value_string("info");
    r.key("cap"); r.value_int(ck3::nlog::LEVEL_MSG_CAP);
    r.key("info_messages");
    if (c.info < 0) r.value_null(); else r.value_int(c.info);
    r.key("debug_messages");
    if (c.debug < 0) r.value_null(); else r.value_int(c.debug);
    r.key("closed_since");
    {
        std::lock_guard<std::mutex> lk(g_log_channel_mu);
        if (g_log_channel_closed_since.empty()) r.value_null();
        else r.value_string(g_log_channel_closed_since.c_str());
    }
    r.end_object();
}

// A ruler's script reference: the key of a title he holds, the title's holder
// checked to be him. Empty (with WHY) when he holds no title, so he cannot be
// addressed in script (character:<id> takes HISTORY ids, a probe).
// The primary title first (a 1078.11.27 game showed why), but only when script
// resolves its key (script_tpl::is_script_title_key): a title the game created
// mid-run (x_script_846, Domnall of Oriel's duchy) is not a script link, and
// `title:x_script_846.holder` was a null defender. Otherwise the first other title
// he holds whose key script resolves (his county); none: not addressable.
std::string primary_title_key_of(uint32_t cid, const char** why) {
    void* ch = lookup_character(cid & 0xFFFFFF);
    if (!ch || is_sentinel(ch)) { *why = "character_not_found"; return {}; }
    const uintptr_t realm = resolve_title_realm(reinterpret_cast<uintptr_t>(ch));
    if (!realm) { *why = "target_not_script_addressable"; return {}; }
    const int32_t n = safe_read<int32_t>(realm + ck3::title_realm::TITLE_ARRAY_COUNT);
    const uintptr_t arr = safe_read<uintptr_t>(realm + ck3::title_realm::TITLE_ARRAY_PTR);
    if (!arr || !is_mapped(arr) || n <= 0) { *why = "target_not_script_addressable"; return {}; }
    const char* first_why = nullptr;
    const int32_t cap = n > 500 ? 500 : n;
    for (int32_t i = 0; i < cap; i++) {
        const uint32_t tid = safe_read<uint32_t>(arr + i * 4);
        const uintptr_t tobj = lookup_title_obj(tid);
        if (!tobj) { if (!first_why) first_why = "target_not_script_addressable"; continue; }
        const uint32_t holder = safe_read<uint32_t>(tobj + ck3::title_obj::HOLDER_CHAR_ID) & 0xFFFFFF;
        if (holder != (cid & 0xFFFFFF)) { if (!first_why) first_why = "primary_title_holder_mismatch"; continue; }
        const uintptr_t type_ptr = safe_read<uintptr_t>(tobj + ck3::title_obj::TITLE_TYPE_PTR);
        std::string key = (type_ptr && is_mapped(type_ptr))
            ? ad_read_std_string(type_ptr + ck3::db_object::NAME_KEY) : std::string();
        if (!bridge::script_tpl::is_title_ident(key)) { if (!first_why) first_why = "title_key_unreadable"; continue; }
        if (!bridge::script_tpl::is_script_title_key(key)) {
            if (!first_why) first_why = "target_not_script_addressable";   // a dynamic title
            continue;
        }
        return key;
    }
    *why = first_why ? first_why : "target_not_script_addressable";
    return {};
}

}  // namespace

std::string title_key_of(uint32_t tid, const char** why) {
    const uintptr_t tobj = lookup_title_obj(tid);
    if (!tobj) { *why = "title_not_found"; return {}; }
    const uintptr_t type_ptr = safe_read<uintptr_t>(tobj + ck3::title_obj::TITLE_TYPE_PTR);
    std::string key = (type_ptr && is_mapped(type_ptr))
        ? ad_read_std_string(type_ptr + ck3::db_object::NAME_KEY) : std::string();
    if (!bridge::script_tpl::is_title_ident(key)) { *why = "title_key_unreadable"; return {}; }
    // A dynamic title's key is no script link (title:x_script_846 is null)
    if (!bridge::script_tpl::is_script_title_key(key)) { *why = "target_not_script_addressable"; return {}; }
    return key;
}

namespace {

// The courtier's own marks for script_templates.h court_claimant_scope: he holds no title, his liege is the actor, he is
// among the claimants of `title_id`, and no other courtier of the actor's among them is of his sex and within two years of his age. Empty `on` with
// WHY otherwise: he is then not told apart in script, and nothing is asked or sent for him.
bridge::script_tpl::CourtClaimant court_claimant_of(uint32_t actor_id, uint32_t claimant_id, uint32_t title_id,
                                                    const char** why) {
    bridge::script_tpl::CourtClaimant out;
    auto courtier = [&](void* ch) {
        const uintptr_t c = reinterpret_cast<uintptr_t>(ch);
        if (safe_read<uintptr_t>(c + ck3::character::TITLE_REALM_DATA)) return false;
        const uintptr_t cd = safe_read<uintptr_t>(c + ck3::character::COURTIER_DATA);
        return cd && is_mapped(cd) && (safe_read<uint32_t>(cd + ck3::courtier_data::LIEGE_CHAR_REF) & 0xFFFFFF) == actor_id;
    };
    auto female = [](void* ch) {
        return safe_read<uint8_t>(reinterpret_cast<uintptr_t>(ch) + ck3::character::IS_FEMALE) != 0;
    };
    *why = "claimant_not_script_addressable";
    const uintptr_t tobj = lookup_title_obj(title_id);
    void* him = lookup_character(claimant_id & 0xFFFFFF);
    if (!tobj || !him || is_sentinel(him) || !courtier(him)) return out;
    const uintptr_t arr = safe_read<uintptr_t>(tobj + ck3::title_obj::CLAIMANT_ARRAY_PTR);
    const int32_t n = safe_read<int32_t>(tobj + ck3::title_obj::CLAIMANT_COUNT);
    if (!arr || !is_mapped(arr) || n <= 0 || n > 5000) return out;
    const uintptr_t gs = safe_read_offset<uintptr_t>(ck3::globals::GAME_STATE_ROOT);
    const int32_t today = gs ? safe_read<int32_t>(gs + ck3::game_state::GAME_DATE) : 0;
    auto born = [](void* ch) {
        return safe_read<int32_t>(reinterpret_cast<uintptr_t>(ch) + ck3::character::BIRTH_DATE);
    };
    const int32_t his = born(him);
    if (his <= 0 || today < his) return out;
    const int age = bridge::birth_date::years(his, today);
    const bool sex = female(him);
    bool listed = false;
    for (int32_t i = 0; i < n; ++i) {
        const uint32_t ref = safe_read<uint32_t>(arr + i * 4);
        if (ref == 0 || ref == 0xFFFFFFFF) continue;
        if ((ref & 0xFFFFFF) == (claimant_id & 0xFFFFFF)) { listed = true; continue; }
        void* other = lookup_character(ref);
        if (!other || is_sentinel(other) || !courtier(other)) continue;
        // each side's own number may be one off (birth_date.h), hence two
        if (female(other) == sex && std::abs(bridge::birth_date::years(born(other), today) - age) <= 2) { *why = "claimant_not_told_apart"; return out; }
    }
    if (!listed) return out;
    out.on = true;
    out.age = age;
    out.female = sex;
    return out;
}

void emit_errors(ResponseBuilder& r, const std::vector<std::string>& errs) {
    r.key("errors"); r.begin_array();
    for (const auto& e : errs) r.value_string(e.c_str(), std::min(e.size(), (size_t)600));
    r.end_array();
    if (const char* why = errors_unread()) { r.key("errors_unread"); r.value_string(why); }
}

// What a proposal template wrote between its <token>_BEGIN and
// <token>_END. proposal_list: proposals[] and list_complete (false is a
// refusal upstream, never an empty list); proposal_answer: outcome and
// outcome_reason (outcome null until the window is complete).
void emit_proposal_window(ResponseBuilder& r, bool list, const bridge::script_tpl::ProposalWindow& w) {
    namespace st = bridge::script_tpl;
    auto id_or_null = [&](const char* k, long long v) {
        r.key(k);
        if (v < 0) r.value_null(); else r.value_int(v);
    };
    if (list) {
        r.key("list_complete"); r.value_bool(w.complete);
        r.key("proposals"); r.begin_array();
        if (w.complete) {
            for (const auto& it : st::proposal_items(w.lines)) {
                r.begin_object();
                id_or_null("id", it.id);
                r.key("kind"); r.value_string(it.kind.c_str(), it.kind.size());
                r.key("class"); r.value_string(it.cls.c_str(), it.cls.size());
                r.key("state"); r.value_string("open");
                id_or_null("actor_id", it.actor_id);
                id_or_null("recipient_id", it.recipient_id);
                id_or_null("secondary_actor_id", it.secondary_actor_id);
                id_or_null("secondary_recipient_id", it.secondary_recipient_id);
                r.key("war_name");
                if (it.has_war) r.value_string(it.war_name.c_str(), std::min(it.war_name.size(), (size_t)200));
                else r.value_null();
                r.key("options"); r.begin_array();
                for (const auto& o : it.options) r.value_string(o.c_str(), o.size());
                r.end_array();
                id_or_null("age_days_min", it.age_days_min);
                r.end_object();
            }
        }
        r.end_array();
        return;
    }
    const st::ProposalOutcome o = w.complete ? st::proposal_outcome(w.lines) : st::ProposalOutcome{};
    r.key("outcome");
    if (o.outcome.empty()) r.value_null(); else r.value_string(o.outcome.c_str(), o.outcome.size());
    r.key("outcome_reason");
    if (o.reason.empty()) r.value_null(); else r.value_string(o.reason.c_str(), o.reason.size());
    r.key("window_complete"); r.value_bool(w.complete);
}

std::atomic<bool> g_proposal_mod_seen{false};

#ifdef _WIN32
// Who holds the game-state guard: 0 nobody, this thread's id, or -1 for another (srw_guard_owner). A fault, or an
// application not made yet, reads as 0.
int engine_guard_owner() {
    const uintptr_t srw = g_base_addr + ck3_win::globals::GAME_STATE_SRW;
    const uintptr_t app_at = g_base_addr + ck3_win::globals::APPLICATION_PTR;
    if (!g_base_addr || !is_mapped(srw) || !is_mapped(app_at)) return 0;
    const int faults = g_safe_read_fault_count;
    const uintptr_t last = g_safe_read_last_fault_addr;
    const uint64_t held = safe_read<uint64_t>(srw);
    const uintptr_t app = safe_read<uintptr_t>(app_at);
    const uint32_t owner = app ? safe_read<uint32_t>(app + ck3_win::struct_layout::GUARD_APP_MUTEX_OWNER) : 0xFFFFFFFFu;
    const bool ok = g_safe_read_fault_count == faults;
    g_safe_read_fault_count = faults;
    g_safe_read_last_fault_addr = last;
    return ok && app ? bridge::srw_guard_owner(held, owner, static_cast<int>(syscall(SYS_gettid))) : 0;
}
// The Windows constructor takes `mode == 2` as its own argument (every call site of the game passes it so).
void win_guard_ctor(void* guard, int mode, const char* where) {
    reinterpret_cast<void* (*)(void*, int, int, const char*)>(g_base_addr + ck3_win::funcs::GAME_STATE_GUARD_CTOR)(
        guard, mode, mode == bridge::GameStateHold::kModeWrite ? 1 : 0, where);
}
#else
// The thread that owns one of the engine's mutexes, 0 for none. A fault reads as 0.
int engine_mutex_owner(uint64_t rva) {
    const uintptr_t a = g_base_addr + rva + bridge::PTHREAD_MUTEX_OWNER_FIELD;
    if (!is_mapped(a)) return 0;
    const int faults = g_safe_read_fault_count;
    const uintptr_t last = g_safe_read_last_fault_addr;
    const int v = safe_read<int>(a);
    const bool ok = g_safe_read_fault_count == faults;
    g_safe_read_fault_count = faults;
    g_safe_read_last_fault_addr = last;
    return ok ? v : 0;
}
#endif

// After a jump out of the console effect, which of the engine's
// game-state mutexes does THIS thread still own (scope_slot_policy.h,
// jump_lock_mask)? A read of the glibc owner field only; nothing is unlocked
// (the frames that took them are gone; releasing them is not ours to decide).
// A fault reads as "not owned" and leaves the fault accounting as it was.
int script_jump_engine_lock_mask() {
#ifdef _WIN32
    // The game-state lock alone: the acquisition lock is an SRWLOCK nothing else tells the owner of.
    const int me = static_cast<int>(syscall(SYS_gettid));
    return engine_guard_owner() == me ? 2 : 0;
#else
    return bridge::jump_lock_mask(static_cast<int>(syscall(SYS_gettid)),
                                  engine_mutex_owner(bridge::GAME_STATE_ACQUISITION_MUTEX_LINUX),
                                  engine_mutex_owner(bridge::GAME_STATE_MUTEX_LINUX));
#endif
}

// The guard held around the console's effect function (game_state_hold.h). The same two functions on Windows
// (re/findings/windows/re_console_lock_win.md), where the race is the same.
bridge::GameStateHold game_state_hold() {
#ifdef _WIN32
    return {win_guard_ctor,
            reinterpret_cast<bridge::GameStateHold::Dtor>(g_base_addr + ck3_win::funcs::GAME_STATE_GUARD_DTOR)};
#else
    return {reinterpret_cast<bridge::GameStateHold::Ctor>(g_base_addr + ck3::game_state_guard::CTOR_FN),
            reinterpret_cast<bridge::GameStateHold::Dtor>(g_base_addr + ck3::game_state_guard::DTOR_FN)};
#endif
}
// No frame in progress, or none within the wait: false, and nothing was taken.
bool game_state_free() {
#ifdef _WIN32
    // Yields between looks: a sleep of 50 us is a millisecond or more here, longer than the gap between two frames can be.
    return bridge::wait_free([] { return engine_guard_owner(); }, static_cast<int>(syscall(SYS_gettid)),
                             [] { return std::chrono::duration_cast<std::chrono::microseconds>(
                                      std::chrono::steady_clock::now().time_since_epoch()).count(); },
                             [] { std::this_thread::yield(); },
                             bridge::kGameStateWaitUs);
#else
    return bridge::wait_free([] { return engine_mutex_owner(bridge::GAME_STATE_MUTEX_LINUX); },
                             static_cast<int>(syscall(SYS_gettid)),
                             [] { return std::chrono::duration_cast<std::chrono::microseconds>(
                                      std::chrono::steady_clock::now().time_since_epoch()).count(); },
                             [] { std::this_thread::sleep_for(std::chrono::microseconds(50)); },
                             bridge::kGameStateWaitUs);
#endif
}
// Where the call was when the watchdog fired, as offsets into the game's image.
void log_stuck_at(const char* what) {
    const bridge::StuckAt& s = bridge::stuck_at();
    if (!s.pc || !g_logfile) return;
    auto off = [](uintptr_t a) { return static_cast<unsigned long long>(a >= g_base_addr && a < g_image_end ? a - g_base_addr : 0); };
    fprintf(g_logfile, "[CK3-Bridge] STUCK AT: %s pc=0x%llx stack:", what, off(s.pc));
    for (int i = 0; i < s.n; ++i) fprintf(g_logfile, " 0x%llx", off(s.ret[i]));
    fprintf(g_logfile, "\n"); fflush(g_logfile);
}

}  // namespace

// The befriend, court and seduce switches of reopened.h: is any on?
static bool any_scheme_reopened() {
    using reopened::Act;
    return reopened::on(Act::Befriend) || reopened::on(Act::Court) || reopened::on(Act::Seduce);
}
// The game's script files scheme_window.h was written from, held to it once a scheme: the block that differs, or "".
static std::string scheme_files_differ(const scheme_window::Scheme& s) {
    static std::map<std::string, std::string> said;          // on the game thread only
    const auto it = said.find(s.type);
    if (it != said.end()) return it->second;
    std::map<std::string, std::string> files;
    const std::string why = scheme_window::files_differ(s, [&](const char* f) -> const std::string& {
        const auto at = files.find(f);
        return at != files.end() ? at->second : files.emplace(f, game_script_text(f)).first->second;
    });
    ADLOG("scheme_window: %s: %s\n", s.type, why.empty() ? "the game's files are the ones known" : why.c_str());
    return said[s.type] = why;
}

// A casus belli's price block out of the player's game files (cb_price_file.h). One that is known is kept; one that is
// not is read anew the next time, for a file may only have been busy.
static script_tpl::CbPriceText price_of_the_files(const script_tpl::CbPrice& row) {
    static std::map<std::string, script_tpl::CbPriceText> known;     // on the game thread only
    const auto it = known.find(row.cb);
    if (it != known.end()) return it->second;
    const std::string text = game_script_text((std::string(script_tpl::kCbFolder) + row.file).c_str());
    const script_tpl::CbPriceText p = script_tpl::price_from_file(text, row);
    if (p.known) known[row.cb] = p;
    else ADLOG("cb_prices: %s in %s: %s, no price is told\n", row.cb, row.file, text.empty() ? "file not read" : "not the block known");
    return p;
}

// The human player, for the demo templates: a letter's RECIPIENT and the seat
// demo_seat_player moves, never the actor (the actor is resolve_actor's, from
// actor_id, and reject_player_actor refuses the player as one). 0 when no
// player is seated (an observer game). Declared in check_actor_resolution.py.
static uint32_t demo_human_player_id() {
    const uint32_t pid = safe_read_offset<uint32_t>(ck3::globals::PLAYER_CHAR_ID) & 0xFFFFFF;
    return pid == 0xFFFFFF ? 0 : pid;
}

// demo_letter_text (demo_text_store.h): a letter's words into the
// engine's per-character text store on the HUMAN PLAYER, under the slot's fixed
// keys. Reached only from do_script_action, so only in a demo game, with the
// actor (the sending mind) resolved and the player refused as an actor. The
// player is the game's own player id (an observer game has none: no_player).
// Runs on the game thread (the drain), inside the engine's own game-state guard,
// as the copy_localized_text effect calls SetLocalizedText. On Windows through
// localized_text_win.h; not run in a Windows game yet, so not in that build's demo_capabilities.
static bool do_demo_letter_text(const char* params_json, uint32_t actor_id, std::string* response_out) {
    namespace st = bridge::script_tpl;
    namespace dt = bridge::demo_text;
    auto refuse = [&](const char* why, const char* detail = nullptr) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("script_action");
            r.key("template"); r.value_string("demo_letter_text");
            r.key("reason"); r.value_string(why);
            if (detail) { r.key("detail"); r.value_string(detail); }
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    st::Slots s;
    // A letter slot (`slot`, 0..3: title and body) or a book line (`line`, the in-game Chronicle: one `text`).
    const bool has_line = json_has_key(params_json, "line");
    if (!json_has_key(params_json, "slot") && !has_line) return refuse("bad_slot", "slot");
    if (json_has_key(params_json, "slot")) s.demo_slot = json_get_int(params_json, "slot");
    if (has_line) {
        s.demo_line = json_get_int(params_json, "line");
        if (s.demo_line < 0) return refuse("bad_line", "line");
        if (json_has_key(params_json, "title") || json_has_key(params_json, "body"))
            return refuse("line_takes_one_text", "a line takes `text` only");
        const char* tx = json_get_string(params_json, "text");
        if (tx) s.demo_text_body = tx;
    }
    bool clear = false;
    if (json_has_key(params_json, "clear") && !json_get_bool_strict(params_json, "clear", &clear))
        return refuse("bad_clear", "clear");
    s.demo_clear = clear;
    bool overwrite = false;
    if (json_has_key(params_json, "overwrite") && !json_get_bool_strict(params_json, "overwrite", &overwrite))
        return refuse("bad_overwrite", "overwrite");
    s.demo_overwrite = overwrite;
    const char* tt = json_get_string(params_json, "title");
    const char* tb = json_get_string(params_json, "body");
    if (tt) s.demo_text_title = tt;
    if (tb) s.demo_text_body = tb;
    const dt::Plan plan = dt::plan(s);
    if (!plan.ok) return refuse(plan.why.c_str());
    const uint32_t pid = demo_human_player_id();
    if (pid == 0) return refuse("no_player");
    if (pid == actor_id) return refuse("sender_is_player");
    void* player = lookup_character(pid);
    if (!player) return refuse("no_player", "player not found");
    if (safe_read<uint8_t>(reinterpret_cast<uintptr_t>(player) + ck3::character::DEAD_FLAG))
        return refuse("player_dead");
    // Every engine function's first bytes are the md5-checked binary's: a
    // build that moved them is refused before anything is called.
#ifdef _WIN32
    namespace pins = bridge::loc_text_win;
#else
    namespace pins = bridge::demo_text;
#endif
    for (const auto& pin : pins::kPins) {
        const uintptr_t a = g_base_addr + pin.rva;
        uint8_t got[24] = {0};
        if (!is_mapped(a) || !safe_read_bytes(a, got, pin.n) || !pins::pin_matches(pin, got))
            return refuse("engine_function_mismatch", pin.name);
    }
    if (safe_read_had_fault()) return answer_memory_access_fault("script_action", response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("script_action");
        return false;
    }
    dt::Ops ops;
#ifdef _WIN32
    ops.guard_ctor = win_guard_ctor;
    ops.guard_dtor = reinterpret_cast<void (*)(void*)>(g_base_addr + ck3_win::funcs::GAME_STATE_GUARD_DTOR);
    ops.get = [](void* c, const char* k, uint64_t n) { return bridge::loc_text_win::get(g_base_addr, c, k, n); };
    ops.set = [](void* c, std::string* k, std::string* v) { bridge::loc_text_win::set(g_base_addr, c, k, v); };
    ops.remove = [](void* c, const char* k, uint64_t n) { bridge::loc_text_win::remove(g_base_addr, c, k, n); };
#else
    ops.guard_ctor = reinterpret_cast<void (*)(void*, int, const char*)>(g_base_addr + ck3::game_state_guard::CTOR_FN);
    ops.guard_dtor = reinterpret_cast<void (*)(void*)>(g_base_addr + ck3::game_state_guard::DTOR_FN);
    ops.get = reinterpret_cast<const std::string* (*)(void*, const char*, uint64_t)>(
        g_base_addr + ck3::localized_text::GET_FN);
    ops.set = reinterpret_cast<void (*)(void*, std::string*, std::string*)>(g_base_addr + ck3::localized_text::SET_FN);
    ops.remove = reinterpret_cast<void (*)(void*, const char*, uint64_t)>(
        g_base_addr + ck3::localized_text::REMOVE_FN);
#endif

    if (!game_state_free()) return refuse("game_state_busy", "the game's main thread holds the game state; nothing was called");
    const auto t0 = std::chrono::steady_clock::now();
    watchdog_arm(5);
    g_in_protected_region = true;
    int jsig = sigsetjmp(g_recovery_point, 1);
    if (jsig != 0) {
        g_in_protected_region = false; watchdog_disarm();
        log_stuck_at("demo_letter_text");
        bridge::g_sact_jumped.fetch_add(1, std::memory_order_relaxed);
        const int lock_mask = script_jump_engine_lock_mask();
        if (lock_mask) bridge::g_jump_engine_lock_held.fetch_add(1, std::memory_order_relaxed);
        ADLOG("DEMO_LETTER_TEXT WATCHDOG FIRED: slot=%d sig=%s engine_locks_held=%d%s\n", s.demo_slot,
              jsig == 2 ? "SIGALRM" : jsig == 1 ? "SIGSEGV" : "other", lock_mask,
              lock_mask ? " -- THE GAME WILL FREEZE: an engine lock was left held by the jump" : "");
        return refuse("handler_crashed");
    }
    bridge::g_sact_started.fetch_add(1, std::memory_order_relaxed);
    const dt::Result res = dt::run(ops, player, plan);
    bridge::g_sact_returned.fetch_add(1, std::memory_order_relaxed);
    g_in_protected_region = false; watchdog_disarm();
    const long long us = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - t0).count();
    ADLOG("demo_letter_text: slot=%d line=%d %s title=%zuB body=%zuB read_back=%d us=%lld actor=%u\n", s.demo_slot,
          s.demo_line, res.outcome, res.title_bytes, res.body_bytes, res.read_back_match ? 1 : 0, us, actor_id);
    const bool busy = std::strcmp(res.outcome, "slot_busy") == 0;
    if (busy) return refuse("slot_busy", plan.body_key.c_str());
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(res.read_back_match);
        r.key("action"); r.value_string("script_action");
        r.key("template"); r.value_string("demo_letter_text");
        r.key("outcome"); r.value_string(res.outcome);
        if (plan.line) { r.key("line"); r.value_int(s.demo_line); }
        else { r.key("slot"); r.value_int(s.demo_slot); }
        r.key("title_key"); r.value_string(plan.title_key.c_str());
        r.key("body_key"); r.value_string(plan.body_key.c_str());
        r.key("read_back"); r.value_string(res.read_back_match ? "match" : "mismatch");
        if (!res.read_back_match) { r.key("reason"); r.value_string("read_back_mismatch"); }
        r.key("us"); r.value_int(static_cast<int64_t>(us));
        r.end_object();
        *response_out = r.take();
    }
    return res.read_back_match;
}

bool do_script_action(const char* params_json, std::string* response_out) {
    namespace ow = bridge::offered_wars;
    namespace st = bridge::script_tpl;
    FaultScope fault_scope("script_action", response_out);
    auto refuse = [&](const char* why, const char* detail = nullptr) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("script_action");
            r.key("reason"); r.value_string(why);
            if (detail) { r.key("detail"); r.value_string(detail); }
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    const char* tname = json_get_string(params_json, "template");
    const st::Template t = st::template_by_name(tname ? tname : "");
    const bool window = t == st::Template::kSchemeWindow;
#ifdef CK3_BRIDGE_DEBUG_VERBS
    const bool fact = t == st::Template::kTestFact;
#else
    constexpr bool fact = false;
#endif
    if (t == st::Template::kNone || (window && !any_scheme_reopened()) || (fact && !bridge::reopened::any_on()))
        return refuse("unknown_template", tname);
    // A template whose own reads have no value on this CK3 build (build_gate.h; never the pinned one).
    if (const char* missing = bridge::build_gate::template_missing(tname))
        return refuse("unavailable_on_build", missing);
    // The demo templates exist only in a game launched with CK3_BRIDGE_DEMO=1
    // (see demo_mode.h); they are refused here, before an argument is read.
    if (st::is_demo_template(t) && !bridge::demo_mode::on())
        return refuse(bridge::demo_mode::kRefusalOff, tname);

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "script_action", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("script_action", why);
        return false;
    }
    const uint32_t actor_id = char_get_id(actor) & 0xFFFFFF;

    struct AskedWar { std::string cb; uint32_t claimant, title; };   // cb "": none to ask
    std::vector<AskedWar> asked_wars;
    st::Slots s;
    const char* why = nullptr;
    s.actor_title = primary_title_key_of(actor_id, &why);
    if (s.actor_title.empty()) return refuse(why ? why : "actor_not_script_addressable", "actor");

    auto char_key = [&](const char* field, std::string* out, bool required) -> bool {
        const int id = json_get_int(params_json, field);
        if (id <= 0) {
            if (required) { refuse("target_required", field); return false; }
            return true;
        }
        const char* w = nullptr;
        *out = primary_title_key_of(static_cast<uint32_t>(id), &w);
        if (out->empty()) { refuse(w ? w : "target_not_script_addressable", field); return false; }
        return true;
    };
    // The claimant of a claim war: by a title of his, or, a courtier with none, among the claimants of the war's title
    auto claimant_arg = [&](int title_id) -> bool {
        const int id = json_get_int(params_json, "claimant_id");
        if (id <= 0) return true;
        const char* w = nullptr;
        s.claimant_title = primary_title_key_of(static_cast<uint32_t>(id), &w);
        if (!s.claimant_title.empty()) return true;
        if (title_id > 0)
            s.court_claimant = court_claimant_of(actor_id, static_cast<uint32_t>(id), static_cast<uint32_t>(title_id), &w);
        if (!s.court_claimant.on) { refuse(w ? w : "claimant_not_script_addressable", "claimant_id"); return false; }
        return true;
    };
    auto key_arg = [&](const char* field, std::string* out) -> bool {
        const char* v = json_get_string(params_json, field);
        if (!v || !st::is_ident(v)) { refuse("bad_key", field); return false; }
        out->assign(v);
        return true;
    };

    uint32_t picked = 0;            // kSchemeWindow, kTestFact: the target's whole id
    // The demo templates' player (P, the game's own player id): through a title he holds, or, when he holds
    // none script resolves (a landless adventurer's x_ camp, an unlanded heir), unlanded: the templates
    // address him as random_player (st::player_ref). Only a character that is not there is refused.
    auto player_slot = [&](uint32_t pid) -> bool {
        const char* w = nullptr;
        s.player_title = primary_title_key_of(pid, &w);
        if (!s.player_title.empty()) return true;
        if (w && std::strcmp(w, "character_not_found") == 0) { refuse(w, "player"); return false; }
        s.player_unlanded = true;
        return true;
    };
    uintptr_t council_posref = 0;   // kCouncilTask: the chosen task's seat (pin read-back)
    switch (t) {
    case st::Template::kDeclareCheck:
    case st::Template::kDeclareWar: {
        if (!char_key("target_id", &s.target_title, true)) return false;
        if (!key_arg("cb", &s.cb)) return false;
        const int tid = json_get_int(params_json, "cb_title_id");
        if (!claimant_arg(tid)) return false;
        if (tid > 0) {
            const char* w = nullptr;
            s.war_title = title_key_of(static_cast<uint32_t>(tid), &w);
            if (s.war_title.empty()) return refuse(w ? w : "title_not_found", "cb_title_id");
        }
        if (st::terms_closed(s.cb, acts_reopened())) return refuse("cb_terms_for_ai", "cb");
        const int by = json_get_int(params_json, "claimant_id");
        asked_wars.push_back({s.cb, by > 0 ? static_cast<uint32_t>(by) : 0, tid > 0 ? static_cast<uint32_t>(tid) : 0});
        break;
    }
    case st::Template::kGift:
    case st::Template::kSway:
        if (!char_key("target_id", &s.target_title, true)) return false;
        break;
    case st::Template::kCouncilTask: {
        const char* task = json_get_string(params_json, "task");
        if (!task || !st::is_ident(task)) return refuse("bad_key", "task");
        // The task and its seat from the game's own council-task DB (as
        // set_council_task resolves them), so a key that is not a task is
        // refused here and the seat is the engine's.
        const char* seat_arg = json_get_string(params_json, "seat");
        const char* rows_why = nullptr;
        const auto rows = read_council_task_rows(&rows_why);
        if (rows_why) return refuse(rows_why);
        const auto pick = bridge::council_task_family::resolve(rows, task, seat_arg ? seat_arg : "");
        if (!pick.asked) return refuse("task_not_found", task);
        if (!pick.chosen) return refuse("seat_cannot_take_task", pick.asked->seat.c_str());
        s.task = pick.chosen->name;
        s.seat = pick.chosen->seat;
        council_posref = safe_read<uintptr_t>(pick.chosen->obj + TASKTYPE_POSREF);
        if (!st::is_ident(s.task) || !st::is_ident(s.seat)) return refuse("task_key_unreadable");
        if (!char_key("target_character_id", &s.task_target_char, false)) return false;
        const int ttid = json_get_int(params_json, "target_title_id");
        if (ttid > 0) {
            const char* w = nullptr;
            s.task_target_county = title_key_of(static_cast<uint32_t>(ttid), &w);
            if (s.task_target_county.empty()) return refuse(w ? w : "title_not_found", "target_title_id");
        }
        break;
    }
    case st::Template::kSetPolicy:
    case st::Template::kClearPolicy: {
        const char* p = json_get_string(params_json, "policy");
        if (!p || !st::policy_variable(p)) return refuse("unknown_policy", p);
        s.policy = p;
        break;
    }
    // The incoming-proposal queue. Every argument is checked against
    // script_templates.h's tables; the refusal codes are the header's (one
    // place), sent as they come back from compose or the checks below.
    case st::Template::kProposalSeat: {
        bool on = false;
        if (!json_get_bool_strict(params_json, "on", &on)) return refuse(st::kProposalArgOn, "on");
        s.proposal_on = on;
        break;
    }
    case st::Template::kProposalPolicy: {
        const char* cls = json_get_string(params_json, "class");
        const char* ans = json_get_string(params_json, "answer");
        s.proposal_class = cls ? cls : "";
        s.proposal_answer = st::proposal_policy_answer(ans ? ans : "");
        break;   // compose refuses bad_class / bad_answer
    }
    case st::Template::kProposalList:
        break;
    case st::Template::kProposalAnswer: {
        const char* ans = json_get_string(params_json, "answer");
        const char* by = json_get_string(params_json, "by");
        s.proposal_id = json_get_int(params_json, "proposal_id");
        s.proposal_answer = st::proposal_answer_code(ans ? ans : "");
        s.proposal_by = st::proposal_by_code(by ? by : "");
        break;   // compose refuses bad_proposal_id / bad_answer / bad_by
    }
    case st::Template::kEndWar: {
        // The enemy LEADER, and the terms from the actor's side
        // (absent = the read-only listing). Enemy_landless = true for a leader who
        // holds no title (a rebel): no title is resolved for him, the war is matched by side.
        bool landless = false;
        if (json_has_key(params_json, "enemy_landless") &&
            json_get_bool_strict(params_json, "enemy_landless", &landless) && landless) {
            if (json_get_int(params_json, "target_id") <= 0) return refuse("target_required", "target_id");
            s.enemy_landless = true;
        } else if (!char_key("target_id", &s.target_title, true)) {
            return false;
        }
        const char* terms = json_get_string(params_json, "terms");
        if (terms && terms[0]) {
            if (!st::is_peace_terms(terms)) return refuse("bad_peace_terms", terms);
            s.peace_terms = terms;
        }
        break;
    }
    case st::Template::kGoldReserve: {
        // The actor's own reserve; `amount` whole gold, `move`
        // (a JSON boolean, absent = false) also moves the gold held now into it.
        if (!json_has_key(params_json, "amount")) return refuse("amount_required", "amount");
        s.reserve_gold = json_get_int(params_json, "amount");
        bool mv = false;
        if (json_has_key(params_json, "move") && !json_get_bool_strict(params_json, "move", &mv))
            return refuse("bad_move", "move");
        s.reserve_move = mv;
        break;   // compose refuses bad_reserve_amount
    }
    case st::Template::kActivity: {
        // `activity` (absent = the listing) and `host` (a JSON boolean,
        // absent = false); compose refuses a type outside kActivityTypes.
        const char* a = json_get_string(params_json, "activity");
        if (a && a[0]) s.activity = a;
        bool host = false;
        if (json_has_key(params_json, "host") && !json_get_bool_strict(params_json, "host", &host))
            return refuse("bad_host", "host");
        s.activity_host = host;
        bool leave = false;   // Leave the activity he is a guest in (a JSON boolean)
        if (json_has_key(params_json, "leave") && !json_get_bool_strict(params_json, "leave", &leave))
            return refuse("bad_leave", "leave");
        s.activity_leave = leave;
        break;
    }
    case st::Template::kClaimPriceFacts:
    case st::Template::kOwnStanding:
        break;   // the actor only
    // The demo templates. The actor is the mind; the player is the bridge's own
    // read of the game's player id, never a parameter (a letter only ever goes to
    // the human). Runtime keys are checked by compose (is_demo_rt_key).
    case st::Template::kDemoMark: {
        bool on = false;
        if (!json_get_bool_strict(params_json, "on", &on)) return refuse("bad_on", "on");
        s.demo_on = on;
        const char* pk = json_get_string(params_json, "persona_key");
        if (pk && pk[0]) s.demo_persona_key = pk;
        break;
    }
    case st::Template::kDemoLetter:
    case st::Template::kDemoToast:
    case st::Template::kDemoHerald:
    case st::Template::kDemoVerdict: {
        const uint32_t pid = demo_human_player_id();
        if (pid == 0) return refuse("no_player");
        if (!player_slot(pid)) return false;
        const char* tk = json_get_string(params_json, "title_key");
        const char* bk = json_get_string(params_json, "body_key");
        if (tk) s.demo_title_key = tk;
        if (bk) s.demo_body_key = bk;
        // demo_letter's optional slot (0..3: that slot only); compose checks the range
        // and refuses it on every other template.
        if (json_has_key(params_json, "slot")) {
            const int slot = json_get_int(params_json, "slot");
            if (slot < 0) return refuse("bad_slot", "slot");
            s.demo_slot = slot;
        }
        // demo_verdict offer=true (the ruined window) / epilogue=true (the stored account in the window);
        // compose refuses them on every other template
        for (const char* flag : {"offer", "epilogue"}) {
            if (!json_has_key(params_json, flag)) continue;
            bool v = false;
            if (!json_get_bool_strict(params_json, flag, &v)) return refuse("bad_verdict_flag", flag);
            (flag[0] == 'o' ? s.demo_offer : s.demo_epilogue) = v;
        }
        if (json_has_key(params_json, "probe")) {   // demo_letter slot=k probe=true: read only (compose checks)
            bool probe = false;
            if (!json_get_bool_strict(params_json, "probe", &probe)) return refuse("bad_probe", "probe");
            s.demo_probe = probe;
        }
        break;
    }
    case st::Template::kDemoPact: {
        const uint32_t pid = demo_human_player_id();
        if (pid == 0) return refuse("no_player");
        if (!player_slot(pid)) return false;
        if (!json_has_key(params_json, "pact_no")) return refuse("bad_pact_no", "pact_no");
        s.demo_pact_no = json_get_int(params_json, "pact_no");
        if (json_has_key(params_json, "truce_years")) s.demo_truce_years = json_get_int(params_json, "truce_years");
        if (json_has_key(params_json, "gold")) s.demo_gold = json_get_int(params_json, "gold");
        if (json_has_key(params_json, "alliance")) {
            bool al = false;
            if (!json_get_bool_strict(params_json, "alliance", &al)) return refuse("bad_alliance", "alliance");
            s.demo_alliance = al;
        }
        // the player's terms and the war's end (compose checks every range and the county's key)
        if (json_has_key(params_json, "peace")) s.demo_peace = json_get_int(params_json, "peace");
        if (json_has_key(params_json, "vassal")) s.demo_vassal = json_get_int(params_json, "vassal");
        if (json_has_key(params_json, "answer")) s.demo_answer = json_get_int(params_json, "answer");
        if (json_has_key(params_json, "county_to")) s.demo_county_to = json_get_int(params_json, "county_to");
        if (const char* ck = json_get_string(params_json, "county")) s.demo_county = ck;
        break;
    }
    case st::Template::kDemoBook: {
        // The in-game Chronicle's counts; compose checks the ranges (bad_book_counts).
        const uint32_t pid = demo_human_player_id();
        if (pid == 0) return refuse("no_player");
        if (!player_slot(pid)) return false;           // a landless player still reads his book
        if (!json_has_key(params_json, "pages") || !json_has_key(params_json, "letters") ||
            !json_has_key(params_json, "note"))
            return refuse("bad_book_counts", "pages, letters and note are required");
        s.demo_book_pages = json_get_int(params_json, "pages");
        s.demo_book_letters = json_get_int(params_json, "letters");
        s.demo_note_ix = json_get_int(params_json, "note");
        break;
    }
    case st::Template::kDemoFlag: {
        // One ck3demo_flag_* on the human, never on another: no character is taken. compose checks the name.
        const uint32_t pid = demo_human_player_id();
        if (pid == 0) return refuse("no_player");
        if (!player_slot(pid)) return false;
        bool on = false;
        if (!json_get_bool_strict(params_json, "on", &on)) return refuse("bad_on", "on");
        s.demo_on = on;
        if (const char* f = json_get_string(params_json, "flag")) s.demo_flag = f;
        break;
    }
    case st::Template::kDemoSeatPlayer: {
        // The human is P (the game's own player id, never a parameter); the
        // title is checked by compose (is_demo_seat_title).
        const uint32_t pid = demo_human_player_id();
        if (pid == 0) return refuse("no_player");
        if (!player_slot(pid)) return false;
        const char* st_key = json_get_string(params_json, "seat_title");
        if (st_key) s.demo_seat_title = st_key;
        break;
    }
    case st::Template::kDemoLocProbe: {
        const char* k = json_get_string(params_json, "key");
        if (k) s.demo_body_key = k;
        break;
    }
    case st::Template::kDemoLetterText: {
        // Native: never composed into script (compose refuses it). The reads so far (the actor, his
        // title) decide here, before the engine is touched, as the composed templates do below.
        if (safe_read_had_fault()) return answer_memory_access_fault("script_action", response_out);
        return do_demo_letter_text(params_json, actor_id, response_out);
    }
    case st::Template::kWarCheck: {
        // `wars`: "<casus belli>:<title id or 0>:<claimant id or 0>", comma separated. One whose title or claimant has no
        // name here keeps its place with no casus belli, and gets no answer.
        if (!char_key("target_id", &s.target_title, true)) return false;
        const char* list = json_get_string(params_json, "wars");
        if (!list || !list[0]) return refuse("wars_required", "wars");
        std::stringstream all{std::string(list)};
        for (std::string one; std::getline(all, one, ',');) {
            char cb[96] = {}; unsigned title = 0, claimant = 0; int used = 0;
            if (std::sscanf(one.c_str(), "%95[a-z0-9_]:%u:%u%n", cb, &title, &claimant, &used) != 3 ||
                used != static_cast<int>(one.size()) || !st::is_ident(cb)) return refuse("bad_war", "wars");
            const char* w = nullptr;
            st::Slots::War war{cb, title ? title_key_of(title, &w) : "", claimant ? primary_title_key_of(claimant, &w) : ""};
            if (claimant && war.claimant.empty() && title) war.court = court_claimant_of(actor_id, claimant, title, &w);
            if ((title && war.title.empty()) || (claimant && war.claimant.empty() && !war.court.on)) war = {};
            asked_wars.push_back({st::terms_closed(war.cb, acts_reopened()) ? "" : war.cb, claimant, title});
            s.wars.push_back(war);
        }
        break;
    }
    case st::Template::kSchemeWindow: {
        const char* name = json_get_string(params_json, "interaction_type");
        const scheme_window::Scheme* const which = scheme_window::scheme_of(name ? name : "");
        if (!which || !played::open_rule_for(which->interaction)) return refuse("scheme_closed", "interaction_type");
        const int id = json_get_int(params_json, "target_id");
        void* const him = id > 0 ? lookup_character(static_cast<uint32_t>(id) & 0xFFFFFF) : nullptr;
        if (const char* no = actor_refusal(him)) return refuse(no, "target_id");
        picked = char_get_id(him);
        s.scheme = which->interaction;
        const std::string changed = scheme_files_differ(*which);
        if (!changed.empty()) return refuse("scheme_files_changed", changed.c_str());
        break;
    }
#ifdef CK3_BRIDGE_DEBUG_VERBS
    case st::Template::kTestFact: {
        const char* name = json_get_string(params_json, "fact");
        const test_facts::Fact* const f = test_facts::fact_of(name ? name : "");
        if (!f) return refuse("bad_fact", "fact");
        s.scheme = f->name;
        if (!f->on_target) break;
        const int id = json_get_int(params_json, "target_id");
        void* const him = id > 0 ? lookup_character(static_cast<uint32_t>(id) & 0xFFFFFF) : nullptr;
        if (const char* no = actor_refusal(him)) return refuse(no, "target_id");
        picked = char_get_id(him);
        break;
    }
#endif
    case st::Template::kCbPrices: {
        // The defender, the casus belli keys (`cbs`, comma separated, each a kCbPrices row:
        // compose refuses any other), and as declare_war the claimant and the war's title when given.
        if (!char_key("target_id", &s.target_title, true)) return false;
        if (!claimant_arg(json_get_int(params_json, "cb_title_id"))) return false;
        const char* list = json_get_string(params_json, "cbs");
        if (!list || !list[0]) return refuse("cbs_required", "cbs");
        std::string one_cb;
        for (const char* p = list;; ++p) {
            if (*p == ',' || *p == 0) {
                if (!one_cb.empty()) {
                    if (!st::is_ident(one_cb)) return refuse("bad_cb_key", "cbs");
                    s.price_cbs.push_back(one_cb);
                }
                one_cb.clear();
                if (*p == 0) break;
            } else if (*p != ' ') {
                one_cb += *p;
            }
        }
        const int tid = json_get_int(params_json, "cb_title_id");
        if (tid > 0) {
            const char* w = nullptr;
            s.war_title = title_key_of(static_cast<uint32_t>(tid), &w);
            if (s.war_title.empty()) return refuse(w ? w : "title_not_found", "cb_title_id");
        }
        break;
    }
    default:
        return refuse("unknown_template");
    }
    // A declaration, and the reads that check and price one, are the ruler's own: the game takes him for a played one
    // while the script runs, asks him a player's terms and takes a player's price (asked_as_played.h). Nothing else here
    // is; of a ruler no session holds, nothing at all.
    const bool war_script = t == st::Template::kDeclareWar || t == st::Template::kDeclareCheck ||
                            t == st::Template::kWarCheck || t == st::Template::kCbPrices;
    const uint32_t as_whom = window || picked ? (asked_as_played_ready() && on_game_thread() ? seat_ruler(char_get_id(actor)) : 0)
                                    : war_script && act_as_played_ready(false) ? seat_ruler(char_get_id(actor)) : 0;
    s.as_played = as_whom != 0;
    s.played_open = acts_reopened();
    if (safe_read_had_fault()) return answer_memory_access_fault("script_action", response_out);
    if ((window || picked) && !as_whom) return refuse("asked_as_played_unavailable");

    // Each war asked for beside the game's own list for its casus belli on him, read once a casus belli. (Behind a latched
    // scope nothing is asked: the send below is refused.) The list is read with the ruler taken for whom the check and the
    // send below take him: its triggers ask who runs him too. One open only as a played ruler's is refused by compose().
    if (!asked_wars.empty() && !bridge::scope_latched()) {
        const uint32_t him = static_cast<uint32_t>(json_get_int(params_json, "target_id"));
        std::map<std::string, ow::Offered> offers;
        {
            played::PlayedScope as_played(as_whom ? as_whom : played::scope_state().actor);
            played::BridgeCall call(as_whom ? played::Where::Act : played::where_state());
            for (auto& w : asked_wars) {
                if (!s.as_played && st::is_played_cb(w.cb)) w.cb.clear();
                if (!w.cb.empty() && !offers.count(w.cb)) offers[w.cb] = offered_wars_of(actor_id, him, w.cb);
            }
        }
        for (size_t j = 0; j < asked_wars.size(); ++j) {
            const auto& w = asked_wars[j];
            if (w.cb.empty()) continue;
            const ow::Answer a = ow::is_offered(offers[w.cb], actor_id, w.claimant, w.title);
            if (t == st::Template::kWarCheck) {
                if (a == ow::Answer::kUnread) s.wars[j] = {};
                else s.wars[j].offered = a == ow::Answer::kYes;
            } else if (a != ow::Answer::kYes) {
                return refuse(a == ow::Answer::kNo ? "war_not_offered" : "war_offers_unread", "cb_title_id");
            }
        }
    }

    // How long it takes and the scheme it ends, by the functions the game's own window calls.
    bridge::SchemeBefore before;
    if (window) {
        played::PlayedScope as_played(as_whom);
        played::BridgeCall call(played::Where::Act);
        const scheme_window::Scheme* const which = scheme_window::scheme_of(s.scheme);
        const char* const unread = bridge::scheme_before_start(bridge::scheme_type_by_name(which ? which->type : ""), actor,
                                                               lookup_character(picked & 0xFFFFFF), &before);
        if (unread) ADLOG("scheme_window: %s: how long and which scheme ends not read: %s\n", s.scheme.c_str(), unread);
    }

    char tok[32];
    snprintf(tok, sizeof(tok), "%s%u", st::kTokenPrefix, g_script_token.fetch_add(1) + 1);
    s.token = tok;
    st::g_price_source.store(&price_of_the_files, std::memory_order_release);
    const st::Composed c = st::compose(t, s);
    if (!c.ok) return refuse(c.why.c_str());

    const uintptr_t addr = g_base_addr + ck3::console_handlers::CMD_EFFECT;
    if (!is_mapped(addr)) return refuse("effect_handler_not_mapped");
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("script_action");
        return false;
    }
    const GameLogs logs = find_game_logs();
    const long long dbg0 = file_size_of(logs.debug), err0 = file_size_of(logs.error);

    // The handler's ABI (SResult* h(SResult*, const SCommandData*)) and the game's
    // std::string layout per OS: console_call.h (one argument, the script).
    namespace cc = bridge::console_call;
    auto handler = reinterpret_cast<void* (*)(void*, const void*)>(addr);
    cc::Arg args[1] = {cc::arg(c.script.c_str(), c.script.size())};
    cc::CommandData cmd; memset(&cmd, 0, sizeof(cmd));
    cmd.args = args; cmd.arg_count = 1;
    cc::Result result;

    // Declared before the sigsetjmp, so a fault's jump leaves it to end at the return.
    played::PlayedScope as_played(as_whom ? as_whom : played::scope_state().actor);
    played::BridgeCall call(as_whom ? played::Where::Act : played::where_state());
    played::PickScope pick(picked);
    if (!game_state_free()) return refuse("game_state_busy", "the game's main thread holds the game state; nothing was called");
    // The game's guard first and given back last (game_state_hold.h): the fake scope lives only inside, where the
    // main thread pushes none of its own. Taken before the watchdog on purpose: a jump out of a half-taken guard
    // would keep the engine's mutex for good, and a frame that began since the wait above ends by itself.
    bridge::GameStateHold hold = game_state_hold();
    hold.take("ck3_bridge:script_action");
    uint64_t saved_rng = 0;
    const bool rng_armed = arm_fake_random_scope(&saved_rng);
    const auto t0 = std::chrono::steady_clock::now();
    watchdog_arm(5);
    g_in_protected_region = true;
    int jsig = sigsetjmp(g_recovery_point, 1);
    if (jsig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        const bool gave_back = hold.release();
        g_in_protected_region = false; watchdog_disarm();
        log_stuck_at(tok);
        if (gave_back) ADLOG("%s: the game state held for the call was given back\n", tok);
        // A jump out of the effect is never silent. Which
        // engine game-state mutexes does this thread still own? A jump inside
        // the engine's game-state lock (FUN_076fbc00 takes the acquisition
        // mutex, then the game-state mutex) leaves them held, and the main
        // thread's next frame then blocks for good (the hang).
        bridge::g_sact_jumped.fetch_add(1, std::memory_order_relaxed);
        const int lock_mask = script_jump_engine_lock_mask();
        if (lock_mask) bridge::g_jump_engine_lock_held.fetch_add(1, std::memory_order_relaxed);
        const long long jus = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - t0).count();
        ADLOG("SCRIPT WATCHDOG FIRED: %s template=%s sig=%s us=%lld "
              "engine_locks_held=%d (1 acquisition, 2 game state)%s\n",
              tok, tname, jsig == 2 ? "SIGALRM" : jsig == 1 ? "SIGSEGV" : "other", jus, lock_mask,
              lock_mask ? " -- THE GAME WILL FREEZE: an engine lock was left held by the jump" : "");
        return refuse("handler_crashed");
    }
    ADLOG("script_action: %s %s (%zu bytes) actor=%u\n", tname, tok, c.script.size(), actor_id);
    bridge::g_sact_started.fetch_add(1, std::memory_order_relaxed);
    handler(&result, &cmd);
    bridge::g_sact_returned.fetch_add(1, std::memory_order_relaxed);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    hold.release();
    g_in_protected_region = false; watchdog_disarm();
    const long long us = std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now() - t0).count();

    const bool ran = result.success != 0;
    const std::string msg = result.message(1024);
    // Every template writes its marker last, so once the marker is in debug.log
    // the script's own errors (run_interaction's reason) are in error.log. The
    // read is made HERE, on the game thread, where no other script action can
    // run between the call and the read (so the errors are this call's). Never a
    // wait here (the drain holds the session mutex): a marker the game's logger
    // has not written yet is `unseen`, and the caller reads it with
    // query_script_log.
    st::Marker m = st::Marker::kUnseen;
    std::string dbg_text;
    std::vector<std::string> marks;
    if (ran && !logs.debug.empty()) {
        dbg_text = read_from(logs.debug, dbg0);
        m = st::marker_in(dbg_text, s.token);
        marks = st::token_marks(dbg_text, s.token);
    }
    // end_war with no terms writes nothing to the game; the action
    // log says so (action_log_row.h: read_only -> verdict "read").
    const bool read_only = (t == st::Template::kEndWar && s.peace_terms.empty()) ||
                           (t == st::Template::kActivity && !s.activity_host && !s.activity_leave) ||
                           t == st::Template::kClaimPriceFacts || t == st::Template::kCbPrices ||
                           t == st::Template::kDemoLocProbe ||
                           (t == st::Template::kDemoLetter && s.demo_probe) ||
                           t == st::Template::kDeclareCheck || t == st::Template::kWarCheck ||
                           t == st::Template::kOwnStanding || window;
    const auto errs = st::console_effect_errors(read_from(logs.error, err0));
    ADLOG("script_action: %s returned %d guard=%s errors=%zu us=%lld\n", tok, ran ? 1 : 0,
          st::marker_name(m), errs.size(), us);
    // The council_task template pins the seat it set (council_pin.h) on
    // the seat's own read-back, as the native path does; a refused or failed
    // script pins nothing.
    const char* ai_pin = nullptr;
    if (t == st::Template::kCouncilTask) {
        if (ran && m != st::Marker::kRefused) {
            const uintptr_t pos = find_council_position(actor, council_posref, nullptr);
            std::string now;
            if (pos) {
                const uintptr_t cur = safe_read<uintptr_t>(pos + ck3::globals::COUNCIL_POS_CURRENT_TASK);
                if (cur && is_mapped(cur)) now = ad_read_std_string(cur + CTT_NAME);
            }
            ai_pin = council_pin_arm(actor_id,
                                     pos ? safe_read<uint32_t>(pos + ck3::globals::COUNCIL_POS_KEY) : 0,
                                     pos != 0, !now.empty() && now == s.task);
        } else {
            ai_pin = bridge::council_pin::arm_name(bridge::council_pin::Arm::kNotApplied);
        }
    }
    if (ran && (t == st::Template::kSetPolicy || t == st::Template::kClearPolicy) &&
        m == st::Marker::kRan) {
        std::lock_guard<std::mutex> lk(g_policy_mu);
        g_policy_ledger[actor_id][s.policy] = (t == st::Template::kSetPolicy);
    }
    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(ran);
        r.key("action"); r.value_string("script_action");
        r.key("template"); r.value_string(tname);
        r.key("actor_id"); r.value_uint(actor_id);
        r.key("token"); r.value_string(tok);
        r.key("script"); r.value_string(c.script.c_str(), c.script.size());
        r.key("engine_result"); r.value_string(msg.c_str(), msg.size());
        r.key("guard"); r.value_string(st::marker_name(m));
        r.key("marks"); r.begin_array();
        for (const auto& w : marks) r.value_string(w.c_str(), w.size());
        r.end_array();
        if (!s.peace_terms.empty()) { r.key("terms"); r.value_string(s.peace_terms.c_str()); }
        r.key("read_only"); r.value_bool(read_only);
        if (war_script && s.played_open) { r.key("as_played"); r.value_bool(s.as_played); }
        if (window || picked) {
            // whom the script was told to take for the target, and how often it was: once, or nothing it says counts
            r.key("target_id"); r.value_uint(picked & 0xFFFFFF);
            r.key("picked"); r.value_uint(pick.now().yes);
            r.key("asked_of"); r.value_uint(pick.now().asked);
        }
        if (window) {   // a key that is not there was not read
            if (before.days > 0) { r.key("phase_days"); r.value_int(before.days); }   // for a test beside the running scheme's
            if (!before.takes.empty()) { r.key("takes"); r.value_string(before.takes.c_str(), before.takes.size()); }
            if (before.replaces == bridge::SchemeBefore::kNone) { r.key("replaces"); r.value_null(); }
            if (before.replaces == bridge::SchemeBefore::kOne) {
                r.key("replaces"); r.begin_object();
                r.key("scheme_id"); r.value_uint(before.scheme_id);
                r.key("type"); r.value_string(before.type.c_str(), before.type.size());
                if (before.target_id) { r.key("target_id"); r.value_uint(before.target_id); }
                if (!before.target_name.empty()) { r.key("target_name"); r.value_string(before.target_name.c_str(), before.target_name.size()); }
                r.end_object();
            }
        }
        emit_errors(r, errs);
        r.key("logs_found"); r.value_bool(!logs.debug.empty() && !logs.error.empty());
        emit_log_channel(r, read_log_channel());
        r.key("debug_log_offset"); r.value_int(dbg0);
        r.key("error_log_offset"); r.value_int(err0);
        if (!s.seat.empty()) { r.key("seat"); r.value_string(s.seat.c_str()); }
        if (!s.task.empty()) { r.key("task_used"); r.value_string(s.task.c_str()); }
        if (ai_pin) { r.key("ai_pin"); r.value_string(ai_pin); }
        r.key("rng_armed"); r.value_bool(rng_armed);
        r.key("elapsed_us"); r.value_int(us);
        if (t == st::Template::kProposalList || t == st::Template::kProposalAnswer)
            emit_proposal_window(r, t == st::Template::kProposalList, st::proposal_window(dbg_text, s.token));
        if (t == st::Template::kDemoLocProbe) {
            const st::DemoWindow w = st::demo_window(dbg_text, s.token);
            r.key("window_complete"); r.value_bool(w.complete);
            r.key("lines"); r.begin_array();
            for (const auto& l : w.lines) r.value_string(l.c_str(), l.size());
            r.end_array();
        }
        if (!ran) { r.key("reason"); r.value_string("effect_handler_refused"); }
        r.end_object();
        *response_out = r.take();
    }
    return ran;
}

bool do_query_script_log(const char* params_json, std::string* response_out) {
    namespace st = bridge::script_tpl;
    // The channel reading is two scalar .bss reads and the game
    // date, through safe_read; a fault answers typed, never a silent 0.
    FaultScope fault_scope("query_script_log", response_out);
    const GameLogs logs = find_game_logs();
    ResponseBuilder r; r.begin_object();
    r.key("action"); r.value_string("query_script_log");
    r.key("logs_found"); r.value_bool(!logs.debug.empty() && !logs.error.empty());
    emit_log_channel(r, read_log_channel());
    const char* count = json_get_string(params_json, "count");
    if (count && count[0]) {
        // The policy mod's lines (CK3AGENT_POLICY_*) in the whole debug.log.
        std::string word(count);
        if (!st::is_count_word(word)) {
            r.key("success"); r.value_bool(false);
            r.key("reason"); r.value_string("bad_count_word");
            r.end_object();
            if (response_out) *response_out = r.take();
            return false;
        }
        const std::string text = read_from(logs.debug, 0, 8u * 1024 * 1024);
        int n = 0;
        std::vector<std::string> last;
        for (size_t p = 0; p < text.size();) {
            size_t e = text.find('\n', p);
            if (e == std::string::npos) e = text.size();
            std::string_view line(text.data() + p, e - p);
            if (line.find(word) != std::string_view::npos) {
                ++n;
                last.emplace_back(line);
                if (last.size() > 8) last.erase(last.begin());
            }
            p = e + 1;
        }
        r.key("success"); r.value_bool(!logs.debug.empty());
        r.key("count"); r.value_int(n);
        r.key("last"); r.begin_array();
        for (const auto& l : last) r.value_string(l.c_str(), std::min(l.size(), (size_t)400));
        r.end_array();
        r.end_object();
        if (response_out) *response_out = r.take();
        return true;
    }
    bool lines_flag = false;
    if (json_get_bool_strict(params_json, "proposal_lines", &lines_flag) && lines_flag) {
        // The proposal queue's HELD / RESOLVED / VOID lines written
        // since debug_log_offset (a pure read). next_offset is where the next
        // read starts; a debug.log shorter than the offset (a new game) reads
        // from 0 and says so (log_restarted).
        long long off = json_get_int(params_json, "debug_log_offset");
        if (off < 0) off = 0;
        const long long size = file_size_of(logs.debug);
        const bool restarted = size >= 0 && size < off;
        if (restarted) off = 0;
        const std::string text = read_from(logs.debug, off, 8u * 1024 * 1024);
        r.key("success"); r.value_bool(!logs.debug.empty());
        r.key("log_restarted"); r.value_bool(restarted);
        r.key("lines"); r.begin_array();
        size_t consumed = 0;
        for (size_t p = 0; p < text.size();) {
            const size_t e = text.find('\n', p);
            if (e == std::string::npos) break;   // a partial last line is read next time
            consumed = e + 1;
            st::ProposalLogLine pl;
            if (st::parse_proposal_log_line(std::string_view(text.data() + p, e - p), &pl)) {
                bool wanted = false;
                for (const char* w : st::kProposalLogWords) wanted |= (pl.word == w);
                if (wanted) {
                    r.begin_object();
                    r.key("word"); r.value_string(pl.word.c_str(), pl.word.size());
                    r.key("fields"); r.begin_array();
                    for (const auto& f : pl.fields) r.value_string(f.c_str(), std::min(f.size(), (size_t)200));
                    r.end_array();
                    r.key("date");
                    if (pl.date.empty()) r.value_null(); else r.value_string(pl.date.c_str(), pl.date.size());
                    r.end_object();
                }
            }
            p = e + 1;
        }
        r.end_array();
        // read_from returns the TAIL when more than its cap was written: the
        // offset of what it returned is size - text.size().
        const long long base = (size >= 0 && size - (long long)text.size() > off) ? size - (long long)text.size() : off;
        r.key("next_offset"); r.value_int(base + (long long)consumed);
        r.end_object();
        if (response_out) *response_out = r.take();
        return true;
    }
    const int pcid = json_get_int(params_json, "character_id");
    if (pcid > 0) {
        // The standing policies this bridge set for the character, and whether
        // the game logged the policy mod enabled (scanned until seen once).
        if ((!g_policy_mod_seen.load() || !g_proposal_mod_seen.load()) && !logs.debug.empty()) {
            const std::string head = read_from(logs.debug, 0, 4u * 1024 * 1024);
            if (head.find(st::kPolicyModEnabledLine) != std::string::npos) g_policy_mod_seen.store(true);
            if (head.find(st::kProposalModEnabledLine) != std::string::npos) g_proposal_mod_seen.store(true);
        }
        r.key("success"); r.value_bool(true);
        r.key("character_id"); r.value_uint((uint32_t)pcid & 0xFFFFFF);
        r.key("proposal_mod_enabled");
        if (logs.debug.empty()) r.value_null(); else r.value_bool(g_proposal_mod_seen.load());
        r.key("mod_enabled");
        if (logs.debug.empty()) r.value_null(); else r.value_bool(g_policy_mod_seen.load());
        r.key("policies"); r.begin_object();
        {
            std::lock_guard<std::mutex> lk(g_policy_mu);
            auto it = g_policy_ledger.find((uint32_t)pcid & 0xFFFFFF);
            for (const auto& p : st::kPolicies) {
                r.key(p.policy);
                if (it != g_policy_ledger.end() && it->second.count(p.policy)) r.value_bool(it->second.at(p.policy));
                else r.value_bool(false);
            }
        }
        r.end_object();
        r.end_object();
        if (response_out) *response_out = r.take();
        return true;
    }
    const char* token = json_get_string(params_json, "token");
    if (!token || !st::token_ok(token)) {
        r.key("success"); r.value_bool(false);
        r.key("reason"); r.value_string("bad_token");
        r.end_object();
        if (response_out) *response_out = r.take();
        return false;
    }
    const long long dbg0 = json_get_int(params_json, "debug_log_offset");
    const long long err0 = json_get_int(params_json, "error_log_offset");
    const std::string dbg_text = read_from(logs.debug, dbg0);
    const st::Marker m = st::marker_in(dbg_text, token);
    const auto marks = st::token_marks(dbg_text, token);
    const auto errs = st::console_effect_errors(read_from(logs.error, err0));
    r.key("success"); r.value_bool(!logs.debug.empty());
    r.key("token"); r.value_string(token);
    r.key("guard"); r.value_string(st::marker_name(m));
    r.key("marks"); r.begin_array();
    for (const auto& w : marks) r.value_string(w.c_str(), w.size());
    r.end_array();
    emit_errors(r, errs);
    // A proposal template's window, read late (the logger had not
    // written it when do_script_action answered): both readings, the caller
    // takes the one of the template it sent.
    const st::ProposalWindow pw = st::proposal_window(dbg_text, token);
    if (pw.begun) {
        emit_proposal_window(r, true, pw);
        emit_proposal_window(r, false, pw);
    }
    r.end_object();
    if (response_out) *response_out = r.take();
    return true;
}

// ===========================================================================
// faith_lookup_by_key — resolve a faith_id from a faith key string ("catholic",
// "asatru", "norse_pagan", …) by scanning FAITH_DB. FAITH_DB is a
// TPdxRefDatabase<CFaith,8>: capacity at db+0x2c, table at db+0x20, per-entry
// stride 0x10 with the CFaith* at table+8+id*0x10 and the validity/id at
// entry+faith::FAITH_ID (+0x08, FULL 32-bit). The human-readable faith key
// lives at faith::FAITH_KEY (+0x98). Returns 0xFFFFFFFF on miss.
// (mirrors faith_lookup above; companion to do_set_character_faith.)
// ===========================================================================
static uint32_t faith_lookup_by_key(const std::string& key) {
    if (key.empty()) return 0xFFFFFFFF;
    uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3::globals::FAITH_DB);
    if (!db) return 0xFFFFFFFF;
    uint32_t cap = safe_read<uint32_t>(db + ck3::hash_map::CAPACITY);     // db+0x2c
    uintptr_t table = safe_read<uintptr_t>(db + ck3::hash_map::TABLE_PTR); // db+0x20
    if (!table || cap == 0) return 0xFFFFFFFF;
    // cap can be a 1024-slot allocation; clamp the scan to a sane bound.
    if (cap > 4096) cap = 4096;
    for (uint32_t idx = 0; idx < cap; ++idx) {
        uintptr_t entry = safe_read<uintptr_t>(
            table + ck3::hash_map::ENTRY_HEADER_SIZE + (uintptr_t)idx * ck3::hash_map::ENTRY_STRIDE);
        if (!entry || !is_mapped(entry)) continue;
        if (safe_read<uint32_t>(entry + faith::FAITH_ID) != idx) continue;  // valid live faith
        std::string k = ad_read_std_string(entry + faith::FAITH_KEY);
        if (k == key) return idx;
    }
    return 0xFFFFFFFF;
}

// ===========================================================================
// do_set_character_faith — convert the ACTOR's OWN faith to a target faith.
//
// THE convert-own-faith lever. CK3's in-game path (convert_to_religion_interaction)
// only opens a GUI faith_conversion view — its on_accept fires NO scripted
// set_character_faith, so it is un-callable headless. The actual conversion is
// performed by the engine setter SetFaithOnCharacter @ funcs::SET_FAITH
// (0x0666bc40), signature SetFaithOnCharacter(CCharacter*, uint faith_id,
// char fire_onaction, char head_of_faith_cleanup). Decompile-verified
// Per re_religion_conversion_holywar.md: it looks the faith up in _g_FaithDB by
// id, writes char+0xB4 (FAITH_ID_DIRECT), and — with the two trailing flags = 1 —
// fires on_faith_conversion (OnActionManager_Dispatch event 0x33), runs the
// modifier/HoF/title recalc, and the head-of-faith cleanup. It takes a faith_id
// INTEGER, NOT a faith-scope object → NO scope_ctx frame needed.
//
// Request: { "actor_id": <int>, "faith": "<faith_key>" }   (e.g. "catholic")
//      or  { "actor_id": <int>, "faith_id": <int> }
//
// Legitimacy: this is the engine's own setter (the same function the GUI view
// and convert_at_war/adventurer interactions ultimately drive). It is a real
// engine mutation with full side effects, not a raw memory poke of char+0xB4.
// Voluntary self-conversion is auto_accept in CK3 (no cost/gate beyond the
// is_shown checks the AGENT is responsible for honoring); the bridge applies it
// directly the way set_doctrine / set_lifestyle_focus do. Game-thread mutation —
// classified safe-action so it runs UNPAUSED (drained on_tick).
// ===========================================================================
bool do_set_character_faith(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_character_faith", response_out);   // A fault after the commit marks the reply degraded
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_character_faith", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("set_character_faith", why);
        return false;
    }

    // Resolve the target faith id — explicit faith_id wins; else resolve by key.
    int faith_id_raw = json_get_int(params_json, "faith_id");
    std::string faith_key;
    uint32_t target_faith_id = 0xFFFFFFFF;
    if (faith_id_raw > 0) {
        target_faith_id = static_cast<uint32_t>(faith_id_raw);
    } else {
        const char* fk = json_get_string(params_json, "faith");
        if (!fk || !fk[0]) {
            if (response_out) *response_out = R"({"success":false,"action":"set_character_faith","reason":"missing_faith"})";
            return false;
        }
        faith_key = fk;
        target_faith_id = faith_lookup_by_key(faith_key);
        if (target_faith_id == 0xFFFFFFFF) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_character_faith");
                r.key("reason"); r.value_string("faith_not_found");
                r.key("attempted"); r.value_string(faith_key.c_str(), faith_key.size());
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    // Verify the resolved id maps to a live CFaith and capture its key for the
    // response / readback.
    uintptr_t target_faith_obj = faith_lookup(target_faith_id);
    if (!target_faith_obj || !is_mapped(target_faith_obj)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_character_faith");
            r.key("reason"); r.value_string("faith_unavailable");
            r.key("faith_id"); r.value_uint(target_faith_id);
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    if (faith_key.empty())
        faith_key = ad_read_std_string(target_faith_obj + faith::FAITH_KEY);

    uint32_t cur_faith_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::FAITH_ID_DIRECT);
    std::string cur_faith_key;
    if (uintptr_t cf = faith_lookup(cur_faith_id)) cur_faith_key = ad_read_std_string(cf + faith::FAITH_KEY);
    ADLOG("set_character_faith: ENTER actor=%p cur_faith=%u('%s') -> %u('%s')\n",
          actor, cur_faith_id, cur_faith_key.c_str(), target_faith_id, faith_key.c_str());

    if ((cur_faith_id & 0xFFFFFF) == (target_faith_id & 0xFFFFFF)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(true);
            r.key("action"); r.value_string("set_character_faith");
            r.key("reason"); r.value_string("already_target_faith");
            r.key("faith"); r.value_string(faith_key.c_str(), faith_key.size());
            r.key("faith_id"); r.value_uint(target_faith_id & 0xFFFFFF);
            r.end_object();
            *response_out = r.take();
        }
        return true;
    }

    // Call SetFaithOnCharacter(char*, faith_id, fire_onaction=1, hof_cleanup=1)
    // under the same RNG-armed watchdog/sigsetjmp guard set_doctrine /
    // set_lifestyle_focus use: the conversion fires on_faith_conversion which can
    // advance the RNG scope, and on a thread where RandomScopeManager+0x20 is null
    // that null-derefs. Arm the fake RNG scope BEFORE sigsetjmp and restore on
    // BOTH paths so a crash doesn't wedge the game thread.
    auto set_faith = reinterpret_cast<void(*)(void*, unsigned int, char, char)>(
        bridge::game_fn(ck3::funcs::SET_FAITH));
    uint64_t saved_rng = 0;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_character_faith", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_character_faith");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(5);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"set_character_faith","reason":"apply_crashed"})";
        return false;
    }
    ADLOG("set_character_faith: calling SET_FAITH(actor, %u, 1, 1) (rng_armed=%d)...\n",
          target_faith_id, rng_armed ? 1 : 0);
    set_faith(actor, target_faith_id, 1, 1);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    // Verify by reading back char+0xB4.
    uint32_t new_faith_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::FAITH_ID_DIRECT);
    bool applied = (new_faith_id & 0xFFFFFF) == (target_faith_id & 0xFFFFFF);
    std::string new_faith_key;
    if (uintptr_t nf = faith_lookup(new_faith_id)) new_faith_key = ad_read_std_string(nf + faith::FAITH_KEY);
    ADLOG("set_character_faith: SET_FAITH returned; readback faith_id=%u('%s') applied=%d\n",
          new_faith_id, new_faith_key.c_str(), applied ? 1 : 0);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied);
        r.key("action"); r.value_string("set_character_faith");
        r.key("requested"); r.value_string(faith_key.c_str(), faith_key.size());
        r.key("faith_id"); r.value_uint(target_faith_id & 0xFFFFFF);
        if (!cur_faith_key.empty()) { r.key("previous_faith"); r.value_string(cur_faith_key.c_str(), cur_faith_key.size()); }
        if (!new_faith_key.empty()) { r.key("current_faith"); r.value_string(new_faith_key.c_str(), new_faith_key.size()); }
        if (!applied) { r.key("reason"); r.value_string("faith_not_applied"); }
        r.end_object();
        *response_out = r.take();
    }
    return applied;
}

// ===========================================================================
// culture_lookup_by_id — resolve a CCulture* from a culture id by indexing
// CULTURE_INDEXED_DB (a hash_map: db+0x20=table, db+0x2c=capacity, entry at
// table+8+id*0x10, entry+0x10=id key). Mirrors observation.cpp db_lookup.
// Returns 0 on miss.
// ===========================================================================
static uintptr_t culture_lookup_by_id(uint32_t id) {
    uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3::globals::CULTURE_INDEXED_DB);
    if (!db) return 0;
    uintptr_t table = safe_read<uintptr_t>(db + ck3::hash_map::TABLE_PTR);
    if (!table) return 0;
    uint32_t cap = safe_read<uint32_t>(db + ck3::hash_map::CAPACITY);
    uint32_t masked = id & 0xFFFFFF;
    if (masked >= cap) return 0;
    uintptr_t entry = safe_read<uintptr_t>(
        table + ck3::hash_map::ENTRY_HEADER_SIZE + (uintptr_t)masked * ck3::hash_map::ENTRY_STRIDE);
    if (!entry || !is_mapped(entry)) return 0;
    if ((safe_read<uint32_t>(entry + ck3::hash_map::ENTRY_KEY_REF) & 0xFFFFFF) != masked) return 0;
    return entry;
}

// ===========================================================================
// culture_lookup_by_key — resolve a CCulture* from a script key string
// ("english", "anglo_saxon", "norse", …) by scanning CULTURE_INDEXED_DB and
// matching the scripted key at culture::SCRIPT_KEY (+0x1C8). The display name
// ("English", "Anglo-Saxon") lives at culture::NAME (+0x260) — we deliberately
// match the SCRIPT key the agent passes, not the localized name. Returns 0 on miss.
// (companion to do_set_character_culture; mirrors faith_lookup_by_key.)
// ===========================================================================
static uintptr_t culture_lookup_by_key(const std::string& key) {
    if (key.empty()) return 0;
    uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3::globals::CULTURE_INDEXED_DB);
    if (!db) return 0;
    uint32_t cap = safe_read<uint32_t>(db + ck3::hash_map::CAPACITY);
    uintptr_t table = safe_read<uintptr_t>(db + ck3::hash_map::TABLE_PTR);
    if (!table || cap == 0) return 0;
    if (cap > 4096) cap = 4096;
    for (uint32_t idx = 0; idx < cap; ++idx) {
        uintptr_t entry = safe_read<uintptr_t>(
            table + ck3::hash_map::ENTRY_HEADER_SIZE + (uintptr_t)idx * ck3::hash_map::ENTRY_STRIDE);
        if (!entry || !is_mapped(entry)) continue;
        if ((safe_read<uint32_t>(entry + ck3::hash_map::ENTRY_KEY_REF) & 0xFFFFFF) != idx) continue;
        std::string k = culture_script_key(entry);
        if (k == key) return entry;
    }
    return 0;
}

// ===========================================================================
// do_set_character_culture — convert the ACTOR's OWN culture to a target culture.
//
// THE convert-own-culture lever. This is the CRITICAL unlock for the
// e_britannia goal: the e_britannia title's can_create is culture-gated on
// heritage_west_germanic (english/anglo_saxon), heritage_goidelic (gaelic), or
// heritage_brythonic (welsh). A NORSE (north_germanic) ruler — the Halfdan
// k_danelaw line — can form e_britannia by NEITHER path, so the agent must
// convert its OWN culture to e.g. english/anglo_saxon first. There is no in-game
// scripted/interaction lever for a ruler to swap its own culture wholesale
// headlessly, so we route through the engine setter directly, as the faith
// lever does.
//
// The conversion is performed by the engine setter SetCultureOnCharacter @
// funcs::SET_CULTURE (0x0666ada0), signature
//   SetCultureOnCharacter(CCharacter* char, CCulture* culture_obj, char flag).
// Decompile-verified: it guards char+0x19c (dead-flag), reads the old culture
// from CULTURE_INDEXED_DB, writes char+0xB0 (CULTURE_ID_DIRECT) = culture_obj+0x10,
// then runs the culture-change recalc (innovation/heritage/county tracking).
// The console handler CMD_SET_CULTURE drives it with flag=0; we mirror that.
// It takes a culture-OBJECT pointer (NOT an id, unlike SetFaith), so we resolve
// the object via culture_lookup_by_key/_by_id first. No scope_ctx needed.
//
// Request: { "actor_id": <int>, "culture": "<script_key>" }   (e.g. "english")
//      or  { "actor_id": <int>, "culture_id": <int> }
//
// Legitimacy: this is the engine's own setter (same fn the set_culture console
// effect and culture-conversion machinery drive) with full recalc side effects,
// not a raw poke of char+0xB0. Voluntary self-conversion has no cost gate; the
// bridge applies it directly the way set_doctrine / set_character_faith do.
// Game-thread mutation — classified safe-action so it runs UNPAUSED.
//
// RNG-armed watchdog/sigsetjmp guard mirrors set_character_faith: the culture
// recalc can advance the RNG scope and null-deref on a thread where
// RandomScopeManager+0x20 is null.
// ===========================================================================
bool do_set_character_culture(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_character_culture", response_out);   // A fault after the commit marks the reply degraded
    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_character_culture", response_out)) return false;
    if (const char* why = actor_refusal(actor)) {
        if (response_out) *response_out = actor_refusal_reply("set_character_culture", why);
        return false;
    }

    // Resolve the target culture object — explicit culture_id wins; else by key.
    int culture_id_raw = json_get_int(params_json, "culture_id");
    std::string culture_key;
    uintptr_t target_culture_obj = 0;
    if (culture_id_raw > 0) {
        target_culture_obj = culture_lookup_by_id(static_cast<uint32_t>(culture_id_raw));
    } else {
        const char* ck = json_get_string(params_json, "culture");
        if (!ck || !ck[0]) {
            if (response_out) *response_out = R"({"success":false,"action":"set_character_culture","reason":"missing_culture"})";
            return false;
        }
        culture_key = ck;
        target_culture_obj = culture_lookup_by_key(culture_key);
        if (!target_culture_obj) {
            if (response_out) {
                ResponseBuilder r; r.begin_object();
                r.key("success"); r.value_bool(false);
                r.key("action"); r.value_string("set_character_culture");
                r.key("reason"); r.value_string("culture_not_found");
                r.key("attempted"); r.value_string(culture_key.c_str(), culture_key.size());
                r.end_object();
                *response_out = r.take();
            }
            return false;
        }
    }

    if (!target_culture_obj || !is_mapped(target_culture_obj)) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_character_culture");
            r.key("reason"); r.value_string("culture_unavailable");
            r.end_object();
            *response_out = r.take();
        }
        return false;
    }
    uint32_t target_culture_id = safe_read<uint32_t>(target_culture_obj + culture::ID) & 0xFFFFFF;
    if (culture_key.empty())
        culture_key = culture_script_key(target_culture_obj);

    uint32_t cur_culture_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::CULTURE_ID_DIRECT) & 0xFFFFFF;
    std::string cur_culture_key;
    if (uintptr_t cc = culture_lookup_by_id(cur_culture_id)) cur_culture_key = culture_script_key(cc);
    ADLOG("set_character_culture: ENTER actor=%p cur_culture=%u('%s') -> %u('%s')\n",
          actor, cur_culture_id, cur_culture_key.c_str(), target_culture_id, culture_key.c_str());

    if (cur_culture_id == target_culture_id) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(true);
            r.key("action"); r.value_string("set_character_culture");
            r.key("reason"); r.value_string("already_target_culture");
            r.key("culture"); r.value_string(culture_key.c_str(), culture_key.size());
            r.key("culture_id"); r.value_uint(target_culture_id);
            r.end_object();
            *response_out = r.take();
        }
        return true;
    }

    // Call SetCultureOnCharacter(char*, culture_obj*, flag=0) under the same
    // RNG-armed watchdog/sigsetjmp guard set_character_faith uses.
    auto set_culture = reinterpret_cast<void(*)(void*, void*, char)>(
        bridge::game_fn(ck3::funcs::SET_CULTURE));
    uint64_t saved_rng = 0;
    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_character_culture", response_out);
    // Scope latch: a restore was refused earlier in this
    // process, so the slot cannot be reasoned about. REFUSE — do not
    // proceed unarmed, which is what ignoring the arm's false would do.
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_character_culture");
        return false;
    }
    bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(5);
    g_in_protected_region = true;
    int sig = sigsetjmp(g_recovery_point, 1);
    if (sig != 0) {
        if (rng_armed) restore_fake_random_scope(saved_rng);
        g_in_protected_region = false;
        watchdog_disarm();
        if (response_out) *response_out = R"({"success":false,"action":"set_character_culture","reason":"apply_crashed"})";
        return false;
    }
    ADLOG("set_character_culture: calling SET_CULTURE(actor, culture_obj=%p, 0) (rng_armed=%d)...\n",
          reinterpret_cast<void*>(target_culture_obj), rng_armed ? 1 : 0);
    set_culture(actor, reinterpret_cast<void*>(target_culture_obj), 0);
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();

    // Verify by reading back char+0xB0.
    uint32_t new_culture_id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::CULTURE_ID_DIRECT) & 0xFFFFFF;
    bool applied = (new_culture_id == target_culture_id);
    std::string new_culture_key;
    if (uintptr_t nc = culture_lookup_by_id(new_culture_id)) new_culture_key = culture_script_key(nc);
    ADLOG("set_character_culture: SET_CULTURE returned; readback culture_id=%u('%s') applied=%d\n",
          new_culture_id, new_culture_key.c_str(), applied ? 1 : 0);

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(applied);
        r.key("action"); r.value_string("set_character_culture");
        r.key("requested"); r.value_string(culture_key.c_str(), culture_key.size());
        r.key("culture_id"); r.value_uint(target_culture_id);
        if (!cur_culture_key.empty()) { r.key("previous_culture"); r.value_string(cur_culture_key.c_str(), cur_culture_key.size()); }
        if (!new_culture_key.empty()) { r.key("current_culture"); r.value_string(new_culture_key.c_str(), new_culture_key.size()); }
        if (!applied) { r.key("reason"); r.value_string("culture_not_applied"); }
        r.end_object();
        *response_out = r.take();
    }
    return applied;
}

// ===========================================================================
// do_set_title_law — the title-law window's own command
// (re/findings/re_interactions.md §5). Builds a CAddTitleLawCommand(title, actor, law),
// asks the engine's IsValid (vt[7]) — the same check, with the same refusal text, the
// window shows — and on a yes clones it (vt[9]) and hands the clone to the command
// queue, which runs IsValid again and Execute (the law is added to the title) on its
// tick. Nothing here writes the title. The reply says "queued" and names the
// verdict's intent (intent_request_id / dispatch_id, read by query_dispatch_result);
// the title's laws are read back with query_title_succession(title_id).title_laws.
// ===========================================================================
bool do_set_title_law(const char* params_json, std::string* response_out) {
    FaultScope fault_scope("set_title_law", response_out);   // A fault after the commit marks the reply degraded
    auto refuse = [&](const char* reason, const char* detail) {
        if (response_out) {
            ResponseBuilder r; r.begin_object();
            r.key("success"); r.value_bool(false);
            r.key("action"); r.value_string("set_title_law");
            r.key("reason"); r.value_string(reason);
            if (detail && detail[0]) { r.key("engine_reason"); r.value_string(detail); }
            r.end_object();
            *response_out = r.take();
        }
        return false;
    };
    const char* law_name_raw = json_get_string(params_json, "law_name");
    if (!law_name_raw || !law_name_raw[0]) return refuse("missing_law_name", nullptr);
    const std::string law(law_name_raw);

    const int title_id = json_get_int(params_json, "title_id");
    if (title_id <= 0) return refuse("missing_title_id", nullptr);

    void* actor = resolve_actor(params_json);
    if (reject_player_actor(actor, "set_title_law", response_out)) return false;
    if (const char* why = actor_refusal(actor)) return refuse(why, nullptr);

    const uintptr_t tobj = lookup_title_obj(static_cast<uint32_t>(title_id));
    if (!tobj || !is_mapped(tobj)) return refuse("title_not_found", nullptr);

    // The law, by name, from the realm-law DB (title succession laws live there too).
    const uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3::globals::REALM_LAW_DB);
    const uintptr_t laws = db ? safe_read<uintptr_t>(db + ck3::realm_law_db::LAW_PTR_ARRAY) : 0;
    const uint32_t nlaws = db ? safe_read<uint32_t>(db + ck3::realm_law_db::LAW_COUNT) : 0;
    uintptr_t law_obj = 0;
    for (uint32_t i = 0; laws && i < nlaws && i < 2000; ++i) {
        const uintptr_t lp = safe_read<uintptr_t>(laws + i * 8);
        if (lp && is_mapped(lp) && ad_read_std_string(lp + ck3::realm_law_entry::LAW_NAME) == law) {
            law_obj = lp;
            break;
        }
    }
    if (!law_obj) return refuse("law_not_found", law.c_str());

    const uint32_t full_tid = safe_read<uint32_t>(tobj + ck3::title_obj::TITLE_ID);
    const uint32_t full_aid = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID);
    std::string title_key;
    const uintptr_t type_ptr = safe_read<uintptr_t>(tobj + ck3::title_obj::TITLE_TYPE_PTR);
    if (type_ptr && is_mapped(type_ptr)) title_key = ad_read_std_string(type_ptr + ck3::db_object::NAME_KEY);

    // (G-commit): a read that faulted decides before the engine is touched.
    if (safe_read_had_fault()) return answer_memory_access_fault("set_title_law", response_out);
    if (bridge::scope_latched()) {
        bridge::g_arm_refused_latched.fetch_add(1, std::memory_order_relaxed);
        if (response_out) *response_out = bridge::scope_latched_refusal_json("set_title_law");
        return false;
    }

    auto ctor = reinterpret_cast<void (*)(void*, uint32_t, uint32_t, uintptr_t)>(
        bridge::game_fn(ck3::funcs::ADD_TITLE_LAW_COMMAND_CTOR));
    auto dispatch = reinterpret_cast<void (*)(void*, void*, int, int)>(
        bridge::game_fn(ck3::funcs::GAME_COMMAND_DISPATCH));
    auto base_dtor = reinterpret_cast<void (*)(void*)>(
        bridge::game_fn(ck3::funcs::CJOMINI_COMMAND_BASE_DTOR));

    alignas(16) uint8_t cmd[0x40];
    memset(cmd, 0, sizeof(cmd));
    std::string why;              // the engine's refusal text (IsValid's out-string)
#if defined(_WIN32)
    bridge::EngineString words;
#endif
    volatile bool valid = false, queued = false, crashed = false;   // survive the longjmp
    void* clone = nullptr;

    uint64_t saved_rng = 0;
    const bool rng_armed = arm_fake_random_scope(&saved_rng);
    watchdog_arm(4);
    g_in_protected_region = true;
    if (sigsetjmp(g_recovery_point, 1) != 0) {
        crashed = true;
    } else {
        try {
            ctor(cmd, full_tid, full_aid, law_obj);
            void** vt = *reinterpret_cast<void***>(cmd);
#if defined(_WIN32)   // one destructor there: each slot one lower; the clone is a member function (this, out)
            valid = reinterpret_cast<bridge::EngineBoolFn<void*, void*>>(vt[ck3::add_title_law_cmd::VT_IS_VALID - 1])(
                cmd, words.engine_out());
            why = words.engine_words(bridge::kMaxGameStringLen);
#else
            auto is_valid = reinterpret_cast<uint64_t (*)(void*, std::string*)>(
                vt[ck3::add_title_law_cmd::VT_IS_VALID]);
            valid = (is_valid(cmd, &why) & 0xFF) != 0;
#endif
            if (valid) {
#if defined(_WIN32)
                reinterpret_cast<void** (*)(void*, void**)>(vt[ck3::add_title_law_cmd::VT_CLONE - 1])(cmd, &clone);
#else
                auto clone_fn = reinterpret_cast<void* (*)(void**, void*)>(
                    vt[ck3::add_title_law_cmd::VT_CLONE]);
                clone_fn(&clone, cmd);
#endif
                dispatch(reinterpret_cast<void*>(g_base_addr + ck3::globals::COMMAND_DISPATCH_MGR),
                         &clone, 0xe, 0);
                if (clone) {   // the queue did not take it
                    engine_virtual_dtor(clone);   // (G-raw)
                    clone = nullptr;
                } else {
                    queued = true;
                }
            }
            base_dtor(cmd);
        } catch (...) {
            crashed = true;
        }
    }
    if (rng_armed) restore_fake_random_scope(saved_rng);
    g_in_protected_region = false;
    watchdog_disarm();
    ADLOG("set_title_law: title=%u '%s' law='%s' actor=%u valid=%d queued=%d crashed=%d why='%s'\n",
          full_tid & 0xFFFFFF, title_key.c_str(), law.c_str(), full_aid & 0xFFFFFF,
          valid ? 1 : 0, queued ? 1 : 0, crashed ? 1 : 0, why.c_str());

    // the engine's verdict on the command, as an intent
    // in the completed ring under its own id, in the shape every other intent
    // answers (intent_request_id + dispatch_id; query_dispatch_result reads it).
    // Like create_title, "executed" means the engine's IsValid passed and its
    // command queue took the command, which runs it on the session's command
    // pass; the law itself reads back from query_title_succession.title_laws.
    static std::atomic<uint32_t> s_title_law_seq{0};
    char rid_buf[64];
    snprintf(rid_buf, sizeof(rid_buf), "stlaw_%u_%" PRIu64 "_%u", full_aid & 0xFFFFFF,
             (uint64_t)g_tick_id.load(std::memory_order_relaxed),
             s_title_law_seq.fetch_add(1, std::memory_order_relaxed));
    const std::string request_id(rid_buf);
    {
        Intent rec = {};
        rec.type = IntentType::INTERACTION;
        rec.actor_id = full_aid & 0xFFFFFF;
        rec.title_id = static_cast<int>(full_tid & 0xFFFFFF);
        rec.request_id = request_id;
        rec.interaction_name = "set_title_law";
        rec.consumed = true;
        rec.executed = queued;
        rec.rejected = !queued;
        if (!queued)
            snprintf(rec.rejection_reason, sizeof(rec.rejection_reason), "%s",
                     crashed ? "crashed_during_execution"
                     : !valid ? "engine_refused" : "command_queue_declined");
        g_intent_queue.store_completed(rec);
    }

    if (response_out) {
        ResponseBuilder r; r.begin_object();
        r.key("success"); r.value_bool(queued);
        r.key("action"); r.value_string("set_title_law");
        if (queued) { r.key("status"); r.value_string("queued"); }
        r.key("intent_request_id"); r.value_string(request_id.c_str());
        r.key("dispatch_id"); r.value_string(request_id.c_str());
        r.key("title_id"); r.value_int(title_id);
        if (!title_key.empty()) { r.key("title_key"); r.value_string(title_key.c_str(), title_key.size()); }
        r.key("law_name"); r.value_string(law.c_str(), law.size());
        r.key("character_id"); r.value_uint(full_aid & 0xFFFFFF);
        if (crashed) {
            r.key("reason"); r.value_string("crashed_during_execution");
        } else if (!valid) {
            r.key("reason"); r.value_string("engine_refused");
            const std::string text = why.substr(0, std::min<size_t>(why.size(), 1024));
            r.key("engine_reason"); r.value_string(text.c_str(), text.size());
        } else if (!queued) {
            r.key("reason"); r.value_string("command_queue_declined");
        } else {
            r.key("readback"); r.value_string("query_title_succession(title_id).title_laws");
        }
        r.end_object();
        *response_out = r.take();
    }
    return queued;
}

} // namespace bridge
