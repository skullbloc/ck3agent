// os/windows/recipes.cpp — the bridge's own implementations of game functions that
// have no Windows anchor (ADR 0001 P5): bridge::game_fn() returns these for the
// RVAs the generated Windows ck3_offsets.h marks as recipes (recipes.inc).
//
// Each recipe is the Linux function's body (Ghidra decompile of the pinned Linux
// binary, quoted) over Windows offsets, and each offset it reads was MEASURED on
// the Windows build (two cores of the same save); a recipe
// that needs an unmeasured offset does not exist. Signatures are the Linux
// functions' (the call sites cast game_fn()'s result to them).
#include "bridge.h"
#include "ck3_offsets.h"
#include "engine_bool.h"
#include "engine_string.h"
#include "windows/ck3_offsets_win.h"   // ck3_win::gamestate_sub

#include <cstdint>
#include <cstring>
#include <string>

namespace bridge {
namespace {

// GetAge(CCharacter*) = int16 [char+0x68]. CCharacter does not move on Windows
// (slot map: delta 0 over 0x60..0x6C on both pairs).
#ifdef CK3_TARGET_1_21_2
constexpr uintptr_t kCharAge = 0x6C;
#else
constexpr uintptr_t kCharAge = 0x68;
#endif
int16_t recipe_GET_AGE(void* c) {
    return safe_read<int16_t>(reinterpret_cast<uintptr_t>(c) + kCharAge);
}

// GetAI<axis>(CCharacter*) = (int)(signed char)[[core_data]+0x308][axis], 0 with no
// core_data. Windows: PERSONALITY_PTR measured at 0x308 (732/732 characters, the
// nine bytes behind it identical, 702 distinct).
int axis(void* c, int i) {
    const uintptr_t cd = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(c) + ck3::character::REALM_DATA);
    if (!cd) return 0;
    const uintptr_t p = safe_read<uintptr_t>(cd + ck3::core_data::PERSONALITY_PTR);
    return p ? static_cast<int>(safe_read<int8_t>(p + i)) : 0;
}
int recipe_GET_AI_HONOR(void* c)        { return axis(c, 0); }
int recipe_GET_AI_GREED(void* c)        { return axis(c, 1); }
int recipe_GET_AI_RATIONALITY(void* c)  { return axis(c, 2); }
int recipe_GET_AI_ENERGY(void* c)       { return axis(c, 3); }
int recipe_GET_AI_BOLDNESS(void* c)     { return axis(c, 4); }
int recipe_GET_AI_ZEAL(void* c)         { return axis(c, 5); }
int recipe_GET_AI_VENGEFULNESS(void* c) { return axis(c, 6); }
int recipe_GET_AI_COMPASSION(void* c)   { return axis(c, 7); }
int recipe_GET_AI_SOCIABILITY(void* c)  { return axis(c, 8); }

// Army_IsRetreating(CArmy*): the army's unit has a retreat state above 0.
bool recipe_ARMY_IS_RETREATING(void* a) {
    const uint32_t ref = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(a) + ck3::army_obj::OWNER_LINK_ID);
    const uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3_win::refdb::REFDB_UNIT);
    if (!db) return false;
    const uint32_t idx = ref & 0xFFFFFF;
    if (idx >= safe_read<uint32_t>(db + 0x2C)) return false;
    const uintptr_t unit = safe_read<uintptr_t>(safe_read<uintptr_t>(db + 0x20) + 8 + uintptr_t{idx} * 0x10);
    return unit && safe_read<uint32_t>(unit + ck3::army_owner_link::ID) == ref &&
           safe_read<int32_t>(unit + ck3::army_owner_link::RETREAT_STATE) > 0;
}

// MurmurHash3_32(seed, data, len): standard MurmurHash3 x86_32 (the Linux function
// is its streaming form). Checked against the game: 1,745 of 1,745 title-type keys
// that carry a hash reproduce it with seed 0 (69 carry 0: generated titles).
uint32_t rotl(uint32_t x, int r) { return (x << r) | (x >> (32 - r)); }
uint32_t recipe_STRING_HASH(uint32_t seed, const char* data, uint32_t len) {
    const uint32_t c1 = 0xcc9e2d51, c2 = 0x1b873593;
    uint32_t h = seed;
    const unsigned char* p = reinterpret_cast<const unsigned char*>(data);
    const uint32_t nblocks = len / 4;
    for (uint32_t i = 0; i < nblocks; ++i) {
        uint32_t k;
        std::memcpy(&k, p + 4 * i, 4);
        k *= c1; k = rotl(k, 15); k *= c2;
        h ^= k; h = rotl(h, 13); h = h * 5 + 0xe6546b64;
    }
    const unsigned char* tail = p + 4 * nblocks;
    uint32_t k = 0;
    switch (len & 3) {
        case 3: k ^= static_cast<uint32_t>(tail[2]) << 16; [[fallthrough]];
        case 2: k ^= static_cast<uint32_t>(tail[1]) << 8;  [[fallthrough]];
        case 1: k ^= tail[0]; k *= c1; k = rotl(k, 15); k *= c2; h ^= k;
    }
    h ^= len;
    h ^= h >> 16; h *= 0x85ebca6b; h ^= h >> 13; h *= 0xc2b2ae35; h ^= h >> 16;
    return h;
}

// Character_GetAIController(CCharacter*) = [[char+0x1A8]+0x278], or the value of
// the AI_NULL_CONTROLLER global without core data. Inlined by MSVC
// (re_anchor_transfer.md #16: the same shape at the AI-enable site); core_data::
// AI_CONTROLLER is the path P3 walked to the controller on both builds; the global
// is mapped (win_rva).
void* recipe_CHAR_GET_AI_CONTROLLER(void* c) {
    const uintptr_t cd = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(c) + ck3::character::REALM_DATA);
    if (!cd) return reinterpret_cast<void*>(safe_read<uintptr_t>(g_base_addr + ck3::globals::AI_NULL_CONTROLLER));
    return reinterpret_cast<void*>(safe_read<uintptr_t>(cd + ck3::core_data::AI_CONTROLLER));
}

