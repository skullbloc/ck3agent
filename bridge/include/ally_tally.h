// ally_tally.h: a ruler's allies, each counted once.
//
// The game calls two characters allied when one is the other's spouse or betrothed, or when their
// relation holds an alliance (IsAlliedTo, 0x06750c50). A spouse who is also in the alliances stands
// in both lists the bridge walks, and his men may be added up once only.
//
// Header-only and engine-free: test_window_facts.cpp.
#pragma once

#include <algorithm>
#include <cstdint>
#include <vector>

namespace bridge {

class AllyTally {
public:
    //: false when this ally was counted before: nothing is added then
    bool add(uint32_t id, int32_t men, int32_t men_max) {
        if (std::find(ids_.begin(), ids_.end(), id) != ids_.end()) return false;
        ids_.push_back(id);
        men_ += men;
        men_max_ += men_max;
        return true;
    }
    int count() const { return static_cast<int>(ids_.size()); }
    int64_t men() const { return men_; }
    int64_t men_max() const { return men_max_; }

private:
    std::vector<uint32_t> ids_;
    int64_t men_ = 0, men_max_ = 0;
};

}  // namespace bridge
