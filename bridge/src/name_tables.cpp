// Static name resolution tables for CK3 interactions and decisions.
// Pre-computes MurmurHash3-32 (seed=0) of the names in the game's files,
// enabling hash→name lookup without runtime string extraction from memory.
//
// Also provides a character display name cache. The game stores localization
// keys (e.g. "AmE_dE_e") in memory; resolving them to display names (e.g.
// "Amedee") requires calling a game function on the main thread. The cache
// is populated during on_tick (game thread) and read from the IPC reader
// thread via get_cached_character_name().

#include "name_tables.h"
#include "decision_eval_plan.h"
#include "init_order.h"   // CK3_EARLY_INIT
#include "bridge.h"
#include "ck3_offsets.h"
#include "world_epoch.h"

#include <cstdio>
#include <cstring>
#include <mutex>
#include <set>
#include <unordered_map>

namespace bridge {

// MurmurHash3-32: decision_eval_plan.h (one definition; its ctest names the
// skip-listed decisions through it).
using decision_eval::murmur3_32;

// =============================================================================
// Name tables
// =============================================================================

static std::unordered_map<uint32_t, const char*> s_interaction_names CK3_EARLY_INIT;
static std::unordered_map<uint32_t, const char*> s_decision_names CK3_EARLY_INIT;

// kInteractionNames and kDecisionNames, of the version this library is built for: scripts/gen_game_names.py writes both
// files from the game's. They only name an entry whose own name does not read; no request is checked against them.
#ifdef CK3_TARGET_1_21_2
#include "game_names_1_21_2.inc"
#else
#include "game_names_1_18_3_1.inc"
#endif

static void insert_interaction(const char* name) {
    uint32_t h = murmur3_32(name, static_cast<uint32_t>(strlen(name)));
    s_interaction_names[h] = name;
}

static void insert_decision(const char* name) {
    uint32_t h = murmur3_32(name, static_cast<uint32_t>(strlen(name)));
    s_decision_names[h] = name;
}

void init_name_tables() {
    for (const char* name : kInteractionNames) insert_interaction(name);
    for (const char* name : kDecisionNames) insert_decision(name);
}

const char* resolve_interaction_name(uint32_t hash) {
    auto it = s_interaction_names.find(hash);
    return (it != s_interaction_names.end()) ? it->second : nullptr;
}

const char* resolve_decision_name(uint32_t hash) {
    auto it = s_decision_names.find(hash);
    return (it != s_decision_names.end()) ? it->second : nullptr;
}

// =============================================================================
// Character Display Name Cache
// =============================================================================
// The game stores localization keys at CCharacter+0x20 (e.g. "AmE_dE_e").
// Resolving to display names requires calling CHAR_FIRST_NAME_RESOLVED on the
// game thread. The reader thread (IPC queries) cannot safely call game functions.
//
// Flow:
//   1. Reader thread calls get_cached_character_name(id) — returns cached name
//      or empty string on miss, and adds id to g_needs_resolution set.
//   2. on_tick (game thread) calls populate_name_cache() which resolves any
//      pending IDs and caches the result.
//   3. Next reader query for the same id returns the resolved name.
//
// Pattern: game thread populates the cache, reader thread reads under a mutex.
//
// What a miss looks like to a client: the reply carries NO
// `name`; it carries `name_key` (the key on the object, `E_thelred`) and
// `name_pending: true` (ad_read_char_name_full / emit_char_name in
// dispatch_router.cpp). A paused game runs no on_tick, so step 2 waits for
// time to move; the bridge never pulses the clock for a name read.

using fn_resolve_name = std::string*(*)(std::string*, void*);

static std::mutex g_name_cache_mutex;
// The name with the key it was made of: people change theirs (one who takes on another culture may, and a ruler who
// takes a name to reign under), and a name kept without its key was told for the rest of the game.
struct CachedName { std::string name, key; };
static std::unordered_map<uint32_t, CachedName> g_name_cache CK3_EARLY_INIT;
static std::set<uint32_t> g_needs_resolution CK3_EARLY_INIT;

// This cache is keyed by the FULL character id, generation byte and all
// (character::ID as the object holds it), never by the 24-bit id the replies
// show: within one world the game gives a dead character's slot to a newborn
// under the next generation, and a name kept under the slot alone was then
// served for the newborn. In a century's save half the living hold a slot that
// was somebody else's before. Ids are also REUSED
// across saves. Its lifetime is therefore the loaded WORLD, not the process.
// Register its clear function with the world-epoch detector so a save loaded
// into a live process drops it. (Before this, clear_name_cache() had no caller
// anywhere in the tree and the bridge served the previous world's names for the
// rest of the process — see world_epoch.h.)
[[maybe_unused]] static const WorldResetRegistrar g_name_cache_world_scoped CK3_EARLY_INIT([] {
    register_world_reset("character_name_cache", &clear_name_cache);
});

// Test seam. When non-null, populate_name_cache()
// resolves through this instead of the engine, so the cache's WORLD-LIFETIME
// behaviour can be exercised host-side with no game attached. Always null in a
// deployed bridge; the engine path below is untouched.
static character_name_resolver_fn g_name_resolver_override = nullptr;

void set_character_name_resolver(character_name_resolver_fn fn) {
    std::lock_guard<std::mutex> lock(g_name_cache_mutex);
    g_name_resolver_override = fn;
}

// Helper: look up a CCharacter* by ID from the character database.
// Same pattern as ad_db_lookup in action_dispatch.cpp.
static uintptr_t name_cache_char_lookup(uint32_t id) {
    uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3::globals::CHARACTER_DB);
    if (!db) return 0;
    uintptr_t table = safe_read<uintptr_t>(db + ck3::hash_map::TABLE_PTR);
    if (!table) return 0;
    uint32_t capacity = safe_read<uint32_t>(db + ck3::hash_map::CAPACITY);
    uint32_t masked = id & 0xFFFFFF;
    if (masked >= capacity) return 0;
    uintptr_t entry = safe_read<uintptr_t>(table + ck3::hash_map::ENTRY_HEADER_SIZE
                                           + static_cast<uintptr_t>(masked) * ck3::hash_map::ENTRY_STRIDE);
    if (!entry) return 0;
    // The whole id: the slot may have gone to another since the name was asked for
    if (safe_read<uint32_t>(entry + ck3::character::ID) != id) return 0;
    return entry;
}

