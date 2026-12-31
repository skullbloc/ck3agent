#pragma once
// The wars the game itself lists for one casus belli on one defender (its war window's rows), and whether a war asked for
// is one of them. The game's can_declare_war does not say so: of a named title it asks only that some option exists, not
// that this title or this claimant is one, so a claim nobody holds or a stranger's would pass it.
#include <cstdint>
#include <vector>

namespace bridge::offered_wars {

struct Option {
    uint32_t claimant = 0;             // a claim war's claimant; 0 for every other casus belli
    std::vector<uint32_t> titles;      // the titles it can be fought for now (those the game refuses are left out)
};

struct Offered {
    bool read = false;                 // the game answered
    bool valid = false;                // this casus belli can be used on him at all
    int mode = 0;                      // cb_type::TARGET_MODE: 0 no title, 6 a claim, else a title
    std::vector<Option> options;
};

enum class Answer { kYes, kNo, kUnread };

inline constexpr uint32_t kIdMask = 0xFFFFFF;

// `claimant` 0 is the attacker himself; `title` 0 is none.
inline Answer is_offered(const Offered& o, uint32_t attacker, uint32_t claimant, uint32_t title) {
    if (!o.read) return Answer::kUnread;
    if (!o.valid) return Answer::kNo;
    const uint32_t me = attacker & kIdMask, by = claimant ? claimant & kIdMask : me, t = title & kIdMask;
    if (o.mode != 6 && by != me) return Answer::kNo;
    if (o.mode == 0) return t ? Answer::kNo : Answer::kYes;
    if (!t) return Answer::kNo;
    for (const auto& x : o.options) {
        if (o.mode == 6 && (x.claimant & kIdMask) != by) continue;
        for (uint32_t have : x.titles)
            if ((have & kIdMask) == t) return Answer::kYes;
    }
    return Answer::kNo;
}

}  // namespace bridge::offered_wars
