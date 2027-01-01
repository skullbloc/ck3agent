// What a reason of an opinion is worth today (opinion_value.h). The numbers are those of the save of 1098.10.10 and of the
// game's own opinion_modifiers.
#include <cstdint>
#include <cstdio>
#include "opinion_value.h"

using bridge::opinion::Reason;
using bridge::opinion::value_today;

static int g_fail = 0;
#define ROW(name, got, want)                                                                      \
    do {                                                                                          \
        const int g = (got), w = (want);                                                          \
        if (g != w) { ++g_fail; std::printf("FAIL %s: %d, not %d\n", name, g, w); }                \
        else std::printf("ok   %s\n", name);                                                       \
    } while (0)

static int32_t d(int y, int m, int day) { return ck3::game_date::ymd_to_raw(y, m, day); }

int main() {
    const int32_t today = d(1098, 10, 10);
    Reason annoyed;                                      // monthly_change = 0.1, decaying
    annoyed.value = -30; annoyed.days = -1; annoyed.monthly = 10000; annoyed.decaying = true;
    annoyed.start = d(1098, 7, 28);
    ROW("two months fade nothing whole", value_today(annoyed, today), -30);
    annoyed.start = d(1090, 10, 10);
    ROW("eight years at 0.1 a month take 9", value_today(annoyed, today), -21);
    annoyed.start = d(1090, 10, 11);
    ROW("a month not full does not count", value_today(annoyed, d(1091, 8, 10)), -30);
    ROW("the tenth full month takes 1", value_today(annoyed, d(1091, 8, 11)), -29);
    annoyed.start = d(1060, 1, 1);
    ROW("it fades to nothing and no further", value_today(annoyed, today), 0);
    annoyed.value = 30; annoyed.start = d(1090, 10, 10);
    ROW("a good reason fades downwards", value_today(annoyed, today), 21);
    annoyed.start = today;
    ROW("the day it was made", value_today(annoyed, today), 30);

    Reason arrest;                                       // years = 15, decaying: the game keeps modify 0 and days -1
    arrest.value = -40; arrest.days = -1; arrest.decaying = true;
    arrest.start = d(1087, 11, 17); arrest.end = d(1102, 11, 17);
    ROW("one with a term keeps its value to the end", value_today(arrest, today), -40);

    Reason plain;
    plain.value = -80; plain.monthly = 10000; plain.start = d(1080, 1, 1);
    ROW("one that neither fades nor grows", value_today(plain, today), -80);

    Reason grows;
    grows.value = 5; grows.modify = 20; grows.monthly = 100000; grows.growing = true;
    grows.start = d(1098, 1, 10);
    ROW("one that grows by 1 a month", value_today(grows, today), 14);
    grows.start = d(1090, 1, 10);
    ROW("one that grows stops at its mark", value_today(grows, today), 20);

    Reason part;                                         // the branch with days: the share of `modify` left, rounded away from 0
    part.modify = -25; part.days = 100; part.decaying = true;
    part.start = d(1098, 1, 1); part.end = part.start + 100 * 24;
    ROW("half its days", value_today(part, part.start + 50 * 24), -13);
    ROW("past its days", value_today(part, part.start + 100 * 24), 0);
    part.modify = 25;
    ROW("half its days, a good one", value_today(part, part.start + 50 * 24), 13);

    std::printf("%s\n", g_fail ? "FAILED" : "all ok");
    return g_fail ? 1 : 0;
}
