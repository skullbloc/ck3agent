// A title's holder history entry (CTitleHolderHistoryEntry, re/offsets title_obj::THHE_*), decoded.
//
// The packed date is (year<<16)|(month<<8)|day with month and day ZERO-based: a seated game's 1096 save (read live)
// reads 1075.00.11 for Ulster won on 1075.01.12, 1073.08.07 for Oriel won 1073.09.08, 1083.08.07 for Ailech
// (1083.09.08), 1084.07.11 for Ossory (1084.08.12) against the bridge's own war history; the decode does not print
// them a month and a day early.
//
// The type, by the word the game itself writes for it in a save (1098.10.10: 545 titles' entries laid beside the save's
// history, 4,503 entries, every number with one word and every word with one number; HIGH for those). An entry the save
// gives no word is a succession by the title's law (4: every death in the line). 2 is from a claim war (the Oriel war,
// re/findings/re_title_history_type.md): MEDIUM, not seen in that save. 11 and 13 to 15 were not seen: "unknown", with
// the number beside it. 20 is what a governor's or a minister's office passes by, and read "succession" before.
#pragma once
#include <cstdint>

namespace title_history {

struct Date { int y, m, d; };

inline Date decode(uint32_t packed) {
    return {static_cast<int>((packed >> 16) & 0xFFFF), static_cast<int>((packed >> 8) & 0xFF) + 1,
            static_cast<int>(packed & 0xFF) + 1};
}

// A "Y.M.D" cutoff (1-based, as every reply prints dates) in the entry's packing; month/day 0 mean "from its start".
inline uint32_t encode(int y, int m, int d) {
    const int mm = m > 0 ? m - 1 : 0, dd = d > 0 ? d - 1 : 0;
    return (static_cast<uint32_t>(y) << 16) | ((static_cast<uint32_t>(mm) & 0xFF) << 8) | (static_cast<uint32_t>(dd) & 0xFF);
}

inline const char* type_name(uint32_t t) {
    switch (t) {
    case 0: return "conquest";
    case 1: return "conquest_holy_war";
    case 2: return "conquest_claim";
    case 3: return "conquest_populist";
    case 4: return "inheritance";
    case 5: return "abdication";
    case 6: return "destroyed";
    case 7: return "created";
    case 8: return "usurped";
    case 9: return "granted";
    case 10: return "revoked";
    case 12: return "independency";
    case 16: return "faction_demand";
    case 17: return "swear_fealty";
    case 18: return "stepped_down";
#ifdef CK3_TARGET_1_21_2   // one more word before the appointments (the game's own table of words, read in both programs)
    case 19: return "term_end";
    case 20: return "appointment";
    case 21: return "appointment_succession";
    case 22: return "migration";
#else
    case 19: return "appointment";
    case 20: return "appointment_succession";
    case 21: return "migration";
#endif
    default: return "unknown";
    }
}

}  // namespace title_history
