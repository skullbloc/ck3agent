// trait_compat.h: what a trait's bearer thinks of another's traits, as the game adds it up.
//
// 0x067514b0 (behind the script's trait compatibility value) walks an array of the trait: its
// data at trait_entry::COMPATIBILITY_ARRAY, its count beside it, 0x18 bytes an entry: the other
// trait (+0x00, valid when the byte at +0x0C is 2), and the opinion (+0x10, int32, whole points).
//
// Header-only: `Mem` gives ptr_at(addr), int_at(addr), byte_at(addr). test_window_facts.cpp walks a buffer.
#pragma once

#include <cstddef>
#include <cstdint>

namespace bridge::trait_compat {

inline constexpr size_t kEntrySize = 0x18, kTrait = 0x00, kKind = 0x0C, kOpinion = 0x10;
inline constexpr uint8_t kKindTrait = 2;

template <class Mem, class Row>
void walk(const Mem& mem, uintptr_t data, int32_t count, Row&& row) {
    for (int32_t i = 0; i < count; ++i) {
        const uintptr_t e = data + static_cast<uintptr_t>(i) * kEntrySize;
        if (mem.byte_at(e + kKind) != kKindTrait) continue;       // the game takes the empty trait there
        row(static_cast<uintptr_t>(mem.ptr_at(e + kTrait)), mem.int_at(e + kOpinion));
    }
}

}  // namespace bridge::trait_compat
