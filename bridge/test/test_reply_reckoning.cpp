// test_reply_reckoning.cpp — the arithmetic of two replies, engine-free: the days until a regiment of men-at-arms is full
// (bridge/include/game_defines.h) and a war's total with the side it favours (bridge/include/war_total.h).
#include <cstdio>
#include <cstring>
#include "game_defines.h"
#include "war_total.h"

static int g_fail = 0;
static void check(const char* name, bool ok) {
    if (!ok) ++g_fail;
    std::printf("%s %s\n", ok ? "ok  " : "FAIL", name);
}

int main() {
    using bridge::game_defines::days_to_full;
    check("full: none", days_to_full(100, 100) == 0 && days_to_full(120, 100) == 0);
    check("empty: ten months at 10% a month", days_to_full(0, 100) == 300);
    check("half: five months", days_to_full(50, 100) == 150);
    check("a man short: rounded up, never 0", days_to_full(99, 100) == 3 && days_to_full(999, 1000) == 1);
    check("unread is -1, never 0", days_to_full(-1, 100) == -1 && days_to_full(5, 0) == -1 && days_to_full(5, -3) == -1);

    using bridge::war_favored_side;
    using bridge::war_score_estimate;
    check("the sum of battles and ticking", war_score_estimate(20, -35) == -15);
    check("clamped as the engine clamps", war_score_estimate(90, 90) == 100 && war_score_estimate(-90, -90) == -100);
    check("the side is the total's sign", !std::strcmp(war_favored_side(1), "attacker")
          && !std::strcmp(war_favored_side(-1), "defender") && !std::strcmp(war_favored_side(0), "even"));

    std::printf("%d failed\n", g_fail);
    return g_fail ? 1 : 0;
}
