// Internal header for action_dispatch split files.
// NOT part of the public bridge.h API. Only included by:
//   dispatch_router.cpp, query_handlers.cpp, action_handlers.cpp,
//   personality.cpp, ai_eval_hook.cpp
#pragma once

#include "offered_wars.h"
#include "faction_war.h"
#include "bridge.h"
#include "engine_bool.h"     // A game function's bool is its AL
#include "ck3_offsets.h"
#include "name_tables.h"
#include "personality_locks.h"
#include "actor_resolve.h"   // The one resolver of an unnamed actor
#include "lifestyle_points.h"  // Unspent perk points, prerequisites

#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <string>
#include <vector>
#include <utility>
#include <algorithm>
#include <unordered_map>
#include <set>
#include <map>
#include <mutex>
#include <setjmp.h>
#include <asm/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "win_anchor_refusal.h"

// Local logging macro -- writes to g_logfile only (stderr is unsafe in pressure-vessel)
#define ADLOG(fmt, ...) do { \
    if (g_logfile) { fprintf(g_logfile, "[CK3-Bridge] " fmt, ##__VA_ARGS__); fflush(g_logfile); } \
} while(0)

namespace bridge {

// SIGSEGV recovery (defined in bridge_init.cpp)
extern thread_local sigjmp_buf g_recovery_point;
extern thread_local bool g_in_protected_region;

// A war's target titles: the casus belli's title array, uint32 title refs
// (war_obj::CB_TITLE_ARRAY, count CB_TITLE_COUNT). Writes up to `cap` ids
// (24-bit) to `out`, returns how many. Every reader of a war's targets goes
// through this. Before this file four readers stepped the
// array by 8 bytes: the first id was right and every later one was the bytes
// past it (Saffarid-Tahirid War in the 867 start dump holds
// 0x186b, 0x181d, and the second came back as whatever followed), so
// target_titles differed between launches.
inline int read_war_target_titles(uintptr_t war_ptr, uint32_t* out, int cap) {
    const uintptr_t arr = safe_read<uintptr_t>(war_ptr + ck3::war_obj::CB_TITLE_ARRAY);
    int32_t n = safe_read<int32_t>(war_ptr + ck3::war_obj::CB_TITLE_COUNT);
    if (!arr || !is_mapped(arr) || n <= 0) return 0;
    if (n > cap) n = cap;
    for (int32_t i = 0; i < n; i++)
        out[i] = safe_read<uint32_t>(arr + static_cast<uintptr_t>(i) * sizeof(uint32_t)) & 0xFFFFFF;
    return n;
}

// =============================================================================
// Function Pointers (initialized in dispatch_router.cpp)
// =============================================================================

extern fn_ai_char_toggle     g_ai_char_toggle;
extern fn_char_is_alive      g_char_is_alive;
extern fn_get_ai_controller  g_get_ai_ctrl;
extern fn_get_council_config g_get_council_config;
extern fn_get_council_instance g_get_council_instance;

// =============================================================================
// Personality Lock System (personality.cpp)
// =============================================================================

// PersonalityLock, the lock tables and the world-reset (quarantine) half now
// live in personality_locks.h — an engine-free header, so the reset path can be
// compiled and asserted on a host with no CK3.

// save_personality_locks_locked() and the lock-file reader moved to
// personality_persist.cpp and are declared in personality_locks.h.
// load_personality_locks() is GONE: it had no reachable caller, took no save
// identity, and restoring a previous world's steering is exactly the P1.

// =============================================================================
// Simple JSON Response Builder
// =============================================================================

class ResponseBuilder {
public:
    void begin_object() { buf_ += '{'; }
    void end_object() { trim_comma(); buf_ += "},"; }
    void begin_array() { buf_ += '['; }
    void end_array() { trim_comma(); buf_ += "],"; }

    void key(const char* k) { buf_ += '"'; buf_ += k; buf_ += "\":"; }

    void escape_char(char c) {
        unsigned char uc = static_cast<unsigned char>(c);
        if (uc < 0x20) {
            char esc[8];
            snprintf(esc, sizeof(esc), "\\u%04x", uc);
            buf_ += esc;
        } else {
            switch (c) {
                case '"':  buf_ += "\\\""; break;
                case '\\': buf_ += "\\\\"; break;
                default:   buf_ += c; break;
            }
        }
    }

    void value_string(const char* v) {
        buf_ += '"';
        for (const char* p = v; *p; ++p) escape_char(*p);
        buf_ += "\",";
    }

    void value_string(const char* v, size_t len) {
        buf_ += '"';
        for (size_t i = 0; i < len; ++i) escape_char(v[i]);
        buf_ += "\",";
    }

    void value_int(int64_t v) { buf_ += std::to_string(v); buf_ += ','; }
    void value_uint(uint64_t v) { buf_ += std::to_string(v); buf_ += ','; }
    void value_float(float v) {
        char tmp[48]; format_fixed2(v, tmp, sizeof(tmp));
        buf_ += tmp; buf_ += ',';
    }
    void value_double(double v) {
        char tmp[48]; format_fixed2(v, tmp, sizeof(tmp));
        buf_ += tmp; buf_ += ',';
    }
    // A RATE needs more than two decimals. 0.076 game-days per
    // wall-second rounds to 0.08 at %.2f — a 5% error in the very conversion
    // factor the declared thresholds are restated against, introduced by
    // the printer.
    void value_double_prec(double v, int prec) {
        char tmp[48]; snprintf(tmp, sizeof(tmp), "%.*g", prec, v);
        buf_ += tmp; buf_ += ',';
    }
    void value_bool(bool v) { buf_ += v ? "true," : "false,"; }
    void value_null() { buf_ += "null,"; }

    // value_raw splices PRE-FORMED, KNOWN-VALID JSON verbatim. No escaping/validation —
    // caller guarantees well-formedness. Do NOT use for untrusted/possibly-empty payloads.
    void value_raw(const char* v) { buf_ += v; buf_ += ','; }
    void value_raw(const std::string& v) { buf_ += v; buf_ += ','; }

    std::string take() { trim_comma(); return std::move(buf_); }
    const std::string& str() const { return buf_; }

private:
    void trim_comma() {
        if (!buf_.empty() && buf_.back() == ',') buf_.pop_back();
    }
    std::string buf_;
};

// A reply whose reads faulted somewhere but that stands without them (a list
// that skipped an unreadable entry, a field it could not read): the reply says
// so instead of passing a 0 off as a value. Call it inside the open reply
// object when safe_read_had_fault() after the handler's own safe_read_clear().
// The process VA (fault_addr) is a debug-build key: it defeats ASLR.
inline void emit_degraded(ResponseBuilder& r, const char* action) {
    r.key("degraded");    r.value_bool(true);
    r.key("fault_count"); r.value_int(safe_read_fault_count());
    log_degraded_read(action);
#ifdef CK3_BRIDGE_DEBUG_VERBS
    char addr_buf[24];
    snprintf(addr_buf, sizeof(addr_buf), "0x%llx", static_cast<unsigned long long>(safe_read_last_fault()));
    r.key("fault_addr");  r.value_string(addr_buf);
#endif
}

// Adds "degraded":true,"fault_count":N to a reply object (a handler that
// bracketed its reads with FaultScope). Left as it is: an empty reply, one that
// is not an object, the memory_access_fault reply, and one that already says
// "degraded" (emit_degraded's own key). No other reply key is spelled
// "degraded" (get_offset_validation's verdict is offsets_degraded), so the
// guard cannot mistake a handler's own field for the marker.
inline void mark_reply_degraded(std::string& reply, int fault_count) {
    if (reply.empty() || reply.back() != '}' || reply == MEMORY_ACCESS_FAULT_REPLY ||
        reply.find("\"degraded\":") != std::string::npos) return;
    reply.pop_back();
    const size_t k = reply.find_last_not_of(" \t\r\n");
    if (k != std::string::npos && reply[k] != '{') reply += ',';
    reply += "\"degraded\":true,\"fault_count\":";
    reply += std::to_string(fault_count);
    reply += '}';
}

// The fault bracket of a handler whose reply stands without a read that
// faulted: constructed first thing in the handler, it calls
// safe_read_clear(); on the way out, by any return, it asks
// safe_read_had_fault() and, when a read faulted, the reply the handler left in
// *out says so (mark_reply_degraded) and the bridge log names the address
// (log_degraded_read). It nests: it saves the fault record it found on
// entry and adds it back on exit, so a handler that another handler
// calls (query's routes, declare_war's pre-validation) reports its own faults in
// its own reply and wipes nothing its caller recorded (a siglongjmp past it
// skips the restore: that path answers memory_access_fault). A 0 that a
// faulted read returned is never passed off as a value with nothing said. A handler that cannot answer without the read
// (an actor id, a pointer it writes through) checks safe_read_had_fault()
// itself and answers memory_access_fault (answer_memory_access_fault).
// bridge/scripts/inline_safety_static.py requires one or the other in every
// inline handler that reads game memory.
class FaultScope {
public:
    FaultScope(const char* action, std::string* out)
        : action_(action), out_(out), outer_(safe_read_save()) {
        safe_read_clear();
    }
    ~FaultScope() {
        if (safe_read_had_fault()) {
            log_degraded_read(action_);
            if (out_) mark_reply_degraded(*out_, safe_read_fault_count());
        }
        safe_read_restore(outer_);
    }
    FaultScope(const FaultScope&) = delete;
    FaultScope& operator=(const FaultScope&) = delete;
private:
    const char* action_;
    std::string* out_;
    SafeReadRecord outer_;   // the caller's fault record, added back on exit
};

// =============================================================================
// JSON Helpers (dispatch_router.cpp)
// =============================================================================

const char* json_get_string(const char* json, const char* key);
int json_get_int(const char* json, const char* key);
bool json_get_bool(const char* json, const char* key, bool default_val = false);
// Strict boolean accessor: returns true and sets
// *out ONLY when the key is present (top-level or under "params") AND is a JSON
// boolean. Returns false when absent or present-with-any-other-type. Callers
// pair it with json_has_key to distinguish "absent" (legacy default semantics)
// from "present but not a boolean" (typed reject). The lenient json_get_bool
// silently returned default_val for e.g. "enabled":"banana" — the N3
// silent-accept mechanism.
bool json_get_bool_strict(const char* json, const char* key, bool* out);
bool json_has_key(const char* json, const char* key);

// =============================================================================
// Pointer Validation Helper
// =============================================================================

static inline bool safe_ptr(uintptr_t p) {
    return p >= 0x10000 && p < 0x7FFFFFFFFFFF;
}

// =============================================================================
// Character Lookup Helpers (dispatch_router.cpp)
// =============================================================================

void* get_controlled_character();
uint32_t get_player_character_id();
void* resolve_character(const char* params_json);
void* resolve_actor(const char* params_json);
// The OTHER actor key (actor_id <->
// character_id) when the request names an actor (> 0) under it and none under
// `read_key`, the key this handler reads; nullptr otherwise. Fed to
// resolve_actor_id, whose pick_actor refuses a write with it.
const char* unread_actor_key(const char* params_json, const char* read_key);
// Player-protection invariant: returns true (and writes a rejection to *out) if
// the actor IS the human player. Mutating handlers gate on this; the player is a
// valid TARGET but never a valid ACTOR. No-op in observer mode (no player).
bool reject_player_actor(uint32_t actor_id, const char* action, std::string* out);
bool reject_player_actor(void* actor, const char* action, std::string* out);
bool is_sentinel(void* ptr);
uint32_t char_get_id(void* character);
void* char_get_realm(void* character);

// Monthly telemetry emitter (query_handlers.cpp). Appends ONE compact JSONL line
// describing the controlled ruler to <telemetry>/gen_current.jsonl on each
// game-MONTH rollover. Cheap, crash-safe, no engine calls; no-op when no
// controlled character. Call from on_tick (game thread). raw_date is the engine
// date at game_state+GAME_DATE; the function tracks month internally and only
// writes on a change.
void emit_monthly_telemetry(int32_t raw_date);

// =============================================================================
// Title/Realm Helpers (dispatch_router.cpp)
// =============================================================================

uintptr_t resolve_title_realm(uintptr_t char_addr);
uint32_t get_liege_id_from_addr(uintptr_t char_addr);
// A ruler's direct vassals (ids), from its vassal contracts: vassal_roster.h.
std::vector<uint32_t> direct_vassal_ids(uintptr_t title_realm, uint32_t ruler_id);
uintptr_t vassal_contract_with(uintptr_t title_realm, uint32_t ruler_id, uint32_t vassal_id);
std::vector<std::pair<uint32_t, uintptr_t>> vassal_contracts(uintptr_t title_realm, uint32_t ruler_id);
// One obligation of a vassal contract: its type key, its level and where the level lives.
struct ContractObligation { std::string key; uint8_t level = 0; uintptr_t level_addr = 0; };
std::vector<ContractObligation> contract_obligations(uintptr_t contract);
// A construction's days_left, progress_per_day and time_factor (building_slots).
void emit_construction_progress(ResponseBuilder& r, uintptr_t slot_container);
uintptr_t lookup_title_obj(uint32_t title_id);
int get_title_tier(uintptr_t title_ptr);
// A county council task's target is a PROVINCE.
// council_county_province: the province id the game's target scope takes for a county
// title (its capital barony's province, else its first barony's), returned only when
// council_task_target::county_province_verified() agrees; 0 with `why` set otherwise
// ("not_a_county", "no_province"). council_province_county: the county title id of a
// province id (title(province+0x318).DE_JURE_PARENT), 0 when a link does not read.
uint32_t council_county_province(uint32_t county_title_id, const char** why);
uint32_t council_province_county(uint32_t province_id);

// Resolve a landed-title script key (e.g. "e_britannia", "d_northumbria") to its
// title id by iterating LANDED_TITLE_DB + matching the title-type NAME_KEY.
// Returns 0xFFFFFFFF if not found. Defined in action_handlers.cpp.
uint32_t resolve_title_id_by_key(const char* key);

// Recursively collect tier-2 (county) de-jure descendant title ids of `title_id`
// into `out` (`seen` is the caller-supplied cycle-guard scratch, `depth` starts 0).
// Pure safe_read; reused by the create_title de-jure gate and the read-only
// de-jure meter. Defined in intent_dispatch.cpp.
void collect_dejure_counties(uint32_t title_id, std::vector<uint32_t>& out,
                             std::vector<uint32_t>& seen, int depth);
// THE de-jure share, intent_dispatch.cpp: the de-jure counties of
// a title and how many a character in `ruler`'s realm (the ruler or a vassal at
// any depth: char_in_realm_of) holds. The create_title gate and the meter
// (query_dejure_progress) both count through it.
struct DejureCounty {
    uint32_t county_id;
    uint32_t holder_id;   // 0 when unheld or unreadable
    bool     in_realm;
};
struct DejureShare {
    int held;
    int total;
};
bool char_in_realm_of(uint32_t cid, uint32_t ruler);
DejureShare dejure_share(uint32_t title_id, uint32_t ruler, std::vector<DejureCounty>* rows);

// =============================================================================
// DB Object / String Helpers (dispatch_router.cpp)
// =============================================================================

std::string ad_read_std_string(uintptr_t str_addr);
// A title's display name and a culture's script key: the two texts that are not at one
// offset on every build. 1.21.2 keeps a title's names in an object of their own (the name
// given by a player at +NAME_GIVEN when its length is not 0, else the ordinary one), and a
// culture's texts in a block of theirs.
inline std::string title_display_name(uintptr_t title) {
#ifdef CK3_TARGET_1_21_2
    const uintptr_t names = safe_read<uintptr_t>(title + ck3::title_obj::NAMES_PTR);
    if (!names) return std::string();
    const bool given = safe_read<uint64_t>(names + ck3::title_obj::NAME_GIVEN + 8) != 0;
    return ad_read_std_string(names + (given ? ck3::title_obj::NAME_GIVEN : ck3::title_obj::NAME_PLAIN));
#else
    return ad_read_std_string(title + ck3::title_obj::TITLE_DISPLAY_NAME);
#endif
}
inline std::string culture_script_key(uintptr_t culture_obj) {
#ifdef CK3_TARGET_1_21_2
    const uintptr_t block = safe_read<uintptr_t>(culture_obj + ::culture::BLOCK_PTR);
    return block ? ad_read_std_string(block + ::culture::BLOCK_SCRIPT_KEY) : std::string();
#else
    return ad_read_std_string(culture_obj + ::culture::SCRIPT_KEY);
#endif
}
// The character's government type key (title_realm GOVERNMENT_TYPE_PTR ->
// name, HIGH), "" when any link of the chain is not read. maa_currency.h decides the recruit currency from it.
std::string read_government_key(void* character);
// The actor's one-way truce on target_id, from the actor's slot in
// their CDiplomaticRelation (bridge/include/truce_read.h): the has_truce rule.
bool truce_slot_active(void* actor_char, uint32_t target_id);
// Whether their relation holds an alliance (REASON_COUNT, not broken).
bool is_allied_via_relation(uintptr_t attacker_addr, uint32_t defender_id);
// The truce with its end (raw date) and whether it was read at all.
struct TruceState { bool read = false; bool active = false; int32_t expiry = 0; };
TruceState truce_slot_state(void* actor_char, uint32_t target_id);

// The war's CB script name ("county_conquest_cb"): the CCasusBelli sub-object's
// type ref (war_obj::CB_TYPE_REF, HIGH) names a CB db object whose NAME_KEY is
// the key declare_war sends as casus_belli. "" when the ref is null or the name
// unreadable (never a guessed name). THE one read of a war's CB type name
// query_wars' two paths and get_active_wars (query_handlers.cpp),
// the observation war list (observation.cpp), the declaration hook and the
// war-history hook all call it. The string read is safe_read_game_string's
// (EFAULT-safe, length-bounded), so a stale ref reads "" rather than faulting.
inline std::string war_cb_type_name(uintptr_t war_ptr) {
    const uintptr_t cb_type_ref = safe_read<uintptr_t>(war_ptr + ck3::war_obj::CB_TYPE_REF);
    if (!cb_type_ref) return std::string();
    return ad_read_std_string(cb_type_ref + ck3::db_object::NAME_KEY);
}

uintptr_t ad_db_lookup(uintptr_t db_global, uint32_t id);

// The faction that is none: what the game returns for a refused creation and for an id nobody has. The slot HOLDS its
// address (GET_OR_CREATE_AND_JOIN loads it from there); 0 where this build has no slot.
inline uintptr_t null_faction() {
    constexpr uintptr_t slot = ck3::faction_write::NULL_FACTION_SENTINEL;
    return bridge::win_anchor::rva_unmapped(slot) ? 0 : safe_read<uintptr_t>(g_base_addr + slot);
}
uintptr_t ad_db_lookup_keyed(uintptr_t db_global, uint32_t id, size_t key_offset);

// The name of a
// scope-name registry id, and an interaction's send-option flag names in script order.
std::string scope_name_for_id(uint32_t id);
std::vector<std::string> interaction_send_option_names(void* interaction);

// The engine's matrilinear_marriage reading of
// two spouses (re_interactions.md §4) — true when the husband->wife relation carries the
// matrilineal flag. Pure reads.
bool marriage_is_matrilineal(uintptr_t char_a, uintptr_t char_b);

// A character's name as the bridge can state it right now.
//
// The game stores a LOCALIZATION KEY on CCharacter (+0x20, `E_thelred` for
// Æthelred); the display name comes from the engine's resolver, which only
// the game thread may call. The reader thread serves a query from the name
// cache (name_tables.cpp) and, on a miss, queues the id for the game thread
// to resolve on its next tick. Until that tick — the first reads of a
// session, a paused game — the bridge has the key and not the name, and it
// says so: `name` is empty, `pending` is true and `key` carries the key. A
// key is never returned AS the name.
struct CharName {
    std::string name;     // the localized display name, or empty
    std::string key;      // the localization key on the object (diagnostic, not a name)
    bool        pending;  // true: the name is queued for the game thread; `key` is set. Never of the dead: the game
                          // no longer names them, so a dead person has his key alone
};
CharName ad_read_char_name_full(uintptr_t c);
// The localized name, or EMPTY on a cache miss (the miss queues resolution).
// Never the localization key — see CharName.
std::string ad_read_char_name(uintptr_t c);
// Emit the name fields for `c`: `name` when localized; otherwise `name_key`
// and `name_pending: true` (no `name`). Every character-bearing reply that
// carries a top-level `name` goes through this.
void emit_char_name(ResponseBuilder& r, uintptr_t c);
// The same under a field of its own ("holder_name"): the name, or on a miss its key under the second
// ("holder_name_key"). A name that is
// not there yet is said so, not left out as if there were nobody.
void emit_char_name_as(ResponseBuilder& r, const char* name_key, const char* script_key, uintptr_t c);
void emit_char_names(ResponseBuilder& r, uintptr_t c);
std::string dynasty_name(uintptr_t dyn_obj);    // THE dynasty-name reader: NAME (+0x80); "" when absent
std::string char_dynasty_name(uintptr_t c);     // a character's dynasty, through dynasty_name; "" when it does not resolve
std::string house_name(uintptr_t house_obj);    // THE house-name reader: NAME (+0x248, House_GetName); "" when absent
std::string char_house_name(uintptr_t c);       // a character's house, through house_name; "" when it does not resolve
// A localized name and its scripted key ("Norse"/"norse"); empty when unread.
struct NamePair {
    std::string name;
    std::string key;
};
// THE faith lookup: FAITH_DB keyed at faith::FAITH_ID (+0x08); 0 when absent.
// ad_db_lookup (key at +0x10) answers 0 for every faith.
uintptr_t faith_lookup(uint32_t faith_id);
NamePair faith_names(uint32_t faith_id);         // DISPLAY_NAME (+0xC0) / FAITH_KEY (+0x98)
NamePair culture_obj_names(uintptr_t culture_obj);  // NAME (+0x260) / SCRIPT_KEY (+0x1C8)
NamePair culture_names(uint32_t culture_id);     // CULTURE_INDEXED_DB -> culture_obj_names
// Emit faith (display) + faith_key (scripted) for a faith id; nothing when it
// does not resolve.
void emit_faith_fields(ResponseBuilder& r, uint32_t faith_id,
                       const char* name_key = "faith",
                       const char* script_key = "faith_key");
// FIX #culture_name: emit culture_id + culture (display name +0x260) + culture_key
// (scripted key +0x1C8). Safe on null/unmapped obj (emits just the id).
void emit_culture_fields(ResponseBuilder& r, uintptr_t culture_obj, uint32_t culture_id,
                         const char* id_key = "culture_id",
                         const char* name_key = "culture",
                         const char* script_key = "culture_key");
void emit_culture_fields_by_id(ResponseBuilder& r, uint32_t culture_id,
                               const char* id_key = "culture_id",
                               const char* name_key = "culture",
                               const char* script_key = "culture_key");
bool read_db_obj_name(uintptr_t obj_ptr, const char*& name_out, size_t& len_out);
const char* trait_category_name(uint8_t cat);

// =============================================================================
// Interaction/Decision Lookup (dispatch_router.cpp)
// =============================================================================

void* lookup_decision(const char* decision_type);
void* decision_by_hash(uint32_t hash);   // reads only; the name's hash is the game's own call (game_string_hash)
void* lookup_interaction(const char* interaction_type);

// =============================================================================
// AI Control (dispatch_router.cpp)
// =============================================================================

void disable_all_ai();
void enable_all_ai();

// =============================================================================
// Subsystem Toggles (dispatch_router.cpp)
// =============================================================================

struct SubsystemToggle {
    const char* name;
    uintptr_t offset;
};
extern const SubsystemToggle g_subsystem_toggles[];
extern const size_t g_subsystem_toggle_count;

// =============================================================================
// Query Handlers (query_handlers.cpp)
// =============================================================================

bool do_query_character(const char* params_json, std::string* out);
bool do_query_opinion(const char* params_json, std::string* out);
bool do_query_opinion_breakdown(const char* params_json, std::string* out);
bool do_query_imprisonment_reasons(const char* params_json, std::string* out);
bool do_query_realm(const char* params_json, std::string* out);
// READ-ONLY de-jure-control meter: how many of <title_key>'s (default "e_britannia")
// de-jure counties does ruler character_id hold? Returns {held,total,fraction}.
// Pure safe_read; never writes / never calls a hangable engine fn (replaces the
// hang-prone create_title-refusal probe). Defined in query_handlers.cpp.
bool do_query_dejure_progress(const char* params_json, std::string* out);
bool do_query_succession(const char* params_json, std::string* out);
// Per-title partition map keyed on a CHARACTER: for each held title (tier>1),
// title_key/tier/projected_heir_id/projected_heir_name/succession_law +
// splits_away (heir differs from the primary title's heir). Pure safe_read +
// is_mapped; reads the engine's cached per-title heir array, never calls the
// computing succession path. Defined in query_handlers.cpp.
bool do_query_title_succession_map(const char* params_json, std::string* out);
bool do_query_claims(const char* params_json, std::string* out);
bool do_query_de_jure(const char* params_json, std::string* out);
bool do_query_county_details(const char* params_json, std::string* out);
bool do_query_development_growth(const char* params_json, std::string* out);
bool do_query_county_neighbors(const char* params_json, std::string* out);
bool do_query_province_adjacency(const char* params_json, std::string* out);
// READ-ONLY baked map-graph window (map_graph.cpp). mmaps ck3map.bin (built by
// ck3mapgen) and BFS-windows the baked CSR county graph from a scope-derived seed
// set, painting a LIVE overlay (holder / faith / culture / dev / control) onto only
// the windowed nodes. ZERO topology/de-jure/terrain memory reads (all baked). Self-
// disables to {"error":"map_artifact_missing"} when the artifact is absent. The
// loader map_graph_init() is called once from bridge init.
bool do_query_map_graph(const char* params_json, std::string* out);
void map_graph_init();
bool do_query_title_hierarchy(const char* params_json, std::string* out);
bool do_query_wars(const char* params_json, std::string* out);
// Unpaused-safe minimal active-wars brief for the per-turn agent report.
// Bridge-internal (served inline even while UNPAUSED) — best-effort safe_read.
bool do_get_active_wars(const char* params_json, std::string* out);
bool do_query_war_db_scan(const char* params_json, std::string* out);
// Ended wars, from the WAR_END_CORE hook ledger (war_history_hook.cpp).
bool do_query_war_history(const char* params_json, std::string* out);
bool do_query_war_score_breakdown(const char* params_json, std::string* out);
// READ-ONLY per-war AI war-stance / siege-intent visibility (re_query_war_stance.md,
// limitations 5–7). Pure memory reads: stance-DB 7-slot reverse map (core-confirmed)
// + (behind g_war_stance_record_walk_enabled, default ON) the AI-mgr coordinator
// record walk that reads the LIVE chosen stance ptr per war. Derives will_siege/stuck
// so the agent bails (white-peace) a defensive/occupation-0 war before the bleed.
bool do_query_war_stance(const char* params_json, std::string* out);
// Runtime flag: arm the AI-mgr coordinator record walk inside do_query_war_stance.
// DEFAULT ON — the record↔war-id match key (rec+0x18) matched live
// (in three test runs; re_query_war_stance.md §10). When OFF the handler returns
// stance "unavailable" and an occupation-derived verdict.
extern std::atomic<bool> g_war_stance_record_walk_enabled;
bool do_query_council(const char* params_json, std::string* out);
bool do_query_factions(const char* params_json, std::string* out);
bool do_query_vassal_loyalty(const char* params_json, std::string* out);
bool do_query_faction_threat(const char* params_json, std::string* out);
bool do_query_schemes(const char* params_json, std::string* out);
bool do_query_incoming_schemes(const char* params_json, std::string* out);
// The scheme reads (scheme_engine.cpp): the engine's scheme type database.
bool do_query_scheme_types(const char* params_json, std::string* out);
bool do_query_armies(const char* params_json, std::string* out);
bool do_query_lifestyle(const char* params_json, std::string* out);
bool do_query_interaction_acceptance(const char* params_json, std::string* out);
bool do_query_relations(const char* params_json, std::string* out);
bool do_query_hooks(const char* params_json, std::string* out);
bool do_query_available_cbs(const char* params_json, std::string* out);
bool do_query_valid_cbs(const char* params_json, std::string* out);
bool do_query_cb_validity_strict(const char* params_json, std::string* out);
// READ-ONLY enumeration of ALL win-line casus belli for an (attacker, target)
// pair, with per-CB validity/scope/grants/requirements_unmet/notes. Curated view
// over cb_query_strict_full_sync (UNPAUSED required — engine probe on game thread).
bool do_query_cbs_for_target(const char* params_json, std::string* out);
// BATCHED win-line CB enumeration: resolve N target_ids in ONE deferred drain
// window (one coordinator pulse) instead of N. Same single-flight g_cb_query
// discipline + per-target body as do_query_cbs_for_target (_slot_drain_profile.md §3b).
bool do_query_cbs_for_targets(const char* params_json, std::string* out);
bool do_query_alliances(const char* params_json, std::string* out);
bool do_query_call_to_arms(const char* params_json, std::string* out);
bool do_query_diplomatic_range(const char* params_json, std::string* out);
bool do_query_cb_catalog(const char* params_json, std::string* out);
bool do_get_tick_info(const char* params_json, std::string* out);

// The harness declares WHICH SAVE is loaded; the bridge decides whether
// quarantined agent steering may be restored. See include/world_identity.h.
bool do_declare_save_identity(const char* params_json, std::string* out);

// Install the SessionRegistry steering-purge hook.  Called once from
// bridge_init(), never from a static initialiser (dll_init
// runs before most .init_array entries, so anything a constructor installs may
// not exist yet when the reader thread first touches it).
void install_steering_purge_hook();
bool do_get_ai_evaluations(const char* params_json, std::string* out);
bool do_search_characters(const char* params_json, std::string* out);
bool do_query_heir_education(const char* params_json, std::string* out);
bool do_query_marriage_candidates(const char* params_json, std::string* out);
bool do_query_title_claimants(const char* params_json, std::string* out);
bool do_query_title_history(const char* params_json, std::string* out);
bool do_query_title_succession(const char* params_json, std::string* out);
bool do_query_valid_war_targets(const char* params_json, std::string* out);
// De-jure-duchy-completion conquest targeting. Surfaces conquerable
// counties (held by independent, non-kin, non-allied neighbors) to build toward
// a 2nd duchy, with a per-duchy completion rollup. Optional engine
// county_conquest_cb validity check sets conquerable_now authoritatively.
bool do_query_conquest_targets(const char* params_json, std::string* out);
bool do_query_cb_options(const char* params_json, std::string* out);
bool do_query_election_state(const char* params_json, std::string* out);
bool do_query_dynasty(const char* params_json, std::string* out);
bool do_query_levy_readiness(const char* params_json, std::string* out);
bool do_query_partition_preview(const char* params_json, std::string* out);
bool do_query_succession_simulation(const char* params_json, std::string* out);
bool do_query_building_types(const char* params_json, std::string* out);
bool do_query_memory_probe(const char* params_json, std::string* out);
bool do_query_resolve_global(const char* params_json, std::string* out);
bool do_query_asked_as_played(const char* params_json, std::string* out);
bool do_query_trait_db(const char* params_json, std::string* out);
bool do_query_trait_compatibility(const char* params_json, std::string* out);
bool do_query_realm_laws(const char* params_json, std::string* out);
bool do_query_law_groups(const char* params_json, std::string* out);
bool do_query_available_law_changes(const char* params_json, std::string* out);
bool do_query_innovation_progress(const char* params_json, std::string* out);
bool do_query_fascination_progress(const char* params_json, std::string* out);
bool do_query_research_speed(const char* params_json, std::string* out);
std::string enumerate_interactions();
std::string enumerate_decisions();

// Annotated decision enumeration. Evaluates each
// decision's is_shown/is_valid/cost triggers against `char_id` under the
// crash-net (fake RNG scope + watchdog + sigsetjmp) and emits, per decision,
// {name, hash, shown, valid, cost_ok, available, failures[], cost{}, current{}}.
// If `valid_only` is true, only decisions with available==true are emitted
// (powers discover(what="valid_decisions")). When char_id==0 the controlled /
// player character is used. Heavy — NOT used on the snapshot path.
std::string enumerate_decisions_annotated(uint32_t char_id, bool valid_only,
                                          const std::vector<uint32_t>& req_hashes = {},
                                          const std::vector<std::string>& req_names = {});
bool do_list_valid_decisions(const char* params_json, std::string* response_out);
bool do_list_decisions_annotated(const char* params_json, std::string* response_out);

// =============================================================================
// Action Handlers (action_handlers.cpp)
// =============================================================================

bool do_send_interaction(const char* params_json, std::string* response_out);
bool do_query_interaction_check(const char* params_json, std::string* response_out);
bool do_send_decision(const char* params_json, std::string* response_out);
bool do_set_lifestyle_focus(const char* params_json, std::string* response_out);
bool do_set_education_focus(const char* params_json, std::string* response_out);
bool do_set_council_task(const char* params_json, std::string* response_out);
bool do_query_fabricate_targets(const char* params_json, std::string* response_out);
bool do_construction_check(const char* params_json, std::string* response_out);
bool do_construct_building(const char* params_json, std::string* response_out);

// ALLOW_RANDOM_IN_SCOPE guard (intent_dispatch.cpp) — arm a per-thread fake RNG
// scope around any engine call that advances the RNG (else null-deref in
// FUN_0774a4b0, the steered-war crash). arm returns true if armed; pass the
// saved value to restore afterward.
bool arm_fake_random_scope(uint64_t* out_saved);
void restore_fake_random_scope(uint64_t saved);
bool do_declare_war(const char* params_json, std::string* response_out);
bool do_queue_intent(const char* params_json, std::string* response_out);
bool do_query_intents(const char* params_json, std::string* response_out);
bool do_query_intent_results(const char* params_json, std::string* response_out);
// Probe a single dispatch by id. Returns success / rejected /
// crashed / pending / not_found. Disambiguates the cases query_intent_results
// silently rolled together — "not in the last N completed" does not overlap
// with "still pending" and "evicted from the completed ring".
bool do_query_dispatch_result(const char* params_json, std::string* response_out);
bool do_cancel_intent(const char* params_json, std::string* response_out);
bool do_clear_intents(const char* params_json, std::string* response_out);
bool do_change_realm_law(const char* params_json, std::string* response_out);
bool do_pre_validate_war(const char* params_json, std::string* response_out);
// Direct WAR_CREATE_CORE invocation, bypassing CStartWarEffect.
// `action_label` overrides the response's "action" string so
// declare_war's force-path branch can surface a unified action name to
// callers. When `include_path_marker` is true, the response also carries
// a "path":"force_player_path" field for caller routing diagnostics.
bool do_call_war_create_core(const char* params_json, std::string* response_out,
                              const char* action_label = "call_war_create_core",
                              bool include_path_marker = false);

// War Declaration Observer (war_declaration_hook.cpp)
bool do_query_war_declarations(const char* params_json, std::string* out);
bool do_query_scheme_inits(const char* params_json, std::string* out);

// AI_CB_SELECTOR Path B' override (ai_cb_selector_hook.cpp)
bool do_set_cb_selector_override(const char* params_json, std::string* response_out);
void set_cb_selector_override(uint64_t cb_ref,
                              uint64_t cb_titles_ref,
                              uint64_t target_ref,
                              int32_t  score,
                              uint8_t  extra_roll,
                              uint64_t titles_data     = 0,
                              int32_t  titles_count    = 0,
                              uint32_t claimant_handle = 0xFFFFFFFFu);
void clear_cb_selector_override();
bool cb_selector_override_active();

// Diagnostic: hook on DECLARE_WAR_SPECIAL_HANDLER (0x065db970) — logs every
// engine-dispatched declare_war command's WCC args (atk/def/claimant/cb_type).
void init_war_decl_handler_hook();

// Marriage Observation Observer (marriage_observation_hook.cpp)
bool do_query_marriage_observations(const char* params_json, std::string* out);

// Phase-3 probes (phase3_probes.cpp)
bool do_probe_interaction_cascade(const char* params_json, std::string* response_out);
bool do_probe_gate_4_slots(const char* params_json, std::string* response_out);
bool do_list_pending_interactions(const char* params_json, std::string* response_out);
bool do_tick_diff(const char* params_json, std::string* response_out);
// Game-thread processor for probe_interaction_cascade; called from drain_and_execute_intents.
// Returns true if there was a pending cascade query that was processed.
void process_cascade_query();
// Non-blocking check — true if a cascade-probe request is pending on the game thread.
bool cascade_query_pending();

// Council Task Assignment Observer (council_task_hook.cpp)
bool do_query_council_tasks(const char* params_json, std::string* out);

// Per-seat council-task pin (council_suppress_hook.cpp, council_pin.h).
// Installs an inline hook on AI_COUNCIL_TASK_SELECT_FOR_POSITION
// (FUN_04dc9fc0). The native per-seat task selection is skipped only for a
// (ruler, position) a seat's council-task write pinned, while that ruler is a
// controlled character. Default: no pins, native behaviour. Fails OPEN.
// council_pin_arm returns the reply's "ai_pin" word (council_pin::arm_name):
// pinned | not_seated | not_applied | no_position | refused.
// council_lock_remove releases every pin of a ruler (release_character, the
// dead-ruler handoff).
void init_council_suppress_hook();
const char* council_pin_arm(uint32_t ruler_id, uint32_t position_id,
                            bool have_position, bool readback_matches);
void council_lock_remove(uint32_t char_id);

// Per-character OFF-GOAL routine-war veto (offgoal_war_veto_hook.cpp,
// re_offgoal_veto_FINAL.md). Installs an entry hook on AI_WAR_POST_DECL. While
// g_offgoal_veto_enabled is true, a bridge-controlled ruler on the ROUTINE engine
// path (bypass==0) declares no routine offensive war (the hook returns without
// the original). bypass==1 (the bridge's own steered war) is always exempt; every
// other realm is untouched. DEFAULT OFF (ships inert). Fails OPEN on any doubt.
// set_offgoal_veto {enabled:bool} flips the flag at runtime.
extern std::atomic<bool> g_offgoal_veto_enabled;
void init_offgoal_war_veto_hook();
bool do_set_offgoal_veto(const char* params_json, std::string* out);
// The clock verbs. do_X is the session's (origin Session); clock_verb_X names
// another origin (the pipeline's flush effects). Both go through clock_write.
bool do_pause_game(const char* params_json);
bool do_unpause_game(const char* params_json);
// unpause_game {"pause_at":"Y.M.D"} — arm the game-day pause alarm
// (pause_alarm.h), then unpause. Refuses, unpausing nothing, a target that does
// not parse or is not after the game date. Writes its own reply.
bool do_unpause_game_with_alarm(const char* params_json, std::string* out);
bool do_set_speed(const char* params_json);
bool clock_verb_pause(ClockOrigin origin, const char* params_json);
bool clock_verb_unpause(ClockOrigin origin, const char* params_json);
bool clock_verb_speed(ClockOrigin origin, const char* params_json);
bool do_inject_mouse_click(const char* params_json, std::string* response_out);
bool do_select_observe_default(const char* params_json, std::string* response_out);
bool do_quit_game(const char* params_json, std::string* response_out);
bool do_enter_observe_mode(const char* params_json, std::string* response_out);
bool do_set_character_ai(const char* params_json);

// =============================================================================
// Personality Handlers (personality.cpp)
// =============================================================================

bool do_get_ai_personality(const char* params_json, std::string* out);
bool do_set_ai_personality(const char* params_json, std::string* out);

// =============================================================================
// AI Eval Hook Handlers (ai_eval_hook.cpp)
// =============================================================================

bool execute_direct_dispatch(Intent* intent, void* character, void* interaction);

// Direct WAR_CREATE_CORE invocation (intent_dispatch.cpp).
// Mirrors WAR_DECLARE_SPECIAL_HANDLER (FUN_065db970): resolves CB by name,
// builds a minimal CB-params struct with a single-title array, and invokes
// WAR_CREATE_CORE on the game thread. Sets intent->executed/rejected and
// stores war_id + a small JSON blob in intent->console_output.
bool execute_war_create_core_intent(Intent* intent);
// Faction management, both seats (factions.cpp, re_factions.md): the FACTION
// intent's executor (create | join | leave | press_demand), the deferred
// query_joinable_factions slot serviced from drain_and_execute_intents, and the
// liege's standing answer to a faction demand (AI_PICK_EVENT_OPTION hook).
bool execute_faction_intent(Intent* intent);
void process_faction_query();
bool faction_query_pending();
bool do_set_faction_demand_response(const char* params_json, std::string* out);
void emit_demand_response_state(ResponseBuilder& r, uint32_t liege_id);
// The seat's event answer table and its AI budget read.
// seat_levers.cpp holds the table, the per-pick rule, the verbs and the budget read;
// factions.cpp's AI_PICK_EVENT_OPTION hook calls event_rules_on_pick and lends it these.
int event_rules_seat_count();
void event_rules_read_kill_switch();
// *had_rule: a rule of the seat's decided the pick; *demand_decided: the standing faction-demand
// answer did (the demand record says who answered).
uint64_t event_rules_on_pick(uintptr_t ev, void* ctx, uint32_t flag, uint32_t root, uint64_t picked,
                             bool demand_on, bool* handled, bool* had_rule, bool* demand_decided);
std::string event_option_key(uintptr_t option);
std::string event_key_of(uintptr_t ev);
uint64_t faction_demand_pick(uintptr_t ev, void* ctx, uint32_t flag, uint32_t root, uint64_t picked, bool* decided);
bool event_option_available(uintptr_t option, void* ctx, uint32_t flag);
bool event_pick_hook_installed();
int32_t event_rules_game_date_raw();
void event_rules_emit_date(ResponseBuilder& r, const char* key, int32_t raw);
bool do_set_event_rule(const char* params_json, std::string* out);
bool do_query_event_rules(const char* params_json, std::string* out);
bool do_query_ai_budget(const char* params_json, std::string* out);
// A seat's orders to its own armies. Default
// OFF: CK3_BRIDGE_ARMY_ORDERS=1 enables disband/move, CK3_BRIDGE_ARMY_HOLD=1 installs the hold
// hook (GameCommandDispatch). init_army_orders (bridge.h) reads both at the first drain.
bool do_army_disband(const char* params_json, std::string* out);
bool do_army_raid(const char* params_json, std::string* out);
bool do_army_move(const char* params_json, std::string* out);
bool do_army_hold(const char* params_json, std::string* out);
// The seat's veto of the AI's create_title / law / mercenary /
// construction posts at GameCommandDispatch, and its recorded attempts.
bool do_set_ai_veto(const char* params_json, std::string* out);
bool do_query_ai_veto(const char* params_json, std::string* out);
// The lifestyle perk lever.
struct LifestyleState {
    struct Xp { uintptr_t lifestyle = 0; int64_t xp_fp = 0; int32_t per_point = 0; };
    std::vector<Xp> xp;                 // core+0x208 entries: unspent XP per lifestyle
    uintptr_t focus_type = 0;           // SFocusType* of the active focus (0 = none)
    uintptr_t focus_lifestyle = 0;      // its SLifestyle*
    std::vector<uint64_t> held;         // CLifestylePerk* held (core+0x220)
    bool ok = false;
};
bool read_lifestyle_state(uintptr_t character, LifestyleState* st);
int lifestyle_points_of(const LifestyleState& st, uintptr_t lifestyle);
bridge::lifestyle_points::Pick perk_pick_of(const LifestyleState& st, uintptr_t perk);
std::vector<uintptr_t> lifestyle_perk_entries();
bool do_unlock_perk(const char* params_json, std::string* out);
void emit_army_position(ResponseBuilder& r, uintptr_t army);
// Other rulers' units in the county of `province` and the
// counties next to it (the set the game's disband check walks), and other rulers' armies in named counties.
void emit_armies_around(ResponseBuilder& r, uintptr_t province, uint32_t me);
bool emit_others_in_counties(ResponseBuilder& r, const char* county_ids, uint32_t me);
// A faction's war, the ONE reading every faction reply gives (factions.cpp demand
// rows, query_factions, query_faction_threat): faction_war.h's rule, the game's own
// "faction is in war" check. emit_faction_war writes `at_war` and, while at war,
// `war_id`, the war's full handle as every war read gives it.
FactionWar faction_war(uintptr_t faction);
void emit_faction_war(ResponseBuilder& r, uintptr_t faction);
// A faction's power and the power its demand needs, as the factions window compares them: `power_ratio`
// (faction_v2::POWER_RATIO) and `power_threshold` (faction_v2::POWER_THRESHOLD, left out when it did not read).
// Returns the power.
double emit_faction_power(ResponseBuilder& r, uintptr_t faction);
// A faction's date field (faction_v2::ULTIMATUM_FIRE_DATE, COOLDOWN_DATE): the
// raw int32 date, or 0 when it holds the engine's "never" date. The one reading
// for every faction reply (factions.cpp, query_factions, query_faction_threat).
int32_t faction_date(uintptr_t faction, size_t field);
//: The discontent at which a faction can send its demand, fixed point (the define DISCONTENT_THRESHOLD, 100).
int64_t faction_discontent_threshold();
// A faction's demand state: the ONE classification every faction reply gives
// (factions.cpp query_joinable_factions demand rows and press_demand's
// state_after; query_handlers.cpp query_faction_threat; the MCP server's
// inspect(factions) relays it). From the faction's own fields, so every reader,
// game thread or IPC thread, classifies alike (re_factions.md section 7):
//   ai_may_press  the engine's last faction tick armed the demand
//                 (ULTIMATUM_FIRE_DATE holds a date: discontent full and
//                 CAN_FIRE_ULTIMATUM held then), no cooldown runs now (a press
//                 since that tick starts one), and the AI leader's chance to press
//                 at the next tick (ULTIMATUM_PROGRESS) is above 0;
//   none          otherwise.
// It is not a fresh CAN_FIRE_ULTIMATUM call; the vassal's row gives that verdict
// beside it as can_press_now.
struct FactionDemandState {
    bool ai_may_press = false;
    double chance_pct = 0.0;      // the AI leader's chance per faction tick; 0 when none
    int32_t cooldown_until = 0;   // raw date while a cooldown runs, else 0
};
FactionDemandState classify_faction_demand(uintptr_t faction);
// Writes `ultimatum` ("ai_may_press" | "none"), `ai_press_chance_pct` (only with
// ai_may_press) and `demand_cooldown_until` (only while a cooldown runs).
void emit_faction_demand(ResponseBuilder& r, const FactionDemandState& s);
// LEGITIMATE de-jure create-title (re_create_title_action.md). Builds a
// CCreateTitleCommand for the AI ruler, asks its IsValid, checks the price
// (create_title_price) and the de-jure majority, and on a pass runs its Execute
// synchronously. Game-thread only (drained from on_tick). Queued by do_create_title.
bool execute_create_title_intent(Intent* intent);
bool do_create_title(const char* params_json, std::string* out);
// What creating `title_obj` costs
// `ruler`, in the currency the engine charges, and what the ruler holds of it — both
// from the engine's own functions (CREATE_TITLE_GOLD_COST / _PIETY_COST, GOLD_GET /
// PIETY_GET). `known` is false (with `why`) when a function is unmapped (the Windows
// build) or the tier is unreadable. Game thread, inside a protected region.
struct CreateTitlePrice {
    bool known = false;
    const char* currency = "";   // "gold" | "treasury" | "piety"
    int64_t cost = 0;            // fixed-point, /100000
    int64_t have = 0;            // fixed-point, /100000
    const char* why = "";
};
CreateTitlePrice create_title_price(void* ruler, uintptr_t title_obj);
// Did IsValid count the land for this ruler? It answers yes without looking when the game's title-creation bypass is
// on; false too when that flag cannot be read (the Windows build). Then the base bar (dejure_bar.h) stands.
bool create_title_land_judged();
// The de jure land the game asks of `ruler` for `title_obj`: the share from the function its own check calls
// (DEJURE_CREATE_THRESHOLD_FN: his legitimacy is in it), the counties by the check's arithmetic. `known` is false
// (with `why`) when the check's land leg is not certain or the function is unmapped. `tributaries`: his government
// counts his tributaries' counties too, which `held` does not. Game thread, inside a protected region.
struct CreateTitleLand {
    bool known = false;
    int tier = -1;
    int held = 0;
    int total = 0;
    int64_t share = 0;           // fixed-point, /100000
    int64_t need = 0;            // counties
    bool tributaries = false;
    const char* why = "";
};
CreateTitleLand create_title_land(void* ruler, uint32_t ruler_handle, uintptr_t title_obj, uint32_t title_id);
// The CCreateTitleCommand POD (0x28 bytes) for ruler_handle (char+0x18, the full
// id) and title_id, built as the engine's ctor FUN_067cabb0 builds it. The caller
// runs base_dtor on it.
void fill_create_title_cmd(uint8_t* cmd, uint32_t ruler_handle, uint32_t title_id);
// Read-only: the engine's verdict on creating one title (IsValid with its reasons)
// and its price. A game-thread read (snapshot.cpp is_game_thread_read).
bool do_query_create_title_cost(const char* params_json, std::string* out);
bool do_query_maa_check(const char* params_json, std::string* out);
bool do_dispatch_faction_intent(const char* params_json, std::string* out);
// LEGITIMATE start-a-scheme
// (murder / fabricate_hook / claim_throne) via CreateActiveScheme forward, which
// runs the engine's own scheme-start gates internally (self-gating). Game-thread
// only (drained from on_tick). Queued by do_dispatch_scheme_intent. The 5th/6th
// CreateActiveScheme args are captured from real engine schemes by the
// CREATE_ACTIVE_SCHEME observer hook (scheme_get_arg_template, scheme_init_hook.cpp).
bool execute_scheme_intent(Intent* intent);
bool execute_scheme_cancel_intent(Intent* intent);  // #scheme_cancel

// REMOVED: move_army/order_siege mechanism deleted per design (agent does not drive
// army micro) — do_move_army / do_set_move_army_enabled / execute_move_army_intent /
// g_enable_move_army.

bool do_dispatch_scheme_intent(const char* params_json, std::string* out);
bool do_move_capital(const char* params_json, std::string* out);
bool do_set_obligation_level(const char* params_json, std::string* out);
bool do_appoint_councillor(const char* params_json, std::string* out);
bool do_maa_recruit(const char* params_json, std::string* out);
bool do_maa_station(const char* params_json, std::string* out);
bool do_maa_unstation(const char* params_json, std::string* out);
bool do_maa_disband(const char* params_json, std::string* out);
bool do_hire_mercenary(const char* params_json, std::string* out);
bool do_set_doctrine(const char* params_json, std::string* out);
bool do_script_action(const char* params_json, std::string* out);
bool do_query_script_log(const char* params_json, std::string* out);
bool do_set_character_faith(const char* params_json, std::string* out);
bool do_set_character_culture(const char* params_json, std::string* out);
bool do_set_title_law(const char* params_json, std::string* out);
bool do_query_joinable_factions(const char* params_json, std::string* out);
bool do_query_hireable_mercenaries(const char* params_json, std::string* out);
bool do_query_maa_types(const char* params_json, std::string* out);
const char* get_interaction_name(void* interaction);
uint32_t get_interaction_hash(void* interaction);

// =============================================================================
// Deferred Acceptance Query (ai_eval_hook.cpp)
// =============================================================================
// Acceptance queries must run on the game thread (TLS + engine functions).
// The IPC thread fills in the request fields, the game thread evaluates during
// drain_and_execute_intents, and the IPC thread polls for the result.

struct AcceptanceQuery {
    // --- Request fields (written by IPC thread) ---
    uint32_t actor_id;
    uint32_t target_id;
    char interaction_type[128];

    // --- Result fields (written by game thread) ---
    bool valid;              // interaction is valid for this actor
    bool would_accept;       // AI_INTERACTION_DECISION returned true (target accepts)
    char error[128];         // error message if evaluation failed

    // --- Synchronization ---
    std::atomic<int> state;  // 0=empty, 1=pending, 2=done, 3=error
};

// Global deferred acceptance query slot.
// Only one query can be in flight at a time (sufficient for single-agent).
extern AcceptanceQuery g_acceptance_query;

// Process the pending acceptance query on the game thread.
// Called from drain_and_execute_intents().
void process_acceptance_query();

// =============================================================================
// Deferred CB Validity Query (ai_eval_hook.cpp)
// =============================================================================
// CB validity queries must run on the game thread (trigger evaluator reads game
// state). The IPC thread fills in actor_id/target_id, the game thread iterates
// the CB type database and calls CB_VALIDITY_CHECK for each enabled CB type,
// storing results. The IPC thread polls for the result.

struct CBQueryResult {
    uint32_t cb_index;
    char     cb_name[128];
    bool     valid;
    int32_t  target_mode;  // 0=none, 6=claim, other=title
    uint64_t eval_us;      // CB_VALIDITY_CHECK wall time, microseconds

    // Strict-mode per-CB outer/inner verdicts.
    // Populated only when CBQuery::strict_mode==true. In non-strict mode the
    // outer fields are left as their default-initialised state ("" / pass /
    // unrun) and only `valid` carries inner-pass status, matching the legacy
    // contract for cb_query_count_valid_sync callers.
    //
    // outer_status: "pass"     — Stage 1+2 outer filter accepted the CB
    //               "dropped"  — outer filter dropped the CB; inner unrun
    //               ""         — non-strict mode (legacy)
    // outer_reason: short tag describing the dropout (e.g. "group_disabled",
    //               "stage2_flag", "no_group", "cb_disabled"). Empty on pass.
    // inner_status: "pass" / "fail" — CB_VALIDITY_CHECK ran
    //               "unrun"         — inner skipped because outer dropped
    char     outer_status[16];
    char     outer_reason[64];
    char     inner_status[16];

    // The wars the game lists for it on this defender (offered_wars.h: claimant and titles), as its war window has
    // them; offered_read false: not valid, or the list did not read whole.
    bool     offered_read = false;
    std::vector<bridge::offered_wars::Option> offered;
};

struct CBQuery {
    // --- Request fields (written by IPC thread) ---
    uint32_t actor_id;
    uint32_t target_id;
    // Strict mode: when true, process_cb_query applies AI_CB_EVALUATE_ALL Stage 2
    // group-level outer-trigger flag filters (cb_group::DISABLED_FLAG +
    // cb_group::STAGE2_FLAG) before invoking CB_VALIDITY_CHECK on each cb_type.
    // Synchronized through `state` — set before publishing 0→1, read after 1→4.
    bool strict_mode;

    // --- Result fields (written by game thread) ---
    std::vector<CBQueryResult> results;
    char error[128];

    // Per-CB ENABLED_FLAG enumeration. Populated by process_cb_query
    // alongside `results`. Disabled CBs are skipped before any per-pair
    // evaluation, so they never appear in `results`; counting them here
    // surfaces the DLC-disabled / has_game_rule subset for the current install
    // (BuildID-pinned). `disabled_cb_names` mirrors cb_type names for CBs
    // whose ENABLED_FLAG byte == 0; sort happens at JSON emit time.
    int enabled_count;
    int disabled_count;
    std::vector<std::string> disabled_cb_names;

    // The buffer-full tripwire: number of CB_VALIDITY_CHECK calls in the
    // last serviced query whose option enumeration FILLED the shared output
    // buffer to capacity (the list then grows: cb_option_list.h). Reset per service by process_cb_query; copied into
    // CBStrictSummary::option_capacity_hits.
    int option_capacity_hits;

    // The causes whose check did not come to an end in this service (a fault caught): neither yes nor no.
    std::vector<std::string> not_answered;

    // --- Synchronization ---
    // 0=empty, 1=pending, 2=done, 3=error, 4=in-progress
    std::atomic<int> state{0};

    // --- Servicing instrumentation ---
    // steady_clock ns at state transitions — set by submit/service sides
    // respectively, read on timeout to classify race vs hang vs empty.
    std::atomic<uint64_t> submit_ns{0};         // IPC thread: set when state 0→1
    std::atomic<uint64_t> service_start_ns{0};  // game thread: set when state 1→4
    std::atomic<uint64_t> service_end_ns{0};    // game thread: set when state 4→2/3
    std::atomic<uint64_t> submit_tick{0};       // tick counter at submit (0 if unknown)
    std::atomic<uint64_t> service_tick{0};      // tick counter at service start
};

extern CBQuery g_cb_query;

// The count (re_warplanner_lifecycle.md §1.4) of cb_query_busy returns since
// bridge load. Instrumentation only — surfaced in bridge() health so a reader can tell
// whether the bounded drain keeps slot collisions down in a live run. Zero behavioural
// change. Incremented at each cb_query_busy return in the sync entry points.
extern std::atomic<uint64_t> g_cb_query_busy_count;

// Process the pending CB validity query on the game thread.
// Called from drain_and_execute_intents().
void process_cb_query();
void name_unanswered_causes();   // into the reply being written, by the thread that reads the slot

// The game-thread query slots (cb / acceptance / trigger / decision eval
// / faction / cascade). service_query_slots evaluates every pending slot (the
// drain calls it each pass). A handler that submits a slot calls
// service_slots_if_game_thread() right after the submit: on the game thread —
// where the slot submitters run now — it services the slot at once, since that
// thread is the only one that ever could. slot_poll_wait() is the poll loops'
// 50 ms wait off the game thread and no wait on it.
void service_query_slots();
void service_slots_if_game_thread();
void slot_poll_wait();


// Synchronous CB validity probe for IPC-thread callers (e.g. do_pre_validate_war).
// Reuses the deferred g_cb_query slot: waits briefly for any in-flight query to
// drain, submits a new one for (actor, target), and polls until the game thread
// reports a result or the timeout expires.
//
// Returns:
//   >= 0 — count of CBs that pass the engine validity pipeline (skip_gui=1)
//   -1   — slot stayed busy beyond the busy_wait window (could not submit)
//   -2   — game thread reported an error (e.g. attacker/defender lookup miss)
//   -3   — timed out waiting for the game thread to service the query
//
// On non-negative return, *out_total receives the total CBs evaluated (for
// distinguishing "no enabled CBs" vs "all enabled CBs rejected"). On negative
// return, *out_error (capacity error_size) receives a short tag.
int cb_query_count_valid_sync(uint32_t actor_id,
                              uint32_t target_id,
                              int      timeout_ms,
                              int*     out_total,
                              char*    out_error,
                              size_t   error_size);

// The wars the game lists for this casus belli on this defender (offered_wars.h), by the engine's own enumeration.
// GAME THREAD ONLY; `read` stays false when it could not be asked.
bridge::offered_wars::Offered offered_wars_of(uint32_t attacker_id, uint32_t defender_id, const std::string& cb);

// A title's key as script resolves it, "" (with WHY) when it has none (action_handlers.cpp).
std::string title_key_of(uint32_t tid, const char** why);

// Strict variant of cb_query_count_valid_sync: applies AI_CB_EVALUATE_ALL's
// Stage 1 bilateral pre-filter (target IsRuler + IsAlive + actor!=target)
// on the IPC thread, then submits the deferred query in strict mode so the
// game thread additionally applies the Stage 2 group-level outer-trigger
// flag filter (cb_group::DISABLED_FLAG + STAGE2_FLAG) before each
// CB_VALIDITY_CHECK call. Mirrors Stages 1 and 2; Stage 4 (the score
// evaluator) is not mirrored.
//
// Returns:
//   >= 0 — count of CBs valid under both bridge and engine outer filters
//   -1   — slot busy
//   -2   — game thread error
//   -3   — timeout
//   -4   — bilateral pre-filter rejected the pair (target dead/non-ruler/self)
//          — `*out_total` is set to 0 and `*out_error` carries the reject reason.
int cb_query_count_valid_strict(uint32_t actor_id,
                                uint32_t target_id,
                                int      timeout_ms,
                                int*     out_total,
                                char*    out_error,
                                size_t   error_size);

// Aggregate verdict counts populated by cb_query_strict_full_sync.
// Mirrors the spec's `summary` block for query_cb_validity_strict.
struct CBStrictSummary {
    int total_cbs;            // total CBs visited (incl. disabled-skipped)
    int outer_filter_dropped; // outer (Stage 1+2) dropped — inner not run
    int candidates_post_outer;// outer-pass CBs (inner ran on these)
    int inner_valid;          // CB_VALIDITY_CHECK pass
    int inner_invalid;        // CB_VALIDITY_CHECK fail
    // ENABLED_FLAG enumeration of the per-install CB DB. Lets agents
    // deterministically enumerate the DLC-disabled subset without heuristic
    // name-prefix matching (fp1_, ep3_, mpo_, …). `disabled_cb_names` is
    // unsorted as captured; do_query_cb_validity_strict sorts before emit.
    int enabled_count;
    int disabled_count;
    std::vector<std::string> disabled_cb_names;
    // The buffer-full tripwire: see CBQuery::option_capacity_hits. >0 ⇒ option data for at
    // least one CB was truncated at the bridge buffer capacity (and the fatal
    // engine growth path was one entry away) — surfaced by
    // do_query_cb_validity_strict as `option_capacity_hits` +
    // `cb_enumeration_truncated`.
    int option_capacity_hits;
};

// Strict variant that surfaces the full per-CB result vector (with outer
// reason strings) alongside the aggregate count. Same Stage-1 bilateral
// pre-filter as cb_query_count_valid_strict; same Stage-2 game-thread
// filter inside process_cb_query. Per-CB outer triggers
// (allowed_for_character / allowed_against_character / valid_to_start) are
// not evaluated here; only the outer_reason values listed above
// are produced.
//
// Returns: same return-code shape as cb_query_count_valid_strict.
//          >= 0 — inner_valid count; *out_summary populated; *out_results
//                 receives a copy of the per-CB result vector.
//          -1 / -2 / -3 / -4 — same semantics as the count-only variant.
int cb_query_strict_full_sync(uint32_t actor_id,
                              uint32_t target_id,
                              int      timeout_ms,
                              CBStrictSummary*           out_summary,
                              std::vector<CBQueryResult>* out_results,
                              char*    out_error,
                              size_t   error_size);

// =============================================================================
// Deferred Trigger Evaluation Query (ai_eval_hook.cpp)
// =============================================================================
// Evaluates individual script trigger slots on an interaction definition.
// Uses the TLS pipeline to construct a proper scope context with actor/target,
// then calls the universal trigger evaluator (FUN_07628500) on each requested
// slot. This lets us pinpoint exactly which trigger rejects an interaction.
//
// The IPC thread fills in the request fields, the game thread evaluates during
// drain_and_execute_intents, and the IPC thread polls for the result.

struct TriggerSlotResult {
    int      slot;           // 0-6
    char     name[48];       // e.g. "is_shown"
    uint32_t offset;         // offset within interaction_def
    bool     present;        // trigger block exists (non-null)
    bool     result;         // evaluation result (true=pass, false=fail/absent)
    // Loc key from the loud-failure evaluator. Populated only when
    // TriggerQuery::extract_loc_keys is set AND the slot was present+failed.
    // Empty string when extraction is disabled, the slot passed, or the loud
    // evaluator produced no SCREAMING_SNAKE_CASE identifier.
    char     loc_key[96];
};

struct TriggerQuery {
    // --- Request fields (written by IPC thread) ---
    uint32_t actor_id;
    uint32_t target_id;
    char interaction_type[128];
    int  trigger_slot;       // -1 = evaluate all 7 slots, 0-6 = specific slot
    // Opt-in loc-key extraction via FUN_0763ddc0 on failing slots.
    // Requires live CK3 with bridge loaded; off by default.
    bool extract_loc_keys;

    // --- Result fields (written by game thread) ---
    TriggerSlotResult results[7];
    int  result_count;       // number of populated results
    char error[256];

    // --- Synchronization ---
    // 0=empty, 1=pending, 2=done, 3=error, 4=in-progress
    std::atomic<int> state{0};
};

extern TriggerQuery g_trigger_query;

void process_trigger_query();

// Deferred decision-eval query. The annotated decision eval runs the
// engine's trigger evaluator, which must run on the GAME thread (the watchdog
// is bound there; the IPC thread blocks SIGALRM). IPC handler submits + polls;
// process_decision_eval_query() services it from drain_and_execute_intents.
struct DecisionEvalQuery {
    uint32_t char_id;          // 0 → controlled/player resolved in the eval
    bool     valid_only;       // true = only available decisions
    // List-mode: annotate ONLY these decisions (by name and/or name-hash). Bounded
    // → fast + freeze-safe. Empty → caller serves the light name+hash list instead.
    std::vector<uint32_t>    req_hashes;
    std::vector<std::string> req_names;
    std::string result_json;   // written by game thread
    char     error[128];
    std::atomic<int> state{0}; // 0=empty 1=pending 2=done 3=error 4=in-progress
};
extern DecisionEvalQuery g_decision_eval_query;
void process_decision_eval_query();

// =============================================================================
// Controlled Character / Bridge State (dispatch_router.cpp)
// =============================================================================

bool do_set_controlled_character(const char* params_json, std::string* out);
bool do_release_character(const char* params_json, std::string* out);
bool do_get_bridge_state(const char* params_json, std::string* out);

// =============================================================================
// Trigger Query Handlers (query_handlers.cpp)
// =============================================================================

bool do_query_trigger_result(const char* params_json, std::string* out);

// Synchronous: reads trigger slot structure from memory (IPC-thread safe)
// Returns RTTI class names, children count, child types, label strings
bool do_query_trigger_slots(const char* params_json, std::string* out);

// Synchronous: reads current debug flag state from DEBUG_FLAGS_BASE
bool do_query_debug_flags(const char* params_json, std::string* out);

// =============================================================================
// An actor that cannot act: ONE reason per cause
// =============================================================================
// "actor_not_found": the id did not resolve to a character (null: an
// out-of-range id, or no controlled character when actor_id is omitted; or the
// database sentinel a miss resolves to). "actor_not_alive": it resolved to a
// character that is not alive (the spelling factions.cpp and intent_dispatch.cpp
// already answer). nullptr: a living character. The MCP maps them to
// character_not_found and character_dead (redesign.py RAW_REASON_TO_GATE); the
// one word no_living_actor said both and was read as "dead".
// A null actor whose resolve was REFUSED (actor_resolve.h: a write,
// or a seat's read, with no actor of its own) answers that refusal, "no_actor",
// not "actor_not_found": nobody was looked up.
inline const char* actor_refusal(void* actor) {
    // (last_actor_refusal() is kActorRefusalReason, spelled here as a literal so
    // test_dead_actor_gate.py reads every reason this helper can answer.)
    if (!actor && last_actor_refusal()) {
        // The request named its actor under a key this verb does not read.
        if (std::strcmp(last_actor_refusal(), kActorKeyNotRead) == 0) return "actor_key_not_read";
        return "no_actor";
    }
    if (!actor || is_sentinel(actor)) return "actor_not_found";
    // g_char_is_alive is the engine's CHAR_IS_ALIVE, resolved at init (before
    // any request is served); tested as factions.cpp and intent_dispatch.cpp do.
    if (g_char_is_alive && !g_char_is_alive(actor)) return "actor_not_alive";
    return nullptr;
}

// The refusal reply for actor_refusal(): {"success":false,"action":..,"reason":..}.
inline std::string actor_refusal_reply(const char* action, const char* reason) {
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(false);
    r.key("action");  r.value_string(action);
    r.key("reason");  r.value_string(reason);
    r.end_object();
    return r.take();
}

} // namespace bridge