// simd_find_long(begin, end, value): std::find over 8-byte values (the Linux
// function only dispatches between SSE/AVX variants of it, by a CPU-feature check);
// returns the first element equal to value, or end. The one caller passes the
// value itself (a character pointer) as the third argument.
uintptr_t recipe_SIMD_FIND_LONG(uintptr_t begin, uintptr_t end, void* value) {
    const uint64_t v = reinterpret_cast<uint64_t>(value);
    for (uintptr_t p = begin; p + 8 <= end; p += 8)
        if (safe_read<uint64_t>(p) == v) return p;
    return end;
}

// FUN_06061870(game_state) = [game_state+0xA0] + 0x25378: the army manager, the
// sub-object whose +0x50/+0x5C are the army id array and count. Windows: the
// manager is at +0x25580 under the same +0xA0 block (gamestate_sub::
// ARMY_MANAGER, HIGH); its id array/count measured unchanged at +0x50/+0x5C (250
// armies, 867.07.09, ids equal one for one).
uintptr_t recipe_ARMY_ENUM_SUB(uintptr_t gs) {
    const uintptr_t block = safe_read<uintptr_t>(gs + 0xA0);
    return block ? block + ck3_win::gamestate_sub::ARMY_MANAGER : 0;
}

// GetOpinionOf(a, b): inlined everywhere on MSVC, so composed here from the two
// game functions it calls and its two caps, exactly as the two inlined copies do
// (ck3_offsets_win.h funcs::OPINION_BASE_CALC). Called on the reader thread while
// paused, as the Linux bridge calls the Linux function.
int recipe_GET_OPINION_OF(void* a, void* b) {
    using fn_base = int (*)(void*, void*, int);
    using fn_mods = int (*)(uintptr_t, void*, void*, int);
    const auto base = reinterpret_cast<fn_base>(g_base_addr + ck3_win::funcs::OPINION_BASE_CALC);
    const auto mods = reinterpret_cast<fn_mods>(g_base_addr + ck3_win::funcs::OPINION_LOOKUP_MODIFIERS);
    int v = base(a, b, 0);
    const uintptr_t core = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(a) + ck3::character::REALM_DATA);
    if (a != b && core) v += mods(core, a, b, 0);
    const int lo = safe_read<int32_t>(g_base_addr + ck3_win::globals::OPINION_MIN);
    const int hi = safe_read<int32_t>(g_base_addr + ck3_win::globals::OPINION_MAX);
    return v < lo ? lo : (v > hi ? hi : v);
}

// Army_InCombat(CArmy*): the combat RefDB entry the army refers to (army_obj::
// COMBAT_REF_ID, measured at 0xF8 on Windows) and that object's virtual slot 2 --
// or the null combat's when the lookup misses. The recipe answers "a live combat
// with that id exists": the null object's answer is false, and the virtual call
// on a live combat is its validity (the slot on the MSVC vtable is not measured,
// so it is not called). Combat ids sit at +0x08 on both builds (18/18 combats,
// 867.07.09). MEDIUM-LOW: the live-combat case equates validity with existence.
bool recipe_ARMY_IN_COMBAT(uintptr_t army) {
    const uint32_t ref = safe_read<uint32_t>(army + ck3::army_obj::COMBAT_REF_ID);
    const uintptr_t db = safe_read<uintptr_t>(g_base_addr + ck3_win::refdb::REFDB_COMBAT);
    if (!db) return false;
    const uint32_t idx = ref & 0xFFFFFF;
    if (idx >= safe_read<uint32_t>(db + 0x2C)) return false;
    const uintptr_t obj = safe_read<uintptr_t>(safe_read<uintptr_t>(db + 0x20) + 8 + uintptr_t{idx} * 0x10);
    return obj && safe_read<uint32_t>(obj + 0x08) == ref;
}

// AI_CHAR_TOGGLE(ai_ctrl, enabled): Linux FUN_04e1f190 is five bytes, `*(ctrl+0x28)
// = enabled`. MSVC inlined it: the AI enable command (0xDFE2D0) does exactly that
// store on each character's controller, `mov byte [[[char+0x1A8]+0x278]+0x28], 1`
// (0xDFE59F, 0xDFE6D5; AI_NULL_CONTROLLER when there is no core data), as the
// Linux enable loop calls this function (ck3_offsets_win.h struct_layout::
// AI_CTRL_AI_ENABLED). A store, as on Linux: the caller (do_set_character_ai)
// probes the field readable first.
void recipe_AI_CHAR_TOGGLE(void* ctrl, uint8_t enabled) {
    *reinterpret_cast<volatile uint8_t*>(reinterpret_cast<uintptr_t>(ctrl) + ck3::ai_ctrl::AI_ENABLED) = enabled;
}

// CB_VALIDITY_CHECK(cb_type, out, attacker, defender, skip): on Linux
// CB_GET_VALID_OPTIONS, a tail call `CB_VALIDITY_CORE(cb_type, attacker, defender,
// out, skip, 0)`. MSVC inlined it; the core is anchored (ck3_offsets_win.h funcs::
// CB_VALIDITY_CORE: bool in al, the skip flag a byte, the option array as on Linux).
// P6.
bool recipe_CB_VALIDITY_CHECK(void* cb_type, void* out, void* attacker, void* defender, int skip) {
#ifdef CK3_TARGET_1_21_2
    // (cb_type, attacker, defender, out, test the trigger the old flag skipped, skip the type's triggers, reason): the first
    // byte is the old one turned round, the second is new and 0 is what the old function did (0x37e2440 beside 0x2d38350).
    using fn_core = bool (*)(void*, void*, void*, void*, uint8_t, uint8_t, uint64_t);
    const auto core = reinterpret_cast<fn_core>(g_base_addr + ck3_win::funcs::CB_VALIDITY_CORE);
    return core(cb_type, attacker, defender, out, static_cast<uint8_t>(skip ? 0 : 1), 0, 0);
#else
    using fn_core = bool (*)(void*, void*, void*, void*, uint8_t, uint64_t);
    const auto core = reinterpret_cast<fn_core>(g_base_addr + ck3_win::funcs::CB_VALIDITY_CORE);
    return core(cb_type, attacker, defender, out, static_cast<uint8_t>(skip), 0);
#endif
}

