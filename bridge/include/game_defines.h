// game_defines.h — the constants of the game's own files that a reply of the bridge is worked out from, and that
// arithmetic. Engine-free. Each constant is compared with the installed game's defines by
// ck3agent/server/test_game_constants.py.
#pragma once

#include <cstdint>

namespace bridge::game_defines {

// NRegiment, REGIMENT_MONTHLY_MAA_REINFORCE_SPEED: the share of its full strength an unraised regiment of
// men-at-arms wins back in a month, before modifiers.
constexpr int kMaaReinforcePercentPerMonth = 10;
constexpr int kDaysPerMonth = 30;
// NMercenary, HIRE_RANGE and HIRE_RANGE_SAME_CULTURE: how far from a ruler's capital a company may be to be hired.
constexpr int64_t kMercenaryHireRange = 500;
constexpr int64_t kMercenaryHireRangeSameCulture = 1500;

// The least number of days until a regiment of men-at-arms is full at the base rate, rounded up: 0 when it is full,
// -1 when its strength does not read.
constexpr int days_to_full(int32_t current, int32_t full) {
    if (full <= 0 || current < 0) return -1;
    if (current >= full) return 0;
    const int64_t by = static_cast<int64_t>(full) * kMaaReinforcePercentPerMonth;
    return static_cast<int>(((static_cast<int64_t>(full) - current) * 100 * kDaysPerMonth + by - 1) / by);
}

}  // namespace bridge::game_defines
