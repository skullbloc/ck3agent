// dejure_bar.h — the de jure land a title's creation needs (create_title's gate in intent_dispatch.cpp and the
// `land` of query_create_title_cost), as the game's own rule.
//
// The game's files (1.18.3.1, common/script_values/00_title_tiers_values.txt, create_title_counties_percentage): 50% of
// the title's de jure counties for a duchy or a kingdom, 80% for an empire or a hegemony; a ruler whose legitimacy level
// carries reduced_, very_reduced_ or extra_reduced_title_creation_cost needs 15, 20 or 25 points less (an empire or a
// hegemony 5, 10 or 15). Nothing else is in that value: no trait, perk, law or government by name.
// The count the game asks (CREATE_TITLE_DEJURE_CORE, objdump 0x6118603..0x611864d): (share x counties + 100000) /
// 100000 in fixed point, rounded down, so always MORE than the share: d_meath 2 counties -> 2 required, d_ulster 3 -> 2,
// k_ireland 14 -> 8, e_france 117 -> 94. The localisation's "at least half" is not the check.
//
// IsValid, which every creation passes first, counts that land itself, so its yes stands (refuses() with game_judged).
// Where the bridge cannot tell that the land was counted, the base share stands: never less than the game asks.
// The base is mirrored by ck3agent/server/redesign.py GAME_DEJURE_SHARE (test_kingdom_dejure_bar and
// test_empire_land_rule read these constants from this file).
// PURE. Host-tested by bridge/test/test_dejure_bar.cpp (built and run by ctest).
#ifndef CK3_BRIDGE_DEJURE_BAR_H
#define CK3_BRIDGE_DEJURE_BAR_H

namespace bridge {
namespace dejure_bar {

constexpr int CREATE_TITLE_DEJURE_MIN_TIER     = 4;   // the bridge's own bar runs from a kingdom up
constexpr int CREATE_TITLE_DEJURE_HALF_NUM     = 1;   // duchy, kingdom: held * DEN > total * NUM
constexpr int CREATE_TITLE_DEJURE_HALF_DEN     = 2;
constexpr int CREATE_TITLE_DEJURE_EMPIRE_TIER  = 5;   // and a hegemony above it
constexpr int CREATE_TITLE_DEJURE_EMPIRE_NUM   = 4;   // empire, hegemony: held * DEN > total * NUM
constexpr int CREATE_TITLE_DEJURE_EMPIRE_DEN   = 5;
constexpr long long SHARE_ONE                  = 100000;   // the game's fixed point: 1.0

// True when `held` of `total` de jure counties does NOT meet the base share for `tier`.
// total <= 0 (a titular title) is the caller's own refusal, not decided here.
constexpr bool short_of(int tier, long long held, long long total) {
    if (tier < CREATE_TITLE_DEJURE_MIN_TIER || total <= 0) return false;
    if (tier >= CREATE_TITLE_DEJURE_EMPIRE_TIER)
        return held * CREATE_TITLE_DEJURE_EMPIRE_DEN <= total * CREATE_TITLE_DEJURE_EMPIRE_NUM;
    return held * CREATE_TITLE_DEJURE_HALF_DEN <= total * CREATE_TITLE_DEJURE_HALF_NUM;
}

// The bridge's own bar after IsValid said yes. `game_judged`: IsValid ran its land check for this ruler.
constexpr bool refuses(bool game_judged, int tier, long long held, long long total) {
    return !game_judged && short_of(tier, held, total);
}

// The base share in percent (the log line, and the reply's `base_percent`).
constexpr double required_pct(int tier) {
    return tier >= CREATE_TITLE_DEJURE_EMPIRE_TIER ? 80.0 : 50.0;
}

// The counties the game asks of `total` at `share` (fixed point), its own arithmetic.
constexpr long long need_of(long long share, long long total) {
    return total <= 0 ? 0 : (share * total + SHARE_ONE) / SHARE_ONE;
}

// A share the game's script value can have given; anything else is not told.
constexpr bool share_readable(long long share) { return share > 0 && share <= SHARE_ONE; }

}  // namespace dejure_bar
}  // namespace bridge

#endif  // CK3_BRIDGE_DEJURE_BAR_H