// WAR_SCORE_LANDLESS_THUNK(war, ctx): on Linux a thunk to the 3-argument landless
// score with side 0; MSVC calls that function directly ((war, 0, ctx) at its call
// sites), anchored as ck3_offsets_win.h funcs::WAR_SCORE_LANDLESS. P6.
int recipe_WAR_SCORE_LANDLESS_THUNK(void* war, void* ctx) {
    using fn = int (*)(void*, int, void*);
    return reinterpret_cast<fn>(g_base_addr + ck3_win::funcs::WAR_SCORE_LANDLESS)(war, 0, ctx);
}

// INTERACTION_CTX_RESET(ctx) and INTERACTION_CTX_SET_TARGET(ctx, target, setup):
// MSVC inlined both into AI_INTERACTION_CORE's per-target helper (0x1755AF0), which
// runs, in order: the option-array reset, the flag reset (ctx, 0) -- the Linux
// CTX_RESET's two steps --, then the target store, +0x2F0/+0x2F8 cleared, the scope
// resolution over the five context refs, the flag reset (ctx, 1) and the per-slot
// evaluator -- the Linux CTX_SET_TARGET with setup set. Each callee is anchored
// (ck3_offsets_win.h funcs::INTERACTION_OPTION_ARRAY_RESET ..
// INTERACTION_EVALUATE); the context fields are the Linux ones (struct_layout::
// INTERACTION_CTX_*). The helper itself is not called: after the set-target it
// goes on into the AI's own decision (0x17558A0). P6.
void recipe_INTERACTION_CTX_RESET(uintptr_t* ctx) {
    using fn_reset = void (*)(uintptr_t*);
    using fn_flag = void (*)(uintptr_t*, uint8_t);
    reinterpret_cast<fn_reset>(g_base_addr + ck3_win::funcs::INTERACTION_OPTION_ARRAY_RESET)(ctx);
#ifdef CK3_TARGET_1_21_2   // the array reset ends with the flag reset itself (0x363e270)
    (void)sizeof(fn_flag);
#else
    reinterpret_cast<fn_flag>(g_base_addr + ck3_win::funcs::INTERACTION_FLAG_RESET_AND_SCOPE_SETUP)(ctx, 0);
#endif
}
void recipe_INTERACTION_CTX_SET_TARGET(uintptr_t* ctx, uint32_t target, char setup) {
#ifdef CK3_TARGET_1_21_2   // a sixth participant, by reference like the other five
    using fn_resolve = void (*)(uintptr_t, uintptr_t, uintptr_t, uintptr_t, uintptr_t, uintptr_t, uintptr_t);
#else
    using fn_resolve = void (*)(uintptr_t, uintptr_t, uintptr_t, uintptr_t, uintptr_t, uintptr_t);
#endif
    using fn_flag = void (*)(uintptr_t*, uint8_t);
    using fn_eval = uint8_t (*)(uintptr_t*);
    const uintptr_t c = reinterpret_cast<uintptr_t>(ctx);
    *reinterpret_cast<uint32_t*>(c + ck3::interaction_ctx::TARGET_CHAR_REF) = target;
    *reinterpret_cast<uint32_t*>(c + ck3::interaction_ctx::TARGET_SCOPE_TYPE) = 0;    // as the helper: clear the
    *reinterpret_cast<uint64_t*>(c + ck3::interaction_ctx::TARGET_SCOPE_VALUE) = 0;   // target scope (type, value)
    namespace ic = ck3::interaction_ctx;
    reinterpret_cast<fn_resolve>(g_base_addr + ck3_win::funcs::INTERACTION_RESOLVE_SCOPES)(
        *ctx, c + ic::ACTOR_CHAR_REF, c + ic::TARGET_CHAR_REF, c + ic::SECONDARY_ACTOR_REF,
        c + ic::SECONDARY_RECIPIENT_REF, c + ic::TERTIARY_REF
#ifdef CK3_TARGET_1_21_2
        , c + ::interaction_ctx::WAR_DECLARER_REF
#endif
        );
    if (setup) {
        reinterpret_cast<fn_flag>(g_base_addr + ck3_win::funcs::INTERACTION_FLAG_RESET_AND_SCOPE_SETUP)(ctx, 1);
        reinterpret_cast<fn_eval>(g_base_addr + ck3_win::funcs::INTERACTION_EVALUATE)(ctx);
    }
}

// BUILD_SEND_CMD_FROM_BUF(cmd, ctx): Linux BuildSendCmdFromBuf, the
// CSendCharacterInteractionCommand constructor from an interaction context:
// CJominiCommandBase_ctor(cmd, 0) (+0x8 byte, +0xC qword, +0x14 dword: 0), the two
// vtables, the deep copy of the context into +0x20, then +0x358 and +0x360, each a
// context value converted for the actor ([ctx+0x2D8]). Inlined at every use on MSVC;
// this follows the copy in the AI send path (ck3_offsets_win.h funcs::
// SEND_INTERACTION_CMD_VTABLE): the two value functions return through a hidden slot
// (ctx, out) and the conversion is (out, value, id), where Linux returns both in rax.
// ADR 0001 phase P6.
#ifdef CK3_TARGET_1_21_2   // the command is 0x378 bytes, its context 0x348
constexpr uintptr_t kCmdValueTertiary = 0x368, kCmdValueTarget = 0x370;
#else
constexpr uintptr_t kCmdValueTertiary = 0x358, kCmdValueTarget = 0x360;
#endif
void recipe_BUILD_SEND_CMD_FROM_BUF(void* out, uintptr_t ctx) {
    using fn_copy = void (*)(uintptr_t, uintptr_t);
    using fn_value = int64_t* (*)(uintptr_t, int64_t*);
    using fn_for_char = int64_t* (*)(int64_t*, int64_t, uint32_t);
    const uintptr_t c = reinterpret_cast<uintptr_t>(out);
    *reinterpret_cast<uint8_t*>(c + 0x8) = 0;
    *reinterpret_cast<uint64_t*>(c + 0xC) = 0;
    *reinterpret_cast<uint32_t*>(c + 0x14) = 0;
    *reinterpret_cast<uintptr_t*>(c) = g_base_addr + ck3_win::funcs::SEND_INTERACTION_CMD_VTABLE;
    *reinterpret_cast<uintptr_t*>(c + 0x18) = g_base_addr + ck3_win::funcs::SEND_INTERACTION_CMD_VTABLE2;
    reinterpret_cast<fn_copy>(g_base_addr + ck3_win::funcs::INTERACTION_CTX_DEEP_COPY)(c + 0x20, ctx);
    const uint32_t actor = *reinterpret_cast<uint32_t*>(ctx + ck3::interaction_ctx::ACTOR_CHAR_REF);
    const auto for_char = reinterpret_cast<fn_for_char>(g_base_addr + ck3_win::funcs::SEND_CMD_VALUE_FOR_CHAR);
    int64_t v = 0;
    reinterpret_cast<fn_value>(g_base_addr + ck3_win::funcs::SEND_CMD_VALUE_TERTIARY)(ctx, &v);
    for_char(reinterpret_cast<int64_t*>(c + kCmdValueTertiary), v, actor);
    reinterpret_cast<fn_value>(g_base_addr + ck3_win::funcs::SEND_CMD_VALUE_TARGET)(ctx, &v);
    for_char(reinterpret_cast<int64_t*>(c + kCmdValueTarget), v, actor);
}

