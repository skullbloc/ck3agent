// war_reads.h — reads of a war and of a CB type that more than one source file makes.
#pragma once

#include "bridge.h"
#include "ck3_offsets.h"

namespace bridge {

// A CB type's target mode (cb_type::TARGET_NONE...): an int on the pinned build, a byte on 1.21.2.
inline int32_t read_cb_target_mode(uintptr_t cb_type) {
#ifdef CK3_TARGET_1_21_2
    return safe_read<uint8_t>(cb_type + ck3::cb_type::TARGET_MODE);
#else
    return safe_read<int32_t>(cb_type + ck3::cb_type::TARGET_MODE);
#endif
}

// CB_VALIDITY_CHECK(cb type, options out, attacker, defender, the starter's own triggers, 0).
// The fifth says the opposite on the two builds: on the pinned one a value other than 0 SKIPS the
// triggers that ask whether this ruler may start it (CB_EXTENDED_TRIGGER 0x6ccec00: `test bl,bl; jne` past
// them); on 1.21.2 it is 0 that skips them (0x6ec6ac0: `test bpl,bpl; je` past them), and the game's own
// callers changed with it (the AI's and start_war's 0 is a 1 there, the war window's 1 a 0).
// The pinned build's wrapper zeroes the sixth register itself; 1.21.2's hands it on: 1 skips the triggers
// of the cb's group and its first own block, and every caller of the game but one passes 0.
using CbValidityCheck = bool (*)(void*, void*, void*, void*, int, int);
#ifdef CK3_TARGET_1_21_2
constexpr int kCbAskEveryTrigger = 1;
#else
constexpr int kCbAskEveryTrigger = 0;
#endif

// Compute a battle score from raw war memory (safe — pure memory reads).
// Reads battle array at war_ptr+0x238/0x244, each battle entry has:
//   +0x40: casualty score (int64, fixed-point / 100000)
//   +0x48: side flag (byte, 0=defender casualties, 1=attacker casualties)
// Returns (attacker_casualties - defender_casualties) / 100000.0
// Positive = attacker winning, negative = defender winning.
// Also sets battle_count_out if non-null.
inline double compute_battle_score(uintptr_t war_ptr, int* battle_count_out = nullptr) {
    int32_t battle_count = safe_read<int32_t>(war_ptr + ck3::war_obj::BATTLE_COUNT);
    if (battle_count_out) *battle_count_out = (battle_count > 0 && battle_count < 1000) ? battle_count : 0;
    if (battle_count <= 0 || battle_count >= 1000) return 0.0;

    uintptr_t battle_arr = safe_read<uintptr_t>(war_ptr + ck3::war_obj::BATTLE_LIST_PTR);
    if (!battle_arr) return 0.0;

    int64_t attacker_casualties = 0;
    int64_t defender_casualties = 0;
    for (int32_t i = 0; i < battle_count && i < 200; i++) {
        uintptr_t battle_ptr = safe_read<uintptr_t>(battle_arr + i * 8);
        if (!battle_ptr) continue;
        int64_t casualty_score = safe_read<int64_t>(battle_ptr + ck3::battle::SCORE);
        uint8_t side_flag = safe_read<uint8_t>(battle_ptr + ck3::battle::SIDE_FLAG);
        if (side_flag == 1) {
            attacker_casualties += casualty_score;
        } else {
            defender_casualties += casualty_score;
        }
    }
    return static_cast<double>(attacker_casualties - defender_casualties) / 100000.0;
}

// Compute ticking war score from raw war memory (safe — pure memory reads).
// Reads attacker/defender ticking score accumulators (int64 fixed-point / 100000).
// Returns net ticking score: (attacker - defender) / 100000.
// Positive = attacker gaining ticking score, negative = defender gaining.
inline int compute_ticking_score(uintptr_t war_ptr) {
    int64_t atk_tick = 0, def_tick = 0;
    uint8_t atk_enabled = safe_read<uint8_t>(war_ptr + ck3::war_obj::ATK_TICKING_ENABLED);
    uint8_t def_enabled = safe_read<uint8_t>(war_ptr + ck3::war_obj::DEF_TICKING_ENABLED);
    if (atk_enabled) atk_tick = safe_read<int64_t>(war_ptr + ck3::war_obj::ATK_TICKING_SCORE);
    if (def_enabled) def_tick = safe_read<int64_t>(war_ptr + ck3::war_obj::DEF_TICKING_SCORE);
    return static_cast<int>((atk_tick - def_tick) / 100000);
}

}  // namespace bridge
