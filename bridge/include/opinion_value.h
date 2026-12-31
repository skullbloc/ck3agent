// opinion_value.h: what a reason of an opinion is worth today.
//
// The game keeps a reason (CActiveOpinion) as it was made: its value then (the save's `value`), and what moves it. The
// number a tooltip shows is worked out when it is asked for: FUN_062c5750 (link 0x061c5750), read from the binary and
// written again here. The bridge told the stored value as today's: a grievance of -30 that fades by 0.1 a month read -30
// for the twenty years it takes to fade, and the reasons did not add up to the total beside them.
//
// Header-only and engine-free: test_opinion_value.cpp checks it on a host with no game.
#pragma once

#include <algorithm>
#include <cstdint>

#include "game_date.h"

namespace bridge::opinion {

struct Reason {
    int32_t value = 0;          // active_opinion::VALUE_AT_START
    int32_t modify = 0;         // active_opinion::MODIFY
    int32_t days = 0;           // active_opinion::DAYS
    int32_t start = 0, end = 0; // raw dates
    int64_t monthly = 0;        // opinion_modifier::MONTHLY_CHANGE, x 100000
    bool decaying = false, growing = false;
};

inline int32_t months_between(int32_t from, int32_t to) {
    int y1 = 0, m1 = 0, d1 = 0, y2 = 0, m2 = 0, d2 = 0;
    ck3::game_date::raw_to_ymd(from, &y1, &m1, &d1);
    ck3::game_date::raw_to_ymd(to, &y2, &m2, &d2);
    return (y2 - y1) * 12 + (m2 - m1) - (d2 < d1 ? 1 : 0);
}

inline int32_t value_today(const Reason& x, int32_t today) {
    if (!x.decaying && !x.growing) return x.value;
    if (x.monthly > 0) {
        const int32_t months = months_between(x.start, today);
        if (months <= 0) return x.value;
        const int32_t moved = static_cast<int32_t>(static_cast<int64_t>(months) * x.monthly / 100000);
        const int32_t way = (x.decaying ? 0 : x.modify) - x.value;
        return x.value + (way >= 0 ? std::min(way, moved) : std::max(way, -moved));
    }
    if (x.days <= 0 || today - x.start < 24) return x.value;
    const int32_t gone = (today - x.start) / 24, whole = (x.end - x.start) / 24, left = whole - gone;
    const int64_t share = left <= 0 ? 0 : whole == 0 ? -1 : left * int64_t{10000000000} / (whole * int64_t{100000});
    const int64_t part = share * x.modify;
    int64_t v = part / 100000;
    if (part % 100000 != 0) v += x.modify > 0 ? (part > 0) : -(part < 0);
    return x.value + static_cast<int32_t>(v);
}

}  // namespace bridge::opinion
