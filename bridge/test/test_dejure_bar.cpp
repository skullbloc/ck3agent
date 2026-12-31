// test_dejure_bar.cpp — create_title's de jure bar is the game's
// rule (dejure_bar.h): a kingdom more than half, an empire or a hegemony more than 80%; the game's
// verdict stands where it counted the land, and its count at a ruler's own share. Rows from the live 867 reads (e_france 89/94 of 117; k_france 47,
// k_aquitaine 45 counties) and the boundaries.
// Built twice: plain (every row must pass) and -DDEJURE_BAR_PRE_FIX_CONTROL, the
// superseded rule (held/total < 0.51 from a kingdom up, plus the empire's 80%), which
// exits 0 only when EXACTLY the rows marked pre_fix_differs disagree with it.
// Built and run by ctest.
#include <cstdio>
#include <initializer_list>
#include "dejure_bar.h"

namespace {
struct Row { const char* what; int tier; long long held, total; bool short_; bool pre_fix_differs; };
const Row kRows[] = {
    // More than half (the game's own "required Counties" lines; k_ireland 14 -> 8)
    {"kingdom 23 of 46: exactly half is not enough",      4, 23, 46, true,  false},
    {"kingdom 24 of 46: more than half",                  4, 24, 46, false, false},
    {"kingdom 24 of 47 (k_france): more than half",       4, 24, 47, false, false},
    {"kingdom 23 of 47: below half",                      4, 23, 47, true,  false},
    {"kingdom 50 of 100: exactly half",                   4, 50, 100, true, false},
    {"kingdom 7 of 14 (k_ireland: the game's 8 required)", 4, 7, 14, true, false},
    {"kingdom 8 of 14 (k_ireland)",                       4, 8, 14, false, false},
    {"kingdom 51 of 101: more than half, under 51%",      4, 51, 101, false, true},
    {"kingdom 26 of 51: more than half, under 51%",       4, 26, 51, false, true},
    {"empire 89 of 117 (e_france, the game refused)",      5, 89, 117, true, false},
    {"empire 94 of 117 (the game's 94 required)",          5, 94, 117, false, false},
    {"empire 80 of 100: not more than 80%",                5, 80, 100, true, false},
    {"empire 81 of 100",                                   5, 81, 100, false, false},
    {"hegemony 80 of 100: as an empire, not more than 80%", 6, 80, 100, true, true},
    {"hegemony 81 of 100",                                 6, 81, 100, false, false},
    {"duchy 1 of 4: not this gate (the game's own check)", 3, 1, 4, false, false},
    {"titular kingdom 0 of 0: the caller's own refusal",   4, 0, 0, false, false},
};

#ifdef DEJURE_BAR_PRE_FIX_CONTROL
bool pre_fix_short(int tier, long long held, long long total) {
    if (tier < 4 || total <= 0) return false;
    const bool empire_short = tier == 5 && held * 5 <= total * 4;
    return (static_cast<double>(held) / static_cast<double>(total)) < 0.51 || empire_short;
}
#endif
}  // namespace

int main() {
    int bad = 0;
    for (const Row& r : kRows) {
        const bool got = bridge::dejure_bar::short_of(r.tier, r.held, r.total);
#ifdef DEJURE_BAR_PRE_FIX_CONTROL
        const bool differs = pre_fix_short(r.tier, r.held, r.total) != r.short_;
        if (differs != r.pre_fix_differs) {
            std::printf("CONTROL UNEXPECTED %s: pre-fix differs=%d, expected %d\n", r.what, differs, r.pre_fix_differs);
            ++bad;
        }
        (void)got;
#else
        if (got != r.short_) {
            std::printf("FAIL %s: short_of=%d, expected %d\n", r.what, got, r.short_);
            ++bad;
        }
#endif
    }
    namespace B = bridge::dejure_bar;
    static_assert(B::required_pct(3) == 50.0 && B::required_pct(4) == 50.0, "duchy, kingdom: half");
    static_assert(B::required_pct(5) == 80.0 && B::required_pct(6) == 80.0, "empire, hegemony: 80%");
    // The game's count at a share: its own "required Counties" lines at the base, then each legitimacy step
    struct Need { long long share, total, need; };
    const Need needs[] = {
        {50000, 2, 2}, {50000, 3, 2}, {50000, 4, 3}, {50000, 6, 4}, {50000, 14, 8}, {80000, 117, 94},
        {35000, 14, 5}, {30000, 14, 5}, {25000, 14, 4},          // k_ireland: 4.9, 4.2, 3.5
        {35000, 20, 8}, {30000, 10, 4}, {25000, 4, 2},           // exactly 7, 3 and 1 is not enough
        {75000, 117, 88}, {70000, 117, 82}, {65000, 117, 77},    // e_france: 87.75, 81.9, 76.05
        {50000, 0, 0},
    };
    for (const Need& n : needs)
        if (B::need_of(n.share, n.total) != n.need) {
            std::printf("FAIL need_of(%lld, %lld) = %lld, expected %lld\n", n.share, n.total, B::need_of(n.share, n.total), n.need);
            ++bad;
        }
    // At the base share the count and the bar are one rule
    for (int tier : {4, 5, 6})
        for (long long total = 1; total <= 130; ++total)
            for (long long held = 0; held <= total; ++held)
                if (B::short_of(tier, held, total) != (held < B::need_of(tier == 4 ? 50000 : 80000, total))) {
                    std::printf("FAIL tier %d %lld of %lld: the bar and the count differ\n", tier, held, total);
                    ++bad;
                }
    // k_ireland at 5 of 14: the game's yes stands where it counted the land; elsewhere the base bar does
    if (B::refuses(true, 4, 5, 14) || !B::refuses(false, 4, 5, 14) || B::refuses(false, 4, 8, 14)) {
        std::printf("FAIL refuses\n");
        ++bad;
    }
    if (B::share_readable(0) || B::share_readable(-35000) || B::share_readable(100001) || !B::share_readable(25000)) {
        std::printf("FAIL share_readable\n");
        ++bad;
    }
    std::printf("%s: %d bad of %zu rows\n", bad ? "FAILED" : "ok", bad, sizeof(kRows) / sizeof(kRows[0]));
    return bad ? 1 : 0;
}
