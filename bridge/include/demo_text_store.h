#pragma once
// demo_text_store.h — demo_letter_text: a letter's words into the ENGINE'S OWN
// per-character text store, the one the vanilla text-entry widget writes and
// [Char.GetLocalizedText('k')] reads (re/findings/re_localized_text_store.md §1,
// §7). No localization file is touched: the game's -filewatcher reload of a
// rewritten file corrupted its heap within 2-8 rewrites in 6 of 6 boots.
//
// What the bridge does, on the game thread inside do_script_action, exactly as
// the engine's own copy_localized_text effect does it (0x04ebd590) under the
// lock the console effect takes (0x040f52d0):
//
//   guard ctor (guard, 2, where)            ck3::game_state_guard::CTOR_FN
//   clear:  RemoveLocalizedText(P, title key) ; RemoveLocalizedText(P, body key)
//   store:  unless `overwrite`: if GetLocalizedText(P, body key)->size() != 0 -> slot_busy (nothing written)
//           std::string k = title key, v = title ; SetLocalizedText(P, &k, &v)
//           std::string k = body key,  v = body  ; SetLocalizedText(P, &k, &v)
//           read both back with GetLocalizedText  -> read_back match / mismatch
//   guard dtor (guard)
//
// P is the HUMAN PLAYER (the bridge's own read of the game's player id, never a
// parameter); the keys are fixed (kDemoTextKeyPrefix + slot + _title/_body); the
// words are re-validated here (is_demo_letter_text) whatever the caller says.
// The engine calls are reached through `Ops` so a host test drives the sequence
// with fakes (bridge/test/test_demo_templates.cpp, part 5).

#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>

#include "script_templates.h"