// The key his name is made of now: the one he reigns under, else his first name's (as ad_read_char_name_full). "" unread.
static std::string name_key_now(uintptr_t c) {
    std::string key;
    const bool reigning = safe_read<uintptr_t>(c + ck3::character::OVERRIDE_NAME_LEN) != 0;
    return safe_read_game_string(c + (reigning ? ck3::character::OVERRIDE_NAME : ck3::character::FIRST_NAME), key) ? key : std::string();
}

// Guard the input to the engine's name resolver (CHAR_FIRST_NAME_RESOLVED).
//
// The resolver reads the character's name fields (first-name std::string,
// override name, localization) and BUILDS a std::string inside the engine.
// If the character has been freed/reused or its name std::string is
// mid-mutation, the resolver over-reads a stale length/pointer and corrupts
// the heap (a recorded crash). The slot-ID match in name_cache_char_lookup
// only proves the hash slot is occupied — it does NOT prove the object is a
// live character with sane name fields.
//
// Validate cheaply, per-tick, BEFORE handing the object to the engine:
//   1. ALIVE — DEATH_DATE (char+0x1c8) must be 0 (the codebase's canonical
//      liveness test; see game_state.cpp / observation.cpp). A dead or
//      being-destroyed character has a non-zero death-date pointer.
//   2. NAME-FIELD SANITY — the first-name std::string (char+0x20) must pass
//      safe_read_game_string's full validation (len 1..4096, mapped data
//      range). This is the same pre-validation we apply to direct game-string
//      reads; applying it to the resolver's INPUT object closes the hole.
// On any failure, skip the entry (leave it uncached → numeric-id fallback).
static bool name_resolve_input_is_safe(uintptr_t char_ptr) {
    if (char_ptr < 0x10000 || char_ptr > 0x7FFFFFFFFFFF) return false;
    if (!is_mapped(char_ptr)) return false;

    // 1. Liveness: DEATH_DATE == 0 means alive (canonical test).
    if (safe_read<uintptr_t>(char_ptr + ck3::character::DEATH_DATE) != 0) {
        return false;
    }

    // 2. First-name std::string must be readable & sane (len + mapped data).
    std::string probe;
    if (!safe_read_game_string(char_ptr + ck3::character::FIRST_NAME, probe)) {
        return false;
    }

    return true;
}

