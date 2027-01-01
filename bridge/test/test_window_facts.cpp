// test_window_facts.cpp: three reads that said what no window says, engine-free:
// a hook's two dates (hook_dates.h), a trait's likes and dislikes (trait_compat.h), and an
// ally who is also the spouse (ally_tally.h).
#include <cstdio>
#include <cstring>
#include <utility>
#include <vector>

#include "ally_tally.h"
#include "ck3_offsets.h"
#include "hook_dates.h"
#include "trait_compat.h"

static int g_fail = 0;
#define ROW(name, cond)                                                     \
    do {                                                                    \
        if (!(cond)) { ++g_fail; std::printf("FAIL %s\n", name); }          \
        else std::printf("ok   %s\n", name);                                \
    } while (0)

struct Mem {
    template <class T> static T at(uintptr_t a) { T v; std::memcpy(&v, reinterpret_cast<const void*>(a), sizeof v); return v; }
    uint64_t ptr_at(uintptr_t a) const { return at<uint64_t>(a); }
    int32_t int_at(uintptr_t a) const { return at<int32_t>(a); }
    uint8_t byte_at(uintptr_t a) const { return at<uint8_t>(a); }
};

int main() {
    auto day = [](int y, int m, int d) { return ck3::game_date::ymd_to_raw(y, m, d); };
    const int32_t today = day(1097, 3, 2);

    // A strong hook used on 1095.06.01: it still stands, and rests until 1100.06.01.
    auto used = bridge::hook_dates::of(day(9999, 1, 1), day(1100, 6, 1), today);
    ROW("a hook without an end writes none", !used.ends);
    ROW("a used hook says from when it can be used again", used.cooling && used.usable_after == day(1100, 6, 1));
    auto fresh = bridge::hook_dates::of(day(1102, 1, 1), day(2, 1, 1), today);
    ROW("the end is the expiry", fresh.ends && fresh.ends_on == day(1102, 1, 1));
    ROW("a hook never used writes nothing of the second date (2.1.1 in the game)", !fresh.cooling);
    ROW("a rest that is over is not written", !bridge::hook_dates::of(day(1102, 1, 1), today, today).cooling);

    // Three entries as the game lays them: a like, an empty trait, a dislike.
    unsigned char a[3 * bridge::trait_compat::kEntrySize] = {};
    auto put = [&](int i, uint64_t trait, uint8_t kind, int32_t op) {
        unsigned char* e = a + i * bridge::trait_compat::kEntrySize;
        std::memcpy(e, &trait, 8); e[0x0C] = kind; std::memcpy(e + 0x10, &op, 4);
    };
    put(0, 0x1000, 2, 15); put(1, 0x2000, 0, 99); put(2, 0x3000, 2, -10);
    std::vector<std::pair<uintptr_t, int32_t>> rows;
    bridge::trait_compat::walk(Mem{}, reinterpret_cast<uintptr_t>(a), 3,
                               [&](uintptr_t t, int32_t v) { rows.push_back({t, v}); });
    ROW("likes and dislikes, the empty one left out",
        rows.size() == 2 && rows[0] == std::make_pair(uintptr_t{0x1000}, 15) && rows[1] == std::make_pair(uintptr_t{0x3000}, -10));
    static_assert(ck3::trait_entry::COMPATIBILITY_ARRAY == 0x248, "0x067514b0 walks trait +0x248");

    // The spouse stands in the alliances too: one ally, his men once.
    bridge::AllyTally t;
    ROW("an ally counts", t.add(47792, 900, 1000));
    ROW("another counts", t.add(29585, 300, 400));
    ROW("the same man again does not", !t.add(47792, 900, 1000));
    ROW("the sums hold each once", t.count() == 2 && t.men() == 1200 && t.men_max() == 1400);

    std::printf("%s\n", g_fail ? "FAILED" : "all ok");
    return g_fail ? 1 : 0;
}