// EVENT_OPTION_IS_AVAILABLE(option, ctx, flag): Linux FUN_07545ac0 (32 B, the picker's
// own gate): `if (opt[+0x3E9] && opt[+0x3E8] != (char)flag) return 0; return
// ScriptTriggerEvaluator(opt + 0x90, ctx);`. MSVC inlined it into AI_PICK_EVENT_OPTION
// (0x32A64DE..0x32A650F: `cmp byte [opt+0x3E9],0; je; cmp byte [opt+0x3E8],<flag r9b>;
// jne <unavailable>; lea rcx,[opt+0x90]; mov rdx,<ctx rdx>; call SCRIPT_TRIGGER_EVALUATOR;
// test al,al`): the same fields, the evaluator anchored (ck3_offsets_win.h funcs::
// SCRIPT_TRIGGER_EVALUATOR, bool in al). The event-rule and faction-demand answers call it
// (factions.cpp).
constexpr uintptr_t kOptionTriggerBlock = 0x90;    // the option's trigger (Linux and the inlined copy)
#ifdef CK3_TARGET_1_21_2
constexpr uintptr_t kOptionFlagGate = 0x281;        // byte: the flag test applies
constexpr uintptr_t kOptionFlagValue = 0x280;       // byte: the flag it must equal
#else
constexpr uintptr_t kOptionFlagGate = 0x3E9;        // byte: the flag test applies
constexpr uintptr_t kOptionFlagValue = 0x3E8;       // byte: the flag it must equal
#endif
uint8_t recipe_EVENT_OPTION_IS_AVAILABLE(void* option, void* ctx, uint32_t flag) {
    const uintptr_t o = reinterpret_cast<uintptr_t>(option);
    if (*reinterpret_cast<volatile uint8_t*>(o + kOptionFlagGate) != 0 &&
        *reinterpret_cast<volatile uint8_t*>(o + kOptionFlagValue) != static_cast<uint8_t>(flag))
        return 0;
    using fn_eval = bool (*)(uintptr_t, void*);
    return reinterpret_cast<fn_eval>(g_base_addr + ck3_win::funcs::SCRIPT_TRIGGER_EVALUATOR)(o + kOptionTriggerBlock, ctx)
               ? 1 : 0;
}

#ifdef CK3_TARGET_1_21_2
// Schemes and council tasks (recipes_1_21_2.inc). The Linux bodies are those of the same version.

// GetSchemeManager(game state) = [gs+0xA0] + 0xE910 on Linux; the start_scheme effect here (0x32a59ee) adds 0xE990.
constexpr uintptr_t kSchemeManager = 0xE990;
void* recipe_GET_SCHEME_MANAGER(void* gs) {
    const uintptr_t block = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(gs) + 0xA0);
    return block ? reinterpret_cast<void*>(block + kSchemeManager) : nullptr;
}

// The chance of a scheme: the same function (0x2f652e0: a player on either side -> worked out now, else base plus
// growth, never above the most), the 8-byte value returned through a hidden slot.
constexpr uintptr_t kSchemeChance = 0x2f652e0;
int64_t recipe_SCHEME_GET_SUCCESS_CHANCE(uintptr_t scheme) {
    int64_t v = 0;
    reinterpret_cast<int64_t* (*)(uintptr_t, int64_t*)>(g_base_addr + kSchemeChance)(scheme, &v);
    return v;
}

// The province a {i16 13; u32 id at +8} names, or the null province. Inlined here (0x37931ef..0x3793225, the
// council task's store): ids 1 .. count-1 of the cache.
struct ScopeValue { int16_t type; int16_t pad[3]; uint64_t value; };
static_assert(sizeof(ScopeValue) == 16);
constexpr int16_t kScopeCharacter = 4, kScopeProvince = 13;
constexpr uint32_t kProvinceTag = 0x50726f76;   // "Prov"
void* recipe_BUILD_TARGET_SCOPE(void* scope) {
    const auto* v = static_cast<const ScopeValue*>(scope);
    void* none = reinterpret_cast<void*>(safe_read<uintptr_t>(g_base_addr + ck3::globals::NO_TARGET_SCOPE));
    if (v->type != kScopeProvince) return none;
    const uintptr_t gs = safe_read<uintptr_t>(g_base_addr + ck3::globals::GAME_STATE_ROOT);
    const uintptr_t cache = safe_read<uintptr_t>(gs + ck3::province_cache::PROVINCE_MANAGER) + ck3::province_cache::PROVINCE_CACHE;
    const int32_t id = static_cast<int32_t>(static_cast<uint32_t>(v->value));
    if (id < 1 || id >= safe_read<int32_t>(cache + ck3::county::PROVINCE_COUNT)) return none;
    return reinterpret_cast<void*>(safe_read<uintptr_t>(safe_read<uintptr_t>(cache + ck3::county::PROVINCE_ARRAY) + 8 * uintptr_t(id)));
}