std::string get_cached_character_name(uint32_t char_id) {
    if (char_id == 0 || char_id == 0xFFFFFFFF) return {};
    CachedName had;
    {
        std::lock_guard<std::mutex> lock(g_name_cache_mutex);
        auto it = g_name_cache.find(char_id);
        if (it == g_name_cache.end()) {
            g_needs_resolution.insert(char_id);   // Cache miss — schedule resolution on the next on_tick
            return {};
        }
        had = it->second;
    }
    if (had.key.empty()) return had.name;         // a test's resolver, or a key that did not read
    const uintptr_t c = name_cache_char_lookup(char_id);
    const std::string now = c ? name_key_now(c) : std::string();
    if (now.empty() || now == had.key) return had.name;
    std::lock_guard<std::mutex> lock(g_name_cache_mutex);
    g_name_cache.erase(char_id);                  // renamed since: as if it had not been asked for
    g_needs_resolution.insert(char_id);
    return {};
}

std::string recorded_or_cached_name(const char* recorded, uint32_t char_id) {
    if (recorded && recorded[0]) return recorded;
    if (char_id == 0 || char_id == 0xFFFFFFFF) return {};
    // Its readers answer off the game thread, where no character may be looked up: the name as it stands, and the
    // game thread asks it again (a name may have changed since).
    std::lock_guard<std::mutex> lock(g_name_cache_mutex);
    g_needs_resolution.insert(char_id);
    auto it = g_name_cache.find(char_id);
    return it == g_name_cache.end() ? std::string() : it->second.name;
}

void populate_name_cache() {
    // Collect IDs that need resolution under the lock, then release it
    // before calling game functions (which must not be called under our lock).
    std::set<uint32_t> pending;
    {
        std::lock_guard<std::mutex> lock(g_name_cache_mutex);
        if (g_needs_resolution.empty()) return;
        pending.swap(g_needs_resolution);
    }

    character_name_resolver_fn override_fn;
    {
        std::lock_guard<std::mutex> lock(g_name_cache_mutex);
        override_fn = g_name_resolver_override;
    }

    auto resolve_fn = reinterpret_cast<fn_resolve_name>(
        bridge::game_fn(ck3::funcs::CHAR_FIRST_NAME_RESOLVED));
    if (!resolve_fn && !override_fn) return;
    // No address for the engine's resolver in this build (Windows: poisoned until
    // mapped): names stay pending, as they are before the first tick, rather than
    // faulting once per tick (ADR 0001 P6).
    if (!override_fn && !is_mapped(reinterpret_cast<uintptr_t>(resolve_fn))) return;

    int resolved = 0;
    int skipped = 0;
    for (uint32_t id : pending) {
        std::string name, key;

        if (override_fn) {
            // Test seam only — never set in a deployed bridge.
            if (!override_fn(id, name)) { skipped++; continue; }
            if (const uintptr_t c = name_cache_char_lookup(id)) key = name_key_now(c);
        } else {
            uintptr_t char_ptr = name_cache_char_lookup(id);
            if (!char_ptr) continue;

            // Never hand a stale/dead/being-destroyed character to the engine's
            // name resolver — it over-reads bad name fields and corrupts the heap
            // (a recorded crash). Skip → numeric-id fallback at the read site.
            if (!name_resolve_input_is_safe(char_ptr)) {
                skipped++;
                continue;
            }

            key = name_key_now(char_ptr);
            bridge::game_first_name_resolved(reinterpret_cast<uintptr_t>(resolve_fn), &name,
                                             reinterpret_cast<void*>(char_ptr));
        }

        if (!name.empty()) {
            std::lock_guard<std::mutex> lock(g_name_cache_mutex);
            g_name_cache[id] = {std::move(name), std::move(key)};
            resolved++;
        }
    }

    if ((resolved > 0 || skipped > 0) && g_logfile) {
        fprintf(g_logfile,
                "[CK3-Bridge] Name cache: resolved %d names, skipped %d unsafe (%zu cached total)\n",
                resolved, skipped, g_name_cache.size());
        fflush(g_logfile);
    }
}

void clear_name_cache() {
    std::lock_guard<std::mutex> lock(g_name_cache_mutex);
    g_name_cache.clear();
    g_needs_resolution.clear();
    if (g_logfile) {
        fprintf(g_logfile, "[CK3-Bridge] Name cache cleared\n");
        fflush(g_logfile);
    }
}

} // namespace bridge
