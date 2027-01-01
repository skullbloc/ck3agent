// liege_walk.h — the independent ruler at the head of a liege chain.
//
// query_handlers.cpp's get_top_realm_ruler_id walks get_liege_id_from_addr hop
// by hop until a ruler with no liege is reached; that ruler is the top liege
// (an independent character walks to its OWN id). The walk does not return the
// id it had reached so far when it could not go on (a liege it could not look
// up, a liege loop, 30 hops): from the first hop that is the character's own id,
// so a VASSAL whose liege did not resolve read as INDEPENDENT (top == self), and
// from a later hop an intermediate liege read as the top.
//
// Now a walk that cannot finish answers 0, which every reader takes as "the walk
// could not be made" (query_character top_liege_id, query_dejure_progress's
// verbose rows, tools.shield_decision_why_blocked, redesign's observe reach).
// Engine-free so a host test reaches it (bridge/test/test_liege_walk.cpp).
#pragma once

#include <algorithm>
#include <cstdint>
#include <vector>

namespace liege_walk {

//: The result for a walk that could not be made.
constexpr uint32_t kUnresolved = 0;
//: The hop cap (CK3's liege chains are a handful deep).
constexpr int kMaxDepth = 30;

// The chain itself: the character first, then his liege, his liege's liege, up to the ruler with none. False when the walk
// could not be made to its end; `out` then holds what was reached.
// `self_id`: the start character's id (24-bit). `start`: its handle.
// `liege_of(handle)`: its liege's id, 0 when it has none (independent).
// `lookup(id)`: the liege's handle, or a null-equivalent (`!handle`) when the
// id does not resolve to a character.
template <class Handle, class LiegeOf, class Lookup>
bool chain(uint32_t self_id, Handle start, LiegeOf liege_of, Lookup lookup, std::vector<uint32_t>* out) {
    uint32_t current_id = self_id & 0xFFFFFF;
    Handle current = start;
    out->assign(1, current_id);
    for (int depth = 0; depth < kMaxDepth; depth++) {
        uint32_t liege_id = liege_of(current) & 0xFFFFFF;
        if (liege_id == 0 || liege_id == current_id) return true;                                  // no liege: the top
        if (std::find(out->begin(), out->end(), liege_id) != out->end()) return false;             // a liege loop
        Handle next = lookup(liege_id);
        if (!next) return false;                                                                   // liege unresolvable
        out->push_back(liege_id);
        current_id = liege_id;
        current = next;
    }
    return false;                                                                                  // deeper than the cap
}

template <class Handle, class LiegeOf, class Lookup>
uint32_t top_liege(uint32_t self_id, Handle start, LiegeOf liege_of, Lookup lookup) {
    std::vector<uint32_t> up;
    return chain(self_id, start, liege_of, lookup, &up) ? up.back() : kUnresolved;
}

}  // namespace liege_walk