// What a council task is set on: {councillor, ruler, scope value, a byte}. Linux 0x5af10b0 and 0x5af1110; here built
// in line by the window (0xf143c9..0xf14410), field by field the same. (out, ruler, councillor, target)
struct TaskTarget { uint32_t councillor, ruler; ScopeValue scope; uint8_t flag; uint8_t pad[7]; };
static_assert(sizeof(TaskTarget) == 0x20);
constexpr uintptr_t kProvinceTagAt = 0xB24, kProvinceId = 0x10;
void recipe_COUNCIL_TASK_SCOPE_PREP(void* out, uint32_t ruler, uint32_t councillor, void* province) {
    auto* t = static_cast<TaskTarget*>(out);
    *t = TaskTarget{};
    t->councillor = councillor;
    t->ruler = ruler;
    const uintptr_t p = reinterpret_cast<uintptr_t>(province);
    if (safe_read<uint32_t>(p + kProvinceTagAt) != kProvinceTag) return;
    t->scope.type = kScopeProvince;
    t->scope.value = static_cast<uint64_t>(static_cast<int64_t>(safe_read<int32_t>(p + kProvinceId)));
}
void recipe_COUNCIL_TASK_SCOPE_PREP_CHAR(void* out, uint32_t ruler, uint32_t councillor, uint32_t whom) {
    auto* t = static_cast<TaskTarget*>(out);
    *t = TaskTarget{};
    t->councillor = councillor;
    t->ruler = ruler;
    t->scope.type = kScopeCharacter;
    t->scope.value = whom;
}

// INTERACTION_CTX_SET_SECONDARY_ACTOR / _RECIPIENT(ctx, id, setup) and INTERACTION_CTX_SET_TARGET_OBJECT(ctx, scope value,
// setup): on Linux (0x6eec9f0, 0x6eeca20, 0x6eecab0) one store and, with setup, the flag reset (ctx, 1) and the evaluator, the
// same two calls as the end of SET_TARGET above. MSVC keeps none of the three as a function. The fields are the ones the
// Windows scope setup (0x363e5b0) reads: +0x2f0, +0x2f4, +0x300.
static void ctx_setup_and_evaluate(uintptr_t* ctx) {
    reinterpret_cast<void (*)(uintptr_t*, uint8_t)>(g_base_addr + ck3_win::funcs::INTERACTION_FLAG_RESET_AND_SCOPE_SETUP)(ctx, 1);
    reinterpret_cast<uint8_t (*)(uintptr_t*)>(g_base_addr + ck3_win::funcs::INTERACTION_EVALUATE)(ctx);
}
void recipe_INTERACTION_CTX_SET_SECONDARY_ACTOR(uintptr_t* ctx, uint32_t who, char setup) {
    *reinterpret_cast<uint32_t*>(reinterpret_cast<uintptr_t>(ctx) + ck3::interaction_ctx::SECONDARY_ACTOR_REF) = who;
    if (setup) ctx_setup_and_evaluate(ctx);
}
void recipe_INTERACTION_CTX_SET_SECONDARY_RECIPIENT(uintptr_t* ctx, uint32_t who, char setup) {
    *reinterpret_cast<uint32_t*>(reinterpret_cast<uintptr_t>(ctx) + ck3::interaction_ctx::SECONDARY_RECIPIENT_REF) = who;
    if (setup) ctx_setup_and_evaluate(ctx);
}
void recipe_INTERACTION_CTX_SET_TARGET_OBJECT(uintptr_t* ctx, const void* scope_value, char setup) {
    std::memcpy(reinterpret_cast<uint8_t*>(ctx) + ck3::interaction_ctx::TARGET_SCOPE_TYPE, scope_value, 0x10);
    if (setup) ctx_setup_and_evaluate(ctx);
}

// The store: Linux 0x6457960 drops its first argument and calls (seat, target, task); here the command's Execute
// (0x2ead0c0) calls that one itself.
constexpr uintptr_t kCouncilTaskStore = 0x37931d0;
void recipe_COUNCIL_TASK_STORE(void*, uintptr_t seat, void* target, void* task) {
    reinterpret_cast<void (*)(uintptr_t, void*, void*)>(g_base_addr + kCouncilTaskStore)(seat, target, task);
}

// ── The orders of a window (CGameCommand) ───────────────────────────────────
// MSVC builds every one of them in line: the head as CJominiCommand's constructor leaves it (Linux 0x78c8e20), the two
// vtables, then the class's fields, at the offsets of the Linux constructor of the same version, each read again in the
// class's own IsValid and Execute here. IsValid is slot 6 of the first vtable, Execute slot 1 of the second, whose object
// is the command + 0x18; slot 0 destroys (this, 0: in place).
struct OrderClass { uintptr_t main, second; };
// An object of a database keeps its index here (Linux +8): the title-law order reads it at 0x17abc23, the faction one at 0x1679453.
constexpr size_t kDbIndex = 0x10;
constexpr OrderClass kCreateTitleOrder{0x4b14de0, 0x4b14e78};
constexpr OrderClass kFocusOrder{0x4e90048, 0x4e90010}, kPerkOrder{0x4e8ff40, 0x4e8ffd8};
constexpr OrderClass kCreateMaaOrder{0x4e9b158, 0x4e9b120}, kDestroyMaaOrder{0x4e9b288, 0x4e9b428};
constexpr OrderClass kStationOrder{0x4b2fc48, 0x4b2fce0}, kUnstationOrder{0x4e9a4c8, 0x4e9a700};
constexpr OrderClass kChangeLawOrder{0x4ea4550, 0x4ea45e8}, kTitleLawOrder{0x4ea42e0, 0x4ea4378};
constexpr OrderClass kCapitalOrder{0x4b149d0, 0x4b14a68}, kBuildOrder{0x4e9d720, 0x4e9d7b8};

