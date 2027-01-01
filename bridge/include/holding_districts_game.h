#pragma once
// holding_districts.h over the running game (1.21.2): the guarded reads, and the tables behind their slots.
#ifdef CK3_TARGET_1_21_2
#include "holding_districts.h"
#include "action_dispatch_internal.h"

namespace bridge::districts {
struct GameReader {
    uint64_t ptr(uint64_t a) const { return is_mapped(a) ? safe_read<uintptr_t>(a) : 0; }
    uint32_t u32(uint64_t a) const { return is_mapped(a) ? safe_read<uint32_t>(a) : 0; }
};
inline uint64_t table(uint64_t slot) { return safe_read_offset<uintptr_t>(slot); }

// Every district type of the game, for the ones an empty place could take.
inline std::vector<uint64_t> all_types() {
    std::vector<uint64_t> out;
    const GameReader r;
    const uint64_t db = table(DISTRICT_TYPE_DB);
    const uint64_t arr = db ? r.ptr(db + ck3::game_db::ENTRIES_ARRAY) : 0;
    const uint32_t n = db ? r.u32(db + ck3::game_db::LIVE_COUNT) : 0;
    for (uint32_t i = 0; arr && n <= 5000 && i < n; i++) if (const uint64_t t = r.ptr(arr + i * 8ull)) out.push_back(t);
    return out;
}
}  // namespace bridge::districts
#endif
