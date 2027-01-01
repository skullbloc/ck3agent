// faction_power.h — when a faction's own power threshold (faction_v2::POWER_THRESHOLD) can be told.
//
// The game keeps it as int64 / 100,000 beside the power it is compared with. Every type's file value lies between 0
// (peasants, nomads) and 100; a value far outside is not a threshold, and a read that faulted answers 0, which would
// say "this faction needs no power".
// PURE. Host-tested by bridge/test/test_faction_power.cpp.
#pragma once
#include <cstdint>

namespace bridge::faction_power {

constexpr int64_t kOne = 100000;
constexpr int64_t kMost = 1000 * kOne;

constexpr bool threshold_readable(int64_t raw, bool read_faulted) {
    return !read_faulted && raw >= 0 && raw <= kMost;
}

}  // namespace bridge::faction_power
