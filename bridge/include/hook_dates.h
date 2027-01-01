// hook_dates.h: the two dates of a hook, as the game reads them.
//
// SActiveHook +0x10 is the day the hook ends: the trigger time_to_hook_expiry returns it less
// today, in days. A hook that never ends holds 9999.1.1 there: the test "does it end" (0x06a6f540)
// compares with the date the game reads from that text when it starts. +0x18 is not an end: using a strong or a perpetual hook
// writes today plus HOOK_COOLDOWN_DURATION_YEARS into it (0x06a6f830), and the window then says
// "can be used again after" that day (0x06a6f260). A hook never used holds 2.1.1 there. Both are 32-bit
// dates; the word behind each is not part of the date.
//
// Header-only and engine-free: test_window_facts.cpp.
#pragma once

#include <cstdint>

#include "game_date.h"

namespace bridge::hook_dates {

struct Dates {
    bool ends = false;        // the window writes "until <ends_on>"
    int32_t ends_on = 0;
    bool cooling = false;     // the window writes "can be used again after <usable_after>"
    int32_t usable_after = 0;
};

inline Dates of(int32_t expiry, int32_t cooldown, int32_t today) {
    static const int32_t never = ck3::game_date::ymd_to_raw(9999, 1, 1);
    Dates d;
    if (expiry > 0 && expiry != never) { d.ends = true; d.ends_on = expiry; }
    if (today > 0 && cooldown > today) { d.cooling = true; d.usable_after = cooldown; }
    return d;
}

}  // namespace bridge::hook_dates