template <typename T> void order_field(void* cmd, size_t at, T v) { std::memcpy(static_cast<uint8_t*>(cmd) + at, &v, sizeof v); }
void recipe_CJOMINI_COMMAND_BASE_CTOR(void* cmd, unsigned char kind) {
    order_field<uint8_t>(cmd, 0x8, kind);
    order_field<uint64_t>(cmd, 0xC, 0);
    order_field<uint32_t>(cmd, 0x14, 0);
}
void new_order(void* cmd, const OrderClass& c) {
    recipe_CJOMINI_COMMAND_BASE_CTOR(cmd, 0);
    order_field<uintptr_t>(cmd, 0x00, g_base_addr + c.main);
    order_field<uintptr_t>(cmd, 0x18, g_base_addr + c.second);
}
uintptr_t order_slot(uintptr_t vtable, size_t slot) { return safe_read<uintptr_t>(vtable + slot * 8); }

// The words go into a string of the game's kind (engine_string.h) and are copied out: its heap is not this module's.
bool order_allowed(const OrderClass& c, void* cmd, std::string* words) {
    EngineString w;
    const uintptr_t ask = order_slot(g_base_addr + c.main, 6);
    if (!ask) return false;
    const bool yes = reinterpret_cast<EngineBoolFn<void*, void*>>(ask)(cmd, words ? w.engine_out() : nullptr);
    if (words) *words += w.engine_words(kMaxGameStringLen);
    return yes;
}
void order_run(const OrderClass& c, void* second) {
    if (const uintptr_t run = order_slot(g_base_addr + c.second, 1)) reinterpret_cast<void (*)(void*)>(run)(second);
}
void* second_of(void* cmd) { return static_cast<uint8_t*>(cmd) + 0x18; }
void recipe_CREATE_MAA_CMD_BASE_DTOR(void* cmd) {   // and CJOMINI_COMMAND_BASE_DTOR, its other name: any order's
    const uintptr_t vt = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(cmd));
    if (const uintptr_t end = vt ? order_slot(vt, 0) : 0) reinterpret_cast<void* (*)(void*, uint32_t)>(end)(cmd, 0);
}

bool recipe_CREATE_TITLE_CMD_VALIDATE(void* cmd, std::string* words) { return order_allowed(kCreateTitleOrder, cmd, words); }
void recipe_CREATE_TITLE_CMD_EXECUTE(void* cmd) { order_run(kCreateTitleOrder, second_of(cmd)); }

void recipe_SET_FOCUS_CMD_CTOR(void* cmd, uint32_t whose, void* focus, uint32_t setter) {
    new_order(cmd, kFocusOrder);
    order_field(cmd, 0x20, whose);
    order_field(cmd, 0x28, focus);
    order_field(cmd, 0x30, setter);
}
bool recipe_SET_FOCUS_CMD_CANEXEC(void* cmd, std::string* words) { return order_allowed(kFocusOrder, cmd, words); }
void recipe_SET_FOCUS_CMD_EXECUTE(void* cmd) { order_run(kFocusOrder, second_of(cmd)); }

void recipe_ADD_LIFESTYLE_PERK_CMD_CTOR(void* cmd, uint32_t whose, uintptr_t perk) {
    new_order(cmd, kPerkOrder);
    order_field(cmd, 0x20, whose);
    order_field(cmd, 0x28, perk);
}
bool recipe_ADD_LIFESTYLE_PERK_CMD_CAN_EXECUTE(void* cmd, void*) { return order_allowed(kPerkOrder, cmd, nullptr); }
void recipe_ADD_LIFESTYLE_PERK_CMD_EXECUTE(void* second) { order_run(kPerkOrder, second); }

void recipe_CREATE_MAA_CMD_CTOR(void* cmd, uint32_t src, uint32_t whose, void* type, uint32_t size, uint8_t pays) {
    new_order(cmd, kCreateMaaOrder);
    order_field(cmd, 0x20, src);
    order_field(cmd, 0x24, 0xFFFFFFFFu);
    order_field(cmd, 0x28, whose);
    order_field(cmd, 0x2c, safe_read<uint32_t>(reinterpret_cast<uintptr_t>(type) + ::maa_type::DB_ID));
    order_field(cmd, 0x30, size);
    order_field(cmd, 0x34, pays);
}
bool recipe_CREATE_MAA_CMD_CANEXEC(void* cmd, std::string* words) { return order_allowed(kCreateMaaOrder, cmd, words); }
void recipe_CREATE_MAA_CMD_EXECUTE(void* cmd) { order_run(kCreateMaaOrder, second_of(cmd)); }

void two_ids(void* cmd, const OrderClass& c, uint32_t a, uint32_t b) {
    new_order(cmd, c);
    order_field(cmd, 0x20, a);
    order_field(cmd, 0x24, b);
}
void recipe_DESTROY_MAA_CMD_CTOR(void* cmd, uint32_t src, uint32_t regiment) { two_ids(cmd, kDestroyMaaOrder, src, regiment); }
bool recipe_DESTROY_MAA_CMD_CANEXEC(void* cmd, std::string* words) { return order_allowed(kDestroyMaaOrder, cmd, words); }
void recipe_DESTROY_MAA_CMD_EXECUTE(void* second) { order_run(kDestroyMaaOrder, second); }
void recipe_SET_MAA_ORIGIN_PROVINCE(void* cmd, uint32_t regiment, uint32_t province) { two_ids(cmd, kStationOrder, regiment, province); }
bool recipe_SET_MAA_ORIGIN_CANEXEC(void* cmd, std::string* words) { return order_allowed(kStationOrder, cmd, words); }
void recipe_MAA_STATION_APPLY_LEAF(void* cmd) { order_run(kStationOrder, second_of(cmd)); }
void recipe_REMOVE_MAA_ORIGIN_PROVINCE(void* cmd, uint32_t regiment) {
    new_order(cmd, kUnstationOrder);
    order_field(cmd, 0x20, regiment);
}
bool recipe_REMOVE_MAA_ORIGIN_CANEXEC(void* cmd, std::string* words) { return order_allowed(kUnstationOrder, cmd, words); }
void recipe_MAA_UNSTATION_APPLY_LEAF(void* cmd) { order_run(kUnstationOrder, second_of(cmd)); }

