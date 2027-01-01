// tier_and_id.h: three facts about the game's numbers that a range check once got wrong.
//
// The ranks of titles run from a barony (1) to a hegemony (6: h_china, h_india, h_roman_empire, ...).
// The first culture (akan) and the first faith (akom_pagan) of the game have the id 0; "none" is 0xFFFFFFFF.
// So have the first house and the first dynasty.
//
// Header-only and engine-free: test_realm_tally.cpp.
#pragma once

#include <cstdint>

namespace bridge {

inline constexpr int kHighestTier = 6;
inline bool is_tier(int tier) { return tier >= 1 && tier <= kHighestTier; }
//: "" for a number that is no tier
inline const char* tier_word(int tier) {
    static const char* const words[] = {"", "barony", "county", "duchy", "kingdom", "empire", "hegemony"};
    return words[is_tier(tier) ? tier : 0];
}
//: Of a culture or a faith only: other tables' 0 is not looked at here.
inline bool is_culture_or_faith(uint32_t id) { return id != 0xFFFFFFFFu; }
//: The house and the dynasty with the id 0 are real too (dump 1066: a house of six people; all 22,127 lowborn hold all ones).
inline constexpr uint32_t kNoHouse = 0xFFFFFFFFu;
inline bool is_house(uint32_t id) { return id != kNoHouse; }
inline bool is_dynasty(uint32_t id) { return id != kNoHouse; }

}  // namespace bridge
