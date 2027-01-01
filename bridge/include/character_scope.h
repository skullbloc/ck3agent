// character_scope.h: the script context of one character, as the game makes it for its own checks.
//
// Two fields (type 4, his number) were enough up to CK3 1.18. From 1.21 the game's functions also save scopes into the
// context, through an allocator the context itself carries: a zeroed buffer has none and the first save faults. So the whole
// object is made by the game's constructor and ended by its destructor, on every build.
//
// Both calls run engine code: call them inside the caller's crash guard. No destructor of its own, because a guard's
// siglongjmp would step over it: call unmake_character_scope on the way out.
#pragma once

#include <cstdint>

#include "ck3_offsets.h"

namespace bridge {

struct CharacterScope {
    alignas(16) uint8_t buf[::scope_object::SIZE] = {};
    bool made = false;

    // Both functions have an address on this build and it is readable.
    template <class Mapped>
    static bool scope_can_be_made(uintptr_t base, Mapped mapped) {
        return mapped(base + ck3::funcs::AI_SCOPE_FROM_CHAR) && mapped(base + ::scope_ctx_fns::SCOPE_OBJ_SUB_DTOR);
    }

    uintptr_t ptr() { return reinterpret_cast<uintptr_t>(buf); }
};

inline void make_character_scope(CharacterScope& s, uintptr_t base, void* character, uint32_t full_id) {
    const uintptr_t fn = base + ck3::funcs::AI_SCOPE_FROM_CHAR;
#if defined(_WIN32)                 // takes the character
    (void)full_id;
    reinterpret_cast<void* (*)(void*, void*)>(fn)(s.buf, character);
#elif defined(CK3_TARGET_1_21_2)     // takes his number, by pointer
    (void)character;
    reinterpret_cast<void* (*)(void*, const uint32_t*)>(fn)(s.buf, &full_id);
#else                               // takes his number
    (void)character;
    reinterpret_cast<void* (*)(void*, uint32_t)>(fn)(s.buf, full_id);
#endif
    s.made = true;
}

inline void unmake_character_scope(CharacterScope& s, uintptr_t base) {
    if (!s.made) return;
    s.made = false;
    reinterpret_cast<void (*)(void*)>(base + ::scope_ctx_fns::SCOPE_OBJ_SUB_DTOR)(s.buf);
}

}  // namespace bridge