void recipe_CHANGE_LAW_CMD_CTOR(void* cmd, uint32_t whose, uint32_t who, uintptr_t law, int kind) {
    two_ids(cmd, kChangeLawOrder, whose, who);
    order_field(cmd, 0x28, law);
    order_field(cmd, 0x30, kind);
}
void recipe_ADD_TITLE_LAW_COMMAND_CTOR(void* cmd, uint32_t title, uint32_t who, uintptr_t law) {
    two_ids(cmd, kTitleLawOrder, title, who);
    order_field(cmd, 0x28, safe_read<uint32_t>(law + kDbIndex));
}
void recipe_SET_REALM_CAPITAL_CMD_BUILD(void* cmd, uint32_t who, uint32_t barony) {
    new_order(cmd, kCapitalOrder);
    order_field<uint8_t>(cmd, 0x20, 1);
    order_field(cmd, 0x24, who);
    order_field(cmd, 0x28, barony);
}
bool recipe_SET_REALM_CAPITAL_CMD_CANEXEC(void* cmd, std::string* words) { return order_allowed(kCapitalOrder, cmd, words); }
void recipe_SET_REALM_CAPITAL_CMD_EXECUTE(void* cmd) { order_run(kCapitalOrder, second_of(cmd)); }
// (ruler, barony, words): the second half of that order's check, asked alone for its words. Linux 0x68255b0.
constexpr uintptr_t kCapitalCheck = 0x3131710;
bool recipe_SET_REALM_CAPITAL_CHECK(void* who, void* barony, std::string* words) {
    EngineString w;
    const bool yes = reinterpret_cast<EngineBoolFn<void*, void*, void*>>(g_base_addr + kCapitalCheck)(who, barony, w.engine_out());
    if (words) *words += w.engine_words(kMaxGameStringLen);
    return yes;
}
bool recipe_ADD_CONSTRUCTION_VALIDITY(void* cmd, std::string* words) { return order_allowed(kBuildOrder, cmd, words); }
void recipe_ADD_CONSTRUCTION_EXECUTE(void* cmd) { order_run(kBuildOrder, second_of(cmd)); }

// ── What a title costs and who pays ─────────────────────────────────────────
// The two prices and the land share return through a hidden slot here: the calls of the title's own check 0x312b810
// (0x312c2a0, 0x312c37e) and of 0x3136160 (0x3136365).
constexpr uintptr_t kTitleGoldCost = 0x312ae30, kTitlePietyCost = 0x312b4b0, kTitleLandShare = 0x3135f80;
int64_t recipe_CREATE_TITLE_GOLD_COST(void* ruler, int tier, int currency, void* words) {
    int64_t v = 0;
    reinterpret_cast<int64_t* (*)(int64_t*, void*, int, int, void*)>(g_base_addr + kTitleGoldCost)(&v, ruler, tier, currency, words);
    return v;
}
int64_t recipe_CREATE_TITLE_PIETY_COST(void* ruler, int tier, void* words) {
    int64_t v = 0;
    reinterpret_cast<int64_t* (*)(int64_t*, void*, int, void*)>(g_base_addr + kTitlePietyCost)(&v, ruler, tier, words);
    return v;
}
int64_t recipe_DEJURE_CREATE_THRESHOLD_FN(uint32_t title, uint32_t ruler) {
    int64_t v = 0;
    reinterpret_cast<int64_t* (*)(int64_t*, uint32_t, uint32_t)>(g_base_addr + kTitleLandShare)(&v, title, ruler);
    return v;
}
// The government's flags are at +0x40 here (Linux +0x38): every bit asked for is set.
constexpr uintptr_t kGovernmentFlags = 0x40;
bool recipe_GOV_DATA_HAS_FLAG(void* government, uint64_t flag) {
    return (safe_read<uint64_t>(reinterpret_cast<uintptr_t>(government) + kGovernmentFlags) & flag) == flag;
}
int recipe_TITLE_GET_TIER(void* title) {
    const uintptr_t type = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(title) + ck3::title_obj::TITLE_TYPE_PTR);
    return type ? safe_read<int32_t>(type + ck3::title_obj::TITLE_TYPE_TIER) : -1;
}
int64_t recipe_PIETY_GET(void* c) {
    const uintptr_t core = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(c) + ck3::character::REALM_DATA);
    return core ? safe_read<int64_t>(core + ck3::core_data::PIETY) : 0;
}
// Linux 0x6261160: 0 his gold, 3 the treasury of his first title (or, without land, the first of +0x1d8's list), 4 barter
// goods, which nothing here asks for. The payment 0x2dbcec0 takes 3 from the title's purse at +0x368, whose amount is
// 8 further (0x2d65cca), as his own at +0xf8 is (+0x100).
constexpr uintptr_t kTitleById = 0xa48fc0, kTitleTreasury = 0x370, kTitleTagAt = 0x14, kTitleIdAt = 0x10;
constexpr uintptr_t kHeld = 0x1c8, kHeldIds = 0x1f8, kHeldCount = 0x204, kUnlanded = 0x1d8, kUnlandedIds = 0x68, kUnlandedCount = 0x74;
int64_t recipe_GOLD_GET(void* c, int currency) {
    const uintptr_t ch = reinterpret_cast<uintptr_t>(c);
    const uintptr_t core = safe_read<uintptr_t>(ch + ck3::character::REALM_DATA);
    if (!core) return 0;
    if (currency == 0) return safe_read<int64_t>(core + ck3::core_data::GOLD);
    if (currency != 3) return 0;
    uintptr_t ids = 0;
    if (const uintptr_t held = safe_read<uintptr_t>(ch + kHeld)) {
        if (safe_read<int32_t>(held + kHeldCount)) ids = safe_read<uintptr_t>(held + kHeldIds);
    } else if (const uintptr_t un = safe_read<uintptr_t>(ch + kUnlanded)) {
        if (safe_read<int32_t>(un + kUnlandedCount)) ids = safe_read<uintptr_t>(un + kUnlandedIds);
    }
    uint32_t id = ids ? safe_read<uint32_t>(ids) : 0xFFFFFFFFu;
    const uintptr_t t = reinterpret_cast<uintptr_t (*)(const uint32_t*)>(g_base_addr + kTitleById)(&id);
    if (safe_read<uint32_t>(t + kTitleTagAt) != 0x4c616e64 || safe_read<uint32_t>(t + kTitleIdAt) == 0xFFFFFFFFu) return 0;
    return safe_read<int64_t>(t + kTitleTreasury);
}

