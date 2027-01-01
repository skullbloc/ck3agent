// innovation_era.h: which era an innovation belongs to, as its place among the culture's own eras.
//
// The innovation type holds a pointer to its era type (innovation_type::ERA_REF, +0x1F8; the game's trigger IsFromEra goes
// through it), and each of a culture's era entries holds the same kind of pointer (culture_era::ERA_TYPE_PTR). The number
// at +0x34 was read as the era's index before: it is not one, so a tribal innovation was told as "regional" or of a later
// era, and the list of what a culture may be drawn to offered eras it has not reached and left out eras it has.
//
// Header-only and engine-free: test_innovation_era.cpp.
#pragma once

#include <cstddef>
#include <cstdint>

namespace bridge::innovation_era {

constexpr int NOT_READ = -1;   // told as nothing, never as an era

//: the place of `era` among the culture's eras (in the culture's order), NOT_READ when it is none of them
template <class Eras>
int index_of(uintptr_t era, const Eras& eras) {
    if (!era) return NOT_READ;
    int i = 0;
    for (uintptr_t e : eras) {
        if (e == era) return i;
        i++;
    }
    return NOT_READ;
}

//: can a culture in era `current` be drawn to an unknown innovation of era `era` (either NOT_READ: not told)
inline bool reached(int era, int current) { return era >= 0 && current >= 0 && era <= current; }

}  // namespace bridge::innovation_era