namespace bridge {
namespace demo_text {

//: A prologue pin: the first bytes of an engine function as the md5-checked
//: binary has them (BuildID e61ff264…). A build whose bytes differ is refused
//: (engine_function_mismatch) before anything is called. RIP-relative and call
//: displacements are excluded (the pins stop before them).
struct Pin { std::uint64_t rva; std::uint8_t bytes[24]; std::size_t n; const char* name; };
inline constexpr Pin kPins[] = {
#ifdef CK3_TARGET_1_21_2
    {0x0626f410, {0x55, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x83, 0xec, 0x48, 0x48, 0x8b,
                  0x87, 0xb8, 0x01, 0x00, 0x00, 0x48, 0x85, 0xc0}, 24, "SetLocalizedText"},
    {0x0626f6d0, {0x41, 0x57, 0x41, 0x56, 0x41, 0x54, 0x53, 0x50}, 8, "GetLocalizedText"},
    {0x0626f620, {0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x89, 0xfb, 0x4c, 0x8b, 0xaf, 0xb8,
                  0x01, 0x00, 0x00, 0x4d, 0x85, 0xed, 0x74, 0x4d}, 24, "RemoveLocalizedText"},
    {0x07965e10, {0x48, 0x89, 0xd1, 0x31, 0xd2, 0x83, 0xfe, 0x02, 0x0f, 0x94, 0xc2}, 11, "GameStateGuard::ctor"},
    {0x07965f50, {0x48, 0x83, 0xec, 0x18, 0x80, 0x7f, 0x20, 0x00, 0x74, 0x1e, 0x48, 0x8b, 0x47, 0x08, 0x0f, 0x10},
     16, "GameStateGuard::dtor"},
#else
    {0x06664650, {0x55, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x83, 0xec, 0x48, 0x48, 0x8b,
                  0x87, 0xa8, 0x01, 0x00, 0x00, 0x48, 0x85, 0xc0}, 24, "SetLocalizedText"},
    {0x06664900, {0x41, 0x57, 0x41, 0x56, 0x41, 0x54, 0x53, 0x50, 0x80, 0xbf, 0x9c, 0x01, 0x00, 0x00, 0x00, 0x74,
                  0x20}, 17, "GetLocalizedText"},
    {0x06664840, {0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x49, 0x89, 0xd6, 0x49, 0x89, 0xf7, 0x49,
                  0x89, 0xfd, 0x48, 0x8b, 0x9f, 0xa8, 0x01, 0x00}, 24, "RemoveLocalizedText"},
    {0x075fbbf0, {0x48, 0x89, 0xd1, 0x31, 0xd2, 0x83, 0xfe, 0x02, 0x0f, 0x94, 0xc2}, 11, "GameStateGuard::ctor"},
    {0x075fbd20, {0x48, 0x83, 0xec, 0x18, 0x80, 0x7f, 0x20, 0x00, 0x74, 0x1e, 0x48, 0x8b, 0x47, 0x08, 0x0f, 0x10},
     16, "GameStateGuard::dtor"},
#endif
};
inline bool pin_matches(const Pin& p, const std::uint8_t* mem) {
    return mem && std::memcmp(mem, p.bytes, p.n) == 0;
}

//: What demo_letter_text was asked, checked. ok=false names the refusal.
struct Plan {
    bool ok = false;
    std::string why;
    bool clear = false;
    bool overwrite = false;
    bool line = false;             // a book line: ONE key (body_key), always overwritten; title_key empty
    std::string title_key, body_key, title, body;
};

inline Plan plan(const script_tpl::Slots& s) {
    namespace st = script_tpl;
    Plan p;
    if (s.demo_line != -1) {
        // A book line (the in-game Chronicle): one text under ck3demo_b<line>, never a slot's two keys.
        if (s.demo_slot != -1) { p.why = "slot_and_line"; return p; }
        if (s.demo_line < 0 || s.demo_line >= st::kDemoBookLines) { p.why = "bad_line"; return p; }
        p.line = true;
        p.body_key = st::demo_book_key(s.demo_line);
        p.clear = s.demo_clear;
        if (!s.demo_text_title.empty() || s.demo_overwrite) { p.why = "line_takes_one_text"; return p; }
        if (p.clear) {
            if (!s.demo_text_body.empty()) { p.why = "clear_takes_no_text"; return p; }
            p.ok = true;
            return p;
        }
        if (!st::is_demo_letter_text(s.demo_text_body)) { p.why = "bad_text"; return p; }
        p.body = s.demo_text_body;
        p.overwrite = true;
        p.ok = true;
        return p;
    }
    // 0..3 the letter slots; kDemoEpilogueSlot (4) the chronicler's account the verdict window reads
    if (s.demo_slot < 0 || s.demo_slot > st::kDemoEpilogueSlot) { p.why = "bad_slot"; return p; }
    p.title_key = st::demo_text_key(s.demo_slot, true);
    p.body_key = st::demo_text_key(s.demo_slot, false);
    p.clear = s.demo_clear;
    if (p.clear) {
        if (!s.demo_text_title.empty() || !s.demo_text_body.empty() || s.demo_overwrite) {
            p.why = "clear_takes_no_text";
            return p;
        }
        p.ok = true;
        return p;
    }
    if (!st::is_demo_letter_text(s.demo_text_title)) { p.why = "bad_text"; return p; }
    if (!st::is_demo_letter_text(s.demo_text_body)) { p.why = "bad_text"; return p; }
    p.title = s.demo_text_title;
    p.body = s.demo_text_body;
    p.overwrite = s.demo_overwrite;
    p.ok = true;
    return p;
}

//: The engine entry points, as the engine's own callers use them (ck3_offsets.h
//: ck3::localized_text, ck3::game_state_guard). `set` takes two libstdc++
//: std::string objects and MOVES from both; `get` returns the stored string or
//: the engine's static empty one; `remove` erases. The guard's ctor/dtor bracket
//: every call.
struct Ops {
    void (*guard_ctor)(void* guard, int mode, const char* where);
    void (*guard_dtor)(void* guard);
    const std::string* (*get)(void* character, const char* key, std::uint64_t len);
    void (*set)(void* character, std::string* key, std::string* text);
    void (*remove)(void* character, const char* key, std::uint64_t len);
};

struct Result {
    const char* outcome = "";   // "stored" | "cleared" | "slot_busy"
    bool read_back_match = false;
    std::size_t title_bytes = 0, body_bytes = 0;
};

//: The where-string the guard records while it is held (the engine prints
//: "file:line"; this names the bridge).
inline constexpr const char* kGuardWhere = "ck3_bridge:demo_letter_text";

inline Result run(const Ops& ops, void* player, const Plan& p) {
    Result r;
    alignas(16) unsigned char guard[0x48];
    std::memset(guard, 0, sizeof guard);
    ops.guard_ctor(guard, 2, kGuardWhere);
    if (p.line) {
        // One key; the director owns the line, so a store always replaces it.
        if (p.clear) {
            ops.remove(player, p.body_key.data(), p.body_key.size());
            r.outcome = "cleared";
            const std::string* b = ops.get(player, p.body_key.data(), p.body_key.size());
            r.read_back_match = !b || b->empty();
        } else {
            std::string k = p.body_key, v = p.body;
            ops.set(player, &k, &v);
            const std::string* b = ops.get(player, p.body_key.data(), p.body_key.size());
            r.read_back_match = b && *b == p.body;
            r.body_bytes = p.body.size();
            r.outcome = "stored";
        }
    } else if (p.clear) {
        ops.remove(player, p.title_key.data(), p.title_key.size());
        ops.remove(player, p.body_key.data(), p.body_key.size());
        r.outcome = "cleared";
        const std::string* t = ops.get(player, p.title_key.data(), p.title_key.size());
        const std::string* b = ops.get(player, p.body_key.data(), p.body_key.size());
        r.read_back_match = (!t || t->empty()) && (!b || b->empty());
    } else {
        const std::string* held = ops.get(player, p.body_key.data(), p.body_key.size());
        if (!p.overwrite && held && !held->empty()) {
            r.outcome = "slot_busy";
        } else {
            std::string k1 = p.title_key, v1 = p.title;
            ops.set(player, &k1, &v1);
            std::string k2 = p.body_key, v2 = p.body;
            ops.set(player, &k2, &v2);
            const std::string* t = ops.get(player, p.title_key.data(), p.title_key.size());
            const std::string* b = ops.get(player, p.body_key.data(), p.body_key.size());
            r.read_back_match = t && b && *t == p.title && *b == p.body;
            r.title_bytes = p.title.size();
            r.body_bytes = p.body.size();
            r.outcome = "stored";
        }
    }
    ops.guard_dtor(guard);
    return r;
}

}  // namespace demo_text
}  // namespace bridge
