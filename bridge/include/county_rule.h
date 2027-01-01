// county_rule.h: which of a ruler's titles are counties, the ones his domain and its limit count.
//
// The county's tier (2) is not enough: a nomad's title (x_c_nomad_...) and a noble family's (c_nf_..., x_nf_...) have it
// too and are no place on the map. A county of the map has baronies under it; in two saves of 1066 and 1098 every one of
// the 3,476 with an entry among the save's counties does, and none of the other titles of that tier (over 1,300 in each).
//
// Header-only and engine-free: test_realm_tally.cpp.
#pragma once

#include <cstdint>

namespace bridge::county_rule {

inline bool is_county(int32_t tier, int32_t titles_under_it) { return tier == 2 && titles_under_it > 0; }

}  // namespace bridge::county_rule