// ── Factions ────────────────────────────────────────────────────────────────
// The four orders of the faction window (vtables 0x4ea5478, 0x4ea5100, 0x4ea5198, 0x4ea52d8) name what they call; the
// calls that write words are asked with a string of the game's.
constexpr OrderClass kCreateFactionOrder{0x4ea5478, 0x4ea52a0};
template <class F> bool with_words(std::string* words, F&& ask) {
    EngineString w;
    const bool yes = ask(words ? w.engine_out() : nullptr);
    if (words) *words += w.engine_words(kMaxGameStringLen);
    return yes;
}
constexpr uintptr_t kMayBeInFaction = 0x32104b0, kLiegeMayBeTarget = 0x3211160;
// Linux 0x67c9010: may he be in a faction of this type against him, may that liege be its target, and the type's own
// trigger, which the order's IsValid asks here; that one gives no words.
bool recipe_FACTION_CAN_CREATE_AS_COMMAND(void* actor, void* liege, void* type, const uint8_t* flags, std::string* words) {
    const bool may = with_words(words, [&](void* w) {
        return reinterpret_cast<EngineBoolFn<void*, void*, const uint8_t*, void*, void*>>(g_base_addr + kMayBeInFaction)(actor, liege, flags, type, w);
    });
    const bool target = with_words(words, [&](void* w) {
        return reinterpret_cast<EngineBoolFn<void*, void*, void*>>(g_base_addr + kLiegeMayBeTarget)(liege, type, w);
    });
    if (!may || !target) return false;
    alignas(16) uint8_t cmd[0x30] = {};
    new_order(cmd, kCreateFactionOrder);
    order_field(cmd, 0x20, safe_read<uint32_t>(reinterpret_cast<uintptr_t>(type) + kDbIndex));
    order_field(cmd, 0x24, safe_read<uint32_t>(reinterpret_cast<uintptr_t>(actor) + ck3::character::ID));
    order_field(cmd, 0x28, safe_read<uint32_t>(reinterpret_cast<uintptr_t>(liege) + ck3::character::ID));
    const bool yes = order_allowed(kCreateFactionOrder, cmd, nullptr);
    recipe_CREATE_MAA_CMD_BASE_DTOR(cmd);
    return yes;
}
constexpr uintptr_t kFactionCanJoin = 0x3210ab0, kFactionCanLeave = 0x2ada060, kFactionCanPress = 0x2ada850;
bool recipe_FACTION_CAN_JOIN(void* actor, void* faction, const uint8_t* flags, std::string* words) {
    return with_words(words, [&](void* w) {
        return reinterpret_cast<EngineBoolFn<void*, void*, const uint8_t*, void*>>(g_base_addr + kFactionCanJoin)(actor, faction, flags, w);
    });
}
bool recipe_FACTION_CAN_LEAVE(void* faction, void* actor, std::string* words) {
    return with_words(words, [&](void* w) { return reinterpret_cast<EngineBoolFn<void*, void*, void*>>(g_base_addr + kFactionCanLeave)(faction, actor, w); });
}
bool recipe_CAN_FIRE_ULTIMATUM(void* faction, std::string* words) {
    return with_words(words, [&](void* w) { return reinterpret_cast<EngineBoolFn<void*, void*>>(g_base_addr + kFactionCanPress)(faction, w); });
}
// In line in the orders here: the state's +0xa0, then +0x1f0a8 (0x2ecb394, 0x2ecb40e). Linux 0x5dac490.
void* recipe_GET_FACTION_MANAGER(void* state) {
    const uintptr_t w = safe_read<uintptr_t>(reinterpret_cast<uintptr_t>(state) + 0xa0);
    return w ? reinterpret_cast<void*>(w + 0x1f0a8) : nullptr;
}
bool recipe_FACTION_IS_MEMBER(void* faction, void* who) {
    namespace fv = ck3::faction_v2;
    const uintptr_t f = reinterpret_cast<uintptr_t>(faction), rows = safe_read<uintptr_t>(f + fv::CHAR_MEMBERS_PTR);
    const int32_t n = safe_read<int32_t>(f + fv::CHAR_MEMBERS_COUNT);
    const uint32_t id = safe_read<uint32_t>(reinterpret_cast<uintptr_t>(who) + ck3::character::ID);
    for (int32_t i = 0; i < n && i < 4096; ++i)
        if (safe_read<uint32_t>(rows + i * fv::char_member::STRIDE + fv::char_member::CHAR_REF) == id) return true;
    return false;
}
#endif

const uintptr_t kRecipes[] = {
#define RECIPE(name) reinterpret_cast<uintptr_t>(&recipe_##name),
#include "recipes.inc"
#ifdef CK3_TARGET_1_21_2
#include "recipes_1_21_2.inc"
#endif
#undef RECIPE
};
constexpr uintptr_t kRecipeTag = 0x7FE0000000000000ull;   // CK3_WIN_RECIPE(i) = tag | i
constexpr std::size_t kRecipeCount = sizeof(kRecipes) / sizeof(kRecipes[0]);

}  // namespace

uintptr_t game_fn_win(uintptr_t rva) {
    if ((rva & 0xFFFF000000000000ull) == kRecipeTag) {
        const std::size_t i = static_cast<std::size_t>(rva & 0xFFFF);
        // An index past the table is a header generated from a longer recipes.inc
        // than this build's: the address is left to fault, never guessed.
        return i < kRecipeCount ? kRecipes[i] : g_base_addr + rva;
    }
    return g_base_addr + rva;
}

}  // namespace bridge
